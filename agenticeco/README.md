# TaiWei AgenticECO episode runtime

This package makes the paper story executable as a small, backend-neutral
episode:

```text
root observes baseline
  -> fans out timing / HBT / physical / formal specialists
  -> executes an auditable ranking algorithm
  -> asks an EDA provider to execute one physical action
  -> invokes an independent hard-gate verifier
  -> commits, or reflects + rolls back + re-ranks
  -> seals a hash-chained evidence ledger
```

The provider boundary is deliberate. `SpecialistProvider` is where a real
Codex/Claude/API/CLI fan-out implementation belongs. The bundled
`deterministic_local` provider runs tasks concurrently, but it is explicitly an
offline smoke fixture and records `real_subagent_api=false`. It must never be
reported as a real sub-agent experiment.

`external_result_files` imports results from real current-session subagents
that the root dispatched outside this process. Every task requires an exact
SHA-256 and a separate root-supplied provider/execution-mode/task-path
attestation; the importer strictly validates the complete result schema and
requires internal provenance to match. It records `runtime_dispatched=false`,
so importing a real result is not misrepresented as an API call made by this
Python runtime.

Visual specialists use a narrower trust boundary. Image observation files are
copied into the immutable ledger after an exact SHA-256 check. A visual task
packet does not disclose `plans/candidate_allow_list.json` or the local spatial
catalog, and the visual provider is invoked with an empty candidate tuple. Its
strict raw result may return only a tier, normalized bbox, repair side,
confidence and enumerated evidence codes. Candidate IDs, per-candidate risks
and action recommendations are rejected as unknown fields.

After visual fan-out, `spatial_mapper.py` runs as a separately frozen local
algorithm. It consumes a hash-bound `agenticeco.spatial_candidate_catalog/v1`
whose normalized points share the hash-bound `render_geometry.tsv` coordinate
frame. The mapper, not the visual model, produces candidate risks and
recommendations. Its point/bbox distance, tier factor, repair-side factor and
image observation hashes are recorded in `ranking_causality`. Episodes without
observations retain their existing v1 serialized shape and behavior.

TaiWei snapshot and local/external vision commands are documented in
`adapters/taiwei/vision/`. External layout-image export is disabled
unless the caller asserts an explicit operator-authorization flag; the fully local pixel
analyzer is the default experimental path.

Likewise, `deterministic_smoke` exercises EDA control flow with synthetic
metrics. Its result always has `scientific_claim_eligible=false`, even when the
gate passes. `external_command` executes an exact argv without a shell and
expects one strict metrics JSON object on stdout; a production TaiWei adapter
can bind the `adapters/taiwei/` copy-on-write runners to this interface.

Run the deterministic episode from the repository root:

```bash
PYTHONPATH=. python3 -m agenticeco.cli run \
  --config agenticeco/examples/smoke_episode.json \
  --output-root runs/
```

Episode IDs are immutable. Running the same ID twice fails instead of
overwriting evidence. To inspect the cryptographic chain:

```bash
PYTHONPATH=. python3 -m agenticeco.cli verify-ledger \
  runs/<episode-dir>
```

Tests:

```bash
PYTHONPATH=. python3 -m unittest discover -s tests -v
```

The episode directory layout is: it contains an
immutable request, observations, per-specialist task/results with evidence
citations, frozen algorithm source/input/output/command/status, plans,
execution receipts plus frozen provider source/config and explicit checkpoint
materialization status, independent verification plus frozen verifier source,
decision, reflection, and
`events.ndjson`. The ledger additionally creates one immutable file per event,
content-addressed blobs, and a terminal seal. Failed episodes keep their
partial ledger. No runtime path deletes, truncates, resets, or overwrites prior
evidence.
