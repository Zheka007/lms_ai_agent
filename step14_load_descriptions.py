"""Загружает полный проверенный набор сгенерированных описаний в БД."""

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


generated_ids = {item["course_id"] for item in descriptions}
if len(generated_ids) != len(descriptions):
    raise ValueError("Повторяющиеся course_id в описаниях")
if any(not item.get("description", "").strip() for item in descriptions):
    raise ValueError("Обнаружены пустые описания")
candidate_ids = {item["course_id"] for item in candidates}
if generated_ids != candidate_ids:
    raise ValueError("Набор описаний не совпадает с набором кандидатов")
rows = [
    (item["course_id"], item["description"], item["source"], item["model"])
    for item in descriptions
]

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
    print("Загружено сгенерированных описаний:", len(descriptions))

conn.close()
