# adapters/taiwei/cases/

Per-design folded-3D configuration (`config3d.mk`) for the three paper
designs — GCD, the I2C peripheral, and the UART — as consumed by
`../signoff/signoff.sh` and the edit, full-reroute, and equivalence-check runners via their mandatory
`DESIGN_CONFIG` argument.

Each config pins the ASAP7 hybrid-bond rule set the episodes were sealed
with (cut width 0.032 um, cut spacing 1.568 um, site pitch 1.6 um) plus the
per-design floorplan/route knobs.  Design sources (RTL) and platform files
live in the engine submodule; the routed SDC used at signoff comes from the
sealed episode itself (`checkpoint.routed_sdc`), not from this directory.
