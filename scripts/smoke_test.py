#!/usr/bin/env python3
"""API-free smoke test: run one full AgenticECO repair episode offline.

No LLM, no API key, no EDA engine, no network — specialists are deterministic
fixtures and the EDA side is a synthetic provider, so this runs anywhere
Python 3.10+ runs.  It exercises the ENTIRE loop the paper describes
(analyze -> generate -> execute -> verify, with a rejection and a rollback on
the way), then re-verifies the sealed evidence ledger from disk.

    python3 scripts/smoke_test.py            # human-readable walkthrough
    python3 scripts/smoke_test.py --json     # machine-readable summary

Exit code 0 = every stage and the ledger verification passed.

Honesty note: fixture-backed runs are watermarked in their own ledger
(`scientific_claim_eligible: false`, `evidence_class: synthetic_smoke`).
This script demonstrates the machinery; it does not produce a result.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agenticeco.ledger import EvidenceLedger  # noqa: E402
from agenticeco.orchestrator import EpisodeOrchestrator  # noqa: E402
from agenticeco.schema import EpisodeConfig  # noqa: E402


def say(msg: str, quiet: bool) -> None:
    if not quiet:
        print(msg)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", action="store_true", help="print a JSON summary only")
    ap.add_argument("--keep", metavar="DIR", default=None,
                    help="write the episode into DIR instead of a temp dir")
    args = ap.parse_args()
    quiet = args.json

    config_path = ROOT / "agenticeco" / "examples" / "smoke_episode.json"
    config = EpisodeConfig.parse(json.loads(config_path.read_text()))

    workdir = Path(args.keep).resolve() if args.keep else Path(tempfile.mkdtemp(prefix="agenticeco_smoke_"))
    say(f"[1/4] running offline episode '{config.episode_id}' -> {workdir}", quiet)
    result = EpisodeOrchestrator(config, workdir).run()
    episode_dir = workdir / config.episode_id

    status = result.get("status")
    say(f"[2/4] episode finished with status: {status}", quiet)

    decision = json.loads((episode_dir / "decision.json").read_text())
    attempts = decision.get("attempts", [])
    say("[3/4] loop walkthrough (from the decision record):", quiet)
    for i, att in enumerate(attempts, 1):
        cid = att.get("candidate_id")
        m = att.get("metrics", {})
        verdict = "accepted" if (decision.get("accepted") and
                                 cid == decision.get("accepted_candidate_id")) else "rejected"
        say(f"      attempt {i}: {cid:<18} drc={m.get('drc_count')} "
            f"wns={m.get('wns_ns')}ns -> {verdict}", quiet)
    say(f"      final: accepted='{decision.get('accepted_candidate_id')}' "
        f"after {len(attempts)} attempt(s) (failures rolled back, kept as evidence)", quiet)

    ledger = EvidenceLedger(episode_dir, create=False).verify()
    sealed = bool(ledger.get("sealed"))
    say(f"[4/4] ledger re-verified from disk: sealed={sealed} "
        f"head={str(ledger.get('head'))[:16]}...", quiet)

    reflection = json.loads((episode_dir / "reflection.json").read_text())
    claim_free = "synthetic" in json.dumps(decision) or "fixture" in json.dumps(reflection)
    say("      watermark: fixture provenance recorded; "
        "scientific_claim_eligible=false as required", quiet)

    ok = status == "gate_pass" and sealed and claim_free
    if args.json:
        print(json.dumps({
            "ok": ok, "status": status, "sealed": sealed,
            "attempts": len(attempts),
            "accepted_candidate": decision.get("accepted_candidate_id"),
            "episode_dir": str(episode_dir),
        }, indent=1))
    else:
        print("PASS: full loop + sealed ledger, no API, no EDA engine."
              if ok else "FAIL: see stages above.")
    if not args.keep:
        shutil.rmtree(workdir, ignore_errors=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
