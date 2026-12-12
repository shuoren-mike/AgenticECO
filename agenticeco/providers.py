"""Explicit provider interfaces and bundled deterministic smoke providers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping
import json
import hashlib
import subprocess

from .schema import Candidate, Metrics, SpecialistTask
from .visual_schema import (
    VISUAL_SCHEMA_VERSION,
    parse_visual_specialist_result,
    visual_ranking_signal,
)


@dataclass(frozen=True)
class SpecialistReport:
    task_id: str
    role: str
    findings: tuple[str, ...]
    recommended_candidate_ids: tuple[str, ...]
    provider_kind: str
    provider_provenance: Mapping[str, Any]
    confidence: str
    unresolved_items: tuple[str, ...]
    imported_result: Mapping[str, Any] | None = None
    imported_source_bytes: bytes | None = None
    ranking_signal: Mapping[str, Any] | None = None

    def as_dict(self) -> dict[str, Any]:
        result = {
            "task_id": self.task_id,
            "role": self.role,
            "findings": list(self.findings),
            "recommended_candidate_ids": list(self.recommended_candidate_ids),
            "provider_kind": self.provider_kind,
            "provider_provenance": dict(self.provider_provenance),
            "confidence": self.confidence,
            "unresolved_items": list(self.unresolved_items),
        }
        if self.ranking_signal:
            result["ranking_signal"] = dict(self.ranking_signal)
        return result


class SpecialistProvider(ABC):
    """Boundary for real CLI/API sub-agent implementations."""

    @property
    @abstractmethod
    def kind(self) -> str: ...

    @property
    @abstractmethod
    def real_subagent_api_used(self) -> bool: ...

    @property
    @abstractmethod
    def dispatch_mode(self) -> str: ...

    @property
    @abstractmethod
    def provenance(self) -> Mapping[str, Any]: ...

    @abstractmethod
    def run_one(self, task: SpecialistTask, candidates: tuple[Candidate, ...]) -> SpecialistReport: ...

    def fan_out(
        self,
        tasks: Iterable[SpecialistTask],
        candidates: tuple[Candidate, ...],
        *,
        max_workers: int | None = None,
        blinded_task_ids: set[str] | None = None,
    ) -> list[SpecialistReport]:
        ordered = list(tasks)
        workers = min(len(ordered), max_workers or len(ordered))
        blinded = blinded_task_ids or set()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [
                pool.submit(
                    self.run_one, task, (() if task.task_id in blinded else candidates)
                )
                for task in ordered
            ]
            return [future.result() for future in futures]


class DeterministicLocalSpecialists(SpecialistProvider):
    """Offline smoke fixture. It never claims to have launched a real agent."""

    @property
    def kind(self) -> str:
        return "deterministic_local"

    @property
    def real_subagent_api_used(self) -> bool:
        return False

    @property
    def dispatch_mode(self) -> str:
        return "thread_pool_parallel"

    @property
    def provenance(self) -> Mapping[str, Any]:
        return {
            "provider": "deterministic_local",
            "implementation": type(self).__name__,
            "real_subagent_api_used": False,
            "warning": "offline fixture; no real subagent was launched",
        }

    def run_one(self, task: SpecialistTask, candidates: tuple[Candidate, ...]) -> SpecialistReport:
        ids = tuple(c.candidate_id for c in candidates)
        by_role = {
            "timing": ("compare post-route WNS/TNS after each action", ids),
            "hbt_topology": ("preserve tier and cross-tier connectivity", tuple(reversed(ids))),
            "physical_risk": ("reject any candidate with detailed-route violations", ids),
            "formal": ("require independent LEC evidence when configured", ids),
        }
        finding, order = by_role.get(task.role, ("inspect the bounded candidate contract", ids))
        return SpecialistReport(
            task.task_id, task.role, (finding, task.question), order, self.kind,
            self.provenance, "deterministic_fixture",
            ("requires real provider and real tool evidence",),
        )


def _strict_imported_result(value: Any, *, where: str) -> Mapping[str, Any]:
    def exact(obj: Any, keys: set[str], label: str) -> Mapping[str, Any]:
        if not isinstance(obj, dict) or set(obj) != keys:
            got = sorted(obj) if isinstance(obj, dict) else type(obj).__name__
            raise ValueError(f"{label}: expected exactly {sorted(keys)}, got {got}")
        return obj

    root = exact(value, {
        "schema", "generated_utc", "role", "provider_provenance", "claims",
        "unresolved", "recommended_experiments", "forbidden_shortcuts",
    }, where)
    if root["schema"] != "agenticeco.specialist_result.v1":
        raise ValueError(f"{where}.schema: unsupported value")
    provenance = exact(root["provider_provenance"], {
        "provider", "execution_mode", "task_path", "method", "network_used",
        "external_api_export", "project_files_modified", "output_scope",
    }, f"{where}.provider_provenance")
    if not all(isinstance(provenance[key], str) and provenance[key] for key in (
        "provider", "execution_mode", "task_path", "method", "output_scope"
    )):
        raise ValueError(f"{where}.provider_provenance: invalid string field")
    if not all(isinstance(provenance[key], bool) for key in (
        "network_used", "external_api_export", "project_files_modified"
    )):
        raise ValueError(f"{where}.provider_provenance: invalid boolean field")
    if not isinstance(root["claims"], list) or not root["claims"]:
        raise ValueError(f"{where}.claims: expected non-empty array")
    for index, claim in enumerate(root["claims"]):
        c = exact(claim, {"claim", "evidence_paths", "calculation", "confidence"}, f"{where}.claims[{index}]")
        if not isinstance(c["claim"], str) or not c["claim"] or not isinstance(c["confidence"], (int, float)):
            raise ValueError(f"{where}.claims[{index}]: invalid claim/confidence")
        if not 0 <= float(c["confidence"]) <= 1 or not isinstance(c["calculation"], dict):
            raise ValueError(f"{where}.claims[{index}]: invalid confidence/calculation")
        if not isinstance(c["evidence_paths"], list) or not c["evidence_paths"]:
            raise ValueError(f"{where}.claims[{index}].evidence_paths: expected non-empty array")
        for eidx, evidence in enumerate(c["evidence_paths"]):
            e = exact(evidence, {"path", "line_ranges", "supports"}, f"{where}.claims[{index}].evidence_paths[{eidx}]")
            if not isinstance(e["path"], str) or not e["path"].startswith("/") or not isinstance(e["supports"], str):
                raise ValueError(f"{where}.claims[{index}].evidence_paths[{eidx}]: invalid path/support")
            if not isinstance(e["line_ranges"], list):
                raise ValueError(f"{where}.claims[{index}].evidence_paths[{eidx}].line_ranges: expected array")
    if not isinstance(root["unresolved"], list):
        raise ValueError(f"{where}.unresolved: expected array")
    for index, item in enumerate(root["unresolved"]):
        exact(item, {"item", "reason"}, f"{where}.unresolved[{index}]")
    if not isinstance(root["recommended_experiments"], list):
        raise ValueError(f"{where}.recommended_experiments: expected array")
    experiment_shapes = (
        {
            "id", "priority", "objective", "design", "isolation", "variant_changes",
            "stages", "expected_observation_not_a_claim",
        },
        {"id", "priority", "objective", "design", "variant_changes", "gates"},
        {"id", "priority", "objective", "requirements", "source_seam"},
    )
    for index, experiment in enumerate(root["recommended_experiments"]):
        if not isinstance(experiment, dict) or set(experiment) not in experiment_shapes:
            got = sorted(experiment) if isinstance(experiment, dict) else type(experiment).__name__
            raise ValueError(
                f"{where}.recommended_experiments[{index}]: unknown strict shape {got}"
            )
        if (
            not isinstance(experiment["id"], str)
            or not experiment["id"]
            or not isinstance(experiment["objective"], str)
            or not experiment["objective"]
            or isinstance(experiment["priority"], bool)
            or not isinstance(experiment["priority"], int)
            or experiment["priority"] < 0
        ):
            raise ValueError(f"{where}.recommended_experiments[{index}]: invalid common fields")
    if not isinstance(root["forbidden_shortcuts"], list) or not all(
        isinstance(item, str) for item in root["forbidden_shortcuts"]
    ):
        raise ValueError(f"{where}.forbidden_shortcuts: expected string array")
    return root


class ExternalResultFileSpecialists(SpecialistProvider):
    """Import exact-hash results from real subagents dispatched outside this process.

    This provider does not claim runtime dispatch. The root-supplied attestation
    and the result's internal provenance must match exactly.
    """

    def __init__(self, results: Mapping[str, Any]):
        self.results = dict(results)

    @property
    def kind(self) -> str:
        return "external_result_files"

    @property
    def real_subagent_api_used(self) -> bool:
        return True

    @property
    def dispatch_mode(self) -> str:
        return "parallel_file_import_of_root_attested_results"

    @property
    def provenance(self) -> Mapping[str, Any]:
        return {
            "provider": self.kind,
            "implementation": type(self).__name__,
            "real_subagent_api_used": True,
            "runtime_dispatched": False,
            "attestation_scope": "root-supplied exact file hash plus matching internal provenance",
        }

    def run_one(self, task: SpecialistTask, candidates: tuple[Candidate, ...]) -> SpecialistReport:
        spec = self.results[task.task_id]
        path = Path(spec["path"])
        source = path.read_bytes()
        digest = hashlib.sha256(source).hexdigest()
        if digest != spec["sha256"]:
            raise ValueError(f"external specialist {task.task_id}: SHA-256 mismatch")
        try:
            decoded = json.loads(source)
        except json.JSONDecodeError as exc:
            raise ValueError(f"external specialist {task.task_id}: invalid JSON") from exc
        if isinstance(decoded, dict) and decoded.get("schema") == VISUAL_SCHEMA_VERSION:
            raw = parse_visual_specialist_result(
                decoded,
                expected_task_id=task.task_id,
                expected_role=task.role,
                where=f"external specialist {task.task_id}",
            )
            actual = raw["provider_provenance"]
            attestation = spec["attestation"]
            for key in ("provider", "execution_mode", "task_path"):
                if actual[key] != attestation[key]:
                    raise ValueError(
                        f"external specialist {task.task_id}: provenance mismatch for {key}"
                    )
            assessment = raw["visual_assessment"]
            findings = (
                "visual assessment is usable" if assessment["usable"]
                else "visual assessment is unusable",
                f"tier={assessment['tier']} repair_side={assessment['repair_side']}",
            )
            return SpecialistReport(
                task.task_id,
                task.role,
                findings,
                (),
                self.kind,
                {
                    **self.provenance,
                    "attested_provider": dict(attestation),
                    "source_sha256": digest,
                    "specialist_schema": VISUAL_SCHEMA_VERSION,
                },
                f"{float(assessment['confidence']):.6f}",
                (() if assessment["usable"] else ("visual evidence unusable",)),
                imported_result=raw,
                imported_source_bytes=source,
                ranking_signal=visual_ranking_signal(raw),
            )

        raw = _strict_imported_result(decoded, where=f"external specialist {task.task_id}")
        actual = raw["provider_provenance"]
        attestation = spec["attestation"]
        for key in ("provider", "execution_mode", "task_path"):
            if actual[key] != attestation[key]:
                raise ValueError(f"external specialist {task.task_id}: provenance mismatch for {key}")
        findings = tuple(claim["claim"] for claim in raw["claims"])
        unresolved = tuple(item["item"] for item in raw["unresolved"])
        return SpecialistReport(
            task.task_id, task.role, findings, (), self.kind,
            {**self.provenance, "attested_provider": dict(attestation), "source_sha256": digest},
            "imported_claim_confidence_in_source", unresolved,
            imported_result=raw, imported_source_bytes=source,
        )


def specialist_provider_from_config(config: Mapping[str, Any]) -> SpecialistProvider:
    if config["kind"] == "deterministic_local":
        return DeterministicLocalSpecialists()
    if config["kind"] == "external_result_files":
        return ExternalResultFileSpecialists(config["results"])
    raise ValueError(f"unsupported specialist provider: {config['kind']}")


@dataclass(frozen=True)
class EdaReceipt:
    candidate_id: str
    metrics: Metrics
    provider_kind: str
    stdout: bytes
    stderr: bytes
    return_code: int
    rollback_token: str


class EdaProvider(ABC):
    @property
    @abstractmethod
    def kind(self) -> str: ...

    @abstractmethod
    def baseline(self) -> Metrics: ...

    @abstractmethod
    def execute(self, candidate: Candidate, round_no: int) -> EdaReceipt: ...

    @abstractmethod
    def rollback(self, rollback_token: str) -> Mapping[str, Any]: ...


class DeterministicSmokeEda(EdaProvider):
    """Stateful synthetic EDA fixture used only to test orchestration control flow."""

    def __init__(self, baseline: Mapping[str, Any], outcomes: Mapping[str, Any]):
        self._baseline = Metrics.parse(baseline, where="eda_provider.baseline")
        self._outcomes = {key: Metrics.parse(val, where=f"eda_provider.outcomes.{key}") for key, val in outcomes.items()}
        self._state = self._baseline.checkpoint_sha256

    @property
    def kind(self) -> str:
        return "deterministic_smoke"

    def baseline(self) -> Metrics:
        return self._baseline

    def execute(self, candidate: Candidate, round_no: int) -> EdaReceipt:
        before = self._state
        metrics = self._outcomes[candidate.candidate_id]
        self._state = metrics.checkpoint_sha256
        body = {
            "fixture": True,
            "warning": "synthetic smoke evidence; not a TaiWei/OpenROAD result",
            "candidate_id": candidate.candidate_id,
            "round": round_no,
            "metrics": metrics.as_dict(),
        }
        return EdaReceipt(
            candidate.candidate_id, metrics, self.kind,
            (json.dumps(body, sort_keys=True) + "\n").encode(), b"", 0, before,
        )

    def rollback(self, rollback_token: str) -> Mapping[str, Any]:
        before = self._state
        self._state = rollback_token
        return {"provider_kind": self.kind, "from": before, "to": rollback_token, "restored": True}


class ExternalCommandEda(EdaProvider):
    """Run an explicit argv (no shell) that emits one strict metrics JSON object.

    The command receives the candidate request on stdin. A backend adapter can
    bind this interface to a TaiWei runner without changing the orchestrator.
    """

    def __init__(self, baseline: Mapping[str, Any], command: list[str], timeout_s: int, cwd: Path):
        self._baseline = Metrics.parse(baseline, where="eda_provider.baseline")
        self.command = list(command)
        self.timeout_s = timeout_s
        self.cwd = cwd
        self._state = self._baseline.checkpoint_sha256

    @property
    def kind(self) -> str:
        return "external_command"

    def baseline(self) -> Metrics:
        return self._baseline

    def execute(self, candidate: Candidate, round_no: int) -> EdaReceipt:
        request = {"candidate_id": candidate.candidate_id, "action": dict(candidate.action), "round": round_no}
        proc = subprocess.run(
            self.command, cwd=self.cwd, input=json.dumps(request).encode(),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=self.timeout_s, check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"EDA command failed rc={proc.returncode}")
        try:
            metrics = Metrics.parse(json.loads(proc.stdout), where="external_command.stdout")
        except (json.JSONDecodeError, ValueError) as exc:
            raise RuntimeError(f"EDA command returned invalid metrics: {exc}") from exc
        before = self._state
        self._state = metrics.checkpoint_sha256
        return EdaReceipt(candidate.candidate_id, metrics, self.kind, proc.stdout, proc.stderr, proc.returncode, before)

    def rollback(self, rollback_token: str) -> Mapping[str, Any]:
        # This records logical checkpoint selection. A production adapter must
        # bind the token to a copy-on-write checkpoint reload command.
        before = self._state
        self._state = rollback_token
        return {
            "provider_kind": self.kind, "from": before, "to": rollback_token,
            "restored": False, "scope": "logical_checkpoint_token_only",
            "reason": "production adapter has not bound a physical checkpoint reload command",
        }


def provider_from_config(config: Mapping[str, Any], cwd: Path) -> EdaProvider:
    if config["kind"] == "deterministic_smoke":
        return DeterministicSmokeEda(config["baseline"], config["outcomes"])
    if config["kind"] == "external_command":
        return ExternalCommandEda(config["baseline"], config["command"], config["timeout_s"], cwd)
    raise ValueError(f"unsupported EDA provider: {config['kind']}")
