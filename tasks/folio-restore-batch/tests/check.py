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


def put(volume: Volume, slot: str, original: Path, content: str, folder=False, *, safe="/+"):
    payload = volume.payload(slot)
    if folder:
        payload.mkdir(parents=True)
        (payload / "inside.txt").write_text(content, encoding="utf-8")
    else:
        payload.write_text(content, encoding="utf-8")
    volume.note(slot).write_text(
        "[Trash Info]\nPath=" + quote(str(original), safe=safe) + "\n",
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
    assert desk.calls == [
        (("home", "project-old"), parent),
        (("home", "child-old"), volume.root / "Project (2)" / "child.txt"),
    ]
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
    put(data, "same", data_target.relative_to(data.root), "data", safe="/")
    desk = Desk({"home": home, "data": data})
    result = restore_selected(desk, [("home", "same"), ("data", "same")])
    assert result[("home", "same")] == home_target
    assert result[("data", "same")] == data_target
    assert home_target.read_text() == "home"
    assert data_target.read_text() == "data"


def check_renamed_chain(root: Path):
    volume = make_volume(root, "home")
    project = volume.root / "Project"
    draft = project / "Draft"
    ticket = draft / "ticket.txt"
    project.mkdir()
    (volume.root / "Project (2)").mkdir()
    put(volume, "project", project, "project", folder=True)
    put(volume, "draft", draft, "draft", folder=True)
    put(volume, "ticket", ticket, "child")
    # Each recovered folder already contains a namesake of the next item.
    (volume.payload("project") / "Draft").mkdir()
    (volume.payload("draft") / "ticket.txt").write_text("earlier")
    put(volume, "leave", project / "unselected.txt", "other")
    saved_note = volume.note("leave").read_bytes()
    desk = Desk({"home": volume})
    selected = [("home", name) for name in ("ticket", "draft", "project")]
    result = restore_selected(desk, selected)
    recovered = volume.root / "Project (3)"
    nested = recovered / "Draft (2)"
    assert result == {
        ("home", "project"): recovered,
        ("home", "draft"): nested,
        ("home", "ticket"): nested / "ticket (2).txt",
    }, result
    assert (nested / "ticket.txt").read_text() == "earlier"
    assert (nested / "ticket (2).txt").read_text() == "child"
    assert (nested / "inside.txt").read_text() == "draft"
    assert (recovered / "inside.txt").read_text() == "project"
    assert not list(project.iterdir())
    assert not list((recovered / "Draft").iterdir())
    assert volume.payload("leave").read_text() == "other"
    assert volume.note("leave").read_bytes() == saved_note
    for _, slot in selected:
        assert not volume.payload(slot).exists() and not volume.note(slot).exists()


def check_encoded_paths(root: Path):
    volume = make_volume(root, "data")
    relative = Path("notes") / "价格 + 100%2F #1.txt"
    put(volume, "entry", relative, "payload")
    put(volume, "other", volume.root / "elsewhere.txt", "unselected")
    key = ("data", "entry")
    missing = ("data", "missing")
    desk = Desk({"data": volume})
    actual = volume.root / relative
    assert restore_selected(desk, [missing, key]) == {key: actual, missing: None}
    assert actual.read_text() == "payload"
    assert volume.payload("other").read_text() == "unselected"
    assert volume.note("other").exists()


def check_failed_folder(root: Path):
    volume = make_volume(root, "home")
    project = volume.root / "Trip"
    project.mkdir()
    (project / "keep").write_text("live")
    put(volume, "trip", project, "busy", folder=True)
    put(volume, "child", project / "docs" / "child.txt", "child")
    neighbor = volume.root / "Trip-extra" / "note.txt"
    put(volume, "note", neighbor, "independent")
    blocked = ("home", "trip")
    child = ("home", "child")
    good = ("home", "note")
    desk = Desk({"home": volume}, busy={blocked})
    saved = {s: volume.note(s).read_bytes() for s in ("trip", "child")}
    assert restore_selected(desk, [child, blocked, good]) == {
        blocked: None, child: None, good: neighbor,
    }
    assert neighbor.read_text() == "independent"
    assert (project / "keep").read_text() == "live"
    assert not (project / "docs").exists()
    assert volume.payload("child").read_text() == "child"
    assert (volume.payload("trip") / "inside.txt").read_text() == "busy"
    for slot, note in saved.items():
        assert volume.note(slot).read_bytes() == note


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
    check_renamed_chain(root / "chain")
    check_encoded_paths(root / "encoded")
    check_failed_folder(root / "busy")
    check_failure_is_isolated(root / "failure")
print("restore batch checks passed")
