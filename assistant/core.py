"""Route BEFORE loading a document; never forward raw user input to OpenAI."""
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PUBLIC_SOURCE = "documents/public_program.md"
PRIVATE_SOURCE = "documents/private_contract.md"
STUB_MESSAGE = "Выбран локальный маршрут. Здесь будет ответ Qwen после подключения"


def normalize(text):
    return re.sub(r"[\s?!.,:;—–-]+", " ", text.casefold().replace("ё", "е")).strip()


# Only fully recognised public requests enter the API. Unknown / mixed requests
# fail closed. Canonical questions, not raw user text, cross the external boundary.
PUBLIC_QUESTIONS = {
    "Что входит в программу курса?": ["что входит в программу курса", "что входит в курс", "расскажи о программе курса", "какая программа курса", "что входит в стандартную программу"],
    "Как долго длится курс и в каком формате проходят занятия?": ["сколько длится курс", "как проходит обучение", "какой формат обучения", "как долго длится курс и в каком формате проходят занятия"],
    "Сколько стоит стандартная программа курса?": ["сколько стоит курс", "какая стоимость курса", "сколько стоит стандартная программа курса"],
    "Входят ли индивидуальные консультации в стандартную программу?": ["входят ли индивидуальные консультации в стандартную программу", "есть ли индивидуальные консультации в общей программе"],
    "Будут ли доступны записи занятий и сертификат?": ["будут ли записи", "будут ли доступны записи занятий и сертификат", "выдают ли сертификат"],
}
PUBLIC_LOOKUP = {normalize(v): q for q, variants in PUBLIC_QUESTIONS.items() for v in [q, *variants]}
PERSONAL = re.compile(r"\b(мо[йяеиюем]\w*|мне|меня|мной|наш\w*|личн\w*|договор\w*|контракт\w*|персональн\w*|алис\w*|ветров\w*)\b", re.I)


def route(question):
    text = normalize(question)
    if PERSONAL.search(text) or re.search(r"\d|@|https?://", text):
        return {"route": "local", "role": "Помощник по личным условиям", "source": PRIVATE_SOURCE,
                "model": "Заглушка Qwen", "reason": "Вопрос содержит личную часть или идентификатор. Весь запрос остаётся в закрытой ветке."}
    if text in PUBLIC_LOOKUP:
        return {"route": "public", "role": "Общий консультант", "source": PUBLIC_SOURCE,
                "model": "GPT · OpenAI API", "canonical": PUBLIC_LOOKUP[text],
                "reason": "Распознан общий вопрос. GPT получит только открытую программу и стандартный вопрос."}
    return {"route": "clarify", "role": "Маршрутизатор", "source": "Источник ещё не открыт", "model": "Без вызова модели",
            "reason": "Недостаточно уверенности, что вопрос общий. Уточните его или выберите готовый пример."}


def public_payload(canonical):
    if canonical not in PUBLIC_QUESTIONS:
        raise ValueError("Unrecognised public intent")
    document = (ROOT / PUBLIC_SOURCE).read_text(encoding="utf-8")
    payload = {"model": os.getenv("OPENAI_MODEL", "gpt-6-luna"), "store": False, "max_output_tokens": 650,
            "instructions": "Ты консультант вымышленного учебного центра «Практика». Отвечай кратко по-русски, только по открытому источнику. Не выдумывай личные условия. Используй обычный текст без Markdown-разметки.",
            "input": "Открытый источник:\n" + document + "\nОбщий вопрос:\n" + canonical}
    if payload["model"].startswith("gpt-6"):
        payload["reasoning"] = {"effort": "none"}
    return payload


class PublicAPIError(Exception):
    pass


def ask_gpt(canonical):
    key = os.getenv("OPENAI_API_KEY", "")
    if not key:
        raise PublicAPIError("Ключ GPT не настроен. Локальная ветка доступна; для общей нужен серверный OPENAI_API_KEY.")
    payload = public_payload(canonical)
    req = urllib.request.Request("https://api.openai.com/v1/responses", data=json.dumps(payload).encode(),
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=40) as response:
            data = json.load(response)
    except urllib.error.HTTPError as error:
        messages = {401: "Временный ключ GPT истёк или отозван.", 429: "Лимит OpenAI временно исчерпан. Повторите позже.", 403: "OpenAI отклонил доступ к модели."}
        raise PublicAPIError(messages.get(error.code, "GPT временно недоступен. Попробуйте позже.")) from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise PublicAPIError("Не удалось связаться с OpenAI. Попробуйте позже.") from None
    answer = "\n".join(block["text"] for output in data.get("output", []) for block in output.get("content", []) if block.get("type") == "output_text")
    if not answer or data.get("status") != "completed":
        raise PublicAPIError("GPT не завершил ответ. Повторите запрос.")
    return answer, data.get("model", payload["model"]), data.get("id", "")


def qwen_stub(document):
    """Future Qwen connection point. No inference and no contract answer."""
    return STUB_MESSAGE


def process(body, state, gpt=ask_gpt, stub=qwen_stub):
    """Return JSON + new signed session state. Read private document only on True."""
    state = dict(state)
    action = body.get("action", "message")
    base = {"stub_calls": state.get("count", 0), "external_called": False, "private_document_read": False}
    if action == "preview_contract":
        # A separate, explicit consent to display the fictional source to the user.
        # Never calls a model or consumes/creates pending chat consent.
        if body.get("consent") is not True:
            return {**base, "status": "declined", "answer": "Просмотр отменён. Документ не прочитан."}, state
        document = (ROOT / PRIVATE_SOURCE).read_text(encoding="utf-8")
        return {**base, "status": "preview", "source": PRIVATE_SOURCE,
                "document": document, "private_document_read": True}, state
    if action == "reset":
        return {**base, "stub_calls": 0, "status": "reset"}, {"count": 0, "gpt_calls": 0}
    if action == "consent":
        pending = state.pop("pending", None)
        if not pending or pending.get("expires", 0) < time.time():
            return {**base, "status": "expired", "answer": "Запрос согласия истёк. Задайте личный вопрос заново."}, state
        selected = pending["selected"]
        if body.get("consent") is not True:
            return {**base, **selected, "status": "declined", "answer": "Обработка остановлена. Закрытый документ не прочитан, заглушка не вызвана. Счётчик не изменился."}, state
        # This is the first point at which the private document may be opened.
        document = (ROOT / PRIVATE_SOURCE).read_text(encoding="utf-8")
        answer = stub(document)
        state["count"] = state.get("count", 0) + 1
        return {**base, **selected, "stub_calls": state["count"], "status": "answered", "answer": answer, "private_document_read": True}, state
    if action != "message":
        raise ValueError("Неизвестное действие")
    question = body.get("message", "")
    if not isinstance(question, str) or not question.strip() or len(question) > 1600:
        raise ValueError("Введите вопрос длиной от 1 до 1600 символов.")
    # Any new message invalidates an earlier pending consent.
    state.pop("pending", None)
    selected = route(question)
    if selected["route"] == "local":
        state["pending"] = {"selected": selected, "expires": time.time() + 600}
        return {**base, **selected, "status": "consent_required", "answer": "Для этого вопроса выбран личный договор. Разрешить его обработку в локальной ветке? Содержимое не отправляется в OpenAI."}, state
    if selected["route"] == "clarify":
        return {**base, **selected, "status": "clarify", "answer": selected["reason"]}, state
    if state.get("gpt_calls", 0) >= 20:
        return {**base, **selected, "status": "error", "answer": "Достигнут лимит 20 обращений к GPT в этой демонстрационной сессии."}, state
    state["gpt_calls"] = state.get("gpt_calls", 0) + 1
    try:
        answer, model, response_id = gpt(selected["canonical"])
    except PublicAPIError as error:
        return {**base, **selected, "status": "error", "answer": str(error)}, state
    return {**base, **selected, "status": "answered", "answer": answer, "external_called": True,
            "actual_model": model, "response_id": response_id}, state
