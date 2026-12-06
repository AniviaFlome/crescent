/*
 * libcrescent_hook.so — zero-ptrace LD_PRELOAD text hook interposer for Linux.
 *
 * Launch any native Linux game with:
 *   crescent --launch-hook -- ./game
 *   (or Steam Launch Options: crescent --launch-hook %command%)
 *
 * Pure C99, zero external link dependencies beyond -ldl -pthread.
 * Every target symbol is resolved lazily via dlsym(RTLD_NEXT, ...).
 * If CRESCENT_HOOK_SOCK is unset or Crescent disconnects, every hook
 * degenerates to a single-branch passthrough without stalling the game.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

static pthread_mutex_t g_sock_lock = PTHREAD_MUTEX_INITIALIZER;
static int g_sock_fd = -2; /* -2 = uninitialized, -1 = disabled/failed, >=0 = connected */
static int g_freetype_enabled = -1;
static __thread int t_in_hook = 0;

static void atfork_prepare(void) {
    pthread_mutex_lock(&g_sock_lock);
}

static void atfork_parent(void) {
    pthread_mutex_unlock(&g_sock_lock);
}

static void atfork_child(void) {
    pthread_mutex_init(&g_sock_lock, NULL);
    if (g_sock_fd >= 0) {
        close(g_sock_fd);
    }
    g_sock_fd = -2;
}

__attribute__((constructor))
static void crescent_hook_init(void) {
    (void)pthread_atfork(atfork_prepare, atfork_parent, atfork_child);
}

static void connect_socket_locked(void) {
    if (g_sock_fd != -2) return;
    const char *path = getenv("CRESCENT_HOOK_SOCK");
    if (!path || !path[0] || strlen(path) >= 104) {
        g_sock_fd = -1;
        return;
    }
    int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (fd < 0) {
        g_sock_fd = -1;
        return;
    }
    struct sockaddr_un addr;
    memset(&addr, 0, sizeof(addr));
    addr.sun_family = AF_UNIX;
    strncpy(addr.sun_path, path, sizeof(addr.sun_path) - 1);
    if (connect(fd, (struct sockaddr *)&addr, sizeof(addr)) != 0) {
        close(fd);
        g_sock_fd = -1;
        return;
    }
    int flags = fcntl(fd, F_GETFL, 0);
    if (flags >= 0) {
        (void)fcntl(fd, F_SETFL, flags | O_NONBLOCK);
    }
    g_sock_fd = fd;
}

static size_t append_json_escaped(char *dst, size_t cap, const char *src, size_t len) {
    size_t out = 0;
    for (size_t i = 0; i < len && out + 8 < cap; ++i) {
        unsigned char c = (unsigned char)src[i];
        if (c == '"') { dst[out++] = '\\'; dst[out++] = '"'; }
        else if (c == '\\') { dst[out++] = '\\'; dst[out++] = '\\'; }
        else if (c == '\n') { dst[out++] = '\\'; dst[out++] = 'n'; }
        else if (c == '\r') { dst[out++] = '\\'; dst[out++] = 'r'; }
        else if (c == '\t') { dst[out++] = '\\'; dst[out++] = 't'; }
        else if (c < 0x20) {
            int n = snprintf(dst + out, cap - out, "\\u%04x", (unsigned)c);
            if (n > 0) out += (size_t)n;
        } else {
            dst[out++] = (char)c;
        }
    }
    dst[out] = '\0';
    return out;
}

static void emit_utf8(const char *sym, uintptr_t ctx, const char *text, int length, int fragment) {
    if (!text || t_in_hook) return;
    size_t len = 0;
    if (length < 0) {
        len = strnlen(text, 1024);
    } else {
        len = (size_t)length;
        if (len > 1024) len = 1024;
    }
    if (len == 0) return;

    int saved_errno = errno;
    t_in_hook = 1;
    pthread_mutex_lock(&g_sock_lock);
    if (g_sock_fd == -2) connect_socket_locked();
    if (g_sock_fd >= 0) {
        char buf[3072];
        int head = snprintf(
            buf, sizeof(buf) - 16,
            "{\"pid\":%ld,\"sym\":\"%s\",\"ctx\":\"0x%lx\",\"fragment\":%s,\"text\":\"",
            (long)getpid(), sym, (unsigned long)ctx, fragment ? "true" : "false"
        );
        if (head > 0 && (size_t)head < sizeof(buf) - 16) {
            size_t esc = append_json_escaped(buf + head, sizeof(buf) - (size_t)head - 4, text, len);
            size_t total = (size_t)head + esc;
            buf[total++] = '"';
            buf[total++] = '}';
            buf[total++] = '\n';
            ssize_t wr = send(g_sock_fd, buf, total, MSG_NOSIGNAL);
            if ((wr < 0 && errno != EAGAIN && errno != EWOULDBLOCK)
                || (wr > 0 && (size_t)wr < total)) {
                /* Close on hard error or partial write so we never corrupt JSON-lines framing. */
                close(g_sock_fd);
                g_sock_fd = -1;
            }
        }
    }
    pthread_mutex_unlock(&g_sock_lock);
    t_in_hook = 0;
    errno = saved_errno;
}

static size_t encode_utf8_cp(uint32_t cp, char *out) {
    if (cp == 0 || cp > 0x10FFFF) return 0;
    if (cp < 0x80) {
        out[0] = (char)cp;
        return 1;
    }
    if (cp < 0x800) {
        out[0] = (char)(0xC0 | (cp >> 6));
        out[1] = (char)(0x80 | (cp & 0x3F));
        return 2;
    }
    if (cp < 0x10000) {
        out[0] = (char)(0xE0 | (cp >> 12));
        out[1] = (char)(0x80 | ((cp >> 6) & 0x3F));
        out[2] = (char)(0x80 | (cp & 0x3F));
        return 3;
    }
    out[0] = (char)(0xF0 | (cp >> 18));
    out[1] = (char)(0x80 | ((cp >> 12) & 0x3F));
    out[2] = (char)(0x80 | ((cp >> 6) & 0x3F));
    out[3] = (char)(0x80 | (cp & 0x3F));
    return 4;
}

static void emit_utf16(const char *sym, uintptr_t ctx, const uint16_t *text, int length, int fragment) {
    if (!text || t_in_hook) return;
    char u8[1536];
    size_t out = 0;
    int max_i = (length < 0) ? 512 : (length > 512 ? 512 : length);
    for (int i = 0; i < max_i && out + 5 < sizeof(u8); ++i) {
        uint16_t w = text[i];
        if (w == 0 && length < 0) break;
        uint32_t cp = w;
        if (w >= 0xD800 && w <= 0xDBFF && i + 1 < max_i) {
            uint16_t w2 = text[i + 1];
            if (w2 >= 0xDC00 && w2 <= 0xDFFF) {
                cp = 0x10000u + (((uint32_t)(w - 0xD800) << 10) | (uint32_t)(w2 - 0xDC00));
                ++i;
            }
        }
        out += encode_utf8_cp(cp, u8 + out);
    }
    if (out > 0) emit_utf8(sym, ctx, u8, (int)out, fragment);
}

static void emit_utf32(const char *sym, uintptr_t ctx, const uint32_t *text, int length, int fragment) {
    if (!text || t_in_hook) return;
    char u8[1536];
    size_t out = 0;
    int max_i = (length < 0) ? 512 : (length > 512 ? 512 : length);
    for (int i = 0; i < max_i && out + 5 < sizeof(u8); ++i) {
        uint32_t cp = text[i];
        if (cp == 0 && length < 0) break;
        out += encode_utf8_cp(cp, u8 + out);
    }
    if (out > 0) emit_utf8(sym, ctx, u8, (int)out, fragment);
}

#define RESOLVE_REAL(fn_t, name) do { \
    fn = __atomic_load_n(&real_fn, __ATOMIC_RELAXED); \
    if (!fn) { \
        fn = (fn_t)dlsym(RTLD_NEXT, (name)); \
        __atomic_store_n(&real_fn, fn, __ATOMIC_RELAXED); \
    } \
} while (0)

/* --- Pango -------------------------------------------------------------- */
void pango_layout_set_text(void *layout, const char *text, int length) {
    typedef void (*fn_t)(void *, const char *, int);
    static fn_t real_fn = NULL;
    fn_t fn;
    RESOLVE_REAL(fn_t, "pango_layout_set_text");
    emit_utf8("pango_layout_set_text", (uintptr_t)__builtin_return_address(0), text, length, 0);
    if (fn) fn(layout, text, length);
}

void pango_layout_set_markup(void *layout, const char *markup, int length) {
    typedef void (*fn_t)(void *, const char *, int);
    static fn_t real_fn = NULL;
    fn_t fn;
    RESOLVE_REAL(fn_t, "pango_layout_set_markup");
    emit_utf8("pango_layout_set_markup", (uintptr_t)__builtin_return_address(0), markup, length, 0);
    if (fn) fn(layout, markup, length);
}

/* --- HarfBuzz (Ren'Py, Godot, GTK, Chromium, Qt, modern SDL) ------------ */
static int hb_slice_len(int text_length, unsigned int item_offset, int item_length) {
    if (text_length >= 0) {
        if (item_offset >= (unsigned int)text_length) return 0;
        int avail = text_length - (int)item_offset;
        if (item_length < 0 || item_length > avail) return avail;
        return item_length;
    }
    return item_length;
}

static int hb_offset_in_bounds_u8(const char *text, int text_length, unsigned int item_offset) {
    if (text_length >= 0) return item_offset < (unsigned int)text_length;
    for (unsigned int i = 0; i < item_offset; ++i) {
        if (text[i] == '\0') return 0;
    }
    return 1;
}

static int hb_offset_in_bounds_u16(const uint16_t *text, int text_length, unsigned int item_offset) {
    if (text_length >= 0) return item_offset < (unsigned int)text_length;
    for (unsigned int i = 0; i < item_offset; ++i) {
        if (text[i] == 0) return 0;
    }
    return 1;
}

static int hb_offset_in_bounds_u32(const uint32_t *text, int text_length, unsigned int item_offset) {
    if (text_length >= 0) return item_offset < (unsigned int)text_length;
    for (unsigned int i = 0; i < item_offset; ++i) {
        if (text[i] == 0) return 0;
    }
    return 1;
}

void hb_buffer_add_utf8(void *buf, const char *text, int text_length,
                        unsigned int item_offset, int item_length) {
    typedef void (*fn_t)(void *, const char *, int, unsigned int, int);
    static fn_t real_fn = NULL;
    fn_t fn;
    RESOLVE_REAL(fn_t, "hb_buffer_add_utf8");
    if (text && hb_offset_in_bounds_u8(text, text_length, item_offset)) {
        int slice_len = hb_slice_len(text_length, item_offset, item_length);
        if (slice_len != 0) {
            emit_utf8("hb_buffer_add_utf8", (uintptr_t)__builtin_return_address(0),
                      text + item_offset, slice_len, 0);
        }
    }
    if (fn) fn(buf, text, text_length, item_offset, item_length);
}

void hb_buffer_add_utf16(void *buf, const uint16_t *text, int text_length,
                         unsigned int item_offset, int item_length) {
    typedef void (*fn_t)(void *, const uint16_t *, int, unsigned int, int);
    static fn_t real_fn = NULL;
    fn_t fn;
    RESOLVE_REAL(fn_t, "hb_buffer_add_utf16");
    if (text && hb_offset_in_bounds_u16(text, text_length, item_offset)) {
        int slice_len = hb_slice_len(text_length, item_offset, item_length);
        if (slice_len != 0) {
            emit_utf16("hb_buffer_add_utf16", (uintptr_t)__builtin_return_address(0),
                       text + item_offset, slice_len, 0);
        }
    }
    if (fn) fn(buf, text, text_length, item_offset, item_length);
}

void hb_buffer_add_utf32(void *buf, const uint32_t *text, int text_length,
                         unsigned int item_offset, int item_length) {
    typedef void (*fn_t)(void *, const uint32_t *, int, unsigned int, int);
    static fn_t real_fn = NULL;
    fn_t fn;
    RESOLVE_REAL(fn_t, "hb_buffer_add_utf32");
    if (text && hb_offset_in_bounds_u32(text, text_length, item_offset)) {
        int slice_len = hb_slice_len(text_length, item_offset, item_length);
        if (slice_len != 0) {
            emit_utf32("hb_buffer_add_utf32", (uintptr_t)__builtin_return_address(0),
                       text + item_offset, slice_len, 0);
        }
    }
    if (fn) fn(buf, text, text_length, item_offset, item_length);
}

/* --- SDL2_ttf (SDL3_ttf uses 4-arg TTF_RenderText_Blended, so omit it) -- */
typedef struct { uint8_t r, g, b, a; } CrescentSdlColor;

void *TTF_RenderUTF8_Solid(void *font, const char *text, CrescentSdlColor fg) {
    typedef void *(*fn_t)(void *, const char *, CrescentSdlColor);
    static fn_t real_fn = NULL;
    fn_t fn;
    RESOLVE_REAL(fn_t, "TTF_RenderUTF8_Solid");
    emit_utf8("TTF_RenderUTF8_Solid", (uintptr_t)__builtin_return_address(0), text, -1, 0);
    return fn ? fn(font, text, fg) : NULL;
}

void *TTF_RenderUTF8_Shaded(void *font, const char *text, CrescentSdlColor fg, CrescentSdlColor bg) {
    typedef void *(*fn_t)(void *, const char *, CrescentSdlColor, CrescentSdlColor);
    static fn_t real_fn = NULL;
    fn_t fn;
    RESOLVE_REAL(fn_t, "TTF_RenderUTF8_Shaded");
    emit_utf8("TTF_RenderUTF8_Shaded", (uintptr_t)__builtin_return_address(0), text, -1, 0);
    return fn ? fn(font, text, fg, bg) : NULL;
}

void *TTF_RenderUTF8_Blended(void *font, const char *text, CrescentSdlColor fg) {
    typedef void *(*fn_t)(void *, const char *, CrescentSdlColor);
    static fn_t real_fn = NULL;
    fn_t fn;
    RESOLVE_REAL(fn_t, "TTF_RenderUTF8_Blended");
    emit_utf8("TTF_RenderUTF8_Blended", (uintptr_t)__builtin_return_address(0), text, -1, 0);
    return fn ? fn(font, text, fg) : NULL;
}

void *TTF_RenderUTF8_Blended_Wrapped(void *font, const char *text, CrescentSdlColor fg, uint32_t wrap) {
    typedef void *(*fn_t)(void *, const char *, CrescentSdlColor, uint32_t);
    static fn_t real_fn = NULL;
    fn_t fn;
    RESOLVE_REAL(fn_t, "TTF_RenderUTF8_Blended_Wrapped");
    emit_utf8("TTF_RenderUTF8_Blended_Wrapped", (uintptr_t)__builtin_return_address(0), text, -1, 0);
    return fn ? fn(font, text, fg, wrap) : NULL;
}

void *TTF_RenderUNICODE_Blended(void *font, const uint16_t *text, CrescentSdlColor fg) {
    typedef void *(*fn_t)(void *, const uint16_t *, CrescentSdlColor);
    static fn_t real_fn = NULL;
    fn_t fn;
    RESOLVE_REAL(fn_t, "TTF_RenderUNICODE_Blended");
    emit_utf16("TTF_RenderUNICODE_Blended", (uintptr_t)__builtin_return_address(0), text, -1, 0);
    return fn ? fn(font, text, fg) : NULL;
}

/* --- FreeType (opt-in via CRESCENT_HOOK_FREETYPE=1) --------------------- */
int FT_Load_Char(void *face, unsigned long char_code, int32_t load_flags) {
    typedef int (*fn_t)(void *, unsigned long, int32_t);
    static fn_t real_fn = NULL;
    fn_t fn;
    RESOLVE_REAL(fn_t, "FT_Load_Char");
    int ft_en = __atomic_load_n(&g_freetype_enabled, __ATOMIC_RELAXED);
    if (ft_en < 0) {
        const char *v = getenv("CRESCENT_HOOK_FREETYPE");
        ft_en = (v && v[0] == '1') ? 1 : 0;
        __atomic_store_n(&g_freetype_enabled, ft_en, __ATOMIC_RELAXED);
    }
    if (ft_en == 1 && char_code >= 0x20 && char_code <= 0x10FFFF) {
        char u8[6];
        size_t n = encode_utf8_cp((uint32_t)char_code, u8);
        if (n > 0) emit_utf8("FT_Load_Char", (uintptr_t)__builtin_return_address(0), u8, (int)n, 1);
    }
    return fn ? fn(face, char_code, load_flags) : 0;
}

/* --- Unity Native (IL2CPP / Mono) --------------------------------------- */
void *il2cpp_string_new(const char *str) {
    typedef void *(*fn_t)(const char *);
    static fn_t real_fn = NULL;
    fn_t fn;
    RESOLVE_REAL(fn_t, "il2cpp_string_new");
    emit_utf8("il2cpp_string_new", (uintptr_t)__builtin_return_address(0), str, -1, 0);
    return fn ? fn(str) : NULL;
}

void *il2cpp_string_new_utf16(const uint16_t *text, int32_t len) {
    typedef void *(*fn_t)(const uint16_t *, int32_t);
    static fn_t real_fn = NULL;
    fn_t fn;
    RESOLVE_REAL(fn_t, "il2cpp_string_new_utf16");
    emit_utf16("il2cpp_string_new_utf16", (uintptr_t)__builtin_return_address(0), text, len, 0);
    return fn ? fn(text, len) : NULL;
}

void *mono_string_new(void *domain, const char *text) {
    typedef void *(*fn_t)(void *, const char *);
    static fn_t real_fn = NULL;
    fn_t fn;
    RESOLVE_REAL(fn_t, "mono_string_new");
    emit_utf8("mono_string_new", (uintptr_t)__builtin_return_address(0), text, -1, 0);
    return fn ? fn(domain, text) : NULL;
}

void *mono_string_new_utf16(void *domain, const uint16_t *text, int32_t len) {
    typedef void *(*fn_t)(void *, const uint16_t *, int32_t);
    static fn_t real_fn = NULL;
    fn_t fn;
    RESOLVE_REAL(fn_t, "mono_string_new_utf16");
    emit_utf16("mono_string_new_utf16", (uintptr_t)__builtin_return_address(0), text, len, 0);
    return fn ? fn(domain, text, len) : NULL;
}
