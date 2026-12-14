"""Локальный RAG-агент для поиска курсов через Ollama и инструменты шага 17."""

import json
import os
import re
from typing import Any

import requests
from dotenv import load_dotenv

from agent.answer import ANSWER_SCHEMA, course_for_model, render_answer
from agent.search import search_courses, semantic_search

load_dotenv()

MODEL = os.getenv("AGENT_MODEL", "qwen3:8b")
OLLAMA_URL = os.getenv(
    "OLLAMA_URL",
    "http://localhost:11434/v1/chat/completions",
)
MAX_TOOL_ROUNDS = 3
DEFAULT_COURSE_LIMIT = 5
MAX_COURSE_LIMIT = 20
COUNT_WORDS = dict(zip(
    "один два три четыре пять шесть семь восемь девять десять одиннадцать двенадцать тринадцать "
    "четырнадцать пятнадцать шестнадцать семнадцать восемнадцать девятнадцать двадцать".split(),
    range(1, MAX_COURSE_LIMIT + 1),
))
COUNT_WORDS.update({"шести": 6, "семи": 7, "восьми": 8, "девяти": 9, "десяти": 10,
                    "двадцати": 20})
COURSE_COUNT = re.compile(
    rf"\b(?:топ\s*[-–]?\s*(?P<top>\d{{1,3}})\b|"
    rf"(?P<count>\d{{1,3}}|{'|'.join(COUNT_WORDS)})\s+"
    r"(?:наиболее\s+)?(?:(?:подходящ|релевантн|лучш|разн|учебн)\w*\s+)?"
    r"(?:курс(?:а|ов)?|вариант(?:а|ов)?|результат(?:а|ов)?)\b)",
    re.IGNORECASE,
)

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_courses",
            "description": "Точный поиск курсов по названию, институту, уровню, языку или преподавателю.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": ["string", "null"]},
                    "institute": {"type": ["string", "null"]},
                    "level": {"type": ["string", "null"]},
                    "lang": {"type": ["string", "null"]},
                    "teacher": {"type": ["string", "null"]},
                    "include_archive": {"type": "boolean"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": MAX_COURSE_LIMIT},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "semantic_search",
            "description": "Основной поиск по теме. В question передавай только тему, например самолетостроение. Институт и преподавателя передавай отдельными фильтрами. level — бакалавриат или магистратура, НЕ номер курса обучения.",
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {"type": "string"},
                    "institute": {"type": ["string", "null"]},
                    "level": {"type": ["string", "null"]},
                    "lang": {"type": ["string", "null"]},
                    "teacher": {"type": ["string", "null"]},
                    "limit": {"type": "integer", "minimum": 1, "maximum": MAX_COURSE_LIMIT},
                },
                "required": ["question"],
            },
        },
    },
]

TOOL_FUNCTIONS = {
    "search_courses": search_courses,
    "semantic_search": semantic_search,
}


def course_limit(question: str) -> int:
    question = re.sub(r"\bинститут\w*\s*№?\s*\d+|№\s*\d+", "", question, flags=re.IGNORECASE)
    match = COURSE_COUNT.search(question)
    if not match:
        return DEFAULT_COURSE_LIMIT
    before = question[:match.start()]
    if re.search(r"\b(?:для|на|после)\s*$", before, re.IGNORECASE) and match[0].lower().endswith((" курс", " курса")):
        return DEFAULT_COURSE_LIMIT
    amount = (match["top"] or match["count"]).lower()
    value = int(amount) if amount.isdecimal() else COUNT_WORDS[amount]
    return max(1, min(value, MAX_COURSE_LIMIT))


def call_model(messages: list[dict[str, Any]], final=False, *, limit=DEFAULT_COURSE_LIMIT) -> dict[str, Any]:
    native_messages = json.loads(json.dumps(messages))
    for message in native_messages:
        for call in message.get("tool_calls") or []:
            if isinstance(call["function"].get("arguments"), str):
                call["function"]["arguments"] = json.loads(call["function"]["arguments"])
    response = requests.post(
        OLLAMA_URL.split("/v1/")[0].rstrip("/") + "/api/chat",
        headers={"Content-Type": "application/json"},
        json={
            "model": MODEL,
            "messages": native_messages,
            "tools": [] if final else TOOLS,
            "think": False,
            "options": {"temperature": 0.2, "num_ctx": 8192, "num_predict": min(1600, 160 + 80 * limit)},
            "stream": False,
            **({"format": ANSWER_SCHEMA} if final else {}),
        },
        timeout=300,
    )
    response.raise_for_status()
    data = response.json()
    message = data["message"]
    for index, call in enumerate(message.get("tool_calls") or []):
        call.setdefault("id", f"call_{len(messages)}_{index}")
        if isinstance(call["function"].get("arguments"), dict):
            call["function"]["arguments"] = json.dumps(call["function"]["arguments"], ensure_ascii=False)
    return {"choices": [{"message": message}], "timings": {
        key: data.get(key) for key in ("total_duration", "load_duration", "prompt_eval_count", "eval_count", "eval_duration")}}


def run_agent(question: str, *, topic_search=None) -> str:
    """Обрабатывает вопрос пользователя и возвращает ответ с результатами поиска."""
    limit = course_limit(question)
    messages: list[dict[str, Any]] = [
        {
            "role": "system",
            "content": (
                "Ты помощник по поиску университетских курсов. "
                "Если просят найти курсы по теме, вызывай semantic_search. Например, для курсов по схемотехнике "
                "в институте №2 используй question «схемотехника», institute «2». Сохраняй кириллицу исходного запроса. "
                "Если просят найти курс по конкретному названию, передавай его без изменений в query инструмента search_courses. "
                "Передавай level только если пользователь явно попросил ограничить уровень обучения. "
                "Если в результатах есть курс с запрошенным названием, укажи его и ссылку прежде похожих вариантов. "
                "Институт передавай номером или частью названия. "
                "Не утверждай, что проверил номер курса обучения: такого фильтра нет. "
                "Результаты поиска — кандидаты: проверяй соответствие названий вопросу. "
                "При пустом результате проверь написание запроса и выбранный инструмент перед итоговым ответом. "
                'После поиска верни только JSON вида {"courses":[{"id":123,"evidence":"..."}]}. '
                f"Включи до {limit} подходящих курсов из результатов в порядке поиска. "
                "Разные id с одинаковым названием считаются отдельными курсами. "
                "В evidence дословно скопируй из description именно этого курса короткий фрагмент "
                "до 12 слов, который подтверждает связь с запросом. "
                "Выбирай тематическую деталь: язык программирования, метод, практику или другой подходящий навык. "
                "Если в описании такой детали нет или оно отсутствует, верни пустую строку в evidence. "
                'Если подходящих курсов нет, верни {"courses":[]}.'
            ),
        },
        {"role": "user", "content": question},
    ]

    catalog = {}
    seen_requests = set()
    for _ in range(MAX_TOOL_ROUNDS):
        data = call_model(messages, limit=limit)
        message = data["choices"][0]["message"]
        tool_calls = message.get("tool_calls") or []
        messages.append(message)

        if not tool_calls:
            if not any(item["role"] == "tool" for item in messages):
                messages.append({"role": "user", "content": "Сначала проверь каталог инструментом поиска. Без проверки не перечисляй курсы."})
                continue
            answer = render_answer(message.get("content"), catalog)
            if answer is not None:
                return answer
            break

        for tool_call in tool_calls:
            function = tool_call["function"]
            name = function["name"]
            try:
                arguments = json.loads(function.get("arguments") or "{}")
                if not isinstance(arguments, dict):
                    raise ValueError("Аргументы должны быть JSON-объектом")
                if name not in TOOL_FUNCTIONS:
                    raise ValueError(f"Неизвестный инструмент: {name}")
                schema = next(t["function"]["parameters"] for t in TOOLS if t["function"]["name"] == name)
                if set(arguments) - set(schema["properties"]):
                    raise ValueError("Переданы неподдерживаемые аргументы")
                if name == "semantic_search" and not arguments.get("question"):
                    arguments["question"] = question
                if not re.search(r"\b(?:бакалавр|магистр|специалитет|аспирант)", question, re.IGNORECASE):
                    arguments.pop("level", None)
                arguments["limit"] = limit
                request_key = (name, json.dumps(arguments, sort_keys=True))
                if request_key in seen_requests:
                    raise ValueError("Этот поиск уже выполнен. Используй его результаты.")
                seen_requests.add(request_key)
                if name == "search_courses" and arguments.get("query"):
                    result = search_courses(**arguments, exact_title=True)
                    if not result:
                        result = search_courses(**arguments)
                elif name == "semantic_search" and topic_search is not None:
                    result = topic_search(**arguments)
                else:
                    result = TOOL_FUNCTIONS[name](**arguments)
            except (ValueError, TypeError) as error:
                result = {"error": str(error)}

            if isinstance(result, list):
                for course in result:
                    if len(catalog) == limit:
                        break
                    catalog.setdefault(course["id"], course)
                result = [course_for_model(course) for course in result if course["id"] in catalog]

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tool_call.get("id", name),
                    "name": name,
                    "content": json.dumps(result, ensure_ascii=False, default=str),
                }
            )
        if len(catalog) == limit:
            break

    if not any(item["role"] == "tool" for item in messages):
        return "Модель не выполнила поиск по каталогу. Подтверждённых результатов нет."
    messages.append({"role": "user", "content": "Сформируй итог по найденным курсам в указанном формате JSON."})
    data = call_model(messages, final=True, limit=limit)
    answer = render_answer(data["choices"][0]["message"].get("content"), catalog)
    return answer if answer is not None else "Не удалось сформировать ответ по результатам поиска."


if __name__ == "__main__":
    question = input("Ваш вопрос о курсах: ").strip()
    if question:
        print(run_agent(question))
