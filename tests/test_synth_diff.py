"""Unit tests for synth-diff."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from synth_diff.cli import main
from synth_diff.ppa import analyze_trend, diff_snapshots, load_snapshot, render_html_trend

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


class TestSynthDiff(unittest.TestCase):
    def test_improved_snapshot_passes_strict(self) -> None:
        b = load_snapshot(EXAMPLES / "v1_baseline.json")
        c = load_snapshot(EXAMPLES / "v2_pipelined.json")
        res = diff_snapshots(b, c)
        self.assertEqual(res["status"], "pass")
        self.assertEqual(main(["diff", str(EXAMPLES / "v1_baseline.json"), str(EXAMPLES / "v2_pipelined.json"), "--strict"]), 0)

    def test_regression_exits_2(self) -> None:
        b = load_snapshot(EXAMPLES / "v1_baseline.json")
        c = load_snapshot(EXAMPLES / "v3_unrolled_bloat.json")
        res = diff_snapshots(b, c)
        codes = {f["code"] for f in res["findings"]}
        self.assertIn("PPA_LUT_REGRESSION", codes)
        self.assertIn("PPA_TIMING_REGRESSION", codes)
        self.assertIn("PPA_POWER_REGRESSION", codes)
        self.assertEqual(main(["diff", str(EXAMPLES / "v1_baseline.json"), str(EXAMPLES / "v3_unrolled_bloat.json"), "--strict"]), 2)

    def test_trend_pareto_and_html(self) -> None:
        snaps = [load_snapshot(EXAMPLES / n) for n in ("v1_baseline.json", "v2_pipelined.json", "v3_unrolled_bloat.json")]
        tr = analyze_trend(snaps)
        self.assertEqual(tr["metrics"]["pareto_labels"], ["v2_pipelined"])
        html_out = render_html_trend(tr)
        self.assertIn("synth-diff PPA Trend", html_out)
        self.assertIn("v2_pipelined", html_out)

    def test_referenced_tool_jsons(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            (td / "u.json").write_text(json.dumps({"resources": {"LUT": {"used": 1000}, "FF": {"used": 2000}, "BRAM": {"used": 4}, "DSP": {"used": 8}}}), encoding="utf-8")
            (td / "s.json").write_text(json.dumps({"wns_ns": 0.0, "tns_ns": 0.0, "worst_slack_ns": 0.5, "violated_count": 0}), encoding="utf-8")
            (td / "p.json").write_text(json.dumps({"metrics": {"total_mw": 950.0, "dynamic_mw": 820.0, "static_mw": 130.0}}), encoding="utf-8")
            (td / "snap.json").write_text(json.dumps({"label": "ref", "util_json": "u.json", "sta_json": "s.json", "pwr_json": "p.json"}), encoding="utf-8")
            snap = load_snapshot(td / "snap.json")
            self.assertEqual(snap.lut, 1000)
            self.assertEqual(snap.worst_slack_ns, 0.5)
            self.assertEqual(snap.total_mw, 950.0)


if __name__ == "__main__":
    unittest.main()
