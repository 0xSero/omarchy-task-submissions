import sys

sys.path.insert(0, "/app")
from app import MusicDropApp
from framework import FakeMpv, Runtime, Store
from queue import Queue


def new_app(paths, repeat="off"):
    player = FakeMpv()
    store = Store()
    app = MusicDropApp(paths, player=player, store=store, repeat=repeat)
    return app, player, store


def test_visible_track_advance():
    app, player, _ = new_app(["a", "b", "c"])
    app.start_track("a")
    player.queue(("end-file", "a"))
    ctx = Runtime.step(app, visible=True, now=0.6)
    assert ctx.painted is True
    assert app.current == "b", app.current
    assert app.playing is True
    assert player.loads[-1] == ("b", 0.0), player.loads
    assert player.events == [], player.events


def test_hidden_track_advance_and_multiple_events():
    app, player, _ = new_app(["a", "b", "c"])
    app.start_track("a")
    player.queue(("end-file", "a"))
    ctx = Runtime.step(app, visible=False, now=1.0)
    assert ctx.painted is False
    assert app.current == "b", app.current
    assert app.playing is True
    assert player.loads[-1] == ("b", 0.0), player.loads

    player.queue(("end-file", "b"), ("end-file", "c"))
    Runtime.step(app, visible=False, now=2.0)
    assert app.current == "c", app.current
    assert app.playing is False, "repeat=off must stop after the last track"
    assert player.events == [], player.events


def test_hidden_repeat_modes_and_pause():
    app, player, _ = new_app(["a", "b"], repeat="one")
    app.start_track("a")
    player.queue(("end-file", "a"))
    Runtime.step(app, visible=False, now=1.0)
    assert app.current == "a", "repeat=one must replay the same track"
    assert player.loads[-1] == ("a", 0.0)
    assert app.playing is True

    app_all, player_all, _ = new_app(["a", "b"], repeat="all")
    app_all.start_track("a")
    player_all.queue(("end-file", "a"))
    Runtime.step(app_all, visible=False, now=2.0)
    assert app_all.current == "b"
    player_all.queue(("end-file", "b"))
    Runtime.step(app_all, visible=False, now=2.5)
    assert app_all.current == "a", "repeat=all must wrap to the first track"
    assert player_all.loads[-1] == ("a", 0.0)

    app.playing = False
    before = app.current
    player.queue(("end-file", "a"))
    Runtime.step(app, visible=False, now=3.0)
    assert app.current == before, "paused playback must not advance"
    assert app.playing is False


def test_stale_end_file_is_ignored():
    app, player, _ = new_app(["a", "b", "c"])
    app.start_track("b")
    player.queue(("end-file", "a"))
    Runtime.step(app, visible=False, now=1.0)
    assert app.current == "b"
    assert app.playing is True
    assert player.loads[-1] == ("b", 0.0)


def test_hidden_autosave_and_visible_frame():
    app, player, store = new_app(["a", "b"])
    app.start_track("a", 12.0)
    Runtime.step(app, visible=False, now=4.9)
    assert store.saves == [], "must not save before five seconds"
    Runtime.step(app, visible=False, now=5.0)
    assert len(store.saves) == 1, "hidden logic must save progress"
    assert store.saves[0]["current"] == "a"
    assert store.saves[0]["position"] == 12.0

    ctx = Runtime.step(app, visible=True, now=5.5)
    assert ctx.painted is True
    assert len(store.saves) == 1, "visible frame must not repeat background work"

    # A visible frame still advances playback and paints.
    player.queue(("end-file", "a"))
    ctx = Runtime.step(app, visible=True, now=6.0)
    assert ctx.painted is True
    assert app.current == "b", app.current
    assert len(store.saves) == 1


def test_queue_contract_unchanged():
    q = Queue(["a", "b", "c"])
    assert q.current() == "a"
    assert q.advance_auto() == ("play", "b")
    assert q.advance_auto() == ("play", "c")
    assert q.advance_auto() == ("stop", None)
    q.repeat = "all"
    assert q.advance_auto() == ("play", "a")
    q.repeat = "one"
    assert q.advance_auto() == ("replay", "a")
    assert q.items == ["a", "b", "c"]
    assert Queue([]).advance_auto() == ("stop", None)


if __name__ == "__main__":
    test_visible_track_advance()
    test_hidden_track_advance_and_multiple_events()
    test_hidden_repeat_modes_and_pause()
    test_stale_end_file_is_ignored()
    test_hidden_autosave_and_visible_frame()
    test_queue_contract_unchanged()
    print("ok")
