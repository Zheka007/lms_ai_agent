"""Диагностика слоёв RAG. Базу не изменяет. Отчёт сохраняется локально."""
import json
import time
from pathlib import Path
import numpy as np
from step17_course_search_tools import MODEL_NAME, get_connection, get_embedding_model, semantic_search
from step18_course_agent import MODEL


def main():
    report = {"embedding_model": MODEL_NAME, "agent_model": MODEL}
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT c.id, c.fullname, c.raw, c.summary_text, c.has_description,
                   c.institute_id, cat.path, e.text, e.embedding::text, c.is_archive
            FROM courses c JOIN categories cat ON cat.id=c.category_id
            LEFT JOIN course_embeddings e ON e.course_id=c.id AND e.model=%s
            ORDER BY c.id
        """, (MODEL_NAME,))
        rows = cur.fetchall()
        raw = {}
        for path in Path("data/raw").glob("courses_*.json"):
            for course in json.loads(path.read_text(encoding="utf-8"))["courses"]:
                raw[course["id"]] = course
        report["data"] = {
            "courses": len(rows),
            "raw_courses": len(raw),
            "raw_mismatch": sum(raw.get(r[0]) != r[2] for r in rows),
            "title_mismatch": sum(r[1] != r[2]["fullname"] for r in rows),
            "institute_mismatch": sum(r[5] != int(r[6].split("/")[1]) for r in rows),
            "missing_embeddings": sum(r[7] is None for r in rows),
            "no_substantial_description": sum(not r[4] for r in rows),
        }
        cur.execute("""SELECT count(*) FROM courses c JOIN course_descriptions d ON d.course_id=c.id
                       WHERE NOT c.has_description AND c.summary_text IS NOT NULL
                       AND d.source='generated_draft'""")
        report["short_summary_overrides_generated"] = cur.fetchone()[0]
        cur.execute("SELECT source, count(*) FROM course_descriptions GROUP BY source")
        report["description_sources"] = cur.fetchall()
        cur.execute("SELECT indexdef FROM pg_indexes WHERE tablename='course_embeddings'")
        report["indexes"] = [r[0] for r in cur.fetchall()]

    model = get_embedding_model(MODEL_NAME)
    sample = [r for r in rows if r[7] and not r[9]][::max(1, len(rows)//30)][:30]
    tokens = model.tokenizer([r[7] for r in rows if r[7]], truncation=False,
                             return_length=True, verbose=False)["length"]
    report["max_seq_length"] = model.max_seq_length
    report["truncated_texts"] = sum(n > model.max_seq_length for n in tokens)
    fresh = model.encode([r[7] for r in sample], normalize_embeddings=True)
    saved = np.array([json.loads(r[8]) for r in sample])
    report["embedding_reproduction_min_cosine"] = float(np.min(np.sum(fresh*saved, axis=1)))
    # Точное название: все одинаковые названия считаются правильными.
    # Это проверка восстановления известного объекта, не общая смысловая оценка.
    checks = []
    for row in sample:
        started = time.perf_counter()
        found = semantic_search(row[1], limit=5)
        normalize = lambda text: " ".join(text.lower().replace("ё", "е").split())
        checks.append({"query": row[1], "hit": any(normalize(c["fullname"]) == normalize(row[1]) for c in found),
                       "seconds": time.perf_counter()-started,
                       "results": [{"id": c["id"], "title": c["fullname"]} for c in found]})
    report["known_title_tests"] = checks
    report["known_title_hit_at_5"] = sum(c["hit"] for c in checks)/len(checks)
    path = Path("data/raw/rag_audit.json")
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for key, value in report.items():
        if key not in {"known_title_tests", "indexes"}:
            print(key, value, flush=True)
    print("Report:", path)


if __name__ == "__main__":
    main()
