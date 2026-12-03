"""Отдельная проверка выбора инструментов, без запуска поиска."""
import json
from pathlib import Path
import requests
from step18_course_agent import MODEL, OLLAMA_URL, TOOLS

QUESTIONS = [
    "Найди курсы по самолетостроению в институте 7",
    "Найди курсы по машинному обучению",
    "Найди курсы по термодинамике в институте 12",
]


def main():
    results = []
    for question in QUESTIONS:
        try:
            response = requests.post(OLLAMA_URL, json={
                "model": MODEL, "tools": TOOLS, "temperature": 0,
                "max_tokens": 256, "stream": False,
                "messages": [
                    {"role": "system", "content": "Для поиска курсов вызови инструмент. Тему передавай отдельно от института. /no_think"},
                    {"role": "user", "content": question},
                ],
            }, timeout=90)
            response.raise_for_status()
            result = response.json()["choices"][0]
        except (requests.RequestException, KeyError, ValueError) as error:
            result = {"error": str(error)}
        results.append({"question": question, "result": result})
        print(json.dumps(results[-1], ensure_ascii=False), flush=True)
    Path("data/raw/agent_probe.json").write_text(
        json.dumps({"model": MODEL, "cases": results}, ensure_ascii=False, indent=2),
        encoding="utf-8")


if __name__ == "__main__":
    main()
