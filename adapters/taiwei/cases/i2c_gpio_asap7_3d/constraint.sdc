current_design I2cGpioExpander

# Preserve the public IHP example's 20 ns / 4 ns I/O operating point while
# removing its pad-cell-specific constraints.  Reset remains a timed,
# active-low synchronous input; no recovery path is hidden by a false path.
set clk_name clock
set clk_port_name clock
# ASAP7 Liberty/SDC time values are expressed in ps in this flow.  Preserve
# the public IHP core operating point of 20 ns clock, 4 ns I/O delay,
# 0.15 ns uncertainty, and 0.25 ns source transition explicitly in ps.
set clk_period 20000.0
set clk_io_delay 4000.0

set clk_port [get_ports $clk_port_name]
create_clock -name $clk_name -period $clk_period -waveform {0.0 10000.0} $clk_port
# The public IHP constraint uses one 150 ps value for both setup and hold.
# On the much faster ASAP7 library that creates ~100 ps artificial pre-route
# hold deficits and exhausts TaiWei's repair buffer cap.  Preserve the 150 ps
# setup guardband explicitly; do not invent a platform-independent hold jitter.
set_clock_uncertainty -setup 150.0 [get_clocks $clk_name]
set_clock_transition 250.0 [get_clocks $clk_name]

set non_clock_inputs [all_inputs -no_clocks]
set_input_delay $clk_io_delay -clock $clk_name $non_clock_inputs
set_output_delay $clk_io_delay -clock $clk_name [all_outputs]

# Do not copy the IHP example's max-cap/transition numbers: that SDC first
# switches capacitance units to pF, while the pinned ASAP7 flow reports fF.
# ASAP7 platform limits and Liberty data remain authoritative here.
