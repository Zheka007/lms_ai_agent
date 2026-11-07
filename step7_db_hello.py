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
