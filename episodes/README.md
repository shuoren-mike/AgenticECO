# episodes/

A sealed episode is the unit of experimentation: one frozen post-route
checkpoint containing a natural hybrid-bond cut-spacing defect, plus a
manifest that seals it.

`EXAMPLE_MANIFEST_ENTRY.json` is a real manifest with machine paths
relativized; the hashes are the actual seals. Schema highlights:

- `checkpoint.*_sha256` — the seal: every arm re-hashes these before running.
- `flow_knobs` — how the natural defect was produced (density/spacing sweep,
  no injection).
- `baseline_metrics` — tool-derived baseline (DRC count + types, WNS/TNS,
  hybrid-bond via count, power), each with report provenance.
- `drc_report_vs_signoff_agree` — the report-vs-signoff cross-check gate.

Checkpoints themselves are large binary databases and are not tracked here.
To make your own, run the engine flow on a design, freeze the routed
checkpoint, and record its hashes and baseline metrics in a manifest of this
form.
