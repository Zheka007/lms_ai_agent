"""Локальный RAG-агент для поиска курсов через Ollama и инструменты шага 17."""

import json
import os
import re
from typing import Any

import requests
from dotenv import load_dotenv

from step17_course_search_tools import search_courses, semantic_search

load_dotenv()

MODEL = os.getenv("AGENT_MODEL", "qwen3:8b")
OLLAMA_URL = os.getenv(
    "OLLAMA_URL",
    "http://localhost:11434/v1/chat/completions",
)
MAX_TOOL_ROUNDS = 3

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
                    "limit": {"type": "integer", "minimum": 1, "maximum": 20},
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
                    "limit": {"type": "integer", "minimum": 1, "maximum": 20},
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


def call_model(messages: list[dict[str, Any]], final=False) -> dict[str, Any]:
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
            "options": {"temperature": 0.2, "num_ctx": 4096, "num_predict": 600},
            "stream": False,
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
    messages: list[dict[str, Any]] = [
        {
            "role": "system",
            "content": (
                "Ты помощник по поиску университетских курсов. "
                "Для тематических вопросов используй semantic_search. "
                "Если просят найти конкретный курс, передавай его полное название без изменений в query инструмента search_courses. "
                "Передавай level только если пользователь явно попросил ограничить уровень обучения. "
                "Если в результатах есть курс с запрошенным названием, укажи его и ссылку прежде похожих вариантов. "
                "Институт передавай номером или частью названия. "
                "Не утверждай, что проверил номер курса обучения: такого фильтра нет. "
                "Результаты поиска — кандидаты: проверяй соответствие названий вопросу. "
                "Используй description для уточнения темы. generated_draft — предположение, "
                "не подтверждённая программа курса; явно указывай это. "
                "Если кандидаты не соответствуют вопросу, сообщи об этом. "
                "Отвечай на русском языке. Используй инструменты для поиска, "
                "не выдумывай курсы, характеристики и ссылки. "
                "В ответе указывай название курса, институт и ссылку, если она есть."
            ),
        },
        {"role": "user", "content": question},
    ]

    for _ in range(MAX_TOOL_ROUNDS):
        data = call_model(messages)
        message = data["choices"][0]["message"]
        tool_calls = message.get("tool_calls") or []
        messages.append(message)

        if not tool_calls:
            if not any(item["role"] == "tool" for item in messages):
                messages.append({"role": "user", "content": "Сначала проверь каталог инструментом поиска. Без проверки не перечисляй курсы."})
                continue
            return (message.get("content") or "Не удалось сформировать ответ.").strip()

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

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tool_call.get("id", name),
                    "name": name,
                    "content": json.dumps(result, ensure_ascii=False, default=str),
                }
            )

    if not any(item["role"] == "tool" for item in messages):
        return "Модель не выполнила поиск по каталогу. Подтверждённых результатов нет."
    data = call_model(messages, final=True)
    return (data["choices"][0]["message"].get("content") or "Не удалось сформировать ответ.").strip()


if __name__ == "__main__":
    question = input("Ваш вопрос о курсах: ").strip()
    if question:
        print(run_agent(question))
