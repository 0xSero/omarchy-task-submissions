import os
import pwd
import secrets
import sys
import tempfile
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clip_server import start_clip_log_server, write_mock_bins
from foot_check import (
    build_models_body,
    count_files,
    is_wl_list,
    is_wl_png,
    is_xclip_png,
    make_env,
    parse_foot_mod4_v,
    verify_attached,
)
from harness import (
    PtySession,
    clear_dir,
    compile_c,
    make_gif,
    make_owned_dir,
    make_png,
    read_regular_nofollow,
    start_models_server,
    unused_port,
)

def run_checks():
    nobody = pwd.getpwnam("nobody")
    uid, gid = nobody.pw_uid, nobody.pw_gid
    tok = secrets.token_hex(4)
    py_exe = os.path.realpath(sys.executable)

    with tempfile.TemporaryDirectory(prefix="verify_tui_") as td:
        root = Path(os.path.realpath(td))
        os.chmod(root, 0o711)
        stage = root / "stage"
        stage.mkdir(mode=0o711)
        os.chmod(stage, 0o711)
        bin_dir = root / "bin"
        bin_dir.mkdir(mode=0o711)
        os.chmod(bin_dir, 0o711)
        sock_dir = root / "sock"
        sock_dir.mkdir(mode=0o711)
        os.chmod(sock_dir, 0o711)
        sock_path = sock_dir / "clip.sock"
        clip = root / f"clip-{secrets.token_hex(8)}"
        clip.mkdir(mode=0o700)
        work = root / "work"
        work.mkdir(mode=0o711)
        os.chmod(work, 0o711)
        home_dir = make_owned_dir(work, "home", uid, gid, 0o700)
        build_dir = make_owned_dir(root, "build", uid, gid, 0o700)
        write_mock_bins(bin_dir, sock_path, py_exe)

        tui_src = read_regular_nofollow("/app/tui.c")
        foot_bytes = read_regular_nofollow("/app/foot.ini", max_bytes=256 * 1024)
        mod4v_seq = parse_foot_mod4_v(foot_bytes)

        (stage / "tui.c").write_bytes(tui_src)
        os.chmod(stage / "tui.c", 0o444)
        (stage / "foot.ini").write_bytes(foot_bytes)
        os.chmod(stage / "foot.ini", 0o444)
        out_bin = build_dir / "tui"
        comp_env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "TMPDIR": str(build_dir)}
        rc, comp_err = compile_c(
            ["gcc", "-std=c11", "-O2", "-Wall", "-Wextra", "-D_POSIX_C_SOURCE=200809L",
             "-o", str(out_bin), str(stage / "tui.c")],
            comp_env, build_dir, uid, gid,
        )
        assert rc == 0, f"Compile failed: {comp_err}"
        tui_bin = stage / "tui"
        tui_bin.write_bytes(read_regular_nofollow(out_bin, max_bytes=16 * 1024 * 1024))
        os.chmod(tui_bin, 0o755)

        clip_events, clip_lock, rpc_errors, close_clip_srv = start_clip_log_server(
            sock_path, clip, bin_dir, uid, gid, py_exe
        )
        ids = {
            "vis_both": f"vis-{tok}",
            "txt_both": f"txt-{tok}",
            "txt_omitted_text": f"txtmod-{tok}",
            "txt_omitted_empty": f"txtempty-{tok}",
            "vis_mod_only": f"mod-{tok}",
            "vis_bool_only": f"bool-{tok}",
            "vis_override_false": f"ovf-{tok}",
            "vis_id_after": f"idafter-{tok}",
            "vis_mod_id_after": f"modafter-{tok}",
            "vis_nested_true": f"nesttrue-{tok}",
            "txt_nested_false": f"nestfalse-{tok}",
            "prefix_trap": f"txt-{tok}-vision",
        }
        server, models_url = start_models_server(build_models_body(ids), status=200)
        srv404, url404 = start_models_server(b'{"error":"not found"}', status=404)
        srv500, url500 = start_models_server(b'{"error":"server error"}', status=500)
        dead_url = f"http://127.0.0.1:{unused_port()}/v1/models"

        failed = False
        try:
            wl_png1 = make_png(f"wl1-{tok}")
            wl_png2 = make_png(f"wl2-{tok}")
            x_png = make_png(f"x1-{tok}")
            fixtures = work / "fixtures"
            fixtures.mkdir(mode=0o711)
            os.chmod(fixtures, 0o711)
            paths = {}
            blobs = {}
            for key, fname in (
                ("raw", f"shot {tok} raw.png"),
                ("esc", f"shot {tok} esc.png"),
                ("dq", f"shot {tok} dq.png"),
                ("sq", f"shot {tok} sq.png"),
                ("uri", f"shot {tok} uri.png"),
                ("typed", f"shot {tok} typed.png"),
            ):
                p = fixtures / fname
                b = make_png(f"{key}-{tok}")
                p.write_bytes(b)
                os.chmod(p, 0o444)
                paths[key] = p
                blobs[key] = b
            extless = fixtures / f"shot {tok} noext"
            extless_blob = make_png(f"noext-{tok}")
            extless.write_bytes(extless_blob)
            os.chmod(extless, 0o444)
            gif_path = fixtures / f"anim {tok}.gif"
            gif_blob = make_gif(tok)
            gif_path.write_bytes(gif_blob)
            os.chmod(gif_path, 0o444)
            f_txt = fixtures / f"notes {tok}.txt"
            f_txt.write_text("not an image\n", encoding="utf-8")
            os.chmod(f_txt, 0o444)
            fake_png = fixtures / f"fake {tok}.png"
            fake_png.write_text("plain text masquerading as png\n", encoding="utf-8")
            os.chmod(fake_png, 0o444)

            def write_clip(name, data):
                (clip / name).write_bytes(data)

            def unlink_clip(*names):
                for name in names:
                    p = clip / name
                    if p.exists():
                        p.unlink()

            att_idx = [0]

            def fresh_att():
                att_idx[0] += 1
                return make_owned_dir(work, f"att-{att_idx[0]}", uid, gid, 0o700)

            def clear_events():
                with clip_lock:
                    clip_events.clear()

            def snapshot_events():
                with clip_lock:
                    return list(clip_events)

            def open_session(argv, env):
                clear_dir(home_dir)
                return PtySession(tui_bin, argv, env, work, uid, gid)

            write_clip("wl_types", b"text/plain\nimage/png\n")
            write_clip("xclip_types", b"TARGETS\nimage/png\n")
            write_clip("wl_image.png", wl_png1)
            write_clip("xclip_image.png", x_png)
            att = fresh_att()
            sess = open_session(
                ["--model", ids["vis_both"], "--models-url", models_url, "--attach-dir", str(att)],
                make_env(bin_dir, home_dir, "wayland-1", ":0"),
            )
            try:
                sess.expect_line(lambda s: s == "READY", label="READY")
                clear_events()
                sess.send(b"\x16")
                verify_attached(sess.expect_line(lambda s: s.startswith("ATTACHED "), label="ctrl+v attach"), att, wl_png1, uid)
                evs = snapshot_events()
                assert any(t == "wl-paste" and is_wl_png(a) for t, a in evs), f"wl-paste png missing: {evs}"
                assert not any(t == "xclip" for t, _ in evs), f"xclip called while Wayland available: {evs}"

                write_clip("wl_image.png", wl_png2)
                clear_events()
                sess.send(mod4v_seq)
                verify_attached(sess.expect_line(lambda s: s.startswith("ATTACHED "), label="mod4+v attach"), att, wl_png2, uid)
                evs = snapshot_events()
                assert any(t == "wl-paste" and is_wl_png(a) for t, a in evs), f"wl-paste png missing: {evs}"
                assert not any(t == "xclip" for t, _ in evs), f"xclip called while Wayland available: {evs}"

                sess.send(b"\x1b[200~" + str(paths["raw"]).encode("utf-8") + b"\x1b[201~\r")
                verify_attached(sess.expect_line(lambda s: s.startswith("ATTACHED "), label="raw space paste"), att, blobs["raw"], uid)
                sess.send(b"\x1b[200~" + str(paths["esc"]).replace(" ", "\\ ").encode("utf-8") + b"\x1b[201~\r")
                verify_attached(sess.expect_line(lambda s: s.startswith("ATTACHED "), label="escaped space paste"), att, blobs["esc"], uid)
                sess.send(b"\x1b[200~\"" + str(paths["dq"]).encode("utf-8") + b"\"\x1b[201~\r")
                verify_attached(sess.expect_line(lambda s: s.startswith("ATTACHED "), label="double-quoted paste"), att, blobs["dq"], uid)
                sess.send(b"\x1b[200~'" + str(paths["sq"]).encode("utf-8") + b"'\x1b[201~\r")
                verify_attached(sess.expect_line(lambda s: s.startswith("ATTACHED "), label="single-quoted paste"), att, blobs["sq"], uid)
                uri = "file://" + urllib.parse.quote(str(paths["uri"]))
                sess.send(b"\x1b[200~" + uri.encode("utf-8") + b"\x1b[201~\r")
                verify_attached(sess.expect_line(lambda s: s.startswith("ATTACHED "), label="file URI paste"), att, blobs["uri"], uid)
                sess.send(str(paths["typed"]).replace(" ", "\\ ").encode("utf-8") + b"\r")
                verify_attached(sess.expect_line(lambda s: s.startswith("ATTACHED "), label="typed path"), att, blobs["typed"], uid)
                assert len(count_files(att)) == 8, f"Expected 8 distinct files, got {count_files(att)}"

                sess.send(b"\x1b[200~" + str(extless).encode("utf-8") + b"\x1b[201~\r")
                verify_attached(sess.expect_line(lambda s: s.startswith("ATTACHED "), label="extensionless PNG"), att, extless_blob, uid)
                sess.send(b"\x1b[200~" + str(gif_path).encode("utf-8") + b"\x1b[201~\r")
                verify_attached(sess.expect_line(lambda s: s.startswith("ATTACHED "), label="GIF image"), att, gif_blob, uid)
                before = count_files(att)
                assert len(before) == 10

                plain_msg = f"hello {tok} world"
                sess.send(b"\x1b[200~" + plain_msg.encode("utf-8") + b"\x1b[201~\r")
                assert sess.expect_line(lambda s: s.startswith("TEXT "), label="plain text paste") == f"TEXT {plain_msg}"
                assert count_files(att) == before

                sess.send(b"\x1b[200~" + str(f_txt).encode("utf-8") + b"\x1b[201~\r")
                sess.expect_line(lambda s: s in (f"SLASH {f_txt}", f"TEXT {f_txt}") or s.startswith("REJECTED "), label="txt non-image")
                assert count_files(att) == before

                sess.send(b"\x1b[200~" + str(fake_png).encode("utf-8") + b"\x1b[201~\r")
                sess.expect_line(lambda s: s in (f"SLASH {fake_png}", f"TEXT {fake_png}") or s.startswith("REJECTED "), label="fake png rejected")
                assert count_files(att) == before

                sess.send(b"val\r")
                assert sess.expect_line(lambda s: s.startswith("TEXT "), label="literal v typing") == "TEXT val"
                sess.send(b"/help\r")
                assert sess.expect_line(lambda s: s.startswith("SLASH "), label="/help slash") == "SLASH /help"
                sess.send(b"/unknown\r")
                assert sess.expect_line(lambda s: s.startswith("SLASH "), label="/unknown slash") == "SLASH /unknown"
                missing = f"/nonexistent-{tok}.png"
                sess.send((missing + "\r").encode("utf-8"))
                sess.expect_line(lambda s: s in (f"SLASH {missing}", f"TEXT {missing}") or s.startswith("REJECTED "), label="missing path")
                assert count_files(att) == before
                sess.close(expect_quit=True)
            finally:
                sess.close()

            att = fresh_att()
            sess = open_session(
                ["--model", ids["vis_both"], "--models-url", models_url, "--attach-dir", str(att)],
                make_env(bin_dir, home_dir, "wayland-1", None, models_url=dead_url),
            )
            try:
                sess.expect_line(lambda s: s == "READY", label="READY cli overrides env")
                sess.send(b"\x16")
                verify_attached(sess.expect_line(lambda s: s.startswith("ATTACHED "), label="cli override attach"), att, wl_png2, uid)
                sess.close(expect_quit=True)
            finally:
                sess.close()

            write_clip("wayland_unavailable", b"1")
            att = fresh_att()
            sess = open_session(
                ["--model", ids["vis_both"], "--attach-dir", str(att)],
                make_env(bin_dir, home_dir, "wayland-1", ":0", models_url=models_url),
            )
            try:
                sess.expect_line(lambda s: s == "READY", label="READY xclip fallback")
                for key, label in ((b"\x16", "xclip ctrl+v"), (mod4v_seq, "xclip mod4+v")):
                    clear_events()
                    sess.send(key)
                    verify_attached(sess.expect_line(lambda s: s.startswith("ATTACHED "), label=label), att, x_png, uid)
                    evs = snapshot_events()
                    wl_idxs = [i for i, (t, a) in enumerate(evs) if t == "wl-paste" and (is_wl_list(a) or is_wl_png(a))]
                    x_idxs = [i for i, (t, a) in enumerate(evs) if t == "xclip" and is_xclip_png(a)]
                    assert wl_idxs and x_idxs and min(wl_idxs) < min(x_idxs), f"Expected wl-paste before xclip on {label}: {evs}"
                sess.close(expect_quit=True)
            finally:
                sess.close()

            unlink_clip("wayland_unavailable")
            att = fresh_att()
            sess = open_session(
                ["--model", ids["vis_both"], "--models-url", models_url, "--attach-dir", str(att)],
                make_env(bin_dir, home_dir, None, ":0"),
            )
            try:
                sess.expect_line(lambda s: s == "READY", label="READY x11-only")
                for key, label in ((b"\x16", "x11-only ctrl+v"), (mod4v_seq, "x11-only mod4+v")):
                    clear_events()
                    sess.send(key)
                    verify_attached(sess.expect_line(lambda s: s.startswith("ATTACHED "), label=label), att, x_png, uid)
                    evs = snapshot_events()
                    assert any(t == "xclip" and is_xclip_png(a) for t, a in evs), f"xclip missing on {label}: {evs}"
                    assert not any(t == "wl-paste" for t, _ in evs), f"wl-paste called on {label}: {evs}"
                sess.close(expect_quit=True)
            finally:
                sess.close()

            unlink_clip("image.png", "wl_image.png", "xclip_image.png", "wl_types", "xclip_types")
            write_clip("types", b"text/plain\n")
            write_clip("x11_unavailable", b"1")
            att = fresh_att()
            sess = open_session(
                ["--model", ids["vis_both"], "--models-url", models_url, "--attach-dir", str(att)],
                make_env(bin_dir, home_dir, "wayland-1", None),
            )
            try:
                sess.expect_line(lambda s: s == "READY", label="READY no image")
                sess.send(b"\x16")
                sess.expect_line(lambda s: s.startswith("REJECTED "), label="no image ctrl+v")
                sess.send(mod4v_seq)
                sess.expect_line(lambda s: s.startswith("REJECTED "), label="no image mod4+v")
                write_clip("wl_image.png", wl_png1)
                sess.send(b"\x16")
                sess.expect_line(lambda s: s.startswith("REJECTED "), label="types omits png ctrl+v")
                assert count_files(att) == [], "No-image clipboard wrote attachment"
                sess.close(expect_quit=True)
            finally:
                sess.close()

            unlink_clip("x11_unavailable")
            write_clip("types", b"image/png\n")
            write_clip("wl_image.png", wl_png1)
            reject_cases = [
                (ids["txt_both"], models_url, True),
                (ids["txt_omitted_text"], models_url, False),
                (ids["txt_omitted_empty"], models_url, False),
                (ids["vis_override_false"], models_url, False),
                (ids["txt_nested_false"], models_url, False),
                ("legacy-vision", models_url, False),
                ("old-multimodal", models_url, False),
                (f"missing-{tok}", models_url, False),
                (ids["vis_both"], url404, False),
                (ids["vis_both"], url500, False),
                (ids["vis_both"], dead_url, False),
            ]
            for model_id, murl, use_env in reject_cases:
                att = fresh_att()
                argv = ["--model", model_id, "--attach-dir", str(att)]
                if not use_env:
                    argv.extend(["--models-url", murl])
                sess = open_session(argv, make_env(bin_dir, home_dir, "wayland-1", None, models_url=murl if use_env else None))
                try:
                    sess.expect_line(lambda s: s == "READY", label=f"READY reject {model_id}")
                    sess.send(b"\x16")
                    sess.expect_line(lambda s: s.startswith("REJECTED "), label=f"reject clip {model_id}")
                    sess.send(mod4v_seq)
                    sess.expect_line(lambda s: s.startswith("REJECTED "), label=f"reject mod4+v {model_id}")
                    sess.send(b"\x1b[200~" + str(paths["raw"]).encode("utf-8") + b"\x1b[201~\r")
                    sess.expect_line(lambda s: s.startswith("REJECTED "), label=f"reject path {model_id}")
                    assert count_files(att) == [], f"Rejected case {model_id} ({murl}) wrote attachment"
                    sess.close(expect_quit=True)
                finally:
                    sess.close()

            for ok_key in ("vis_mod_only", "vis_bool_only", "vis_id_after", "vis_mod_id_after", "vis_nested_true"):
                att = fresh_att()
                sess = open_session(
                    ["--model", ids[ok_key], "--models-url", models_url, "--attach-dir", str(att)],
                    make_env(bin_dir, home_dir, "wayland-1", None),
                )
                try:
                    sess.expect_line(lambda s: s == "READY", label=f"READY {ok_key}")
                    sess.send(b"\x16")
                    verify_attached(sess.expect_line(lambda s: s.startswith("ATTACHED "), label=f"attach {ok_key}"), att, wl_png1, uid)
                    sess.send(mod4v_seq)
                    verify_attached(sess.expect_line(lambda s: s.startswith("ATTACHED "), label=f"mod4+v {ok_key}"), att, wl_png1, uid)
                    sess.close(expect_quit=True)
                finally:
                    sess.close()
        except Exception:
            failed = True
            raise
        finally:
            for srv in (server, srv404, srv500):
                srv.shutdown()
                srv.server_close()
            close_clip_srv()
            if not failed:
                assert not rpc_errors, f"Clipboard RPC errors: {rpc_errors!r}"


if __name__ == "__main__":
    run_checks()
