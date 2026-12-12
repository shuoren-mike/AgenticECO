"""Executable AgenticECO episode: fan-out, algorithm, EDA, verify, reflect."""

from __future__ import annotations

from pathlib import Path
from typing import Any
import json
import subprocess
import sys

from .ledger import EvidenceLedger, sha256_bytes
from .providers import provider_from_config, specialist_provider_from_config
from .schema import Candidate, EpisodeConfig
from .spatial_mapper import parse_spatial_catalog
from .verifier import IndependentGateVerifier


class EpisodeOrchestrator:
    def __init__(self, config: EpisodeConfig, output_root: Path):
        self.config = config
        self.output_root = Path(output_root)

    def _bind_observation_artifacts(self, ledger: EvidenceLedger) -> dict[str, dict[str, Any]]:
        bound: dict[str, dict[str, Any]] = {}
        for observation in self.config.observation_artifacts:
            source = Path(observation.path)
            if not source.is_absolute():
                source = Path.cwd() / source
            try:
                data = source.read_bytes()
            except OSError as exc:
                raise RuntimeError(
                    f"cannot read observation artifact {observation.artifact_id}: {exc}"
                ) from exc
            actual = sha256_bytes(data)
            if actual != observation.sha256:
                raise RuntimeError(
                    f"observation artifact {observation.artifact_id}: SHA-256 mismatch"
                )
            suffix = source.suffix.lower()
            if not suffix or len(suffix) > 12 or not suffix[1:].isalnum():
                suffix = ".bin"
            artifact = ledger.write_artifact(
                f"observations/artifacts/{observation.artifact_id}{suffix}", data
            )
            bound[observation.artifact_id] = {
                "artifact_id": observation.artifact_id,
                **artifact,
                "media_type": observation.media_type,
                "source_checkpoint_sha256": observation.source_checkpoint_sha256,
                "allowed_task_ids": list(observation.allowed_task_ids),
            }
        if bound:
            ledger.append("OBSERVE.artifacts_bound", {
                "count": len(bound),
                "artifacts": [bound[key] for key in sorted(bound)],
                "hash_mismatch_fails_closed": True,
            })
        return bound

    def _bind_spatial_catalog(
        self, ledger: EvidenceLedger
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        spec = self.config.spatial_catalog
        if spec is None:
            return None, None
        source = Path(spec.path)
        if not source.is_absolute():
            source = Path.cwd() / source
        try:
            data = source.read_bytes()
        except OSError as exc:
            raise RuntimeError(f"cannot read spatial catalog: {exc}") from exc
        actual = sha256_bytes(data)
        if actual != spec.sha256:
            raise RuntimeError("spatial catalog: SHA-256 mismatch")
        try:
            decoded = json.loads(data)
        except json.JSONDecodeError as exc:
            raise RuntimeError("spatial catalog: invalid JSON") from exc
        parsed = dict(parse_spatial_catalog(
            decoded, {candidate.candidate_id for candidate in self.config.candidates}
        ))
        artifact = ledger.write_artifact(
            "observations/spatial_candidate_catalog.json", data
        )
        bound = {
            **artifact,
            "source_checkpoint_sha256": spec.source_checkpoint_sha256,
            "disclosed_to_visual_specialists": False,
        }
        ledger.append("OBSERVE.spatial_catalog_bound", {
            "artifact": bound,
            "candidate_count": len(parsed["candidates"]),
            "hash_mismatch_fails_closed": True,
        })
        return parsed, bound

    def _run_spatial_mapper(
        self,
        ledger: EvidenceLedger,
        spatial_catalog: dict[str, Any],
        visual_signals: list[dict[str, Any]],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        request = {
            "spatial_catalog": spatial_catalog,
            "visual_signals": visual_signals,
        }
        mapper_dir = "algorithms/spatial_mapper_v1"
        source_artifact = ledger.write_artifact(
            f"{mapper_dir}/source.py",
            (Path(__file__).parent / "spatial_mapper.py").read_bytes(),
        )
        input_artifact = ledger.write_json_artifact(
            f"{mapper_dir}/input.json", request
        )
        source_path = ledger.root / source_artifact["path"]
        input_path = ledger.root / input_artifact["path"]
        argv = [sys.executable, str(source_path), "--request", str(input_path)]
        command_artifact = ledger.write_json_artifact(
            f"{mapper_dir}/command.json",
            {
                "argv": argv,
                "shell": False,
                "frozen_source_sha256": source_artifact["sha256"],
                "frozen_input_sha256": input_artifact["sha256"],
            },
        )
        proc = subprocess.run(
            argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False
        )
        artifacts = {
            "frozen_source": source_artifact,
            "input": input_artifact,
            "output": ledger.write_artifact(f"{mapper_dir}/output.json", proc.stdout),
            "stderr_artifact": ledger.write_artifact(
                f"{mapper_dir}/stderr.log", proc.stderr
            ),
            "command": command_artifact,
            "status": ledger.write_json_artifact(
                f"{mapper_dir}/status.json", {"return_code": proc.returncode}
            ),
        }
        if proc.returncode != 0:
            raise RuntimeError(
                "spatial mapper failed rc="
                f"{proc.returncode}: {proc.stderr.decode(errors='replace')}"
            )
        output = json.loads(proc.stdout)
        if output.get("algorithm") != "spatial_mapper_v1":
            raise RuntimeError("spatial mapper emitted an invalid contract")
        return output, artifacts

    def _run_algorithm(
        self,
        ledger: EvidenceLedger,
        reports: list[dict[str, Any]],
        excluded: set[str],
        round_no: int,
        spatial_mapping: dict[str, Any] | None,
    ) -> tuple[dict[str, Any], bytes, bytes, dict[str, Any]]:
        candidates = [
            {
                "candidate_id": c.candidate_id,
                "action": dict(c.action),
                "predicted_power_delta_w": c.predicted_power_delta_w,
                "predicted_risk": c.predicted_risk,
            }
            for c in self.config.candidates
        ]
        request = {
            "candidates": candidates,
            "specialist_reports": reports,
            "excluded_candidate_ids": sorted(excluded),
        }
        if spatial_mapping is not None:
            request["spatial_mapping"] = spatial_mapping
        algorithm_dir = f"algorithms/rank_candidates_v1/round_{round_no:03d}"
        source_artifact = ledger.write_artifact(
            f"{algorithm_dir}/source.py",
            (Path(__file__).parent / "algorithm_assist.py").read_bytes(),
        )
        input_artifact = ledger.write_json_artifact(f"{algorithm_dir}/input.json", request)
        source_path = ledger.root / source_artifact["path"]
        input_path = ledger.root / input_artifact["path"]
        argv = [sys.executable, str(source_path), "--request", str(input_path)]
        command_artifact = ledger.write_json_artifact(f"{algorithm_dir}/command.json", {
            "argv": argv,
            "shell": False,
            "frozen_source_sha256": source_artifact["sha256"],
            "frozen_input_sha256": input_artifact["sha256"],
        })
        proc = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        artifacts = {
            "frozen_source": source_artifact,
            "input": input_artifact,
            "output": ledger.write_artifact(f"{algorithm_dir}/output.json", proc.stdout),
            "stderr_artifact": ledger.write_artifact(f"{algorithm_dir}/stderr.log", proc.stderr),
            "command": command_artifact,
            "status": ledger.write_json_artifact(
                f"{algorithm_dir}/status.json", {"return_code": proc.returncode}
            ),
        }
        if proc.returncode != 0:
            raise RuntimeError(f"algorithm helper failed rc={proc.returncode}: {proc.stderr.decode(errors='replace')}")
        output = json.loads(proc.stdout)
        if set(output) != {"algorithm", "ranking"} or output["algorithm"] != "rank_candidates_v1":
            raise RuntimeError("algorithm helper emitted an invalid contract")
        return output, proc.stdout, proc.stderr, artifacts

    def run(self) -> dict[str, Any]:
        episode_dir = self.output_root / self.config.episode_id
        ledger = EvidenceLedger(episode_dir, create=True)
        try:
            request = self.config.as_dict()
            request_artifact = ledger.write_json_artifact("episode_request.json", request)
            config_ref = ledger.add_json_blob(request)
            ledger.append("OBSERVE.episode_started", {"config": config_ref, "artifact": request_artifact})

            observation_refs = self._bind_observation_artifacts(ledger)
            spatial_catalog, spatial_catalog_ref = self._bind_spatial_catalog(ledger)

            # OBSERVE precedes diagnosis. Specialists cite this immutable input,
            # never prose emitted by an operator.
            eda = provider_from_config(self.config.eda_provider, Path.cwd())
            baseline = eda.baseline()
            baseline_ref = ledger.add_json_blob(baseline.as_dict())
            baseline_artifact = ledger.write_json_artifact("observations/baseline_metrics.json", baseline.as_dict())
            ledger.append("OBSERVE.baseline_observed", {
                "provider": {"kind": eda.kind, "implementation": type(eda).__name__},
                "metrics": baseline_ref,
                "artifact": baseline_artifact,
            })

            candidates_contract = [
                {
                    "candidate_id": c.candidate_id,
                    "action": dict(c.action),
                    "predicted_power_delta_w": c.predicted_power_delta_w,
                    "predicted_risk": c.predicted_risk,
                }
                for c in self.config.candidates
            ]
            candidates_ref = ledger.add_json_blob(candidates_contract)
            ledger.write_json_artifact("plans/candidate_allow_list.json", candidates_contract)

            specialists = specialist_provider_from_config(self.config.specialist_provider)
            task_artifacts: dict[str, dict[str, Any]] = {}
            task_observations: dict[str, list[dict[str, Any]]] = {}
            visual_task_ids: set[str] = set()
            for task in self.config.specialist_tasks:
                allowed_observations = [
                    observation_refs[item.artifact_id]
                    for item in self.config.observation_artifacts
                    if task.task_id in item.allowed_task_ids
                ]
                task_observations[task.task_id] = allowed_observations
                visual_task = any(
                    item["media_type"].startswith("image/")
                    for item in allowed_observations
                )
                if visual_task:
                    visual_task_ids.add(task.task_id)
                expected_schema = (
                    "agenticeco.visual_specialist_result/v1"
                    if visual_task else "agenticeco.specialist-result/v1"
                )
                allowed_inputs = [baseline_artifact["path"]]
                if not visual_task:
                    allowed_inputs.append("plans/candidate_allow_list.json")
                allowed_inputs.extend(item["path"] for item in allowed_observations)
                packet = {
                    "schema_version": "agenticeco.specialist-task/v1",
                    "task_id": task.task_id,
                    "role": task.role,
                    "question": task.question,
                    "allowed_inputs": allowed_inputs,
                    "observation_artifacts": allowed_observations,
                    "candidate_contract_disclosed": not visual_task,
                    "spatial_catalog_disclosed": False,
                    "allowed_tools": ["read_immutable_episode_artifacts"],
                    "expected_output_schema": expected_schema,
                    "provider": {
                        "kind": specialists.kind,
                        "implementation": type(specialists).__name__,
                        "real_subagent_api": specialists.real_subagent_api_used,
                        "provenance": dict(specialists.provenance),
                    },
                }
                task_artifacts[task.task_id] = ledger.write_json_artifact(
                    f"tasks/{task.task_id}/task.json", packet
                )
            ledger.append("FANOUT_DIAGNOSE.dispatched", {
                "provider": dict(specialists.provenance),
                "dispatch_mode": specialists.dispatch_mode,
                "max_workers": min(
                    len(self.config.specialist_tasks), self.config.budgets["max_parallel_specialists"]
                ),
                "task_count": len(self.config.specialist_tasks),
                "tasks": list(task_artifacts.values()),
            })
            reports_obj = specialists.fan_out(
                self.config.specialist_tasks,
                self.config.candidates,
                max_workers=self.config.budgets["max_parallel_specialists"],
                blinded_task_ids=visual_task_ids,
            )
            reports: list[dict[str, Any]] = []
            report_refs = []
            for report in reports_obj:
                if report.imported_result is not None and report.imported_result.get("schema") == "agenticeco.visual_specialist_result/v1":
                    expected_observations = {
                        item["artifact_id"]: item["sha256"]
                        for item in task_observations[report.task_id]
                    }
                    actual_observations = {
                        item["artifact_id"]: item["sha256"]
                        for item in report.imported_result["observation_artifacts"]
                    }
                    if actual_observations != expected_observations:
                        raise RuntimeError(
                            f"visual specialist {report.task_id}: observation binding mismatch"
                        )
                imported_artifact = None
                if report.imported_source_bytes is not None:
                    imported_artifact = ledger.write_artifact(
                        f"tasks/{report.task_id}/imported_result.raw.json",
                        report.imported_source_bytes,
                    )
                    if imported_artifact["sha256"] != report.provider_provenance["source_sha256"]:
                        raise RuntimeError("imported specialist result hash changed during preservation")
                citations = [
                    {"kind": "baseline_metrics", **baseline_artifact},
                    {"kind": "task_packet", **task_artifacts[report.task_id]},
                    *[
                        {"kind": "observation_artifact", **item}
                        for item in task_observations[report.task_id]
                    ],
                ]
                if not any(
                    item["media_type"].startswith("image/")
                    for item in task_observations[report.task_id]
                ):
                    citations.insert(1, {
                        "kind": "candidate_contract",
                        "sha256": candidates_ref["sha256"],
                    })
                if imported_artifact is not None:
                    citations.append({"kind": "imported_specialist_result", **imported_artifact})
                enriched = {
                    "schema_version": "agenticeco.specialist-result/v1",
                    **report.as_dict(),
                    "claims_are_metrics": False,
                    "evidence_citations": citations,
                }
                if report.imported_result is not None:
                    enriched["imported_claim_evidence"] = report.imported_result
                reports.append(enriched)
                artifact = ledger.write_json_artifact(f"tasks/{report.task_id}/result.json", enriched)
                report_refs.append({"blob": ledger.add_json_blob(enriched), "artifact": artifact})
            ledger.append("FANOUT_DIAGNOSE.completed", {
                "provider_kind": specialists.kind,
                "real_subagent_api": specialists.real_subagent_api_used,
                "task_count": len(reports),
                "reports": report_refs,
            })
            ledger.append("SYNTHESIZE.completed", {
                "hypotheses": ["rank bounded physical actions", "reject on independent hard-gate failure"],
                "metric_source": baseline_artifact,
                "agent_prose_is_metric": False,
            })

            visual_signals = [
                {"task_id": report["task_id"], **dict(report["ranking_signal"])}
                for report in reports
                if report.get("ranking_signal", {}).get("kind") == "visual_bbox_v1"
            ]
            spatial_mapping: dict[str, Any] | None = None
            spatial_mapping_artifacts: dict[str, Any] | None = None
            if visual_signals:
                if spatial_catalog is None or spatial_catalog_ref is None:
                    raise RuntimeError(
                        "visual signal cannot influence ranking without a bound spatial catalog"
                    )
                spatial_mapping, spatial_mapping_artifacts = self._run_spatial_mapper(
                    ledger, spatial_catalog, visual_signals
                )
                ledger.append("ALGORITHM_ASSIST.spatial_mapper_executed", {
                    "name": "spatial_mapper_v1",
                    "visual_raw_can_select_actions": False,
                    "spatial_catalog": spatial_catalog_ref,
                    "result": ledger.add_json_blob(spatial_mapping),
                    "artifacts": spatial_mapping_artifacts,
                })

            verifier = IndependentGateVerifier()
            excluded: set[str] = set()
            candidate_by_id: dict[str, Candidate] = {c.candidate_id: c for c in self.config.candidates}
            attempts: list[dict[str, Any]] = []
            accepted: str | None = None
            last_reflection: dict[str, Any] = {
                "failure_class": None,
                "next_hypothesis": "none; no attempt yet",
                "memory_destinations": ["episode_notes"],
            }
            for round_no in range(1, self.config.max_rounds + 1):
                algorithm, stdout, stderr, algorithm_artifacts = self._run_algorithm(
                    ledger, reports, excluded, round_no, spatial_mapping
                )
                algorithm_ref = ledger.add_json_blob(algorithm)
                ledger.append("ALGORITHM_ASSIST.executed", {
                    "round": round_no,
                    "name": algorithm["algorithm"],
                    "stdout": ledger.add_blob(stdout, media_type="application/json"),
                    "stderr": ledger.add_blob(stderr, media_type="text/plain"),
                    "result": algorithm_ref,
                    **algorithm_artifacts,
                })
                if not algorithm["ranking"]:
                    ledger.append("REFLECT.exhausted", {"round": round_no, "excluded_candidate_ids": sorted(excluded)})
                    break
                selected_id = algorithm["ranking"][0]["candidate_id"]
                selected_ranking = algorithm["ranking"][0]
                candidate = candidate_by_id[selected_id]
                plan_artifact = ledger.write_json_artifact(f"plans/round_{round_no:03d}_selected.json", {
                    "round": round_no,
                    "candidate_id": selected_id,
                    "action": dict(candidate.action),
                    "rejection_conditions": ["wns", "drc", "lec", "power"],
                    "ranking_output": algorithm_artifacts["output"],
                    "ranking_causality": selected_ranking,
                })
                ledger.append("PLAN.action_selected", {
                    "round": round_no, "candidate_id": selected_id,
                    "action": dict(candidate.action), "ranking_causality": selected_ranking,
                })

                receipt = eda.execute(candidate, round_no)
                metrics_ref = ledger.add_json_blob(receipt.metrics.as_dict())
                execution_dir = f"executions/round_{round_no:03d}_{selected_id}"
                execution_artifacts = {
                    "request": ledger.write_json_artifact(f"{execution_dir}/request.json", {
                        "candidate_id": selected_id, "action": dict(candidate.action), "plan": plan_artifact,
                    }),
                    "stdout": ledger.write_artifact(f"{execution_dir}/stdout.log", receipt.stdout),
                    "stderr": ledger.write_artifact(f"{execution_dir}/stderr.log", receipt.stderr),
                    "status": ledger.write_json_artifact(f"{execution_dir}/STATUS.json", {
                        "return_code": receipt.return_code,
                        "provider_kind": receipt.provider_kind,
                        "checkpoint_sha256": receipt.metrics.checkpoint_sha256,
                    }),
                    "metrics": ledger.write_json_artifact(f"{execution_dir}/metrics.json", receipt.metrics.as_dict()),
                    "provider_source": ledger.write_artifact(
                        f"{execution_dir}/provider_source.py",
                        (Path(__file__).parent / "providers.py").read_bytes(),
                    ),
                    "provider_config": ledger.write_json_artifact(
                        f"{execution_dir}/provider_config.json", dict(self.config.eda_provider)
                    ),
                    "checkpoint": ledger.write_json_artifact(
                        f"{execution_dir}/checkpoint.json",
                        {
                            "sha256": receipt.metrics.checkpoint_sha256,
                            "materialized_in_episode": False,
                            "reason": (
                                "synthetic fixture has no physical checkpoint"
                                if receipt.metrics.evidence_class == "synthetic_smoke"
                                else "external provider returned a hash; adapter did not return checkpoint bytes"
                            ),
                        },
                    ),
                }
                ledger.append("EXECUTE.completed", {
                    "round": round_no,
                    "candidate_id": selected_id,
                    "provider_kind": receipt.provider_kind,
                    "return_code": receipt.return_code,
                    "metrics": metrics_ref,
                    "stdout": ledger.add_blob(receipt.stdout, media_type="application/json"),
                    "stderr": ledger.add_blob(receipt.stderr, media_type="text/plain"),
                    "artifacts": execution_artifacts,
                })

                verdict = verifier.verify(baseline, receipt.metrics, self.config.gates)
                verdict_dict = verdict.as_dict()
                verification_artifact = ledger.write_json_artifact(
                    f"verification/round_{round_no:03d}_{selected_id}/strict_gate.json",
                    {
                        "schema_version": "agenticeco.verification/v1",
                        "candidate_metrics": execution_artifacts["metrics"],
                        "baseline_metrics": baseline_artifact,
                        "operator_or_specialist_prose_consulted": False,
                        "verifier": "strict_gate_v1",
                        "verdict": verdict_dict,
                    },
                )
                verifier_source = ledger.write_artifact(
                    f"verification/round_{round_no:03d}_{selected_id}/verifier_source.py",
                    (Path(__file__).parent / "verifier.py").read_bytes(),
                )
                ledger.append("FANOUT_VERIFY.independent_completed", {
                    "round": round_no, "candidate_id": selected_id,
                    "verifier": "strict_gate_v1", "verdict": verdict_dict,
                    "artifact": verification_artifact,
                    "frozen_verifier_source": verifier_source,
                })
                attempts.append({
                    "round": round_no,
                    "candidate_id": selected_id,
                    "ranking_causality": selected_ranking,
                    "metrics": receipt.metrics.as_dict(),
                    "verdict": verdict_dict,
                })
                if verdict.gate_pass:
                    accepted = selected_id
                    ledger.append("DECIDE.action_committed", {
                        "round": round_no, "candidate_id": selected_id,
                        "scientific_claim_eligible": verdict.scientific_claim_eligible,
                    })
                    break

                excluded.add(selected_id)
                last_reflection = {
                    "failure_class": "physical_action",
                    "failed_candidate_id": selected_id,
                    "failed_checks": list(verdict.reasons),
                    "next_hypothesis": "exclude failed action and re-rank",
                    "memory_destinations": ["episode_notes"],
                }
                ledger.append("REFLECT.generated", {
                    "round": round_no, "candidate_id": selected_id,
                    "failed_checks": list(verdict.reasons),
                    "next_policy": "exclude failed action and re-rank",
                })
                rollback = eda.rollback(receipt.rollback_token)
                ledger.write_json_artifact(f"{execution_dir}/rollback.json", dict(rollback))
                ledger.append("REFLECT.rollback_recorded", {"round": round_no, "candidate_id": selected_id, **dict(rollback)})

            result = {
                "schema_version": "agenticeco.episode-result/v1",
                "episode_id": self.config.episode_id,
                "status": "gate_pass" if accepted else "no_accepted_candidate",
                "accepted_candidate_id": accepted,
                "attempts": attempts,
                "provider_disclosure": {
                    "specialists": specialists.kind,
                    "eda": eda.kind,
                    "real_subagent_api_used": specialists.real_subagent_api_used,
                    "specialist_provenance": dict(specialists.provenance),
                },
                "observation_artifacts": [
                    observation_refs[key] for key in sorted(observation_refs)
                ],
                "spatial_mapping": (
                    {
                        "catalog": spatial_catalog_ref,
                        "mapper_artifacts": spatial_mapping_artifacts,
                    }
                    if spatial_mapping_artifacts is not None else None
                ),
                "scientific_claim_eligible": bool(
                    accepted and attempts[-1]["verdict"]["scientific_claim_eligible"]
                ),
            }
            decision = {
                "schema_version": "agenticeco.decision/v1",
                "accepted": accepted is not None,
                "accepted_candidate_id": accepted,
                "attempts": attempts,
                "scientific_claim_eligible": result["scientific_claim_eligible"],
                "operator_or_specialist_prose_can_accept": False,
            }
            decision_artifact = ledger.write_json_artifact("decision.json", decision)
            if accepted:
                if attempts[-1]["metrics"]["evidence_class"] == "real_tool":
                    last_reflection = {
                        "failure_class": None,
                        "next_hypothesis": "expand the verified mechanism from the controlled case to a public balanced benchmark",
                        "memory_destinations": ["episode_notes"],
                        "note": "real-tool hard gates passed; preserve the controlled-case claim boundary",
                    }
                else:
                    last_reflection = {
                        "failure_class": None,
                        "next_hypothesis": "bind the same contract to a real TaiWei provider",
                        "memory_destinations": ["episode_notes"],
                        "note": "synthetic smoke gate pass is not a scientific result",
                    }
            reflection_artifact = ledger.write_json_artifact("reflection.json", last_reflection)
            result["terminal_artifacts"] = {
                "decision": decision_artifact,
                "reflection": reflection_artifact,
            }
            ledger.seal(result)
            ledger.verify()
            return result
        except Exception as exc:
            # Preserve the partial ledger. Do not overwrite or delete it.
            # A seal is terminal; if post-seal verification itself fails, do
            # not append behind the sealed head and obscure that corruption.
            if not (ledger.root / "seal.json").exists():
                ledger.append("episode.failed", {"exception_type": type(exc).__name__, "message": str(exc)})
            raise
