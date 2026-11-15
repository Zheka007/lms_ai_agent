"""Загружает сгенерированные и шаблонные описания в отдельную таблицу."""

import json
import os

import psycopg
from dotenv import load_dotenv

load_dotenv()

with open("data/generated_descriptions.json", encoding="utf-8") as file:
    descriptions = json.load(file)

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

conn.close()
