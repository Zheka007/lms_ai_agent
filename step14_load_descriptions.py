"""Загружает сгенерированные и недостающие шаблонные описания в БД."""

import json
import os

import psycopg
from dotenv import load_dotenv

load_dotenv()

with open("data/generated_descriptions.json", encoding="utf-8") as file:
    descriptions = [
        item for item in json.load(file)
        if item.get("source") == "generated_draft"
    ]

with open("data/description_candidates.json", encoding="utf-8") as file:
    candidates = json.load(file)


def make_fallback_description(course):
    level = course["level"] or ""
    level_text = f" Уровень обучения: {level}." if level else ""
    return (
        f"Курс «{course['fullname']}» относится к учебным дисциплинам "
        f"категории «{course['category']}».{level_text} "
        "Подробная программа курса в исходных данных не указана."
    )


generated_ids = {item["course_id"] for item in descriptions}
template_rows = [
    (
        course["course_id"],
        make_fallback_description(course),
        "template_fallback",
        None,
    )
    for course in candidates
    if course["course_id"] not in generated_ids
]

rows = [
    (item["course_id"], item["description"], item["source"], item["model"])
    for item in descriptions
] + template_rows

conn = psycopg.connect(
    host=os.getenv("PG_HOST"),
    port=os.getenv("PG_PORT"),
    dbname=os.getenv("PG_DB"),
    user=os.getenv("PG_USER"),
    password=os.getenv("PG_PASSWORD"),
)

with conn.cursor() as cur:
    cur.executemany(
        """
        INSERT INTO course_descriptions (course_id, description, source, model)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (course_id) DO UPDATE SET
            description = EXCLUDED.description,
            source = EXCLUDED.source,
            model = EXCLUDED.model,
            created_at = now()
        """,
        rows,
    )
    conn.commit()

    cur.execute(
        """
        SELECT source, count(*)
        FROM course_descriptions
        GROUP BY source
        ORDER BY source
        """
    )
    print("Описания в БД:", cur.fetchall())
    print("Сгенерировано Groq:", len(descriptions))
    print("Добавлено шаблонов:", len(template_rows))

conn.close()
