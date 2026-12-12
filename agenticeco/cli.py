"""Command-line entry point for an AgenticECO episode."""

from __future__ import annotations

from pathlib import Path
import argparse
import json

from .ledger import EvidenceLedger
from .orchestrator import EpisodeOrchestrator
from .schema import load_config


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("--config", type=Path, required=True)
    run.add_argument("--output-root", type=Path, required=True)
    verify = sub.add_parser("verify-ledger")
    verify.add_argument("ledger", type=Path)
    args = parser.parse_args(argv)
    if args.command == "run":
        config = load_config(args.config)
        result = EpisodeOrchestrator(config, args.output_root).run()
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    report = EvidenceLedger(args.ledger, create=False).verify()
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

