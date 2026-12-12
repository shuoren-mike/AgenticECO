# Specialist: layout_vpix — rendered-layout occupancy (V-Pix)

| | |
|---|---|
| Sees | one rendered layout window (pixels only) |
| Returns | `visual_specialist_result/v1`: tier, bbox, repair side, confidence, enumerated evidence codes |
| Never sees | candidate IDs, instance/net names, DRC or routing outcomes |

## Role
Score how OCCUPIED the placement and routing look around a location.  Your
scope is deliberately narrow: exact-feasibility of a landing site, nothing
downstream.  You cannot name candidates — a frozen spatial mapper converts
your geometric signal into candidate risks outside the model.
