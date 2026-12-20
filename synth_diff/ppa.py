"""Load, normalize, diff, and Pareto-rank FPGA PPA snapshots."""

from __future__ import annotations

import html
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import SCHEMA_VERSION


@dataclass
class PPASnapshot:
    label: str
    lut: int = 0
    ff: int = 0
    bram: float = 0.0
    dsp: int = 0
    worst_slack_ns: float | None = None
    wns_ns: float | None = None
    tns_ns: float | None = None
    violated_paths: int = 0
    total_mw: float | None = None
    dynamic_mw: float | None = None
    static_mw: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "LUT": self.lut,
            "FF": self.ff,
            "BRAM": self.bram,
            "DSP": self.dsp,
            "worst_slack_ns": self.worst_slack_ns,
            "wns_ns": self.wns_ns,
            "tns_ns": self.tns_ns,
            "violated_paths": self.violated_paths,
            "total_mw": self.total_mw,
            "dynamic_mw": self.dynamic_mw,
            "static_mw": self.static_mw,
        }


def _extract_util(raw: dict[str, Any]) -> dict[str, float]:
    res = raw.get("resources")
    if not isinstance(res, dict) and isinstance(raw.get("metrics"), dict):
        res = raw["metrics"].get("resources")
    out: dict[str, float] = {}
    if isinstance(res, dict):
        for k in ("LUT", "FF", "BRAM", "DSP"):
            val = res.get(k)
            if isinstance(val, dict) and "used" in val:
                out[k] = float(val["used"])
            elif isinstance(val, (int, float)):
                out[k] = float(val)
    return out


def _extract_sta(raw: dict[str, Any]) -> dict[str, Any]:
    src = raw.get("metrics") if isinstance(raw.get("metrics"), dict) and "wns_ns" not in raw else raw
    if not isinstance(src, dict):
        return {}
    return {
        "worst_slack_ns": float(src["worst_slack_ns"]) if src.get("worst_slack_ns") is not None else None,
        "wns_ns": float(src["wns_ns"]) if src.get("wns_ns") is not None else None,
        "tns_ns": float(src["tns_ns"]) if src.get("tns_ns") is not None else None,
        "violated_paths": int(src.get("violated_count", src.get("violated_paths", 0))),
    }


def _extract_pwr(raw: dict[str, Any]) -> dict[str, float | None]:
    src = raw.get("metrics") if isinstance(raw.get("metrics"), dict) and "total_mw" in raw.get("metrics", {}) else raw
    if not isinstance(src, dict):
        return {}
    return {
        "total_mw": float(src["total_mw"]) if src.get("total_mw") is not None else None,
        "dynamic_mw": float(src["dynamic_mw"]) if src.get("dynamic_mw") is not None else None,
        "static_mw": float(src["static_mw"]) if src.get("static_mw") is not None else None,
    }


def load_snapshot(path: Path) -> PPASnapshot:
    if not path.exists():
        raise ValueError(f"Snapshot file not found: {path}")
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Snapshot JSON {path} must be an object")
    snap = PPASnapshot(label=str(raw.get("label", path.stem)))

    # Inline direct snapshot fields
    for key, attr in (("LUT", "lut"), ("FF", "ff"), ("DSP", "dsp")):
        if key in raw:
            setattr(snap, attr, int(raw[key]))
    if "BRAM" in raw:
        snap.bram = float(raw["BRAM"])
    if "worst_slack_ns" in raw and raw["worst_slack_ns"] is not None:
        snap.worst_slack_ns = float(raw["worst_slack_ns"])
    if "wns_ns" in raw and raw["wns_ns"] is not None:
        snap.wns_ns = float(raw["wns_ns"])
    if "tns_ns" in raw and raw["tns_ns"] is not None:
        snap.tns_ns = float(raw["tns_ns"])
    if "violated_paths" in raw:
        snap.violated_paths = int(raw["violated_paths"])
    if "total_mw" in raw and raw["total_mw"] is not None:
        snap.total_mw = float(raw["total_mw"])
    if "dynamic_mw" in raw and raw["dynamic_mw"] is not None:
        snap.dynamic_mw = float(raw["dynamic_mw"])
    if "static_mw" in raw and raw["static_mw"] is not None:
        snap.static_mw = float(raw["static_mw"])

    # Referenced tool JSON paths (util_json / sta_json / pwr_json)
    base = path.parent
    if raw.get("util_json"):
        u = _extract_util(json.loads((base / str(raw["util_json"])).read_text(encoding="utf-8")))
        snap.lut = int(u.get("LUT", snap.lut))
        snap.ff = int(u.get("FF", snap.ff))
        snap.bram = float(u.get("BRAM", snap.bram))
        snap.dsp = int(u.get("DSP", snap.dsp))
    if raw.get("sta_json"):
        s = _extract_sta(json.loads((base / str(raw["sta_json"])).read_text(encoding="utf-8")))
        if s.get("worst_slack_ns") is not None:
            snap.worst_slack_ns = s["worst_slack_ns"]
        if s.get("wns_ns") is not None:
            snap.wns_ns = s["wns_ns"]
        if s.get("tns_ns") is not None:
            snap.tns_ns = s["tns_ns"]
        snap.violated_paths = int(s.get("violated_paths", snap.violated_paths))
    if raw.get("pwr_json"):
        p = _extract_pwr(json.loads((base / str(raw["pwr_json"])).read_text(encoding="utf-8")))
        if p.get("total_mw") is not None:
            snap.total_mw = p["total_mw"]
        if p.get("dynamic_mw") is not None:
            snap.dynamic_mw = p["dynamic_mw"]
        if p.get("static_mw") is not None:
            snap.static_mw = p["static_mw"]

    return snap


def _pct_delta(base: float | int, cand: float | int) -> float:
    b = float(base)
    c = float(cand)
    if b == 0.0:
        return 0.0 if c == 0.0 else 100.0
    return round(((c - b) / b) * 100.0, 2)


def diff_snapshots(
    base: PPASnapshot,
    cand: PPASnapshot,
    *,
    max_lut_pct: float = 10.0,
    max_bram_pct: float = 10.0,
    max_dsp_pct: float = 10.0,
    max_pwr_pct: float = 10.0,
    max_slack_drop_ns: float = 0.25,
) -> dict[str, Any]:
    deltas: dict[str, Any] = {
        "LUT": {"base": base.lut, "cand": cand.lut, "delta": cand.lut - base.lut, "pct": _pct_delta(base.lut, cand.lut)},
        "FF": {"base": base.ff, "cand": cand.ff, "delta": cand.ff - base.ff, "pct": _pct_delta(base.ff, cand.ff)},
        "BRAM": {"base": base.bram, "cand": cand.bram, "delta": round(cand.bram - base.bram, 2), "pct": _pct_delta(base.bram, cand.bram)},
        "DSP": {"base": base.dsp, "cand": cand.dsp, "delta": cand.dsp - base.dsp, "pct": _pct_delta(base.dsp, cand.dsp)},
    }
    findings: list[dict[str, str]] = []

    for metric, limit in (("LUT", max_lut_pct), ("BRAM", max_bram_pct), ("DSP", max_dsp_pct)):
        if deltas[metric]["pct"] > limit:
            findings.append(
                {
                    "severity": "ERROR",
                    "code": f"PPA_{metric}_REGRESSION",
                    "message": f"{metric} grew {deltas[metric]['base']} -> {deltas[metric]['cand']} ({deltas[metric]['pct']:+.2f}% > {limit}%).",
                    "location": cand.label,
                }
            )

    if base.worst_slack_ns is not None and cand.worst_slack_ns is not None:
        s_delta = round(cand.worst_slack_ns - base.worst_slack_ns, 3)
        deltas["worst_slack_ns"] = {"base": base.worst_slack_ns, "cand": cand.worst_slack_ns, "delta": s_delta}
        if s_delta < -max_slack_drop_ns:
            findings.append(
                {
                    "severity": "ERROR",
                    "code": "PPA_TIMING_REGRESSION",
                    "message": f"Worst slack dropped {base.worst_slack_ns} ns -> {cand.worst_slack_ns} ns ({s_delta:+.3f} ns).",
                    "location": cand.label,
                }
            )
    if cand.violated_paths > base.violated_paths:
        findings.append(
            {
                "severity": "ERROR",
                "code": "PPA_NEW_VIOLATIONS",
                "message": f"Violated timing paths increased {base.violated_paths} -> {cand.violated_paths}.",
                "location": cand.label,
            }
        )

    if base.total_mw is not None and cand.total_mw is not None:
        ppct = _pct_delta(base.total_mw, cand.total_mw)
        deltas["total_mw"] = {"base": base.total_mw, "cand": cand.total_mw, "delta": round(cand.total_mw - base.total_mw, 2), "pct": ppct}
        if ppct > max_pwr_pct:
            findings.append(
                {
                    "severity": "ERROR",
                    "code": "PPA_POWER_REGRESSION",
                    "message": f"Total power grew {base.total_mw} mW -> {cand.total_mw} mW ({ppct:+.2f}% > {max_pwr_pct}%).",
                    "location": cand.label,
                }
            )

    regressed = any(f["severity"] == "ERROR" for f in findings)
    return {
        "schema_version": SCHEMA_VERSION,
        "tool": "synth-diff",
        "command": "diff",
        "status": "fail" if regressed else "pass",
        "target": "ppa",
        "inputs": {"baseline": base.label, "candidate": cand.label},
        "metrics": {"regressed": regressed, "deltas": deltas, "baseline": base.to_dict(), "candidate": cand.to_dict()},
        "findings": findings,
        "artifacts": [],
    }


def _dominates(a: PPASnapshot, b: PPASnapshot) -> bool:
    """True if snapshot a is no worse than b on LUT, BRAM, power, and slack, and strictly better on >= 1."""
    pairs = [
        (a.lut, b.lut, True),          # lower better
        (a.bram, b.bram, True),
        (a.total_mw if a.total_mw is not None else 0.0, b.total_mw if b.total_mw is not None else 0.0, True),
        (-(a.worst_slack_ns or 0.0), -(b.worst_slack_ns or 0.0), True),  # higher slack better
    ]
    all_le = all(x <= y for x, y, _ in pairs)
    any_lt = any(x < y for x, y, _ in pairs)
    return all_le and any_lt


def analyze_trend(snaps: list[PPASnapshot]) -> dict[str, Any]:
    pareto_labels = [
        s.label for s in snaps if not any(_dominates(other, s) for other in snaps if other is not s)
    ]
    rows = []
    for s in snaps:
        d = s.to_dict()
        d["pareto"] = s.label in pareto_labels
        rows.append(d)

    return {
        "schema_version": SCHEMA_VERSION,
        "tool": "synth-diff",
        "command": "trend",
        "status": "pass",
        "target": "ppa",
        "inputs": {"count": len(snaps), "labels": [s.label for s in snaps]},
        "metrics": {"count": len(snaps), "pareto_labels": pareto_labels, "snapshots": rows},
        "findings": [],
        "artifacts": [],
    }


def render_html_trend(payload: dict[str, Any]) -> str:
    rows = payload["metrics"].get("snapshots", [])
    max_lut = max([r["LUT"] for r in rows] + [1])
    max_mw = max([float(r["total_mw"] or 0.0) for r in rows] + [1.0])

    tr_html = []
    bars_svg = []
    bar_w = 56
    gap = 28
    for idx, r in enumerate(rows):
        p_badge = "<span class='p'>PARETO</span>" if r.get("pareto") else ""
        slack = f"{r['worst_slack_ns']:.3f}" if r.get("worst_slack_ns") is not None else "-"
        mw = f"{r['total_mw']:.1f}" if r.get("total_mw") is not None else "-"
        tr_html.append(
            f"<tr><td><code>{html.escape(r['label'])}</code> {p_badge}</td>"
            f"<td>{r['LUT']:,}</td><td>{r['FF']:,}</td><td>{r['BRAM']}</td><td>{r['DSP']}</td>"
            f"<td>{slack} ns</td><td>{mw} mW</td></tr>"
        )
        x = 50 + idx * (bar_w * 2 + gap)
        lut_h = int((r["LUT"] / max_lut) * 140)
        mw_h = int((float(r["total_mw"] or 0.0) / max_mw) * 140)
        bars_svg.append(
            f"<rect x='{x}' y='{170-lut_h}' width='{bar_w-6}' height='{lut_h}' fill='#38bdf8' rx='4'/>"
            f"<rect x='{x+bar_w-4}' y='{170-mw_h}' width='{bar_w-6}' height='{mw_h}' fill='#facc15' rx='4'/>"
            f"<text x='{x+bar_w-6}' y='192' fill='#8b949e' font-size='12' text-anchor='middle'>{html.escape(r['label'][:12])}</text>"
        )

    svg_w = max(560, 100 + len(rows) * (bar_w * 2 + gap))
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><title>synth-diff PPA Trend</title>
<style>
  body {{ background:#0d1117; color:#e6edf3; font-family:ui-sans-serif,system-ui,sans-serif; margin:0; padding:32px; }}
  .wrap {{ max-width:1080px; margin:0 auto; }}
  table {{ width:100%; border-collapse:collapse; background:#161b22; border:1px solid #30363d; border-radius:10px; overflow:hidden; margin-top:20px; }}
  th, td {{ padding:11px 14px; border-bottom:1px solid #21262d; text-align:left; font-size:14px; }}
  th {{ color:#8b949e; background:#12171e; }}
  .p {{ background:#2ea04322; color:#4ade80; border:1px solid #2ea043; border-radius:999px; font-size:11px; padding:1px 8px; margin-left:6px; }}
  .chart {{ background:#161b22; border:1px solid #30363d; border-radius:10px; padding:16px; margin-top:20px; overflow-x:auto; }}
</style>
</head>
<body>
<div class="wrap">
  <h1>synth-diff PPA Trend</h1>
  <p style="color:#8b949e">Blue = LUT usage (relative) · Yellow = Total Power mW (relative) · Pareto optimal versions tagged green.</p>
  <div class="chart"><svg width="{svg_w}" height="210" xmlns="http://www.w3.org/2000/svg">{"".join(bars_svg)}</svg></div>
  <table>
    <thead><tr><th>Version</th><th>LUT</th><th>FF</th><th>BRAM</th><th>DSP</th><th>Worst Slack</th><th>Total Power</th></tr></thead>
    <tbody>{"".join(tr_html)}</tbody>
  </table>
</div>
</body></html>
"""
