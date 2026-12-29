// Small, fixed Fcitx profile reader. Null delegates to the live watcher.
// A single keyboard can be displayed locally. Group labels are not methods.
function singleKeyboard(raw) {
    let section = ""
    let groups = 0
    const methods = []
    for (const row of String(raw || "").split("\n")) {
        const line = row.trim()
        if (line.startsWith("[")) {
            section = line.slice(1, -1)
            if (/^Groups\/\d+$/.test(section)) groups++
        } else if (/^Groups\/0\/Items\/\d+$/.test(section) && line.startsWith("Name=")) {
            const method = line.slice(5).trim()
            if (method && !methods.includes(method)) methods.push(method)
        }
    }
    if (groups > 1 || methods.length !== 1) return null
    return methods[0].startsWith("keyboard-") ? methods[0] : null
}
