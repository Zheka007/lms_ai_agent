"""Инструменты поиска курсов для будущего RAG-агента.

Файл не вызывает LLM и не изменяет базу. Он предоставляет два инструмента:
1. search_courses — точная фильтрация по полям PostgreSQL;
2. semantic_search — поиск по эмбеддингам через pgvector и HNSW.
"""

import os
from typing import Any

import psycopg
from dotenv import load_dotenv
from sentence_transformers import SentenceTransformer

load_dotenv()

MODEL_NAME = os.getenv(
    "EMBEDDING_MODEL",
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
)


def get_connection():
    return psycopg.connect(
        host=os.getenv("PG_HOST"),
        port=os.getenv("PG_PORT"),
        dbname=os.getenv("PG_DB"),
        user=os.getenv("PG_USER"),
        password=os.getenv("PG_PASSWORD"),
    )


def search_courses(
    *,
    query: str | None = None,
    institute: str | None = None,
    level: str | None = None,
    lang: str | None = None,
    teacher: str | None = None,
    include_archive: bool = False,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Возвращает курсы по структурным фильтрам и словам в названии."""
    limit = max(1, min(limit, 100))
    conditions = ["NOT c.is_archive" if not include_archive else "TRUE"]
    params: list[Any] = []

    if query:
        conditions.append("c.fullname ILIKE %s")
        params.append(f"%{query}%")
    if institute:
        conditions.append("i.full_name ILIKE %s")
        params.append(f"%{institute}%")
    if level:
        conditions.append("c.level ILIKE %s")
        params.append(f"%{level}%")
    if lang:
        conditions.append("c.lang = %s")
        params.append(lang)
    if teacher:
        conditions.append("t.fullname ILIKE %s")
        params.append(f"%{teacher}%")

    sql = f"""
        SELECT DISTINCT c.id, c.fullname, c.shortname, c.url,
                        c.lang, c.level, i.full_name AS institute
        FROM courses AS c
        JOIN categories AS i ON i.id = c.institute_id
        LEFT JOIN course_teachers AS ct ON ct.course_id = c.id
        LEFT JOIN teachers AS t ON t.id = ct.teacher_id
        WHERE {' AND '.join(conditions)}
        ORDER BY c.fullname
        LIMIT %s
    """
    params.append(limit)

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        columns = [column.name for column in cur.description]
        return [dict(zip(columns, row)) for row in cur.fetchall()]


def semantic_search(
    question: str,
    *,
    limit: int = 5,
    model_name: str = MODEL_NAME,
) -> list[dict[str, Any]]:
    """Ищет курсы, близкие к вопросу пользователя по смыслу."""
    if not question.strip():
        raise ValueError("Вопрос для семантического поиска не должен быть пустым")

    limit = max(1, min(limit, 100))
    model = SentenceTransformer(model_name)
    query_vector = model.encode(
        question,
        normalize_embeddings=True,
    ).tolist()

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT c.id, c.fullname, c.shortname, c.url,
                   c.lang, c.level, i.full_name AS institute,
                   e.embedding <=> %s::vector AS distance
            FROM course_embeddings AS e
            JOIN courses AS c ON c.id = e.course_id
            JOIN categories AS i ON i.id = c.institute_id
            WHERE e.model = %s AND NOT c.is_archive
            ORDER BY e.embedding <=> %s::vector
            LIMIT %s
            """,
            (query_vector, model_name, query_vector, limit),
        )
        columns = [column.name for column in cur.description]
        return [dict(zip(columns, row)) for row in cur.fetchall()]


if __name__ == "__main__":
    for course in semantic_search("курсы по машинному обучению", limit=5):
        print(f"{course['distance']:.3f} | {course['id']} | {course['fullname']}")
