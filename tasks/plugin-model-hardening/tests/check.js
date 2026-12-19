// Behavioural checks for the plugin data model.
const assert = require("node:assert/strict")
const Model = require("/app/Model.js")

// ---- sortRows -------------------------------------------------------------
const rows = [
  { source: "github", name: "ardia" },
  { source: "repo", name: "zeta" },
  { source: "aur", name: "beta" },
  { source: "repo", name: "alpha" },
  null,
  { source: "weird", name: "mystery" },
  { source: "aur", name: "Alpha" }
]
const original = rows.slice()
const sorted = Model.sortRows(rows)
assert.deepEqual(sorted.map((r) => r.source + ":" + r.name),
  ["repo:alpha", "repo:zeta", "aur:Alpha", "aur:beta", "github:ardia", "weird:mystery"])
assert.equal(rows.length, original.length, "input list changed")
assert.equal(rows[0], original[0], "input list reordered")
assert.deepEqual(Model.sortRows(null), [], "non-list input must be empty")
assert.deepEqual(Model.sortRows(["x", 3]), [], "non-object rows must be dropped")

// ---- countBySource --------------------------------------------------------
assert.deepEqual(Model.countBySource(rows),
  { repo: 2, aur: 2, github: 1, total: 5 })
assert.deepEqual(Model.countBySource([]), { repo: 0, aur: 0, github: 0, total: 0 })
assert.deepEqual(Model.countBySource("nope"), { repo: 0, aur: 0, github: 0, total: 0 })

// ---- dedupeDisks ----------------------------------------------------------
const disks = [
  { source: "/dev/mapper/root", mount: "/home", usedKb: 10, availKb: 20, pct: 50 },
  { source: "/dev/mapper/root", mount: "/", usedKb: 10, availKb: 20, pct: 50 },
  { source: "", mount: "/boot", usedKb: 1, availKb: 2, pct: 33 },
  { source: "-", mount: "/boot/efi", usedKb: 1, availKb: 2, pct: 33 },
  { source: "", mount: "/data", usedKb: 5, availKb: 5, pct: 50 },
  { mount: "" },
  null
]
const deduped = Model.dedupeDisks(disks)
assert.equal(deduped.length, 3)
assert.equal(deduped[0].mount, "/", "shorter mount must win")
assert.equal(deduped[1].mount, "/boot", "empty and '-' sources match by usage")
assert.equal(deduped[2].mount, "/data")
assert.deepEqual(Model.dedupeDisks(undefined), [])

// ---- formatAge ------------------------------------------------------------
const now = 1_800_000_000_000
assert.equal(Model.formatAge(0, now), "")
assert.equal(Model.formatAge(-5, now), "")
assert.equal(Model.formatAge("123", now), "")
assert.equal(Model.formatAge(now - 5_000, now), "5s")
assert.equal(Model.formatAge(now - 59_600, now), "59s", "must floor, not round")
assert.equal(Model.formatAge(now - 60_000, now), "1m")
assert.equal(Model.formatAge(now - 3_600_000, now), "1h")
assert.equal(Model.formatAge(now - 86_400_000, now), "1d")
assert.equal(Model.formatAge(now + 5_000, now), "0s", "future timestamps clamp")

// ---- parseNbfcStatus ------------------------------------------------------
assert.equal(Model.parseNbfcStatus(undefined), null)
assert.equal(Model.parseNbfcStatus(""), null)
assert.equal(Model.parseNbfcStatus("{oops"), null)
assert.equal(Model.parseNbfcStatus("[]"), null)
assert.equal(Model.parseNbfcStatus('{"Fans":[]}'), null)
assert.equal(Model.parseNbfcStatus('{"Fans":[{"Name":"x"}]}'), null, "no numbers at all")

const hostile = JSON.stringify({
  ReadOnly: "yes",
  Fans: [
    { Name: "<img src=x>", Temperature: 9999, CriticalTemperature: -999,
      AutoMode: "yes", Critical: true, CurrentSpeed: -50,
      TargetSpeed: 500, RequestedSpeed: "60", SpeedSteps: 9999 },
    { Name: "   ", Temperature: 40 },
    { Name: "kept-by-temp", CurrentSpeed: null, Temperature: 45 }
  ]
})
const parsed = Model.parseNbfcStatus(hostile)
assert.equal(parsed.readOnly, false, "readOnly must be a strict true")
assert.equal(parsed.fans.length, 3, "only a fan with no numbers at all is dropped")
const f = parsed.fans[0]
assert.equal(f.index, 0)
assert.equal(f.name, "img srcx")
assert.equal(f.tempC, 150)
assert.equal(f.criticalC, -40)
assert.equal(f.auto, false, "auto must be a strict true")
assert.equal(f.critical, true)
assert.equal(f.current, 0)
assert.equal(f.target, 100)
assert.equal(f.requested, 60)
assert.equal(f.steps, 255)
assert.equal(parsed.fans[1].name, "Fan")
assert.equal(parsed.fans[1].current, null)
assert.equal(parsed.fans[1].tempC, 40)
assert.equal(parsed.fans[2].name, "kept-by-temp")
assert.equal(parsed.fans[2].current, null)
assert.equal(parsed.primary, parsed.fans[0])

const long = Model.parseNbfcStatus(JSON.stringify({
  Fans: [{ Name: "A".repeat(200), CurrentSpeed: 10 }]
}))
assert.equal(long.fans[0].name.length, 40)

const many = Model.parseNbfcStatus(JSON.stringify({
  Fans: Array.from({ length: 12 }, (_, i) => ({ Name: "f" + i, CurrentSpeed: 10 }))
}))
assert.equal(many.fans.length, 8, "keep at most 8 fans")
assert.equal(many.fans[7].index, 7)

// ---- fanModeLabel ---------------------------------------------------------
assert.equal(Model.fanModeLabel(null), "--")
assert.equal(Model.fanModeLabel({ critical: true, auto: true }), "Critical")
assert.equal(Model.fanModeLabel({ critical: false, auto: true }), "Auto")
assert.equal(Model.fanModeLabel({ critical: false, auto: false }), "Manual")
