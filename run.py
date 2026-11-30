"""Run the one-pass baseline or multi-step SciAudit agent."""

import argparse
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from jsonschema import ValidationError

from src.agent import run_agent
from src.agent_v2 import run_agent_v2
from src.baseline import run_baseline
from src.paper_loader import load_cases
from src.routerai import MODEL, ROUTE, RouterAI


def run_cases(cases, args, client, log_file):
    def write_event(stage, data):
        event = {
            "instance_id": iid, "paper_id": case["paper_id"],
            "method": args.method, "stage": stage, **data,
        }
        log_file.write(json.dumps(event, ensure_ascii=False) + "\n")
        log_file.flush()

    def complete(stage, prompt):
        if len(prompt) > args.max_context_chars:
            raise ValueError(f"{stage}: prompt exceeds --max-context-chars")
        metadata = {
            "prompt_characters": len(prompt),
            "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        }
        try:
            answer = client.complete(prompt)
        except RuntimeError as error:
            write_event(stage, {**metadata, "status": "error", "error": str(error)})
            raise
        write_event(stage, {
            **metadata, "status": "ok", "model": answer.model, "provider": answer.provider,
            "seconds": answer.seconds, "finish_reason": answer.finish_reason,
            "usage": answer.usage, "response": answer.content,
        })
        return answer

    predictions = []
    for case, paper in cases:
        iid = case["instance_id"]
        write_event("settings", {
            "model": MODEL, "route": ROUTE, "reasoning_effort": args.effort,
            "max_context_chars": args.max_context_chars,
            "top_k": args.top_k if args.method == "agent" else None,
            "agent_version": args.agent_version if args.method == "agent" else None,
            "article_path": case["article_path"],
        })
        try:
            if args.method == "agent":
                agent = run_agent_v2 if args.agent_version == "v2" else run_agent
                result = agent(
                    case, paper, complete, write_event,
                    max_context_chars=args.max_context_chars, top_k=args.top_k,
                )
            else:
                result = run_baseline(
                    case, paper, complete, write_event, max_context_chars=args.max_context_chars,
                )
        except (RuntimeError, ValueError, ValidationError) as error:
            detail = error.message if isinstance(error, ValidationError) else str(error)
            write_event("error", {"error": detail})
            raise ValueError(f"{iid}: {detail}") from None
        predictions.append(result)
    return predictions


def write_predictions(path, predictions):
    # Publish the completed file atomically while keeping any prior run intact.
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent) as temporary:
        for prediction in predictions:
            temporary.write(json.dumps(prediction, ensure_ascii=False) + "\n")
        temporary.flush()
        os.link(temporary.name, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--method", choices=("baseline", "agent"), required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--log", type=Path, help="Defaults to logs/<output stem>.<method>.jsonl")
    parser.add_argument("--agent-version", choices=("v1", "v2"), default="v2")
    parser.add_argument("--effort", choices=("low", "medium", "high"), default="low")
    parser.add_argument("--top-k", type=int, default=12, help="Max article blocks used by the agent")
    parser.add_argument("--max-context-chars", type=int, default=250_000)
    parser.add_argument("--timeout", type=float, default=150.0, help="Seconds per API request")
    args = parser.parse_args()
    log_path = args.log or Path("logs") / f"{args.output.stem}.{args.method}.jsonl"
    if (args.top_k < 1 or args.max_context_chars < 5_000 or not 0 < args.timeout < float("inf")):
        parser.error("Require --top-k >= 1, --max-context-chars >= 5000 and a positive finite --timeout")
    if args.output.resolve() == log_path.resolve():
        parser.error("--output and --log must use separate files")
    if args.output.exists():
        parser.error(f"Output already exists: {args.output}")
    key = os.environ.get("ROUTERAI_API_KEY", "").strip()
    if not key:
        parser.error("Set ROUTERAI_API_KEY in the environment")

    try:
        cases = load_cases(args.input)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("x", encoding="utf-8") as log_file:
            predictions = run_cases(cases, args, RouterAI(key, args.effort, args.timeout), log_file)
        write_predictions(args.output, predictions)
    except (OSError, ValueError, ValidationError) as error:
        detail = error.message if isinstance(error, ValidationError) else str(error)
        parser.exit(1, f"{detail}\n")
    print(f"{len(predictions)} {args.method} prediction(s) written to {args.output}")
    print(f"Stage log: {log_path}")


if __name__ == "__main__":
    main()
