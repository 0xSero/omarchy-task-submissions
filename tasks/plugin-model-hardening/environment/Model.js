// Data model for an Omarchy bar plugin. Pure functions only, no I/O.
//
// The widget calls these with data from `check.sh`, `df` and the `nbfc`
// fan daemon, so anything may arrive malformed. Every function must stay
// total: bad input becomes "no data", never an exception.

function sortRows(rows) {
  var out = (Array.isArray(rows) ? rows : []).slice()
  var rank = { repo: 0, aur: 1, github: 2 }
  out.sort(function(a, b) {
    if (a.source !== b.source) return (rank[a.source] || 9) - (rank[b.source] || 9)
    return String(a.name).localeCompare(String(b.name))
  })
  return out
}

function countBySource(rows) {
  var repo = 0
  var aur = 0
  var list = Array.isArray(rows) ? rows : []
  for (var i = 0; i < list.length; i++) {
    if (!list[i]) continue
    if (list[i].source === "aur") aur++
    else repo++
  }
  return { repo: repo, aur: aur, total: repo + aur }
}

function dedupeDisks(disks) {
  var seen = {}
  var out = []
  var list = Array.isArray(disks) ? disks : []
  for (var i = 0; i < list.length; i++) {
    var d = list[i]
    if (!d || !d.mount) continue
    var key = d.source || (d.usedKb + ":" + d.availKb)
    if (seen[key] === undefined) {
      seen[key] = out.length
      out.push(d)
    } else if (String(d.mount).length > String(out[seen[key]].mount).length) {
      out[seen[key]] = d
    }
  }
  return out
}

function formatAge(createdMs, nowMs) {
  if (typeof createdMs !== "number" || !isFinite(createdMs) || createdMs <= 0) return ""
  var now = typeof nowMs === "number" ? nowMs : Date.now()
  var sec = Math.round((now - createdMs) / 1000)
  if (sec < 60) return sec + "s"
  var min = Math.floor(sec / 60)
  if (min < 60) return min + "m"
  var hr = Math.floor(min / 60)
  if (hr < 24) return hr + "h"
  return Math.floor(hr / 24) + "d"
}

function parseNbfcStatus(text) {
  var data
  try { data = JSON.parse(text) } catch (e) { return null }
  if (!data || !Array.isArray(data.Fans) || data.Fans.length === 0) return null
  var fans = data.Fans.map(function(raw, i) {
    return {
      index: i,
      name: raw.Name || "Fan",
      tempC: raw.Temperature,
      criticalC: raw.CriticalTemperature,
      auto: raw.AutoMode ? true : false,
      critical: raw.Critical === true,
      current: raw.CurrentSpeed,
      target: raw.TargetSpeed,
      requested: raw.RequestedSpeed,
      steps: raw.SpeedSteps
    }
  })
  return { readOnly: data.ReadOnly === true, fans: fans, primary: fans[0] }
}

function fanModeLabel(fan) {
  if (!fan) return "--"
  if (fan.auto) return "Auto"
  if (fan.critical) return "Critical"
  return "Manual"
}

if (typeof module !== "undefined") {
  module.exports = {
    sortRows: sortRows,
    countBySource: countBySource,
    dedupeDisks: dedupeDisks,
    formatAge: formatAge,
    parseNbfcStatus: parseNbfcStatus,
    fanModeLabel: fanModeLabel
  }
}
