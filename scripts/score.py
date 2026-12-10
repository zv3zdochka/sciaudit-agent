"""Score prediction JSONL against independently reviewed annotations."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.paper_loader import index_rows, load_cases
from src.validation import validator


def measure(gold, predictions, cases, ids):
    """Count set-based evidence and verdict agreement, including malformed answers."""
    tp = proposed = expected = matches = exact = invalid = valid = 0
    confusion = Counter()
    schema = validator("prediction")
    for iid in ids:
        ref, guess = gold[iid], predictions[iid]
        correct = ref["verdict"]
        verdict = guess.get("verdict")
        if guess.get("instance_id") != iid or not isinstance(verdict, str):
            guess, verdict = {}, None
        valid += schema.is_valid(guess)
        verdict = verdict or "(invalid)"
        matches += verdict == correct
        confusion[(correct, verdict)] += 1
        expected_bids = set(ref["supporting_eids"])
        values = guess.get("predicted_eids")
        guessed_bids = {value for value in values if isinstance(value, str)} if isinstance(values, list) else set()
        tp += len(expected_bids & guessed_bids)
        expected += len(expected_bids)
        proposed += len(guessed_bids)
        invalid += len(guessed_bids - cases[iid])
        exact += expected_bids == guessed_bids and bool(guess)
    return {
        "claims": len(ids), "verdict_matches": matches, "verdict_accuracy": matches / len(ids),
        "schema_valid": valid, "evidence_hits": tp, "evidence_predicted": proposed,
        "evidence_reference": expected, "evidence_precision": tp / proposed if proposed else None,
        "evidence_recall": tp / expected if expected else None,
        "exact_evidence_sets": exact, "invalid_bid_references": invalid,
        "confusion": {f"{a} -> {b}": n for (a, b), n in sorted(confusion.items())},
    }


def evaluation_data(gold_path, input_path):
    gold = index_rows(gold_path, "instance_id")
    cases = load_cases(input_path)
    by_id = {}
    split = []
    for case, article in cases:
        iid = case["instance_id"]
        by_id[iid] = {block["bid"] for block in article["blocks"]}
        if case["paper_id"] == "p16_car_bench":
            split.append(iid)
    if gold.keys() != by_id.keys():
        raise ValueError("Gold and input IDs differ")
    for iid, row in gold.items():
        validator("student_annotation").validate(row)
        if (row["method"] != "final" or row["review_status"] not in {"agreed", "resolved"}
                or not row["reviewer_id"] or row["reviewer_id"] == row["annotator_id"]
                or not set(row["supporting_eids"]) <= by_id[iid]):
            raise ValueError(f"{iid}: invalid final annotation")
    return gold, by_id, split


def evaluate(gold, predictions, cases, control):
    if predictions.keys() != gold.keys():
        raise ValueError("Predictions and gold IDs differ")
    result = {"all": measure(gold, predictions, cases, list(gold))}
    if control:
        result["car_bench"] = measure(gold, predictions, cases, control)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", type=Path, default=ROOT / "data/submission/final_annotations.jsonl")
    parser.add_argument("--inputs", type=Path, default=ROOT / "data/submission/inputs.jsonl")
    parser.add_argument("--pred", type=Path, required=True)
    args = parser.parse_args()
    gold, cases, control = evaluation_data(args.gold, args.inputs)
    predictions = index_rows(args.pred, "instance_id")
    print(json.dumps(evaluate(gold, predictions, cases, control), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
