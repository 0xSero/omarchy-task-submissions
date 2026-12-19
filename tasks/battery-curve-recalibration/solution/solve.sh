#!/bin/bash
set -eu
python3 - <<'PY'
from pathlib import Path

PLUGIN = Path("/app/plugin")


def edit(name, *changes):
    path = PLUGIN / name
    text = path.read_text()
    for old, new in changes:
        assert text.count(old) == 1, f"{name}: expected one match for {old!r}"
        text = text.replace(old, new)
    path.write_text(text)


# One logger state for every bar: Curve.js is a .pragma library singleton.
edit("Curve.js", ("""// END CALIBRATION
""", """// END CALIBRATION

// Shared by the widget on every monitor. Every poll can end the session; one
// owner writes the log, and the others take over when it goes away.
var dischargeLogger = {
  owner: null,
  lastLogEpoch: 0,
  lastSampleEpoch: 0,
  acOnline: true,
  sessionId: ""
}

// Returns the session id when this owner should write a row now, else "".
function claimDischargeLog(owner, epoch, acOnline, validVoltage, busy) {
  // Polls are staggered, so any monitor may be the only one to see the charger.
  var sinceSample = epoch - dischargeLogger.lastSampleEpoch
  if (!dischargeLogger.sessionId || acOnline !== dischargeLogger.acOnline ||
      sinceSample < 0 || sinceSample > 30 || !validVoltage) {
    // The random part keeps ids unique when the clock is set back.
    dischargeLogger.sessionId = epoch + "-" + Math.floor(Math.random() * 0x100000000).toString(16)
  }
  dischargeLogger.acOnline = acOnline
  dischargeLogger.lastSampleEpoch = epoch

  if (dischargeLogger.owner === null) dischargeLogger.owner = owner
  if (dischargeLogger.owner !== owner) return ""

  if (acOnline || !validVoltage || busy || Math.abs(epoch - dischargeLogger.lastLogEpoch) < 60) return ""
  dischargeLogger.lastLogEpoch = epoch
  return dischargeLogger.sessionId
}

function releaseDischargeLogger(owner) {
  if (dischargeLogger.owner === owner) dischargeLogger.owner = null
}
"""))

edit("BarWidget.qml", ("""  property real lastLogEpoch: 0
""", """  Component.onDestruction: Curve.releaseDischargeLogger(root)
"""), ("""    if (root.acOnline || voltageUv <= 0) return
    if (epoch - root.lastLogEpoch < 55) return
    if (logger.running) return
    root.lastLogEpoch = epoch
""", """    var sessionId = Curve.claimDischargeLog(root, epoch, root.acOnline, voltageUv > 0, logger.running)
    if (!sessionId) return
"""), (r"""printf 'epoch,voltage_uV,current_uA,power_W,bms_pct,est_pct\\n' > \"$file\"; " +
      "printf '%s,%s,%s,%s,%s,%s\\n' \"$1\" \"$2\" \"$3\" \"$4\" \"$5\" \"$6\" >> \"$file\"",
""", r"""printf 'epoch,voltage_uV,current_uA,power_W,bms_pct,est_pct,session_id\\n' > \"$file\"; " +
      "IFS= read -r header < \"$file\"; " +
      "[ \"$header\" != 'epoch,voltage_uV,current_uA,power_W,bms_pct,est_pct' ] || sed -i '1s/$/,session_id/' \"$file\"; " +
      "printf '%s,%s,%s,%s,%s,%s,%s\\n' \"$1\" \"$2\" \"$3\" \"$4\" \"$5\" \"$6\" \"$7\" >> \"$file\"",
"""), ("""      estVal.toFixed(1)
""", """      estVal.toFixed(1),
      sessionId
"""))

edit("recalibrate.py", ("""SESSION_GAP_SECONDS = 600
MAX_STEP_SECONDS = 360
DEEP_START_V_MIN = 12.10
DEEP_END_V_MAX = 10.00
""", """MAX_STEP_SECONDS = 90
DEEP_START_V_MIN = 12.50
DEEP_END_V_MAX = 9.00
"""), ("""    est_pct: float | None

    def v_ocv""", """    est_pct: float | None
    session_id: str

    def v_ocv"""), ("""            if v_v <= 0:
                continue
""", """            session_id = row.get("session_id") or ""
            if v_v <= 0 or not session_id:
                continue
"""), ("bms_pct, est_pct))", "bms_pct, est_pct, session_id))"),
("""        if s.epoch - groups[-1][-1].epoch > SESSION_GAP_SECONDS:
            groups.append([s])
        elif s.epoch > groups[-1][-1].epoch:
            groups[-1].append(s)
""", """        previous = groups[-1][-1]
        if s.session_id != previous.session_id or not 0 < s.epoch - previous.epoch <= MAX_STEP_SECONDS:
            groups.append([s])
        else:
            groups[-1].append(s)
"""), ("""            if 0 < dt_s <= MAX_STEP_SECONDS:
                cum.append(cum[-1] + 0.5 * (a.power_w + b.power_w) * (dt_s / 3600.0))
            else:
                cum.append(cum[-1])
""", """            cum.append(cum[-1] + 0.5 * (a.power_w + b.power_w) * (dt_s / 3600.0))
"""), ("""        points.append((round(statistics.median(voltages), 3), pct))

""", """        points.append((round(statistics.median(voltages), 3), pct))

    # Keep the table strictly descending so every voltage maps to one percentage.
    for i in range(1, len(points)):
        prev_v = points[i - 1][0]
        cur_v, cur_p = points[i]
        if cur_v >= prev_v:
            points[i] = (round(prev_v - 0.005, 3), cur_p)

"""), ("""No deep discharge sessions yet (need V_ocv >= 12.1V to <= 10.0V and >= 10 Wh).""",
"""No complete discharge sessions yet (need one uninterrupted run from V_ocv >= 12.5V to <= 9.0V and >= 10 Wh)."""),
('["omarchy-shell", "-q", "reloadPlugins"], check=False', '["omarchy-shell", "shell", "reloadPlugins"], check=False'))
PY
