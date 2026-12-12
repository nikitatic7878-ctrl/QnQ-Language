/* QnQ 2.1 -> Perfix freestanding runtime (i686, no libc).
 *
 * Provides the pieces of a C environment that plibc's C part relies on but
 * does not implement itself: the `_start` entry, Linux-i386 style system
 * calls, PDesk SDK wrappers, a bump allocator and the string functions that
 * plibc implements in Rust.  Combined with plibc's `csrc/libc.c`
 * (printf/fopen/strtod/...) this gives generated QnQ code a normal C11
 * environment on Perfix.
 *
 * License: GPL-3.0 (same as QnQ and Perfix).
 */

#include <stddef.h>
#include <stdint.h>
#include <stdarg.h>

#include "qnq_perfix.h"
#include "pdesk.h"

#define SYS_EXIT  1
#define SYS_READ  3
#define SYS_WRITE 4
#define SYS_OPEN  5
#define SYS_CLOSE 6
#define SYS_LSEEK 19
#define SYS_BRK   45
#define SYS_PDESK 0x500

#define PDESK_OP_WINDOW_CREATE 1
#define PDESK_OP_WINDOW_SHOW   3
#define PDESK_OP_WINDOW_CLOSE  4
#define PDESK_OP_DRAW_TEXT     8
#define PDESK_OP_EVENT_POLL    12
#define PDESK_OP_QUERY_SCREEN  16
#define PDESK_OP_BEGIN_FRAME   17

struct qnq_pdesk_call {
    unsigned int op;
    int x, y, w, h;
    unsigned int color, color2, flags, ptr, len;
};

/* Test builds (perfix/tests) replace the `int 0x80` layer with a host stub so
 * the runtime's conversion and allocation code can be exercised on a PC. */
#ifdef QNQ_PERFIX_HOST
int qnq_host_syscall(unsigned int number, uintptr_t a, uintptr_t b,
                     uintptr_t c);

static int qnq_syscall3(unsigned int number, uintptr_t a, uintptr_t b,
                        uintptr_t c)
{
    return qnq_host_syscall(number, a, b, c);
}
#else
static int qnq_syscall3(unsigned int number, uintptr_t a, uintptr_t b,
                        uintptr_t c)
{
    int result;
    __asm__ volatile ("int $0x80"
                      : "=a"(result)
                      : "a"(number), "b"(a), "c"(b), "d"(c)
                      : "memory");
    return result;
}
#endif

static int qnq_pdesk_call(struct qnq_pdesk_call *call)
{
    return qnq_syscall3(SYS_PDESK, (uintptr_t)call, 0, 0);
}

static unsigned int qnq_cstrlen(const char *text)
{
    unsigned int length = 0;
    if (!text) return 0;
    while (text[length]) length++;
    return length;
}

/* ------------------------------------------------------------------ */
/* System calls                                                       */
/* ------------------------------------------------------------------ */

/* Perfix console fonts (VGA, pterm, PDesk) are CP866.  QnQ text is UTF-8, so
 * console writes are converted on the fly.  Incomplete UTF-8 sequences are
 * carried over to the next write (plibc flushes stdio in chunks). */
static unsigned char qnq_utf8_carry[3];
static int qnq_utf8_carry_length;

static char qnq_to_cp866(unsigned int code)
{
    if (code == 0x0401u) return (char)0xF0;      /* Ё */
    if (code == 0x0451u) return (char)0xF1;      /* ё */
    if (code >= 0x0410u && code <= 0x043Fu) {    /* А..п */
        return (char)(0x80u + (code - 0x0410u));
    }
    if (code >= 0x0440u && code <= 0x044Fu) {    /* р..я */
        return (char)(0xE0u + (code - 0x0440u));
    }
    return '?';
}

/* Converts and writes one console chunk; returns the number of input bytes
 * consumed (always `count`, the tail stays in the carry buffer). */
static int qnq_console_write(int fd, const char *data, size_t count)
{
    char out[256];
    int used = 0;
    size_t index = 0;

    while (index < count) {
        unsigned char byte = (unsigned char)data[index++];
        unsigned int code;
        int needed;

        if (qnq_utf8_carry_length == 0) {
            if (byte < 0x80u) {
                out[used++] = (char)byte;
                goto flush_if_needed;
            }
            qnq_utf8_carry[0] = byte;
            qnq_utf8_carry_length = 1;
            continue;
        }

        qnq_utf8_carry[qnq_utf8_carry_length++] = byte;

        if ((qnq_utf8_carry[0] & 0xE0u) == 0xC0u) {
            needed = 2;
        } else if ((qnq_utf8_carry[0] & 0xF0u) == 0xE0u) {
            needed = 3;
        } else {
            /* Unsupported lead byte: emit a placeholder and restart. */
            out[used++] = '?';
            qnq_utf8_carry_length = 0;
            goto flush_if_needed;
        }

        if (qnq_utf8_carry_length < needed) continue;

        if (needed == 2) {
            code = ((uintptr_t)(qnq_utf8_carry[0] & 0x1Fu) << 6) |
                   (qnq_utf8_carry[1] & 0x3Fu);
        } else {
            code = ((uintptr_t)(qnq_utf8_carry[0] & 0x0Fu) << 12) |
                   ((uintptr_t)(qnq_utf8_carry[1] & 0x3Fu) << 6) |
                   (qnq_utf8_carry[2] & 0x3Fu);
        }
        out[used++] = qnq_to_cp866(code);
        qnq_utf8_carry_length = 0;

flush_if_needed:
        if (used >= (int)sizeof(out)) {
            qnq_syscall3(SYS_WRITE, (uintptr_t)fd, (uintptr_t)out,
                         (uintptr_t)used);
            used = 0;
        }
    }

    if (used > 0) {
        qnq_syscall3(SYS_WRITE, (uintptr_t)fd, (uintptr_t)out,
                     (uintptr_t)used);
    }
    return (int)count;
}

int write(int fd, const void *buffer, size_t count)
{
#ifdef QNQ_PERFIX_GUI
    if (fd == 1 || fd == 2) {
        qnq_gui_write((const char *)buffer, (uintptr_t)count);
        return (int)count;
    }
#endif
    if (fd == 1 || fd == 2) {
        return qnq_console_write(fd, (const char *)buffer, count);
    }
    return qnq_syscall3(SYS_WRITE, (uintptr_t)fd, (uintptr_t)buffer,
                        (uintptr_t)count);
}

int read(int fd, void *buffer, size_t count)
{
    return qnq_syscall3(SYS_READ, (uintptr_t)fd, (uintptr_t)buffer,
                        (uintptr_t)count);
}

int open(const char *path, int flags, int mode)
{
    return qnq_syscall3(SYS_OPEN, (uintptr_t)path, (uintptr_t)flags,
                        (uintptr_t)mode);
}

int close(int fd)
{
    return qnq_syscall3(SYS_CLOSE, (uintptr_t)fd, 0, 0);
}

long lseek(int fd, long offset, int whence)
{
    return (long)qnq_syscall3(SYS_LSEEK, (uintptr_t)fd,
                              (uintptr_t)offset, (uintptr_t)whence);
}

void *brk(void *address)
{
    return (void *)qnq_syscall3(SYS_BRK, (uintptr_t)address, 0, 0);
}

void _exit(int code)
{
    qnq_syscall3(SYS_EXIT, (uintptr_t)code, 0, 0);
    for (;;) { }
}

void exit(int code)
{
    _exit(code);
}

void abort(void)
{
    _exit(127);
}

/* plibc declares `extern int errno`. */
int errno;

/* 64-bit division helpers normally supplied by compiler-rt. */
extern unsigned long long __udivmoddi4(unsigned long long numerator,
                                       unsigned long long denominator,
                                       unsigned long long *remainder);

unsigned long long __udivdi3(unsigned long long a, unsigned long long b)
{
    return __udivmoddi4(a, b, 0);
}

unsigned long long __umoddi3(unsigned long long a, unsigned long long b)
{
    unsigned long long remainder = 0;
    __udivmoddi4(a, b, &remainder);
    return remainder;
}

long long __divdi3(long long a, long long b)
{
    int negative = (a < 0) != (b < 0);
    unsigned long long ua = a < 0 ? -(unsigned long long)a : (unsigned long long)a;
    unsigned long long ub = b < 0 ? -(unsigned long long)b : (unsigned long long)b;
    unsigned long long quotient = __udivdi3(ua, ub);
    return negative ? -(long long)quotient : (long long)quotient;
}

long long __moddi3(long long a, long long b)
{
    int negative = a < 0;
    unsigned long long ua = a < 0 ? -(unsigned long long)a : (unsigned long long)a;
    unsigned long long ub = b < 0 ? -(unsigned long long)b : (unsigned long long)b;
    unsigned long long remainder = __umoddi3(ua, ub);
    return negative ? -(long long)remainder : (long long)remainder;
}

/* ------------------------------------------------------------------ */
/* Memory                                                             */
/* ------------------------------------------------------------------ */

static unsigned char *qnq_alloc_ptr;
static unsigned char *qnq_alloc_end;

void *malloc(size_t size)
{
    size_t aligned;
    unsigned char *result;

    if (!qnq_alloc_ptr) {
        qnq_alloc_ptr = (unsigned char *)brk((void *)0);
        qnq_alloc_end = qnq_alloc_ptr;
    }

    aligned = (size + 15u) & ~(size_t)15u;
    if (qnq_alloc_ptr + aligned > qnq_alloc_end) {
        unsigned char *wanted = qnq_alloc_ptr + aligned + 65536u;
        if (brk(wanted) != wanted) {
            return 0;
        }
        qnq_alloc_end = wanted;
    }
    result = qnq_alloc_ptr;
    qnq_alloc_ptr += aligned;
    return result;
}

void free(void *pointer)
{
    (void)pointer; /* bump allocator: a program is a short-lived process */
}

void *calloc(size_t count, size_t size)
{
    size_t total = count * size;
    void *result = malloc(total);
    if (result) {
        unsigned char *bytes = (unsigned char *)result;
        size_t index;
        for (index = 0; index < total; index++) bytes[index] = 0;
    }
    return result;
}

void *realloc(void *pointer, size_t size)
{
    void *result = malloc(size);
    if (result && pointer) {
        unsigned char *dst = (unsigned char *)result;
        const unsigned char *src = (const unsigned char *)pointer;
        size_t index;
        for (index = 0; index < size; index++) dst[index] = src[index];
    }
    return result;
}

/* ------------------------------------------------------------------ */
/* Strings (plibc implements these in Rust, our port cannot)          */
/* ------------------------------------------------------------------ */

size_t strlen(const char *text)
{
    size_t length = 0;
    while (text[length]) length++;
    return length;
}

int strcmp(const char *left, const char *right)
{
    while (*left && *left == *right) {
        left++;
        right++;
    }
    return (unsigned char)*left - (unsigned char)*right;
}

int strncmp(const char *left, const char *right, size_t count)
{
    while (count && *left && *left == *right) {
        left++;
        right++;
        count--;
    }
    return count ? (unsigned char)*left - (unsigned char)*right : 0;
}

char *strchr(const char *text, int character)
{
    for (; *text; text++) {
        if ((unsigned char)*text == (unsigned char)character) {
            return (char *)text;
        }
    }
    return (unsigned char)character == 0 ? (char *)text : 0;
}

char *strrchr(const char *text, int character)
{
    const char *last = 0;
    for (; *text; text++) {
        if ((unsigned char)*text == (unsigned char)character) last = text;
    }
    return (unsigned char)character == 0 ? (char *)text : (char *)last;
}

char *strcpy(char *destination, const char *source)
{
    char *result = destination;
    while ((*destination++ = *source++) != 0) { }
    return result;
}

char *strcat(char *destination, const char *source)
{
    strcpy(destination + strlen(destination), source);
    return destination;
}

void *memcpy(void *destination, const void *source, size_t count)
{
    unsigned char *dst = (unsigned char *)destination;
    const unsigned char *src = (const unsigned char *)source;
    while (count--) *dst++ = *src++;
    return destination;
}

void *memmove(void *destination, const void *source, size_t count)
{
    unsigned char *dst = (unsigned char *)destination;
    const unsigned char *src = (const unsigned char *)source;

    if (dst < src) {
        while (count--) *dst++ = *src++;
    } else {
        dst += count;
        src += count;
        while (count--) *--dst = *--src;
    }
    return destination;
}

void *memset(void *destination, int value, size_t count)
{
    unsigned char *dst = (unsigned char *)destination;
    while (count--) *dst++ = (unsigned char)value;
    return destination;
}

int memcmp(const void *left, const void *right, size_t count)
{
    const unsigned char *a = (const unsigned char *)left;
    const unsigned char *b = (const unsigned char *)right;
    while (count--) {
        if (*a != *b) return *a - *b;
        a++;
        b++;
    }
    return 0;
}

/* ------------------------------------------------------------------ */
/* PDesk SDK (pdesk.h)                                                */
/* ------------------------------------------------------------------ */

static void qnq_call_text(struct qnq_pdesk_call *call, const char *text)
{
    call->ptr = (uintptr_t)text;
    call->len = qnq_cstrlen(text);
}

int pdesk_window_create(int x, int y, int width, int height, const char *title)
{
    struct qnq_pdesk_call call;
    call.op = PDESK_OP_WINDOW_CREATE;
    call.x = x;
    call.y = y;
    call.w = width;
    call.h = height;
    call.color = 0;
    call.color2 = 0;
    call.flags = 0;
    qnq_call_text(&call, title);
    return qnq_pdesk_call(&call);
}

int pdesk_window_show(void)
{
    struct qnq_pdesk_call call;
    call.op = PDESK_OP_WINDOW_SHOW;
    call.x = call.y = call.w = call.h = 0;
    call.color = call.color2 = call.flags = 0;
    call.ptr = call.len = 0;
    return qnq_pdesk_call(&call);
}

int pdesk_window_close(void)
{
    struct qnq_pdesk_call call;
    call.op = PDESK_OP_WINDOW_CLOSE;
    call.x = call.y = call.w = call.h = 0;
    call.color = call.color2 = call.flags = 0;
    call.ptr = call.len = 0;
    return qnq_pdesk_call(&call);
}

int pdesk_begin_frame(void)
{
    struct qnq_pdesk_call call;
    call.op = PDESK_OP_BEGIN_FRAME;
    call.x = call.y = call.w = call.h = 0;
    call.color = call.color2 = call.flags = 0;
    call.ptr = call.len = 0;
    return qnq_pdesk_call(&call);
}

int pdesk_draw_text(int x, int y, unsigned int foreground,
                    unsigned int background, const char *text)
{
    struct qnq_pdesk_call call;
    call.op = PDESK_OP_DRAW_TEXT;
    call.x = x;
    call.y = y;
    call.w = call.h = 0;
    call.color = foreground;
    call.color2 = background;
    call.flags = 0;
    qnq_call_text(&call, text);
    return qnq_pdesk_call(&call);
}

int pdesk_draw_rect(int x, int y, int width, int height, unsigned int color)
{
    struct qnq_pdesk_call call;
    call.op = 9;
    call.x = x;
    call.y = y;
    call.w = width;
    call.h = height;
    call.color = color;
    call.color2 = call.flags = 0;
    call.ptr = call.len = 0;
    return qnq_pdesk_call(&call);
}

int pdesk_draw_rect_outline(int x, int y, int width, int height,
                            unsigned int color)
{
    struct qnq_pdesk_call call;
    call.op = 10;
    call.x = x;
    call.y = y;
    call.w = width;
    call.h = height;
    call.color = color;
    call.color2 = call.flags = 0;
    call.ptr = call.len = 0;
    return qnq_pdesk_call(&call);
}

int pdesk_event_poll(pdesk_event *event, unsigned int timeout_ms)
{
    struct qnq_pdesk_call call;
    call.op = PDESK_OP_EVENT_POLL;
    call.x = call.y = call.w = call.h = 0;
    call.color = call.color2 = call.flags = 0;
    call.ptr = (uintptr_t)event;
    call.len = timeout_ms;
    return qnq_pdesk_call(&call);
}

int pdesk_screen_width(void)
{
    struct qnq_pdesk_call call;
    call.op = PDESK_OP_QUERY_SCREEN;
    call.x = 1;
    call.y = call.w = call.h = 0;
    call.color = call.color2 = call.flags = 0;
    call.ptr = call.len = 0;
    return qnq_pdesk_call(&call);
}

int pdesk_screen_height(void)
{
    struct qnq_pdesk_call call;
    call.op = PDESK_OP_QUERY_SCREEN;
    call.x = 2;
    call.y = call.w = call.h = 0;
    call.color = call.color2 = call.flags = 0;
    call.ptr = call.len = 0;
    return qnq_pdesk_call(&call);
}

/* ------------------------------------------------------------------ */
/* Entry point                                                        */
/* ------------------------------------------------------------------ */

/* Command line, available to QnQ 2.2 programs (ArgCount/Arg) and to plain-C
 * tools built with this runtime. */
int qnq_argc;
char **qnq_argv;

#ifndef QNQ_PERFIX_HOST
void _start(void)
{
    unsigned int stack;
    int code;

    __asm__ volatile ("movl %%esp, %0" : "=r"(stack));
    qnq_argc = *(int *)stack;
    qnq_argv = (char **)(stack + 4);

#ifdef QNQ_PERFIX_GUI
    qnq_gui_init();
#endif

    code = main(qnq_argc, qnq_argv);

#ifdef QNQ_PERFIX_GUI
    code = qnq_gui_finish(code);
#endif

    _exit(code);
}
#endif
