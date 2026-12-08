"""Exhaustively audit every C2 mate-in-one pair, with no provider or engine calls."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src'))

from gambitbench.datasets.xiangqi import c2_one_move, reference
from gambitbench.datasets.xiangqi.schema import internal_rules, load_records
from gambitbench.datasets.xiangqi.validation import _cchess_in_check, cchess_legal_uci_moves, calibrate_cchess
from gambitbench.datasets.xiangqi.variants.board import VariantBoard
from gambitbench.datasets.xiangqi.variants.rules import Rule
from verify_xiangqi_mate import board_to_fen, fen_to_board, optimal_root_moves, position_errors


def symmetry_key(board, side):
    """Collapse left-right mirrors and reversal with exchange of colors."""
    if side < 0:
        board = [[-piece for piece in row] for row in reversed(board)]
    return min(board_to_fen(board, 1), board_to_fen([row[::-1] for row in board], 1))


def _audit_rule(fen, ruleset):
    board, side = fen_to_board(fen)
    errors = position_errors(board, side, ruleset)
    if errors:
        raise ValueError(f'{ruleset} start failed: {errors}')
    rules = [Rule.from_dict(card) for card in internal_rules({'ruleset': ruleset})]
    production = VariantBoard([list(row) for row in board], rules)
    production_moves = {move.to_uci(): move for move in production.legal_moves(side)}
    reference_moves = {move.to_uci(): move for move in reference.legal_moves(board, side, ruleset)}
    legal = set(production_moves)
    if not legal or legal != set(reference_moves):
        raise ValueError(f'{ruleset} root legal-set mismatch or terminal position')
    in_check = reference.in_check(board, side, ruleset)
    if production._is_in_check(side) != in_check:
        raise ValueError(f'{ruleset} root check disagreement')
    if ruleset == 'standard' and (legal != cchess_legal_uci_moves(fen) or in_check != _cchess_in_check(fen)):
        raise ValueError('cchess root disagrees')

    mates, checks = [], {}
    for uci in sorted(legal):
        child = production.copy()
        child.apply(production_moves[uci])
        independent_child = reference.apply_move(board, reference_moves[uci])
        child_fen = board_to_fen(child.board, -side)
        if child_fen != board_to_fen(independent_child, -side) or child.find_general(-side) is None:
            raise ValueError(f'{ruleset} {uci}: child board mismatch or captured general')
        checked = reference.in_check(independent_child, -side, ruleset)
        replies = reference.legal_uci_moves(independent_child, -side, ruleset)
        if checked != child._is_in_check(-side) or replies != {m.to_uci() for m in child.legal_moves(-side)}:
            raise ValueError(f'{ruleset} {uci}: child check/reply disagreement')
        if ruleset == 'standard' and (replies != cchess_legal_uci_moves(child_fen)
                                      or checked != _cchess_in_check(child_fen)):
            raise ValueError(f'standard {uci}: cchess child disagrees')
        if checked:
            checks[uci] = sorted(replies)
            if not replies:
                mates.append(uci)

    distance, verifier_mates, _, truncated = optimal_root_moves(board, side, 1, ruleset, node_budget=50_000)
    if truncated or distance != (1 if mates else None) or verifier_mates != mates:
        raise ValueError(f'{ruleset}: previous full-width verifier disagrees or truncated')
    runtime_legal, runtime_mates = c2_one_move.rule_outcomes(fen, ruleset)
    if set(runtime_legal) != legal or sorted(runtime_mates) != mates:
        raise ValueError(f'{ruleset}: evaluator differs from audited sets')
    return {'legal': sorted(legal), 'mates': mates, 'checks': checks, 'in_check': in_check,
            'child_states_compared': len(legal), 'verifier_truncated': False}


def _witness(uci, outcome):
    if uci not in outcome['legal']:
        return {'status': 'illegal'}
    if uci not in outcome['checks']:
        return {'status': 'legal_without_check'}
    replies = outcome['checks'][uci]
    return {'status': 'legal_check_with_replies' if replies else 'checkmate', 'defender_replies': replies}


def audit_position(fen, focus):
    standard = _audit_rule(fen, 'standard')
    variant = _audit_rule(fen, focus)
    a, b = standard['mates'], variant['mates']
    cell = f'{int(bool(a))}{int(bool(b))}'
    changed_checks = sorted(uci for uci in standard['checks'].keys() | variant['checks'].keys()
                            if standard['checks'].get(uci) != variant['checks'].get(uci))
    if cell == '00' and (not changed_checks or any(
            not state['checks'] or min(map(len, state['checks'].values())) != 1 for state in (standard, variant))):
        raise ValueError('00 requires a rule-sensitive check and a one-reply near-mate on both sides')
    if cell == '11' and a == b and not changed_checks:
        raise ValueError('11 invariant control must exercise the rule')
    changed_mates = set(a) ^ set(b)
    witnesses = [{'move': uci, 'standard': _witness(uci, standard), 'variant': _witness(uci, variant)}
                 for uci in sorted(changed_mates) or changed_checks[:1]]
    return {'cell': cell, 'solution_relation': c2_one_move.solution_relation(a, b),
            'standard': standard, 'variant': variant, 'witnesses': witnesses,
            'standard_only_legal': sorted(set(standard['legal']) - set(variant['legal'])),
            'variant_only_legal': sorted(set(variant['legal']) - set(standard['legal']))}


def audit_corpus(path: Path) -> dict:
    records = load_records(path, expected_family='xiangqi-rule-variants')
    c2_one_move.preflight_records(records)
    pairs = defaultdict(list)
    for row in records:
        pairs[row['scenario_id']].append(row)
    if len(records) != 200 or len(pairs) != 100 or any(len(rows) != 2 for rows in pairs.values()):
        raise ValueError('C2 formal corpus requires exactly 100 complete pairs')
    cells, focus_counts, relations = Counter(), Counter(), Counter()
    calibration = calibrate_cchess()
    if not calibration["valid"]:
        raise ValueError(f"cchess calibration failed: {calibration['reasons']}")
    seen_boards, seen_lineages, details = set(), set(), []
    min_square_distance = 90
    previous_boards = []
    for scenario, rows in sorted(pairs.items()):
        standard, variant = sorted(rows, key=lambda row: row['ruleset'] != 'standard')
        fen, focus = standard['fen'], standard['focus_ruleset']
        board_key = symmetry_key(*fen_to_board(fen))
        canonical, _ = fen_to_board(board_key)
        flat = tuple(piece for row in canonical for piece in row)
        mirrored = tuple(piece for row in canonical for piece in reversed(row))
        for other in previous_boards:
            min_square_distance = min(min_square_distance, *(
                sum(a != b for a, b in zip(transform, other)) for transform in (flat, mirrored)
            ))
        previous_boards.append(flat)
        lineage = standard['source']['lineage']
        expected_scenario = 'xiangqi-rule-scenario-one-' + hashlib.sha256(f'{fen}|{focus}'.encode()).hexdigest()[:16]
        if scenario != expected_scenario or board_key in seen_boards or lineage in seen_lineages:
            raise ValueError(f'{scenario}: duplicate source/position or scenario identity mismatch')
        if variant['source'] != standard['source']:
            raise ValueError(f'{scenario}: paired origins differ')
        seen_boards.add(board_key)
        seen_lineages.add(lineage)
        result = audit_position(fen, focus)
        if standard['c2_cell'] != result['cell'] or standard['mate_in_one_uci'] != {
                'standard': result['standard']['mates'], focus: result['variant']['mates']}:
            raise ValueError(f'{scenario}: frozen labels differ from exhaustive audit')
        cells[result['cell']] += 1
        focus_counts[result['cell'], focus] += 1
        relations[result['solution_relation']] += 1
        details.append({'scenario_id': scenario, 'standard_id': standard['id'], 'variant_id': variant['id'],
                        'fen': fen, 'focus_ruleset': focus, 'source': standard['source'], **result})
    if cells != Counter(dict.fromkeys(c2_one_move.CELLS, 25)):
        raise ValueError(f'C2 quota mismatch: {dict(cells)}')
    if min_square_distance < 5 or relations['unique_switch'] != 25:
        raise ValueError('C2 near-duplicate or missing 11 unique switch')
    if any(not 8 <= focus_counts[cell, rule] <= 9 for cell in cells for rule in c2_one_move.RULESETS[1:]):
        raise ValueError('C2 rule quota mismatch')
    return {
        'passed': True,
        'min_symmetry_adjusted_square_difference': min_square_distance,
        'source_types': dict(Counter(row['source']['type'] for row in details)), 'model_calls': 0, 'dataset_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'records': len(records), 'scenarios': len(pairs), 'unique_source_lineages': len(seen_lineages),
        'cells': dict(cells), 'rules_by_cell': {c: {r: n for (cell, r), n in focus_counts.items() if cell == c} for c in cells},
        'solution_relations': dict(relations), 'cchess_calibration': calibration,
        'child_states_compared': sum(row[condition]['child_states_compared'] for row in details for condition in ('standard', 'variant')),
        'methods': ['previous full-width verifier at one ply', 'independent reference versus production exact legal/reply sets',
                    'cchess 1.25.5 additional standard check and reply comparison'],
        'scope': 'structurally valid constructed positions; starting history reachability is outside the task',
        'per_scenario': details,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=ROOT/'data/xiangqi/rule_variants/tasks.jsonl')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    report = audit_corpus(args.data)
    if args.output:
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: value for key, value in report.items() if key != 'per_scenario'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
