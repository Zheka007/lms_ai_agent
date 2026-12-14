"""Простой GraphRAG по связям курсов, институтов и преподавателей."""

from agent.search import (
    MODEL_NAME,
    get_connection,
    get_embedding_model,
    semantic_search,
    institute_pattern,
    add_course_details,
)


def graph_search(
    question: str,
    *,
    institute: str | None = None,
    teacher: str | None = None,
    level: str | None = None,
    lang: str | None = None,
    limit: int = 5,
) -> list[dict]:
    """Ищет семантические курсы и добавляет связанные с ними курсы."""
    limit = max(1, min(limit, 100))
    seed_limit = max(limit * 3, 10)
    seeds = semantic_search(
        question,
        institute=institute,
        teacher=teacher,
        level=level,
        lang=lang,
        limit=seed_limit,
        include_details=False,
    )
    if not seeds:
        return []

    exact = [seed for seed in seeds if seed.get("exact_title")]
    if len(exact) >= limit:
        return add_course_details(exact[:limit])
    seed_ids = [seed["id"] for seed in seeds]
    model = get_embedding_model(MODEL_NAME)
    query_vector = model.encode(question, normalize_embeddings=True).tolist()

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT c.id, c.fullname, c.shortname, c.url,
                   c.lang, c.level, i.full_name AS institute,
                   e.embedding <=> %s::vector AS distance,
                   CASE WHEN c.institute_id IN (
                       SELECT institute_id FROM courses WHERE id = ANY(%s)
                   ) THEN 1 ELSE 0 END AS same_institute,
                   (
                       SELECT count(*)
                       FROM course_teachers AS ct2
                       WHERE ct2.course_id = c.id
                         AND ct2.teacher_id IN (
                             SELECT teacher_id
                             FROM course_teachers
                             WHERE course_id = ANY(%s)
                         )
                   ) AS shared_teachers,
                   topic_link.shared_topic
            FROM courses AS c
            JOIN categories AS i ON i.id = c.institute_id
            JOIN course_embeddings AS e
              ON e.course_id = c.id AND e.model = %s
            LEFT JOIN course_teachers AS ct ON ct.course_id = c.id
            CROSS JOIN LATERAL (
                SELECT EXISTS (
                    SELECT 1 FROM course_topics candidate
                    JOIN course_topics seed ON seed.topic_id = candidate.topic_id
                    WHERE candidate.course_id = c.id
                      AND seed.course_id = ANY(%s)
                      AND seed.course_id <> c.id
                ) AS shared_topic
            ) AS topic_link
            WHERE NOT c.is_archive
              AND (%s::text IS NULL OR c.level ILIKE %s)
              AND (%s::text IS NULL OR c.lang = %s)
              AND (%s::text IS NULL OR i.full_name ~* %s)
              AND (%s::text IS NULL OR EXISTS (
                  SELECT 1 FROM course_teachers ft JOIN teachers t ON t.id = ft.teacher_id
                  WHERE ft.course_id = c.id AND t.fullname ILIKE %s
              ))
              AND (
                  c.id = ANY(%s)
                  OR topic_link.shared_topic
                  OR
                  c.institute_id IN (SELECT institute_id FROM courses WHERE id = ANY(%s))
                  OR ct.teacher_id IN (SELECT teacher_id FROM course_teachers WHERE course_id = ANY(%s))
              )
            GROUP BY c.id, c.fullname, c.shortname, c.url,
                     c.lang, c.level, i.full_name, e.embedding, topic_link.shared_topic
            ORDER BY distance, c.id
            LIMIT %s
            """,
            (
                query_vector,
                seed_ids,
                seed_ids,
                MODEL_NAME,
                seed_ids,
                level,
                f"%{level}%",
                lang,
                lang,
                institute,
                institute_pattern(institute) if institute else None,
                teacher,
                f"%{teacher}%",
                seed_ids,
                seed_ids,
                seed_ids,
                limit * 10,
            ),
        )
        neighbors = []
        for row in cur.fetchall():
            (
                course_id,
                fullname,
                shortname,
                url,
                lang,
                level,
                institute_name,
                distance,
                same_institute,
                shared_teachers,
                shared_topic,
            ) = row
            score = float(distance)
            score -= min(shared_teachers, 2) * 0.02
            score -= same_institute * 0.03
            if shared_topic:
                score -= 0.04
            neighbors.append(
                {
                    "id": course_id,
                    "fullname": fullname,
                    "shortname": shortname,
                    "url": url,
                    "lang": lang,
                    "level": level,
                    "institute": institute_name,
                    "distance": distance,
                    "graph_score": score,
                }
            )

    candidates = {item["id"]: item for item in seeds}
    for item in neighbors:
        if not candidates.get(item["id"], {}).get("exact_title"):
            candidates[item["id"]] = item
    neighbors = sorted(candidates.values(), key=lambda item: (
        not item.get("exact_title", False),
        item.get("graph_score", item.get("search_score", 0)), item["id"]))

    results = []
    seen = set()
    for result in neighbors:
        if result["id"] not in seen:
            seen.add(result["id"])
            results.append(result)
        if len(results) == limit:
            break
    return add_course_details(results)


if __name__ == "__main__":
    from agent.chat import run_agent

    question = input("Ваш вопрос для GraphRAG: ").strip()
    if question:
        print(run_agent(question, topic_search=graph_search))
