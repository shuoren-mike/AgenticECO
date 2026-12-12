#!/usr/bin/env python3
"""Run a bounded Codex vision specialist on one TaiWei snapshot artifact.

The specialist sees pixels only: no candidates, actions, instance, master,
pin, or net names.  This path exports the image to an external provider and
therefore refuses to run without an explicit PI-authorization flag.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any, Iterable, Mapping


REPO = Path(__file__).resolve().parents[3]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

# Reuse the already exercised subscription-backed Codex invocation: native
# image attachment, read-only/ephemeral sandbox, exact last-message capture.
from single_agent.cli_vision import _run_codex  # noqa: E402
from agenticeco.visual_schema import (  # noqa: E402
    VISUAL_SCHEMA_VERSION,
    parse_visual_specialist_result,
)


FRAGMENT_KEYS = {"visual_assessment"}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_prompt() -> str:
    return (
        "Inspect the attached screenshot from a real TaiWei/OpenROAD 3D-IC run. "
        "TaiWei stores the two tiers in one flat merged OpenDB: upper-tier layers use "
        "their normal names and bottom-tier layers use *_m names. This is not a native "
        "OpenROAD stacked-die 3D Viewer image. Infer only spatial risk visible in the "
        "pixels (routing density, placement density/whitespace, HBT/interface clustering "
        "when visible). Do not infer electrical timing or DRC pass/fail from color alone. "
        "You are not given candidates, actions, instance, master, pin, or net names: "
        "do not invent or output any such identifier. Return one JSON object and no "
        "Markdown or prose. It must contain exactly one field, visual_assessment, "
        "whose value is exactly {usable:boolean,tier:one of "
        "upper|bottom|cross_tier|unknown,bbox_norm:[x0,y0,x1,y1] with each number in "
        "[0,1],repair_side:one of pre_hbt|post_hbt|split_upper|split_bottom|avoid|unknown,"
        "confidence:number in [0,1],evidence_codes:non-empty unique array selected only "
        "from routing_congestion|placement_density|timing_path_overlap|hbt_cluster|"
        "whitespace|drc_markers|insufficient_visual_evidence}.\n"
        "If the screenshot is insufficient, set usable=false, tier=unknown, repair_side="
        "unknown, evidence_codes=[insufficient_visual_evidence]. bbox_norm uses image "
        "coordinates: x increases rightward and y increases downward."
    )


def extract_json_object(text: str) -> Mapping[str, Any]:
    decoder = json.JSONDecoder()
    for offset, char in enumerate(text):
        if char != "{":
            continue
        try:
            value, end = decoder.raw_decode(text[offset:])
        except json.JSONDecodeError:
            continue
        if text[offset + end :].strip().strip("`").strip():
            continue
        if not isinstance(value, dict):
            raise ValueError("Codex output JSON is not an object")
        return value
    raise ValueError("Codex output contains no standalone JSON object")


def create_result(args: argparse.Namespace) -> tuple[dict[str, Any], str]:
    image = Path(args.image).resolve(strict=True)
    if not image.is_file():
        raise ValueError(f"image is not a regular file: {image}")
    actual_image_sha = sha256_file(image)
    if actual_image_sha != args.image_sha256:
        raise ValueError("image SHA-256 does not match --image-sha256")
    geometry = Path(args.geometry).resolve(strict=True)
    if not geometry.is_file() or sha256_file(geometry) != args.geometry_sha256:
        raise ValueError("render geometry is missing or SHA-256 does not match")
    if not args.pi_authorized_external_export:
        raise PermissionError(
            "external layout-image export requires explicit PI authorization; "
            "use local_pixel_vision.py when authorization is absent"
        )
    prompt = build_prompt()
    prompt_sha = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    raw, stderr, return_code = _run_codex(
        str(image),
        model=args.model,
        effort=args.effort,
        timeout=args.timeout_s,
        prompt=prompt,
    )
    if return_code != 0:
        raise RuntimeError(f"Codex vision failed rc={return_code}: {stderr[-1000:]}")
    fragment = extract_json_object(raw)
    if set(fragment) != FRAGMENT_KEYS:
        raise ValueError(
            f"Codex fragment fields must be exactly {sorted(FRAGMENT_KEYS)}"
        )
    result = {
        "schema": VISUAL_SCHEMA_VERSION,
        "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "task_id": args.task_id,
        "role": args.role,
        "observation_artifacts": [
            {
                "artifact_id": args.observation_artifact_id,
                "sha256": actual_image_sha,
            },
            {
                "artifact_id": args.geometry_artifact_id,
                "sha256": args.geometry_sha256,
            },
        ],
        **fragment,
        "provider_provenance": {
            "provider": "OpenAI Codex",
            "execution_mode": "codex-cli vision specialist",
            "task_path": args.task_path,
            "engine": args.model,
            "configuration_sha256": prompt_sha,
            "source_sha256": sha256_file(Path(__file__)),
            "method": "single-image bounded TaiWei spatial-risk assessment",
            "data_export": True,
            "authorization": "explicit PI authorization flag",
        },
    }
    parse_visual_specialist_result(
        result,
        expected_task_id=args.task_id,
        expected_role=args.role,
    )
    return result, raw


def write_new(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o444)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
    except Exception:
        # If writing failed, leave the partial create-new artifact for audit;
        # never delete or overwrite it silently.
        raise


def parse_args(argv: Iterable[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("--image-sha256", required=True)
    parser.add_argument("--observation-artifact-id", required=True)
    parser.add_argument("--geometry", required=True)
    parser.add_argument("--geometry-sha256", required=True)
    parser.add_argument("--geometry-artifact-id", required=True)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--role", required=True)
    parser.add_argument("--task-path", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--raw-output")
    parser.add_argument("--model", default=os.environ.get("CODEX_VISION_MODEL", "gpt-5.5"))
    parser.add_argument("--effort", default=os.environ.get("CODEX_VISION_EFFORT", "low"))
    parser.add_argument("--timeout-s", type=int, default=240)
    parser.add_argument(
        "--pi-authorized-external-export",
        action="store_true",
        help="affirm explicit PI authorization to export this layout image",
    )
    args = parser.parse_args(argv)
    for name in ("image_sha256", "geometry_sha256"):
        digest = getattr(args, name)
        if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
            parser.error(f"--{name.replace('_', '-')} must be a lowercase SHA-256")
    if args.timeout_s < 1:
        parser.error("--timeout-s must be positive")
    return args


def main(argv: Iterable[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        result, raw = create_result(args)
        write_new(
            Path(args.output),
            (json.dumps(result, indent=2, sort_keys=True) + "\n").encode("utf-8"),
        )
        if args.raw_output:
            write_new(Path(args.raw_output), (raw.rstrip() + "\n").encode("utf-8"))
    except Exception as exc:
        print(f"TaiWei vision failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(Path(args.output).resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
