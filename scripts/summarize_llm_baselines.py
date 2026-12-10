"""Rebuild the comparison tables and verify archived prompt variants offline."""

import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path
from statistics import median
from zipfile import ZipFile

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
EXPERIMENT = ROOT / "data/experiments/llm_baselines"
BLOCK_START = re.compile(r"^\[(b\d+)\] PDF p\. \d+ \| ", re.MULTILINE)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def prompt_variant(full, row):
    """Recover the text from the experiment archive and the recorded context choices."""
    if row.get("transport") == "full_article_before_claim":
        header, claim_and_article = full.split("\ninstance_id: ", 1)
        claim, article = claim_and_article.split("\n\nСтатья: ", 1)
        article = article.rstrip("\n")
        prefix = f"{header}\nСтатья: {article}\n\n"
        return f"{prefix}instance_id: {claim}\n", prefix, "article_first"

    if row.get("selected_bids"):
        blocks = list(BLOCK_START.finditer(full))
        block_ends = [block.start() for block in blocks[1:]] + [len(full)]
        by_bid = {
            block[1]: full[block.start():end]
            for block, end in zip(blocks, block_ends, strict=True)
        }
        selected = set(row["selected_bids"])
        ordered = [bid for bid in by_bid if bid in selected]
        if ordered != row["selected_bids"]:
            raise ValueError(f"Missing or reordered MiMo blocks for {row['instance_id']}")
        prefix = full[:blocks[0].start()]
        return prefix + "".join(by_bid[bid] for bid in ordered), None, "bm25_subset"

    return full, None, "claim_first"


def parse_prediction(text):
    try:
        prediction = json.loads(text)
        status = "plain_json"
    except json.JSONDecodeError:
        unwrapped = re.sub(r"^\s*(?:```(?:json)?\s*|JSON\n)", "", text, flags=re.IGNORECASE)
        try:
            prediction = json.loads(unwrapped.strip().removesuffix("```").strip())
            status = "wrapped_json"
        except json.JSONDecodeError:
            return {}, "unparsed"
    return (prediction, status) if isinstance(prediction, dict) else ({}, "non_object")


def prediction_row(run, row, claim, reference, bids, validator, rates, prompt_info):
    prediction, parse_status = parse_prediction(row["response"])
    refs = prediction.get("predicted_eids")
    refs = {bid for bid in refs if isinstance(bid, str)} if isinstance(refs, list) else set()
    manual_refs = set(reference["supporting_eids"])
    verdict = prediction.get("verdict")
    id_match = prediction.get("instance_id") == row["instance_id"]
    usage = row.get("usage") or {}
    prompt_usage = usage.get("prompt_tokens_details") or {}
    completion_usage = usage.get("completion_tokens_details") or {}
    input_tokens = usage.get("prompt_tokens")
    output_tokens = usage.get("completion_tokens")
    cached_tokens = prompt_usage.get("cached_tokens")
    rate = rates.get(row.get("model"))
    uncached_cost = (
        input_tokens * rate["input"] + output_tokens * rate["output"]
        if rate and input_tokens is not None and output_tokens is not None else None
    )
    indicator = row.get("reasoning_indicator") or ""
    visible_seconds = re.fullmatch(r"Thought for (\d+(?:\.\d+)?) seconds?", indicator)
    return {
        "run": run,
        "instance_id": row["instance_id"],
        "paper_id": claim["paper_id"],
        "claim_type": claim["claim"]["claim_type"],
        "service": row["service"],
        "model": row.get("model", "DeepSeek (web UI)"),
        "provider": row.get("provider"),
        "provider_route": rate["route"] if rate else None,
        "mode": row.get("reasoning_effort") or row.get("mode"),
        "manual_verdict": reference["verdict"],
        "predicted_verdict": verdict,
        "prediction_format": parse_status,
        "schema_valid": int(validator.is_valid(prediction)),
        "instance_id_match": int(id_match),
        "verdict_agreement": int(id_match and verdict == reference["verdict"]),
        "evidence_overlap": int(id_match and bool(refs & manual_refs)),
        "evidence_exact_match": int(id_match and bool(prediction) and refs == manual_refs),
        "invalid_bid_count": len(refs - bids),
        "invalid_bids": " ".join(sorted(refs - bids)),
        **prompt_info,
        "visible_truncation_warning": row.get("visible_truncation_warning"),
        "finish_reason": row.get("finish_reason"),
        "retry_logged": int("submission_retry" in row),
        "response_seconds": row.get("seconds"),
        "web_reasoning_indicator": row.get("reasoning_indicator"),
        "web_reasoning_seconds": float(visible_seconds[1]) if visible_seconds else None,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": usage.get("total_tokens"),
        "cached_input_tokens": cached_tokens,
        "cache_write_tokens": prompt_usage.get("cache_write_tokens"),
        "cache_hit_share": cached_tokens / input_tokens if input_tokens and cached_tokens is not None else None,
        "reasoning_tokens": completion_usage.get("reasoning_tokens"),
        "cost_rub": usage.get("cost"),
        "estimated_uncached_cost_rub": uncached_cost,
    }


def summarize_run(rows, failed_attempts):
    first = rows[0]
    count = len(rows)
    summary = {
        key: first[key] for key in ("run", "service", "model", "provider", "provider_route", "mode")
    }
    summary.update(
        responses=count,
        verdict_agreements=sum(row["verdict_agreement"] for row in rows),
        verdict_agreement_rate=sum(row["verdict_agreement"] for row in rows) / count,
        plain_json=sum(row["prediction_format"] == "plain_json" for row in rows),
        schema_valid=sum(row["schema_valid"] for row in rows),
        evidence_overlaps=sum(row["evidence_overlap"] for row in rows),
        evidence_exact_matches=sum(row["evidence_exact_match"] for row in rows),
        invalid_bid_references=sum(row["invalid_bid_count"] for row in rows),
        bm25_contexts=sum(row["prompt_variant"] == "bm25_subset" for row in rows),
        visible_truncation_warnings=sum(row["visible_truncation_warning"] is True for row in rows),
        retries_logged=sum(row["retry_logged"] for row in rows),
        failed_api_attempts=len(failed_attempts),
    )
    for key in (
        "input_tokens", "output_tokens", "total_tokens", "cached_input_tokens",
        "cache_write_tokens", "reasoning_tokens", "cost_rub", "estimated_uncached_cost_rub",
    ):
        values = [row[key] for row in rows if row[key] is not None]
        summary[key] = sum(values) if values else None
        if key == "reasoning_tokens":
            summary["reasoning_tokens_observed"] = len(values)
    cached = summary["cached_input_tokens"]
    summary["cache_hit_share"] = cached / summary["input_tokens"] if cached is not None else None
    failures_billed = [
        attempt["usage"]["cost"] for attempt in failed_attempts
        if attempt["usage"] and attempt["usage"].get("cost") is not None
    ]
    summary["failed_attempt_cost_rub"] = sum(failures_billed) if failures_billed else None
    measured = summary["cost_rub"]
    summary["recorded_spend_rub"] = measured + sum(failures_billed) if measured is not None else None
    for key in ("response_seconds", "web_reasoning_seconds"):
        seconds = [row[key] for row in rows if row[key] is not None]
        summary[f"{key}_observed"] = len(seconds)
        summary[f"{key}_median"] = median(seconds) if seconds else None
        summary[f"{key}_min"] = min(seconds) if seconds else None
        summary[f"{key}_max"] = max(seconds) if seconds else None
    return summary


def inspect_prompt(row, full, api):
    prompt, prefix, variant = prompt_variant(full, row)
    checksum = sha256(prompt)
    if row.get("prompt_sha256", checksum) != checksum:
        raise ValueError(f"Recorded prompt hash differs for {row['instance_id']}")
    prefix_hash = sha256(prefix) if prefix else None
    if row.get("article_prefix_sha256", prefix_hash) != prefix_hash:
        raise ValueError(f"Recorded article-prefix hash differs for {row['instance_id']}")
    chars = len(prompt) if api else len(prompt.encode("utf-16-le")) // 2
    if chars != row["prompt_characters"]:
        raise ValueError(f"Prompt length differs for {row['instance_id']}: {chars}")
    blocks = len(BLOCK_START.findall(prompt))
    full_blocks = len(BLOCK_START.findall(full))
    if (blocks != row.get("blocks_in_context", blocks)
            or full_blocks != row.get("paper_blocks", full_blocks)):
        raise ValueError(f"Context block counts differ for {row['instance_id']}")
    return {
        "transport": row.get("transport"),
        "prompt_variant": variant,
        "prompt_characters": chars,
        "prompt_character_unit": "codepoints" if api else "utf16",
        "context_blocks": blocks,
        "full_prompt_blocks": full_blocks,
        "prompt_body_sha256": checksum,
        "article_prefix_sha256": prefix_hash,
    }


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompt", nargs=2, metavar=("RUN", "INSTANCE_ID"),
                        help="Write the archived prompt body to stdout")
    args = parser.parse_args()

    claims = {row["instance_id"]: row for row in read_jsonl(ROOT / "data/submission/inputs.jsonl")}
    manual = {row["instance_id"]: row for row in read_jsonl(ROOT / "data/submission/manual.jsonl")}
    validator = Draft202012Validator(read_json(ROOT / "schemas/prediction.schema.json"))
    rates = {row["model"]: row for row in read_json(EXPERIMENT / "rates.json")["providers"].values()}
    papers = {
        path: {block["bid"] for block in read_json(ROOT / path)["blocks"]}
        for path in {claim["article_path"] for claim in claims.values()}
    }
    if claims.keys() != manual.keys() or len(claims) != 36:
        raise ValueError("The archive requires the 36 claims and matching manual annotations")

    with ZipFile(EXPERIMENT / "prompts/full_prompts.zip") as archive:
        if sorted(archive.namelist()) != sorted(f"{iid}.txt" for iid in claims):
            raise ValueError("Prompt archive and input IDs differ")
        prompts = {iid: archive.read(f"{iid}.txt").decode("utf-8") for iid in claims}
    for iid, prompt in prompts.items():
        expected = f"instance_id: {iid}\nУтверждение: {claims[iid]['claim']['text']}\n\nСтатья: "
        prompt_bids = set(BLOCK_START.findall(prompt))
        if expected not in prompt or prompt_bids != papers[claims[iid]["article_path"]]:
            raise ValueError(f"Claim or full-context block IDs differ for {iid}")

    if args.prompt:
        run, iid = args.prompt
        path = EXPERIMENT / "runs" / f"{run}.jsonl"
        if not path.is_file() or path.parent != EXPERIMENT / "runs":
            parser.error(f"Unknown run: {run}")
        records = {row["instance_id"]: row for row in read_jsonl(path)}
        if iid not in records:
            parser.error(f"Unknown instance in {run}: {iid}")
        prompt, _, _ = prompt_variant(prompts[iid], records[iid])
        sys.stdout.write(prompt)
        return

    attempts = {}
    for path in sorted((EXPERIMENT / "events").glob("*_attempts.jsonl")):
        for row in read_jsonl(path):
            run = f"{path.stem.removesuffix('_attempts')}_{row['effort']}"
            attempts.setdefault(run, []).append(row)

    summaries = []
    predictions = []
    for path in sorted((EXPERIMENT / "runs").glob("*.jsonl")):
        records = read_jsonl(path)
        ids = [row["instance_id"] for row in records]
        expected_count = 4 if path.stem == "deepseek_web" else len(claims)
        if len(ids) != expected_count or len(set(ids)) != len(ids) or not set(ids) <= claims.keys():
            raise ValueError(f"Unexpected coverage or duplicate IDs in {path.name}")
        run_rows = []
        for row in records:
            iid = row["instance_id"]
            api = row["service"] == "RouterAI API"
            if api and (not row.get("usage") or row.get("seconds") is None or row["model"] not in rates):
                raise ValueError(f"Missing API measurements for {path.stem}/{iid}")
            claim = claims[iid]
            info = inspect_prompt(row, prompts[iid], api)
            run_rows.append(prediction_row(
                path.stem, row, claim, manual[iid], papers[claim["article_path"]], validator, rates, info
            ))
        predictions.extend(run_rows)
        summaries.append(summarize_run(run_rows, attempts.pop(path.stem, [])))
    if attempts or len(summaries) != 16 or len(predictions) != 544:
        raise ValueError("Experiment files do not match the recorded run inventory")
    write_csv(EXPERIMENT / "predictions.csv", predictions)
    write_csv(EXPERIMENT / "summary.csv", summaries)
    print(f"{len(summaries)} runs, {len(predictions)} responses verified")


if __name__ == "__main__":
    main()
