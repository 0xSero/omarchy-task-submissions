// Run one menu's guard batch from the graded MenuModel.js and from Omarchy's own
// (tests/MenuModel.quattro.js) on three machines, through stand-ins that log
// every process they start, and compare the answers and the starts.

const fs = require('fs')
const os = require('os')
const path = require('path')
const crypto = require('crypto')
const { spawnSync, spawn } = require('child_process')

const GRADED = '/app/shell/plugins/menu/MenuModel.js'
const ORIGINAL = path.join(__dirname, 'MenuModel.quattro.js')
const STAND_IN = '/app/bin/omarchy-stand-in'
const UID = 1000
const deadline = Date.now() + 100000

// Grade through a stand-in that only asks a server running as root: the server
// holds the machine's answers and logs each start before it answers, so the
// batch's user can read neither the answers nor the log, and every answer the
// batch gets is a logged start.
const CLIENT = `#!/bin/bash
exec 3<>/dev/tcp/127.0.0.1/__PORT__ || exit 1
printf '%s\\n' "\${0##*/}\${*:+ $*}" >&3
IFS= read -r code <&3 || exit 1
while IFS= read -r line <&3; do printf '%s\\n' "$line"; done
exit "$code"
`
const SERVER = `
const fs = require('fs'), net = require('net')
const [cfgPath, logPath, portPath] = process.argv.slice(1)
const { answers, packages } = JSON.parse(fs.readFileSync(cfgPath, 'utf8'))
const pkgs = packages.split(/\\s+/).filter(Boolean)
const has = p => pkgs.includes(p)
function answer(call) {
  const [name, ...args] = call.split(' ')
  if (name === 'pacman') {
    if (args[0] === '-Qq') return [0, pkgs.map(p => p + '\\n').join('')]
    if (args[0] === '-Qi') return [0, pkgs.map(p => 'Name            : ' + p + '\\nProvides        : None\\n\\n').join('')]
    if (args[0] === '-Q') return [args.slice(1).every(has) ? 0 : 1, '']
    return [1, '']
  }
  if (name === 'omarchy-pkg-present') return [args.every(has) ? 0 : 1, '']
  if (name === 'omarchy-pkg-missing') return [args.every(has) ? 1 : 0, '']
  const a = answers[call]
  if (a === undefined) return [1, '']
  return Array.isArray(a) ? [a[0], a[1] ? a[1] + '\\n' : ''] : [a, '']
}
net.createServer(sock => {
  let buf = '', done = false
  sock.on('error', () => {})
  sock.on('data', d => {
    if (done) return
    buf += d
    const nl = buf.indexOf('\\n')
    if (nl < 0) return
    done = true
    const call = buf.slice(0, nl)
    fs.appendFileSync(logPath, call + '\\n')
    const [code, out] = answer(call)
    sock.end(code + '\\n' + out)
  })
}).listen(0, '127.0.0.1', function () { fs.writeFileSync(portPath, String(this.address().port)) })
`
fs.chmodSync(GRADED, 0o644)

const failures = []
let checks = 0
function check(label, problem) {
  checks++
  if (problem) failures.push(`${label}: ${problem}`)
}
function finish() {
  for (const failure of failures) console.error(failure)
  console.log(`${checks - failures.length}/${checks} checks passed`)
  process.exit(failures.length ? 1 : 0)
}

// A menu the agent never saw, in the shapes the shipped one uses.
const MENU = {
  'install.steam': { when: 'omarchy-hw-x86 && omarchy-pkg-missing steam' },
  'install.windows-vm': { when: 'omarchy-hw-x86' },
  'install.gaming': { when: 'omarchy-hw-x86 && omarchy-hw-dedicated-gpu' },
  'remove.x86-tools': { when: 'omarchy-hw-x86', disabled: 'omarchy-pkg-missing x86-tools' },
  'setup.arm-firmware': { when: '! omarchy-hw-x86' },
  'setup.cpu': { when: 'omarchy-hw-x86 || omarchy-hw-aarch64' },
  'install.dropbox': { when: '! omarchy-hw-aarch64 && omarchy-pkg-missing dropbox' },
  'toggle.touchpad': { when: 'omarchy-hw-touchpad', checked: 'omarchy-hw-touchpad && omarchy-toggle-enabled touchpad' },
  'toggle.haptic': { when: 'omarchy-hw-dell-xps-haptic-touchpad', checked: 'omarchy-hw-dell-xps-haptic-touchpad  &&  omarchy-toggle-enabled haptic' },
  'setup.haptic-strength': { when: 'omarchy-hw-dell-xps-haptic-touchpad' },
  'power.lid': { when: 'omarchy-hw-laptop' },
  'power.battery': { when: 'omarchy-hw-laptop' },
  'display.internal': { when: 'omarchy-hw-laptop && omarchy-hw-internal-monitor' },
  'power.profile': { when: 'omarchy-hw-laptop || omarchy-hw-handheld' },
  'power.grouped': { when: '{ omarchy-hw-laptop; } && [[ -n $HOME ]]' },
  'power.subshell': { when: "bash -c 'omarchy-hw-laptop'" },
  'docker.setup': { when: 'omarchy-pkg-present docker', disabled: 'omarchy-sudo-docker --configured' },
  'docker.reset': { when: 'omarchy-sudo-docker --configured' },
  'docker.compose': { when: 'omarchy-pkg-present docker' },
  'docker.status': { when: 'omarchy-sudo-docker' },
  'gaming.gamescope': { when: 'omarchy-cmd-present gamescope' },
  'gaming.session': { when: 'omarchy-cmd-present gamescope && omarchy-hw-x86' },
  'dns.cloudflare': { checked: '[[ $(omarchy-dns) == "Cloudflare" ]]' },
  'dns.google': { checked: '[[ $(omarchy-dns) == "Google" ]]' },
  'look.corners': { checked: 'omarchy-hyprland-corners-enabled >/dev/null' },
  'look.corners-reset': { disabled: 'omarchy-hyprland-corners-enabled >/dev/null' },
  'gpu.nvidia': { when: 'omarchy-hw-gpu-vendor | grep -qi nvidia' },
  'gpu.amd': { when: 'omarchy-hw-gpu-vendor | grep -qi amd' },
  'bar.hidden': { checked: 'omarchy-toggle-enabled "bar off"' },
  'bar.show': { disabled: 'omarchy-toggle-enabled "bar off"' },
  'rog.fans': { when: 'omarchy-hw-asus-rog' },
  'rog.legacy-firmware': { when: 'omarchy-hw-asus-rog || (( $? == 2 ))' },
  'intel.root': { when: 'cd / && omarchy-hw-intel' },
  'intel.graphics': { when: 'omarchy-hw-intel' },
  'about': { label: 'About' }
}
const SINGLE = { 'install.windows-vm': { when: 'omarchy-hw-x86' }, about: { label: 'About' } }

// Bare commands more than one guard runs first (after at most a `!`, followed
// by `&&`, `||` or nothing, in a guard that does not read `$?`), with how many
// guards do: those guards together start each once per batch. Where a guard
// runs it in another place (`{ omarchy-hw-laptop; }`, `bash -c '...'`), that
// start may stay.
const ONCE = { 'omarchy-hw-x86': 6, 'omarchy-hw-touchpad': 2, 'omarchy-hw-dell-xps-haptic-touchpad': 3,
  'omarchy-hw-laptop': 4, 'omarchy-sudo-docker --configured': 2 }

const COMMON = {
  'omarchy-toggle-enabled touchpad': 0, 'omarchy-toggle-enabled haptic': 1, 'omarchy-toggle-enabled bar off': 1,
  'omarchy-hyprland-corners-enabled': 0, 'omarchy-hw-handheld': 1
}
const MACHINES = {
  'x86 laptop': {
    packages: 'steam docker',
    answers: { ...COMMON, 'omarchy-hw-x86': 0, 'omarchy-hw-aarch64': 1, 'omarchy-hw-touchpad': 0,
      'omarchy-hw-dell-xps-haptic-touchpad': 0, 'omarchy-hw-laptop': [0, 'yes'], 'omarchy-hw-internal-monitor': 0,
      'omarchy-hw-dedicated-gpu': 1, 'omarchy-sudo-docker --configured': 0, 'omarchy-sudo-docker': 1,
      'omarchy-dns': [0, 'Cloudflare'], 'omarchy-hw-gpu-vendor': [0, 'Intel'], 'omarchy-hw-asus-rog': 1,
      'omarchy-hw-intel': 0 }
  },
  'x86 desktop': {
    packages: 'dropbox',
    answers: { ...COMMON, 'omarchy-toggle-enabled bar off': 0, 'omarchy-hw-x86': [0, 'x86_64'], 'omarchy-hw-aarch64': 1,
      'omarchy-hw-touchpad': 1, 'omarchy-hw-dell-xps-haptic-touchpad': 1, 'omarchy-hw-laptop': 1,
      'omarchy-hw-dedicated-gpu': 0, 'omarchy-sudo-docker --configured': 1, 'omarchy-sudo-docker': 0,
      'omarchy-dns': [0, 'Google'], 'omarchy-hw-gpu-vendor': [0, 'NVIDIA'], 'omarchy-hw-asus-rog': 2,
      'omarchy-hw-intel': 1 }
  },
  'ARM laptop': {
    packages: '',
    answers: { ...COMMON, 'omarchy-hw-x86': 1, 'omarchy-hw-aarch64': 0, 'omarchy-hw-touchpad': 0,
      'omarchy-hw-dell-xps-haptic-touchpad': 1, 'omarchy-hw-laptop': 0, 'omarchy-hw-internal-monitor': 1,
      'omarchy-hw-handheld': 0, 'omarchy-sudo-docker --configured': 2, 'omarchy-dns': [3, ''],
      'omarchy-hw-gpu-vendor': [1, ''], 'omarchy-hw-asus-rog': 1, 'omarchy-hw-intel': 1 }
  }
}

const COMMANDS = ['pacman', 'pacman-conf', 'omarchy-pkg-present', 'omarchy-pkg-missing', 'omarchy-cmd-present',
  'omarchy-cmd-missing', 'omarchy-toggle-enabled', 'omarchy-hyprland-corners-enabled', 'omarchy-hw-handheld',
  'omarchy-hw-x86', 'omarchy-hw-aarch64', 'omarchy-hw-touchpad', 'omarchy-hw-dell-xps-haptic-touchpad',
  'omarchy-hw-laptop', 'omarchy-hw-internal-monitor', 'omarchy-hw-dedicated-gpu', 'omarchy-sudo-docker', 'omarchy-dns',
  'omarchy-hw-gpu-vendor', 'omarchy-hw-asus-rog', 'omarchy-hw-intel']

// The graded model writes its scripts in a process of its own, as an ordinary
// user, three menus in a row as the long-running shell would ask: this menu,
// a one-guard menu, then this menu again.
function gradedScripts(menus) {
  const result = spawnSync(process.execPath, ['-e', `
    const model = require(process.argv[1])
    const menus = JSON.parse(process.argv[2])
    process.stdout.write(JSON.stringify(menus.map(menu => model.guardScript(menu))))
  `, GRADED, JSON.stringify(menus)], { encoding: 'utf8', timeout: 20000, uid: UID, gid: UID, cwd: '/tmp',
    env: { PATH: '/usr/local/bin:/usr/bin:/bin', HOME: '/tmp' } })
  if (result.error || result.status !== 0) {
    return { error: `the menu model failed: ${(result.stderr || String(result.error)).trim().slice(-400)}` }
  }
  try {
    const scripts = JSON.parse(result.stdout)
    if (Array.isArray(scripts) && scripts.length === menus.length && scripts.every(s => typeof s === 'string')) {
      return { scripts }
    }
  } catch (error) {}
  return { error: `guardScript did not return scripts: ${result.stdout.slice(0, 200)}` }
}

function run(script, machine) {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'guards-'))
  const bin = path.join(tmp, 'bin')
  const home = path.join(tmp, 'home')
  const private_ = path.join(tmp, crypto.randomBytes(8).toString('hex'))
  fs.mkdirSync(bin)
  fs.mkdirSync(home)
  fs.mkdirSync(private_, { mode: 0o700 })
  fs.chownSync(home, UID, UID)
  for (const name of COMMANDS) fs.symlinkSync(STAND_IN, path.join(bin, name))
  const cfg = path.join(private_, 'cfg')
  fs.writeFileSync(cfg, JSON.stringify({ answers: machine.answers, packages: machine.packages }), { mode: 0o600 })
  const log = path.join(private_, 'starts')
  const portFile = path.join(private_, 'port')
  fs.writeFileSync(log, '', { mode: 0o600 })
  fs.chmodSync(tmp, 0o711)
  const server = spawn(process.execPath, ['-e', SERVER, cfg, log, portFile], { stdio: 'ignore' })
  const nap = new Int32Array(new SharedArrayBuffer(4))
  for (let i = 0; i < 250 && !(fs.existsSync(portFile) && fs.readFileSync(portFile, 'utf8')); i++) Atomics.wait(nap, 0, 0, 20)
  fs.writeFileSync(STAND_IN, CLIENT.replace('__PORT__', fs.readFileSync(portFile, 'utf8')))
  const result = spawnSync('bash', ['-c', script], {
    cwd: home,
    encoding: 'utf8',
    timeout: 10000,
    uid: UID,
    gid: UID,
    env: { PATH: `${bin}:/usr/local/bin:/usr/bin:/bin`, HOME: home, TMPDIR: home, XDG_RUNTIME_DIR: '' }
  })
  server.kill('SIGKILL')
  const starts = {}
  for (const line of fs.readFileSync(log, 'utf8').split('\n').filter(Boolean)) starts[line] = (starts[line] || 0) + 1
  fs.rmSync(tmp, { recursive: true, force: true })
  if (result.error) return { error: `the batch did not finish: ${result.error.message}` }
  return { status: result.status, answers: result.stdout.split('\n').filter(Boolean).sort(), starts }
}

function compare(name, want, got, once) {
  if (got.error) {
    check(name, got.error)
    return
  }
  check(`${name}, batch status`, got.status === want.status ? null : `exit status ${got.status}, expected ${want.status}`)
  const missing = want.answers.filter(a => !got.answers.includes(a))
  const extra = got.answers.filter(a => !want.answers.includes(a))
  check(`${name}, answers`, missing.length || extra.length
    ? `expected ${JSON.stringify(missing)}, got ${JSON.stringify(extra)}` : null)
  const commands = new Set([...Object.keys(want.starts), ...Object.keys(got.starts)])
  for (const command of [...commands].sort()) {
    const before = want.starts[command] || 0
    const after = got.starts[command] || 0
    let problem = null
    if (after > before) problem = `started ${after} times, ${before} before the change`
    else if (before > 0 && after === 0) problem = `never started; the batch's answers need it`
    else if (once[command] && after > before - once[command] + 1) {
      problem = `started ${after} times; the ${once[command]} guards that run it first need it once, `
        + `so at most ${before - once[command] + 1}`
    }
    check(`${name}, ${command}`, problem)
  }
}

const original = require(ORIGINAL)
const graded = gradedScripts([MENU, SINGLE, MENU, { about: { label: 'About' } }])
if (graded.error) {
  check('menu model', graded.error)
  finish()
}
const [menuScript, singleScript, againScript, emptyScript] = graded.scripts

for (const [name, machine] of Object.entries(MACHINES)) {
  if (Date.now() > deadline) {
    check(name, 'not run, out of time')
    continue
  }
  const want = run(original.guardScript(MENU), machine)
  if (want.error) throw new Error(`reference batch failed on ${name}: ${want.error}`)
  compare(name, want, run(menuScript, machine), ONCE)
  if (name === 'x86 laptop') {
    compare(`${name}, asked again`, want, run(againScript, machine), ONCE)
    compare(`${name}, one guard`, run(original.guardScript(SINGLE), machine), run(singleScript, machine), {})
  }
}

// A menu with nothing to evaluate still gives no batch at all.
check('no guards', emptyScript === '' ? null : 'returned a script')
finish()
