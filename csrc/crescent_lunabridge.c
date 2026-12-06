/*
 * crescent-lunabridge — minimal Windows JSON-lines bridge for LunaHost32/64.dll.
 *
 * Runs inside the target game's Wine/Proton prefix (32-bit or 64-bit matching
 * the target PE executable), dynamically loads LunaHost32.dll / LunaHost64.dll
 * via LoadLibraryW + GetProcAddress, and speaks newline-delimited UTF-8 JSON
 * on stdin/stdout with immediate fflush(stdout).
 *
 * Cross-compile:
 *   i686-w64-mingw32-gcc   -O2 -Wall -Wextra csrc/crescent_lunabridge.c -o crescent-lunabridge32.exe
 *   x86_64-w64-mingw32-gcc -O2 -Wall -Wextra csrc/crescent_lunabridge.c -o crescent-lunabridge64.exe
 */
#define __USE_MINGW_ANSI_STDIO 1
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <tlhelp32.h>
#include <fcntl.h>
#include <inttypes.h>
#include <io.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
    DWORD processId;
    uint64_t addr;
    uint64_t ctx;
    uint64_t ctx2;
} ThreadParam;

typedef void (*ProcessEventFn)(DWORD pid);
typedef void (*ThreadEventFn)(const wchar_t *name, const wchar_t *hcode, ThreadParam tp);
typedef void (*OutputCbFn)(const wchar_t *name, const wchar_t *hcode, ThreadParam tp, const wchar_t *output);
typedef void (*HostInfoCbFn)(int type, const wchar_t *output);
typedef void (*HookInsertCbFn)(DWORD pid, uint64_t addr, const wchar_t *hcode);
typedef void (*EmbedCbFn)(const wchar_t *text, ThreadParam tp);
typedef void (*FindHookCbFn)(const wchar_t *hcode, const wchar_t *text);

typedef void (*ThreadRemoveFn)(ThreadParam tp);
typedef void (*LunaStartFn)(
    ProcessEventFn on_connect,
    ProcessEventFn on_disconnect,
    ThreadEventFn on_create,
    ThreadRemoveFn on_destroy,
    OutputCbFn on_output,
    HostInfoCbFn on_hostinfo,
    HookInsertCbFn on_hookinsert,
    EmbedCbFn on_embed
);
typedef void (*LunaInjectFn)(DWORD pid, const wchar_t *location);
typedef BOOL (*LunaCreatePipeFn)(DWORD pid);
typedef void (*LunaDetachFn)(DWORD pid);
typedef BOOL (*LunaInsertHookCodeFn)(DWORD pid, const wchar_t *hcode);
typedef void (*LunaRemoveHookFn)(DWORD pid, uint64_t addr);
typedef void (*LunaFindHooksFn)(DWORD pid, const wchar_t *query, FindHookCbFn cb);

static CRITICAL_SECTION g_out_lock;
static HMODULE g_dll = NULL;
static LunaStartFn p_Luna_Start = NULL;
static LunaInjectFn p_Luna_Inject = NULL;
static LunaCreatePipeFn p_Luna_CreatePipeAndCheck = NULL;
static LunaDetachFn p_Luna_Detach = NULL;
static LunaInsertHookCodeFn p_Luna_InsertHookCode = NULL;
static LunaRemoveHookFn p_Luna_RemoveHook = NULL;
static LunaFindHooksFn p_Luna_FindHooks = NULL;
static wchar_t g_dll_dir[MAX_PATH] = {0};

static void print_json_escaped(const char *s) {
    putchar('"');
    if (s) {
        for (const unsigned char *p = (const unsigned char *)s; *p; ++p) {
            if (*p == '"') fputs("\\\"", stdout);
            else if (*p == '\\') fputs("\\\\", stdout);
            else if (*p == '\n') fputs("\\n", stdout);
            else if (*p == '\r') fputs("\\r", stdout);
            else if (*p == '\t') fputs("\\t", stdout);
            else if (*p < 0x20) printf("\\u%04x", (unsigned)*p);
            else putchar(*p);
        }
    }
    putchar('"');
}

static char *wide_to_utf8(const wchar_t *ws) {
    if (!ws) return _strdup("");
    int n = WideCharToMultiByte(CP_UTF8, 0, ws, -1, NULL, 0, NULL, NULL);
    if (n <= 0) return _strdup("");
    char *buf = (char *)malloc((size_t)n);
    if (!buf) return _strdup("");
    WideCharToMultiByte(CP_UTF8, 0, ws, -1, buf, n, NULL, NULL);
    return buf;
}

static wchar_t *utf8_to_wide(const char *s) {
    if (!s) return _wcsdup(L"");
    int n = MultiByteToWideChar(CP_UTF8, 0, s, -1, NULL, 0);
    if (n <= 0) return _wcsdup(L"");
    wchar_t *buf = (wchar_t *)malloc((size_t)n * sizeof(wchar_t));
    if (!buf) return _wcsdup(L"");
    MultiByteToWideChar(CP_UTF8, 0, s, -1, buf, n);
    return buf;
}

static void on_connect(DWORD pid) {
    EnterCriticalSection(&g_out_lock);
    printf("{\"v\":1,\"type\":\"connect\",\"pid\":%lu}\n", (unsigned long)pid);
    fflush(stdout);
    LeaveCriticalSection(&g_out_lock);
}

static void on_disconnect(DWORD pid) {
    EnterCriticalSection(&g_out_lock);
    printf("{\"v\":1,\"type\":\"disconnect\",\"pid\":%lu}\n", (unsigned long)pid);
    fflush(stdout);
    LeaveCriticalSection(&g_out_lock);
}

static void on_create(const wchar_t *name, const wchar_t *hcode, ThreadParam tp) {
    char *u_name = wide_to_utf8(name);
    char *u_code = wide_to_utf8(hcode);
    EnterCriticalSection(&g_out_lock);
    printf("{\"v\":1,\"type\":\"thread_create\",\"pid\":%lu,\"addr\":\"0x%" PRIx64 "\",\"ctx\":%" PRIu64 ",\"ctx2\":%" PRIu64 ",\"name\":",
           (unsigned long)tp.processId,
           tp.addr,
           tp.ctx,
           tp.ctx2);
    print_json_escaped(u_name);
    fputs(",\"hcode\":", stdout);
    print_json_escaped(u_code);
    fputs("}\n", stdout);
    fflush(stdout);
    LeaveCriticalSection(&g_out_lock);
    free(u_name);
    free(u_code);
}

static void on_destroy(ThreadParam tp) {
    EnterCriticalSection(&g_out_lock);
    printf("{\"v\":1,\"type\":\"thread_remove\",\"pid\":%lu,\"addr\":\"0x%" PRIx64 "\",\"ctx\":%" PRIu64 ",\"ctx2\":%" PRIu64 "}\n",
           (unsigned long)tp.processId,
           tp.addr,
           tp.ctx,
           tp.ctx2);
    fflush(stdout);
    LeaveCriticalSection(&g_out_lock);
}

static void on_output(const wchar_t *name, const wchar_t *hcode, ThreadParam tp, const wchar_t *output) {
    char *u_name = wide_to_utf8(name);
    char *u_code = wide_to_utf8(hcode);
    char *u_text = wide_to_utf8(output);
    EnterCriticalSection(&g_out_lock);
    printf("{\"v\":1,\"type\":\"text\",\"pid\":%lu,\"addr\":\"0x%" PRIx64 "\",\"ctx\":%" PRIu64 ",\"ctx2\":%" PRIu64 ",\"name\":",
           (unsigned long)tp.processId,
           tp.addr,
           tp.ctx,
           tp.ctx2);
    print_json_escaped(u_name);
    fputs(",\"hcode\":", stdout);
    print_json_escaped(u_code);
    fputs(",\"text\":", stdout);
    print_json_escaped(u_text);
    fputs("}\n", stdout);
    fflush(stdout);
    LeaveCriticalSection(&g_out_lock);
    free(u_name);
    free(u_code);
    free(u_text);
}

static void on_hostinfo(int type, const wchar_t *output) {
    char *u_msg = wide_to_utf8(output);
    EnterCriticalSection(&g_out_lock);
    printf("{\"v\":1,\"type\":\"info\",\"level\":%d,\"message\":", type);
    print_json_escaped(u_msg);
    fputs("}\n", stdout);
    fflush(stdout);
    LeaveCriticalSection(&g_out_lock);
    free(u_msg);
}

static void on_hookinsert(DWORD pid, uint64_t addr, const wchar_t *hcode) {
    char *u_code = wide_to_utf8(hcode);
    EnterCriticalSection(&g_out_lock);
    printf("{\"v\":1,\"type\":\"hook_inserted\",\"pid\":%lu,\"addr\":\"0x%" PRIx64 "\",\"hcode\":",
           (unsigned long)pid, addr);
    print_json_escaped(u_code);
    fputs("}\n", stdout);
    fflush(stdout);
    LeaveCriticalSection(&g_out_lock);
    free(u_code);
}

static void on_embed(const wchar_t *text, ThreadParam tp) {
    (void)text;
    (void)tp;
}

static void on_found_hook(const wchar_t *hcode, const wchar_t *text) {
    char *u_code = wide_to_utf8(hcode);
    char *u_text = wide_to_utf8(text);
    EnterCriticalSection(&g_out_lock);
    fputs("{\"v\":1,\"type\":\"found_hook\",\"hcode\":", stdout);
    print_json_escaped(u_code);
    fputs(",\"text\":", stdout);
    print_json_escaped(u_text);
    fputs("}\n", stdout);
    fflush(stdout);
    LeaveCriticalSection(&g_out_lock);
    free(u_code);
    free(u_text);
}

static void emit_procs(int req_id) {
    HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    EnterCriticalSection(&g_out_lock);
    printf("{\"v\":1,\"type\":\"procs\",\"id\":%d,\"procs\":[", req_id);
    if (snap != INVALID_HANDLE_VALUE) {
        PROCESSENTRY32W pe;
        pe.dwSize = sizeof(pe);
        int first = 1;
        if (Process32FirstW(snap, &pe)) {
            do {
                char *u_name = wide_to_utf8(pe.szExeFile);
                if (!first) putchar(',');
                first = 0;
                printf("{\"pid\":%lu,\"name\":", (unsigned long)pe.th32ProcessID);
                print_json_escaped(u_name);
                putchar('}');
                free(u_name);
            } while (Process32NextW(snap, &pe));
        }
        CloseHandle(snap);
    }
    fputs("]}\n", stdout);
    fflush(stdout);
    LeaveCriticalSection(&g_out_lock);
}

static void emit_ack(int req_id, int ok, const char *err) {
    EnterCriticalSection(&g_out_lock);
    printf("{\"v\":1,\"type\":\"ack\",\"id\":%d,\"ok\":%s,\"error\":", req_id, ok ? "true" : "false");
    print_json_escaped(err ? err : "");
    fputs("}\n", stdout);
    fflush(stdout);
    LeaveCriticalSection(&g_out_lock);
}

/* Tiny JSON field extractors for flat command objects from Python host. */
static const char *json_find_key(const char *line, const char *key) {
    size_t klen = strlen(key);
    const char *p = line;
    while (*p) {
        if (*p != '"') { ++p; continue; }
        const char *kstart = p + 1;
        ++p;
        while (*p && *p != '"') {
            if (*p == '\\' && p[1]) ++p;
            ++p;
        }
        if (*p != '"') return NULL;
        size_t len = (size_t)(p - kstart);
        const char *after = p + 1;
        while (*after == ' ' || *after == '\t') ++after;
        if (*after == ':') {
            if (len == klen && memcmp(kstart, key, klen) == 0) {
                ++after;
                while (*after == ' ' || *after == '\t') ++after;
                return after;
            }
        }
        ++p;
    }
    return NULL;
}

static int json_get_int(const char *line, const char *key, int fallback) {
    const char *v = json_find_key(line, key);
    if (!v || (*v != '-' && (*v < '0' || *v > '9'))) return fallback;
    return (int)strtol(v, NULL, 10);
}

static uint64_t json_get_u64(const char *line, const char *key) {
    const char *v = json_find_key(line, key);
    if (!v) return 0;
    if (*v == '"') ++v;
    return (uint64_t)strtoull(v, NULL, 0);
}

static int hex_val(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

static int parse_hex4(const char *p, uint32_t *out) {
    uint32_t v = 0;
    for (int i = 0; i < 4; ++i) {
        int d = hex_val(p[i]);
        if (d < 0) return 0;
        v = (v << 4) | (uint32_t)d;
    }
    *out = v;
    return 1;
}

static size_t append_utf8_cp(char *out, size_t pos, size_t cap, uint32_t cp) {
    if (cp < 0x80) {
        if (pos + 1 < cap) out[pos++] = (char)cp;
    } else if (cp < 0x800) {
        if (pos + 2 < cap) {
            out[pos++] = (char)(0xC0 | (cp >> 6));
            out[pos++] = (char)(0x80 | (cp & 0x3F));
        }
    } else if (cp < 0x10000) {
        if (pos + 3 < cap) {
            out[pos++] = (char)(0xE0 | (cp >> 12));
            out[pos++] = (char)(0x80 | ((cp >> 6) & 0x3F));
            out[pos++] = (char)(0x80 | (cp & 0x3F));
        }
    } else if (cp <= 0x10FFFF) {
        if (pos + 4 < cap) {
            out[pos++] = (char)(0xF0 | (cp >> 18));
            out[pos++] = (char)(0x80 | ((cp >> 12) & 0x3F));
            out[pos++] = (char)(0x80 | ((cp >> 6) & 0x3F));
            out[pos++] = (char)(0x80 | (cp & 0x3F));
        }
    }
    return pos;
}

static int json_get_str(const char *line, const char *key, char *out, size_t out_sz) {
    if (!out || out_sz == 0) return 0;
    const char *p = json_find_key(line, key);
    if (!p || *p != '"') return 0;
    ++p;
    size_t i = 0;
    while (*p && *p != '"' && i + 1 < out_sz) {
        if (*p == '\\' && p[1]) {
            ++p;
            if (*p == 'n') out[i++] = '\n';
            else if (*p == 'r') out[i++] = '\r';
            else if (*p == 't') out[i++] = '\t';
            else if (*p == 'b') out[i++] = '\b';
            else if (*p == 'f') out[i++] = '\f';
            else if (*p == 'u') {
                uint32_t cp = 0;
                if (parse_hex4(p + 1, &cp)) {
                    p += 4;
                    if (cp >= 0xD800 && cp <= 0xDBFF && p[1] == '\\' && p[2] == 'u') {
                        uint32_t lo = 0;
                        if (parse_hex4(p + 3, &lo) && lo >= 0xDC00 && lo <= 0xDFFF) {
                            cp = 0x10000u + (((cp - 0xD800u) << 10) | (lo - 0xDC00u));
                            p += 6;
                        }
                    }
                    i = append_utf8_cp(out, i, out_sz, cp);
                }
            } else {
                out[i++] = *p;
            }
        } else {
            out[i++] = *p;
        }
        ++p;
    }
    out[i] = '\0';
    return 1;
}

int main(int argc, char **argv) {
    _setmode(_fileno(stdout), _O_BINARY);
    InitializeCriticalSection(&g_out_lock);

    const char *dll_arg = NULL;
    for (int i = 1; i + 1 < argc; ++i) {
        if (strcmp(argv[i], "--dll") == 0) {
            dll_arg = argv[i + 1];
        }
    }
    const wchar_t *default_dll =
#ifdef _WIN64
        L"LunaHost64.dll";
#else
        L"LunaHost32.dll";
#endif
    wchar_t *w_dll = dll_arg ? utf8_to_wide(dll_arg) : _wcsdup(default_dll);
    wcsncpy(g_dll_dir, w_dll, MAX_PATH - 1);
    wchar_t *bslash = wcsrchr(g_dll_dir, L'\\');
    wchar_t *fslash = wcsrchr(g_dll_dir, L'/');
    wchar_t *slash = (bslash && fslash) ? (bslash > fslash ? bslash : fslash) : (bslash ? bslash : fslash);
    if (slash) *slash = L'\0';
    else g_dll_dir[0] = L'\0';

    g_dll = LoadLibraryW(w_dll);
    free(w_dll);

    if (g_dll) {
        p_Luna_Start = (LunaStartFn)(void *)GetProcAddress(g_dll, "Luna_Start");
        p_Luna_Inject = (LunaInjectFn)(void *)GetProcAddress(g_dll, "Luna_Inject");
        p_Luna_CreatePipeAndCheck = (LunaCreatePipeFn)(void *)GetProcAddress(g_dll, "Luna_CreatePipeAndCheck");
        p_Luna_Detach = (LunaDetachFn)(void *)GetProcAddress(g_dll, "Luna_Detach");
        p_Luna_InsertHookCode = (LunaInsertHookCodeFn)(void *)GetProcAddress(g_dll, "Luna_InsertHookCode");
        p_Luna_RemoveHook = (LunaRemoveHookFn)(void *)GetProcAddress(g_dll, "Luna_RemoveHook");
        p_Luna_FindHooks = (LunaFindHooksFn)(void *)GetProcAddress(g_dll, "Luna_FindHooks");
        if (p_Luna_Start) {
            p_Luna_Start(on_connect, on_disconnect, on_create, on_destroy,
                         on_output, on_hostinfo, on_hookinsert, on_embed);
        }
    }

    EnterCriticalSection(&g_out_lock);
    printf("{\"v\":1,\"type\":\"ready\",\"arch\":%d,\"dll_loaded\":%s}\n",
#ifdef _WIN64
           64,
#else
           32,
#endif
           (g_dll && p_Luna_Start) ? "true" : "false");
    fflush(stdout);
    LeaveCriticalSection(&g_out_lock);

    char line[8192];
    while (fgets(line, sizeof(line), stdin)) {
        char cmd[64] = {0};
        if (!json_get_str(line, "cmd", cmd, sizeof(cmd))) continue;
        int req_id = json_get_int(line, "id", 0);

        if (strcmp(cmd, "quit") == 0) {
            emit_ack(req_id, 1, "");
            break;
        } else if (strcmp(cmd, "list_procs") == 0) {
            emit_procs(req_id);
        } else if (strcmp(cmd, "attach") == 0) {
            DWORD pid = (DWORD)json_get_int(line, "pid", 0);
            if (!pid) {
                emit_ack(req_id, 0, "missing pid");
            } else if (!g_dll || (!p_Luna_Inject && !p_Luna_CreatePipeAndCheck)) {
                emit_ack(req_id, 0, "LunaHost DLL not loaded");
            } else {
                if (p_Luna_CreatePipeAndCheck) p_Luna_CreatePipeAndCheck(pid);
                if (p_Luna_Inject) p_Luna_Inject(pid, g_dll_dir[0] ? g_dll_dir : NULL);
                emit_ack(req_id, 1, "");
            }
        } else if (strcmp(cmd, "detach") == 0) {
            DWORD pid = (DWORD)json_get_int(line, "pid", 0);
            if (p_Luna_Detach && pid) p_Luna_Detach(pid);
            emit_ack(req_id, 1, "");
        } else if (strcmp(cmd, "insert_hook") == 0) {
            DWORD pid = (DWORD)json_get_int(line, "pid", 0);
            char code[1024] = {0};
            json_get_str(line, "code", code, sizeof(code));
            if (!p_Luna_InsertHookCode || !pid || !code[0]) {
                emit_ack(req_id, 0, "Luna_InsertHookCode unavailable or invalid args");
            } else {
                wchar_t *wcode = utf8_to_wide(code);
                BOOL ok = p_Luna_InsertHookCode(pid, wcode);
                free(wcode);
                emit_ack(req_id, ok ? 1 : 0, ok ? "" : "insert failed");
            }
        } else if (strcmp(cmd, "remove_hook") == 0) {
            DWORD pid = (DWORD)json_get_int(line, "pid", 0);
            uint64_t addr = json_get_u64(line, "addr");
            if (p_Luna_RemoveHook && pid && addr) {
                p_Luna_RemoveHook(pid, addr);
                emit_ack(req_id, 1, "");
            } else {
                emit_ack(req_id, 0, "remove_hook unavailable");
            }
        } else if (strcmp(cmd, "find_hooks") == 0) {
            DWORD pid = (DWORD)json_get_int(line, "pid", 0);
            char query[512] = {0};
            json_get_str(line, "text", query, sizeof(query));
            if (p_Luna_FindHooks && pid && query[0]) {
                wchar_t *wq = utf8_to_wide(query);
                p_Luna_FindHooks(pid, wq, on_found_hook);
                free(wq);
                emit_ack(req_id, 1, "");
            } else {
                emit_ack(req_id, 0, "find_hooks unavailable");
            }
        } else {
            emit_ack(req_id, 0, "unknown command");
        }
    }

    /* LunaHost background threads may still call callbacks using g_out_lock. */
    ExitProcess(0);
    return 0;
}
