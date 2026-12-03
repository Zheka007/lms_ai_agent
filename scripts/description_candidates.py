"""Сохраняет курсы без описания в отдельный файл для подготовки черновиков."""

import json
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

with conn.cursor() as cur:
    cur.execute(
        """
        SELECT c.id, c.fullname, i.full_name, c.level, c.lang
        FROM courses AS c
        JOIN categories AS i ON i.id = c.institute_id
        WHERE NOT c.has_description
        ORDER BY c.id
        """
    )
    rows = cur.fetchall()

conn.close()

candidates = [
    {
        "course_id": course_id,
        "fullname": fullname,
        "category": category,
        "level": level,
        "lang": lang,
    }
    for course_id, fullname, category, level, lang in rows
]

os.makedirs("data", exist_ok=True)
with open("data/description_candidates.json", "w", encoding="utf-8") as file:
    json.dump(candidates, file, ensure_ascii=False, indent=2)

print("Курсов без описания:", len(candidates))
print("Первые пять:")
for course in candidates[:5]:
    print(course["course_id"], course["fullname"])
