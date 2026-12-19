#!/bin/bash
set -eu
cat > /app/Model.js <<'JS'
// Data model for an Omarchy bar plugin. Pure functions only, no I/O.

function numOrNull(value) {
  if (typeof value === "number") return isFinite(value) ? value : null
  if (typeof value === "string" && value.trim() !== "") {
    var n = Number(value)
    return isFinite(n) ? n : null
  }
  return null
}

function clamp(value, min, max) {
  if (value === null || value === undefined || isNaN(value)) return null
  return Math.min(max, Math.max(min, value))
}

function sortRows(rows) {
  var rank = { repo: 0, aur: 1, github: 2 }
  var out = []
  var list = Array.isArray(rows) ? rows : []
  for (var i = 0; i < list.length; i++) {
    if (list[i] && typeof list[i] === "object") out.push(list[i])
  }
  out.sort(function(a, b) {
    if (a.source !== b.source) {
      var ra = rank[a.source]
      var rb = rank[b.source]
      if (ra === undefined) ra = 9
      if (rb === undefined) rb = 9
      return ra - rb
    }
    return String(a.name).localeCompare(String(b.name))
  })
  return out
}

function countBySource(rows) {
  var counts = { repo: 0, aur: 0, github: 0, total: 0 }
  var list = Array.isArray(rows) ? rows : []
  for (var i = 0; i < list.length; i++) {
    var row = list[i]
    if (!row || typeof row !== "object") continue
    if (row.source === "repo" || row.source === "aur" || row.source === "github") {
      counts[row.source]++
      counts.total++
    }
  }
  return counts
}

function dedupeDisks(disks) {
  var slots = {}
  var out = []
  var list = Array.isArray(disks) ? disks : []
  for (var i = 0; i < list.length; i++) {
    var d = list[i]
    if (!d || typeof d !== "object" || !d.mount) continue
    var hasSource = typeof d.source === "string" && d.source !== "" && d.source !== "-"
    var key = hasSource ? "src:" + d.source : "anon:" + d.usedKb + ":" + d.availKb
    if (slots[key] === undefined) {
      slots[key] = out.length
      out.push(d)
    } else if (String(d.mount).length < String(out[slots[key]].mount).length) {
      out[slots[key]] = d
    }
  }
  return out
}

function formatAge(createdMs, nowMs) {
  if (typeof createdMs !== "number" || !isFinite(createdMs) || createdMs <= 0) return ""
  var now = typeof nowMs === "number" && isFinite(nowMs) ? nowMs : Date.now()
  var sec = Math.max(0, Math.floor((now - createdMs) / 1000))
  if (sec < 60) return sec + "s"
  var min = Math.floor(sec / 60)
  if (min < 60) return min + "m"
  var hr = Math.floor(min / 60)
  if (hr < 24) return hr + "h"
  return Math.floor(hr / 24) + "d"
}

function cleanName(name) {
  if (typeof name !== "string") return "Fan"
  var text = name
    .replace(/[\u0000-\u001f\u007f]/g, "")
    .replace(/[^A-Za-z0-9 ._+-]/g, "")
    .replace(/ {2,}/g, " ")
    .trim()
    .slice(0, 40)
  return text === "" ? "Fan" : text
}

function parseNbfcStatus(text) {
  if (typeof text !== "string") return null
  var data
  try { data = JSON.parse(text) } catch (e) { return null }
  if (!data || typeof data !== "object" || Array.isArray(data)) return null
  if (!Array.isArray(data.Fans)) return null

  var fans = []
  for (var i = 0; i < data.Fans.length && fans.length < 8; i++) {
    var raw = data.Fans[i]
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) continue
    var current = clamp(numOrNull(raw.CurrentSpeed), 0, 100)
    var tempC = clamp(numOrNull(raw.Temperature), -40, 150)
    if (current === null && tempC === null) continue
    fans.push({
      index: fans.length,
      name: cleanName(raw.Name),
      tempC: tempC,
      criticalC: clamp(numOrNull(raw.CriticalTemperature), -40, 150),
      auto: raw.AutoMode === true,
      critical: raw.Critical === true,
      current: current,
      target: clamp(numOrNull(raw.TargetSpeed), 0, 100),
      requested: clamp(numOrNull(raw.RequestedSpeed), 0, 100),
      steps: clamp(numOrNull(raw.SpeedSteps), 0, 255)
    })
  }
  if (fans.length === 0) return null
  return { readOnly: data.ReadOnly === true, fans: fans, primary: fans[0] }
}

function fanModeLabel(fan) {
  if (!fan) return "--"
  if (fan.critical === true) return "Critical"
  if (fan.auto === true) return "Auto"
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
JS
