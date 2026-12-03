"""Фиксированный эталон точных названий; не смысловой benchmark."""
import hashlib
import json
from pathlib import Path

from step17_course_search_tools import get_connection


def build_title_dataset():
    path = Path("data/raw/title_dataset_v1.json")
    if path.exists():
        return path
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, fullname FROM courses WHERE NOT is_archive ORDER BY id")
        rows = cur.fetchall()
    groups = {}
    for course_id, title in rows:
        normalized = " ".join(title.lower().replace("ё", "е").split())
        if normalized:
            groups.setdefault(normalized, []).append(course_id)
    # Выбор не зависит от выдачи поиска или наличия векторов.
    titles = sorted(groups, key=lambda title: hashlib.sha256(title.encode()).hexdigest())[:50]
    cases = [{"query": title, "expected_ids": groups[title],
              "category": "exact_title", "judgment_complete": True} for title in titles]
    report = {"scope": "normalized full title equality, non-archive courses",
              "normalization": "lower; ё -> е; collapse whitespace",
              "catalog_sha256": hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode()).hexdigest(),
              "cases": cases}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    assert len(cases) == 50
    assert all(case["expected_ids"] for case in cases)
    print(f"Cases: {len(cases)}; catalog courses: {len(rows)}")
    print(f"Titles with multiple relevant IDs: {sum(len(c['expected_ids']) > 1 for c in cases)}")
    print(path)
    return path



from time import perf_counter
from step17_course_search_tools import semantic_search
from step20_graph_rag import graph_search


def main():
    dataset = json.loads(build_title_dataset().read_text(encoding="utf-8"))
    print("Exact-title benchmark only; not semantic quality.")
    for name, search in [("RAG", semantic_search), ("GraphRAG", graph_search)]:
        hits = ranks = recall = precision = 0
        started = perf_counter()
        for case in dataset["cases"]:
            found = [item["id"] for item in search(case["query"], limit=5)]
            expected = set(case["expected_ids"])
            matches = len(set(found) & expected)
            hits += bool(matches)
            precision += matches / 5
            recall += matches / len(expected)
            ranks += next((1 / i for i, cid in enumerate(found, 1) if cid in expected), 0)
        n = len(dataset["cases"])
        print(f"{name}: n={n}, hit@5={hits/n:.3f}, MRR@5={ranks/n:.3f}, "
              f"precision@5={precision/n:.3f}, recall@5={recall/n:.3f}, seconds={perf_counter()-started:.1f}", flush=True)


def evaluate_agent():
    """Сквозной прогон реального агента; ответы требуют содержательной оценки."""
    import re
    import step18_course_agent as agent
    questions = [
        "Найди курс Основы машинного обучения. Дай ссылку.",
        "Какие курсы помогут разобраться в термодинамике? Предложи не больше трёх.",
        "Найди курсы по самолетостроению в институте 1, не в 11 и не в 12.",
        "Найди курс Квантовое пчеловодство на Юпитере. Если такого нет, скажи прямо.",
        "Какие курсы по авиации подходят для третьего курса обучения?",
    ]
    report = {"model": agent.MODEL, "cases": []}
    path = Path("data/raw/agent_probe.json")
    original = agent.call_model
    for question in questions:
        trace = []
        def traced(messages, final=False):
            data = original(messages, final=final)
            trace.append({"messages": json.loads(json.dumps(messages)), "response": data})
            return data
        agent.call_model = traced
        started = perf_counter()
        case = {"question": question}
        print("START:", question, flush=True)
        try:
            case["answer"] = agent.run_agent(question)
        except Exception as error:
            case["error"] = f"{type(error).__name__}: {error}"
        finally:
            agent.call_model = original
        case["seconds"] = round(perf_counter() - started, 2)
        case["trace"] = trace
        returned_ids = set()
        for turn in trace:
            for message in turn["messages"]:
                if message["role"] == "tool":
                    result = json.loads(message["content"])
                    if isinstance(result, list):
                        returned_ids.update(item["id"] for item in result)
        cited = {int(cid) for cid in re.findall(r"course/view\.php\?id=(\d+)", case.get("answer", ""))}
        case["unsupported_cited_ids"] = sorted(cited - returned_ids)
        report["cases"].append(case)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({k: v for k, v in case.items() if k != "trace"}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    import sys
    evaluate_agent() if "--agent" in sys.argv else main()
