import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from src.agent import review_result, run_agent
from src.paper_loader import load_cases


class AgentTest(unittest.TestCase):
    def test_prediction_only_self_check_keeps_validation_and_logs_missing_reason(self):
        prediction = {
            "instance_id": "demo_01",
            "verdict": "warranted",
            "confidence": 0.9,
            "predicted_eids": ["b003"],
            "issue_tags": [],
            "rationale_short": "Method Z achieved 82.0% accuracy.",
        }
        payload = json.dumps(prediction)
        result = review_result(payload, prediction, "demo_01", {"b003"})
        self.assertEqual(result["prediction"], prediction)
        self.assertEqual(result["response_format"], "prediction_only")
        self.assertIsNone(result["check_reason"])
        with self.assertRaisesRegex(ValueError, "references outside"):
            review_result(payload, prediction, "demo_01", {"b004"})

    def test_self_check_replaces_invalid_draft_reference(self):
        [(case, paper)] = load_cases(Path("data/examples/inputs.jsonl"))
        draft = {
            "instance_id": "demo_01",
            "verdict": "warranted",
            "confidence": 0.8,
            "predicted_eids": ["b999"],
            "issue_tags": [],
            "rationale_short": "Method Z achieved 82.0% accuracy.",
        }
        final = {**draft, "predicted_eids": ["b003"]}
        responses = {
            "claim_analysis": {"checks": ["Dataset A accuracy"], "search_query": "Method Z 82 accuracy Dataset A"},
            "verdict": draft,
            "self_check": {"prediction": final, "check_reason": "The reported value is in Table 1."},
        }
        calls = []

        def complete(stage, prompt):
            calls.append(stage)
            if stage == "self_check":
                self.assertIn("b999", prompt)
                self.assertIn("Table 1", prompt)
            return SimpleNamespace(content=json.dumps(responses[stage]))

        logs = {}
        result = run_agent(
            case, paper, complete, lambda stage, data: logs.update({stage: data}),
            max_context_chars=250_000, top_k=3,
        )
        self.assertEqual(calls, ["claim_analysis", "verdict", "self_check"])
        self.assertEqual(result, final)
        self.assertIn("b003", logs["retrieval"]["selected_bids"])
        self.assertEqual(logs["self_check_result"]["invalid_draft_bids"], ["b999"])
        self.assertEqual(logs["self_check_result"]["changed_fields"], ["predicted_eids"])
