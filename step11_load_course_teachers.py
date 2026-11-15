import glob
import json
import os

import psycopg
from dotenv import load_dotenv

load_dotenv()

pairs = set()
for path in glob.glob("data/raw/courses_*.json"):
    with open(path, encoding="utf-8") as file:
        for course in json.load(file)["courses"]:
            for t in course["contacts"]:
                pairs.add((course["id"], t["id"]))

print("Пар курс–преподаватель:", len(pairs))

SQL = """
INSERT INTO course_teachers (course_id, teacher_id)
VALUES (%s, %s)
ON CONFLICT DO NOTHING
"""

conn = psycopg.connect(
    host=os.getenv("PG_HOST"),
    port=os.getenv("PG_PORT"),
    dbname=os.getenv("PG_DB"),
    user=os.getenv("PG_USER"),
    password=os.getenv("PG_PASSWORD"),
)
cur = conn.cursor()

cur.executemany(SQL, list(pairs))
conn.commit()

cur.execute("SELECT count(*) FROM course_teachers")
print("В таблице course_teachers:", cur.fetchone()[0])

cur.execute("""
    SELECT t.fullname, count(*)
    FROM course_teachers AS ct
    JOIN teachers AS t ON t.id = ct.teacher_id
    GROUP BY t.fullname
    ORDER BY count(*) DESC
    LIMIT 3
""")
print("Больше всего курсов:", cur.fetchall())

cur.execute("""
    SELECT t.fullname
    FROM course_teachers AS ct
    JOIN teachers AS t ON t.id = ct.teacher_id
    WHERE ct.course_id = %s
""", (3498,))
print("Преподаватели курса 3498:", cur.fetchall())

conn.close()
