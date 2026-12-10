"""Check the project submission and surface incomplete human review metadata."""

import argparse
from pathlib import Path

from score import ROOT, evaluation_data
from src.paper_loader import index_rows
from src.validation import validate_prediction, validator


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data/submission")
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args()
    base = args.data_dir
    gold, bids, _ = evaluation_data(base / "final_annotations.jsonl", base / "inputs.jsonl")
    indexed = {name: index_rows(base / f"{name}.jsonl", "instance_id") for name in (
        "manual", "reviews", "llm_raw", "llm_corrected", "agent_raw", "agent_corrected",
    )}
    for name, rows in indexed.items():
        if rows.keys() != gold.keys():
            parser.error(f"{name}: ID coverage differs")
    for iid, ref in gold.items():
        review = indexed["reviews"][iid]
        validator("review").validate(review)
        for name in ("llm_raw", "agent_raw"):
            validate_prediction(indexed[name][iid], iid, bids[iid])
        for name in ("manual", "llm_corrected", "agent_corrected"):
            row = indexed[name][iid]
            validator("student_annotation").validate(row)
            if row["method"] != name or not set(row["supporting_eids"]) <= bids[iid]:
                parser.error(f"{name}/{iid}: invalid method or article references")
        if (review["author_id"] != ref["annotator_id"]
                or review["reviewer_id"] != ref["reviewer_id"]
                or indexed["manual"][iid]["annotator_id"] != ref["annotator_id"]
                or not review["source_checked"]):
            parser.error(f"{iid}: inconsistent independent review metadata")
        if (ref["review_status"] == "agreed") != review["agreed"]:
            parser.error(f"{iid}: agreement status does not match the review")

    pending = []
    missing = sum(not r["human_minutes"] for r in indexed["agent_corrected"].values())
    if missing:
        pending.append(f"agent_corrected: {missing} review times missing")
    manifest = index_rows(ROOT / "data/robustness/manifest.jsonl", "variant_instance_id")
    unchecked = sum(not r["semantic_equivalence_checked"] for r in manifest.values())
    if unchecked:
        pending.append(f"robustness: {unchecked} variants still need independent equivalence review")
    if not (ROOT / "reports/contributions.md").read_text(encoding="utf-8").strip():
        pending.append("reports/contributions.md is empty")
    print(f"{len(gold)} matched records across raw, corrected, review and final files.")
    for item in pending:
        print(f"Pending: {item}")
    if pending and args.require_complete:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
