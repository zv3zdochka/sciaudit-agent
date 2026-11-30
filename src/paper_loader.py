"""Read claims and their complete local article files."""

import json
from pathlib import Path

from src.validation import validate_paper, validator

ROOT = Path(__file__).resolve().parents[1]


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_jsonl(path):
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        try:
            yield json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f"{path}:{number}: {error.msg}") from error


def index_rows(path, key):
    rows = {}
    for number, row in enumerate(read_jsonl(path), 1):
        value = row.get(key) if isinstance(row, dict) else None
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{path}:{number}: expected a nonempty {key}")
        if value in rows:
            raise ValueError(f"{path}:{number}: duplicate {key} {value}")
        rows[value] = row
    return rows


def load_cases(path):
    rows = index_rows(path, "instance_id")
    if not rows:
        raise ValueError(f"{path}: no claims")
    cases = []
    papers = {}
    for iid, row in rows.items():
        validator("claim_input").validate(row)
        relative_path = Path(row["article_path"])
        article_path = (ROOT / relative_path).resolve()
        if relative_path.is_absolute() or not article_path.is_relative_to(ROOT):
            raise ValueError(f"{iid}: article_path must stay inside the project")
        if article_path not in papers:
            papers[article_path] = read_json(article_path)
            validate_paper(papers[article_path])
        paper = papers[article_path]
        if paper["paper_id"] != row["paper_id"]:
            raise ValueError(f"{iid}: input and article paper_id differ")
        cases.append((row, paper))
    return cases
