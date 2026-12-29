import { readFileSync } from "node:fs"
import { runInNewContext } from "node:vm"

// Quickshell injects JS namespaces. Keep the exercise independent of QML and D-Bus.
function script(file, name, globals = {}) {
    const source = readFileSync(new URL(file, import.meta.url), "utf8")
    return runInNewContext(source + "\n;" + name, globals, { filename: file })
}

const Profile = Object.freeze({ singleKeyboard: script("Profile.js", "singleKeyboard") })
export const createIndicator = script("OwnerLane.js", "createIndicator", { Profile })
