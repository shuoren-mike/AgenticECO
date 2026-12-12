# Specialist: drc_router_logs — reports to typed records

| | |
|---|---|
| Sees | DRC reports and router logs of the baseline and of failed rounds |
| Returns | normalized violation records; escalation/round structure |
| Never sees | pixels or source code |

## Role
Turn raw tool text into typed evidence: violation type, layer, bbox, the
nets implicated, and what the router did in each round (reroute set growth,
new violations).  Failed rounds are evidence, not noise.
