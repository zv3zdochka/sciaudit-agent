"""Reproduce the final API-only comparison from the archived experiments."""

import argparse
import csv
import json
from pathlib import Path

from score import ROOT, evaluate, evaluation_data
from summarize_llm_baselines import parse_prediction
from src.paper_loader import index_rows, read_jsonl

EXPERIMENTS = ROOT / "data/experiments"


def summarize_api(gold, blocks, control):
    root = EXPERIMENTS / "llm_baselines"
    with (root / "summary.csv").open(newline="", encoding="utf-8") as file:
        summaries = [r for r in csv.DictReader(file) if r["service"] == "RouterAI API"]
    results = []
    for row in summaries:
        name = row["run"]
        archive = index_rows(root / "runs" / f"{name}.jsonl", "instance_id")
        predictions = {iid: parse_prediction(r["response"])[0] for iid, r in archive.items()}
        results.append({
            "run": name, "kind": "one_pass_api", "model": row["model"],
            "provider": row["provider"], "reasoning_effort": row["mode"],
            "cost_rub": float(row["recorded_spend_rub"]),
            "median_seconds_per_claim": float(row["response_seconds_median"]),
            "input_tokens": int(row["input_tokens"]), "cached_input_tokens": int(row["cached_input_tokens"]),
            "output_tokens": int(row["output_tokens"]), "tokens": int(row["total_tokens"]),
            "results": evaluate(gold, predictions, blocks, control),
        })
    return results


def summarize_agents(gold, blocks, control):
    root = EXPERIMENTS / "agent_versions"
    results = []
    for name in ("bm25_v1", "table_aware_v2"):
        run = root / name
        manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
        predictions = index_rows(run / "predictions.jsonl", "instance_id")
        trace = list(read_jsonl(run / "stages.jsonl"))
        retry = run / "retry.jsonl"
        if retry.is_file():
            trace.extend(read_jsonl(retry))
        usage = [row["usage"] for row in trace if row.get("status") == "ok" and row.get("usage")]
        scores = evaluate(gold, predictions, blocks, control)
        results.append({
            "run": name, "kind": "project_agent", "model": "deepseek/deepseek-v4-flash", "provider": "StreamLake",
            "reasoning_effort": "low", "cost_rub": sum(u.get("cost") or 0 for u in usage),
            "median_seconds_per_claim": (manifest["all"]["median_request_seconds_per_claim"]
                                         if name == "bm25_v1" else manifest["median_seconds"]),
            "input_tokens": sum(u.get("prompt_tokens") or 0 for u in usage),
            "cached_input_tokens": sum((u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0 for u in usage),
            "output_tokens": sum(u.get("completion_tokens") or 0 for u in usage),
            "tokens": sum(u.get("total_tokens") or 0 for u in usage),
            "results": scores,
        })
    return results


def summarize_codex(gold, blocks, control):
    root = EXPERIMENTS / "codex_cli"
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    predictions = index_rows(root / "predictions.jsonl", "instance_id")
    return {
        "run": "codex_cli", "kind": "codex_cli", "model": manifest["model"], "provider": "Codex CLI / ChatGPT",
        "reasoning_effort": manifest["reasoning_effort"], "cost_rub": None,
        "estimated_cost_usd": manifest["estimated_cost_usd"],
        "median_seconds_per_claim": None,
        **manifest["usage"],
        "results": evaluate(gold, predictions, blocks, control),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=EXPERIMENTS / "final_evaluation")
    parser.add_argument("--without-codex", action="store_true")
    args = parser.parse_args()
    submission = ROOT / "data/submission"
    gold, blocks, control = evaluation_data(submission / "final_annotations.jsonl", submission / "inputs.jsonl")
    results = [*summarize_api(gold, blocks, control), *summarize_agents(gold, blocks, control)]
    if not args.without_codex:
        results.append(summarize_codex(gold, blocks, control))
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "metrics.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n",
                                           encoding="utf-8")
    fields = ("run", "kind", "model", "provider", "reasoning_effort", "cost_rub", "estimated_cost_usd",
              "median_seconds_per_claim", "input_tokens", "cached_input_tokens", "output_tokens", "tokens",
              "claims", "verdict_matches", "verdict_accuracy", "schema_valid", "evidence_hits",
              "evidence_predicted", "evidence_reference", "evidence_precision", "evidence_recall",
              "exact_evidence_sets", "invalid_bid_references", "car_bench_verdict_matches", "car_bench_claims")
    with (args.out / "metrics.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        for row in results:
            all_results = row["results"]["all"]
            car = row["results"]["car_bench"]
            writer.writerow({**row, **all_results, "car_bench_verdict_matches": car["verdict_matches"],
                             "car_bench_claims": car["claims"]})
    print(f"{len(results)} methods scored on {len(gold)} claims; {len(control)} in CAR-bench.")


if __name__ == "__main__":
    main()
