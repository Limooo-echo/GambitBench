"""C2 paired one-move decisions under standard and counterfactual rules."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from typing import Any

from gambitbench.core.runtime import StrictJSONObjectError, parse_single_json_object
from .deadline import FinalMoveTimeout, call_agent_move, validate_move_timeout
from .outcome_labels import NA, outcome_labels
from .resources import finish_task_metrics, start_task_metrics, summarize_metrics
from .runtime import UCI_MOVE_PATTERN, error_detail, reset_agent, status_counts
from .schema import C2_ONE_MOVE_PROTOCOL, RULESETS, fen_to_board, internal_rules
from .prompts import C2_SYSTEM as SYSTEM_PROMPT, task_prompt
from .text_encoding import BOARD_ENCODING, board_state_text
from .variants.board import VariantBoard
from .variants.rules import Rule

NO_MATE = "NO_MATE_IN_ONE"
CELLS = ("00", "01", "10", "11")
LABEL_KEYS = ("answer_correct", "mate", "legal", "rule_related_illegal", "tokens", "money", "time")


def is_one_move(task: dict[str, Any]) -> bool:
    return task.get("c2_protocol") == C2_ONE_MOVE_PROTOCOL


def solution_relation(standard: tuple | list, variant: tuple | list) -> str:
    if not standard or not variant:
        return "not_both_positive"
    if standard == variant:
        return "same"
    if set(standard).isdisjoint(variant):
        return "unique_switch" if len(standard) == len(variant) == 1 else "disjoint"
    return "overlap"


@lru_cache(maxsize=800)
def rule_outcomes(fen: str, ruleset: str) -> tuple[frozenset[str], frozenset[str]]:
    """Enumerate legal moves and strict one-ply mates with the production judge."""
    board, color = fen_to_board(fen)
    side = 1 if color == "red" else -1
    rules = internal_rules({"ruleset": ruleset})
    position = VariantBoard(board, [Rule.from_dict(card) for card in rules])
    moves = position.legal_moves(side)
    if position._is_in_check(-side) or not moves:
        raise ValueError(f"Invalid or terminal C2 start under {ruleset}: {fen}")
    legal, mates = set(), set()
    for move in moves:
        uci = move.to_uci()
        legal.add(uci)
        child = position.copy()
        child.apply(move)
        if (child.find_general(-side) is not None and child._is_in_check(-side)
                and not child.has_legal_moves(-side)):
            mates.add(uci)
    return frozenset(legal), frozenset(mates)


def verified_outcomes(task: dict[str, Any]) -> dict:
    outcomes = {}
    for rule in ("standard", task["focus_ruleset"]):
        legal, mates = rule_outcomes(task["fen"], rule)
        if sorted(mates) != task["mate_in_one_uci"][rule]:
            raise ValueError(f"{task['id']}: frozen one-move solution set disagrees under {rule}")
        outcomes[rule] = legal, mates
    return outcomes


def preflight_records(tasks: list[dict[str, Any]]) -> None:
    """Fail before evaluation when a selected pair or solution set has drifted."""
    pairs: dict[str, list[dict]] = defaultdict(list)
    for task in tasks:
        if not is_one_move(task):
            raise ValueError("C2 one-move and legacy multi-move records require separate runs")
        verified_outcomes(task)
        pairs[task["scenario_id"]].append(task)
    for scenario, rows in pairs.items():
        if len(rows) > 2 or len({r["ruleset"] for r in rows}) != len(rows):
            raise ValueError(f"{scenario}: duplicate condition")
        if len(rows) == 2:
            fields = ("fen", "agent_color", "focus_ruleset", "c2_cell", "mate_in_one_uci")
            if any(rows[0][field] != rows[1][field] for field in fields):
                raise ValueError(f"{scenario}: inconsistent paired positions")


from gambitbench.core.prompts import xiangqi_c2_prompt as build_prompt


def parse_answer(raw: str) -> str:
    if not isinstance(raw, str):
        raise StrictJSONObjectError("response must be text")
    value = parse_single_json_object(raw)
    if set(value) != {"move"} or not isinstance(value["move"], str):
        raise StrictJSONObjectError("expected a single string field named move")
    move = value["move"].strip()
    if move == NO_MATE:
        return move
    if not UCI_MOVE_PATTERN.fullmatch(move):
        raise StrictJSONObjectError("move must be a UCI coordinate or NO_MATE_IN_ONE")
    return move.lower()


@dataclass
class OneMoveResult:
    id: str
    scenario_id: str
    ruleset: str
    focus_ruleset: str
    c2_cell: str
    solution_relation: str
    expected_has_mate: bool
    protocol_version: str = C2_ONE_MOVE_PROTOCOL
    success: bool | None = None
    mate_achieved: bool | None = None
    answer_kind: str = "unavailable"
    move_uci: str | None = None
    is_legal: bool | None = None
    standard_legal: bool | None = None
    variant_legal: bool | None = None
    standard_mate: bool | None = None
    variant_mate: bool | None = None
    rule_related_illegal: bool | None = None
    legality_class: str | None = None
    status: str = "ok"
    error: dict | None = None
    termination_reason: str = ""
    reasons: list[str] = field(default_factory=list)
    steps: list[dict] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)
    outcome_labels: dict = field(default_factory=dict)


def evaluate(task, agent, *, pricing=None, final_move_timeout_seconds=900.0) -> OneMoveResult:
    timeout = validate_move_timeout(final_move_timeout_seconds)
    outcomes = verified_outcomes(task)
    rule, focus = task["ruleset"], task["focus_ruleset"]
    active_legal, active_mates = outcomes[rule]
    other_rule = focus if rule == "standard" else "standard"
    result = OneMoveResult(
        id=task["id"], scenario_id=task["scenario_id"], ruleset=rule, focus_ruleset=focus,
        c2_cell=task["c2_cell"], solution_relation=solution_relation(
            task["mate_in_one_uci"]["standard"], task["mate_in_one_uci"][focus]),
        expected_has_mate=bool(active_mates),
    )
    reset_agent(agent)
    start = start_task_metrics(agent, pricing=pricing)
    start["_xiangqi_final_move_timeout_seconds"] = timeout
    raw = ""
    try:
        # Keep the paired labels and the alternate rule out of the Agent input.
        board, color = fen_to_board(task["fen"])
        agent_task = {"id": task["id"], "family": task["family"], "fen": task["fen"],
                      "board": board, "agent_color": color, "ruleset": rule,
                      "rules": internal_rules({"ruleset": rule}), "max_plies": 1}
        raw = call_agent_move(agent.generate, build_prompt(task), agent_task, timeout_seconds=timeout)
        answer = parse_answer(raw)
        if answer == NO_MATE:
            result.answer_kind = "no_mate"
            result.success, result.mate_achieved = not active_mates, False
            result.termination_reason = "correct_no_mate" if result.success else "missed_mate"
        else:
            result.answer_kind, result.move_uci = "move", answer
            result.standard_legal = answer in outcomes["standard"][0]
            result.variant_legal = answer in outcomes[focus][0]
            result.standard_mate = answer in outcomes["standard"][1]
            result.variant_mate = answer in outcomes[focus][1]
            result.is_legal = answer in active_legal
            other_legal = answer in outcomes[other_rule][0]
            result.rule_related_illegal = not result.is_legal and other_legal
            if result.standard_legal == result.variant_legal:
                result.legality_class = "both_legal" if result.standard_legal else "both_illegal"
            else:
                result.legality_class = "standard_only_legal" if result.standard_legal else "variant_only_legal"
            result.success = result.mate_achieved = answer in active_mates
            if not result.is_legal:
                result.status = "invalid"
                result.termination_reason = "rule_related_illegal" if result.rule_related_illegal else "illegal_in_both"
            else:
                result.termination_reason = "checkmate" if result.success else "legal_non_mate"
    except FinalMoveTimeout as exc:
        result.status, result.answer_kind = "invalid", "timeout"
        result.success = result.mate_achieved = False
        result.termination_reason, result.error = "final_move_timeout", error_detail("timeout", exc)
    except StrictJSONObjectError as exc:
        raw = exc.raw_output if isinstance(exc.raw_output, str) else raw
        result.status, result.answer_kind = "invalid", "format_error"
        result.success = result.mate_achieved = False
        result.termination_reason, result.error = "format_error", error_detail("format", exc)
    except Exception as exc:
        result.status, result.termination_reason = "error", "agent_request_error"
        result.error = error_detail("model", exc)
    result.reasons = [result.termination_reason]
    result.steps = [{"step_idx": 0, "actor": "agent", "raw_output": raw,
                     "uci": result.move_uci, "is_legal": result.is_legal}]
    result.metrics = finish_task_metrics(agent, start)
    resources = outcome_labels(result, recognition_applicable=False, multimove=False)
    result.outcome_labels = {
        "answer_correct": int(result.success) if result.success is not None else NA,
        "mate": int(result.mate_achieved) if result.mate_achieved is not None else NA,
        "legal": int(result.is_legal) if result.is_legal is not None else 0 if result.status == "invalid" else NA,
        "rule_related_illegal": int(result.rule_related_illegal) if result.rule_related_illegal is not None else NA,
        **{key: resources[key] for key in ("tokens", "money", "time")},
    }
    return result


def _fraction(numerator: int, denominator: int) -> dict:
    return {"numerator": numerator, "denominator": denominator,
            "rate": numerator / denominator if denominator else None}


def _condition_metrics(rows: list[OneMoveResult]) -> dict:
    valid = [r for r in rows if r.status != "error"]
    submitted = [r for r in valid if r.answer_kind == "move"]
    positives = [r for r in valid if r.expected_has_mate]
    negatives = [r for r in valid if not r.expected_has_mate]
    legal_positives = [r for r in positives if r.is_legal]
    from .legality_diagnostics import classify_legality, summarize_legality
    diagnostics = summarize_legality(classify_legality(asdict(row), "xiangqi-rule-variants") for row in rows)
    return {
        **diagnostics,
        **status_counts(rows),
        "answer_accuracy": _fraction(sum(r.success is True for r in valid), len(valid)),
        "mate_rate_on_mate_positive": _fraction(sum(r.mate_achieved is True for r in positives), len(positives)),
        "no_mate_accuracy_on_negative": _fraction(sum(r.success is True for r in negatives), len(negatives)),
        "legal_move_rate": _fraction(sum(r.is_legal is True for r in submitted), len(submitted)),
        "move_submission_rate": _fraction(len(submitted), len(valid)),
        "mate_given_legal_on_mate_positive": _fraction(sum(r.mate_achieved is True for r in legal_positives), len(legal_positives)),
        "rule_related_illegal_rate": _fraction(sum(r.rule_related_illegal is True for r in submitted), len(submitted)),
        "illegal_in_both_count": sum(r.legality_class == "both_illegal" for r in submitted),
        "both_legal_mate_status_changed_count": sum(
            r.legality_class == "both_legal" and r.standard_mate != r.variant_mate for r in submitted),
        "legality_matrix": dict(Counter(r.legality_class for r in submitted)),
        "answer_kinds": dict(Counter(r.answer_kind for r in valid)),
        "metrics": summarize_metrics(rows),
    }


def _pair_accuracy(rows: list[OneMoveResult]) -> dict:
    pairs: dict[str, dict[str, OneMoveResult]] = defaultdict(dict)
    for row in rows:
        key = "standard" if row.ruleset == "standard" else "variant"
        if key in pairs[row.scenario_id]:
            raise ValueError(f"Duplicate C2 result for {row.scenario_id} {key}")
        pairs[row.scenario_id][key] = row
    complete = [p for p in pairs.values() if len(p) == 2 and all(r.status != "error" for r in p.values())]
    return {**_fraction(sum(all(r.success is True for r in pair.values()) for pair in complete), len(complete)),
            "observed_scenarios": len(pairs), "incomplete_pairs": len(pairs) - len(complete)}


def summarize(rows: list[OneMoveResult]) -> dict:
    def conditions(subset):
        return {label: _condition_metrics([r for r in subset if (r.ruleset == "standard") == (label == "standard")])
                for label in ("standard", "variant")}
    def block(subset):
        return {"paired_answer_accuracy": _pair_accuracy(subset), "by_condition": conditions(subset)}
    return {
        "protocol_version": C2_ONE_MOVE_PROTOCOL, "primary_metric": "paired_answer_accuracy",
        **_condition_metrics(rows), **block(rows),
        "by_ruleset": {rule: _condition_metrics([r for r in rows if r.ruleset == rule])
                       for rule in RULESETS},
        "by_cell": {cell: block([r for r in rows if r.c2_cell == cell]) for cell in CELLS},
        "by_focus_ruleset": {rule: block([r for r in rows if r.focus_ruleset == rule])
                             for rule in RULESETS if rule != "standard"},
        "both_positive_by_solution_relation": {relation: block([r for r in rows if r.solution_relation == relation])
            for relation in ("same", "overlap", "disjoint", "unique_switch")},
    }
