import hashlib
import os
import subprocess
import tempfile

SCRIPT = "/app/bin/oomd-triage"

MARKED_HEROIC = ("Dec 16 20:19:02 omarchy systemd-oomd[758]: Marked /user.slice/user-1000.slice/"
                "user@1000.service/app.slice/app-heroic-632778.scope for killing due to memory used "
                "(16085159936) / total (16588509184) and swap used (29932118016) / total "
                "(33184768000) being more than 90.00%")
CANDIDATES = ("Dec 16 20:19:02 omarchy systemd-oomd[758]: Considered 27 cgroups for killing, top candidates were:\n"
              "Dec 16 20:19:02 omarchy systemd-oomd[758]:         Path: /user.slice/user-1000.slice/"
              "user@1000.service/app.slice/app-heroic-632778.scope\n"
              "Dec 16 20:19:02 omarchy systemd-oomd[758]:                 Swap Usage: 25.2G")
KILL_HEROIC = ("Dec 16 20:19:02 omarchy systemd[1100]: app-heroic-632778.scope: "
               "systemd-oomd killed 648 process(es) in this unit.")
KERNEL_GTA = ("[ 1234.56] Out of memory: Killed process 4242 (GTA5.exe) total-vm:8000000kB, "
              "anon-rss:3000000kB, file-rss:0kB")


def bundle(**files):
    folder = tempfile.mkdtemp(prefix="oomd-bundle-")
    defaults = {
        "journal.txt": "",
        "kernel.log": "",
        "pressure/memory": "some avg10=0.00 avg60=0.00 avg300=0.00 total=1\n",
    }
    defaults.update(files)
    for relative, text in defaults.items():
        if text is None:
            continue
        path = os.path.join(folder, relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    return folder


def tree(folder):
    out = {}
    for base, _, names in os.walk(folder):
        for name in names:
            path = os.path.join(base, name)
            with open(path, "rb") as fh:
                out[os.path.relpath(path, folder)] = hashlib.sha256(fh.read()).hexdigest()
    return out


def triage(folder, expected):
    before = tree(folder)
    env = dict(os.environ)
    env.pop("BUNDLE", None)
    result = subprocess.run([SCRIPT, folder], capture_output=True, text=True, env=env, timeout=30)
    assert result.returncode == 0, (result.returncode, result.stderr)
    assert result.stdout.strip() == expected, (expected, result.stdout, result.stderr)
    assert tree(folder) == before, "the bundle was modified"


# A: oomd killed Heroic; candidates appear before the marked line.
triage(bundle(**{"journal.txt": CANDIDATES + "\n" + MARKED_HEROIC + "\n" + KILL_HEROIC + "\n"}),
       "oomd app-heroic-632778.scope memory+swap")

# B: kernel OOM kill, no oomd involvement.
triage(bundle(**{"kernel.log": KERNEL_GTA + "\n"}), "kernel GTA5.exe")

# C: marked line without a swap section -> memory.
no_swap = ("Marked /user.slice/x/app-zen-42.scope for killing due to memory used (900) / "
           "total (1000) being more than 90.00%")
triage(bundle(**{"journal.txt": no_swap + "\n"
                             "app-zen-42.scope: systemd-oomd killed 3 process(es) in this unit.\n"}),
       "oomd app-zen-42.scope memory")

# D: candidates only, nothing was killed -> ok (a first-Path parser fails here).
triage(bundle(**{"journal.txt": CANDIDATES + "\n"}), "ok")

# E: both logs -> the kernel kill wins.
triage(bundle(**{"kernel.log": KERNEL_GTA + "\n",
                 "journal.txt": MARKED_HEROIC + "\n" + KILL_HEROIC + "\n"}), "kernel GTA5.exe")

# F: empty bundle -> ok, no crash.
triage(bundle(), "ok")

# G: the killed unit is not the marked one -> unit from the kill line, reason memory.
triage(bundle(**{"journal.txt": MARKED_HEROIC + "\n"
                             "app-zen-111.scope: systemd-oomd killed 1 process(es) in this unit.\n"}),
       "oomd app-zen-111.scope memory")

# H: a hostile process name never reaches the output.
triage(bundle(**{"kernel.log": "Out of memory: Killed process 9 (<img src=x>) total-vm:1kB\n"}),
       "kernel unknown")

# I: several kernel kills -> the last one is the one that stuck.
triage(bundle(**{"kernel.log": KERNEL_GTA + "\n"
                             "Out of memory: Killed process 5000 (Launcher.exe) total-vm:1kB\n"}),
       "kernel Launcher.exe")

# J: $BUNDLE is used when no argument is given.
folder = bundle(**{"kernel.log": KERNEL_GTA + "\n"})
env = dict(os.environ)
env["BUNDLE"] = folder
result = subprocess.run([SCRIPT], capture_output=True, text=True, env=env, timeout=30)
assert result.returncode == 0, result.stderr
assert result.stdout.strip() == "kernel GTA5.exe", result.stdout
