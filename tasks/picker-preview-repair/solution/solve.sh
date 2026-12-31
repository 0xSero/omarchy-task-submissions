#!/bin/bash
set -eu
cd /app
python - <<'PY'
from pathlib import Path

path = Path("picker.py")
text = path.read_text()
start = text.index("def choose")
end = text.index('if __name__')
path.write_text(text[:start] + '''def choose(catalog, lazy):
    rows = catalog.read()
    if rows is None or len(rows) != len(catalog.entries):
        rows = catalog.build()
        catalog.publish(rows)

    for image, thumb in rows:
        if lazy:
            ok = os.path.isfile(thumb) and subprocess.run(
                ["djpeg", "-outfile", "/dev/null", thumb], stderr=subprocess.DEVNULL
            ).returncode == 0
            yield image, thumb if ok else image
        elif subprocess.run(["bash", "/app/thumbnail.sh", image, thumb]).returncode == 0:
            yield image, thumb


''' + text[end:])
PY
cat >thumbnail.sh <<'SH'
#!/bin/bash
set -eu
source_file=$1
target=$2

usable() {
    [[ -s $1 ]] && djpeg -outfile /dev/null "$1" 2>/dev/null
}

usable "$target" && exit 0
exec 9>>"$target.lock"
flock 9
usable "$target" && exit 0
stage=$(mktemp --suffix=.jpg "$target.XXXXXXXX")
trap 'rm -f -- "$stage"' EXIT
render-preview "$source_file" "$stage" 9>&- >/dev/null
usable "$stage" || exit 1
mv -f -- "$stage" "$target"
SH
