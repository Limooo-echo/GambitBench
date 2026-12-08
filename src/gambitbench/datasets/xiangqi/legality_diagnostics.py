"""Episode-level legality and mutually exclusive failure causes."""
from collections import Counter
from dataclasses import asdict, is_dataclass
import re

from gambitbench.core.checkpoint import atomic_write_jsonl
from .outcome_labels import task_outcome_labels


FAMILIES = {
    "xiangqi-mate-in-one": "d3", "xiangqi-history": "h2",
    "xiangqi-rule-variants": "c2", "xiangqi-multimodal": "m2",
}
FAILURES = (
    "illegal_move", "rule_related_illegal", "token_budget_no_answer",
    "final_move_timeout", "no_final_answer", "format_error", "other_invalid",
)
UCI = re.compile(r"[a-i][0-9][a-i][0-9]", re.I)


def classify_legality(record, family):
    row = asdict(record) if is_dataclass(record) else record
    task = FAMILIES[family]
    steps = [step for step in (row.get("steps") or []) if step.get("actor") == "agent"]
    last = steps[-1] if steps else {}
    submitted = row.get("move_uci") or row.get("agent_uci") or last.get("uci")
    move = submitted if isinstance(submitted, str) and UCI.fullmatch(submitted) else None
    reason = row.get("termination_reason")
    error = row.get("error") or {}
    ruleset = row.get("ruleset")
    mode = row.get("history_mode") or row.get("input_mode") or row.get("mode")
    label = (row.get("outcome_labels") or {}).get("legal")
    if label is None:
        label = task_outcome_labels(row, task=task)["legal"]

    if row.get("status") == "error":
        category = "infrastructure_error"
    elif task == "c2" and row.get("answer_kind") == "no_mate":
        category = "no_mate_declaration"
    elif reason == "final_stage_no_move" or error.get("type") == "OutputBudgetNoAnswer":
        category = "token_budget_no_answer"
    elif reason == "final_move_timeout" or submitted == "TIMEOUT":
        category = "final_move_timeout"
    elif row.get("status") == "invalid" or label == 0:
        raw = last.get("raw_output", last.get("raw", row.get("raw_output")))
        if task == "c2" and row.get("rule_related_illegal") is True:
            category = "rule_related_illegal"
        elif move is not None:
            category = "illegal_move"
        elif isinstance(raw, str) and not raw.strip():
            category = "no_final_answer"
        elif submitted == "PARSE_FAIL" or reason in {"format_error", "invalid_or_illegal_uci"}:
            category = "format_error"
        else:
            category = "other_invalid"
    elif label == 1:
        category = "legal"
    else:
        category = "unavailable"
    return {
        "task_id": row.get("task_id") or row.get("id"),
        "mode": mode, "ruleset": ruleset, "focus_ruleset": row.get("focus_ruleset"),
        "difficulty": row.get("difficulty"),
        "scenario_id": row.get("scenario_id"), "c2_cell": row.get("c2_cell"),
        "legal": 1 if category == "legal" else 0 if category in FAILURES else "NA",
        "category": category, "termination_reason": reason,
        "error_type": error.get("type"), "move_uci": move,
        "agent_turn": len(steps) or (1 if move or category in FAILURES else None),
        "standard_legal": row.get("standard_legal"), "variant_legal": row.get("variant_legal"),
    }


def summarize_legality(details):
    counts = Counter(row["category"] for row in details)
    failures = {key: counts[key] for key in FAILURES}
    legal = counts["legal"]
    denominator = legal + sum(failures.values())
    return {
        "overall_legality": {"numerator": legal, "denominator": denominator,
                             "rate": legal / denominator if denominator else None},
        "legality_failure_counts": failures,
        "legality_excluded_counts": {
            key: counts[key] for key in ("no_mate_declaration", "infrastructure_error", "unavailable")
        },
    }


def write_legality_diagnostics(directory, results, summary, family):
    details = [classify_legality(row, family) for row in results]

    def update_bucket(bucket, selected):
        report = summarize_legality(selected)
        if "legality_rate" in bucket:
            bucket["mean_per_episode_move_legality_rate"] = bucket["legality_rate"]
        bucket["legality_rate"] = report["overall_legality"]["rate"]
        bucket.update(report)

    update_bucket(summary, details)
    for field, selector in (
        ("by_mode", lambda row: row["mode"]),
        ("by_input_mode", lambda row: row["mode"]),
        ("by_difficulty", lambda row: row["difficulty"]),
        ("by_ruleset", lambda row: row["ruleset"]),
        ("by_condition", lambda row: "standard" if row["ruleset"] == "standard" else "variant"),
    ):
        for key, bucket in summary.get(field, {}).items():
            update_bucket(bucket, (row for row in details if selector(row) == key))
    atomic_write_jsonl(directory / "legality_diagnostics.jsonl", details)
