# eco_route — minimal-disturbance ECO routing on stock TaiWei/OpenROAD

Status: probe + self-test + real-edit replays validated on three designs
(GCD, an I2C peripheral, a UART).
The engine is **never patched**: the wrapper drives the pinned OpenROAD
(`305d3ba2...`) through behavior that already exists in its source, and
every claim below carries a source anchor so it can be re-verified when
the pin moves.

## Why

Rerouting the whole design after an edit (destroy_routes → full GRT → full
DRT) is safe but (a) makes "what did the ECO change" a statistical question
needing no-op controls, and (b) does not scale past toy designs.  Commercial ECO flows solve this
with `ecoRoute`-style incremental routing: only nets affected by the edit
are rerouted; the rest of the design is untouched.  This wrapper provides
that on the open merged-3D stack.

## Mechanism (two rings, no soft middle)

The ring contract is expressed **textually in DEF**, then executed by
stock commands:

| Ring | DEF encoding | Pinned-engine behavior (source anchor) |
|---|---|---|
| reroute set | regular-wiring statement stripped (net unrouted) | GRT builds guides only for unrouted nets (`grt` skips nets whose `dbNet` has a wire, `GlobalRouter.cpp:4373`); DRT must route them |
| frozen world | `+ ROUTED` → `+ FIXED` | DRT never rips FIXED nets (`FlexDR_init.cpp:2624`), skips them at write-back so their wire bytes survive (`io.cpp:3554`), and suppresses ALL-ripup escape iterations 17/25/33/... (`FlexDR.cpp:1991`) |

The per-path wire type in the encoded wire is what DRT reads
(`io.cpp:691` → `setFixed`); the `dbNet`-level `setWireType` flag alone is
NOT honored, which is why the DEF text channel (parsed into per-path
types by the DEF reader) is used instead of a Tcl attribute flip.

## Gates (all three per round, fail-closed)

1. every reroute-set net is routed in the output;
2. every frozen net kept FIXED status and identical canonical geometry
   (disturbance ledger, `def_net_geometry.py`); a net with no input
   wiring (dangling in the baseline) has nothing to freeze and is
   preserved iff it stays UNROUTED — silently acquiring a route is
   still FAIL_CLOSED;
3. **DRC delta vs the supplied baseline report = 0 new violations**
   (`drc_delta.py`).

Delta — not absolute — because a round is responsible only for what it
changes.  Gate 2 shows that frozen geometry is unchanged from the round's
input, so the baseline report must describe that same input layout.  The
wrapper claims only "creates no new violations", the same contract as
commercial ecoRoute.  On a DRC0 baseline, delta-0 equals
absolute-0.  eco_route output is routing evidence only; STA/power/EQY
acceptance stays downstream (`accepted_eco=false` in its result).

## Escalation

If a round produces new violations naming frozen signal nets, those nets
are promoted into the reroute set and the round repeats from the same
input DEF (default `--max-rounds 3`).  A "soft" middle ring (leave
neighbors ROUTED but rippable) was probed and **rejected**: reloaded
ROUTED nets have no guides so DRT cannot legally rip them, the checker
re-flags the whole world, and DRT even patches untouched nets (clk gained
patch metal in the probe), at a much higher runtime than the freeze arm
on the same task.

## Files

| File | Role |
|---|---|
| `eco_route_runner.sh` | Orchestrator: timestamped run dir, frozen sources, odb→def, round loop, `eco_route_result.json` |
| `make_probe_def.py` | DEF text surgery: strip victims (`--victims`/`--victim-insts`), freeze the rest |
| `apply_moves.tcl` | Replay prep: apply recorded instance moves to a ROUTED checkpoint **without** destroying routes (victims' stale wiring is stripped later by the surgery) |
| `eco_route.tcl` | Stock pass: load → census (wire-decoder) → GRT → pin_access → DRT → metrics |
| `odb_to_def.tcl` | Post-edit ODB → DEF |
| `def_net_geometry.py` | Canonical per-net geometry hash + disturbance ledger/summary |
| `drc_delta.py` | Violation-record diff of two `route_drc.rpt` |
| `eco_gate.py` | Composes ledger+manifest+delta into PASS / FAIL_ESCALATE / FAIL_CLOSED |

## Usage

```bash
adapters/taiwei/eco_route/eco_route_runner.sh \
  --odb <post-edit candidate.odb>  \   # or --def <post-edit DEF>
  --sdc <matching .sdc> \
  --baseline-drc <baseline route_drc.rpt> \
  --victim-insts _480_ \               # or/plus --victims netA,netB
  --label my-eco
```

Verdicts: `PASS` (exit 0), `ESCALATION_EXHAUSTED`, `FAIL_CLOSED`,
`ROUTE_ERROR` (nonzero).  Per-round artifacts: `round_N/{eco.def,
manifest.json, route/, disturbance_ledger.tsv, disturbance_summary.json,
drc_delta.json, gate.json}`.

## Known boundaries

- Validated on three designs: GCD (570 nets), I2C (1,247 nets), and UART
  (840 nets); measurements are reported in the paper.
- Replays need the edit's true reroute scope: a historical edit is
  replayed from a still-ROUTED checkpoint (`apply_moves.tcl`); earlier
  route-destroyed candidates are rejected by the gate; baseline
  dangling nets (no wiring, <2 terms) belong to the frozen world, not
  the victim set.
- The DEF round-trip drops in-memory GRT state by design; SPECIALNETS
  (PDN) are never touched.
- Clock nets are never admitted to escalation: `drc_delta.py` filters them
  out of `new_violation_signal_nets` (name pattern + `ECOR_CLOCK_NETS`),
  so the reroute set can grow by implicated signal nets only.
- Pre-existing baseline DRC is out of scope by contract (delta gate).
