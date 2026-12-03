import json
import os

import psycopg
from dotenv import load_dotenv

load_dotenv()

with open("data/raw/categories.json", encoding="utf-8") as file:
    categories = json.load(file)

names = {c["id"]: c["name"] for c in categories}


def full_name(cat):
    ids = cat["path"].split("/")[1:]
    return " / ".join(names[int(cat_id)] for cat_id in ids)


# родители раньше детей, иначе внешний ключ parent_id не пустит вставку
categories.sort(key=lambda c: c["depth"])

rows = [
    (
        c["id"],
        c["parent"] or None,          # 0 в Moodle → NULL в базе
        c["name"],
        full_name(c),
        c["description"] or None,
        c["depth"],
        c["path"],
        c["sortorder"],
        c["coursecount"],
    )
    for c in categories
]

SQL = """
INSERT INTO categories (id, parent_id, name, full_name, description, depth, path, sortorder, coursecount)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (id) DO UPDATE SET
    parent_id   = EXCLUDED.parent_id,
    name        = EXCLUDED.name,
    full_name   = EXCLUDED.full_name,
    description = EXCLUDED.description,
    depth       = EXCLUDED.depth,
    path        = EXCLUDED.path,
    sortorder   = EXCLUDED.sortorder,
    coursecount = EXCLUDED.coursecount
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

cur.execute("SELECT count(*), count(*) FILTER (WHERE parent_id IS NULL) FROM categories")
print("Всего категорий, из них верхнего уровня:", cur.fetchone())

cur.execute("""
    SELECT child.name, parent.name
    FROM categories AS child
    JOIN categories AS parent ON parent.id = child.parent_id
    WHERE child.id = %s
""", (420,))
print("Категория 420 и её родитель:", cur.fetchone())

conn.close()
