# Архив первых экспериментов

Черновые пробы сохранены для истории. Ранний пример получения токена печатает ответ Moodle, поэтому не выводи его в общий лог.

## step1_token.py

```python
import truststore
truststore.inject_into_ssl()

import requests
from getpass import getpass

LMS_URL = "https://lms.mai.ru"

login = input("Логин от LMS: ")
password = getpass("Пароль: ")

response = requests.post(
    LMS_URL + "/login/token.php",
    data={
        "username": login,
        "password": password,
        "service": "moodle_mobile_app",
    },
)

print("Код ответа:", response.status_code)
print("Ответ сервера:", response.text)
```

## step2_site_info.py

```python
import truststore
truststore.inject_into_ssl()

import os
import requests
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("LMS_TOKEN")

API_URL = "https://lms.mai.ru/webservice/rest/server.php"

response = requests.post(
    API_URL,
    data={
        "wstoken": TOKEN,
        "wsfunction": "core_webservice_get_site_info",
        "moodlewsrestformat": "json",
    },
)

info = response.json()

print(info)

print("Сайт:", info["sitename"])
print("Пользователь:", info["fullname"])
print("Версия Moodle:", info["release"])

allowed = [f["name"] for f in info["functions"]]
print("Можно получить категории:", "core_course_get_categories" in allowed)
print("Можно получить курсы:", "core_course_get_courses_by_field" in allowed)
```

## step4_courses.py

```python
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
```

## step5_clean.py

```python
import glob
import json
import re

from bs4 import BeautifulSoup

MIN_LEN = 50


def clean_html(text):
    text = BeautifulSoup(text, "html.parser").get_text(" ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


courses = []
for path in glob.glob("data/raw/courses_*.json"):
    with open(path, encoding="utf-8") as file:
        courses += json.load(file)["courses"]

print("Всего курсов:", len(courses))
print("summary != '':", sum(c["summary"] != "" for c in courses))
print(f"Текст длиннее {MIN_LEN} символов:", sum(len(clean_html(c["summary"])) > MIN_LEN for c in courses))

junk = [c for c in courses if c["summary"] and len(clean_html(c["summary"])) <= MIN_LEN]
print(f"\nМусор: HTML непустой, а текста почти нет — {len(junk)} курсов, первые 10:")
for c in junk[:10]:
    print(repr(c["summary"][:70]), "→", repr(clean_html(c["summary"])))

example = next(c for c in courses if c["id"] == 3498)
print("\nБыло: ", example["summary"][:200])
print("Стало:", clean_html(example["summary"])[:200])
print("shortname:", example["shortname"], "→", clean_html(example["shortname"]))
```

## step7_db_hello.py

```python
import os

import psycopg
from dotenv import load_dotenv

load_dotenv()

conn = psycopg.connect(
    host=os.getenv("PG_HOST"),
    port=os.getenv("PG_PORT"),
    dbname=os.getenv("PG_DB"),
    user=os.getenv("PG_USER"),
    password=os.getenv("PG_PASSWORD"),
)

cur = conn.cursor()

cur.execute("SELECT version()")
print(cur.fetchone())

cur.execute("SELECT current_user, current_database()")
print(cur.fetchone())

cur.execute("SELECT %s + %s, %s", (2, 3, "привет"))
print(cur.fetchone())

cur.execute("SELECT extname, extversion FROM pg_extension")
print(cur.fetchall())

conn.close()
```
