"""CLI for synth-diff."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from .ppa import analyze_trend, diff_snapshots, load_snapshot, render_html_trend

VALID_FORMATS = ("text", "json", "md", "html")


def _render(payload: dict[str, Any], fmt: str) -> str:
    if fmt == "json":
        return json.dumps(payload, indent=2)
    cmd = payload["command"]
    m = payload["metrics"]

    if cmd == "trend":
        if fmt == "html":
            return render_html_trend(payload)
        rows = m["snapshots"]
        if fmt == "md":
            lines = [
                "# synth-diff PPA trend",
                "",
                f"- Pareto optimal: {', '.join(f'`{x}`' for x in m['pareto_labels'])}",
                "",
                "| Version | LUT | FF | BRAM | DSP | Slack (ns) | Power (mW) | Pareto |",
                "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
            ]
            for r in rows:
                sl = f"{r['worst_slack_ns']:.3f}" if r.get("worst_slack_ns") is not None else "-"
                mw = f"{r['total_mw']:.1f}" if r.get("total_mw") is not None else "-"
                lines.append(f"| `{r['label']}` | {r['LUT']} | {r['FF']} | {r['BRAM']} | {r['DSP']} | {sl} | {mw} | {'YES' if r['pareto'] else 'no'} |")
            return "\n".join(lines)
        lines = [
            f"PPA Trend ({m['count']} snapshots) | Pareto: {', '.join(m['pareto_labels'])}",
            "-" * 78,
            f"  {'VERSION':<18} {'LUT':>7} {'FF':>8} {'BRAM':>6} {'DSP':>5} {'SLACK':>9} {'PWR_MW':>8} {'PARETO':>7}",
        ]
        for r in rows:
            sl = f"{r['worst_slack_ns']:.3f}" if r.get("worst_slack_ns") is not None else "-"
            mw = f"{r['total_mw']:.1f}" if r.get("total_mw") is not None else "-"
            lines.append(f"  {r['label']:<18} {r['LUT']:>7} {r['FF']:>8} {r['BRAM']:>6.1f} {r['DSP']:>5} {sl:>9} {mw:>8} {'YES' if r['pareto'] else 'no':>7}")
        return "\n".join(lines)

    # diff
    d = m["deltas"]
    if fmt == "html":
        tr = analyze_trend([load_stub_from_dict(m["baseline"]), load_stub_from_dict(m["candidate"])])
        return render_html_trend(tr)
    if fmt == "md":
        lines = [
            f"# synth-diff — `{payload['status'].upper()}`",
            "",
            f"`{payload['inputs']['baseline']}` → `{payload['inputs']['candidate']}`",
            "",
            "| Metric | Baseline | Candidate | Delta |",
            "| --- | ---: | ---: | ---: |",
        ]
        for k, v in d.items():
            pct = f" ({v['pct']:+.2f}%)" if "pct" in v else ""
            lines.append(f"| {k} | {v['base']} | {v['cand']} | {v['delta']:+}{pct} |")
        return "\n".join(lines)

    lines = [
        f"synth-diff [{payload['inputs']['baseline']} -> {payload['inputs']['candidate']}] - Status: {payload['status'].upper()}",
        "-" * 72,
    ]
    for k, v in d.items():
        pct = f" ({v['pct']:+.2f}%)" if "pct" in v else ""
        lines.append(f"  {k:<16} {str(v['base']):>10} -> {str(v['cand']):<10}  delta={v['delta']:+}{pct}")
    for f in payload.get("findings", []):
        lines.append(f"  [{f['severity']}] {f['code']}: {f['message']}")
    return "\n".join(lines)


def load_stub_from_dict(d: dict[str, Any]):
    from .ppa import PPASnapshot
    return PPASnapshot(
        label=str(d["label"]),
        lut=int(d.get("LUT", 0)),
        ff=int(d.get("FF", 0)),
        bram=float(d.get("BRAM", 0.0)),
        dsp=int(d.get("DSP", 0)),
        worst_slack_ns=d.get("worst_slack_ns"),
        wns_ns=d.get("wns_ns"),
        tns_ns=d.get("tns_ns"),
        violated_paths=int(d.get("violated_paths", 0)),
        total_mw=d.get("total_mw"),
        dynamic_mw=d.get("dynamic_mw"),
        static_mw=d.get("static_mw"),
    )


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="synth-diff", description="Aggregate util-budget, sta-digest, and pwr-budget into PPA diffs & trends.")
    sub = p.add_subparsers(dest="command", required=True)

    pd = sub.add_parser("diff", help="Compare baseline vs candidate PPA snapshots")
    pd.add_argument("baseline", type=Path)
    pd.add_argument("candidate", type=Path)
    pd.add_argument("--max-lut-pct", type=float, default=10.0)
    pd.add_argument("--max-bram-pct", type=float, default=10.0)
    pd.add_argument("--max-dsp-pct", type=float, default=10.0)
    pd.add_argument("--max-pwr-pct", type=float, default=10.0)
    pd.add_argument("--max-slack-drop-ns", type=float, default=0.25)
    pd.add_argument("--format", dest="fmt", choices=VALID_FORMATS, default="text")
    pd.add_argument("--strict", action="store_true")

    pt = sub.add_parser("trend", help="Summarize multi-version PPA trend & Pareto frontier")
    pt.add_argument("snapshots", nargs="+", type=Path)
    pt.add_argument("--html", type=Path, default=None)
    pt.add_argument("--format", dest="fmt", choices=VALID_FORMATS, default="text")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "diff":
            b = load_snapshot(args.baseline)
            c = load_snapshot(args.candidate)
            res = diff_snapshots(
                b,
                c,
                max_lut_pct=args.max_lut_pct,
                max_bram_pct=args.max_bram_pct,
                max_dsp_pct=args.max_dsp_pct,
                max_pwr_pct=args.max_pwr_pct,
                max_slack_drop_ns=args.max_slack_drop_ns,
            )
            print(_render(res, args.fmt))
            return 2 if (args.strict and res["metrics"]["regressed"]) else 0
        if args.command == "trend":
            snaps = [load_snapshot(p) for p in args.snapshots]
            res = analyze_trend(snaps)
            if args.html:
                args.html.parent.mkdir(parents=True, exist_ok=True)
                args.html.write_text(render_html_trend(res), encoding="utf-8")
                res["artifacts"].append(args.html.as_posix())
            print(_render(res, args.fmt))
            return 0
    except (ValueError, KeyError, json.JSONDecodeError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0
