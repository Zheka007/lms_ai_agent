"""Поиск курсов: вопрос → инструменты RAG/GraphRAG → ответ через Ollama."""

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
NUMBER_WORDS = (
    "один два три четыре пять шесть семь восемь девять десять одиннадцать двенадцать тринадцать "
    "четырнадцать пятнадцать шестнадцать семнадцать восемнадцать девятнадцать двадцать"
).split()
COUNT_WORDS = {}
for number, word in enumerate(NUMBER_WORDS, start=1):
    COUNT_WORDS[word] = number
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
    """Определяет число результатов, не путая его с институтом и курсом обучения."""
    question = re.sub(r"\bинститут\w*\s*№?\s*\d+|№\s*\d+", "", question, flags=re.IGNORECASE)
    match = COURSE_COUNT.search(question)
    if not match:
        return DEFAULT_COURSE_LIMIT
    before = question[:match.start()]
    study_year = re.search(r"\b(?:для|на|после)\s*$", before, re.IGNORECASE)
    ends_with_course = match[0].lower().endswith((" курс", " курса"))
    if study_year and ends_with_course:
        return DEFAULT_COURSE_LIMIT
    amount = (match["top"] or match["count"]).lower()
    if amount.isdecimal():
        value = int(amount)
    else:
        value = COUNT_WORDS[amount]
    return max(1, min(value, MAX_COURSE_LIMIT))


def call_model(messages: list[dict[str, Any]], final=False, *, limit=DEFAULT_COURSE_LIMIT) -> dict[str, Any]:
    """Отправляет историю в Ollama и приводит ответ к формату агента."""
    options = {"temperature": 0.2, "num_ctx": 8192, "num_predict": min(1600, 160 + 80 * limit)}
    if os.getenv("OLLAMA_NUM_GPU"):
        options["num_gpu"] = int(os.environ["OLLAMA_NUM_GPU"])
    # Ollama принимает аргументы инструментов как объекты. Историю не меняем.
    native_messages = json.loads(json.dumps(messages))
    for message in native_messages:
        for call in message.get("tool_calls") or []:
            if isinstance(call["function"].get("arguments"), str):
                call["function"]["arguments"] = json.loads(call["function"]["arguments"])
    payload = {
        "model": MODEL,
        "messages": native_messages,
        "tools": TOOLS,
        "think": False,
        "options": options,
        "stream": False,
    }
    if final:
        payload["tools"] = []
        payload["format"] = ANSWER_SCHEMA

    url = OLLAMA_URL.split("/v1/")[0].rstrip("/") + "/api/chat"
    response = requests.post(
        url,
        headers={"Content-Type": "application/json"},
        json=payload,
        timeout=(5, float(os.getenv("OLLAMA_TIMEOUT", "120"))),
    )
    response.raise_for_status()
    data = response.json()
    message = data["message"]
    for index, call in enumerate(message.get("tool_calls") or []):
        call.setdefault("id", f"call_{len(messages)}_{index}")
        if isinstance(call["function"].get("arguments"), dict):
            call["function"]["arguments"] = json.dumps(call["function"]["arguments"], ensure_ascii=False)
    timings = {}
    for key in ("total_duration", "load_duration", "prompt_eval_count", "eval_count", "eval_duration"):
        timings[key] = data.get(key)
    return {"choices": [{"message": message}], "timings": timings}


def _initial_messages(question: str, limit: int) -> list[dict[str, Any]]:
    """Создаёт системный промпт и сообщение пользователя."""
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
    return messages


def _run_search(tool_call, question, limit, seen_requests, topic_search, on_progress):
    """Проверяет аргументы и выполняет один вызов инструмента поиска."""
    function = tool_call["function"]
    name = function["name"]
    try:
        arguments = json.loads(function.get("arguments") or "{}")
        if not isinstance(arguments, dict):
            raise ValueError("Аргументы должны быть JSON-объектом")
        if name not in TOOL_FUNCTIONS:
            raise ValueError(f"Неизвестный инструмент: {name}")
        schema = next(tool["function"]["parameters"] for tool in TOOLS
                      if tool["function"]["name"] == name)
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
        if on_progress:
            on_progress(f"Поиск в каталоге: {name}…")
        # Сначала пробуем точное название, затем более широкий поиск.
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
    return result


def _remember_courses(result, catalog, limit):
    """Сохраняет найденные курсы и готовит факты для модели."""
    if not isinstance(result, list):
        return result

    for course in result:
        if len(catalog) == limit:
            break
        if course["id"] not in catalog:
            catalog[course["id"]] = course

    model_courses = []
    for course in result:
        if course["id"] in catalog:
            model_courses.append(course_for_model(course))
    return model_courses


def run_agent(question: str, *, topic_search=None, on_progress=None) -> str:
    """Обрабатывает вопрос пользователя и возвращает ответ с результатами поиска."""
    limit = course_limit(question)
    messages = _initial_messages(question, limit)

    catalog = {}
    seen_requests = set()
    for _ in range(MAX_TOOL_ROUNDS):
        if on_progress:
            on_progress("Ollama: выбираю инструмент поиска…")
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
            result = _run_search(
                tool_call, question, limit, seen_requests, topic_search, on_progress,
            )
            result = _remember_courses(result, catalog, limit)
            name = tool_call["function"]["name"]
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
    if on_progress:
        on_progress("Ollama: формирую ответ по найденным курсам…")
    data = call_model(messages, final=True, limit=limit)
    answer = render_answer(data["choices"][0]["message"].get("content"), catalog)
    if answer is None:
        return "Не удалось сформировать ответ по результатам поиска."
    return answer


if __name__ == "__main__":
    question = input("Ваш вопрос о курсах: ").strip()
    if question:
        print(run_agent(question))
