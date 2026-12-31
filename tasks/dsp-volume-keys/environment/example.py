"""dbus-run-session -- python /app/example.py [--shell]"""
import subprocess
import sys

from desk import desk, pa, select


def levels():
    for output in ("alsa_output.headphones", "alsa_output.speakers"):
        print(output, pa("get-sink-volume", output).splitlines()[0], flush=True)


with desk() as effect:
    effect("Studio-B", "Studio-B_output", "alsa_output.headphones")
    effect("Studio", "Studio_output", "alsa_output.speakers")
    pa("set-sink-volume", "alsa_output.headphones", "30%")
    pa("set-sink-volume", "alsa_output.speakers", "50%")
    select("Studio")
    print(pa("list", "short", "sinks"))
    print(pa("list", "short", "sink-inputs"))
    levels()
    subprocess.run([sys.executable, "/app/keys.py", "lower"], check=True)
    levels()
    if "--shell" in sys.argv:
        print("Exit this shell to tear down the desk.", flush=True)
        subprocess.run(["bash", "--norc"], cwd="/app", check=True)
