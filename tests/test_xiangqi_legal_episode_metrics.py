"""Whole-episode legality conditioning, separate from mean move legality."""
from dataclasses import asdict
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gambitbench.core.checkpoint import atomic_write_json
from gambitbench.datasets.xiangqi import history as h2, rule_variants as c2
from gambitbench.datasets.xiangqi.deadline import FinalMoveTimeout
from gambitbench.datasets.xiangqi.legal_episode_metrics import (
    CONDITIONAL_METRIC, episode_legality_fields, summarize_legal_episodes,
    legal_episode_summary_line,
)
from tests.test_xiangqi_runtime_errors import FixedAgent, dict_fixture, task_fixture, no_engine


def step(legal=True, uci="a0a1", actor="agent"):
    return {"actor": actor, "is_legal": legal, "uci": uci}


def fixture(family, ident, mate, *, illegal=False):
    return {"id":ident,"task_id":ident,"history_mode":"full-state","ruleset":"standard",
            "difficulty":"short","success":mate,"goal_achieved":mate,
            "status":"invalid" if illegal else "ok","steps":[step(not illegal)],
            "mate_within_shortest_steps":mate,"legality_rate":0.0 if illegal else 1.0}


class LegalEpisodeTests(unittest.TestCase):
    def test_whole_trace_gate_is_not_rounded_average_legality(self):
        steps = [step() for _ in range(2000)] + [step(False)]
        self.assertEqual(round(2000/2001, 3), 1.0)
        fields = episode_legality_fields(steps)
        self.assertFalse(fields["all_agent_moves_legal"])
        self.assertEqual(fields["invalid_agent_decision_count"], 1)
        self.assertEqual(fields["agent_decision_count"], 2001)

    def test_only_agent_decisions_count_and_missing_flags_stay_unknown(self):
        self.assertTrue(episode_legality_fields([step(), step(False, actor="pikafish")])["all_agent_moves_legal"])
        self.assertIsNone(episode_legality_fields([])["all_agent_moves_legal"])
        self.assertIsNone(episode_legality_fields([{"actor": "agent"}])["all_agent_moves_legal"])
        self.assertIsNone(episode_legality_fields([step()], status="error")["all_agent_moves_legal"])

    def test_timeout_and_invalid_status_cannot_pass_even_with_an_incomplete_old_trace(self):
        for kwargs in ({"status": "invalid"}, {"termination_reason": "final_move_timeout"}):
            self.assertFalse(episode_legality_fields([step()], **kwargs)["all_agent_moves_legal"])
        for marker in ("TIMEOUT", "PARSE_FAIL", "EMPTY"):
            self.assertFalse(episode_legality_fields([step(True, marker)])["all_agent_moves_legal"])

    def test_rate_uses_legal_episodes_and_keeps_legal_non_mating_failures(self):
        rows = [
            {"success": True, "mate_within_shortest_steps": True, "steps": [step()]},
            {"success": False, "mate_within_shortest_steps": False, "steps": [step()]},
            {"success": False, "mate_within_shortest_steps": False, "steps": [step(False)], "status": "invalid"},
            {"success": False, "steps": [step(False, "TIMEOUT")], "status": "invalid"},
            {"success": None, "steps": [step()], "status": "error"},
        ]
        original = json.dumps(rows, sort_keys=True)
        values = summarize_legal_episodes(rows)
        self.assertEqual(values[CONDITIONAL_METRIC], .5)
        counts = values["all_legal_episodes"]
        self.assertEqual((counts["scorable_count"], counts["all_legal_count"],
                          counts["shortest_mate_all_legal_count"]), (4, 2, 1))
        self.assertEqual(counts["all_legal_coverage"], .5)
        self.assertEqual(json.dumps(rows, sort_keys=True), original)

    def test_no_eligible_or_no_scorable_is_na_not_zero(self):
        for rows in ([], [{"success": False, "steps": [step(False)]}]):
            values = summarize_legal_episodes(rows)
            self.assertIsNone(values[CONDITIONAL_METRIC])
            self.assertIn("N/A", legal_episode_summary_line(values))

    def test_old_average_without_trace_and_unknown_shortest_do_not_become_success(self):
        for row, reason in [
            ({"success": True, "legality_rate": 1.0}, "unknown_legality_count"),
            ({"success": True, "steps": [step()]}, "unknown_shortest_count"),
        ]:
            values = summarize_legal_episodes([row])
            self.assertIsNone(values[CONDITIONAL_METRIC])
            self.assertEqual(values["all_legal_episodes"][reason], 1)
            self.assertIn("known subtotal", legal_episode_summary_line(values))
        known_failure = summarize_legal_episodes([{"success": False, "steps": [step()]}])
        self.assertEqual(known_failure[CONDITIONAL_METRIC], 0.0)








if __name__ == "__main__":
    unittest.main()
