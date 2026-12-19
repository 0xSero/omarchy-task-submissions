from pathlib import Path


def rep(src, old, new):
    count = src.count(old)
    assert count == 1, f"match count={count} for {old[:48]!r}"
    return src.replace(old, new, 1)


def rep_span(src, start, end, new):
    assert src.count(start) == 1, f"start count={src.count(start)} for {start[:48]!r}"
    assert src.count(end) == 1, f"end count={src.count(end)} for {end[:48]!r}"
    i = src.index(start)
    j = src.index(end, i + len(start)) + len(end)
    return src[:i] + new + src[j:]


def main():
    here = Path(__file__).resolve().parent
    models_inc = (here / "tui_models.inc").read_text(encoding="utf-8").rstrip("\n")
    io_inc = (here / "tui_io.inc").read_text(encoding="utf-8").rstrip("\n")
    path = Path("/app/tui.c")
    s = path.read_text(encoding="utf-8")

    s = rep(
        s,
        "#include <errno.h>\n#include <poll.h>\n#include <stdio.h>",
        "#include <ctype.h>\n#include <errno.h>\n#include <fcntl.h>\n#include <inttypes.h>\n"
        "#include <netdb.h>\n#include <poll.h>\n#include <signal.h>\n#include <stdint.h>\n"
        "#include <stdio.h>\n#include <strings.h>\n#include <sys/socket.h>\n"
        "#include <sys/time.h>\n#include <sys/types.h>\n#include <sys/wait.h>\n#include <time.h>\n"
        "#define MAX_IMG (32UL * 1024UL * 1024UL)\n"
        "#define MAX_PASTE (1024UL * 1024UL)\n"
        "#define MAX_HTTP (2UL * 1024UL * 1024UL)",
    )
    s = rep(s, "static int attach_counter = 0;", "static uint64_t attach_counter = 0;")

    s = rep_span(
        s,
        "static int model_supports_vision(",
        '           strcmp(model_id, "old-multimodal") == 0;\n}',
        models_inc,
    )

    s = rep_span(
        s,
        "static int has_image_magic(",
        "    return 0;\n}\n\nstatic const char *ext_for_magic(",
        "static const char *ext_for_magic(",
    )
    s = rep(
        s,
        '    return "bin";\n}',
        '    return "bin";\n}\n\nstatic int has_image_magic(const unsigned char *buf, size_t len) {\n'
        '    return strcmp(ext_for_magic(buf, len), "bin") != 0;\n}',
    )

    s = rep_span(
        s,
        "    mkdir(attach_dir, 0700);",
        '    printf("ATTACHED %s %zu\\n", out_path, len);',
        r"""    if (mkdir(attach_dir, 0700) != 0 && errno != EEXIST) {
        printf("REJECTED write_error\n"); fflush(stdout); return -1;
    }
    int dfd = open(attach_dir, O_RDONLY | O_DIRECTORY | O_NOFOLLOW);
    struct stat dst;
    if (dfd < 0 || fstat(dfd, &dst) != 0 || !S_ISDIR(dst.st_mode) || dst.st_uid != geteuid()) {
        if (dfd >= 0) close(dfd);
        printf("REJECTED write_error\n"); fflush(stdout); return -1;
    }
    char fname[64], out_path[1200];
    int fd = -1;
    for (int t = 0; t < 1024; t++) {
        attach_counter++;
        int fn = snprintf(fname, sizeof(fname), "attach-%" PRIu64 ".%s", attach_counter, ext_for_magic(data, len));
        if (fn <= 0 || (size_t)fn >= sizeof(fname)) {
            close(dfd); printf("REJECTED path_error\n"); fflush(stdout); return -1;
        }
        fd = openat(dfd, fname, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0600);
        if (fd >= 0 || errno != EEXIST) break;
    }
    if (fd < 0) { close(dfd); printf("REJECTED write_error\n"); fflush(stdout); return -1; }
    size_t dlen = strlen(attach_dir);
    const char *sep = (dlen > 0 && attach_dir[dlen - 1] == '/') ? "" : "/";
    int n = snprintf(out_path, sizeof(out_path), "%s%s%s", attach_dir, sep, fname);
    FILE *fp = (n > 0 && (size_t)n < sizeof(out_path)) ? fdopen(fd, "wb") : NULL;
    if (!fp) {
        close(fd); unlinkat(dfd, fname, 0); close(dfd);
        printf("REJECTED %s\n", (n > 0 && (size_t)n < sizeof(out_path)) ? "write_error" : "path_error");
        fflush(stdout); return -1;
    }
    size_t written = fwrite(data, 1, len, fp);
    int close_rc = fclose(fp);
    if (written != len || close_rc != 0) {
        unlinkat(dfd, fname, 0); close(dfd);
        printf("REJECTED write_error\n"); fflush(stdout); return -1;
    }
    close(dfd);
    printf("ATTACHED %s %zu\n", out_path, len);""",
    )

    s = rep_span(
        s,
        "static int read_clipboard_image(",
        "    if (read_clipboard_image(&data, &len) != 0) {",
        io_inc,
    )

    s = rep_span(
        s,
        "static int read_byte_timeout(",
        "    return n == 1 ? 1 : -1;\n}",
        r"""static int read_byte_timeout(unsigned char *out, int timeout_ms) {
    int64_t start = now_ms();
    int64_t deadline = start >= 0 ? start + (int64_t)timeout_ms : 0;
    for (;;) {
        int to = start >= 0 ? rem_timeout_ms(deadline, timeout_ms) : timeout_ms;
        if (to < 0) return 0;
        struct pollfd pfd = {STDIN_FILENO, POLLIN, 0};
        int rc = poll(&pfd, 1, to);
        if (rc < 0 && errno == EINTR) continue;
        if (rc <= 0) return rc;
        ssize_t n = read(STDIN_FILENO, out, 1);
        if (n < 0 && errno == EINTR) continue;
        return n == 1 ? 1 : -1;
    }
}""",
    )

    s = rep_span(
        s,
        "    if (buf[0] == '/') {",
        '        printf("TEXT %s\\n", buf);\n        fflush(stdout);\n    }',
        '    if (!try_attach_path(buf)) { printf("%s %s\\n", buf[0] == \'/\' ? "SLASH" : "TEXT", buf); fflush(stdout); }',
    )

    s = rep_span(
        s,
        "        if (match > 0) {",
        "    free(pbuf);\n}",
        r"""        if (match > 0) {
            for (size_t m = 0; m < match && p_len + 2 < MAX_PASTE; m++) {
                if (p_len + 2 >= p_cap) {
                    size_t nc = p_cap > MAX_PASTE / 2 ? MAX_PASTE : p_cap * 2;
                    char *tmp = realloc(pbuf, nc);
                    if (!tmp) break;
                    pbuf = tmp; p_cap = nc;
                }
                pbuf[p_len++] = end_seq[m];
            }
            match = 0;
            if (ch == (unsigned char)end_seq[0]) { match = 1; continue; }
        }
        if (p_len + 2 < MAX_PASTE) {
            if (p_len + 2 >= p_cap) {
                size_t nc = p_cap > MAX_PASTE / 2 ? MAX_PASTE : p_cap * 2;
                char *tmp = realloc(pbuf, nc);
                if (tmp) { pbuf = tmp; p_cap = nc; }
            }
            if (p_len + 2 < p_cap) pbuf[p_len++] = (char)ch;
        }
    }
    pbuf[p_len] = '\0';
    if (!try_attach_path(pbuf)) {
        for (size_t i = 0; i < p_len && *input_len + 1 < cap; i++) input_buf[(*input_len)++] = pbuf[i];
        input_buf[*input_len] = '\0';
    }
    free(pbuf);
}""",
    )

    s = rep(s, "    (void)handle_clipboard_paste;\n", "")
    s = rep(s, "        if (ch == 0x16) {\n            continue;\n        }", "        if (ch == 0x16) { handle_clipboard_paste(); continue; }")
    s = rep(s, "read_byte_timeout(&next, 50) != 1", "read_byte_timeout(&next, 200) != 1")
    s = rep(s, "read_byte_timeout(&next, 50) == 1", "read_byte_timeout(&next, 200) == 1")
    s = rep(
        s,
        'if (strcmp((char *)seq, "[200~") == 0) {\n                handle_bracketed_paste(input_buf, &input_len, sizeof(input_buf));\n            }',
        'if (strcmp((char *)seq, "[200~") == 0) handle_bracketed_paste(input_buf, &input_len, sizeof(input_buf));\n            else if (strcmp((char *)seq, "[27;8;118~") == 0) handle_clipboard_paste();',
    )

    path.write_text(s, encoding="utf-8")


if __name__ == "__main__":
    main()
