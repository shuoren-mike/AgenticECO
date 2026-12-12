"""Auditable candidate-ranking helper used by the episode runtime."""

from __future__ import annotations

from typing import Any, Iterable
import argparse
import json
import sys


VISUAL_RISK_WEIGHT = 100.0


def rank_candidates(
    candidates: Iterable[dict[str, Any]],
    reports: Iterable[dict[str, Any]],
    excluded: set[str],
    spatial_mapping: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    votes: dict[str, int] = {}
    visual_penalties: dict[str, float] = {}
    visual_sources: dict[str, list[dict[str, Any]]] = {}
    mapper_votes: dict[str, int] = {}
    for report in reports:
        for rank, candidate_id in enumerate(report["recommended_candidate_ids"]):
            votes[candidate_id] = votes.get(candidate_id, 0) + max(1, 100 - rank)
    if spatial_mapping is not None:
        if spatial_mapping.get("algorithm") != "spatial_mapper_v1":
            raise ValueError("unsupported spatial mapping")
        for rank, candidate_id in enumerate(spatial_mapping["recommended_candidate_ids"]):
            mapper_votes[candidate_id] = max(1, 50 - rank)
        for item in spatial_mapping["candidates"]:
            candidate_id = item["candidate_id"]
            weighted = float(item["spatial_risk"]) * VISUAL_RISK_WEIGHT
            visual_penalties[candidate_id] = weighted
            visual_sources[candidate_id] = list(item["sources"])
    ranked = []
    for candidate in candidates:
        cid = candidate["candidate_id"]
        if cid in excluded:
            continue
        # Power recovery is the objective; risk is a tie-breaking penalty.
        recommendation_vote = votes.get(cid, 0)
        deterministic_spatial_mapper_vote = mapper_votes.get(cid, 0)
        predicted_power_term = -candidate["predicted_power_delta_w"] * 1e9
        base_risk_penalty = candidate["predicted_risk"]
        visual_risk_penalty = visual_penalties.get(cid, 0.0)
        score = (
            recommendation_vote + deterministic_spatial_mapper_vote
            + predicted_power_term - base_risk_penalty - visual_risk_penalty
        )
        ranked.append({
            "candidate_id": cid,
            "score": score,
            "score_components": {
                "recommendation_vote": recommendation_vote,
                "deterministic_spatial_mapper_vote": deterministic_spatial_mapper_vote,
                "predicted_power_term": predicted_power_term,
                "base_risk_penalty": base_risk_penalty,
                "visual_spatial_risk_penalty": visual_risk_penalty,
            },
            "visual_causal_sources": visual_sources.get(cid, []),
        })
    return sorted(ranked, key=lambda item: (-item["score"], item["candidate_id"]))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--request", required=True)
    args = parser.parse_args(argv)
    request = json.loads(open(args.request, encoding="utf-8").read())
    required = {"candidates", "specialist_reports", "excluded_candidate_ids"}
    if not required.issubset(request) or set(request) - required - {"spatial_mapping"}:
        raise SystemExit("invalid request fields")
    result = rank_candidates(
        request["candidates"],
        request["specialist_reports"],
        set(request["excluded_candidate_ids"]),
        request.get("spatial_mapping"),
    )
    sys.stdout.write(json.dumps({"algorithm": "rank_candidates_v1", "ranking": result}, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
