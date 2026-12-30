import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote

app = Path(os.environ.get("APP_ROOT", "/app"))
if not app.exists():
    app = Path(__file__).resolve().parents[1] / "environment"
sys.path.insert(0, str(app))
from desk import Desk, Volume
from restore import restore_selected


def make_volume(root: Path, name: str) -> Volume:
    volume_root = root / name
    trash = volume_root / ".local/share/Trash"
    (trash / "files").mkdir(parents=True)
    (trash / "info").mkdir()
    return Volume(volume_root, trash)


def put(volume: Volume, slot: str, original: Path, content: str, folder=False):
    payload = volume.payload(slot)
    if folder:
        payload.mkdir(parents=True)
        (payload / "inside.txt").write_text(content, encoding="utf-8")
    else:
        payload.write_text(content, encoding="utf-8")
    volume.note(slot).write_text(
        "[Trash Info]\nPath=" + quote(str(original), safe="/") + "\n",
        encoding="utf-8",
    )


def check_nested_parent_and_child(root: Path):
    volume = make_volume(root, "home")
    live = volume.root / "Project"
    live.mkdir(parents=True)
    (live / "keep.txt").write_text("keep", encoding="utf-8")
    parent = volume.root / "Project"
    child = parent / "child.txt"
    put(volume, "project-old", parent, "old map", folder=True)
    put(volume, "child-old", child, "old child")
    desk = Desk({"home": volume})
    selected = [("home", "child-old"), ("home", "project-old")]
    result = restore_selected(desk, selected)
    assert desk.calls[0][0] == ("home", "project-old"), desk.calls
    assert desk.calls[1][1] == volume.root / "Project (2)" / "child.txt"
    assert result[("home", "project-old")] == volume.root / "Project (2)"
    assert result[("home", "child-old")] == volume.root / "Project (2)" / "child.txt"
    assert (volume.root / "Project (2)" / "child.txt").read_text() == "old child"
    assert (volume.root / "Project" / "keep.txt").read_text() == "keep"
    assert not volume.payload("project-old").exists()
    assert not volume.note("project-old").exists()


def check_same_slot_on_two_volumes(root: Path):
    home = make_volume(root, "home")
    data = make_volume(root, "data")
    home_target = home.root / "plus+name.txt"
    data_target = data.root / "plus+name.txt"
    put(home, "same", home_target, "home")
    put(data, "same", data_target, "data")
    desk = Desk({"home": home, "data": data})
    result = restore_selected(desk, [("home", "same"), ("data", "same")])
    assert result[("home", "same")] == home_target
    assert result[("data", "same")] == data_target
    assert home_target.read_text() == "home"
    assert data_target.read_text() == "data"


def check_failure_is_isolated(root: Path):
    volume = make_volume(root, "home")
    bad = volume.root / "busy.txt"
    good = volume.root / "good.txt"
    put(volume, "bad", bad, "bad")
    put(volume, "good", good, "good")
    desk = Desk({"home": volume}, busy={("home", "bad")})
    result = restore_selected(desk, [("home", "bad"), ("home", "good")])
    assert result[("home", "bad")] is None
    assert result[("home", "good")] == good
    assert volume.payload("bad").exists() and volume.note("bad").exists()
    assert good.read_text() == "good"


with TemporaryDirectory() as temp:
    root = Path(temp)
    check_nested_parent_and_child(root / "nested")
    check_same_slot_on_two_volumes(root / "volumes")
    check_failure_is_isolated(root / "failure")
print("restore batch checks passed")
