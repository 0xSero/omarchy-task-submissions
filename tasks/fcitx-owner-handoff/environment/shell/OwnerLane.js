// UI-independent part of the indicator. Quickshell calls these handlers.
// The host supplies resolve(done), read(path, done) and show(path, method).
function createIndicator(io) {
    let path = null
    let resolving = false
    let reading = false
    let closed = false

    function reload() {
        if (reading || !path || closed) return
        reading = true
        io.read(path, function (text) {
            reading = false
            if (!closed) io.show(path, Profile.singleKeyboard(text))
        })
    }

    function refresh() {
        if (resolving || closed) return
        resolving = true
        io.resolve(function (next) {
            resolving = false
            if (closed || next === path) return
            path = next
            if (path) reload()
            else io.show(null, null)
        })
    }

    return {
        refresh: refresh,
        changed: function (file) { if (file === path) reload() },
        close: function () { closed = true }
    }
}
