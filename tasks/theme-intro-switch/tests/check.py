from pathlib import Path
from tempfile import TemporaryDirectory
import os
import sys

ROOT = Path(os.environ.get("APP_ROOT", "/app"))
sys.path.insert(0, str(ROOT))
import assets
import intro

def make_themes(with_clip=True):
    td = TemporaryDirectory()
    root = Path(td.name)
    for name in ("A", "B"):
        d = root/name/"backgrounds"
        (d/"intros").mkdir(parents=True)
        (d/"1-horizon.webp").write_bytes(name.encode())
        if with_clip:
            (d/"intros/1-horizon.mp4").write_bytes((name+"clip").encode())
    (root/"C/backgrounds").mkdir(parents=True)
    (root/"C/backgrounds/2-plain.webp").write_bytes(b"C")
    cur = root/"current"; cur.mkdir()
    theme = cur/"theme"; theme.symlink_to(root/"A", target_is_directory=True)
    bg = cur/"background"; bg.symlink_to("theme/backgrounds/1-horizon.webp")
    return td, root, theme, bg

def test_same_name_is_distinct():
    td, root, theme, bg = make_themes()
    try:
        c = intro.IntroCoordinator()
        a = assets.inspect_background(bg)
        ta = c.switch(a)
        theme.unlink(); theme.symlink_to(root/"B", target_is_directory=True)
        b = assets.inspect_background(bg)
        tb = c.switch(b)
        assert tb != ta, (ta, tb, c.events)
        assert c.events[0] == "start:" + a["resolved"]
        assert c.events[1] == "cancel:" + ta
        assert c.events[2] == "start:" + b["resolved"]
        assert c.playing
        assert c.finish(ta) is False
        assert c.playing
        assert c.finish(tb) is True
        assert c.events[-1] == "reveal:" + b["resolved"]
    finally: td.cleanup()

def test_late_callback_after_a_b_a():
    td, root, theme, bg = make_themes()
    try:
        c = intro.IntroCoordinator()
        a1 = assets.inspect_background(bg); t1 = c.switch(a1)
        theme.unlink(); theme.symlink_to(root/"B", target_is_directory=True)
        b = assets.inspect_background(bg); t2 = c.switch(b)
        theme.unlink(); theme.symlink_to(root/"A", target_is_directory=True)
        a2 = assets.inspect_background(bg); t3 = c.switch(a2)
        assert len({t1,t2,t3}) == 3
        assert c.finish(t1) is False and c.finish(t2) is False
        assert c.playing
        assert c.finish(t3) is True
        assert c.events.count("reveal:" + a2["resolved"]) == 1
    finally: td.cleanup()

def test_duplicate_and_still():
    td, root, theme, bg = make_themes(with_clip=False)
    try:
        c = intro.IntroCoordinator()
        a = assets.inspect_background(bg)
        t1 = c.switch(a)
        t2 = c.switch(a)
        assert t1 == t2 and c.events == ["start:"+a["resolved"], "reveal:"+a["resolved"]]
        theme.unlink(); theme.symlink_to(root/"C", target_is_directory=True)
        bg.unlink(); bg.symlink_to("theme/backgrounds/2-plain.webp")
        p = assets.inspect_background(bg)
        t3 = c.switch(p, animate=True)
        assert not c.playing and c.events[-1] == "reveal:"+p["resolved"]
        assert c.finish(t3) is False
    finally: td.cleanup()

def test_duplicate_cancel_retry():
    td, root, theme, bg = make_themes()
    try:
        c = intro.IntroCoordinator()
        a = assets.inspect_background(bg)
        token = c.switch(a)
        assert isinstance(token, str) and c.playing
        assert c.switch(assets.inspect_background(bg)) == token
        assert c.events == ["start:" + a["resolved"]]
        assert c.cancel(token) is True and not c.playing
        assert c.cancel(token) is False and c.finish(token) is False
        assert c.events[-1] == "cancel:" + token
        retry = c.switch(a)
        assert retry != token and c.playing
        assert c.cancel(token) is False and c.finish(token) is False
        assert c.playing and c.finish(retry) is True
        assert c.switch(a) == retry and not c.playing
        assert c.finish(retry) is False and c.cancel(retry) is False
        assert c.events == [
            "start:" + a["resolved"], "cancel:" + token,
            "start:" + a["resolved"], "reveal:" + a["resolved"],
        ]
    finally:
        td.cleanup()


def test_interruption_matrix():
    # Different paths and switch orders, including no animation and no clip.
    for first, second in (("A", "B"), ("B", "A")):
        for mode in ("playing", "disabled", "missing"):
            td, root, theme, bg = make_themes()
            try:
                c = intro.IntroCoordinator()
                for name in (first, second):
                    folder = root / name / "backgrounds"
                    (folder / "sky line.webp").write_bytes(b"sky")
                    if name == first or mode != "missing":
                        (folder / "intros/sky line.mp4").write_bytes(b"clip")
                bg.unlink()
                bg.symlink_to("theme/backgrounds/sky line.webp")
                theme.unlink()
                theme.symlink_to(root / first, target_is_directory=True)
                a = assets.inspect_background(bg)
                ta = c.switch(a)
                assert c.playing
                theme.unlink()
                theme.symlink_to(root / second, target_is_directory=True)
                b = assets.inspect_background(bg)
                pa, pb = (str(root / n / "backgrounds/sky line.webp")
                          for n in (first, second))
                assert (a["resolved"], b["resolved"]) == (pa, pb)
                tb = c.switch(b, animate=mode != "disabled")
                assert ta != tb
                assert c.cancel(ta) is False and c.finish(ta) is False
                assert c.playing == (mode == "playing")
                assert c.finish(tb) is (mode == "playing")
                assert not c.playing and c.finish(tb) is False
                assert c.events == ["start:" + pa, "cancel:" + ta,
                                    "start:" + pb, "reveal:" + pb]
            finally:
                td.cleanup()


def main():
    test_same_name_is_distinct()
    test_late_callback_after_a_b_a()
    test_duplicate_and_still()
    test_duplicate_cancel_retry()
    test_interruption_matrix()
    print("all theme-intro checks passed")
if __name__ == "__main__":
    main()

