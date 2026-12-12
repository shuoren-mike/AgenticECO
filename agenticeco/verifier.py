"""Independent hard-gate verifier; it does not consume specialist prose."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .schema import Gates, Metrics


@dataclass(frozen=True)
class Verification:
    gate_pass: bool
    scientific_claim_eligible: bool
    checks: dict[str, bool]
    reasons: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "gate_pass": self.gate_pass,
            "scientific_claim_eligible": self.scientific_claim_eligible,
            "checks": self.checks,
            "reasons": list(self.reasons),
        }


class IndependentGateVerifier:
    def verify(self, baseline: Metrics, candidate: Metrics, gates: Gates) -> Verification:
        checks = {
            "wns": candidate.wns_ns >= gates.min_wns_ns,
            "drc": candidate.drc_count <= gates.max_drc_count,
            "lec": (not gates.require_lec) or candidate.lec == "pass",
            "power": (not gates.require_power_improvement) or candidate.total_power_w < baseline.total_power_w,
            "tns": (not gates.require_tns_not_worse) or candidate.tns_ns >= baseline.tns_ns,
        }
        reasons = tuple(name for name, passed in checks.items() if not passed)
        passed = all(checks.values())
        return Verification(
            passed,
            passed and candidate.evidence_class == "real_tool",
            checks,
            reasons,
        )

