"""Declarative BenchmarkTask adapters for Xiangqi (Chinese Chess) v2 tracks."""
from __future__ import annotations

import hashlib
import json
import platform
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any, Mapping, Sequence

import yaml

from gambitbench.core.agent import Agent
from gambitbench.core.checkpoint import (
    atomic_write_json,
    atomic_write_text,
    fingerprint_payload,
    git_metadata,
    plain_value,
    read_json_object,
    sha256_file,
)
from gambitbench.core.task import (
    BenchmarkTask,
    ResultCallback,
    WorkItemStartCallback,
    WorkKey,
    extract_task_id,
    select_tasks_by_ids,
)
from gambitbench.tasks import register_task


class _BaseXiangqiTask(BenchmarkTask):
    """Shared frozen-selection, sampling, and provenance helpers for Xiangqi v2."""

    game = "xiangqi"
    frozen_selection = True
    resumable = True
    extra_allowed_artifacts = frozenset({"selected_tasks.jsonl", "run_metadata.json", "outcome_labels.jsonl", "legality_diagnostics.jsonl"})
    use_task_objects: bool = True

    def validate_evaluation_config(
        self,
        evaluation_config: Mapping[str, Any],
    ) -> dict[str, Any]:
        from gambitbench.datasets.xiangqi.runtime import validate_evaluation_config

        cfg = super().validate_evaluation_config(evaluation_config)
        validate_evaluation_config(self.family, cfg)
        return cfg

    def load_tasks(self, path: str | Path | None = None) -> list[Any]:
        from gambitbench.datasets.xiangqi.dataset import xiangqi_task_from_dict
        from gambitbench.datasets.xiangqi.schema import FAMILY_PATHS, load_records, runtime_dict

        source = Path(path) if path is not None else FAMILY_PATHS[self.family]
        records = load_records(source, expected_family=self.family)
        if self.use_task_objects:
            return [xiangqi_task_from_dict(record) for record in records]
        return [runtime_dict(record) for record in records]

    def select_tasks(
        self,
        tasks: list[Any],
        task_config: Mapping[str, Any],
        evaluation_config: Mapping[str, Any],
        data_path: Path,
    ) -> list[Any]:
        selection = task_config.get("selection")
        if selection is not None:
            return self._select_frozen_roster(tasks, task_config, data_path)
        selected = select_tasks_by_ids(tasks, task_config.get("task_ids") or [])
        sampling = task_config.get("sampling") or {}
        if sampling.get("enabled"):
            selected = self.sample_tasks(
                selected,
                count=int(sampling["count"]),
                seed=int(sampling["seed"]),
                strategy=str(sampling.get("strategy", "family-default")),
            )
        limit = task_config.get("limit")
        if limit is not None:
            selected = self.apply_limit(selected, int(limit))
        if not selected:
            raise ValueError(f"{self.family}: requires at least one selected task")
        return selected

    def _select_frozen_roster(
        self,
        tasks: list[Any],
        task_config: Mapping[str, Any],
        data_path: Path,
    ) -> list[Any]:
        from gambitbench.datasets.xiangqi.schema import load_records

        selection = task_config["selection"]
        if (
            not isinstance(selection, Mapping)
            or not isinstance(selection.get("path"), str)
            or not isinstance(selection.get("sha256"), str)
        ):
            raise ValueError("task.selection needs path and sha256")
        if (
            task_config.get("task_ids")
            or task_config.get("limit") is not None
            or (task_config.get("sampling") or {}).get("enabled")
        ):
            raise ValueError(
                "task.selection cannot be combined with task_ids, limit, or sampling"
            )
        roster_path = Path(selection["path"])
        if sha256_file(roster_path) != selection["sha256"]:
            raise ValueError("task.selection sha256 mismatch")
        records = load_records(roster_path, expected_family=self.family)
        originals = {
            r["id"]: r for r in load_records(data_path, expected_family=self.family)
        }
        if not records:
            raise ValueError("task.selection must be nonempty")
        for record in records:
            if originals.get(record["id"]) != record:
                raise ValueError(
                    f"task.selection differs from the source dataset: {record['id']}"
                )
        indexed = {extract_task_id(t): t for t in tasks}
        return [indexed[r["id"]] for r in records]

    def sample_tasks(
        self,
        tasks: list[Any],
        *,
        count: int,
        seed: int,
        strategy: str = "family-default",
    ) -> list[Any]:
        from gambitbench.datasets.xiangqi.schema import sample_records

        indexed: dict[str, Any] = {}
        records: list[dict[str, Any]] = []
        for task in tasks:
            if isinstance(task, dict):
                record = {k: v for k, v in task.items() if k != "board"}
            else:
                record = {
                    "schema_version": task.schema_version,
                    "id": task.id,
                    "family": task.family,
                    "fen": task.fen,
                    "agent_color": task.agent_color,
                    "goal": "checkmate",
                    "max_plies": task.max_steps,
                    "difficulty": task.difficulty,
                    "piece_count": sum(v != 0 for row in task.board for v in row),
                    "oracle": task.oracle,
                    "tags": list(task.tags),
                }
            indexed[record["id"]] = task
            records.append(record)
        selected = sample_records(records, count=count, seed=seed, strategy=strategy)
        return [indexed[record["id"]] for record in selected]

    def prepare_run_dir(
        self,
        run_dir: Path,
        *,
        tasks: Sequence[Any],
        config: Mapping[str, Any],
        data_path: Path,
    ) -> None:
        self._run_dir = run_dir
        selected_path = self._write_selected_tasks(run_dir, tasks, data_path)
        self._write_run_metadata(run_dir, config, data_path, selected_path)

    def _write_selected_tasks(
        self,
        run_dir: Path,
        tasks: Sequence[Any],
        data_path: Path,
    ) -> Path:
        from gambitbench.datasets.xiangqi.schema import load_records

        selected_ids = [extract_task_id(task) for task in tasks]
        records = load_records(data_path, expected_family=self.family)
        by_id = {record["id"]: record for record in records}
        missing = [tid for tid in selected_ids if tid not in by_id]
        if missing:
            raise ValueError(
                "selected Xiangqi tasks are absent from the source dataset: "
                + ", ".join(missing)
            )
        path = run_dir / "selected_tasks.jsonl"
        atomic_write_text(
            path,
            "".join(
                json.dumps(by_id[tid], ensure_ascii=False, sort_keys=True) + "\n"
                for tid in selected_ids
            ),
        )
        return path

    def _write_run_metadata(
        self,
        run_dir: Path,
        config: Mapping[str, Any],
        data_path: Path,
        selected_tasks_path: Path,
    ) -> None:
        from gambitbench.datasets.xiangqi.multimodal import XIANGQI_RENDERER_VERSION
        from gambitbench.datasets.xiangqi.schema import SCHEMA_VERSION

        data_bytes = data_path.read_bytes()
        dependencies: dict[str, str] = {}
        for dist in ("Pillow", "matplotlib", "networkx", "numpy", "PyYAML", "mahjong", "datasets"):
            try:
                dependencies[dist] = version(dist)
            except PackageNotFoundError:
                dependencies[dist] = "not-installed"
        resolved_bytes = yaml.safe_dump(
            plain_value(config), sort_keys=False, allow_unicode=True
        ).encode("utf-8")
        provider = config.get("provider") or {}
        model_request = {
            k: provider[k]
            for k in ("name", "model", "base_url", "api_version", "json_mode", "extra_body")
            if k in provider
        }
        git = git_metadata(Path.cwd())
        package_root = Path(__file__).resolve().parents[1]
        code_hashes = {
            p.relative_to(package_root).as_posix(): sha256_file(p)
            for p in sorted(package_root.rglob("*.py"))
        }
        metadata: dict[str, Any] = {
            "family": self.family,
            "protocol": {
                "version": (config.get("task") or {}).get("prompt_version", "xiangqi-reviewed-v3"),
                "evaluation": plain_value(config.get("evaluation") or {}),
            },
            "schema_version": SCHEMA_VERSION,
            "renderer_version": XIANGQI_RENDERER_VERSION,
            "data_file": data_path.as_posix(),
            "data_sha256": hashlib.sha256(data_bytes).hexdigest(),
            "selected_tasks_file": selected_tasks_path.name,
            "selected_tasks_sha256": sha256_file(selected_tasks_path),
            "selected_record_count": sum(
                1
                for line in selected_tasks_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ),
            "resolved_config_sha256": hashlib.sha256(resolved_bytes).hexdigest(),
            "dependencies": dependencies,
            "runtime": {
                "python": sys.version,
                "platform": platform.platform(),
                "git_commit": git["head"],
                "git_dirty": git["dirty"],
                "source_files_sha256": code_hashes,
                "source_sha256": fingerprint_payload(code_hashes),
            },
            "model_request": model_request,
        }
        selection = (config.get("task") or {}).get("selection")
        if selection is not None:
            metadata["selection_file"] = str(selection["path"])
            metadata["selection_sha256"] = selection["sha256"]
        for prov_path in (
            data_path.parent / "provenance.json",
            data_path.parent.parent / "provenance.json",
        ):
            if prov_path.is_file():
                prov = read_json_object(prov_path)
                if prov.get("release_id"):
                    metadata["release_id"] = prov["release_id"]
                    metadata["protocol"]["release_id"] = prov["release_id"]
                    metadata["dataset_provenance_sha256"] = sha256_file(prov_path)
                    break
        evaluation = config.get("evaluation") or {}
        pikafish_path = evaluation.get("pikafish_path")
        uses_engine = self.external_engine and bool(
            evaluation.get("verify_with_pikafish", True)
        )
        if pikafish_path or uses_engine:
            from gambitbench.datasets.xiangqi.engines.pikafish import (
                pikafish_fingerprint,
                resolve_pikafish_executable,
            )

            try:
                executable = resolve_pikafish_executable(
                    pikafish_path, start_dir=Path.cwd()
                )
                metadata["pikafish"] = pikafish_fingerprint(executable)
            except (FileNotFoundError, RuntimeError, ValueError):
                metadata["pikafish"] = None
        else:
            metadata["pikafish"] = None
        atomic_write_json(run_dir / "run_metadata.json", metadata)

    def _summary_artifacts(self, results):
        directory = getattr(self, "_run_dir", None)
        if directory is None:
            return
        from gambitbench.datasets.xiangqi.legality_diagnostics import classify_legality
        rows = [self.serialize_result(result) for result in results]
        for filename, values in (
            ("outcome_labels.jsonl", [
                {"task_id": self.result_key(row)[0], "mode": self.result_key(row)[1],
                 **row.get("outcome_labels", {})} for row in rows]),
            ("legality_diagnostics.jsonl", [classify_legality(row, self.family) for row in rows]),
        ):
            atomic_write_text(directory / filename, "".join(
                json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n" for value in values))

    def code_fingerprint_paths(self) -> list[Path]:
        root = Path(__file__).resolve().parents[1] / "datasets" / "xiangqi"
        return sorted(root.rglob("*.py")) + [Path(__file__).resolve(), Path(__file__).resolve().parents[1] / "core" / "prompts.py"]



def _decision_options(config: Mapping[str, Any]) -> dict[str, Any]:
    return {"pricing": config.get("pricing"),
            "final_move_timeout_seconds": config.get("final_move_timeout_seconds", 900.0)}


def _engine_options(config: Mapping[str, Any], *, depth: int) -> dict[str, Any]:
    return {**_decision_options(config), "pikafish_path": config.get("pikafish_path"),
            "pikafish_depth": int(config.get("pikafish_depth", depth)),
            "pikafish_timeout": float(config.get("pikafish_timeout", 60.0)),
            "pikafish_binary_sha256": config.get("pikafish_binary_sha256"),
            "pikafish_nnue_sha256": config.get("pikafish_nnue_sha256")}


@register_task
class XiangqiMateInOneTask(_BaseXiangqiTask):
    family = "xiangqi-mate-in-one"
    default_data_path = Path("data/xiangqi/mate_in_one/tasks.jsonl")
    description = "D3: 100 unique-answer text mate-in-one positions paired with M2."
    direct = True
    external_engine = False  # Optional diagnostics; the exact local judge scores mate.

    def __init__(self):
        from gambitbench.core.prompts import XIANGQI_ONE_MOVE_SYSTEM
        self.system_prompt = XIANGQI_ONE_MOVE_SYSTEM
        super().__init__()

    def evaluate(self, tasks, agent, evaluation_config, *, skip_keys=None,
                 on_work_item_start=None, on_result=None):
        from gambitbench.datasets.xiangqi.mate_in_one import evaluate_mate_in_one_tasks
        results = []
        for task in tasks:
            key = (extract_task_id(task), "single")
            if key in (skip_keys or set()):
                continue
            if on_work_item_start:
                on_work_item_start(key)
            results.extend(evaluate_mate_in_one_tasks([task], agent, on_result=on_result,
                            **_engine_options(evaluation_config, depth=8)))
        return results

    def deserialize_result(self, raw, *, tasks_by_id, evaluation_config):
        from gambitbench.datasets.xiangqi.mate_in_one import MateInOneResult
        return MateInOneResult(**raw)

    def summarize(self, results, **kwargs):
        from gambitbench.datasets.xiangqi.mate_in_one import summarize_mate_in_one
        self._summary_artifacts(results)
        return summarize_mate_in_one(results)


@register_task
class XiangqiRuleVariantsTask(_BaseXiangqiTask):
    family = "xiangqi-rule-variants"
    default_data_path = Path("data/xiangqi/rule_variants/tasks.jsonl")
    description = "C2: 100 same-position standard/variant mate-in-one pairs, 25 per 2x2 cell."
    use_task_objects = False
    rules = True

    def __init__(self):
        from gambitbench.core.prompts import XIANGQI_C2_SYSTEM
        self.system_prompt = XIANGQI_C2_SYSTEM
        super().__init__()

    def validate_evaluation_config(self, evaluation_config):
        unsupported = set(evaluation_config) - {"horizon_policy", "pricing", "final_move_timeout_seconds"}
        if unsupported:
            raise ValueError("unsupported evaluation fields: " + ", ".join(sorted(unsupported)))
        if evaluation_config.get("horizon_policy", "mate_in_one_2x2") != "mate_in_one_2x2":
            raise ValueError("C2 requires horizon_policy=mate_in_one_2x2")
        return super().validate_evaluation_config(evaluation_config)

    def select_tasks(self, tasks, task_config, evaluation_config, data_path):
        from gambitbench.datasets.xiangqi.c2_one_move import preflight_records
        selected = super().select_tasks(tasks, task_config, evaluation_config, data_path)
        preflight_records(selected)
        return selected

    def evaluate(self, tasks, agent, evaluation_config, *, skip_keys=None,
                 on_work_item_start=None, on_result=None):
        from gambitbench.datasets.xiangqi.c2_one_move import evaluate, preflight_records
        preflight_records(tasks)
        results = []
        for task in tasks:
            key = (task["id"], "single")
            if key in (skip_keys or set()):
                continue
            if on_work_item_start:
                on_work_item_start(key)
            result = evaluate(task, agent, **_decision_options(evaluation_config))
            results.append(result)
            if on_result:
                on_result(result)
        return results

    def deserialize_result(self, raw, *, tasks_by_id, evaluation_config):
        from gambitbench.datasets.xiangqi.c2_one_move import OneMoveResult
        return OneMoveResult(**raw)

    def summarize(self, results, **kwargs):
        from gambitbench.datasets.xiangqi.c2_one_move import summarize
        self._summary_artifacts(results)
        return summarize(results)


@register_task
class XiangqiHistoryTask(_BaseXiangqiTask):
    family = "xiangqi-history"
    default_data_path = Path("data/xiangqi/history/tasks.jsonl")
    description = "H2: 100 shortest-mate positions, full-state versus one-round lagged reconstruction."
    history = True

    def __init__(self):
        from gambitbench.core.prompts import XIANGQI_H2_SYSTEM
        self.system_prompt = XIANGQI_H2_SYSTEM
        super().__init__()

    def _selected_modes(self, evaluation_config):
        mode = evaluation_config.get("history_mode", "paired")
        return ("full-state", "move-history-only") if mode == "paired" else (mode,)

    def requires_message_history(self, tasks, evaluation_config):
        return "move-history-only" in self._selected_modes(evaluation_config)

    def select_tasks(self, tasks, task_config, evaluation_config, data_path):
        from gambitbench.datasets.xiangqi.tree_certificate import preflight_tree_records
        selected = super().select_tasks(tasks, task_config, evaluation_config, data_path)
        records = [dict(task) if isinstance(task, Mapping) else
                   {"id": task.id, "fen": task.fen, "oracle": task.oracle,
                    "max_plies": task.max_steps, "shortest_proof": task.shortest_proof} for task in selected]
        preflight_tree_records(records, evaluation_config.get("solution_tree_dir"))
        return selected

    def plan_work_items(self, tasks, evaluation_config):
        return tuple((extract_task_id(task), mode) for task in tasks
                     for mode in self._selected_modes(evaluation_config))

    def evaluate(self, tasks, agent, evaluation_config, *, skip_keys=None,
                 on_work_item_start=None, on_result=None):
        from gambitbench.datasets.xiangqi.history import evaluate_history_tasks
        results = []
        options = {**_engine_options(evaluation_config, depth=16),
                   "solution_tree_dir": evaluation_config.get("solution_tree_dir")}
        for task in tasks:
            for mode in self._selected_modes(evaluation_config):
                key = (extract_task_id(task), mode)
                if key in (skip_keys or set()):
                    continue
                if on_work_item_start:
                    on_work_item_start(key)
                results.extend(evaluate_history_tasks([task], agent, history_mode=mode,
                                                      on_result=on_result, **options))
        return results

    def deserialize_result(self, raw, *, tasks_by_id, evaluation_config):
        from gambitbench.datasets.xiangqi.history import HistoryResult
        return HistoryResult(**raw)

    def summarize(self, results, **kwargs):
        from gambitbench.datasets.xiangqi.history import summarize_history
        self._summary_artifacts(results)
        return summarize_history(results)


@register_task
class XiangqiMultimodalTask(_BaseXiangqiTask):
    family = "xiangqi-multimodal"
    default_data_path = Path("data/xiangqi/multimodal/tasks.jsonl")
    description = "M2: the same 100 D3 positions presented as Chinese-piece board images."
    use_task_objects = False
    multimodal = True

    def _selected_modes(self, evaluation_config):
        return tuple(evaluation_config.get("input_modes", ("chinese-piece-image",)))

    def requires_vision(self, tasks, evaluation_config):
        return any(mode != "text" for mode in self._selected_modes(evaluation_config))

    def plan_work_items(self, tasks, evaluation_config):
        return tuple((extract_task_id(task), mode) for task in tasks
                     for mode in self._selected_modes(evaluation_config))

    def evaluate(self, tasks, agent, evaluation_config, *, skip_keys=None,
                 on_work_item_start=None, on_result=None):
        from gambitbench.datasets.xiangqi.multimodal import evaluate_xiangqi_multimodal_tasks
        results = []
        options = {**_engine_options(evaluation_config, depth=8),
                   "verify_with_pikafish": bool(evaluation_config.get("verify_with_pikafish", False)),
                   "step_dir": evaluation_config.get("step_dir")}
        for task in tasks:
            for mode in self._selected_modes(evaluation_config):
                key = (extract_task_id(task), mode)
                if key in (skip_keys or set()):
                    continue
                if on_work_item_start:
                    on_work_item_start(key)
                results.extend(evaluate_xiangqi_multimodal_tasks([task], agent, modes=(mode,),
                                                                on_result=on_result, **options))
        return results

    def summarize(self, results, **kwargs):
        from gambitbench.datasets.xiangqi.multimodal import summarize_xiangqi_multimodal
        self._summary_artifacts(results)
        return summarize_xiangqi_multimodal(results)
