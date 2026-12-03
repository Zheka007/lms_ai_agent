"""Считает эмбеддинги курсов и сохраняет их в pgvector."""

import os

import psycopg
from dotenv import load_dotenv
from sentence_transformers import SentenceTransformer

load_dotenv()

MODEL_NAME = os.getenv(
    "EMBEDDING_MODEL",
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
)
BATCH_SIZE = 128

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
        SELECT c.id, c.fullname, i.full_name, c.summary_text,
               d.description, d.source,
               COALESCE(string_agg(DISTINCT t.fullname, ', '), '') AS teachers
        FROM courses AS c
        JOIN categories AS i ON i.id = c.institute_id
        LEFT JOIN course_descriptions AS d ON d.course_id = c.id
        LEFT JOIN course_teachers AS ct ON ct.course_id = c.id
        LEFT JOIN teachers AS t ON t.id = ct.teacher_id
        GROUP BY c.id, c.fullname, i.full_name, c.summary_text,
                 d.description, d.source
        ORDER BY c.id
        """
    )
    rows = cur.fetchall()

model = SentenceTransformer(MODEL_NAME)
texts = []
course_ids = []

for course_id, fullname, category, summary_text, description, source, teachers in rows:
    if summary_text and len(summary_text.strip()) > 50:
        text = f"Название: {fullname}\nКатегория: {category}\nОписание: {summary_text}"
    elif source == "generated_draft" and description:
        text = f"Название: {fullname}\nКатегория: {category}\nОписание: {description}"
    else:
        text = f"Название: {fullname}\nКатегория: {category}"
    text += f"\nTeachers: {teachers}"
    course_ids.append(course_id)
    texts.append(text)

vectors = model.encode(
    texts,
    batch_size=BATCH_SIZE,
    show_progress_bar=True,
    normalize_embeddings=True,
)

with conn.cursor() as cur:
    for course_id, text, vector in zip(course_ids, texts, vectors):
        cur.execute(
            """
            INSERT INTO course_embeddings (course_id, model, text, embedding)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (course_id, model) DO UPDATE SET
                text = EXCLUDED.text,
                embedding = EXCLUDED.embedding,
                created_at = now()
            """,
            (course_id, MODEL_NAME, text, vector.tolist()),
        )
conn.commit()

print("Эмбеддингов сохранено:", len(vectors))
print("Размерность вектора:", len(vectors[0]))
conn.close()
