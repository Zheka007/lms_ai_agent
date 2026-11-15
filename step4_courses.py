import truststore
truststore.inject_into_ssl()

import os
import requests
from dotenv import load_dotenv
import json
from collections import Counter

load_dotenv()
TOKEN = os.getenv("LMS_TOKEN")

API_URL = "https://lms.mai.ru/webservice/rest/server.php"
CATEGORY_ID = 378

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

courses = call_api("core_course_get_courses_by_field", field="category", value=CATEGORY_ID)

with open(f"data/raw/courses_{CATEGORY_ID}.json", "w", encoding='utf-8') as file:
    json.dump(courses, file, ensure_ascii=False, indent=2)

courses_list = courses["courses"]
print("Количество курсов:", len(courses_list))
print("Что пропущено:", courses['warnings']) # warning - [], значит сервер отдал без пропусков
print(json.dumps(courses_list[0], ensure_ascii=False, indent=2))

count_not_null_summary = sum(c['summary'] != '' for c in courses_list)
print("С непустым описанием:", count_not_null_summary)

for c in courses_list:
    if c['summary'] != '':
        print("Полное имя:", c['fullname'])
        print("Описание:", c['summary'])

counter = Counter()
for c in courses_list:
    counter.update(c["enrollmentmethods"])
print(counter)