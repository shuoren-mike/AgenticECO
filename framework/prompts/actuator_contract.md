# EcoRoute actuator — contract (a program, not a model)

| | |
|---|---|
| Input | one registered edit: instance -> new placement, same tier |
| Substrate | a COPY of the design; the unmodified pinned router |
| Initial reroute set | exactly the nets incident to the moved instances |
| Frozen | every other net, checked net-by-net by geometry hash |
| Escalation | bounded (k <= 3), implicated signal nets only |
| Clock nets | never admitted |
| Output | X', realized-edit record, disturbance ledger |

For the disturbance ledger, each untouched net's
routed geometry must hash identically to baseline, across both tiers of the
folded stack and including bond-layer vias.  A FAIL costs nothing but its
evidence (copy-on-write).
