"""Validate article JSON and the inputs for the annotation stage."""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError


ROOT = Path(__file__).resolve().parents[1]
PDF_PAGE = re.compile(r"\bPDF pp?\.\s*(\d+)(?:[–-](\d+))?")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_jsonl(path):
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        try:
            yield json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f"{path}:{number}: {error.msg}") from error


def validate_paper(path, schema):
    paper = read_json(path)
    schema.validate(paper)
    block_ids = [block["bid"] for block in paper["blocks"]]
    if len(block_ids) != len(set(block_ids)):
        raise ValueError(f"{path}: duplicate bid")
    return paper


def validate_inputs(path, input_schema, paper_schema, sources_path):
    sources = {}
    if sources_path:
        for source in read_jsonl(sources_path):
            paper_id = source["paper_id"]
            if paper_id in sources:
                raise ValueError(f"{sources_path}: duplicate paper_id {paper_id}")
            sources[paper_id] = source
        if not sources:
            raise ValueError(f"{sources_path}: expected at least one source")

    inputs = list(read_jsonl(path))
    paper_paths = {}
    ids = set()
    counts = Counter()
    for row in inputs:
        input_schema.validate(row)
        instance_id, paper_id = row["instance_id"], row["paper_id"]
        if instance_id in ids:
            raise ValueError(f"{path}: duplicate instance_id {instance_id}")
        ids.add(instance_id)
        paper_path = (ROOT / row["article_path"]).resolve()
        if not paper_path.is_relative_to(ROOT):
            raise ValueError(f"{instance_id}: article_path must stay inside the project")
        if paper_id not in paper_paths:
            paper = validate_paper(paper_path, paper_schema)
            if paper_id != paper["paper_id"]:
                raise ValueError(f"{instance_id}: input and article paper_id differ")
            paper_paths[paper_id] = paper_path
            if sources:
                if paper_id not in sources:
                    raise ValueError(f"{instance_id}: missing source for {paper_id}")
                source = sources[paper_id]
                pages = [block.get("page") for block in paper["blocks"]]
                if (any(type(page) is not int for page in pages)
                    or sorted(set(pages)) != list(range(1, source["pdf_pages"] + 1))
                    or pages != sorted(pages)):
                    raise ValueError(f"{paper_id}: incomplete or invalid PDF page coverage")
                if source["title"] != paper["title"]:
                    raise ValueError(f"{paper_id}: source title differs from the article title")
        elif paper_paths[paper_id] != paper_path:
            raise ValueError(f"{instance_id}: multiple article_path values for {paper_id}")
        if sources:
            match = PDF_PAGE.search(row["claim"].get("source_location", ""))
            if not match:
                raise ValueError(f"{instance_id}: provide PDF p. N or PDF pp. N–M")
            start = int(match[1])
            end = int(match[2] or match[1])
            if not 1 <= start <= end <= sources[paper_id]["pdf_pages"]:
                raise ValueError(f"{instance_id}: PDF page outside the recorded version")
        counts[paper_id] += 1
    if sources and (counts.keys() != sources.keys() or min(counts.values(), default=0) < 6):
        raise ValueError(f"expected at least six inputs per source, got {dict(counts)}")
    print(f"{len(inputs)} inputs, {len(paper_paths)} articles validated")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kind", choices=("paper", "input"), required=True)
    parser.add_argument("--path", type=Path, required=True)
    parser.add_argument("--sources", type=Path, help="Check the full annotation corpus against these sources")
    args = parser.parse_args()
    paper_schema = Draft202012Validator(read_json(ROOT / "schemas/paper.schema.json"))
    try:
        if args.kind == "paper":
            paper = validate_paper(args.path, paper_schema)
            print(f"{paper['paper_id']}: {len(paper['blocks'])} blocks validated")
        else:
            input_schema = Draft202012Validator(read_json(ROOT / "schemas/claim_input.schema.json"))
            validate_inputs(args.path, input_schema, paper_schema, args.sources)
    except (OSError, ValueError, ValidationError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
