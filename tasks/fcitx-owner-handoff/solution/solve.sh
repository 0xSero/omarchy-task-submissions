#!/bin/bash
set -eu
cd /app
cat > bin/profile-path <<'PROFILE_PATH'
#!/bin/bash
# Adapter for the snapshot captured from the Fcitx bus owner.
set -eu
home=$HOME
fcitx=${FCITX_CONFIG_HOME:-}
xdg=${XDG_CONFIG_HOME:-}
if [[ $1 == owner ]]; then
    # A readable owner snapshot replaces both login overrides, even when empty.
    fcitx=
    xdg=
    while IFS= read -r -d '' field; do
        case $field in
            HOME=*) home=${field#*=}; home=${home:-$HOME} ;;
            FCITX_CONFIG_HOME=*) fcitx=${field#*=} ;;
            XDG_CONFIG_HOME=*) xdg=${field#*=} ;;
        esac
    done
fi
base=${fcitx:-${xdg:-$home/.config}/fcitx5}
[[ $base == /* ]] || base=$home/$base
printf '%s/profile\n' "$base"
PROFILE_PATH

cat > shell/OwnerLane.js <<'OWNER_LANE'
function createIndicator(io) {
    let closed = false
    let path = null
    let generation = 0
    let resolving = false
    let reading = false
    let pendingRead = false

    function drain() {
        if (closed || reading || !pendingRead) return
        pendingRead = false
        reading = true
        const file = path
        const started = generation
        io.read(file, function (text) {
            reading = false
            if (closed) return
            if (started === generation) io.show(file, Profile.singleKeyboard(text))
            drain()
        })
    }

    function lookup() {
        resolving = true
        const started = generation
        io.resolve(function (next) {
            resolving = false
            if (closed) return
            // File notices are ignored during lookup. Only an owner change can
            // have advanced this generation, no matter how many signals arrived.
            if (started !== generation) return lookup()
            path = next
            if (path === null) return io.show(null, null)
            pendingRead = true
            drain()
        })
    }

    function refresh() {
        if (closed) return
        generation++
        path = null
        pendingRead = false
        if (!resolving) lookup()
    }

    function changed(file) {
        if (closed || path === null || file !== path) return
        generation++
        pendingRead = true
        drain()
    }

    function close() {
        closed = true
        pendingRead = false
    }

    return { refresh, changed, close }
}
OWNER_LANE
