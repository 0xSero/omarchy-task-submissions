// Pure helpers shared by Bar.qml (excerpt).
.pragma library

function entryId(entry) {
  if (typeof entry === "string") return entry
  return entry && entry.id ? String(entry.id) : ""
}

function sectionIds(layout, section) {
  var list = (layout && layout[section]) || []
  var out = []
  for (var i = 0; i < list.length; i++) out.push(entryId(list[i]))
  return out
}
