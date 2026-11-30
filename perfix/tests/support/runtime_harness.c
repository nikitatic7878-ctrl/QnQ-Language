/* Host harness for perfix/qnq_perfix.c built with -DQNQ_PERFIX_HOST.
 *
 * The runtime is freestanding i686 code: its syscall shim passes pointers as
 * `unsigned int` (32-bit int 0x80 ABI).  On the 64-bit host that truncates
 * stack pointers, so run_tests.py generates a copy of qnq_perfix.c with the
 * pointer-width casts widened to uintptr_t (the conversion/allocation/string
 * logic itself is unchanged); see run_tests.py for the exact edits.  This
 * harness provides the `qnq_host_syscall` hook and the missing compiler-rt
 * helper `__udivmoddi4`.
 *
 * Modes (argv[1]):
 *   utf8      — UTF-8 -> CP866 console writes, including a sequence split
 *               across two write() calls and an unsupported lead byte
 *   strings   — strlen/strcmp/strncmp/strchr/strrchr/strcpy/strcat/
 *               memcpy/memmove/memset/memcmp
 *   alloc     — malloc/calloc/realloc/free/brk (bump allocator)
 *   div       — __udivdi3/__umoddi3/__divdi3/__moddi3
 *   exit      — exit(7) via the syscall 1 path
 *   _exit     — _exit(9) via the syscall 1 path
 *
 * Exit code 0 means all checks passed; the process prints "FAIL: ..." lines
 * for every failed check (parsed by run_tests.py).
 */

#include <stdio.h>
#include <stdint.h>
#include <windows.h>

/* Runtime entry points (defined in the generated qnq_perfix host copy). */
extern int write(int fd, const void *buffer, size_t count);
extern void *malloc(size_t size);
extern void *calloc(size_t count, size_t size);
extern void *realloc(void *pointer, size_t size);
extern void free(void *pointer);
extern void *brk(void *address);
extern size_t strlen(const char *text);
extern int strcmp(const char *left, const char *right);
extern int strncmp(const char *left, const char *right, size_t count);
extern char *strchr(const char *text, int character);
extern char *strrchr(const char *text, int character);
extern char *strcpy(char *destination, const char *source);
extern char *strcat(char *destination, const char *source);
extern void *memcpy(void *destination, const void *source, size_t count);
extern void *memmove(void *destination, const void *source, size_t count);
extern void *memset(void *destination, int value, size_t count);
extern int memcmp(const void *left, const void *right, size_t count);
extern unsigned long long __udivdi3(unsigned long long a, unsigned long long b);
extern unsigned long long __umoddi3(unsigned long long a, unsigned long long b);
extern long long __divdi3(long long a, long long b);
extern long long __moddi3(long long a, long long b);
extern void exit(int code);
extern void _exit(int code);

/* compiler-rt normally provides this; x86_64 host division is native, so a
 * plain C implementation is enough and keeps the test self-contained. */
unsigned long long __udivmoddi4(unsigned long long numerator,
                                unsigned long long denominator,
                                unsigned long long *remainder)
{
    if (remainder) *remainder = denominator ? (numerator % denominator) : 0;
    return denominator ? (numerator / denominator) : 0;
}

/* ------------------------------------------------------------------ */
/* Syscall hook                                                       */
/* ------------------------------------------------------------------ */

#define SYS_EXIT  1
#define SYS_WRITE 4
#define SYS_BRK   45

#define CAPTURE_CAPACITY (1u << 20)
static unsigned char capture[CAPTURE_CAPACITY];
static size_t capture_length = 0;

#define ARENA_SIZE (16u * 1024u * 1024u)
static unsigned char *arena_base = 0;
static unsigned char *arena_current = 0;

static void arena_init(void)
{
    if (arena_base) return;
    arena_base = (unsigned char *)VirtualAlloc((void *)0x20000000u, ARENA_SIZE,
                                               MEM_RESERVE | MEM_COMMIT,
                                               PAGE_READWRITE);
    if (!arena_base) {
        printf("FAIL: cannot reserve the host arena\n");
        ExitProcess(90);
    }
    arena_current = arena_base;
}

static void capture_reset(void)
{
    capture_length = 0;
}

static int capture_equals(const unsigned char *expected, size_t length)
{
    size_t index;
    if (capture_length != length) return 0;
    for (index = 0; index < length; index++) {
        if (capture[index] != expected[index]) return 0;
    }
    return 1;
}

static void capture_hex(const char *label)
{
    size_t index;
    printf("%s=[", label);
    for (index = 0; index < capture_length; index++) {
        printf("%s%02X", index ? " " : "", capture[index]);
    }
    printf("]\n");
}

int qnq_host_syscall(unsigned int number, uintptr_t a, uintptr_t b, uintptr_t c)
{
    if (number == SYS_WRITE) {
        if (a == 1 || a == 2) {
            const unsigned char *source = (const unsigned char *)b;
            size_t count = (size_t)c;
            size_t index;
            for (index = 0; index < count; index++) {
                if (capture_length < CAPTURE_CAPACITY) {
                    capture[capture_length++] = source[index];
                }
            }
        }
        return (int)c;
    }
    if (number == SYS_BRK) {
        uintptr_t wanted;
        uintptr_t start;
        uintptr_t end;
        arena_init();
        start = (uintptr_t)arena_base;
        end = start + ARENA_SIZE;
        wanted = a;
        if (wanted == 0) return (int)(intptr_t)arena_current;
        if (wanted >= start && wanted <= end) {
            arena_current = (unsigned char *)wanted;
        }
        return (int)(intptr_t)arena_current;
    }
    if (number == SYS_EXIT) {
        fflush(NULL);
        ExitProcess((UINT)a);
    }
    return -1;
}

/* ------------------------------------------------------------------ */
/* Helpers that do not use the functions under test                   */
/* ------------------------------------------------------------------ */

static int failures = 0;

#define EXPECT(condition, message)                                           \
    do {                                                                     \
        if (!(condition)) {                                                  \
            failures++;                                                      \
            printf("FAIL: %s\n", (message));                                 \
        }                                                                    \
    } while (0)

static int same_text(const char *left, const char *right)
{
    size_t index = 0;
    while (left[index] && left[index] == right[index]) index++;
    return left[index] == right[index];
}

static int bytes_zero(const unsigned char *data, size_t length)
{
    size_t index;
    for (index = 0; index < length; index++) {
        if (data[index] != 0) return 0;
    }
    return 1;
}

static int bytes_equal(const void *left, const void *right, size_t length)
{
    const unsigned char *a = (const unsigned char *)left;
    const unsigned char *b = (const unsigned char *)right;
    size_t index;
    for (index = 0; index < length; index++) {
        if (a[index] != b[index]) return 0;
    }
    return 1;
}

/* ------------------------------------------------------------------ */
/* utf8 mode                                                          */
/* ------------------------------------------------------------------ */

/* "Привет, QnQ!\n" in UTF-8. */
static const unsigned char utf8_privet[] = {
    0xD0, 0x9F, 0xD1, 0x80, 0xD0, 0xB8, 0xD0, 0xB2, 0xD0, 0xB5, 0xD1, 0x82,
    0x2C, 0x20, 0x51, 0x6E, 0x51, 0x21, 0x0A
};

/* Same text in CP866. */
static const unsigned char cp866_privet[] = {
    0x8F, 0xE0, 0xA8, 0xA2, 0xA5, 0xE2, 0x2C, 0x20, 0x51, 0x6E, 0x51, 0x21,
    0x0A
};

static const unsigned char utf8_cyrillic_pair[] = { 0xD1, 0x80 }; /* р */

static int mode_utf8(void)
{
    static const unsigned char ascii[] = "Hello, QnQ!";
    static const unsigned char cp866_ascii[] = "Hello, QnQ!";
    /* "р" split between two write() calls, then "ивет,..." */
    static const unsigned char cp866_r[] = { 0xE0 };

    capture_reset();
    write(1, utf8_privet, sizeof(utf8_privet));
    EXPECT(capture_equals(cp866_privet, sizeof(cp866_privet)),
           "UTF-8 Cyrillic converted to CP866 on fd 1");
    if (!capture_equals(cp866_privet, sizeof(cp866_privet))) {
        capture_hex("cp866_full");
    }

    capture_reset();
    write(1, utf8_cyrillic_pair, 1); /* lead byte D1 */
    write(1, utf8_cyrillic_pair + 1, 1); /* continuation byte 80 */
    EXPECT(capture_equals(cp866_r, sizeof(cp866_r)),
           "UTF-8 sequence split across two writes is reassembled");
    if (!capture_equals(cp866_r, sizeof(cp866_r))) {
        capture_hex("cp866_split");
    }

    capture_reset();
    write(2, ascii, sizeof(ascii) - 1);
    EXPECT(capture_equals(cp866_ascii, sizeof(cp866_ascii) - 1),
           "ASCII passes through unchanged");

    capture_reset();
    {
        static const unsigned char bad[] = { 0xFF, 'A' };
        static const unsigned char expected[] = { '?', 'B' };
        write(1, bad, sizeof(bad)); /* unsupported lead byte -> '?' */
        write(1, "B", 1);
        EXPECT(capture_equals(expected, sizeof(expected)),
               "unsupported UTF-8 lead byte becomes '?'");
        if (!capture_equals(expected, sizeof(expected))) {
            capture_hex("cp866_bad");
        }
    }

    return failures ? 1 : 0;
}

/* ------------------------------------------------------------------ */
/* strings mode                                                       */
/* ------------------------------------------------------------------ */

/* Volatile pointers defeat builtin folding / inlining. */
static size_t (*volatile fn_strlen)(const char *);
static int (*volatile fn_strcmp)(const char *, const char *);
static int (*volatile fn_strncmp)(const char *, const char *, size_t);
static char *(*volatile fn_strchr)(const char *, int);
static char *(*volatile fn_strrchr)(const char *, int);
static char *(*volatile fn_strcpy)(char *, const char *);
static char *(*volatile fn_strcat)(char *, const char *);
static void *(*volatile fn_memcpy)(void *, const void *, size_t);
static void *(*volatile fn_memmove)(void *, const void *, size_t);
static void *(*volatile fn_memset)(void *, int, size_t);
static int (*volatile fn_memcmp)(const void *, const void *, size_t);

static int mode_strings(void)
{
    char buffer[64];
    char left[8];
    char right[8];
    static const char *word = "hello";

    fn_strlen = strlen;
    fn_strcmp = strcmp;
    fn_strncmp = strncmp;
    fn_strchr = strchr;
    fn_strrchr = strrchr;
    fn_strcpy = strcpy;
    fn_strcat = strcat;
    fn_memcpy = memcpy;
    fn_memmove = memmove;
    fn_memset = memset;
    fn_memcmp = memcmp;

    EXPECT(fn_strlen("") == 0, "strlen of empty string is 0");
    EXPECT(fn_strlen(word) == 5, "strlen hello is 5");
    EXPECT(fn_strlen("\xD0\xBF\xD1\x80\xD0\xB8\xD0\xB2\xD0\xB5\xD1\x82") == 12,
           "strlen counts UTF-8 bytes");

    EXPECT(fn_strcmp("abc", "abc") == 0, "strcmp equal");
    EXPECT(fn_strcmp("abc", "abd") < 0, "strcmp less");
    EXPECT(fn_strcmp("abd", "abc") > 0, "strcmp greater");
    EXPECT(fn_strcmp("", "") == 0, "strcmp empty equal");
    EXPECT(fn_strcmp("a", "ab") < 0, "strcmp prefix is less");

    EXPECT(fn_strncmp("abcdef", "abcxyz", 3) == 0, "strncmp prefix equal");
    EXPECT(fn_strncmp("abcdef", "abcxyz", 4) < 0, "strncmp difference");

    EXPECT(fn_strchr(word, 'l') == word + 2, "strchr finds first l");
    EXPECT(fn_strchr(word, 'z') == 0, "strchr missing returns NULL");
    EXPECT(fn_strchr(word, 0) == word + 5, "strchr NUL returns terminator");
    EXPECT(fn_strrchr(word, 'l') == word + 3, "strrchr finds last l");
    EXPECT(fn_strrchr(word, 'z') == 0, "strrchr missing returns NULL");

    fn_strcpy(buffer, "ab");
    EXPECT(fn_strcmp(buffer, "ab") == 0, "strcpy copies");
    fn_strcat(buffer, "cd");
    EXPECT(fn_strcmp(buffer, "abcd") == 0, "strcat appends");

    fn_memcpy(left, "abc", 4);
    EXPECT(fn_memcmp(left, "abc", 4) == 0, "memcpy copies bytes");

    fn_memset(left, 'x', 3);
    left[3] = 0;
    EXPECT(fn_strcmp(left, "xxx") == 0, "memset fills bytes");

    fn_strcpy(buffer, "abcdef");
    fn_memmove(buffer + 2, buffer, 4);
    EXPECT(fn_memcmp(buffer, "ababcd", 7) == 0, "memmove overlapping forward");
    fn_memmove(buffer, buffer + 2, 4);
    EXPECT(fn_memcmp(buffer, "abcdcd", 7) == 0, "memmove overlapping backward");

    fn_strcpy(left, "abc");
    fn_strcpy(right, "abd");
    EXPECT(fn_memcmp(left, right, 2) == 0, "memcmp equal prefix");
    EXPECT(fn_memcmp(left, right, 3) < 0, "memcmp difference sign");

    return failures ? 1 : 0;
}

/* ------------------------------------------------------------------ */
/* alloc mode                                                         */
/* ------------------------------------------------------------------ */

static int mode_alloc(void)
{
    unsigned char pattern[16];
    unsigned char *first;
    unsigned char *second;
    unsigned char *zeroed;
    unsigned char *grown;
    unsigned char *after_free;
    void *current_break;
    int index;

    arena_init();

    first = (unsigned char *)malloc(16);
    EXPECT(first != 0, "malloc(16) is not NULL");
    if (!first) return 1;
    EXPECT(((uintptr_t)first % 16) == 0, "malloc returns 16-byte aligned memory");
    for (index = 0; index < 16; index++) {
        pattern[index] = (unsigned char)(0xA0 + index);
        first[index] = pattern[index];
    }

    second = (unsigned char *)malloc(16);
    EXPECT(second != 0, "second malloc(16) is not NULL");
    EXPECT(second != first, "malloc returns distinct blocks");
    EXPECT((uintptr_t)second >= (uintptr_t)first + 16,
           "bump allocator does not overlap blocks");

    zeroed = (unsigned char *)calloc(4, 4);
    EXPECT(zeroed != 0, "calloc(4, 4) is not NULL");
    EXPECT(bytes_zero(zeroed, 16), "calloc zeroes the block");

    grown = (unsigned char *)realloc(first, 64);
    EXPECT(grown != 0, "realloc returns a block");
    EXPECT(bytes_equal(grown, pattern, 16),
           "realloc preserves the original contents");

    free(second);
    after_free = (unsigned char *)malloc(8);
    EXPECT(after_free != 0, "malloc still works after free");

    current_break = brk((void *)0);
    EXPECT(current_break != 0, "brk(0) reports the current break");
    EXPECT((uintptr_t)current_break < 0x80000000u,
           "host arena is inside the 32-bit syscall address range");

    return failures ? 1 : 0;
}

/* ------------------------------------------------------------------ */
/* div mode                                                           */
/* ------------------------------------------------------------------ */

static int mode_div(void)
{
    EXPECT(__udivdi3(1000ULL, 7ULL) == 142ULL, "__udivdi3 1000/7");
    EXPECT(__umoddi3(1000ULL, 7ULL) == 6ULL, "__umoddi3 1000%7");
    EXPECT(__udivdi3(0xFFFFFFFFFFFFFFFFULL, 0x100000000ULL) == 0xFFFFFFFFULL,
           "__udivdi3 (2^64-1)/2^32");
    EXPECT(__umoddi3(0xFFFFFFFFFFFFFFFFULL, 0x100000000ULL) == 0xFFFFFFFFULL,
           "__umoddi3 (2^64-1)%2^32");
    EXPECT(__udivdi3(123456789012345ULL, 1000ULL) == 123456789012ULL,
           "__udivdi3 large quotient");
    EXPECT(__umoddi3(123456789012345ULL, 1000ULL) == 345ULL,
           "__umoddi3 large remainder");
    return failures ? 1 : 0;
}

/* Signed 64-bit helpers: C semantics truncate toward zero (-100/7 == -14,
 * -100%7 == -2).  These are extra checks beyond the required unsigned pair. */
static int mode_div_signed(void)
{
    EXPECT(__divdi3(-100LL, 7LL) == -14LL, "__divdi3 signed quotient");
    EXPECT(__moddi3(-100LL, 7LL) == -2LL, "__moddi3 signed remainder");
    EXPECT(__divdi3(100LL, -7LL) == -14LL, "__divdi3 negative divisor");
    EXPECT(__moddi3(100LL, -7LL) == 2LL, "__moddi3 negative divisor");
    return failures ? 1 : 0;
}

/* ------------------------------------------------------------------ */
/* exit modes                                                         */
/* ------------------------------------------------------------------ */

static int mode_exit(void)
{
    printf("EXIT_VIA_RUNTIME\n");
    fflush(stdout);
    exit(7);
    return 0; /* unreachable */
}

static int mode_underscore_exit(void)
{
    printf("EXIT_VIA__EXIT\n");
    fflush(stdout);
    _exit(9);
    return 0; /* unreachable */
}

/* ------------------------------------------------------------------ */

int main(int argc, char **argv)
{
    const char *mode = (argc > 1) ? argv[1] : "utf8";

    arena_init();

    if (same_text(mode, "utf8")) return mode_utf8();
    if (same_text(mode, "strings")) return mode_strings();
    if (same_text(mode, "alloc")) return mode_alloc();
    if (same_text(mode, "div")) return mode_div();
    if (same_text(mode, "div_signed")) return mode_div_signed();
    if (same_text(mode, "exit")) return mode_exit();
    if (same_text(mode, "_exit")) return mode_underscore_exit();

    printf("FAIL: unknown harness mode %s\n", mode);
    return 2;
}
