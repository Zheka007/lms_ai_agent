"""Подготовка ответа по найденным курсам."""

import json
import re
from textwrap import shorten
from urllib.parse import quote

ANSWER_SCHEMA = {
    "type": "object",
    "required": ["courses"],
    "properties": {
        "courses": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["id", "evidence"],
                "properties": {
                    "id": {"type": "integer"},
                    "evidence": {"type": "string", "maxLength": 180},
                },
            },
        },
    },
}


def course_for_model(course):
    """Передаёт модели факты, пригодные для обоснования рекомендации."""
    data = {
        key: value for key, value in course.items()
        if key not in {"distance", "search_score", "graph_score"}
    }
    if data.get("description_source") == "generated_draft":
        data.pop("description", None)
    elif data.get("description"):
        data["description"] = shorten(data["description"], width=500, placeholder="…")
    return data


def markdown_text(value):
    return re.sub(r"([\\`*_\[\]<>])", r"\\\1", " ".join(value.split()))


def render_course(course, evidence):
    lines = [f"**{markdown_text(course['fullname'])}**"]
    details = [course.get("institute"), course.get("level")]
    shortname = course.get("shortname")
    if shortname and shortname != course["fullname"]:
        details.append(f"Обозначение в LMS — {shortname}")
    if any(details):
        lines.append(markdown_text(" · ".join(detail for detail in details if detail)))
    teachers = course.get("teachers", [])
    if teachers:
        label = "Преподаватель" if len(teachers) == 1 else "Преподаватели"
        lines.append(f"**{label}** — {markdown_text(', '.join(teachers))}")

    description = " ".join((course.get("description") or "").split())
    draft = course.get("description_source") == "generated_draft"
    if description:
        label = (
            "Предварительное описание (сгенерировано)"
            if draft else "Описание из LMS"
        )
        excerpt = shorten(description, width=650, placeholder="…")
        lines.append(f"**{label}** — {markdown_text(excerpt)}")
    else:
        lines.append("Описание в каталоге отсутствует.")
    excerpt = " ".join(evidence.split())
    if not draft and 0 < len(excerpt) <= 180 and excerpt in description:
        reason = f"Связь с запросом подтверждает описание из LMS — «{excerpt}»."
    else:
        name = " ".join(course["fullname"].split())
        reason = f"Курс подобран по названию «{name}» и сведениям из каталога."
        if draft or not description:
            reason += " Подтверждённые темы занятий в карточке не указаны."
    lines.append(f"**Почему подходит** — {markdown_text(reason)}")

    url = course.get("url") or ""
    if url.startswith(("https://", "http://")):
        address = quote(url, safe=":/?&=#%+@!$*,;~-._")
        lines.append(f"[Открыть курс в LMS]({address})")
    return "\n\n".join(lines)


def render_answer(content, catalog):
    """Форматирует рекомендации только для идентификаторов из результатов поиска."""
    content = (content or "").strip()
    content = re.sub(r"^\x60{3}(?:json)?\s*|\s*\x60{3}$", "", content, flags=re.IGNORECASE)
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("courses"), list):
        return None
    evidence_by_id = {}
    for item in data["courses"]:
        if not isinstance(item, dict):
            continue
        course_id, evidence = item.get("id"), item.get("evidence")
        if type(course_id) is int:
            evidence_by_id.setdefault(course_id, evidence if isinstance(evidence, str) else "")

    blocks = [
        render_course(course, evidence_by_id[course_id])
        for course_id, course in catalog.items()
        if course_id in evidence_by_id
    ]
    if blocks:
        return "\n\n---\n\n".join(blocks)
    if not data["courses"]:
        return "Подходящих курсов по запросу не найдено."
    return None
