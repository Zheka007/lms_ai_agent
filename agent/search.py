"""Инструменты поиска курсов для будущего RAG-агента.

Файл не вызывает LLM и не изменяет базу. Он предоставляет два инструмента:
1. search_courses — точная фильтрация по полям PostgreSQL;
2. semantic_search — поиск по эмбеддингам через pgvector и HNSW.
"""

import os
import re
from functools import lru_cache

import psycopg
from dotenv import load_dotenv
from huggingface_hub import snapshot_download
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
        connect_timeout=5,
    )


@lru_cache(maxsize=3)
def get_embedding_model(model_name):
    local_only = os.getenv("EMBEDDING_LOCAL_FILES_ONLY", "0") == "1"
    if local_only and not os.path.isdir(model_name):
        model_name = snapshot_download(model_name, local_files_only=True)
    return SentenceTransformer(
        model_name,
        device=os.getenv("EMBEDDING_DEVICE", "cpu"),
        local_files_only=local_only,
    )


def institute_pattern(value):
    number = re.search(r"\d+", str(value))
    if number:
        return r"№\s*0*" + str(int(number.group())) + r"([^0-9]|$)"
    return re.escape(value.strip())


def search_courses(
    *,
    query: str | None = None,
    institute: str | None = None,
    level: str | None = None,
    lang: str | None = None,
    teacher: str | None = None,
    include_archive: bool = False,
    limit: int = 20,
    exact_title: bool = False,
    include_details: bool = True,
) -> list[dict]:
    """Возвращает курсы по структурным фильтрам и словам в названии."""
    limit = max(1, min(limit, 100))
    conditions = ["TRUE"]
    params = []

    if not include_archive:
        conditions.append("NOT c.is_archive")

    if query:
        if exact_title:
            conditions.append("btrim(regexp_replace(replace(lower(c.fullname), 'ё', 'е'), '\\s+', ' ', 'g')) = %s")
            params.append(" ".join(query.lower().replace("ё", "е").split()))
        else:
            conditions.append("c.fullname ILIKE %s")
            params.append(f"%{query}%")
    if institute:
        conditions.append("i.full_name ~* %s")
        params.append(institute_pattern(institute))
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
        results = []
        for row in cur.fetchall():
            course_id, fullname, shortname, url, lang, level, institute = row
            results.append(
                {
                    "id": course_id,
                    "fullname": fullname,
                    "shortname": shortname,
                    "url": url,
                    "lang": lang,
                    "level": level,
                    "institute": institute,
                }
            )
    return add_course_details(results) if include_details else results


def semantic_search(
    question: str,
    *,
    institute: str | None = None,
    level: str | None = None,
    lang: str | None = None,
    teacher: str | None = None,
    limit: int = 5,
    model_name: str = MODEL_NAME,
    include_details: bool = True,
) -> list[dict]:
    """Ищет курсы, близкие к вопросу пользователя по смыслу."""
    if not question.strip():
        raise ValueError("Вопрос для семантического поиска не должен быть пустым")

    limit = max(1, min(limit, 100))
    exact = search_courses(query=question, institute=institute, level=level,
                           lang=lang, teacher=teacher, limit=limit, exact_title=True,
                           include_details=False)
    for item in exact:
        item["exact_title"] = True
    if len(exact) >= limit:
        return add_course_details(exact) if include_details else exact
    model = get_embedding_model(model_name)
    query_vector = model.encode(
        question,
        normalize_embeddings=True,
    ).tolist()

    with get_connection() as conn, conn.cursor() as cur:
        conditions = ["e.model = %s", "NOT c.is_archive"]
        params: list = [query_vector, question, model_name]

        if institute:
            conditions.append("i.full_name ~* %s")
            params.append(institute_pattern(institute))
        if level:
            conditions.append("c.level ILIKE %s")
            params.append(f"%{level}%")
        if lang:
            conditions.append("c.lang = %s")
            params.append(lang)
        if teacher:
            conditions.append("t.fullname ILIKE %s")
            params.append(f"%{teacher}%")

        params.append(max(50, limit))
        sql = f"""
            SELECT c.id, c.fullname, c.shortname, c.url,
                   c.lang, c.level, i.full_name AS institute,
                   MIN(e.embedding <=> %s::vector) AS distance,
                   ts_rank_cd(to_tsvector('russian', c.fullname),
                              websearch_to_tsquery('russian', %s)) AS lexical_score
            FROM course_embeddings AS e
            JOIN courses AS c ON c.id = e.course_id
            JOIN categories AS i ON i.id = c.institute_id
            LEFT JOIN course_teachers AS ct ON ct.course_id = c.id
            LEFT JOIN teachers AS t ON t.id = ct.teacher_id
            WHERE {' AND '.join(conditions)}
            GROUP BY c.id, c.fullname, c.shortname, c.url,
                     c.lang, c.level, i.full_name
            ORDER BY distance, c.id
            LIMIT %s
            """
        cur.execute(sql, params)
        vector_rows = cur.fetchall()
        lexical_sql = sql.replace("ORDER BY distance, c.id", "ORDER BY lexical_score DESC, distance, c.id")
        cur.execute(lexical_sql, params)
        lexical_rows = cur.fetchall()
        rows = {row[0]: row for row in vector_rows + lexical_rows}
        results = []
        for row in rows.values():
            (
                course_id,
                fullname,
                shortname,
                url,
                lang,
                level,
                institute,
                distance,
                lexical_score,
            ) = row
            results.append(
                {
                    "id": course_id,
                    "fullname": fullname,
                    "shortname": shortname,
                    "url": url,
                    "lang": lang,
                    "level": level,
                    "institute": institute,
                    "distance": distance,
                    "search_score": float(distance) - min(float(lexical_score), 0.3),
                }
            )

        results.sort(key=lambda item: (item["search_score"], item["id"]))
        exact_ids = {item["id"] for item in exact}
        results = exact + [item for item in results if item["id"] not in exact_ids]
    results = results[:limit]
    return add_course_details(results) if include_details else results


def add_course_details(results):
    if not results:
        return results
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT c.id,
                   CASE WHEN c.has_description THEN c.summary_text
                        WHEN d.source = 'generated_draft' THEN d.description
                        ELSE c.summary_text END,
                   CASE WHEN c.has_description THEN 'lms'
                        WHEN d.source = 'generated_draft' THEN 'generated_draft'
                        ELSE 'lms_short' END,
                   ARRAY(
                       SELECT DISTINCT btrim(t.fullname)
                       FROM course_teachers ct
                       JOIN teachers t ON t.id = ct.teacher_id
                       WHERE ct.course_id = c.id AND btrim(t.fullname) <> ''
                       ORDER BY btrim(t.fullname)
                   ) AS teachers
            FROM courses c LEFT JOIN course_descriptions d ON d.course_id=c.id
            WHERE c.id = ANY(%s)
        """, ([item["id"] for item in results],))
        details = {row[0]: row[1:] for row in cur.fetchall()}
    for item in results:
        description, source, teachers = details[item["id"]]
        item["description"] = (description or "")[:1500]
        item["description_source"] = source
        item["teachers"] = teachers
    return results


if __name__ == "__main__":
    for course in semantic_search("курсы по машинному обучению", limit=5):
        print(f"{course['distance']:.3f} | {course['id']} | {course['fullname']}")
