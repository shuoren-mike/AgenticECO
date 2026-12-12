# AgenticECO

AgenticECO is an evidence-gated, tool-using multi-agent workflow for
**post-route ECO on hybrid-bonded 3D-ICs**, paired with **EcoRoute**, a
minimal-disturbance ECO-routing actuator that drives an *unmodified* pinned
open-source router so that every repair is attributable to its edit.  The
model writes the repair *program*; the program writes the edits; a separate
verifier checks each repair against tool outputs.

This repository contains the agent framework, the actuator and signoff
contract layer, and the episode schema.  The EDA
engine itself (TaiWei + OpenROAD) is a pinned git submodule under
`third_party/`.

> Architecture: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)

## The loop

One repair round is `analyze → generate → execute → verify`:

```
             ┌──────────────────────── Multi-agent system ────────────────────────┐
             │  ┌──────────── Evidence & analysis (read-only) ───────────────┐    │
  sealed     │  │   operator ──delegates──► netlist · layout_vpix ·          │    │
  episode ───┼─►│                           hb_graph · drc_router_logs      │    │
  (frozen    │  │   typed, provenance-bearing evidence set E                 │    │
  checkpoint │  └──────────────────────────┬─────────────────────────────────┘    │
  + contract)│  ┌─────────── Registered repair program ─▼──────────────────┐      │
             │  │  repair spec ─► deterministic program g ─► ranked edits  │      │
             │  │            (sampling stops at g — replayable)            │      │
             │  └──────────────────────────┬───────────────────────────────┘      │
             └─────────────────────────────┼──────────────────────────────────────┘
                                           ▼ one edit a
             ┌────────────── Physical execution & signoff ────────────────┐
             │  copy-on-write DB ─► EcoRoute (scope R0, escalation ≤ 3,   │
             │  clock never admitted) ─► registered gates: routing · DRC  │
             │  · timing · structural equivalence · preservation          │
             │        PASS ─► commit X'      FAIL ─► rollback + artifacts │
             └──────────────────────────────┬──────────────────────────────┘
                                            ▼
                       decision point (not scripted): advance / query / revise
```

## Repository layout

```
agenticeco/                 # the runtime package (stdlib-only)
  orchestrator.py           #   EpisodeOrchestrator: the full loop, one run() entry
  providers.py              #   specialist + EDA provider boundaries (offline fixtures,
                            #   external-result import with SHA-256 attestation,
                            #   exact-argv external EDA commands)
  verifier.py               #   independent hard gates; claim_eligible requires real_tool
  ledger.py                 #   hash-chained evidence ledger; exclusive-create = delete-free
  schema.py                 #   strict episode schema (unknown keys rejected)
  algorithm_assist.py       #   frozen ranking algorithm, run as a hashed subprocess
  spatial_mapper.py         #   frozen visual-signal -> candidate-risk mapper
  visual_schema.py          #   the narrow visual trust boundary (v1)
  cli.py                    #   python3 -m agenticeco.cli run|verify-ledger
  examples/                 #   episode configs
framework/                  # the roster as data: agent contracts + prompt cards
  agents.py                 #   AgentCard roster (operator, 4 specialists, actuator, verifier)
  prompts/*.md              #   one card per agent: sees / returns / protocol
adapters/taiwei/            # the engine adapter layer (copy-on-write, delete-free)
  eco_route/                #   EcoRoute runner + per-net geometry hashing + fail-closed gate
  signoff/signoff.sh        #   pinned signoff: one DEF reload = one attempt, hashed inputs
  signoff/disturbance.sh    #   disturbance ledger vs. sealed baseline
  edit_runner.*             #   guarded single edit transaction
  full_route_runner.*       #   full reroute + signoff
  equiv_check.*             #   structural-equivalence gate
  vision/                   #   snapshot bundler + local pixel instruments (V-Pix)
single_agent/               # single-agent control arm (CLI agent as operator)
episodes/                   # sealed-episode manifest schema + relativized example
tests/                      # LLM-free unit tests (runtime + visual runtime)
docs/                       # ARCHITECTURE.md
docker/                     # reproducible engine+runtime image (see docker/README.md)
third_party/                # pinned EDA engine submodule (see its README)
versions.lock               # engine pins in plaintext
```

## Setup

### 0. Docker (recommended)

```bash
cd docker && cp .env.example .env && docker compose build agenticeco
```

builds the pinned engine and runtime in one image — see
[`docker/README.md`](docker/README.md).  Or set up natively:

### 1. Engine (git submodule)

```bash
git clone --recurse-submodules https://github.com/shuoren-mike/AgenticECO.git
# or, in an existing clone:
git submodule update --init third_party/TaiWei
```

Build the engine per its own documentation.  All adapter scripts locate it
via `TAIWEI_ROOT` (default: `third_party/TaiWei`).  AgenticECO never modifies
engine source: every invocation goes through the adapter runners, each run in
its own timestamped directory with the input checkpoint read-only and its
SHA-256 recorded.

### 2. Python

The runtime is standard-library-only:

```bash
python3 -m unittest discover -s tests -v     # LLM-free; passes offline
```

The optional visual tests additionally use `numpy` and `Pillow`.

### 3. Agent backends (optional)

Live agent arms use general-purpose CLI coding agents.  Copy
`single_agent/backends.example.json` to `single_agent/backends.json` and edit.
No API key ships with, or is required by, this repository; deterministic
offline fixtures (`DeterministicLocalSpecialists`, `DeterministicSmokeEda`)
let the entire loop run with no model and no EDA tool, and are marked
`scientific_claim_eligible=false` in every ledger they touch.

## Run

The fastest way to see the whole loop is the API-free smoke test — no LLM,
no key, no EDA engine, no network:

```bash
python3 scripts/smoke_test.py
```

It runs one offline episode end to end (a candidate is rejected by the DRC
gate, rolled back, and a guarded alternative is accepted), then re-verifies
the sealed evidence ledger from disk and exits nonzero on any failure
(`--json` for a machine-readable summary, `--keep DIR` to inspect the
episode directory).  The underlying primitives:

```bash
# offline smoke episode (no LLM, no EDA tool):
PYTHONPATH=. python3 -m agenticeco.cli run \
  --config agenticeco/examples/smoke_episode.json \
  --output-root runs/

# verify a sealed episode ledger end-to-end:
PYTHONPATH=. python3 -m agenticeco.cli verify-ledger runs/<episode-dir>
```

A real repair episode needs a sealed checkpoint (see
`episodes/EXAMPLE_MANIFEST_ENTRY.json` for the manifest schema — frozen
checkpoint paths, SHA-256 seals, and baseline metrics with tool provenance)
and the built engine.

## Configuring the agents

`framework/agents.py` is the roster: one `AgentCard` per agent with its
contract (what it sees, what it returns, what it may never do) and a prompt
card under `framework/prompts/`.  The cards are the governing text of the
information-restriction rules; the runtime schema enforces the same
boundaries mechanically (e.g. the visual specialist's result is parsed by
`visual_schema.py` and cannot name candidates or nets).  The packaged
prompts state the protocol, not tuned incantations — expect to iterate on
them for a new defect class.

## What is deliberately not here

- The EDA engine and PDK — pinned submodule; never vendored, never forked.
- Baseline method implementations beyond the vanilla-agent adapter
  (`single_agent/`): full reroute and stock repair are engine-native commands
  invoked through the same adapters.

## License

BSD-3-Clause — see [`LICENSE`](LICENSE).
