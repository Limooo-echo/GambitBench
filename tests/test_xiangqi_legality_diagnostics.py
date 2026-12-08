from io import BytesIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gambitbench.datasets.xiangqi.legality_diagnostics import classify_legality, summarize_legality


class Response(BytesIO):
    status = 200
    headers = {"Content-Type": "text/event-stream"}


class LegalityDiagnosticsTests(unittest.TestCase):
    def test_c2_overall_legality_counts_failures_without_double_counting(self):
        family = "xiangqi-rule-variants"
        rows = [
            {"status": "ok", "answer_kind": "move", "outcome_labels": {"legal": 1}},
            {"status": "invalid", "move_uci": "a0a1", "rule_related_illegal": False},
            {"status": "invalid", "move_uci": "b0e0", "rule_related_illegal": True},
            {"status": "invalid", "error": {"type": "OutputBudgetNoAnswer"}},
            {"status": "invalid", "termination_reason": "final_stage_no_move"},
            {"status": "invalid", "termination_reason": "final_move_timeout"},
            {"status": "invalid", "steps": [{"actor": "agent", "raw_output": ""}]},
            {"status": "invalid", "steps": [{"actor": "agent", "raw_output": "bad"}],
             "termination_reason": "format_error"},
            {"status": "ok", "answer_kind": "no_mate"},
            {"status": "error", "error": {"type": "OutputBudgetNoAnswer"}},
        ]
        summary = summarize_legality(classify_legality(row, family) for row in rows)
        self.assertEqual(summary["overall_legality"]["numerator"], 1)
        self.assertEqual(summary["overall_legality"]["denominator"], 8)
        self.assertEqual(summary["legality_failure_counts"]["illegal_move"], 1)
        self.assertEqual(summary["legality_failure_counts"]["rule_related_illegal"], 1)
        self.assertEqual(summary["legality_failure_counts"]["token_budget_no_answer"], 2)
        self.assertEqual(summary["legality_excluded_counts"]["no_mate_declaration"], 1)
        self.assertEqual(summary["legality_excluded_counts"]["infrastructure_error"], 1)

    def test_h2_classifies_the_failed_decision_not_earlier_legal_moves(self):
        row = {"status": "invalid", "termination_reason": "invalid_or_illegal_uci",
               "steps": [{"actor": "agent", "uci": "a0a1", "is_legal": True},
                         {"actor": "pikafish", "uci": "i9i8", "is_legal": True},
                         {"actor": "agent", "uci": "PARSE_FAIL", "is_legal": False, "raw_output": "bad"}]}
        details = classify_legality(row, "xiangqi-history")
        self.assertEqual((details["category"], details["agent_turn"], details["move_uci"]),
                         ("format_error", 2, None))
