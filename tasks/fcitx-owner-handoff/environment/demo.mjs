import { execFileSync } from "node:child_process"
import { createIndicator } from "./shell/host.mjs"

const home = "/home/demo"
const login = { HOME: home, FCITX_CONFIG_HOME: "work" }
const files = new Map([
    [home + "/work/profile", "us"],
    [home + "/.config/fcitx5/profile", "jp"]
])
let owner = ["HOME=" + home, "FCITX_CONFIG_HOME=work"]
const pending = []
const indicator = createIndicator({
    resolve(done) {
        const path = execFileSync("bash", ["bin/profile-path", "owner"], {
            env: { PATH: process.env.PATH, ...login },
            input: owner.join("\0") + "\0",
            encoding: "utf8"
        }).replace(/\n$/, "")
        console.log("lookup captured", path)
        pending.push(() => done(path))
    },
    read(path, done) {
        const key = files.get(path)
        done(key ? "[Groups/0]\n[Groups/0/Items/0]\nName=keyboard-" + key : null)
    },
    show(path, method) { console.log("badge", method, "from", path) }
})

indicator.refresh()
console.log("Fcitx restarts without the work override")
owner = ["HOME=" + home]
indicator.refresh()
indicator.refresh()
while (pending.length) pending.shift()()
indicator.close()
