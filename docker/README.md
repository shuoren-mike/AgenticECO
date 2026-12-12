# Docker: a reproducible, agent-ready 3D-IC repair environment

One image contains the pinned engine (TaiWei @ `a73758a`, OpenROAD `305d3ba`
built from it) and the AgenticECO runtime, so a repair episode runs against
exactly the toolchain the paper's numbers came from.

## Quick start

```bash
git clone --recurse-submodules <this repository>
cd <repository>/docker
cp .env.example .env            # optional: adjust threads / CPU cap
docker compose build agenticeco # one-time engine build (about 20 min on 60 threads; image ~17 GB)
docker compose run agenticeco   # preflight: submodule + openroad + tests
docker compose run dev          # interactive shell, repo bind-mounted
```

Inside the `dev` shell the offline loop runs immediately:

```bash
python3 scripts/smoke_test.py            # full offline loop + ledger check
python3 -m unittest discover -s tests -v
```

Real episodes additionally need sealed checkpoints (see
[`../episodes/README.md`](../episodes/README.md)) mounted or generated
inside the container.

## Services

| Service | Purpose |
|---|---|
| `agenticeco` | frozen reproduction: the image as built, runs the setup preflight and exits |
| `dev` | live development: the repository bind-mounted over the image copy, interactive shell against the already-built engine |

## Resource control

`AGENTICECO_BUILD_THREADS` caps the one-time engine compile;
`AGENTICECO_CPUS` caps running containers.  Detailed-route and signoff are
core-hungry: leave headroom if agents fan out several EDA runs concurrently.

## Why "agent-ready"

The container is not just a build environment; it is shaped for agents
driving tools:

- **Deterministic substrate** — one pinned engine, one platform, no host
  toolchain leakage: a FAIL is evidence about the edit, not the environment.
- **Contract-first tools** — every EDA action enters through the adapter
  runners (`adapters/taiwei/`), each producing a timestamped run directory
  with hashed, read-only inputs — the audit trail the verifier consumes.
- **Copy-on-write repairs** — episodes are sealed outside the loop; every
  candidate executes on a copy, so a rejected repair costs only its
  evidence.
- **Typed feedback** — DRC deltas, disturbance ledgers, and signoff metrics
  come back as files with stable schemas, not scraped stdout.
- **Structured roster** — the same image serves the multi-agent arm and the
  vanilla single-agent control (`single_agent/`), so comparisons are
  environment-identical by construction.
