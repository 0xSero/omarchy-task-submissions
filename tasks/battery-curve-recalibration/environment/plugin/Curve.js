.pragma library

// Example 3S pack, 24.00 Wh from full to empty as shipped.
// recalibrate.py --apply rewrites the block below.
// BEGIN CALIBRATION
var TOTAL_WH = 24.00
var R_INT = 0.30

// [V_ocv, realPct] strictly descending from 100% to 0%
var CURVE = [
  [12.500, 100],
  [12.310, 95],
  [12.150, 90],
  [12.010, 85],
  [11.890, 80],
  [11.790, 75],
  [11.700, 70],
  [11.610, 65],
  [11.540, 60],
  [11.460, 55],
  [11.390, 50],
  [11.310, 45],
  [11.230, 40],
  [11.140, 35],
  [11.040, 30],
  [10.910, 25],
  [10.740, 20],
  [10.510, 15],
  [10.190, 10],
  [9.710, 5],
  [9.000, 0]
]
// END CALIBRATION

function interpolatePct(vOcv) {
  if (vOcv >= CURVE[0][0]) return 100
  var last = CURVE.length - 1
  if (vOcv <= CURVE[last][0]) return 0
  for (var i = 0; i < last; i++) {
    var vHi = CURVE[i][0]
    var pHi = CURVE[i][1]
    var vLo = CURVE[i + 1][0]
    var pLo = CURVE[i + 1][1]
    if (vOcv <= vHi && vOcv >= vLo) {
      var frac = (vOcv - vLo) / (vHi - vLo)
      return pLo + frac * (pHi - pLo)
    }
  }
  return 0
}

function estimatePct(voltageV, currentA, acOnline, status) {
  if (acOnline) {
    if (status === "Full" || status === "Not charging" || (currentA < 0.05 && voltageV >= 12.60)) {
      return 100
    }
    var vOcvCharge = voltageV - currentA * R_INT
    return Math.min(99, Math.max(0, interpolatePct(vOcvCharge)))
  }
  var vOcvDisc = voltageV + currentA * R_INT
  return Math.min(100, Math.max(0, interpolatePct(vOcvDisc)))
}

function formatDuration(hours) {
  if (!isFinite(hours) || hours <= 0) return ""
  var totalMin = Math.round(hours * 60)
  if (totalMin < 1) return "<1m"
  var h = Math.floor(totalMin / 60)
  var m = totalMin % 60
  if (h === 0) return m + "m"
  return h + "h " + (m < 10 ? "0" + m : m) + "m"
}

function batteryIcon(pct, acOnline, isFull) {
  var chargingIcons = ["󰢜", "󰂆", "󰂇", "󰂈", "󰢝", "󰂉", "󰢞", "󰂊", "󰂋", "󰂅"]
  var defaultIcons = ["󰁺", "󰁻", "󰁼", "󰁽", "󰁾", "󰁿", "󰂀", "󰂁", "󰂂", "󰁹"]
  var idx = Math.max(0, Math.min(9, Math.floor((pct / 100) * 10)))
  if (acOnline && isFull) return "󰂅"
  if (acOnline) return chargingIcons[idx]
  return defaultIcons[idx]
}
