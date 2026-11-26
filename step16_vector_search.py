"""Проверяет семантический поиск по эмбеддингам курсов."""

import os

import psycopg
from dotenv import load_dotenv
from sentence_transformers import SentenceTransformer

load_dotenv()

MODEL_NAME = os.getenv(
    "EMBEDDING_MODEL",
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
)

conn = psycopg.connect(
    host=os.getenv("PG_HOST"),
    port=os.getenv("PG_PORT"),
    dbname=os.getenv("PG_DB"),
    user=os.getenv("PG_USER"),
    password=os.getenv("PG_PASSWORD"),
)

index_name = "course_embeddings_hnsw_384_idx"
model_sql = MODEL_NAME.replace("'", "''")
with conn.cursor() as cur:
    cur.execute(
        "SELECT count(*) FROM course_embeddings WHERE model = %s",
        (MODEL_NAME,),
    )
    embedding_count = cur.fetchone()[0]
    if not embedding_count:
        raise RuntimeError(
            f"Для модели {MODEL_NAME!r} нет эмбеддингов. "
            "Сначала запустите step15_course_embeddings.py."
        )

    cur.execute(
        f"""
        CREATE INDEX IF NOT EXISTS {index_name}
        ON course_embeddings
        USING hnsw ((embedding::vector(384)) vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
        WHERE model = '{model_sql}'
        """,
    )
    conn.commit()

    # Повышает качество поиска во время выполнения запроса.
    cur.execute("SET hnsw.ef_search = 40")

model = SentenceTransformer(MODEL_NAME)
questions = [
    "курсы по машинному обучению и искусственному интеллекту",
    "термодинамика и передача тепла в инженерных системах",
    "математические дисциплины для бакалавриата",
]

for question in questions:
    query_vector = model.encode(question, normalize_embeddings=True).tolist()
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT c.id, c.fullname, c.lang,
                   e.embedding <=> %s::vector AS distance
            FROM course_embeddings AS e
            JOIN courses AS c ON c.id = e.course_id
            WHERE e.model = %s
            ORDER BY e.embedding <=> %s::vector
            LIMIT 5
            """,
            (query_vector, MODEL_NAME, query_vector),
        )
        results = cur.fetchall()

    print(f"\nЗапрос: {question}")
    for course_id, fullname, lang, distance in results:
        print(f"{distance:.3f} | {course_id} | {fullname} | {lang}")

conn.close()
