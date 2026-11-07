import glob
import json
import re

from bs4 import BeautifulSoup

MIN_LEN = 50


def clean_html(text):
    text = BeautifulSoup(text, "html.parser").get_text(" ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


courses = []
for path in glob.glob("data/raw/courses_*.json"):
    with open(path, encoding="utf-8") as file:
        courses += json.load(file)["courses"]

print("Всего курсов:", len(courses))
print("summary != '':", sum(c["summary"] != "" for c in courses))
print(f"Текст длиннее {MIN_LEN} символов:", sum(len(clean_html(c["summary"])) > MIN_LEN for c in courses))

junk = [c for c in courses if c["summary"] and len(clean_html(c["summary"])) <= MIN_LEN]
print(f"\nМусор: HTML непустой, а текста почти нет — {len(junk)} курсов, первые 10:")
for c in junk[:10]:
    print(repr(c["summary"][:70]), "→", repr(clean_html(c["summary"])))

example = next(c for c in courses if c["id"] == 3498)
print("\nБыло: ", example["summary"][:200])
print("Стало:", clean_html(example["summary"])[:200])
print("shortname:", example["shortname"], "→", clean_html(example["shortname"]))
