#!/usr/bin/env python3
"""No-EDA unit tests for the eco_route python tools.

Run: python3 -m unittest -v adapters/taiwei/eco_route/test_eco_route_tools.py
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))

MINI_DEF = """VERSION 5.8 ;
DESIGN mini ;
UNITS DISTANCE MICRONS 1000 ;
COMPONENTS 2 ;
    - inst_a CELLA + PLACED ( 100 100 ) N ;
    - inst_b CELLB + PLACED ( 200 200 ) N ;
END COMPONENTS
NETS 3 ;
    - net_x ( inst_a A ) ( inst_b Y ) + USE SIGNAL
      + ROUTED M1 ( 100 100 ) ( 200 * )
      NEW M2 ( 200 100 ) ( * 200 ) ;
    - net_y ( inst_b A ) + USE SIGNAL
      + ROUTED M1 ( 300 300 ) ( 400 * ) ;
    - net_z ( inst_a Z ) + USE SIGNAL ;
END NETS
END DESIGN
"""

DRC_BASE = """violation type: Metal Spacing
\tsrcs: net:net_x net:net_y
\tbbox = (1.0, 2.0) - (3.0, 4.0) on Layer M1
"""

DRC_AFTER_NEW = DRC_BASE + """violation type: Short
\tsrcs: net:net_y net:net_z
\tbbox = (5.0, 6.0) - (7.0, 8.0) on Layer M2
"""


def run_tool(script, *args):
    return subprocess.run(
        [sys.executable, os.path.join(HERE, script), *args],
        capture_output=True, text=True)


class EcoRouteToolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.def_path = os.path.join(self.tmp.name, "mini.def")
        with open(self.def_path, "w") as fh:
            fh.write(MINI_DEF)

    def tearDown(self):
        self.tmp.cleanup()

    def _make(self, mode, victims="", victim_insts=""):
        out = os.path.join(self.tmp.name, f"out_{mode}_{victims}_{victim_insts}.def")
        man = out + ".json"
        p = run_tool("make_probe_def.py",
                     "--input-def", self.def_path,
                     "--output-def", out,
                     "--manifest", man,
                     "--mode", mode,
                     "--victims", victims,
                     "--victim-insts", victim_insts)
        return p, out, man

    def test_noop_is_identical(self):
        p, out, _ = self._make("noop")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(open(out).read(), MINI_DEF)

    def test_freeze_flips_and_strips(self):
        p, out, man = self._make("freeze", victims="net_x")
        self.assertEqual(p.returncode, 0, p.stderr)
        text = open(out).read()
        self.assertNotIn("net_x ( inst_a A ) ( inst_b Y ) + USE SIGNAL\n      + ROUTED",
                         text)
        self.assertIn("- net_x ( inst_a A ) ( inst_b Y ) + USE SIGNAL ;", text)
        self.assertEqual(text.count("+ FIXED"), 1)  # net_y only
        m = json.load(open(man))
        self.assertEqual(m["stats"]["victims_stripped"], 1)
        self.assertEqual(m["stats"]["nets_frozen"], 1)
        self.assertEqual(m["stats"]["nets_without_wiring"], 1)  # net_z

    def test_victim_inst_resolution(self):
        p, out, man = self._make("freeze", victim_insts="inst_a")
        self.assertEqual(p.returncode, 0, p.stderr)
        m = json.load(open(man))
        # inst_a touches net_x (routed) and net_z (already unrouted).
        self.assertEqual(sorted(m["victims"]), ["net_x", "net_z"])
        self.assertEqual(m["stats"]["victims_stripped"], 1)
        self.assertEqual(m["stats"]["victims_already_unrouted"], 1)

    def test_missing_victim_fails_closed(self):
        p, _, _ = self._make("freeze", victims="no_such_net")
        self.assertNotEqual(p.returncode, 0)

    def test_geometry_diff_ignores_status_word(self):
        _, frozen, _ = self._make("freeze", victims="net_x")
        ledger = os.path.join(self.tmp.name, "ledger.tsv")
        summary = os.path.join(self.tmp.name, "summary.json")
        p = run_tool("def_net_geometry.py", "diff",
                     "--before", self.def_path, "--after", frozen,
                     "--out-ledger", ledger, "--out-summary", summary)
        self.assertEqual(p.returncode, 0, p.stderr)
        s = json.load(open(summary))
        self.assertEqual(s["counts"]["geom_changed"], 0)
        self.assertEqual(s["counts"]["became_unrouted"], 1)  # net_x stripped
        self.assertEqual(s["counts"]["geom_unchanged"], 2)

    def test_drc_delta_and_gate(self):
        base = os.path.join(self.tmp.name, "base.rpt")
        after = os.path.join(self.tmp.name, "after.rpt")
        with open(base, "w") as fh:
            fh.write(DRC_BASE)
        with open(after, "w") as fh:
            fh.write(DRC_AFTER_NEW)
        summary = os.path.join(self.tmp.name, "delta.json")
        p = run_tool("drc_delta.py", "--baseline", base, "--after", after,
                     "--out-summary", summary)
        self.assertEqual(p.returncode, 3)  # new violation present
        s = json.load(open(summary))
        self.assertEqual(s["new_total"], 1)
        self.assertEqual(s["new_violation_signal_nets"], ["net_y", "net_z"])

        # Hidden baseline violation (absent in after) passes the delta gate.
        empty = os.path.join(self.tmp.name, "empty.rpt")
        open(empty, "w").close()
        summary2 = os.path.join(self.tmp.name, "delta2.json")
        p = run_tool("drc_delta.py", "--baseline", base, "--after", empty,
                     "--out-summary", summary2)
        self.assertEqual(p.returncode, 0)
        s2 = json.load(open(summary2))
        self.assertEqual(s2["new_total"], 0)
        self.assertEqual(s2["resolved_total"], 1)

    def test_eco_gate_verdicts(self):
        man = os.path.join(self.tmp.name, "man.json")
        with open(man, "w") as fh:
            json.dump({"victims": ["net_x"]}, fh)

        def gate(ledger_rows, drc, tag):
            ledger = os.path.join(self.tmp.name, f"l_{tag}.tsv")
            with open(ledger, "w") as fh:
                fh.write("net\tbefore_status\tafter_status\tclass\n")
                for row in ledger_rows:
                    fh.write("\t".join(row) + "\n")
            drc_p = os.path.join(self.tmp.name, f"d_{tag}.json")
            with open(drc_p, "w") as fh:
                json.dump(drc, fh)
            out = os.path.join(self.tmp.name, f"g_{tag}.json")
            return run_tool("eco_gate.py", "--ledger", ledger,
                            "--manifest", man, "--drc-summary", drc_p,
                            "--out-gate", out)

        ok_rows = [("net_x", "ROUTED", "ROUTED", "geom_changed"),
                   ("net_y", "ROUTED", "FIXED", "geom_unchanged")]
        clean = {"gate_pass": True, "new_total": 0,
                 "new_violation_signal_nets": []}
        self.assertEqual(gate(ok_rows, clean, "pass").returncode, 0)

        dirty = {"gate_pass": False, "new_total": 1,
                 "new_violation_signal_nets": ["net_y"]}
        self.assertEqual(gate(ok_rows, dirty, "esc").returncode, 3)

        frozen_moved = [("net_x", "ROUTED", "ROUTED", "geom_changed"),
                        ("net_y", "ROUTED", "FIXED", "geom_changed")]
        self.assertEqual(gate(frozen_moved, clean, "closed").returncode, 4)

        victim_lost = [("net_x", "ROUTED", "UNROUTED", "became_unrouted"),
                       ("net_y", "ROUTED", "FIXED", "geom_unchanged")]
        self.assertEqual(gate(victim_lost, clean, "lost").returncode, 4)

        # A non-victim net with no input wiring has nothing to freeze:
        # staying UNROUTED with unchanged (empty) geometry is preserved,
        # but silently acquiring a route is a fail-closed disturbance.
        dangling_kept = [("net_x", "ROUTED", "ROUTED", "geom_changed"),
                         ("net_y", "ROUTED", "FIXED", "geom_unchanged"),
                         ("net_d", "UNROUTED", "UNROUTED", "geom_unchanged")]
        self.assertEqual(gate(dangling_kept, clean, "dangling").returncode, 0)

        dangling_routed = [("net_x", "ROUTED", "ROUTED", "geom_changed"),
                           ("net_d", "UNROUTED", "ROUTED", "newly_routed")]
        self.assertEqual(
            gate(dangling_routed, clean, "dangling_bad").returncode, 4)


if __name__ == "__main__":
    unittest.main()
