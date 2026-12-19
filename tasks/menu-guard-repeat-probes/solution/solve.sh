#!/bin/bash
set -eu

# The fix proposed upstream: find the commands that more than one guard runs
# first, as a bare command, run each once beside the readers through a process
# substitution that hands back its exit status, and have every guard that
# starts with it test that status instead.
node - /app/shell/plugins/menu/MenuModel.js <<'JS'
const fs = require('fs')
const file = process.argv[2]
let text = fs.readFileSync(file, 'utf8')

function replace(oldText, newText) {
  const count = text.split(oldText).length - 1
  if (count !== 1) {
    console.error(`expected one match, found ${count}: ${oldText.slice(0, 80)}`)
    process.exit(1)
  }
  text = text.replace(oldText, () => newText)
}

replace(`function guardPrelude(guards) {
  var start = ""
  var collect = ""
`, `function guardPrelude(guards, probes) {
  var start = ""
  var collect = ""

  for (var p = 0; p < (probes || []).length; p++) {
    var status = "__omarchy_probe_" + p
    var pipe = "__omarchy_probe_fd_" + p
    start += "exec {" + pipe + "}< <(" + probes[p] + " >/dev/null 2>&1 </dev/null; printf %s \\"$?\\")\\n"
    collect += "IFS= read -r -d '' " + status + " <&$" + pipe + " || :\\n"
      + "exec {" + pipe + "}<&-\\n"
  }
`)

replace(`function guardLine(id, tag, expression) {
  return "if { " + substituteGuardReaders(expression) + "; } >/dev/null 2>&1; then echo "
`, `// Commands that several guards run as a whole condition: \`omarchy-hw-x86\`
// gates ten rows and \`omarchy-hw-laptop\` six. Each repeat is another
// process start for the same answer, and nothing a guard asks changes between
// two rows of one batch. So a command that more than one guard runs first
// runs once, beside the readers, and each of those guards tests the exit
// status it left.
//
// Only a guard's head is taken: an \`omarchy-*\` name and plain words, no
// quotes, expansions or redirections, with nothing before it but \`!\` and
// nothing after it but \`&&\`, \`||\` or the end. A head always runs, before
// anything in the guard could change the directory or the environment, and
// never inside quotes, a substitution or a group that would run it in another
// shell or hand its output on. The guard discards that output and gives it no
// input, so the status is all it contributed -- unless the guard goes on to
// read \`$?\`, \`$_\` or PIPESTATUS, which see more than whether it was zero.
//
// Everything else runs as written: those guards, a command further along a
// guard (\`omarchy-hw-laptop && …\` keeps a desktop from asking about its
// internal monitor, and the batch must not start what no row would), and the
// helpers the batch already answers inside bash.
var GUARD_PROBE = /^(\\s*(?:![ \\t]+)?)(omarchy-[\\w.-]+(?:[ \\t]+[\\w.+=:,\\/-]+)*)(?=\\s*(?:$|&&|\\|\\|))/
var GUARD_PROBE_SKIP = /^omarchy-(pkg|cmd)-(present|missing)$/
var GUARD_PROBE_STATUS = /\\$(\\?|_(?!\\w)|\\{[?_]\\})|PIPESTATUS/

function guardProbeHead(expression) {
  var head = GUARD_PROBE.exec(expression)
  if (!head || GUARD_PROBE_SKIP.test(head[2].split(/[ \\t]/)[0]) || GUARD_PROBE_STATUS.test(expression)) return null
  return { lead: head[1], command: head[2].replace(/[ \\t]+/g, " "), end: head[0].length }
}

function guardProbes(expressions) {
  var order = []
  var uses = Object.create(null)

  for (var i = 0; i < expressions.length; i++) {
    var head = guardProbeHead(expressions[i])
    if (!head) continue
    if (!uses[head.command]) order.push(head.command)
    uses[head.command] = (uses[head.command] || 0) + 1
  }
  return order.filter(function(command) { return uses[command] > 1 })
}

function guardProbeSlot(index) {
  return '[[ \${__omarchy_probe_' + index + '-} == 0 ]]'
}

function substituteGuardProbes(expression, probes) {
  var head = probes && probes.length > 0 ? guardProbeHead(expression) : null
  var index = head ? probes.indexOf(head.command) : -1
  return index < 0 ? expression : head.lead + guardProbeSlot(index) + expression.slice(head.end)
}

function guardLine(id, tag, expression, probes) {
  return "if { " + substituteGuardProbes(substituteGuardReaders(expression), probes) + "; } >/dev/null 2>&1; then echo "
`)

replace(`function guardScript(items) {
  var lines = []
  var ids = Object.keys(items || {})

  for (var i = 0; i < ids.length; i++) {
    var entry = items[ids[i]]
    if (!entry) continue
    if (entry.when) lines.push(guardLine(ids[i], "w", entry.when))
    if (entry.checked) lines.push(guardLine(ids[i], "c", entry.checked))
    if (entry.disabled) lines.push(guardLine(ids[i], "d", entry.disabled))
  }
  if (lines.length === 0) return ""
`, `function guardScript(items) {
  var guards = []
  var ids = Object.keys(items || {})

  for (var i = 0; i < ids.length; i++) {
    var entry = items[ids[i]]
    if (!entry) continue
    if (entry.when) guards.push([ids[i], "w", entry.when])
    if (entry.checked) guards.push([ids[i], "c", entry.checked])
    if (entry.disabled) guards.push([ids[i], "d", entry.disabled])
  }
  if (guards.length === 0) return ""

  var probes = guardProbes(guards.map(function(guard) { return substituteGuardReaders(guard[2]) }))
  var lines = guards.map(function(guard) { return guardLine(guard[0], guard[1], guard[2], probes) })
`)

replace(`  var script = guardPrelude(lines.join("")) + "__omarchy_groups=()\\n"
`, `  var script = guardPrelude(lines.join(""), probes) + "__omarchy_groups=()\\n"
`)

fs.writeFileSync(file, text)
JS
