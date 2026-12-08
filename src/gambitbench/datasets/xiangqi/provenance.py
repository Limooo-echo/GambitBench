"""Offline acceptance gate for the reviewed Xiangqi release."""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
from typing import Any

from gambitbench.datasets.xiangqi.schema import FAMILY_PATHS, load_records, fen_to_board

ROOT = Path(__file__).resolve().parents[4]


def require_candidate_outputs(*paths):
    """Generation tools must never silently replace the accepted release."""
    accepted = {str((ROOT / path).resolve()) for path in FAMILY_PATHS.values()}
    for path in paths:
        if str(Path(path).resolve()) in accepted:
            raise ValueError("Write candidate output outside the accepted release; review before publication")


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def audit_xiangqi_release(manifest_path: str | Path = ROOT / "data/xiangqi/provenance.json", *,
                          validation_report: str | Path | None = None) -> dict[str, Any]:
    from gambitbench.datasets.xiangqi import reference
    from gambitbench.datasets.xiangqi.c2_one_move import preflight_records
    from gambitbench.datasets.xiangqi.tree_certificate import validate_saved_tree_certificate

    manifest_file = Path(manifest_path).resolve()
    data_root = manifest_file.parent
    release = json.loads((data_root / "submission_manifest.json").read_text())
    provenance = json.loads(manifest_file.read_text())
    aliases = {"d3":"xiangqi-mate-in-one", "h2":"xiangqi-history",
               "c2":"xiangqi-rule-variants", "m2":"xiangqi-multimodal"}
    problems, per_family, datasets = [], {}, {}
    for key, family in aliases.items():
        entry = release["datasets"][key]
        path = data_root / Path(entry["path"]).relative_to("data/xiangqi")
        rows = load_records(path,expected_family=family)
        datasets[key] = rows
        if len(rows) != (200 if key == "c2" else 100):
            problems.append(f"{key}: incorrect formal record count")
        if _sha(path) != entry["sha256"] or entry["sha256"] != entry["source_sha256"]:
            problems.append(f"{key}: source/dataset SHA mismatch")
        counts = Counter(row["fen"] for row in rows)
        duplicates = sorted(fen for fen, count in counts.items() if count > 1)
        if key != "c2" and duplicates:
            problems.append(f"{key}: duplicate FEN")
        per_family[family] = {"record_count":len(rows), "unique_fen_count":len(counts),
            "expected_paired_duplicate_fens":duplicates if key == "c2" else [],
            "unexpected_duplicate_fens_within_family":duplicates if key != "c2" else []}

    pairs=defaultdict(list)
    for row in datasets["c2"]:
        pairs[row["scenario_id"]].append(row)
    preflight_records(datasets["c2"])
    cells=Counter()
    for scenario, rows in pairs.items():
        if len(rows) != 2 or len({r["fen"] for r in rows}) != 1:
            problems.append(f"{scenario}: incomplete pair")
            continue
        if {r["ruleset"] for r in rows} != {"standard", rows[0]["focus_ruleset"]}:
            problems.append(f"{scenario}: rule mismatch")
        cells[rows[0]["c2_cell"]]+=1
    if dict(cells) != {"00":25,"01":25,"10":25,"11":25}:
        problems.append("C2: expected 25 pairs in each cell")
    c2_report=json.loads((data_root / "rule_variants/mate_in_one_2x2_audit.json").read_text())
    if not c2_report.get("passed") or c2_report.get("dataset_sha256") != release["datasets"]["c2"]["sha256"]:
        problems.append("C2: independent audit unavailable or stale")

    d3_by_id={row["id"]:row for row in datasets["d3"]}
    checked=0
    for row in datasets["d3"]:
        board,color=fen_to_board(row["fen"])
        side=1 if color=="red" else -1
        mates=[]
        for move in reference.legal_moves(board,side):
            child=reference.apply_move(board,move)
            if reference.terminal_status(child,-side)=="checkmate":
                mates.append(move.to_uci())
        if sorted(mates)!=row["d3_analysis"]["mate_moves_uci"] or len(mates)!=1:
            problems.append(f"{row['id']}: complete unique-mate set disagrees")
        checked+=1
    for row in datasets["m2"]:
        original=d3_by_id.get(row.get("source_task_id"))
        if original is None or any(row[field]!=original[field] for field in ["fen","agent_color","difficulty","oracle"]):
            problems.append(f"{row['id']}: D3/M2 pairing mismatch")
        elif row["m2_analysis"]["mate_moves_uci"]!=original["d3_analysis"]["mate_moves_uci"]:
            problems.append(f"{row['id']}: paired solutions disagree")

    samples=json.loads((data_root / "evaluation_samples/manifest.json").read_text())
    for split, spec in samples["splits"].items():
        for key,entry in spec["datasets"].items():
            path=data_root / Path(entry["path"]).relative_to("data/xiangqi")
            source={row["id"]:row for row in datasets[key]}
            rows=_rows(path)
            if _sha(path)!=entry["sha256"] or [row["id"] for row in rows]!=entry["task_ids"]:
                problems.append(f"{split}/{key}: frozen hash/roster mismatch")
            if any(source.get(row["id"])!=row for row in rows):
                problems.append(f"{split}/{key}: selected gold differs from source")
            if split=="formal" and len(rows)!=len(source):
                problems.append(f"formal/{key}: missing source rows")
    cert=validate_saved_tree_certificate(datasets["h2"],data_path=data_root/'history/tasks.jsonl',
                                          tree_dir=data_root/'solution_trees/h2')
    if not cert["valid"]:
        problems.extend(cert["reasons"])
    def unresolved(value):
        if isinstance(value,str):
            return value.startswith("UNRESOLVED")
        if isinstance(value,dict):
            return any(unresolved(v) for v in value.values())
        return False
    external=["source_license"] if unresolved(provenance.get("source_license",{})) else []
    ready=not problems
    return {"version":release["version"], "manifest":manifest_file.relative_to(ROOT).as_posix()
            if manifest_file.is_relative_to(ROOT) else str(manifest_file),
            "per_family":per_family,"base_positions":400,"stored_records":500,"evaluation_conditions":600,
            "expected_d3_m2_overlap_count":len(datasets['m2']),"c2_scenario_count":len(pairs),
            "c2_cells":dict(cells),"d3_unique_mates_rechecked":checked,
            "c2_child_states_compared":c2_report['child_states_compared'],
            "h2_certificate_valid":cert['valid'],"independent_validation_problems":problems,
            "runtime_policy_problems":[],"unresolved_external_provenance":external,
            "technical_ready":ready,"experiment_ready":ready,"release_ready":ready and not external,
            "model_calls":0,"claim":"Frozen datasets, exact one-ply solution sets, paired inputs and bounded H2 certificates checked offline"}
