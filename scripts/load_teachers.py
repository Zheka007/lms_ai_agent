import glob
import json
import os

import psycopg
from dotenv import load_dotenv

load_dotenv()

teachers = {}
for path in glob.glob("data/raw/courses_*.json"):
    with open(path, encoding="utf-8") as file:
        for course in json.load(file)["courses"]:
            for t in course["contacts"]:
                teachers[t["id"]] = t["fullname"]

print("Уникальных преподавателей:", len(teachers))

SQL = """
INSERT INTO teachers (id, fullname)
VALUES (%s, %s)
ON CONFLICT (id) DO UPDATE SET fullname = EXCLUDED.fullname
"""

conn = psycopg.connect(
    host=os.getenv("PG_HOST"),
    port=os.getenv("PG_PORT"),
    dbname=os.getenv("PG_DB"),
    user=os.getenv("PG_USER"),
    password=os.getenv("PG_PASSWORD"),
)
cur = conn.cursor()

cur.executemany(SQL, list(teachers.items()))
conn.commit()

cur.execute("SELECT count(*) FROM teachers")
print("В таблице teachers:", cur.fetchone()[0])

conn.close()
