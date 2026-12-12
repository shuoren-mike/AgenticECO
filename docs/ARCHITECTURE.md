# Architecture

This document maps the code onto the method: which module owns which
guarantee, and where each quantity in the paper's loop lives.

## The objects

| Paper object | In this repository |
|---|---|
| Routed state `X`, frozen checkpoint | a sealed episode dir: `routed.odb`/`routed.def` + SHA-256 seals in the manifest (`episodes/EXAMPLE_MANIFEST_ENTRY.json`) |
| Contract `Γ` (schema, rules, edit vocabulary, gates) | `agenticeco/schema.py` (`agenticeco.episode/v1`, unknown-key-rejecting) |
| Scoped observation `Q_q(X)` | provider boundary in `agenticeco/providers.py`; observation artifacts are bound into the ledger with hashes |
| Evidence set `E` | `agenticeco/ledger.py` — hash-chained, append-only, exclusive-create writes |
| Repair program `g`, ranked candidates `(C, ≺)` | synthesized by the operator; ranking runs as a frozen, separately hashed subprocess (`algorithm_assist.py`) |
| Edit `a` (same-tier relocations) | registered edit records; realized edit recovered from the output DB, not from the request |
| `EcoRoute(X, a)` | `adapters/taiwei/eco_route/` — runner + `apply_moves.tcl` + `eco_route.tcl` |
| Disturbance ledger `Δ_net` | `adapters/taiwei/eco_route/def_net_geometry.py` (canonical per-net geometry hash) + `adapters/taiwei/signoff/disturbance.sh` |
| Verifier `V` | `agenticeco/verifier.py` (gate logic) + `adapters/taiwei/signoff/signoff.sh` (fresh reload, hashed inputs) + `adapters/taiwei/equiv_check.sh` (structural equivalence) |

## One round, module by module

1. **analyze** — the operator delegates to the read-only roster declared in
   `framework/agents.py`.  Specialist results enter through
   `agenticeco/providers.py`: either deterministic offline fixtures (marked
   `real_subagent_api=false`) or imported external results bound by exact
   SHA-256 with a root attestation.  The visual specialist is special-cased:
   its output must parse under `visual_schema.py` (tier / bbox / side /
   confidence / enumerated evidence codes — nothing else), and a frozen
   `spatial_mapper.py` converts that geometric signal into candidate risks.
   The model never emits a candidate ID.

2. **generate** — the operator writes the repair program.  Sampling stops
   at `g`: the program, its candidate ranking, and the acceptance gates are
   registered in the ledger before any execution, so nothing downstream can
   be rescued by reordering or gate-softening.  In the packaged loop the
   registered-program slot is instantiated by the frozen
   `algorithm_assist.rank_candidates_v1`; a live operator-synthesized
   program goes through exactly the same freeze–hash–execute-as-subprocess
   contract, which is what makes a converged `g` portable and rerunnable
   with no model in the loop.

3. **execute** — `eco_route_runner.sh` applies the top untried candidate on
   a copy.  The initial reroute set is exactly the nets incident to the
   moved instances; the per-round fail-closed gate (`eco_gate.py`) rejects
   any round that leaves a reroute-set net unrouted, disturbs a frozen net
   (checked from DEF geometry), or introduces new violation classes.
   Escalation admits implicated signal nets only, bounded at three rounds;
   clock nets are never admitted.

4. **verify** — signoff reloads the candidate DEF from scratch and judges it
   against the gates registered in step 2, from tool artifacts only.
   `IndependentGateVerifier.claim_eligible` additionally requires
   `evidence_class == "real_tool"`: fixture-backed runs can exercise the
   loop but can never produce a scientific claim.  Gate division of labor:
   the runtime verifier judges the WNS/DRC/equivalence (and optional TNS /
   power) gates from imported metrics, while the TNS-not-worse comparison
   and the disturbance ledger are produced and compared at the adapter
   layer (`signoff/signoff.sh` `final_metrics.tsv` vs. the sealed baseline;
   `signoff/disturbance.sh`), whose artifacts are what the runtime imports.

5. **decision point** — on FAIL the orchestrator records an explicit
   advance / query / revise decision with the failure's artifacts attached.
   This decision is the loop's only unscripted step, and the ablations in
   the paper remove it directly.

## Trust boundaries

```
 model text  ──►  evidence records (typed, cited)  ──►  ledger (hash-chained)
     │                                                        │
     ╳ never crosses:                                          ▼
     - into measurements                     registered program + gates
     - into gate definitions                                  │
     - into the verifier                                      ▼
                                             EDA tools (exact argv, no shell)
                                                              │
                                                              ▼
                                             verifier: artifacts only ─► verdict
```

Three mechanical rules make the boundaries real rather than aspirational:

- **Exclusive-create everywhere.**  The ledger and every run directory are
  created fresh; there is no overwrite path in the writer API, so a
  finished record cannot be edited after the fact.
- **Exact argv, no shell.**  External EDA commands are argv lists executed
  without a shell; the command line itself is hashed into the record.
- **Two evidence classes.**  Every artifact carries whether it came from a
  real tool or a fixture, and claim eligibility is computed from that flag,
  not from where the code path happened to run.

## The vanilla control arm

`single_agent/cli_operator.py` runs a stock CLI coding agent as the entire
operator — same tool interface, same budgets, no delegation, no
registration, no frozen ranking.  It exists so the framework's structure is
measured against a strong single-agent baseline rather than against straw
men; the same signoff and disturbance contracts judge both.
