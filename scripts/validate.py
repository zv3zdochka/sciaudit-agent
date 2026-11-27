"""Validate article JSON and the inputs for the annotation stage."""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError


ROOT = Path(__file__).resolve().parents[1]
PDF_PAGE = re.compile(r"\bPDF pp?\.\s*(\d+)(?:[–-](\d+))?")
PDF_SHA256 = re.compile(r"[0-9a-f]{64}")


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


def index_rows(path, key):
    rows = {}
    for row in read_jsonl(path):
        value = row.get(key) if isinstance(row, dict) else None
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{path}: expected a nonempty {key}")
        if value in rows:
            raise ValueError(f"{path}: duplicate {key} {value}")
        rows[value] = row
    return rows


def validate_sources(path):
    sources = index_rows(path, "paper_id")
    if not sources:
        raise ValueError(f"{path}: expected at least one source")
    for paper_id, source in sources.items():
        for field in ("title", "source", "pdf_url", "version", "pdf_sha256"):
            value = source.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{paper_id}: missing {field}")
        authors = source.get("authors")
        if not isinstance(authors, list) or not authors or not all(
            isinstance(author, str) and author.strip() for author in authors
        ):
            raise ValueError(f"{paper_id}: expected nonempty author names")
        for field, minimum in (("pdf_pages", 1), ("year", 1800)):
            value = source.get(field)
            if type(value) is not int or value < minimum:
                raise ValueError(f"{paper_id}: invalid {field}")
        if not PDF_SHA256.fullmatch(source["pdf_sha256"]):
            raise ValueError(f"{paper_id}: invalid PDF SHA-256")
    return sources


def validate_location(instance_id, location, page_count):
    matches = list(PDF_PAGE.finditer(location)) if isinstance(location, str) else []
    if not matches:
        raise ValueError(f"{instance_id}: provide PDF p. N or PDF pp. N–M")
    for match in matches:
        start = int(match[1])
        end = int(match[2] or match[1])
        if not 1 <= start <= end <= page_count:
            raise ValueError(f"{instance_id}: PDF page outside the recorded version")


def validate_inputs(path, input_schema, paper_schema, sources, location_path):
    inputs = index_rows(path, "instance_id")
    locations = index_rows(location_path, "instance_id") if location_path else {}
    if location_path and locations.keys() != inputs.keys():
        raise ValueError(f"{location_path}: instance_id set differs from inputs")

    papers = {}
    counts = Counter()
    for instance_id, row in inputs.items():
        input_schema.validate(row)
        paper_id = row["paper_id"]
        relative_path = Path(row["article_path"])
        paper_path = (ROOT / relative_path).resolve()
        if relative_path.is_absolute() or not paper_path.is_relative_to(ROOT):
            raise ValueError(f"{instance_id}: article_path must stay inside the project")
        if paper_id not in papers:
            paper = validate_paper(paper_path, paper_schema)
            if paper_id != paper["paper_id"]:
                raise ValueError(f"{instance_id}: input and article paper_id differ")
            papers[paper_id] = paper_path, {block["bid"] for block in paper["blocks"]}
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
                expected = {key: source[key] for key in ("authors", "year", "doi") if key in source}
                expected["url"] = source["source"]
                if expected != paper.get("source"):
                    raise ValueError(f"{paper_id}: source metadata differs from the article")
        elif papers[paper_id][0] != paper_path:
            raise ValueError(f"{instance_id}: multiple article_path values for {paper_id}")
        if location_path:
            if row["claim"].keys() - {"text", "claim_type"}:
                raise ValueError(f"{instance_id}: model inputs must contain only claim text and type")
            location_row = locations[instance_id]
            if location_row.keys() != {"instance_id", "source_location"}:
                raise ValueError(f"{instance_id}: unexpected fields in {location_path}")
            validate_location(instance_id, location_row["source_location"], sources[paper_id]["pdf_pages"])
        elif sources and "source_location" in row["claim"]:
            validate_location(instance_id, row["claim"]["source_location"], sources[paper_id]["pdf_pages"])
        counts[paper_id] += 1
    if sources and (counts.keys() != sources.keys() or min(counts.values(), default=0) < 6):
        raise ValueError(f"expected at least six inputs per source, got {dict(counts)}")
    print(f"{len(inputs)} inputs, {len(papers)} articles validated")
    if location_path:
        print(f"{len(locations)} claim locations validated")
    return inputs, {paper_id: bids for paper_id, (_, bids) in papers.items()}


def validate_manual(path, inputs, article_bids):
    schema = Draft202012Validator(read_json(ROOT / "schemas/student_annotation.schema.json"))
    annotations = index_rows(path, "instance_id")
    if annotations.keys() != inputs.keys():
        raise ValueError(f"{path}: instance_id set differs from inputs")
    for instance_id, row in annotations.items():
        schema.validate(row)
        if row["method"] != "manual":
            raise ValueError(f"{instance_id}: expected method=manual")
        evidence = set(row["supporting_eids"])
        if not evidence and row["verdict"] != "insufficient":
            raise ValueError(f"{instance_id}: evidence required for {row['verdict']}")
        paper_id = inputs[instance_id]["paper_id"]
        unknown = evidence - article_bids[paper_id]
        if unknown:
            raise ValueError(f"{instance_id}: unknown block IDs in {paper_id}: {sorted(unknown)}")
    print(f"{len(annotations)} annotations and their evidence references validated")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kind", choices=("paper", "input"), required=True)
    parser.add_argument("--path", type=Path, required=True)
    parser.add_argument("--sources", type=Path, help="Check the full annotation corpus against these sources")
    parser.add_argument("--claim-sources", type=Path, help="Check separate locations and model-only input fields")
    parser.add_argument("--manual", type=Path, help="Check annotation schema, completeness and block references")
    args = parser.parse_args()
    if args.claim_sources and not args.sources:
        parser.error("--claim-sources requires --sources")
    if args.kind == "paper" and (args.sources or args.claim_sources or args.manual):
        parser.error("--sources, --claim-sources and --manual require --kind input")
    paper_schema = Draft202012Validator(read_json(ROOT / "schemas/paper.schema.json"))
    try:
        if args.kind == "paper":
            paper = validate_paper(args.path, paper_schema)
            print(f"{paper['paper_id']}: {len(paper['blocks'])} blocks validated")
        else:
            sources = validate_sources(args.sources) if args.sources else {}
            input_schema = Draft202012Validator(read_json(ROOT / "schemas/claim_input.schema.json"))
            inputs, article_bids = validate_inputs(args.path, input_schema, paper_schema, sources, args.claim_sources)
            if args.manual:
                validate_manual(args.manual, inputs, article_bids)
    except (OSError, ValueError, ValidationError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
