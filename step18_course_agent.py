"""Локальный RAG-агент для поиска курсов через Ollama и инструменты шага 17."""

import json
import os
from typing import Any

import requests
from dotenv import load_dotenv

from step17_course_search_tools import search_courses, semantic_search

load_dotenv()

MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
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
            "description": "Поиск курсов по смыслу пользовательского запроса.",
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {"type": "string"},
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


def call_model(messages: list[dict[str, Any]]) -> dict[str, Any]:
    response = requests.post(
        OLLAMA_URL,
        headers={"Content-Type": "application/json"},
        json={
            "model": MODEL,
            "messages": messages,
            "tools": TOOLS,
            "temperature": 0.2,
            "stream": False,
        },
        timeout=300,
    )
    response.raise_for_status()
    return response.json()


def run_agent(question: str) -> str:
    """Обрабатывает вопрос пользователя и возвращает ответ с результатами поиска."""
    messages: list[dict[str, Any]] = [
        {
            "role": "system",
            "content": (
                "Ты помощник по поиску университетских курсов. "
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
            return message.get("content", "").strip()

        for tool_call in tool_calls:
            function = tool_call["function"]
            name = function["name"]
            arguments = json.loads(function.get("arguments") or "{}")
            if name not in TOOL_FUNCTIONS:
                result = {"error": f"Неизвестный инструмент: {name}"}
            else:
                result = TOOL_FUNCTIONS[name](**arguments)

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tool_call.get("id", name),
                    "name": name,
                    "content": json.dumps(result, ensure_ascii=False, default=str),
                }
            )

    return "Не удалось завершить поиск за допустимое число шагов."


if __name__ == "__main__":
    question = input("Ваш вопрос о курсах: ").strip()
    if question:
        print(run_agent(question))
