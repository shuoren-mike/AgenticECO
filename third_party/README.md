# third_party/

## TaiWei (git submodule)

`TaiWei/` is a **pinned git submodule** — the complete open-source 3D-IC EDA
backend this work runs on: the merged (folded) two-tier flow, the pinned
OpenROAD build it compiles, and the ASAP7 platform files.  No separate design
or PDK download is needed beyond building the engine.

Pinned versions (also in [`../versions.lock`](../versions.lock)):

| Component | Version |
|---|---|
| TaiWei | `a73758a08da9a43eef88406fcc862ab1b5bd3547` |
| OpenROAD | `305d3ba` (built from the TaiWei commit above) |

The pin is what the paper's numbers were produced with; nearby engine
versions run, but shift baseline QoR and DRC counts, which breaks matched
comparisons against sealed episodes.

Fetch it with:

```bash
git clone --recurse-submodules <this repository>
# or, in an existing clone:
git submodule update --init third_party/TaiWei
```

## What "adaptation" means here — and what it does not

AgenticECO **never modifies engine source**.  The entire integration surface
is the adapter layer in [`../adapters/taiwei/`](../adapters/taiwei/), which
drives the engine as a black box:

- every invocation is a fresh, timestamped run directory; the input
  checkpoint is opened read-only and its SHA-256 recorded before any tool
  starts (`edit_runner.sh`, `full_route_runner.sh`, `eco_route/eco_route_runner.sh`);
- ECO routing calls the engine's own incremental router with an explicit
  reroute scope; the freeze contract is checked afterwards from DEF geometry
  by `eco_route/def_net_geometry.py`, not trusted from the router;
- signoff (`signoff/signoff.sh`) reloads the routed DEF from scratch — one
  reload = one signoff attempt — and records the input hashes it judged in
  `signoff_request.txt`;
- structural equivalence (`equiv_check.sh`) runs an external EQY/Yosys check
  against the sealed baseline netlist.

There are no engine patches to ship: if a future change ever requires one,
it would enter this repository as a plain diff under `third_party/patches/`
with its own review note, never as a fork of the submodule.
