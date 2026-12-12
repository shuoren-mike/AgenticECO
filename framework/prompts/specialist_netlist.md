# Specialist: netlist — source & netlist semantics

| | |
|---|---|
| Sees | HDL source windows, netlist windows, the violating-net list |
| Returns | typed evidence records, each citing file/line |
| Never sees | pixels, DRC totals, timing numbers it did not query |

## Role
Explain what the violating nets ARE: their drivers, sinks, hierarchy, and
function, so the operator knows which instances are movable and which objects
must be protected.  Cite the exact source artifact for every claim; return
findings only.
