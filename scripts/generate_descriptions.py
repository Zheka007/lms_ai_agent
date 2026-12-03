"""Генерирует короткие черновые описания через локальный Ollama."""

import json
import os
import sys

from dotenv import load_dotenv
import requests

load_dotenv()

# В Windows названия курсов могут содержать символы, которых нет в cp1251.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# 0 означает обработать все курсы. Ограничение можно задать через .env.
API_LIMIT = int(os.getenv("DESCRIPTION_API_LIMIT", "10"))
MODEL = os.getenv("OLLAMA_MODEL", "qwen3:8b")
OLLAMA_URL = os.getenv(
    "OLLAMA_URL",
    "http://localhost:11434/v1/chat/completions",
)

with open("data/description_candidates.json", encoding="utf-8") as file:
    candidates = json.load(file)

output_path = "data/generated_descriptions.json"
if os.path.exists(output_path):
    with open(output_path, encoding="utf-8") as file:
        # Старые template_fallback не должны снова попадать в файл и БД.
        result = [item for item in json.load(file) if item.get("source") == "generated_draft"]
else:
    result = []

done_ids = {item["course_id"] for item in result}
candidates = [course for course in candidates if course["course_id"] not in done_ids]
if API_LIMIT > 0:
    candidates = candidates[:API_LIMIT]

print("Новых курсов для обработки:", len(candidates))

for course in candidates:
    prompt = (
        "Составь короткое описание университетского курса на русском языке. "
        "За основу возьми название, институт и уровень из полей ниже. "
        "Можно использовать общие общеизвестные сведения о предмете и "
        "осторожно связать предмет с направлением института, но нельзя "
        "придумывать конкретную программу, темы по недоступной программе, "
        "часы, задания, экзамены, преподавателей или фактические свойства "
        "именно этого курса. Не выдавай общие сведения за данные LMS. "
        "Используй формулировки «курс посвящён общей области» или "
        "«может быть полезен для понимания», когда делаешь общий вывод. "
        "Если название слишком короткое и область непонятна, напиши, что "
        "подробная программа курса в исходных данных не указана. "
        "Верни один абзац длиной 2-3 предложения.\n\n"
        f"Название: {course['fullname']}\n"
        f"Категория: {course['category']}\n"
        f"Уровень: {course['level'] or 'не указан'}"
    )

    response = requests.post(
        OLLAMA_URL,
        headers={"Content-Type": "application/json"},
        json={
            "model": MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.2,
            "stream": False,
        },
        timeout=300,
    )
    if not response.ok:
        raise RuntimeError(f"Ошибка Ollama API {response.status_code}: {response.text}")
    description = response.json()["choices"][0]["message"]["content"].strip()
    result.append({**course, "description": description, "source": "generated_draft", "model": None})
    with open(output_path, "w", encoding="utf-8") as file:
        json.dump(result, file, ensure_ascii=False, indent=2)
    print(course["course_id"], course["fullname"])
    print("Сохранён курс:", course["course_id"])

with open(output_path, "w", encoding="utf-8") as file:
    json.dump(result, file, ensure_ascii=False, indent=2)

print("Сохранено сгенерированных описаний:", len(result))
print("Оставшиеся курсы будут обработаны при следующем запуске.")
