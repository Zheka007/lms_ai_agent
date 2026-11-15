import glob
import json
import os
import re
from datetime import datetime, timezone

import psycopg
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from psycopg.types.json import Jsonb

load_dotenv()

MIN_LEN = 50
LEVELS = ["Бакалавриат", "Магистратура", "Аспирантура", "Специалитет"]


def clean_html(text):
    text = BeautifulSoup(text, "html.parser").get_text(" ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def detect_lang(text):
    cyr = len(re.findall(r"[а-яё]", text, re.IGNORECASE))
    lat = len(re.findall(r"[a-z]", text, re.IGNORECASE))
    return "en" if lat > cyr else "ru"


with open("data/raw/categories.json", encoding="utf-8") as file:
    categories = {c["id"]: c for c in json.load(file)}

courses = []
for path in glob.glob("data/raw/courses_*.json"):
    with open(path, encoding="utf-8") as file:
        courses += json.load(file)["courses"]


def make_row(c):
    path_ids = [int(i) for i in categories[c["categoryid"]]["path"].split("/")[1:]]
    path_names = " / ".join(categories[i]["name"] for i in path_ids)

    text = clean_html(c["summary"])
    level = next((lv for lv in LEVELS if lv in path_names), None)
    credits = re.search(r"\((\d+)\s*з\.\s?е\.\)", c["summary"])
    image = c["overviewfiles"][0]["timemodified"] if c["overviewfiles"] else None

    return (
        c["id"],
        c["categoryid"],
        path_ids[0],
        c["fullname"],
        clean_html(c["shortname"]),
        c["summary"] or None,
        text or None,
        len(text) > MIN_LEN,
        f"https://lms.mai.ru/course/view.php?id={c['id']}",
        c["enrollmentmethods"],                     # list → TEXT[] (psycopg сам)
        level,
        "Архив" in path_names,
        int(credits.group(1)) if credits else None,
        detect_lang(c["fullname"] + " " + text),
        datetime.fromtimestamp(image, timezone.utc) if image else None,
        Jsonb(c),                                   # dict → JSONB
    )


rows = [make_row(c) for c in courses]
print("Курсов подготовлено:", len(rows))

SQL = """
INSERT INTO courses (id, category_id, institute_id, fullname, shortname,
                     summary_html, summary_text, has_description, url, enrollment_methods,
                     level, is_archive, credits, lang, image_modified, raw)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (id) DO UPDATE SET
    category_id        = EXCLUDED.category_id,
    institute_id       = EXCLUDED.institute_id,
    fullname           = EXCLUDED.fullname,
    shortname          = EXCLUDED.shortname,
    summary_html       = EXCLUDED.summary_html,
    summary_text       = EXCLUDED.summary_text,
    has_description    = EXCLUDED.has_description,
    url                = EXCLUDED.url,
    enrollment_methods = EXCLUDED.enrollment_methods,
    level              = EXCLUDED.level,
    is_archive         = EXCLUDED.is_archive,
    credits            = EXCLUDED.credits,
    lang               = EXCLUDED.lang,
    image_modified     = EXCLUDED.image_modified,
    raw                = EXCLUDED.raw,
    loaded_at          = now()
"""

conn = psycopg.connect(
    host=os.getenv("PG_HOST"),
    port=os.getenv("PG_PORT"),
    dbname=os.getenv("PG_DB"),
    user=os.getenv("PG_USER"),
    password=os.getenv("PG_PASSWORD"),
)
cur = conn.cursor()

cur.executemany(SQL, rows)
conn.commit()

cur.execute("""
    SELECT count(*),
           count(*) FILTER (WHERE has_description),
           count(*) FILTER (WHERE is_guest),
           count(*) FILTER (WHERE is_self),
           count(*) FILTER (WHERE credits IS NOT NULL),
           count(*) FILTER (WHERE lang = 'en'),
           count(*) FILTER (WHERE is_archive)
    FROM courses
""")
print("всего, с описанием, guest, self, с з.е., en, архив:", cur.fetchone())

cur.execute("SELECT level, count(*) FROM courses GROUP BY level ORDER BY count(*) DESC")
print("По уровню:", cur.fetchall())

cur.execute("""
    SELECT c.fullname, i.name, c.enrollment_methods, c.is_guest, c.lang, c.raw->>'categoryname'
    FROM courses AS c
    JOIN categories AS i ON i.id = c.institute_id
    WHERE c.id = %s
""", (3498,))
print("Курс 3498:", cur.fetchone())

conn.close()
