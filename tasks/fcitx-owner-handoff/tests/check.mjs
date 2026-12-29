import assert from "node:assert/strict"
import { execFileSync } from "node:child_process"
import { createIndicator } from "/app/shell/host.mjs"

const login = { HOME: "/home/login", FCITX_CONFIG_HOME: "desk", XDG_CONFIG_HOME: "/x" }
function profile(mode, fields, directory, env = login) {
    const stdout = execFileSync("bash", ["/app/bin/profile-path", mode], {
        input: fields.map(entry => entry + "\0").join(""),
        env: { PATH: process.env.PATH, ...env }, encoding: "utf8", timeout: 3000
    })
    const path = directory + "/profile"
    assert.equal(stdout, path + "\n", JSON.stringify({ mode, fields, env, stdout }))
    return path
}

function snapshots() {
    const paths = [
        profile("session", ["HOME=/ignore"], "/home/login/desk"),
        profile("owner", [], "/home/login/.config/fcitx5"),
        profile("owner", ["HOME=/srv/seat 2"], "/srv/seat 2/.config/fcitx5"),
        profile("owner", ["HOME=", "XDG_CONFIG_HOME=/cfg"], "/cfg/fcitx5"),
        profile("owner", ["XDG_CONFIG_HOME=键 盘=a\\b", "HOME=/srv/另一个"], "/srv/另一个/键 盘=a\\b/fcitx5"),
        profile("owner", ["XDG_CONFIG_HOME=/unused", "FCITX_CONFIG_HOME=fc=2", "HOME=/seat"], "/seat/fc=2"),
        profile("owner", ["FCITX_CONFIG_HOME=/mnt/$HOME *", "USER=test"], "/mnt/$HOME *"),
        profile("owner", ["HOME=", "FCITX_CONFIG_HOME=", "XDG_CONFIG_HOME="], "/home/login/.config/fcitx5"),
        profile("owner", ["XDG_CONFIG_HOME=/shared", "FCITX_CONFIG_HOME="], "/shared/fcitx5"),
        profile("session", ["FCITX_CONFIG_HOME=/ignore"], "/u/seat/fcitx5",
            { HOME: "/u", FCITX_CONFIG_HOME: "", XDG_CONFIG_HOME: "seat" }),
        profile("session", [], "/home/user/.config/fcitx5", { HOME: "/home/user" })
    ]
    return paths
}

const keyboard = method => "[Groups/0]\nName=Group\n[Groups/0/Items/0]\nName=" + method
const us = keyboard("keyboard-us")
const de = keyboard("keyboard-de")
const lookup = ["resolve"]
const read = path => ["read", path]
const show = (path, method) => ["show", path, method]

// Drive completions by hand. Inspect the entire call trace between input
// events, including transient badge updates and work that starts too early.
function seat() {
    const calls = []
    let owner, file
    const ui = createIndicator({
        resolve(done) {
            assert.equal(owner, undefined, "overlapping lookups")
            owner = done
            calls.push(lookup)
        },
        read(path, done) {
            assert.equal(file, undefined, "overlapping reads")
            file = done
            calls.push(read(path))
        },
        show(path, method) { calls.push(show(path, method)) }
    })
    const check = expected => assert.deepEqual(calls.splice(0), expected)
    check([])
    return {
        restart(...expected) { ui.refresh(); check(expected) },
        change(path, ...expected) { ui.changed(path); check(expected) },
        close() { ui.close(); check([]) },
        resolved(path, ...expected) {
            const done = owner
            owner = undefined
            done(path)
            check(expected)
        },
        loaded(text, ...expected) {
            const done = file
            file = undefined
            done(text)
            check(expected)
        }
    }
}

function replay(first, next) {
    const s = seat()
    s.restart(lookup)
    s.restart()
    s.restart()
    s.resolved(first, lookup)
    s.resolved(next, read(next))
    s.loaded(de, show(next, "keyboard-de"))
    s.close()
}

function recovery(p, q) {
    const s = seat()
    s.change(p)
    s.restart(lookup)
    s.resolved(null, show(null, null))
    s.change(p)
    s.restart(lookup)
    s.resolved(p, read(p))
    s.loaded(null, show(p, null))
    for (const [text, method] of [
        [us, "keyboard-us"], [keyboard("pinyin"), null],
        [keyboard("keyboard-jp"), "keyboard-jp"], ["", null],
        [us + "\n[Groups/0/Items/1]\nName=pinyin", null],
        [us + "\n[Groups/1]\nName=Other", null],
        [de + "\n[Groups/0/Items/1]\nName=keyboard-de", "keyboard-de"]
    ]) {
        s.change(q)
        s.change(p, read(p))
        s.loaded(text, show(p, method))
    }
    s.restart(lookup)
    s.change(p)
    s.resolved(p, read(p))
    s.loaded(de, show(p, "keyboard-de"))
    s.restart(lookup)
    s.resolved(null, show(null, null))
    s.change(p)
    s.close()
}

function disconnect(p, q) {
    const s = seat()
    s.restart(lookup)
    s.resolved(p, read(p))
    s.change(p)
    s.restart(lookup)
    s.restart()
    s.close()
    s.resolved(q)
    s.loaded(us)
    s.change(p)
    s.change(q)
    s.restart()
    s.close()
}

// Permute distinct paths, restarts at the same path, the two possible
// completion orders, and bursts on either side of a second owner change.
function handoff(a, b, c, count, fileFirst) {
    const s = seat()
    s.restart(lookup)
    s.resolved(a, read(a))
    for (let i = 0; i < count; ++i) s.change(a)
    s.restart(lookup)
    s.change(a)
    for (let i = 0; i < count; ++i) s.restart()
    if (count) {
        s.resolved(null, lookup)
        s.restart()
        s.resolved(a, lookup)
    }
    if (fileFirst) s.loaded(us)
    s.resolved(b, ...(fileFirst ? [read(b)] : []))
    if (a !== b) s.change(a)
    for (let i = 0; i < count; ++i) s.change(b)
    s.restart(lookup)
    // A pending read of b must not leak into the new owner's turn.
    if (count % 2) s.loaded(null)
    if (!c) s.resolved(null, show(null, null))
    else if (count % 2) s.resolved(c, read(c))
    else s.resolved(c)
    if (count % 2 === 0) s.loaded(de, ...(c ? [read(c)] : []))
    if (c) {
        if (b !== c) s.change(b)
        for (let i = 0; i < count; ++i) s.change(c)
        if (count) s.loaded(us, read(c))
        s.loaded(de, show(c, "keyboard-de"))
    } else {
        s.change(a)
        s.change(b)
    }
    s.close()
}

function cached(p, q) {
    let path = p
    const calls = []
    const s = createIndicator({
        resolve(done) { calls.push(lookup); done(path) },
        read(file, done) { calls.push(read(file)); done(file === p ? de : null) },
        show(file, method) { calls.push(show(file, method)) }
    })
    s.refresh()
    path = q
    s.refresh()
    s.changed(p)
    s.changed(q)
    s.close()
    s.refresh()
    assert.deepEqual(calls, [
        lookup, read(p), show(p, "keyboard-de"),
        lookup, read(q), show(q, null), read(q), show(q, null)
    ])
}

const p = "/home/a/.config/fcitx5/profile"
const q = "/mnt/input seat/profile"
replay(p, q)
recovery(p, q)
disconnect(p, q)
cached(p, q)

const paths = snapshots()
replay(paths[0], paths[1])
let runs = 0
for (const [i, a] of paths.entries()) {
    const other = paths[(i + 1) % paths.length]
    for (const b of [a, other]) {
        for (const c of new Set([null, a, b, paths[(i + 2) % paths.length]])) {
            for (const burst of [0, 1, 2, 5]) {
                for (const fileFirst of [false, true]) {
                    try {
                        handoff(a, b, c, burst, fileFirst)
                    } catch (error) {
                        console.error("handoff", { a, b, c, burst, fileFirst })
                        throw error
                    }
                    runs++
                }
            }
        }
    }
}
console.log("OK:", paths.length, "snapshots,", runs, "handoffs, recovery, shutdown and cached I/O")
