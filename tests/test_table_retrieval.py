import json
import unittest
from types import SimpleNamespace

from src.agent_v2 import run_agent_v2
from src.table_retrieval import select_context, table_order


class TableRetrievalTest(unittest.TestCase):
    def test_empty_query_expansion_uses_the_claim(self):
        case = {"instance_id": "demo", "claim": {"text": "Method Z reaches 82.4 accuracy."}}
        paper = {
            "title": "Synthetic claim",
            "blocks": [{"bid": "b003", "kind": "table", "text": "Method Z accuracy 82.4"}],
        }
        prediction = {"instance_id": "demo", "verdict": "warranted", "predicted_eids": ["b003"],
                      "confidence": 0.9, "issue_tags": [], "rationale_short": "The table gives 82.4."}
        trace = {}

        def complete(stage, prompt):
            if stage == "claim_analysis":
                raise RuntimeError("RouterAI returned an empty completion")
            return SimpleNamespace(content=json.dumps(prediction))

        result = run_agent_v2(
            case, paper, complete, lambda stage, data: trace.update({stage: data}),
            max_context_chars=30_000, top_k=3,
        )
        self.assertEqual(result, prediction)
        self.assertEqual(trace["claim_analysis_fallback"]["strategy"], "claim_text")
        self.assertFalse(trace["self_check_result"]["expanded"])

    def test_row_evidence_keeps_original_table_id_and_all_rows(self):
        tables = [
            {"bid": "b001", "page": 2, "kind": "table",
             "text": "Method  Accuracy\nModel Z  82.4\nModel X  75.0\nModel Y  78.9"},
            {"bid": "b009", "page": 30, "kind": "table",
             "text": "Method  Weight\nModel Z  42.0\nModel X  12.0"},
        ]
        self.assertEqual(table_order(tables, "Model Z Accuracy 82.4")[0]["bid"], "b001")
        output = select_context(tables, "Model Z Accuracy 82.4", 1000, 3)
        table = next(x for x in output if x["bid"] == "b001")
        self.assertIn("Model Y", table["text"])

    def test_missing_decimal_requests_second_evidence_pass(self):
        case = {"instance_id": "demo", "claim": {"text": "Model Z had 82.4 accuracy."}}
        paper = {
            "title": "Synthetic claim",
            "blocks": [{"bid": "b001", "kind": "text", "text": "Model Z was evaluated."},
                       {"bid": "b003", "kind": "table", "text": "Model Z accuracy 82.4"}],
        }
        draft = {"instance_id": "demo", "verdict": "warranted", "predicted_eids": ["b001"],
                 "confidence": 0.9, "issue_tags": [], "rationale_short": "Model Z was evaluated."}
        final = {**draft, "predicted_eids": ["b003"], "rationale_short": "The table gives 82.4."}
        answers = {"claim_analysis": "Model Z accuracy 82.4", "verdict": json.dumps(draft),
                   "expanded_self_check": json.dumps(final)}
        trace = {}

        def complete(stage, prompt):
            return SimpleNamespace(content=answers.pop(stage))

        result = run_agent_v2(
            case, paper, complete, lambda stage, data: trace.update({stage: data}),
            max_context_chars=30_000, top_k=3,
        )
        self.assertEqual(result, final)
        self.assertFalse(answers)
        self.assertEqual(trace["self_check"]["issues"], ["claim_decimal_missing_from_cited_blocks"])
        self.assertTrue(trace["self_check_result"]["expanded"])
