"""Validate model objects and references against the submitted article."""

import json
import re
from functools import cache
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMAS = Path(__file__).resolve().parents[1] / "schemas"


@cache
def validator(name):
    path = SCHEMAS / f"{name}.schema.json"
    return Draft202012Validator(json.loads(path.read_text(encoding="utf-8")))


def validate_paper(paper):
    validator("paper").validate(paper)
    bids = [block["bid"] for block in paper["blocks"]]
    if len(bids) != len(set(bids)):
        raise ValueError(f"{paper['paper_id']}: duplicate bid")


def parse_object(text):
    wrapped = re.fullmatch(r"```(?:json)?[ \t]*\r?\n(.*?)\r?\n```", text.strip(), re.I | re.S)
    try:
        result = json.loads(wrapped[1] if wrapped else text)
    except json.JSONDecodeError as error:
        raise ValueError(f"Model response is not valid JSON: {error.msg}") from error
    if not isinstance(result, dict):
        raise ValueError("Model response must be a JSON object")
    return result


def validate_prediction(prediction, instance_id, allowed_bids=None):
    validator("prediction").validate(prediction)
    if prediction["instance_id"] != instance_id:
        raise ValueError(f"{instance_id}: response instance_id differs")
    if allowed_bids is None:
        return
    unknown = set(prediction["predicted_eids"]) - allowed_bids
    if unknown:
        raise ValueError(f"{instance_id}: references outside the supplied blocks: {sorted(unknown)}")
    if prediction["verdict"] != "insufficient" and not prediction["predicted_eids"]:
        raise ValueError(f"{instance_id}: {prediction['verdict']} requires evidence")
