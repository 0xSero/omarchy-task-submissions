#!/usr/bin/env python3
"""Analyze logged battery discharge sessions and optionally refit Curve.js.

Reads the passive discharge log written by the real-battery bar widget
(~/.local/share/real-battery/discharge.csv).
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import re
import statistics
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

DEFAULT_LOG = Path.home() / ".local/share/real-battery/discharge.csv"
DEFAULT_CURVE = Path(__file__).resolve().parent / "Curve.js"
DEFAULT_R_INT = 0.30
SESSION_GAP_SECONDS = 600
MAX_STEP_SECONDS = 360
DEEP_START_V_MIN = 12.10
DEEP_END_V_MAX = 10.00
DEEP_MIN_WH = 10.0


@dataclass(frozen=True)
class Sample:
    epoch: int
    voltage_v: float
    current_a: float
    power_w: float
    bms_pct: int | None
    est_pct: float | None

    def v_ocv(self, r_int: float) -> float:
        return self.voltage_v + self.current_a * r_int


@dataclass(frozen=True)
class SessionSummary:
    start_epoch: int
    end_epoch: int
    samples: list[Sample]
    cum_wh: list[float]
    total_wh: float
    start_v_ocv: float
    end_v_ocv: float
    is_deep: bool


def load_csv(path: Path) -> list[Sample]:
    if not path.is_file():
        return []
    samples: list[Sample] = []
    with path.open(newline="") as f:
        for row in csv.DictReader(f):
            try:
                epoch = int(row["epoch"])
                v_v = int(row["voltage_uV"]) / 1e6
                i_a = abs(int(row["current_uA"])) / 1e6
                w = float(row["power_W"])
            except (KeyError, ValueError):
                continue
            if v_v <= 0:
                continue
            bms_raw = row.get("bms_pct")
            bms_pct = int(float(bms_raw)) if bms_raw not in (None, "") else None
            est_raw = row.get("est_pct")
            est_pct = float(est_raw) if est_raw not in (None, "") else None
            samples.append(Sample(epoch, v_v, i_a, w, bms_pct, est_pct))
    samples.sort(key=lambda s: s.epoch)
    return samples


def split_sessions(samples: list[Sample], r_int: float) -> list[SessionSummary]:
    if not samples:
        return []
    groups: list[list[Sample]] = [[samples[0]]]
    for s in samples[1:]:
        if s.epoch - groups[-1][-1].epoch > SESSION_GAP_SECONDS:
            groups.append([s])
        elif s.epoch > groups[-1][-1].epoch:
            groups[-1].append(s)

    summaries: list[SessionSummary] = []
    for g in groups:
        if len(g) < 2:
            continue
        cum = [0.0]
        for a, b in zip(g, g[1:]):
            dt_s = b.epoch - a.epoch
            if 0 < dt_s <= MAX_STEP_SECONDS:
                cum.append(cum[-1] + 0.5 * (a.power_w + b.power_w) * (dt_s / 3600.0))
            else:
                cum.append(cum[-1])
        total_wh = cum[-1]
        start_v = g[0].v_ocv(r_int)
        end_v = g[-1].v_ocv(r_int)
        is_deep = (
            start_v >= DEEP_START_V_MIN
            and end_v <= DEEP_END_V_MAX
            and total_wh >= DEEP_MIN_WH
        )
        summaries.append(
            SessionSummary(
                start_epoch=g[0].epoch,
                end_epoch=g[-1].epoch,
                samples=g,
                cum_wh=cum,
                total_wh=total_wh,
                start_v_ocv=start_v,
                end_v_ocv=end_v,
                is_deep=is_deep,
            )
        )
    return summaries


def fit_curve(deep_sessions: list[SessionSummary], r_int: float) -> tuple[float, list[tuple[float, int]]]:
    if not deep_sessions:
        raise ValueError("Need at least one deep discharge session to fit a curve")

    total_wh = statistics.median(s.total_wh for s in deep_sessions)
    points: list[tuple[float, int]] = []
    for pct in range(100, -1, -5):
        voltages: list[float] = []
        for sess in deep_sessions:
            target_used = sess.total_wh * (1.0 - pct / 100.0)
            idx = min(range(len(sess.samples)), key=lambda k: abs(sess.cum_wh[k] - target_used))
            voltages.append(sess.samples[idx].v_ocv(r_int))
        points.append((round(statistics.median(voltages), 3), pct))

    return round(total_wh, 2), points


def render_calibration_block(total_wh: float, r_int: float, curve: list[tuple[float, int]]) -> str:
    lines = [
        "// BEGIN CALIBRATION",
        f"var TOTAL_WH = {total_wh:.2f}",
        f"var R_INT = {r_int:.2f}",
        "",
        "// [V_ocv, realPct] strictly descending from 100% to 0%",
        "var CURVE = [",
    ]
    for idx, (v, pct) in enumerate(curve):
        comma = "," if idx < len(curve) - 1 else ""
        lines.append(f"  [{v:.3f}, {pct}]{comma}")
    lines.append("]")
    lines.append("// END CALIBRATION")
    return "\n".join(lines)


def update_curve_js(curve_path: Path, total_wh: float, r_int: float, curve: list[tuple[float, int]]) -> None:
    text = curve_path.read_text()
    pattern = re.compile(r"// BEGIN CALIBRATION.*?// END CALIBRATION", re.DOTALL)
    if not pattern.search(text):
        raise ValueError(f"Calibration markers not found in {curve_path}")
    updated = pattern.sub(render_calibration_block(total_wh, r_int, curve), text, count=1)
    curve_path.write_text(updated)


def fmt_ts(epoch: int) -> str:
    return dt.datetime.fromtimestamp(epoch).strftime("%Y-%m-%d %H:%M")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path, default=DEFAULT_LOG, help="Passive discharge CSV")
    parser.add_argument("--curve", type=Path, default=DEFAULT_CURVE, help="Path to Curve.js")
    parser.add_argument("--apply", action="store_true", help="Write refitted curve to Curve.js")
    args = parser.parse_args(argv)

    sessions = split_sessions(load_csv(args.log), DEFAULT_R_INT)
    if not sessions:
        print("No discharge sessions found yet.")
        return 0

    print(f"Found {len(sessions)} discharge session(s):")
    for i, s in enumerate(sessions, 1):
        dur_min = (s.end_epoch - s.start_epoch) / 60.0
        tag = " [DEEP]" if s.is_deep else ""
        est_info = ""
        if s.samples[0].est_pct is not None and s.samples[-1].est_pct is not None:
            est_drop = s.samples[0].est_pct - s.samples[-1].est_pct
            est_info = f" | est drop {est_drop:+.1f}%"
        print(
            f"  #{i} {fmt_ts(s.start_epoch)} ({dur_min:5.0f}m): "
            f"{s.total_wh:5.2f} Wh | V_ocv {s.start_v_ocv:.2f}->{s.end_v_ocv:.2f}V{est_info}{tag}"
        )

    deep = [s for s in sessions if s.is_deep]
    if not deep:
        print("No deep discharge sessions yet (need V_ocv >= 12.1V to <= 10.0V and >= 10 Wh).")
        return 0

    total_wh, curve = fit_curve(deep, DEFAULT_R_INT)
    print(f"\nRefit from {len(deep)} deep session(s): TOTAL_WH = {total_wh:.2f} Wh (100%={curve[0][0]:.3f}V, 50%={curve[10][0]:.3f}V, 0%={curve[-1][0]:.3f}V)")

    if args.apply:
        update_curve_js(args.curve, total_wh, DEFAULT_R_INT, curve)
        print(f"Updated {args.curve}")
        subprocess.run(["omarchy-shell", "-q", "reloadPlugins"], check=False)
    else:
        print("Dry run — pass --apply to update Curve.js.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
