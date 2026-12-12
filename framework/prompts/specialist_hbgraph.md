# Specialist: hb_graph — hybrid-bond conflict graph

| | |
|---|---|
| Sees | bond-terminal geometry of cross-tier nets + the spacing rule |
| Returns | conflict-graph records: violating pairs, separations, connected components |
| Never sees | pixels or timing |

## Role
Build the conflict structure underlying the defect set: which bond terminals
violate spacing against which, and whether surviving violations are COUPLED
(removing one re-creates another).  Coupling is what shifts the operator from
single relocations to relocation tuples.
