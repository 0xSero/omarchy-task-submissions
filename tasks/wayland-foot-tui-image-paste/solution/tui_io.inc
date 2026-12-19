static int has_img_ext(const char *path) {
    size_t n = strlen(path);
    const char *exts[] = {".png", ".jpg", ".jpeg", ".gif", ".webp"};
    for (size_t i = 0; i < 5; i++) {
        size_t el = strlen(exts[i]);
        if (n >= el && strcasecmp(path + n - el, exts[i]) == 0) return 1;
    }
    return 0;
}
static void kill_and_reap(pid_t pid) {
    kill(pid, SIGKILL);
    while (waitpid(pid, NULL, 0) < 0 && errno == EINTR) {}
}
static int run_capture(char *const argv[], unsigned char **out_buf, size_t *out_len) {
    *out_buf = NULL; *out_len = 0;
    int fds[2];
    if (pipe(fds) != 0) return -1;
    pid_t pid = fork();
    if (pid < 0) { close(fds[0]); close(fds[1]); return -1; }
    if (pid == 0) {
        close(fds[0]);
        if (fds[1] != STDOUT_FILENO) { if (dup2(fds[1], STDOUT_FILENO) < 0) _exit(127); close(fds[1]); }
        int din = open("/dev/null", O_RDONLY);
        if (din >= 0 && din != STDIN_FILENO) { (void)dup2(din, STDIN_FILENO); close(din); }
        int derr = open("/dev/null", O_WRONLY);
        if (derr >= 0 && derr != STDERR_FILENO) { (void)dup2(derr, STDERR_FILENO); close(derr); }
        execvp(argv[0], argv); _exit(127);
    }
    close(fds[1]);
    int64_t start = now_ms();
    if (start < 0) { close(fds[0]); kill_and_reap(pid); return -1; }
    int64_t deadline = start + 5000LL;
    const size_t limit = MAX_IMG + 2;
    size_t cap = 8192, len = 0;
    unsigned char *buf = malloc(cap);
    if (!buf) { close(fds[0]); kill_and_reap(pid); return -1; }
    for (;;) {
        if (len + 1 >= cap) {
            if (cap >= limit) { free(buf); close(fds[0]); kill_and_reap(pid); return -1; }
            size_t nc = cap > limit / 2 ? limit : cap * 2;
            unsigned char *tmp = realloc(buf, nc);
            if (!tmp) { free(buf); close(fds[0]); kill_and_reap(pid); return -1; }
            buf = tmp; cap = nc;
        }
        if (wait_sock(fds[0], POLLIN, deadline) != 0) { free(buf); close(fds[0]); kill_and_reap(pid); return -1; }
        ssize_t n = read(fds[0], buf + len, cap - len - 1);
        if (n < 0 && errno == EINTR) continue;
        if (n < 0) { free(buf); close(fds[0]); kill_and_reap(pid); return -1; }
        if (n == 0) break;
        len += (size_t)n;
        if (len > MAX_IMG) { free(buf); close(fds[0]); kill_and_reap(pid); return -1; }
    }
    close(fds[0]); buf[len] = '\0';
    int st = 0;
    while (waitpid(pid, &st, 0) < 0) { if (errno != EINTR) { free(buf); return -1; } }
    if (!WIFEXITED(st) || WEXITSTATUS(st) != 0) { free(buf); return -1; }
    *out_buf = buf; *out_len = len;
    return 0;
}
static int list_has_png(const char *t, size_t len) {
    for (size_t i = 0; i < len;) {
        while (i < len && isspace((unsigned char)t[i])) i++;
        size_t s0 = i;
        while (i < len && !isspace((unsigned char)t[i])) i++;
        if (i - s0 == 9 && !memcmp(t + s0, "image/png", 9)) return 1;
    }
    return 0;
}
static int read_clipboard_image(unsigned char **out_buf, size_t *out_len) {
    *out_buf = NULL; *out_len = 0;
    const char *wl = getenv("WAYLAND_DISPLAY");
    if (wl && wl[0]) {
        unsigned char *types = NULL; size_t tlen = 0;
        char la0[] = "wl-paste", la1[] = "--list-types";
        char *la[] = {la0, la1, NULL};
        if (run_capture(la, &types, &tlen) == 0) {
            int hp = list_has_png((const char *)types, tlen); free(types);
            if (!hp) return -1;
            char ga0[] = "wl-paste", ga1[] = "--type", ga2[] = "image/png";
            char *ga[] = {ga0, ga1, ga2, NULL};
            if (run_capture(ga, out_buf, out_len) == 0 && *out_len > 0) return 0;
            free(*out_buf); *out_buf = NULL; *out_len = 0; return -1;
        }
    }
    const char *disp = getenv("DISPLAY");
    if (disp && disp[0]) {
        char xa0[] = "xclip", xa1[] = "-selection", xa2[] = "clipboard", xa3[] = "-t", xa4[] = "image/png", xa5[] = "-o";
        char *xa[] = {xa0, xa1, xa2, xa3, xa4, xa5, NULL};
        if (run_capture(xa, out_buf, out_len) == 0 && *out_len > 0) return 0;
        free(*out_buf); *out_buf = NULL; *out_len = 0;
    }
    return -1;
}
static int normalize_image_path(const char *raw, char *out, size_t cap) {
    size_t a = 0, b = strlen(raw);
    while (a < b && isspace((unsigned char)raw[a])) a++;
    while (b > a && isspace((unsigned char)raw[b - 1])) b--;
    if (b <= a) return -1;
    char quote = 0;
    if (b - a >= 2 && ((raw[a] == '"' && raw[b - 1] == '"') || (raw[a] == '\'' && raw[b - 1] == '\''))) { quote = raw[a++]; b--; }
    char un[4096]; size_t ul = 0, ui = a;
    for (; ui < b && ul + 1 < sizeof(un); ui++) {
        if (raw[ui] == '\\' && quote != '\'' && ui + 1 < b) ui++;
        un[ul++] = raw[ui];
    }
    if (ui < b) return -1;
    un[ul] = '\0';
    const char *q = un;
    if (!strncmp(q, "file://localhost/", 17) || !strncmp(q, "file://", 7)) {
        q += !strncmp(q, "file://localhost/", 17) ? 16 : 7;
        if (q[0] != '/') return -1;
        char dec[4096]; size_t dl = 0, di = 0;
        for (; q[di] && dl + 1 < sizeof(dec); di++) {
            if (q[di] == '%' && q[di + 1] && q[di + 2]) {
                int hi = hval((int)(unsigned char)q[di + 1]), lo = hval((int)(unsigned char)q[di + 2]);
                if (hi >= 0 && lo >= 0) {
                    if (!hi && !lo) return -1;
                    dec[dl++] = (char)(((unsigned int)hi << 4) | (unsigned int)lo); di += 2; continue;
                }
            }
            dec[dl++] = q[di];
        }
        if (q[di] != '\0') return -1;
        dec[dl] = '\0';
        if (dec[0] != '/' || dl >= cap) return -1;
        memcpy(out, dec, dl + 1); return 0;
    }
    size_t pl = strlen(q);
    if (q[0] != '/' || pl >= cap) return -1;
    memcpy(out, q, pl + 1); return 0;
}
static int try_attach_path(const char *raw) {
    char path[4096];
    if (normalize_image_path(raw, path, sizeof(path)) != 0) return 0;
    int fd = open(path, O_RDONLY | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0) return 0;
    struct stat st;
    if (fstat(fd, &st) != 0 || !S_ISREG(st.st_mode) || st.st_size <= 0) { close(fd); return 0; }
    if ((uint64_t)st.st_size > MAX_IMG) {
        unsigned char hdr[12]; ssize_t g = read(fd, hdr, sizeof(hdr)); close(fd);
        if ((g > 0 && has_image_magic(hdr, (size_t)g)) || has_img_ext(path)) { printf("REJECTED file_too_large\n"); fflush(stdout); return 1; }
        return 0;
    }
    size_t fsz = (size_t)st.st_size, tot = 0;
    unsigned char *buf = malloc(fsz);
    if (!buf) { close(fd); return 0; }
    while (tot < fsz) {
        ssize_t g = read(fd, buf + tot, fsz - tot);
        if (g < 0 && errno == EINTR) continue;
        if (g <= 0) break;
        tot += (size_t)g;
    }
    close(fd);
    if (tot != fsz || !has_image_magic(buf, fsz)) { free(buf); return 0; }
    attach_image_bytes(buf, fsz); free(buf); return 1;
}
static void handle_clipboard_paste(void) {
    if (!model_supports_vision(active_model)) { printf("REJECTED vision_unsupported\n"); fflush(stdout); return; }
    unsigned char *data = NULL; size_t len = 0;
    if (read_clipboard_image(&data, &len) != 0) {
