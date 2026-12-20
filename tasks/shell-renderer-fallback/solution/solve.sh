#!/bin/bash
set -eu
cd /app
cat > launch.sh <<'BASH'
#!/bin/bash
set -eu
here=$(dirname "$0")

# Keep the shell's stdout separate from the observer's status channel.
exec 3>&1
for ((attempt = 1; attempt <= 4; attempt++)); do
  result=$(python "$here/observe.py" "$@")
  read -r status graphics <<< "$result"
  if (( status == 0 || status == -2 || status == -15 )); then
    break
  fi
  if (( graphics )); then
    if [[ ${LIBGL_ALWAYS_SOFTWARE:-} == "1" ]]; then
      break
    fi
    export LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe
  fi
done

if (( status < 0 )); then
  status=$((128 - status))
fi
exit "$status"
BASH
cat > observe.py <<'PY'
import os
import select
import subprocess
import sys
import threading

START = b"shell: starting UI generation"
FATAL = b"Failed to initialize graphics backend for OpenGL."


def journal(stream, done):
    # Wake on either output or direct child exit. Once it has exited, drain
    # already queued bytes without waiting for inherited writers to close.
    fd = stream.fileno()
    pending = b""
    limit = max(len(START), len(FATAL)) + 1
    while True:
        readable, _, _ = select.select([fd, done], [], [])
        if done in readable:
            os.set_blocking(fd, False)
        try:
            chunk = os.read(fd, 65536)
        except BlockingIOError:
            break
        if not chunk:
            break
        sys.stderr.buffer.write(chunk)
        sys.stderr.buffer.flush()
        lines = chunk.split(b"\n")
        lines[0] = pending + lines[0]
        # One extra byte keeps an oversized fragment from matching exactly.
        pending = lines.pop()[:limit]
        yield from lines
    if pending:
        yield pending


shell = subprocess.Popen(sys.argv[1:], stdout=3, stderr=subprocess.PIPE)
done, wake = os.pipe()


def reap():
    shell.wait()
    os.close(wake)


waiter = threading.Thread(target=reap)
waiter.start()
graphics = False
for line in journal(shell.stderr, done):
    if line == START:
        graphics = False
    elif line == FATAL:
        graphics = True
waiter.join()
os.close(done)
print(shell.returncode, int(graphics))
PY
