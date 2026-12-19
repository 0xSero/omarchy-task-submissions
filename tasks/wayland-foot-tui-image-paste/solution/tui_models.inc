static int64_t now_ms(void) {
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) return -1;
    return (int64_t)ts.tv_sec * 1000LL + (int64_t)(ts.tv_nsec / 1000000L);
}
static int rem_timeout_ms(int64_t deadline, int max_slice) {
    int64_t cur = now_ms();
    if (cur < 0 || cur >= deadline) return -1;
    int64_t diff = deadline - cur;
    return diff > (int64_t)max_slice ? max_slice : (int)diff;
}
static void ws(const char **q) {
    while (**q == ' ' || **q == '\t' || **q == '\r' || **q == '\n') (*q)++;
}
static int hval(int c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}
static int jdel(char c) {
    return !c || c == ',' || c == '}' || c == ']' || c == ' ' || c == '\t' || c == '\r' || c == '\n';
}
static int parse_u4(const char **q, uint32_t *out) {
    uint32_t v = 0;
    for (int i = 0; i < 4; i++) {
        unsigned char c = (unsigned char)(*q)[i];
        int d = c ? hval((int)c) : -1;
        if (d < 0) return -1;
        v = (v << 4) | (uint32_t)d;
    }
    *q += 4; *out = v; return 0;
}
static void emit_utf8(uint32_t cp, char *out, size_t cap, size_t *len, int *trunc) {
    if (!out || cap == 0) return;
    char tmp[4]; size_t need = 0;
    if (cp <= 0x7FU) { tmp[0] = (char)cp; need = 1; }
    else if (cp <= 0x7FFU) { tmp[0] = (char)(0xC0U | (cp >> 6)); tmp[1] = (char)(0x80U | (cp & 0x3FU)); need = 2; }
    else if (cp <= 0xFFFFU) {
        tmp[0] = (char)(0xE0U | (cp >> 12)); tmp[1] = (char)(0x80U | ((cp >> 6) & 0x3FU));
        tmp[2] = (char)(0x80U | (cp & 0x3FU)); need = 3;
    } else {
        tmp[0] = (char)(0xF0U | (cp >> 18)); tmp[1] = (char)(0x80U | ((cp >> 12) & 0x3FU));
        tmp[2] = (char)(0x80U | ((cp >> 6) & 0x3FU)); tmp[3] = (char)(0x80U | (cp & 0x3FU)); need = 4;
    }
    if (*len + need >= cap) { *trunc = 1; return; }
    memcpy(out + *len, tmp, need); *len += need;
}
static int jstr(const char **q, char *out, size_t cap, int *trunc) {
    int is_trunc = 0;
    ws(q);
    if (**q != '"') return -1;
    (*q)++;
    size_t len = 0;
    while (**q && **q != '"') {
        unsigned char c = (unsigned char)*(*q)++;
        if (c < 0x20U) return -1;
        if (c == '\\') {
            if (!**q) return -1;
            unsigned char e = (unsigned char)*(*q)++;
            if (e == '"' || e == '\\' || e == '/') c = e;
            else if (e == 'b') c = '\b';
            else if (e == 'f') c = '\f';
            else if (e == 'n') c = '\n';
            else if (e == 'r') c = '\r';
            else if (e == 't') c = '\t';
            else if (e == 'u') {
                uint32_t cp = 0;
                if (parse_u4(q, &cp) != 0 || cp == 0U) return -1;
                if (cp >= 0xD800U && cp <= 0xDBFFU) {
                    if ((*q)[0] != '\\' || (*q)[1] != 'u') return -1;
                    *q += 2;
                    uint32_t lo = 0;
                    if (parse_u4(q, &lo) != 0 || lo < 0xDC00U || lo > 0xDFFFU) return -1;
                    cp = 0x10000U + ((cp - 0xD800U) << 10) + (lo - 0xDC00U);
                } else if (cp >= 0xDC00U && cp <= 0xDFFFU) return -1;
                emit_utf8(cp, out, cap, &len, &is_trunc);
                continue;
            } else return -1;
        }
        if (out && cap > 0) { if (len + 1 < cap) out[len++] = (char)c; else is_trunc = 1; }
    }
    if (**q != '"') return -1;
    (*q)++;
    if (out && cap > 0) out[len] = '\0';
    if (trunc) *trunc = is_trunc;
    return 0;
}
static int jnum(const char **q) {
    const char *p = *q;
    if (*p == '-') p++;
    if (*p == '0') p++;
    else if (*p >= '1' && *p <= '9') { while (*p >= '0' && *p <= '9') p++; }
    else return -1;
    if (*p == '.') { p++; if (*p < '0' || *p > '9') return -1; while (*p >= '0' && *p <= '9') p++; }
    if (*p == 'e' || *p == 'E') {
        p++; if (*p == '+' || *p == '-') p++;
        if (*p < '0' || *p > '9') return -1;
        while (*p >= '0' && *p <= '9') p++;
    }
    if (!jdel(*p)) return -1;
    *q = p; return 0;
}
static int jskip(const char **q, int depth) {
    if (depth > 64) return -1;
    ws(q);
    if (**q == '"') return jstr(q, NULL, 0, NULL);
    if (**q == '[' || **q == '{') {
        int obj = (**q == '{'); char close_c = obj ? '}' : ']';
        (*q)++; ws(q);
        if (**q == close_c) { (*q)++; return 0; }
        for (;;) {
            if (obj) {
                if (jstr(q, NULL, 0, NULL) != 0) return -1;
                ws(q); if (**q != ':') return -1; (*q)++;
            }
            if (jskip(q, depth + 1) != 0) return -1;
            ws(q);
            if (**q == ',') { (*q)++; continue; }
            if (**q == close_c) { (*q)++; return 0; }
            return -1;
        }
    }
    if (!strncmp(*q, "true", 4) && jdel((*q)[4])) { *q += 4; return 0; }
    if (!strncmp(*q, "false", 5) && jdel((*q)[5])) { *q += 5; return 0; }
    if (!strncmp(*q, "null", 4) && jdel((*q)[4])) { *q += 4; return 0; }
    return jnum(q);
}
static int jmods(const char **q, int *has_img) {
    ws(q);
    if (**q != '[') return jskip(q, 1);
    (*q)++; ws(q);
    if (**q == ']') { (*q)++; return 0; }
    for (;;) {
        ws(q);
        if (**q == '"') {
            char v[64]; int vt = 0;
            if (jstr(q, v, sizeof(v), &vt) != 0) return -1;
            if (!vt && !strcmp(v, "image")) *has_img = 1;
        } else if (jskip(q, 1) != 0) return -1;
        ws(q);
        if (**q == ',') { (*q)++; continue; }
        if (**q == ']') { (*q)++; return 0; }
        return -1;
    }
}
static int jmodel(const char **q, const char *target, int *matched, int *res) {
    *matched = 0;
    int has_id = 0, id_trunc = 0, has_vis = 0, vis_val = 0, mod_img = 0;
    char id[256] = {0};
    ws(q);
    if (**q != '{') return jskip(q, 1);
    (*q)++; ws(q);
    if (**q == '}') { (*q)++; return 0; }
    for (;;) {
        char k[128]; int kt = 0;
        if (jstr(q, k, sizeof(k), &kt) != 0) return -1;
        ws(q); if (**q != ':') return -1; (*q)++; ws(q);
        if (!kt && !strcmp(k, "id")) {
            if (jstr(q, id, sizeof(id), &id_trunc) != 0) return -1;
            has_id = 1;
        } else if (!kt && !strcmp(k, "vision")) {
            has_vis = 0; vis_val = 0;
            if (!strncmp(*q, "true", 4) && jdel((*q)[4])) { has_vis = 1; vis_val = 1; *q += 4; }
            else if (!strncmp(*q, "false", 5) && jdel((*q)[5])) { has_vis = 1; vis_val = 0; *q += 5; }
            else if (jskip(q, 1) != 0) return -1;
        } else if (!kt && !strcmp(k, "input_modalities")) {
            mod_img = 0;
            if (jmods(q, &mod_img) != 0) return -1;
        } else if (jskip(q, 1) != 0) return -1;
        ws(q);
        if (**q == ',') { (*q)++; continue; }
        if (**q == '}') {
            (*q)++;
            if (has_id && !id_trunc && target[0] != '\0' && !strcmp(id, target)) {
                *matched = 1; *res = has_vis ? vis_val : mod_img;
            }
            return 0;
        }
        return -1;
    }
}
static int parse_models_json(const char *body, const char *target) {
    int found = 0, found_res = 0;
    const char *q = body;
    ws(&q); if (*q++ != '{') return 0;
    ws(&q); if (*q == '}') return 0;
    for (;;) {
        char k[128]; int kt = 0;
        if (jstr(&q, k, sizeof(k), &kt) != 0) return 0;
        ws(&q); if (*q++ != ':') return 0; ws(&q);
        if (!kt && !strcmp(k, "data")) {
            found = 0; found_res = 0;
            if (*q == '[') {
                q++; ws(&q);
                if (*q == ']') q++;
                else for (;;) {
                    int m = 0, r = 0;
                    if (jmodel(&q, target, &m, &r) != 0) return 0;
                    if (m) { found = 1; found_res = r; }
                    ws(&q);
                    if (*q == ',') { q++; continue; }
                    if (*q == ']') { q++; break; }
                    return 0;
                }
            } else if (jskip(&q, 1) != 0) return 0;
        } else if (jskip(&q, 1) != 0) return 0;
        ws(&q);
        if (*q == '}') {
            q++; ws(&q);
            return *q == '\0' ? (found ? found_res : 0) : 0;
        }
        if (*q != ',') return 0;
        q++;
    }
}
static int valid_port(const char *p) {
    size_t n = strlen(p);
    if (n < 1 || n > 5) return 0;
    unsigned int val = 0;
    for (size_t i = 0; i < n; i++) {
        if (p[i] < '0' || p[i] > '9') return 0;
        val = val * 10U + (unsigned int)(p[i] - '0');
    }
    return val >= 1U && val <= 65535U;
}
static int parse_url(const char *url, char *host, size_t hc, char *port, size_t pc,
                     char *hh, size_t hhc, const char **path_pfx, const char **path) {
    if (strncmp(url, "http://", 7) != 0) return -1;
    for (const unsigned char *c = (const unsigned char *)url; *c; c++) {
        if (*c <= 0x20U || *c == 0x7fU || *c == '#') return -1;
    }
    const char *hs = url + 7, *sl = strpbrk(hs, "/?#");
    if (!sl) { *path_pfx = ""; *path = "/v1/models"; }
    else if (*sl == '/') { *path_pfx = ""; *path = sl; }
    else if (*sl == '?') { *path_pfx = "/"; *path = sl; }
    else return -1;
    size_t hl = sl ? (size_t)(sl - hs) : strlen(hs);
    if (!hl || hl >= hhc) return -1;
    memcpy(hh, hs, hl); hh[hl] = '\0';
    snprintf(port, pc, "80");
    if (hh[0] == '[') {
        const char *rb = strchr(hh, ']');
        size_t il = rb ? (size_t)(rb - hh - 1) : 0;
        if (!rb || !il || il >= hc) return -1;
        memcpy(host, hh + 1, il); host[il] = '\0';
        if (rb[1] == ':') { if (!valid_port(rb + 2)) return -1; snprintf(port, pc, "%s", rb + 2); }
        else if (rb[1] != '\0') return -1;
    } else {
        const char *col = strchr(hh, ':');
        if (col) {
            size_t il = (size_t)(col - hh);
            if (strchr(col + 1, ':') || !valid_port(col + 1) || !il || il >= hc) return -1;
            memcpy(host, hh, il); host[il] = '\0';
            snprintf(port, pc, "%s", col + 1);
        } else {
            if (hl >= hc) return -1;
            memcpy(host, hh, hl + 1);
        }
    }
    return 0;
}
static int wait_sock(int sock, short ev, int64_t deadline) {
    for (;;) {
        int to = rem_timeout_ms(deadline, 2000);
        if (to < 0) return -1;
        struct pollfd pfd = {sock, ev, 0};
        int rc = poll(&pfd, 1, to);
        if (rc < 0 && errno == EINTR) continue;
        return rc > 0 ? 0 : -1;
    }
}
static char *http_get_body(const char *url) {
    char host[256], port[16], hh[300];
    const char *path_pfx = "", *path = NULL;
    if (parse_url(url, host, sizeof(host), port, sizeof(port), hh, sizeof(hh), &path_pfx, &path) != 0) return NULL;
    int64_t start = now_ms();
    if (start < 0) return NULL;
    int64_t deadline = start + 5000LL;
    struct addrinfo hints = {0}, *res = NULL;
    hints.ai_family = AF_UNSPEC; hints.ai_socktype = SOCK_STREAM;
    if (getaddrinfo(host, port, &hints, &res) != 0) return NULL;
    int sock = -1;
    for (struct addrinfo *ai = res; ai; ai = ai->ai_next) {
        sock = socket(ai->ai_family, ai->ai_socktype, ai->ai_protocol);
        if (sock < 0) continue;
        struct timeval tv = {2, 0};
        setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
        setsockopt(sock, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
        if (connect(sock, ai->ai_addr, ai->ai_addrlen) == 0) break;
        close(sock); sock = -1;
    }
    freeaddrinfo(res);
    if (sock < 0) return NULL;
    char req[2048];
    int rl = snprintf(req, sizeof(req), "GET %s%s HTTP/1.0\r\nHost: %s\r\nConnection: close\r\n\r\n", path_pfx, path, hh);
    if (rl <= 0 || (size_t)rl >= sizeof(req)) { close(sock); return NULL; }
    for (size_t sent = 0; sent < (size_t)rl;) {
        if (wait_sock(sock, POLLOUT, deadline) != 0) { close(sock); return NULL; }
        ssize_t n = send(sock, req + sent, (size_t)rl - sent, MSG_NOSIGNAL);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) { close(sock); return NULL; }
        sent += (size_t)n;
    }
    size_t cap = 4096, len = 0;
    char *buf = malloc(cap);
    if (!buf) { close(sock); return NULL; }
    for (;;) {
        if (len + 1024 >= cap) {
            if (cap >= MAX_HTTP) { free(buf); close(sock); return NULL; }
            size_t nc = cap > MAX_HTTP / 2 ? MAX_HTTP : cap * 2;
            char *tmp = realloc(buf, nc);
            if (!tmp) { free(buf); close(sock); return NULL; }
            buf = tmp; cap = nc;
        }
        if (wait_sock(sock, POLLIN, deadline) != 0) { free(buf); close(sock); return NULL; }
        ssize_t n = recv(sock, buf + len, cap - len - 1, 0);
        if (n < 0 && errno == EINTR) continue;
        if (n < 0) { free(buf); close(sock); return NULL; }
        if (n == 0) break;
        len += (size_t)n;
    }
    close(sock); buf[len] = '\0';
    size_t hdr_end = 0;
    for (size_t i = 0; i + 3 < len; i++) {
        if (buf[i] == '\r' && buf[i + 1] == '\n' && buf[i + 2] == '\r' && buf[i + 3] == '\n') { hdr_end = i + 4; break; }
    }
    if (!hdr_end || len < 13 || strncmp(buf, "HTTP/1.", 7) != 0 || (buf[7] != '0' && buf[7] != '1') ||
        (strncmp(buf + 8, " 200 ", 5) != 0 && strncmp(buf + 8, " 200\r", 5) != 0)) { free(buf); return NULL; }
    size_t blen = len - hdr_end;
    if (memchr(buf + hdr_end, '\0', blen) != NULL) { free(buf); return NULL; }
    memmove(buf, buf + hdr_end, blen); buf[blen] = '\0';
    return buf;
}
static int model_supports_vision(const char *model_id) {
    char *body = http_get_body(models_url);
    if (!body) return 0;
    int ok = parse_models_json(body, model_id);
    free(body);
    return ok;
}
