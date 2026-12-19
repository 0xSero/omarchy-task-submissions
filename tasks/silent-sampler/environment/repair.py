"""Stream readings for the Quickshell fan widget."""
import threading


def collect(spawn, stopped, emit):
    proc = spawn()

    def reader():
        for line in proc.stdout:
            if line.startswith(b"NPU "):
                emit(int(line[4:]))

    worker = threading.Thread(target=reader, daemon=True)
    worker.start()
    try:
        while worker.is_alive() and not stopped():
            worker.join(0.1)
    finally:
        proc.stdout.close()
        proc.terminate()
        proc.wait()
