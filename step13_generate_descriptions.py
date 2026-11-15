"""Генерирует короткие черновые описания через Groq API."""

import json
import os
import time

from dotenv import load_dotenv
import requests

load_dotenv()

API_LIMIT = int(os.getenv("DESCRIPTION_API_LIMIT", "50"))
MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
api_key = os.getenv("GROQ_API_KEY")
if not api_key:
    raise RuntimeError("В .env не найден GROQ_API_KEY")

with open("data/description_candidates.json", encoding="utf-8") as file:
    candidates = json.load(file)

output_path = "data/generated_descriptions.json"
if os.path.exists(output_path):
    with open(output_path, encoding="utf-8") as file:
        result = json.load(file)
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

    for attempt in range(5):
        response = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": MODEL,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.2,
            },
            timeout=60,
        )
        if response.status_code != 429:
            break
        wait_seconds = 2 ** attempt
        print("Лимит Groq, жду секунд:", wait_seconds)
        time.sleep(wait_seconds)

    if not response.ok:
        if response.status_code == 429:
            print("Лимит Groq пока не отпустил, оставшиеся курсы пойдут в шаблон")
            break
        raise RuntimeError(f"Ошибка Groq API {response.status_code}: {response.text}")
    description = response.json()["choices"][0]["message"]["content"].strip()
    result.append({**course, "description": description, "source": "generated_draft", "model": MODEL})
    with open(output_path, "w", encoding="utf-8") as file:
        json.dump(result, file, ensure_ascii=False, indent=2)
    print(course["course_id"], course["fullname"])
    print("Сохранён курс:", course["course_id"])

print("Сохранено описаний:", len(result))


def make_fallback_description(course):
    """Делает нейтральное описание, когда API временно недоступен."""
    level = course["level"] or ""
    level_text = f" Уровень обучения: {level}." if level else ""
    return (
        f"Курс «{course['fullname']}» относится к учебным дисциплинам "
        f"категории «{course['category']}».{level_text} "
        "Подробная программа курса в исходных данных не указана."
    )


done_ids = {item["course_id"] for item in result}
with open("data/description_candidates.json", encoding="utf-8") as file:
    all_candidates = json.load(file)

for course in all_candidates:
    if course["course_id"] in done_ids:
        continue
    result.append(
        {
            **course,
            "description": make_fallback_description(course),
            "source": "template_fallback",
            "model": None,
        }
    )

with open(output_path, "w", encoding="utf-8") as file:
    json.dump(result, file, ensure_ascii=False, indent=2)

print("Всего описаний после шаблонного дополнения:", len(result))
