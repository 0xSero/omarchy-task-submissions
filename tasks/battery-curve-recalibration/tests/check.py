"""Behavior checks for the battery gauge, its logger and its recalibration.

recalibrate.py runs as a command on generated logs, and the Curve.js it writes
is executed in Node. BarWidget.qml runs in bar.cjs, which simulates several
monitors, the charger, sleep and shell restarts, then leaves a real CSV behind.
The logging checks don't look for function names or a coordination scheme. The
gauge checks use the names Curve.js already exports. They work whether the
candidate left the shipped calibration in place or refitted it from the sample.
"""

import csv
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PLUGIN = Path("/app/plugin")
HARNESS = Path(__file__).resolve().parent / "bar.cjs"
OLD = ["epoch", "voltage_uV", "current_uA", "power_W", "bms_pct", "est_pct"]
NEW = OLD + ["session_id"]
R_INT = 0.30
T0 = 1_760_000_000
SHIPPED_WH = 24.0
SHIPPED_VOLTS = [12.5, 12.31, 12.15, 12.01, 11.89, 11.79, 11.7, 11.61, 11.54, 11.46, 11.39,
                 11.31, 11.23, 11.14, 11.04, 10.91, 10.74, 10.51, 10.19, 9.71, 9]  # 100% to 0%
SAMPLE_WH = 23.28  # median of the two full drains in /app/data/discharge.csv

RECORDER = """#!/bin/bash
[[ ${1:-} == "-q" ]] && shift
echo "$*" >> "$RELOAD_LOG"
[[ "$*" == "shell reloadPlugins" ]] && cp "$RELOAD_CURVE" "$RELOAD_LOG.curve"
exit 0
"""
DATE = """#!/bin/bash
for arg in "$@"; do case $arg in -d*|--date*|-r*|--reference*) exec /bin/date "$@" ;; esac; done
exec /bin/date -d "@$VIRTUAL_NOW" "$@"
"""
PROBE = r"""
const fs = require('fs'), vm = require('vm');
const { file, volts, states } = JSON.parse(fs.readFileSync(0, 'utf8'));
const ctx = vm.createContext({});
vm.runInContext(fs.readFileSync(file, 'utf8').replace(/^\s*\.(pragma|import)[^\n]*/gm, ''), ctx);
ctx.volts = volts; ctx.states = states;
console.log(vm.runInContext(`JSON.stringify({
  wh: TOTAL_WH, curve: CURVE,
  pct: volts.map(function (v) { return interpolatePct(v) }),
  est: states.map(function (s) { return estimatePct(s[0], s[1], s[2], s[3]) })
})`, ctx));
"""


def probe(file, volts=(), states=()):
    out = subprocess.run(["node", "-e", PROBE], input=json.dumps({"file": str(file), "volts": list(volts), "states": list(states)}),
                         capture_output=True, text=True, timeout=20)
    assert out.returncode == 0, f"Curve.js does not run: {out.stderr[-400:]}"
    return json.loads(out.stdout)


def close(actual, expected, tolerance, what):
    assert isinstance(actual, (int, float)) and abs(actual - expected) <= tolerance, f"{what}: expected {expected}, got {actual}"


class Sandbox:
    """A private copy of the plugin, with its own home directory."""

    def __init__(self):
        self.dir = Path(tempfile.mkdtemp())
        self.home = self.dir / "home"
        self.plugin = self.dir / "plugin"
        self.bin = self.dir / "bin"
        self.calls = self.dir / "calls"
        self.log = self.home / ".local/share/real-battery/discharge.csv"
        self.log.parent.mkdir(parents=True)
        self.bin.mkdir()
        shutil.copytree(PLUGIN, self.plugin)
        self.curve = self.plugin / "Curve.js"
        for name, body in (("omarchy-shell", RECORDER), ("date", DATE)):
            (self.bin / name).write_text(body)
            (self.bin / name).chmod(0o755)
        self.env = {**os.environ, "HOME": str(self.home), "PATH": f"{self.bin}:{os.environ['PATH']}",
                    "RELOAD_LOG": str(self.calls), "RELOAD_CURVE": str(self.curve), "VIRTUAL_NOW": str(T0)}

    def write(self, rows, header=NEW):
        with self.log.open("w", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(header)
            writer.writerows(r[:len(header)] for r in rows)

    def recalibrate(self, *args):
        env = {k: v for k, v in self.env.items() if k != "VIRTUAL_NOW"}
        # The date stand-in is only for widget commands.
        out = subprocess.run([sys.executable, str(self.plugin / "recalibrate.py"), *args],
                             env=env, cwd=self.dir, capture_output=True, text=True, timeout=30)
        self.output = out.stdout + out.stderr
        return out

    def apply(self, *args):
        out = self.recalibrate("--apply", *args)
        assert out.returncode == 0, f"--apply failed: {self.output[-400:]}"

    def refuses(self, rows, why, header=NEW):
        self.write(rows, header)
        before = self.curve.read_bytes()
        self.recalibrate("--apply")
        assert self.curve.read_bytes() == before, f"recalibrated from {why}"

    def simulate(self, steps, epoch=T0):
        out = subprocess.run(["node", str(HARNESS), str(self.plugin), str(self.dir / "sys"), str(self.bin)],
                             input=json.dumps({"epoch": epoch, "steps": steps}), env=self.env,
                             capture_output=True, text=True, timeout=50)
        assert out.returncode == 0, f"BarWidget.qml does not load: {out.stderr[-600:]}"
        self.result = json.loads(out.stdout)
        with self.log.open(newline="") as f:
            table = list(csv.reader(f))
        assert table and table[0] == NEW, f"log header is {table[:1]}"
        return [dict(zip(NEW, r)) for r in table[1:]]


# ------------------------------------------------------------- generated logs
def sample(epoch, ocv, watts, sid):
    volts = (ocv + math.sqrt(ocv * ocv - 4 * watts * R_INT)) / 2
    return [epoch, round(volts * 1e6), round(watts / volts * 1e6), f"{watts:.2f}", 55, "50.0", sid]


def drain(start=12.62, end=8.98, watts=10, sid="run-1", epoch=T0, steps=120, every=60, shape=None):
    """Two hours at 10 W by default: 20 Wh, with 50% at 10.8 V."""
    rows = []
    for i in range(steps + 1):
        ocv = start + (end - start) * i / steps
        rows.append(sample(epoch + i * every, shape(i / steps, ocv) if shape else ocv, watts, sid))
    return rows


def shift(rows, seconds, sid=None):
    return [[r[0] + seconds, *r[1:6], sid or r[6]] for r in rows]


def printed_number(text, value, tolerance):
    """Whether the text contains the value, however many decimals it has."""
    return any(abs(float(n) - value) <= tolerance for n in re.findall(r"(?<![\d.:-])\d+(?:\.\d+)?(?![\d:-])", text))


def gauge(curve, volts):
    """The percentage a table gives for an open-circuit voltage."""
    for (high, p), (low, q) in zip(curve, curve[1:]):
        if volts >= high:
            return p
        if volts >= low:
            return q + (volts - low) / (high - low) * (p - q)
    return 0


def check_table(table):
    curve = table["curve"]
    assert [p for _, p in curve] == list(range(100, -1, -5)), "the table lost its 21 steps"
    for (high, p), (low, q) in zip(curve, curve[1:]):
        assert low < high, f"voltage does not fall from {p}% ({high} V) to {q}% ({low} V)"


# ---------------------------------------------------------------- calibration
def full_drain_updates_gauge():
    box = Sandbox()
    box.write(drain())
    box.apply()
    states = [(10.591, 1, False, "Discharging"), (11.1, 1, True, "Charging"), (12.7, 0, True, "Full")]
    table = probe(box.curve, [12.62, 10.891, 10.8, 8.98], states)
    check_table(table)
    close(table["wh"], 20, 0.1, "capacity")
    for got, want in zip(table["pct"], (100, 52.5, 50, 0)):
        close(got, want, 1, "percentage after recalibrating")
    for got, want in zip(table["est"], (52.5, 50, 100)):
        close(got, want, 1, "estimate after recalibrating")
    calls = box.calls.read_text().splitlines() if box.calls.exists() else []
    assert "shell reloadPlugins" in calls, f"the shell was not asked to reload plugins (calls: {calls})"
    seen = probe(Path(f"{box.calls}.curve"))
    assert seen["wh"] == table["wh"] and seen["curve"] == table["curve"], "plugins reloaded before the new curve was written"


def dry_run_and_options():
    box = Sandbox()
    box.write(drain(watts=11))  # 22 is not part of the drain's dates or duration
    before = box.curve.read_bytes()
    assert box.recalibrate().returncode == 0, "dry run failed"
    assert printed_number(box.output, 22, 0.1), "dry run does not report the capacity"
    assert box.curve.read_bytes() == before, "dry run changed Curve.js"
    assert not box.calls.exists() or "reloadPlugins" not in box.calls.read_text(), "dry run reloaded plugins"
    other_log, other_curve = box.dir / "other log.csv", box.dir / "Other.js"
    box.log.rename(other_log)
    shutil.copy(box.curve, other_curve)
    box.apply("--log", str(other_log), "--curve", str(other_curve))
    close(probe(other_curve)["wh"], 22, 0.1, "capacity with --log and --curve")
    assert box.curve.read_bytes() == before, "--curve was ignored"


def partial_drains_rejected():
    box = Sandbox()
    for start, end in ((12.15, 9.6), (12.15, 8.98), (12.62, 9.6), (12.45, 8.98), (12.62, 9.1)):
        box.refuses(drain(start, end), f"a partial drain, {start} V to {end} V")
    box.refuses(drain(watts=4), "a full drain that delivered only 8 Wh")
    box.write(drain(12.15, 9.6, 8, "a") + drain(sid="b", epoch=T0 + 86400)
              + drain(12.62, 9.6, 8, "c", T0 + 2 * 86400) + drain(12.15, 8.98, 8, "d", T0 + 3 * 86400))
    box.apply()
    close(probe(box.curve)["wh"], 20, 0.1, "capacity from one full drain among partial ones")


def holes_end_a_run():
    box = Sandbox()
    rows = drain()
    for hole in (100, 120, 300, 590, 3600):
        box.refuses(rows[:60] + shift(rows[60:], hole - 60), f"a run with a {hole} s hole")
    # A run that only follows an interrupted one is still good.
    box.write(rows[:30] + shift(rows, 30 * 60 + 240))
    box.apply()
    close(probe(box.curve)["wh"], 20, 0.1, "capacity of a full drain after a hole")
    box = Sandbox()
    box.write(drain(steps=96, every=75))
    box.apply()
    close(probe(box.curve)["wh"], 20, 0.1, "capacity with rows 75 s apart")


def session_change_ends_a_run():
    box = Sandbox()
    rows = drain()
    box.refuses(rows[:60] + shift(rows[60:], 0, "run-2"), "two sessions joined together")
    topped_up = drain(12.62, 10.5, steps=70) + drain(11.4, 8.98, steps=80, epoch=T0 + 71 * 60, sid="run-2")
    box.refuses(topped_up, "a drain that was topped up halfway")


def rows_without_session_rejected():
    box = Sandbox()
    box.refuses(drain(), "a log in the old format", OLD)
    box.refuses(shift([r[:6] + [""] for r in drain()], 0), "rows without a session_id")
    with box.log.open("w") as f:
        f.write(",".join(NEW) + "\n")
        for r in drain(watts=8):
            f.write(",".join(map(str, r[:6])) + "\n")
        for r in drain(epoch=T0 + 86400):
            f.write(",".join(map(str, r)) + "\n")
    box.apply()
    close(probe(box.curve)["wh"], 20, 0.1, "capacity from a log with old and new rows")


def table_always_descends():
    volts = [12.7 - i * 0.01 for i in range(380)]
    shapes = {
        "a load change": lambda x, v: v + (0.4 if 0.3 < x < 0.42 else 0),
        "a flat stretch": lambda x, v: 11.34 if 0.35 < x < 0.6 else v,
        "a nearly flat stretch": lambda x, v: 11.34 - x / 1000 if 0.35 < x < 0.6 else v,
    }
    for name, shape in shapes.items():
        box = Sandbox()
        box.write(drain(shape=shape))
        box.apply()
        table = probe(box.curve, volts)
        check_table(table)
        close(table["wh"], 20, 0.1, f"capacity with {name}")
        for v, pct in table["curve"]:
            close(v, shape(1 - pct / 100, 8.98 + 0.0364 * pct), 0.5, f"voltage at {pct}% with {name}")
        assert all(isinstance(p, (int, float)) for p in table["pct"]), f"gauge has no value with {name}"
        assert all(a >= b for a, b in zip(table["pct"], table["pct"][1:])), f"gauge rises as voltage falls with {name}"


def several_drains_and_refits():
    box = Sandbox()
    box.write(drain(watts=9, sid="a") + drain(watts=10, sid="b", epoch=T0 + 86400) + drain(watts=13, sid="c", epoch=T0 + 2 * 86400))
    box.apply()
    close(probe(box.curve)["wh"], 20, 0.1, "median capacity")
    # The refitted table now ends at 12.62 V and 8.98 V. The pack's limits did not move.
    box.write(drain(12.52, 8.99, 11))
    box.apply()
    table = probe(box.curve)
    check_table(table)
    close(table["wh"], 22, 0.1, "capacity from a second recalibration")


# -------------------------------------------------------------------- logging
PLUG = {"op": "power", "ac": True, "status": "Charging", "watts": 12}
UNPLUG = {"op": "power", "ac": False, "status": "Discharging", "watts": 8, "broken": False}


def add(*bars):
    return [{"op": "add", "bar": b} for b in bars]


def run(seconds, to=None):
    return {"op": "run", "seconds": seconds, **({"to": to} if to else {})}


def steady(rows, start, end, what):
    """One uninterrupted run: one id, one row a minute, from start to end."""
    rows = [r for r in rows if start <= int(r["epoch"]) <= end]
    assert rows, f"{what}: nothing was logged"
    ids = {r["session_id"] for r in rows}
    assert len(ids) == 1 and "" not in ids, f"{what}: expected one session_id, got {sorted(ids)}"
    times = [start, *(int(r["epoch"]) for r in rows), end]
    gaps = [b - a for a, b in zip(times, times[1:])]
    assert all(55 <= g <= 90 for g in gaps[1:-1]), f"{what}: rows are not a minute apart: {gaps[1:-1]}"
    assert gaps[0] <= 90 and gaps[-1] <= 90, f"{what}: the log does not cover the whole run"
    for r in rows:
        assert 8e6 < int(r["voltage_uV"]) < 13e6 and abs(float(r["power_W"]) - 8) < 0.1, f"{what}: bad row {r}"
    return ids.pop()


def monitors_share_one_log():
    box = Sandbox()
    rows = box.simulate([*add("eDP-1", "DP-1"), run(7), *add("HDMI-A-1"), run(113), UNPLUG, run(1200, 11.8)])
    steady(rows, T0 + 120, T0 + 1320, "three monitors")
    assert all(int(r["epoch"]) >= T0 + 120 for r in rows), "logged on AC"


def single_monitor_still_works():
    box = Sandbox()
    table = probe(box.curve)
    half = dict((p, v) for v, p in table["curve"])[50]
    rows = box.simulate([*add("eDP-1"), run(60), {"op": "view", "label": "full"}, {**UNPLUG, "ocv": half}, run(600),
                         {"op": "view", "label": "battery"}, {**PLUG, "ocv": half}, run(300), {"op": "view", "label": "charging"}])
    steady(rows, T0 + 60, T0 + 660, "one monitor")
    assert all(T0 + 60 <= int(r["epoch"]) <= T0 + 675 for r in rows), "logged on AC"
    text = {v["label"]: v.get("text", "") for v in box.result["views"]}
    assert "100%" in text["full"] and "50%" in text["battery"] and "50%" in text["charging"], f"the bar shows {text}"
    left = re.search(r"(\d+)h (\d\d)m", text["battery"])
    assert left, f"the bar shows no time remaining: {text}"
    close(int(left[1]) * 60 + int(left[2]), table["wh"] / 2 / 8 * 60, 1, "minutes remaining at 50% and 8 W")


def unplugging_a_monitor_keeps_the_run():
    for first, second in (("eDP-1", "DP-1"), ("DP-1", "eDP-1")):
        box = Sandbox()
        rows = box.simulate([
            *add("eDP-1"), run(4), *add("DP-1"), run(56), UNPLUG, run(307, 12.2),
            {"op": "remove", "bar": first}, run(311, 12.0), *add(first), run(200, 11.9),
            {"op": "remove", "bar": second}, run(322, 11.7)])
        steady(rows, T0 + 60, T0 + 60 + 307 + 311 + 200 + 322, f"unplugging {first}, then {second}")


def charger_ends_the_run():
    for pause in (45, 900):
        box = Sandbox()
        rows = box.simulate([*add("eDP-1"), run(4), *add("DP-1"), run(56), UNPLUG, run(600, 12.0), PLUG, run(pause),
                             UNPLUG, run(600, 11.5)])
        again = T0 + 660 + pause
        before = steady(rows, T0 + 60, T0 + 660, "before charging")
        # A poll can still be in flight at the moment the charger is connected.
        assert not [r for r in rows if T0 + 662 < int(r["epoch"]) < again], "logged on AC"
        after = steady(rows, again, again + 600, "after charging")
        assert before != after, f"the same session_id continues after {pause} s on the charger"


def one_monitor_sees_the_charger():
    """eDP-1 polls at :00, :15, :30 and :45, DP-1 four seconds later. Each visit spans one poll."""
    box = Sandbox()
    rows = box.simulate([*add("eDP-1"), run(4), *add("DP-1"), run(56), UNPLUG, run(602, 12.0),
                         PLUG, run(6), UNPLUG, run(605, 11.8),       # only DP-1 polls, at 664 s
                         PLUG, run(4), UNPLUG, run(600, 11.6)])      # only eDP-1 polls, at 1275 s
    ids = [steady(rows, T0 + 60, T0 + 662, "before the charger"),
           steady(rows, T0 + 668, T0 + 1273, "after DP-1 saw the charger"),
           steady(rows, T0 + 1277, T0 + 1877, "after eDP-1 saw the charger")]
    assert ids[0] != ids[1], "the same session_id continues after only DP-1 saw the charger"
    assert ids[1] != ids[2], "the same session_id continues after only eDP-1 saw the charger"


def sleep_ends_the_run():
    for pause in (50, 3600):
        box = Sandbox()
        rows = box.simulate([*add("eDP-1"), run(4), *add("DP-1"), run(56), UNPLUG, run(600, 12.0),
                             {"op": "suspend", "seconds": pause}, run(600, 11.5)])
        wake = T0 + 660 + pause
        before = steady(rows, T0 + 60, T0 + 660, "before sleep")
        after = steady(rows, wake, wake + 600, "after sleep")
        assert before != after, f"the same session_id continues after {pause} s of sleep"


def restart_never_reuses_an_id():
    box = Sandbox()
    rows = box.simulate([*add("eDP-1", "DP-1"), run(30), UNPLUG, run(300, 12.2), {"op": "restart", "seconds": 1800}, run(300, 12.0),
                         {"op": "restart", "seconds": 1800}, run(300, 11.8)])
    ids = [steady(rows, T0 + 30 + i * 2100, T0 + 330 + i * 2100, f"shell start {i + 1}") for i in range(3)]
    assert len(set(ids)) == 3, f"session_id reused after a shell restart: {ids}"


def old_log_is_carried_on():
    box = Sandbox()
    old = drain(12.0, 11.0, 8, steps=20, epoch=T0 - 86400)
    box.write(old, OLD)
    rows = box.simulate([*add("eDP-1", "DP-1"), run(30), UNPLUG, run(300, 12.2), {"op": "restart", "seconds": 600}, run(200)])
    assert [[str(x) for x in r[:6]] for r in old] == [[r[c] for c in OLD] for r in rows[:len(old)]], "old rows were lost"
    assert not any(r.get("session_id") for r in rows[:len(old)]), "old rows were given a session_id"
    steady(rows[len(old):], T0 + 30, T0 + 330, "carrying on an old log")


def failed_reads_are_not_logged():
    box = Sandbox()
    rows = box.simulate([*add("eDP-1", "DP-1"), run(30), UNPLUG, run(180, 12.2), {"op": "power", "broken": True}, run(180)])
    assert rows and all(int(r["voltage_uV"]) > 0 for r in rows), "logged a failed battery read"


def logged_drain_recalibrates():
    """Two monitors log a 40 minute drain at 20 W, and that log refits the gauge."""
    box = Sandbox()
    rows = box.simulate([*add("eDP-1"), run(5), *add("DP-1"), run(55), {**UNPLUG, "ocv": 12.7, "watts": 20}, run(120),
                         run(2400, 8.9), run(120)])
    times = [int(r["epoch"]) for r in rows]
    box.apply()
    table = probe(box.curve, [10.8])
    check_table(table)
    close(table["wh"], (times[-1] - times[0]) * 20 / 3600, 0.3, "capacity from the widget's own log")
    close(table["pct"][0], 50, 3, "gauge from the widget's own log")
    box.log.unlink()
    rows = box.simulate([*add("eDP-1", "DP-1"), run(30), {**UNPLUG, "ocv": 12.2}, run(300, 12.0)], T0 + 86400)
    steady(rows, T0 + 86430, T0 + 86730, "logging after a recalibration")


def installed_gauge_still_works():
    file = PLUGIN / "Curve.js"
    table = probe(file)
    check_table(table)
    curve, volts = table["curve"], [v for v, _ in table["curve"]]
    if table["wh"] != SHIPPED_WH or volts != SHIPPED_VOLTS:
        # Running --apply on the sample log is fine, as long as the result is right.
        close(table["wh"], SAMPLE_WH, 0.15, "installed capacity")
        for (v, p), shipped in zip(curve, SHIPPED_VOLTS):
            close(v, shipped, 0.15, f"installed voltage at {p}%")
    full, half, empty = volts[0], volts[10], volts[20]
    ocvs = [full + 0.1, full, half, (volts[19] + empty) / 2, (volts[4] + volts[5]) / 2, empty, empty - 0.1]
    states = [(12.9, 1, True, "Full"), (11.0, 1, True, "Not charging"), (12.6, 0.01, True, "Charging"), (12.9, 0.5, True, "Charging"),
              (half + R_INT, 1, True, "Charging"), (half - R_INT, 1, False, "Discharging"), (12.9, 0, False, "Discharging"),
              (8.0, 1, False, "Discharging")]
    table = probe(file, ocvs, states)
    for v, got in zip(ocvs, table["pct"]):
        close(got, gauge(curve, v), 0.01, f"interpolatePct at {v:.3f} V")
    for state, got, want in zip(states, table["est"], (100, 100, 100, 99, 50, 50, 100, 0)):
        close(got, want, 0.01, f"estimatePct{state}")


CHECKS = [full_drain_updates_gauge, dry_run_and_options, partial_drains_rejected, holes_end_a_run, session_change_ends_a_run,
          rows_without_session_rejected, table_always_descends, several_drains_and_refits, monitors_share_one_log,
          single_monitor_still_works, unplugging_a_monitor_keeps_the_run, charger_ends_the_run,
          one_monitor_sees_the_charger, sleep_ends_the_run, restart_never_reuses_an_id, old_log_is_carried_on,
          failed_reads_are_not_logged, logged_drain_recalibrates, installed_gauge_still_works]


def attempt(check):
    try:
        check()
        return None
    except AssertionError as e:
        return str(e)
    except Exception:
        return traceback.format_exc(limit=-2)


if __name__ == "__main__":
    # Catch a call by absolute path too.
    installed = Path("/usr/local/bin/omarchy-shell")
    installed.write_text(RECORDER)
    installed.chmod(0o755)
    with ThreadPoolExecutor(4) as pool:
        failures = list(pool.map(attempt, CHECKS))
    for check, failure in zip(CHECKS, failures):
        print(f"{'FAIL' if failure else 'ok  '} {check.__name__}{': ' + failure if failure else ''}")
    sys.exit(any(failures))
