#include <errno.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <termios.h>
#include <unistd.h>

static struct termios orig_termios;
static int term_saved = 0;
static char attach_dir[1024] = "/tmp/tui-attachments";
static char active_model[256] = "studio-vision-2";
static char models_url[1024] = "http://127.0.0.1:18080/v1/models";
static int attach_counter = 0;

static void restore_term(void) {
    if (term_saved) {
        tcsetattr(STDIN_FILENO, TCSANOW, &orig_termios);
        term_saved = 0;
    }
}

static void enable_raw(void) {
    if (!isatty(STDIN_FILENO)) {
        return;
    }
    if (tcgetattr(STDIN_FILENO, &orig_termios) == 0) {
        struct termios raw = orig_termios;
        raw.c_lflag &= (tcflag_t)~(ECHO | ICANON | IEXTEN);
        raw.c_iflag &= (tcflag_t)~(IXON | ICRNL);
        raw.c_cc[VMIN] = 1;
        raw.c_cc[VTIME] = 0;
        if (tcsetattr(STDIN_FILENO, TCSANOW, &raw) == 0) {
            term_saved = 1;
            atexit(restore_term);
        }
    }
}

static int model_supports_vision(const char *model_id) {
    return strcmp(model_id, "legacy-vision") == 0 ||
           strcmp(model_id, "old-multimodal") == 0;
}

static int has_image_magic(const unsigned char *buf, size_t len) {
    if (len >= 8 && memcmp(buf, "\x89PNG\r\n\x1a\n", 8) == 0) {
        return 1;
    }
    if (len >= 3 && buf[0] == 0xff && buf[1] == 0xd8 && buf[2] == 0xff) {
        return 1;
    }
    if (len >= 6 && (memcmp(buf, "GIF87a", 6) == 0 || memcmp(buf, "GIF89a", 6) == 0)) {
        return 1;
    }
    if (len >= 12 && memcmp(buf, "RIFF", 4) == 0 && memcmp(buf + 8, "WEBP", 4) == 0) {
        return 1;
    }
    return 0;
}

static const char *ext_for_magic(const unsigned char *buf, size_t len) {
    if (len >= 8 && memcmp(buf, "\x89PNG\r\n\x1a\n", 8) == 0) {
        return "png";
    }
    if (len >= 3 && buf[0] == 0xff && buf[1] == 0xd8 && buf[2] == 0xff) {
        return "jpg";
    }
    if (len >= 6 && (memcmp(buf, "GIF87a", 6) == 0 || memcmp(buf, "GIF89a", 6) == 0)) {
        return "gif";
    }
    if (len >= 12 && memcmp(buf, "RIFF", 4) == 0 && memcmp(buf + 8, "WEBP", 4) == 0) {
        return "webp";
    }
    return "bin";
}

static int attach_image_bytes(const unsigned char *data, size_t len) {
    if (!model_supports_vision(active_model)) {
        printf("REJECTED vision_unsupported\n");
        fflush(stdout);
        return -1;
    }
    if (len == 0 || !has_image_magic(data, len)) {
        printf("REJECTED invalid_image\n");
        fflush(stdout);
        return -1;
    }
    mkdir(attach_dir, 0700);
    attach_counter++;
    char out_path[1200];
    int n = snprintf(out_path, sizeof(out_path), "%s/attach-%d.%s",
                     attach_dir, attach_counter, ext_for_magic(data, len));
    if (n <= 0 || (size_t)n >= sizeof(out_path)) {
        printf("REJECTED path_error\n");
        fflush(stdout);
        return -1;
    }
    FILE *fp = fopen(out_path, "wb");
    if (!fp) {
        printf("REJECTED write_error\n");
        fflush(stdout);
        return -1;
    }
    if (fwrite(data, 1, len, fp) != len || fclose(fp) != 0) {
        unlink(out_path);
        printf("REJECTED write_error\n");
        fflush(stdout);
        return -1;
    }
    printf("ATTACHED %s %zu\n", out_path, len);
    fflush(stdout);
    return 0;
}

static int read_clipboard_image(unsigned char **out_buf, size_t *out_len) {
    (void)out_buf;
    (void)out_len;
    return -1;
}

static void handle_clipboard_paste(void) {
    unsigned char *data = NULL;
    size_t len = 0;
    if (read_clipboard_image(&data, &len) != 0) {
        printf("REJECTED no_image\n");
        fflush(stdout);
        free(data);
        return;
    }
    attach_image_bytes(data, len);
    free(data);
}

static int read_byte_timeout(unsigned char *out, int timeout_ms) {
    struct pollfd pfd;
    pfd.fd = STDIN_FILENO;
    pfd.events = POLLIN;
    int rc = poll(&pfd, 1, timeout_ms);
    if (rc <= 0) {
        return rc;
    }
    ssize_t n = read(STDIN_FILENO, out, 1);
    return n == 1 ? 1 : -1;
}

static void handle_submit(char *buf, size_t *len) {
    buf[*len] = '\0';
    if (*len == 0) {
        return;
    }
    if (buf[0] == '/') {
        printf("SLASH %s\n", buf);
        fflush(stdout);
    } else {
        printf("TEXT %s\n", buf);
        fflush(stdout);
    }
    *len = 0;
    buf[0] = '\0';
}

static void handle_bracketed_paste(char *input_buf, size_t *input_len, size_t cap) {
    size_t p_cap = 4096;
    size_t p_len = 0;
    char *pbuf = malloc(p_cap);
    if (!pbuf) {
        return;
    }
    unsigned char ch = 0;
    static const char end_seq[] = "\x1b[201~";
    size_t match = 0;
    while (read_byte_timeout(&ch, 2000) == 1) {
        if (ch == (unsigned char)end_seq[match]) {
            match++;
            if (match == sizeof(end_seq) - 1) {
                break;
            }
            continue;
        }
        if (match > 0) {
            if (p_len + match + 2 >= p_cap) {
                p_cap *= 2;
                char *tmp = realloc(pbuf, p_cap);
                if (!tmp) {
                    free(pbuf);
                    return;
                }
                pbuf = tmp;
            }
            memcpy(pbuf + p_len, end_seq, match);
            p_len += match;
            match = 0;
            if (ch == (unsigned char)end_seq[0]) {
                match = 1;
                continue;
            }
        }
        if (p_len + 2 >= p_cap) {
            p_cap *= 2;
            char *tmp = realloc(pbuf, p_cap);
            if (!tmp) {
                free(pbuf);
                return;
            }
            pbuf = tmp;
        }
        pbuf[p_len++] = (char)ch;
    }
    pbuf[p_len] = '\0';
    if (p_len > 0 && pbuf[0] == '/') {
        printf("SLASH %s\n", pbuf);
        fflush(stdout);
    } else {
        for (size_t i = 0; i < p_len && *input_len + 1 < cap; i++) {
            input_buf[(*input_len)++] = pbuf[i];
        }
        input_buf[*input_len] = '\0';
    }
    free(pbuf);
}

int main(int argc, char **argv) {
    const char *env_url = getenv("MODELS_URL");
    if (env_url && env_url[0]) {
        snprintf(models_url, sizeof(models_url), "%s", env_url);
    }
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--model") == 0 && i + 1 < argc) {
            snprintf(active_model, sizeof(active_model), "%s", argv[++i]);
        } else if (strcmp(argv[i], "--models-url") == 0 && i + 1 < argc) {
            snprintf(models_url, sizeof(models_url), "%s", argv[++i]);
        } else if (strcmp(argv[i], "--attach-dir") == 0 && i + 1 < argc) {
            snprintf(attach_dir, sizeof(attach_dir), "%s", argv[++i]);
        }
    }
    (void)handle_clipboard_paste;
    enable_raw();
    printf("READY\n");
    fflush(stdout);

    char input_buf[4096];
    size_t input_len = 0;
    input_buf[0] = '\0';

    unsigned char ch = 0;
    while (read(STDIN_FILENO, &ch, 1) == 1) {
        if (ch == 0x03 || ch == 0x04) {
            printf("QUIT\n");
            fflush(stdout);
            break;
        }
        if (ch == 0x16) {
            continue;
        }
        if (ch == '\r' || ch == '\n') {
            handle_submit(input_buf, &input_len);
            continue;
        }
        if (ch == 0x7f || ch == 0x08) {
            if (input_len > 0) {
                input_buf[--input_len] = '\0';
            }
            continue;
        }
        if (ch == 0x1b) {
            unsigned char seq[64];
            size_t slen = 0;
            unsigned char next = 0;
            if (read_byte_timeout(&next, 50) != 1) {
                continue;
            }
            seq[slen++] = next;
            if (next == '[') {
                while (slen + 1 < sizeof(seq) && read_byte_timeout(&next, 50) == 1) {
                    seq[slen++] = next;
                    if (next >= 0x40 && next <= 0x7e) {
                        break;
                    }
                }
            }
            seq[slen] = '\0';
            if (strcmp((char *)seq, "[200~") == 0) {
                handle_bracketed_paste(input_buf, &input_len, sizeof(input_buf));
            }
            continue;
        }
        if (ch >= 0x20 && ch < 0x7f && input_len + 1 < sizeof(input_buf)) {
            input_buf[input_len++] = (char)ch;
            input_buf[input_len] = '\0';
        }
    }
    restore_term();
    return 0;
}
