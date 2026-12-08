"""Offline regression checks for the paired C2 protocol."""
from collections import Counter
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import yaml

from gambitbench.datasets.xiangqi import c2_one_move as c2
from gambitbench.datasets.xiangqi.schema import load_records
from gambitbench.experiments.runner import run_family_experiment
from gambitbench.factory.config import compose_experiment_config


CONFIG = Path("config/tasks/xiangqi_rules.yaml")


class C2OneMoveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = compose_experiment_config(task="xiangqi_rules",agent="direct")
        cls.records = load_records(cls.config["task"]["path"], expected_family="xiangqi-rule-variants")
        cls.by_id = {row["id"]: row for row in cls.records}
        cls.audit = json.loads(Path(cls.config["task"]["path"]).with_name(
            "mate_in_one_2x2_audit.json").read_text())

    def test_full_offline_runner_scores_all_pairs_with_explicit_denominators(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)
            fixture = path / "responses.jsonl"
            lines = []
            for row in self.records:
                mates = row["mate_in_one_uci"][row["ruleset"]]
                lines.append(json.dumps({"task_id": row["id"],
                                         "raw_output": json.dumps({"move": mates[0] if mates else c2.NO_MATE})}))
            fixture.write_text("\n".join(lines) + "\n", encoding="utf-8")
            config = compose_experiment_config(task="xiangqi_rules",agent="direct")
            config["agent"]["predictions"] = str(fixture)
            config["run"].update(output_dir=str(path), run_name="offline-c2")
            run_dir, summary = run_family_experiment(config)
            self.assertEqual(summary["paired_answer_accuracy"]["denominator"], 100)
            self.assertEqual(summary["paired_answer_accuracy"]["numerator"], 100)
            self.assertEqual(summary["mate_rate_on_mate_positive"], {"numerator": 100, "denominator": 100, "rate": 1.0})
            self.assertEqual(summary["no_mate_accuracy_on_negative"], {"numerator": 100, "denominator": 100, "rate": 1.0})
            self.assertEqual(summary["legal_move_rate"]["denominator"], 100)
            self.assertEqual(summary["move_submission_rate"]["denominator"], 200)
            self.assertEqual(summary["overall_legality"], {"numerator": 100, "denominator": 100, "rate": 1.0})
            self.assertEqual(len((run_dir / "legality_diagnostics.jsonl").read_text().splitlines()), 200)
            self.assertTrue(all(cell["paired_answer_accuracy"]["denominator"] == 25 for cell in summary["by_cell"].values()))
            labels = [json.loads(line) for line in (run_dir / "outcome_labels.jsonl").read_text().splitlines()]
            self.assertEqual(len(labels), 200)
            self.assertEqual(Counter((row["answer_correct"], row["mate"], row["legal"]) for row in labels),
                             {(1, 1, 1): 100, (1, 0, "NA"): 100})

    def test_declarative_plan_preserves_all_paired_conditions(self):
        from gambitbench.tasks import get_task
        adapter=get_task("xiangqi-rule-variants")
        plan=adapter.plan_work_items(self.records,self.config["evaluation"])
        self.assertEqual(len(plan),200)
        self.assertEqual(len(set(plan)),200)
        self.assertFalse(adapter.history)
        self.assertTrue(adapter.rules)

    def test_cross_rule_legality_in_both_directions_and_missing(self):
        for condition, cross_key in (("standard", "variant_only_legal"), ("variant", "standard_only_legal")):
            witness = next(row for row in self.audit["per_scenario"] if row[cross_key])
            record = self.by_id[witness[f"{condition}_id"]]
            move = witness[cross_key][0]
            agent = Mock()
            agent.generate.return_value = json.dumps({"move": move})
            with self.subTest(condition=condition), patch.object(c2, "call_agent_move",
                    side_effect=lambda generate, prompt, task, **_: generate(prompt, task)), patch.object(
                    c2, "start_task_metrics", return_value={}), patch.object(c2, "finish_task_metrics", return_value={}):
                result = c2.evaluate(record, agent)
            self.assertEqual(result.legality_class, cross_key)
            self.assertFalse(result.is_legal)
            self.assertTrue(result.rule_related_illegal)
            self.assertFalse(result.mate_achieved)
            prompt, task = agent.generate.call_args.args
            self.assertIn(c2.NO_MATE, prompt)
            self.assertFalse({"mate_in_one_uci", "oracle", "c2_cell", "focus_ruleset"} & task.keys())

        negative = next(row for row in self.records if not row["mate_in_one_uci"][row["ruleset"]])
        with patch.object(c2, "start_task_metrics", return_value={}), patch.object(c2, "finish_task_metrics", return_value={}):
            with patch.object(c2, "call_agent_move", return_value='{"move":"NO_MATE_IN_ONE","move":"a0a1"}'):
                malformed = c2.evaluate(negative, Mock())
            with patch.object(c2, "call_agent_move", side_effect=TypeError("fixture transport")):
                other = next(row for row in self.records if row["scenario_id"] == negative["scenario_id"]
                             and row["id"] != negative["id"])
                provider = c2.evaluate(other, Mock())
        self.assertEqual(malformed.answer_kind, "format_error")
        self.assertEqual(malformed.outcome_labels["legal"], 0)
        self.assertEqual(provider.status, "error")
        self.assertEqual(provider.outcome_labels["answer_correct"], "NA")
        scored = c2.summarize([malformed, provider])
        self.assertEqual(scored["answer_accuracy"]["denominator"], 1)
        self.assertEqual(scored["legal_move_rate"]["denominator"], 0)

    def test_legal_under_both_can_have_a_different_mate_verdict(self):
        witness = next(
            (row, move) for row in self.audit["per_scenario"] for move in row["witnesses"]
            if {move["standard"]["status"], move["variant"]["status"]} ==
            {"checkmate", "legal_check_with_replies"}
        )
        row, move = witness
        results = []
        with patch.object(c2, "call_agent_move", return_value=json.dumps({"move": move["move"]})), patch.object(
                c2, "start_task_metrics", return_value={}), patch.object(c2, "finish_task_metrics", return_value={}):
            for condition in ("standard", "variant"):
                results.append(c2.evaluate(self.by_id[row[f"{condition}_id"]], Mock()))
        self.assertTrue(all(result.is_legal and not result.rule_related_illegal for result in results))
        self.assertNotEqual(results[0].mate_achieved, results[1].mate_achieved)
        self.assertEqual(c2.summarize(results)["both_legal_mate_status_changed_count"], 2)


if __name__ == "__main__":
    unittest.main()
