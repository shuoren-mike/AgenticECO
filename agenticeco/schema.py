"""Strict, dependency-free schemas for an AgenticECO episode."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping
import json
import re


SCHEMA_VERSION = "agenticeco.episode/v1"
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


class SchemaError(ValueError):
    """Raised when a contract contains missing, extra, or ill-typed fields."""


def _object(value: Any, *, where: str, required: set[str], optional: set[str] = frozenset()) -> Mapping[str, Any]:
    if not isinstance(value, dict):
        raise SchemaError(f"{where}: expected object")
    keys = set(value)
    missing = required - keys
    extra = keys - required - optional
    if missing:
        raise SchemaError(f"{where}: missing fields {sorted(missing)}")
    if extra:
        raise SchemaError(f"{where}: unknown fields {sorted(extra)}")
    return value


def _string(value: Any, *, where: str, nonempty: bool = True) -> str:
    if not isinstance(value, str) or (nonempty and not value.strip()):
        raise SchemaError(f"{where}: expected non-empty string")
    return value


def _identifier(value: Any, *, where: str) -> str:
    text = _string(value, where=where)
    if not _ID.fullmatch(text):
        raise SchemaError(f"{where}: invalid identifier {text!r}")
    return text


def _number(value: Any, *, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SchemaError(f"{where}: expected number")
    return float(value)


def _integer(value: Any, *, where: str, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise SchemaError(f"{where}: expected integer >= {minimum}")
    return value


@dataclass(frozen=True)
class Gates:
    min_wns_ns: float
    max_drc_count: int
    require_lec: bool
    require_power_improvement: bool
    require_tns_not_worse: bool = False

    @classmethod
    def parse(cls, value: Any) -> "Gates":
        o = _object(value, where="gates", required={
            "min_wns_ns", "max_drc_count", "require_lec", "require_power_improvement"
        }, optional={"require_tns_not_worse"})
        for key in ("require_lec", "require_power_improvement"):
            if not isinstance(o[key], bool):
                raise SchemaError(f"gates.{key}: expected boolean")
        tns_gate = o.get("require_tns_not_worse", False)
        if not isinstance(tns_gate, bool):
            raise SchemaError("gates.require_tns_not_worse: expected boolean")
        return cls(
            _number(o["min_wns_ns"], where="gates.min_wns_ns"),
            _integer(o["max_drc_count"], where="gates.max_drc_count"),
            o["require_lec"],
            o["require_power_improvement"],
            tns_gate,
        )


@dataclass(frozen=True)
class SpecialistTask:
    task_id: str
    role: str
    question: str

    @classmethod
    def parse(cls, value: Any, index: int) -> "SpecialistTask":
        where = f"specialist_tasks[{index}]"
        o = _object(value, where=where, required={"task_id", "role", "question"})
        return cls(
            _identifier(o["task_id"], where=f"{where}.task_id"),
            _identifier(o["role"], where=f"{where}.role"),
            _string(o["question"], where=f"{where}.question"),
        )


@dataclass(frozen=True)
class ObservationArtifact:
    """Immutable non-metric input made available to selected specialists."""

    artifact_id: str
    path: str
    sha256: str
    media_type: str
    source_checkpoint_sha256: str
    allowed_task_ids: tuple[str, ...]

    @classmethod
    def parse(cls, value: Any, index: int) -> "ObservationArtifact":
        where = f"observation_artifacts[{index}]"
        o = _object(value, where=where, required={
            "artifact_id", "path", "sha256", "media_type",
            "source_checkpoint_sha256", "allowed_task_ids",
        })
        digest = _string(o["sha256"], where=f"{where}.sha256")
        checkpoint = _string(
            o["source_checkpoint_sha256"],
            where=f"{where}.source_checkpoint_sha256",
        )
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise SchemaError(f"{where}.sha256: expected lowercase SHA-256")
        if not re.fullmatch(r"[0-9a-f]{64}", checkpoint):
            raise SchemaError(
                f"{where}.source_checkpoint_sha256: expected lowercase SHA-256"
            )
        media_type = _string(o["media_type"], where=f"{where}.media_type")
        if not re.fullmatch(r"[a-z][a-z0-9.+-]*/[a-z0-9][a-z0-9.+-]*", media_type):
            raise SchemaError(f"{where}.media_type: invalid media type")
        allowed = o["allowed_task_ids"]
        if not isinstance(allowed, list) or not allowed:
            raise SchemaError(f"{where}.allowed_task_ids: expected non-empty array")
        task_ids = tuple(
            _identifier(item, where=f"{where}.allowed_task_ids[{i}]")
            for i, item in enumerate(allowed)
        )
        if len(set(task_ids)) != len(task_ids):
            raise SchemaError(f"{where}.allowed_task_ids: duplicate task ID")
        return cls(
            _identifier(o["artifact_id"], where=f"{where}.artifact_id"),
            _string(o["path"], where=f"{where}.path"),
            digest,
            media_type,
            checkpoint,
            task_ids,
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "artifact_id": self.artifact_id,
            "path": self.path,
            "sha256": self.sha256,
            "media_type": self.media_type,
            "source_checkpoint_sha256": self.source_checkpoint_sha256,
            "allowed_task_ids": list(self.allowed_task_ids),
        }


@dataclass(frozen=True)
class SpatialCatalogArtifact:
    """Hash-bound local candidate coordinates, never disclosed to vision."""

    path: str
    sha256: str
    source_checkpoint_sha256: str

    @classmethod
    def parse(cls, value: Any) -> "SpatialCatalogArtifact":
        where = "spatial_catalog"
        o = _object(value, where=where, required={
            "path", "sha256", "source_checkpoint_sha256",
        })
        digest = _string(o["sha256"], where=f"{where}.sha256")
        checkpoint = _string(
            o["source_checkpoint_sha256"],
            where=f"{where}.source_checkpoint_sha256",
        )
        for name, content in (("sha256", digest), ("source_checkpoint_sha256", checkpoint)):
            if not re.fullmatch(r"[0-9a-f]{64}", content):
                raise SchemaError(f"{where}.{name}: expected lowercase SHA-256")
        return cls(
            _string(o["path"], where=f"{where}.path"), digest, checkpoint
        )

    def as_dict(self) -> dict[str, str]:
        return {
            "path": self.path,
            "sha256": self.sha256,
            "source_checkpoint_sha256": self.source_checkpoint_sha256,
        }


@dataclass(frozen=True)
class Candidate:
    candidate_id: str
    action: Mapping[str, str]
    predicted_power_delta_w: float
    predicted_risk: float

    @classmethod
    def parse(cls, value: Any, index: int) -> "Candidate":
        where = f"candidates[{index}]"
        o = _object(value, where=where, required={
            "candidate_id", "action", "predicted_power_delta_w", "predicted_risk"
        })
        action = o["action"]
        if not isinstance(action, dict) or not action:
            raise SchemaError(f"{where}.action: expected non-empty object")
        clean: dict[str, str] = {}
        for key, val in action.items():
            clean[_identifier(key, where=f"{where}.action key")] = _string(
                val, where=f"{where}.action.{key}"
            )
        risk = _number(o["predicted_risk"], where=f"{where}.predicted_risk")
        if not 0.0 <= risk <= 1.0:
            raise SchemaError(f"{where}.predicted_risk: expected [0, 1]")
        return cls(
            _identifier(o["candidate_id"], where=f"{where}.candidate_id"),
            clean,
            _number(o["predicted_power_delta_w"], where=f"{where}.predicted_power_delta_w"),
            risk,
        )


@dataclass(frozen=True)
class Metrics:
    wns_ns: float
    tns_ns: float
    drc_count: int
    total_power_w: float
    lec: str
    checkpoint_sha256: str
    evidence_class: str

    @classmethod
    def parse(cls, value: Any, *, where: str = "metrics") -> "Metrics":
        o = _object(value, where=where, required={
            "wns_ns", "tns_ns", "drc_count", "total_power_w", "lec",
            "checkpoint_sha256", "evidence_class"
        })
        lec = _string(o["lec"], where=f"{where}.lec")
        if lec not in {"pass", "fail", "not_run"}:
            raise SchemaError(f"{where}.lec: invalid value {lec!r}")
        digest = _string(o["checkpoint_sha256"], where=f"{where}.checkpoint_sha256")
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise SchemaError(f"{where}.checkpoint_sha256: expected lowercase SHA-256")
        evidence = _string(o["evidence_class"], where=f"{where}.evidence_class")
        if evidence not in {"synthetic_smoke", "real_tool"}:
            raise SchemaError(f"{where}.evidence_class: invalid value {evidence!r}")
        power = _number(o["total_power_w"], where=f"{where}.total_power_w")
        if power < 0:
            raise SchemaError(f"{where}.total_power_w: expected >= 0")
        return cls(
            _number(o["wns_ns"], where=f"{where}.wns_ns"),
            _number(o["tns_ns"], where=f"{where}.tns_ns"),
            _integer(o["drc_count"], where=f"{where}.drc_count"),
            power,
            lec,
            digest,
            evidence,
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "wns_ns": self.wns_ns,
            "tns_ns": self.tns_ns,
            "drc_count": self.drc_count,
            "total_power_w": self.total_power_w,
            "lec": self.lec,
            "checkpoint_sha256": self.checkpoint_sha256,
            "evidence_class": self.evidence_class,
        }


@dataclass(frozen=True)
class EpisodeConfig:
    episode_id: str
    design: str
    objective: str
    max_rounds: int
    budgets: Mapping[str, int]
    reproducibility: Mapping[str, Any]
    gates: Gates
    specialist_provider: Mapping[str, Any]
    specialist_tasks: tuple[SpecialistTask, ...]
    observation_artifacts: tuple[ObservationArtifact, ...]
    spatial_catalog: SpatialCatalogArtifact | None
    candidates: tuple[Candidate, ...]
    eda_provider: Mapping[str, Any]

    def as_dict(self) -> dict[str, Any]:
        result = {
            "schema_version": SCHEMA_VERSION,
            "episode_id": self.episode_id,
            "design": self.design,
            "objective": self.objective,
            "max_rounds": self.max_rounds,
            "budgets": dict(self.budgets),
            "reproducibility": {
                "input_checkpoint_sha256": self.reproducibility["input_checkpoint_sha256"],
                "tool_revisions": dict(self.reproducibility["tool_revisions"]),
            },
            "gates": {
                "min_wns_ns": self.gates.min_wns_ns,
                "max_drc_count": self.gates.max_drc_count,
                "require_lec": self.gates.require_lec,
                "require_power_improvement": self.gates.require_power_improvement,
            },
            "specialist_provider": dict(self.specialist_provider),
            "specialist_tasks": [
                {"task_id": t.task_id, "role": t.role, "question": t.question}
                for t in self.specialist_tasks
            ],
            "candidates": [
                {
                    "candidate_id": c.candidate_id,
                    "action": dict(c.action),
                    "predicted_power_delta_w": c.predicted_power_delta_w,
                    "predicted_risk": c.predicted_risk,
                }
                for c in self.candidates
            ],
            "eda_provider": dict(self.eda_provider),
        }
        # Preserve the serialized shape of existing v1 episodes when there are
        # no visual or other non-metric observations.
        if self.observation_artifacts:
            result["observation_artifacts"] = [
                artifact.as_dict() for artifact in self.observation_artifacts
            ]
        if self.spatial_catalog is not None:
            result["spatial_catalog"] = self.spatial_catalog.as_dict()
        return result

    @classmethod
    def parse(cls, value: Any) -> "EpisodeConfig":
        o = _object(value, where="episode", required={
            "schema_version", "episode_id", "design", "objective", "max_rounds",
            "budgets", "reproducibility", "gates", "specialist_provider",
            "specialist_tasks", "candidates", "eda_provider"
        }, optional={"observation_artifacts", "spatial_catalog"})
        if o["schema_version"] != SCHEMA_VERSION:
            raise SchemaError(f"schema_version: expected {SCHEMA_VERSION!r}")
        tasks_raw = o["specialist_tasks"]
        candidates_raw = o["candidates"]
        if not isinstance(tasks_raw, list) or not tasks_raw:
            raise SchemaError("specialist_tasks: expected non-empty array")
        if not isinstance(candidates_raw, list) or not candidates_raw:
            raise SchemaError("candidates: expected non-empty array")
        tasks = tuple(SpecialistTask.parse(v, i) for i, v in enumerate(tasks_raw))
        candidates = tuple(Candidate.parse(v, i) for i, v in enumerate(candidates_raw))
        if len({t.task_id for t in tasks}) != len(tasks):
            raise SchemaError("specialist_tasks: duplicate task_id")
        if len({c.candidate_id for c in candidates}) != len(candidates):
            raise SchemaError("candidates: duplicate candidate_id")
        observations_raw = o.get("observation_artifacts", [])
        if not isinstance(observations_raw, list):
            raise SchemaError("observation_artifacts: expected array")
        observations = tuple(
            ObservationArtifact.parse(item, i) for i, item in enumerate(observations_raw)
        )
        if len({item.artifact_id for item in observations}) != len(observations):
            raise SchemaError("observation_artifacts: duplicate artifact_id")
        task_ids = {task.task_id for task in tasks}
        for item in observations:
            unknown = set(item.allowed_task_ids) - task_ids
            if unknown:
                raise SchemaError(
                    f"observation_artifacts.{item.artifact_id}: unknown allowed task IDs {sorted(unknown)}"
                )
        spatial_catalog = (
            SpatialCatalogArtifact.parse(o["spatial_catalog"])
            if "spatial_catalog" in o
            else None
        )
        if any(item.media_type.startswith("image/") for item in observations):
            if spatial_catalog is None:
                raise SchemaError(
                    "spatial_catalog is required when image observations can influence ranking"
                )
        if not isinstance(o["specialist_provider"], dict) or "kind" not in o["specialist_provider"]:
            raise SchemaError("specialist_provider: expected object containing kind")
        sp = o["specialist_provider"]
        ep = _object(
            o["eda_provider"], where="eda_provider", required={"kind"},
            optional={"baseline", "outcomes", "command", "timeout_s"}
        )
        budgets = _object(
            o["budgets"], where="budgets",
            required={"max_eda_runs", "max_parallel_specialists"},
        )
        clean_budgets = {
            "max_eda_runs": _integer(budgets["max_eda_runs"], where="budgets.max_eda_runs", minimum=1),
            "max_parallel_specialists": _integer(
                budgets["max_parallel_specialists"], where="budgets.max_parallel_specialists", minimum=1
            ),
        }
        reproducibility = _object(
            o["reproducibility"], where="reproducibility",
            required={"input_checkpoint_sha256", "tool_revisions"},
        )
        input_digest = _string(
            reproducibility["input_checkpoint_sha256"],
            where="reproducibility.input_checkpoint_sha256",
        )
        if not re.fullmatch(r"[0-9a-f]{64}", input_digest):
            raise SchemaError("reproducibility.input_checkpoint_sha256: expected lowercase SHA-256")
        tool_revisions = reproducibility["tool_revisions"]
        if not isinstance(tool_revisions, dict) or not tool_revisions:
            raise SchemaError("reproducibility.tool_revisions: expected non-empty object")
        clean_revisions = {
            _identifier(key, where="reproducibility.tool_revisions key"):
            _string(val, where=f"reproducibility.tool_revisions.{key}")
            for key, val in tool_revisions.items()
        }
        kind = _string(sp["kind"], where="specialist_provider.kind")
        if kind == "deterministic_local":
            _object(sp, where="specialist_provider", required={"kind"})
            clean_sp: Mapping[str, Any] = {"kind": kind}
        elif kind == "external_result_files":
            _object(sp, where="specialist_provider", required={"kind", "results"})
            if not isinstance(sp["results"], dict) or set(sp["results"]) != {t.task_id for t in tasks}:
                raise SchemaError("specialist_provider.results: keys must exactly match specialist task IDs")
            clean_results: dict[str, Any] = {}
            for task_id, spec in sp["results"].items():
                item = _object(
                    spec, where=f"specialist_provider.results.{task_id}",
                    required={"path", "sha256", "attestation"},
                )
                digest = _string(item["sha256"], where=f"specialist_provider.results.{task_id}.sha256")
                if not re.fullmatch(r"[0-9a-f]{64}", digest):
                    raise SchemaError(f"specialist_provider.results.{task_id}.sha256: expected lowercase SHA-256")
                attestation = _object(
                    item["attestation"], where=f"specialist_provider.results.{task_id}.attestation",
                    required={"provider", "execution_mode", "task_path"},
                )
                execution_mode = _string(
                    attestation["execution_mode"],
                    where=f"specialist_provider.results.{task_id}.attestation.execution_mode",
                )
                if execution_mode not in {
                    "in-session specialist subagent",
                    "codex-cli vision specialist",
                    "local deterministic pixel analyzer",
                }:
                    raise SchemaError(
                        f"specialist_provider.results.{task_id}.attestation.execution_mode: unsupported mode"
                    )
                clean_results[task_id] = {
                    "path": _string(item["path"], where=f"specialist_provider.results.{task_id}.path"),
                    "sha256": digest,
                    "attestation": {
                        "provider": _string(attestation["provider"], where="attestation.provider"),
                        "execution_mode": execution_mode,
                        "task_path": _string(attestation["task_path"], where="attestation.task_path"),
                    },
                }
            clean_sp = {"kind": kind, "results": clean_results}
        else:
            raise SchemaError(f"specialist_provider.kind: unsupported {kind!r}")
        eda_kind = _string(ep["kind"], where="eda_provider.kind")
        if eda_kind == "deterministic_smoke":
            _object(ep, where="eda_provider", required={"kind", "baseline", "outcomes"})
            Metrics.parse(ep["baseline"], where="eda_provider.baseline")
            if not isinstance(ep["outcomes"], dict):
                raise SchemaError("eda_provider.outcomes: expected object")
            expected_ids = {c.candidate_id for c in candidates}
            if set(ep["outcomes"]) != expected_ids:
                raise SchemaError("eda_provider.outcomes: keys must exactly match candidate IDs")
            for cid, metrics in ep["outcomes"].items():
                Metrics.parse(metrics, where=f"eda_provider.outcomes.{cid}")
        elif eda_kind == "external_command":
            _object(ep, where="eda_provider", required={"kind", "baseline", "command", "timeout_s"})
            Metrics.parse(ep["baseline"], where="eda_provider.baseline")
            if not isinstance(ep["command"], list) or not ep["command"] or not all(
                isinstance(x, str) and x for x in ep["command"]
            ):
                raise SchemaError("eda_provider.command: expected non-empty string array")
            _integer(ep["timeout_s"], where="eda_provider.timeout_s", minimum=1)
        else:
            raise SchemaError(f"eda_provider.kind: unsupported {eda_kind!r}")
        baseline_metrics = Metrics.parse(ep["baseline"], where="eda_provider.baseline")
        if baseline_metrics.checkpoint_sha256 != input_digest:
            raise SchemaError("reproducibility input hash must match the baseline checkpoint hash")
        max_rounds = _integer(o["max_rounds"], where="max_rounds", minimum=1)
        if max_rounds > clean_budgets["max_eda_runs"]:
            raise SchemaError("max_rounds exceeds budgets.max_eda_runs")
        return cls(
            _identifier(o["episode_id"], where="episode_id"),
            _identifier(o["design"], where="design"),
            _string(o["objective"], where="objective"),
            max_rounds,
            clean_budgets,
            {"input_checkpoint_sha256": input_digest, "tool_revisions": clean_revisions},
            Gates.parse(o["gates"]),
            clean_sp, tasks, observations, spatial_catalog, candidates, dict(ep),
        )


def load_config(path: Path) -> EpisodeConfig:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SchemaError(f"cannot load config {path}: {exc}") from exc
    return EpisodeConfig.parse(raw)
