import truststore
truststore.inject_into_ssl()

import json
import os
import time

import requests
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("LMS_TOKEN")

API_URL = "https://lms.mai.ru/webservice/rest/server.php"
PAUSE = 1     # секунд между запросами
LIMIT = None     # None — все категории

session = requests.Session()


def call_api(function, **params):
    data = {
        "wstoken": TOKEN,
        "wsfunction": function,
        "moodlewsrestformat": "json",
        **params,
    }

    response = session.post(API_URL, data=data, timeout=30)
    result = response.json()

    if isinstance(result, dict) and "exception" in result:
        raise RuntimeError(f"{result['errorcode']}: {result['message']}")

    return result


with open("data/raw/categories.json", encoding="utf-8") as file:
    categories = json.load(file)

todo = [c for c in categories if c["coursecount"] > 0][:LIMIT]

skipped = 0
errors = []
downloaded = 0

for i, cat in enumerate(todo, start=1):
    prefix = f"[{i}/{len(todo)}] {cat['id']}:"
    path = f"data/raw/courses_{cat['id']}.json"

    if os.path.exists(path):
        print(prefix, "уже скачано, пропуск")
        skipped += 1
        continue

    try:
        courses = call_api("core_course_get_courses_by_field", field="category", value=cat["id"])
    except (requests.exceptions.RequestException, RuntimeError) as e:
        print(prefix, "ОШИБКА", e)
        errors.append(cat["id"])
        time.sleep(PAUSE)
        continue

    with open(path, "w", encoding="utf-8") as file:
        json.dump(courses, file, ensure_ascii=False, indent=2)

    downloaded += len(courses["courses"])
    print(prefix, f"{len(courses['courses'])} курсов, warnings: {len(courses['warnings'])}")
    time.sleep(PAUSE)

print("\nКатегорий в списке:", len(todo))
print("Пропущено (уже были):", skipped)
print("С ошибками:", len(errors), errors)
print("Скачано курсов за этот запуск:", downloaded)