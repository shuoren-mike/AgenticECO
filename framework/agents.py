"""framework/agents.py — the AgenticECO agent roster, declared in the two-lane pattern.

This module DESCRIBES the multi-agent organization as data.  It is the
single place where every agent's contract lives: name, question, the
artifacts it may read, and the prompt card that governs it.  The runtime
package (`agenticeco/`) consumes the same contracts through its episode
schema; nothing here can widen what the schema admits.

Two lanes, one roster:
  Lane A (library orchestration)  — the roster can be mounted as subagents of
    a DeepAgents-style orchestrator, one tool call == one full specialist run.
  Lane B (borrowed pattern)       — the packaged `EpisodeOrchestrator`
    hand-rolls the same plan->delegate loop with file-based evidence handoff,
    which is what the paper's experiments run.

Hard invariants (identical in both lanes):
  * specialists are READ-ONLY: no specialist ever mutates the design;
  * information restriction: a specialist sees only what its contract grants;
  * no specialist statement is ever admitted as a measurement — all numbers
    come from tools, and every returned claim must cite source artifacts;
  * the operator writes the repair PROGRAM; the program emits every
    coordinate; acceptance gates are registered before execution and cannot
    be revised by any agent.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

PROMPTS = Path(__file__).resolve().parent / "prompts"


@dataclass(frozen=True)
class AgentCard:
    """One agent's contract: who it is, what it may see, what it must return."""

    name: str
    role: str                      # one-line answer to "what question does it answer?"
    reads: tuple[str, ...]         # artifact classes this agent may be shown
    returns: str                   # the typed result it must produce
    prompt_file: str               # markdown card under framework/prompts/
    mutates_design: bool = False   # True only for the actuator, which is not an LLM

    @property
    def prompt(self) -> str:
        return (PROMPTS / self.prompt_file).read_text()


OPERATOR = AgentCard(
    name="operator",
    role=("accumulates typed evidence, decides advance/query/revise after "
          "each verdict, and synthesizes the deterministic repair program g"),
    reads=("contract", "evidence_set", "specialist_results", "failure_artifacts"),
    returns="a registered repair program: ranked candidate edits + acceptance gates",
    prompt_file="operator.md",
)

SPECIALISTS: dict[str, AgentCard] = {
    "netlist": AgentCard(
        name="netlist",
        role="interprets source and netlist semantics of the violating nets",
        reads=("verilog_source", "netlist_window", "violating_net_list"),
        returns="typed evidence records citing file/line of every claim",
        prompt_file="specialist_netlist.md",
    ),
    "layout_vpix": AgentCard(
        name="layout_vpix",
        role=("scores placement/routing occupancy around candidate landing "
              "sites from rendered layout windows — pixels only, never DRC "
              "or routing outcome"),
        reads=("rendered_layout_png",),
        returns="visual_specialist_result/v1 (tier, bbox, side, confidence, evidence codes)",
        prompt_file="specialist_vpix.md",
    ),
    "hb_graph": AgentCard(
        name="hb_graph",
        role="extracts the hybrid-bond conflict graph underlying the defect set",
        reads=("bond_terminal_geometry", "spacing_rule"),
        returns="conflict-graph evidence records (pairs, separations, components)",
        prompt_file="specialist_hbgraph.md",
    ),
    "drc_router_logs": AgentCard(
        name="drc_router_logs",
        role="parses violation reports and router logs into typed records",
        reads=("drc_report", "router_log"),
        returns="normalized violation/escalation evidence records",
        prompt_file="specialist_drclog.md",
    ),
}

ACTUATOR = AgentCard(
    name="eco_route",
    role=("minimal-disturbance actuator: drives the unmodified pinned router "
          "on a copy, initial reroute set = nets incident to the moved "
          "instances, all other nets frozen, bounded escalation, clock nets "
          "never admitted"),
    reads=("registered_edit",),
    returns="candidate state X' + realized-edit record + disturbance ledger",
    prompt_file="actuator_contract.md",
    mutates_design=True,           # a program, not a model — no prompt sampling
)

VERIFIER = AgentCard(
    name="verifier",
    role=("frozen deterministic verifier: routing completion, DRC, max/min "
          "timing, structural equivalence, preservation — from tool "
          "artifacts only, never model text"),
    reads=("baseline_artifacts", "candidate_artifacts", "registered_gates"),
    returns="PASS/FAIL verdict + gate-by-gate record",
    prompt_file="verifier_contract.md",
    mutates_design=False,
)


ROSTER: dict[str, AgentCard] = {
    "operator": OPERATOR,
    **SPECIALISTS,
    "eco_route": ACTUATOR,
    "verifier": VERIFIER,
}


def roster_markdown() -> str:
    """Render the roster the way an orchestrator prompt would list its leaves."""
    lines = []
    for card in ROSTER.values():
        kind = "actuator" if card.mutates_design else (
            "operator" if card.name == "operator" else "read-only")
        lines.append(f"- {card.name} ({kind}): {card.role}")
    return "\n".join(lines)


if __name__ == "__main__":
    print(roster_markdown())
