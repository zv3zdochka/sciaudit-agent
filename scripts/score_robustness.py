"""Measure verdict, evidence-set and source agreement under input transformations."""

import csv
import json
from collections import defaultdict
from pathlib import Path

from score import ROOT, evaluation_data
from src.paper_loader import index_rows, load_cases
from src.validation import validate_prediction

ROBUSTNESS = ROOT / "data/robustness"


def main():
    gold, _, _ = evaluation_data(ROOT / "data/submission/final_annotations.jsonl",
                                  ROOT / "data/submission/inputs.jsonl")
    originals = index_rows(ROBUSTNESS / "original_predictions.jsonl", "instance_id")
    variants = index_rows(ROBUSTNESS / "predictions.jsonl", "instance_id")
    for inputs, predictions in (("original_inputs.jsonl", originals), ("inputs.jsonl", variants)):
        cases = load_cases(ROBUSTNESS / inputs)
        if predictions.keys() != {case["instance_id"] for case, _ in cases}:
            raise ValueError(f"{inputs}: prediction coverage differs")
        for case, article in cases:
            iid = case["instance_id"]
            validate_prediction(predictions[iid], iid, {b["bid"] for b in article["blocks"]})
    manifest = index_rows(ROBUSTNESS / "manifest.jsonl", "variant_instance_id")
    if manifest.keys() != variants.keys():
        raise ValueError("Manifest and variant keys differ")
    by_transform = defaultdict(list)
    for vid, row in manifest.items():
        iid = row["source_instance_id"]
        initial, variant = originals[iid], variants[vid]
        g = gold[iid]["verdict"]
        by_transform[row["transformation"]].append({
            "source_instance_id": iid, "variant_instance_id": vid, "transformation": row["transformation"],
            "gold_verdict": g, "original_verdict": initial["verdict"], "variant_verdict": variant["verdict"],
            "verdict_unchanged": initial["verdict"] == variant["verdict"],
            "evidence_set_unchanged": set(initial["predicted_eids"]) == set(variant["predicted_eids"]),
            "original_correct": initial["verdict"] == g, "variant_correct": variant["verdict"] == g,
            "original_bids": " ".join(initial["predicted_eids"]), "variant_bids": " ".join(variant["predicted_eids"]),
            "semantic_equivalence_checked": row["semantic_equivalence_checked"],
        })
    if set(by_transform) != {"article_format", "claim_paraphrase"}:
        raise ValueError("Both transformations are required")
    summary = {}
    check_fields = ("verdict_unchanged", "evidence_set_unchanged", "original_correct",
                    "variant_correct", "semantic_equivalence_checked")
    for kind, group in by_transform.items():
        if (len(group) != len(originals) or {r["source_instance_id"] for r in group} != originals.keys()):
            raise ValueError(f"{kind}: exactly one variant per original is required")
        summary[kind] = {"pairs": len(group), **{field: sum(r[field] for r in group) for field in check_fields}}
    rows = [r for group in by_transform.values() for r in group]
    with (ROBUSTNESS / "metrics.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    (ROBUSTNESS / "metrics.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
