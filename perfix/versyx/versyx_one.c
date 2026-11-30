/* QnQ Versyx One — текстовый редактор QnQ для Perfix (PDesk).
 *
 * Полноценное окно PDesk: набор текста, стрелки, Home/End, PgUp/PgDn,
 * Backspace/Delete, Ctrl+S (сохранить), Ctrl+R (перечитать), Ctrl+Q (выход
 * без сохранения), Esc (сохранить и выйти).  Файлы хранятся в UTF-8, как
 * того требует компилятор QnQ; в памяти редактор держит CP866 (кодировка
 * клавиатуры и шрифта Perfix) и перекодирует на границах файла.
 *
 * Собирается perfix/build.py --editor и кладётся в /apps/versyx.
 * Лицензия: GPL-3.0.
 */

#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#ifdef VERSYX_HOST
#  include <stdlib.h>
#endif

#include "pdesk.h"

#ifndef VERSYX_HOST
#  include <sys/stat.h>
#endif

#define VERSYX_CAPACITY 32768
#define VERSYX_RAW_CAPACITY 65536
#define VERSYX_CHAR_WIDTH 8
#define VERSYX_LINE_HEIGHT 16
#define VERSYX_MARGIN 12
#define VERSYX_HEADER 30
#define VERSYX_FOOTER 44

#ifndef VERSYX_PATH
#  define VERSYX_PATH "/apps/versyx/main.qnq"
#endif

#ifndef VERSYX_HOST
extern int qnq_argc;
extern char **qnq_argv;
#endif

static char versyx_text[VERSYX_CAPACITY];
static int versyx_length;
static int versyx_cursor;
static int versyx_modified;
static int versyx_running = 1;
static int versyx_scroll_line;
static int versyx_scroll_col;
static int versyx_width = 820;
static int versyx_height = 560;
static char versyx_path[256];
static char versyx_status[192];
static char versyx_line[VERSYX_CAPACITY / 8];

static const unsigned int color_background = 0x000b1218u;
static const unsigned int color_panel = 0x00131f2au;
static const unsigned int color_header = 0x001b2c3cu;
static const unsigned int color_text = 0x00e6eef6u;
static const unsigned int color_dim = 0x008fa3b8u;
static const unsigned int color_accent = 0x004ec1ffu;
static const unsigned int color_cursor_line = 0x00162733u;
static const unsigned int color_warn = 0x00ffcc66u;

/* ------------------------------------------------------------------ */
/* UTF-8 <-> CP866                                                    */
/* ------------------------------------------------------------------ */

static int versyx_cp866_unicode(unsigned char byte)
{
    if (byte < 0x80u) return byte;
    if (byte == 0xF0u) return 0x0401;            /* Ё */
    if (byte == 0xF1u) return 0x0451;            /* ё */
    if (byte >= 0x80u && byte <= 0xAFu) return 0x0410 + (byte - 0x80u);
    if (byte >= 0xE0u && byte <= 0xEFu) return 0x0440 + (byte - 0xE0u);
    return '?';
}

static unsigned char versyx_unicode_cp866(unsigned int code)
{
    if (code < 0x80u) return (unsigned char)code;
    if (code == 0x0401u) return 0xF0u;
    if (code == 0x0451u) return 0xF1u;
    if (code >= 0x0410u && code <= 0x043Fu) return (unsigned char)(0x80u + (code - 0x0410u));
    if (code >= 0x0440u && code <= 0x044Fu) return (unsigned char)(0xE0u + (code - 0x0440u));
    return '?';
}

/* UTF-8 -> CP866 in place-like buffer; returns byte count. */
static int versyx_utf8_to_cp866(const char *source, char *destination, int capacity)
{
    const unsigned char *s = (const unsigned char *)source;
    int length = 0;

    while (*s && length < capacity) {
        unsigned int code = *s;
        if (code < 0x80u) {
            destination[length++] = (char)code;
            s++;
        } else if ((code & 0xE0u) == 0xC0u && s[1]) {
            code = ((code & 0x1Fu) << 6) | (s[1] & 0x3Fu);
            destination[length++] = (char)versyx_unicode_cp866(code);
            s += 2;
        } else if ((code & 0xF0u) == 0xE0u && s[1] && s[2]) {
            code = ((code & 0x0Fu) << 12) | ((s[1] & 0x3Fu) << 6) |
                   (s[2] & 0x3Fu);
            destination[length++] = (char)versyx_unicode_cp866(code);
            s += 3;
        } else {
            destination[length++] = '?';
            s++;
        }
    }
    destination[length] = 0;
    return length;
}

static void versyx_cp866_to_utf8(char byte, char *out, int *used)
{
    int code = versyx_cp866_unicode((unsigned char)byte);
    if (code < 0x80) {
        out[(*used)++] = (char)code;
    } else if (code < 0x800) {
        out[(*used)++] = (char)(0xC0u | (code >> 6));
        out[(*used)++] = (char)(0x80u | (code & 0x3Fu));
    } else {
        out[(*used)++] = (char)(0xE0u | (code >> 12));
        out[(*used)++] = (char)(0x80u | ((code >> 6) & 0x3Fu));
        out[(*used)++] = (char)(0x80u | (code & 0x3Fu));
    }
}

/* ------------------------------------------------------------------ */
/* Text buffer                                                        */
/* ------------------------------------------------------------------ */

static int versyx_line_start(int position)
{
    if (position > versyx_length) position = versyx_length;
    while (position > 0 && versyx_text[position - 1] != '\n') position--;
    return position;
}

static int versyx_line_end(int position)
{
    while (position < versyx_length && versyx_text[position] != '\n') position++;
    return position;
}

static int versyx_line_index(int position)
{
    int index = 0;
    int cursor;
    for (cursor = 0; cursor < position && cursor < versyx_length; cursor++) {
        if (versyx_text[cursor] == '\n') index++;
    }
    return index;
}

static void versyx_move_to_line(int line, int column)
{
    int position = 0;
    int current = 0;
    int end;

    while (current < line && position < versyx_length) {
        if (versyx_text[position] == '\n') current++;
        position++;
    }
    end = versyx_line_end(position);
    if (position + column > end) column = end - position;
    versyx_cursor = position + column;
}

static void versyx_insert(char byte)
{
    if (versyx_length >= VERSYX_CAPACITY - 1) {
        strcpy(versyx_status, "Буфер заполнен: 32 КБ");
        return;
    }
    memmove(versyx_text + versyx_cursor + 1, versyx_text + versyx_cursor,
            (size_t)(versyx_length - versyx_cursor));
    versyx_text[versyx_cursor] = byte;
    versyx_cursor++;
    versyx_length++;
    versyx_modified = 1;
}

static void versyx_delete_back(void)
{
    if (versyx_cursor <= 0) return;
    memmove(versyx_text + versyx_cursor - 1, versyx_text + versyx_cursor,
            (size_t)(versyx_length - versyx_cursor));
    versyx_cursor--;
    versyx_length--;
    versyx_modified = 1;
}

static void versyx_delete_forward(void)
{
    if (versyx_cursor >= versyx_length) return;
    memmove(versyx_text + versyx_cursor, versyx_text + versyx_cursor + 1,
            (size_t)(versyx_length - versyx_cursor - 1));
    versyx_length--;
    versyx_modified = 1;
}

/* ------------------------------------------------------------------ */
/* Files                                                              */
/* ------------------------------------------------------------------ */

static int versyx_load(void)
{
    FILE *file;
    static unsigned char raw[VERSYX_RAW_CAPACITY];
    size_t size;
    size_t index = 0;
    int length = 0;

    file = fopen(versyx_path, "rb");
    if (!file) {
        versyx_length = 0;
        versyx_cursor = 0;
        versyx_modified = 0;
        strcpy(versyx_status, "Новый файл — сохраните Ctrl+S");
        return 0;
    }

    size = fread(raw, 1, sizeof(raw), file);
    fclose(file);

    while (index < size && length < VERSYX_CAPACITY - 1) {
        unsigned char byte = raw[index++];
        if (byte < 0x80u) {
            versyx_text[length++] = (char)byte;
        } else if ((byte & 0xE0u) == 0xC0u && index < size) {
            unsigned int code = ((byte & 0x1Fu) << 6) | (raw[index++] & 0x3Fu);
            versyx_text[length++] = (char)versyx_unicode_cp866(code);
        } else if ((byte & 0xF0u) == 0xE0u && index + 1 < size) {
            unsigned int code = ((byte & 0x0Fu) << 12) |
                                ((raw[index] & 0x3Fu) << 6) |
                                (raw[index + 1] & 0x3Fu);
            index += 2;
            versyx_text[length++] = (char)versyx_unicode_cp866(code);
        } else {
            versyx_text[length++] = '?';
        }
    }

    versyx_length = length;
    versyx_cursor = 0;
    versyx_modified = 0;
    versyx_scroll_line = 0;
    versyx_scroll_col = 0;
    strcpy(versyx_status, "Файл загружен");
    return 0;
}

static int versyx_save(void)
{
    FILE *file;
    static char encoded[VERSYX_CAPACITY * 3];
    int used = 0;
    int index;
    size_t written;

    for (index = 0; index < versyx_length; index++) {
        versyx_cp866_to_utf8(versyx_text[index], encoded, &used);
    }

    file = fopen(versyx_path, "wb");
    if (!file) {
        strcpy(versyx_status, "Ошибка: не удалось записать файл");
        return -1;
    }
    written = fwrite(encoded, 1, (size_t)used, file);
    fclose(file);

    if ((int)written != used) {
        strcpy(versyx_status, "Ошибка записи: файл сохранён не полностью");
        return -1;
    }

    versyx_modified = 0;
    strcpy(versyx_status, "Сохранено");
    return 0;
}

/* ------------------------------------------------------------------ */
/* Drawing helpers                                                    */
/* ------------------------------------------------------------------ */

static void versyx_draw_utf8(int x, int y, unsigned int foreground,
                             unsigned int background, const char *utf8)
{
    char converted[256];
    versyx_utf8_to_cp866(utf8, converted, (int)sizeof(converted) - 1);
    pdesk_draw_text(x, y, foreground, background, converted);
}

static int versyx_append(char *buffer, int offset, const char *text)
{
    while (*text) buffer[offset++] = *text++;
    buffer[offset] = 0;
    return offset;
}

static int versyx_append_int(char *buffer, int offset, int value)
{
    char digits[12];
    int count = 0;
    unsigned int number;

    if (value < 0) {
        buffer[offset++] = '-';
        number = (unsigned int)(-value);
    } else {
        number = (unsigned int)value;
    }
    do {
        digits[count++] = (char)('0' + number % 10u);
        number /= 10u;
    } while (number && count < (int)sizeof(digits));
    while (count > 0) buffer[offset++] = digits[--count];
    buffer[offset] = 0;
    return offset;
}

/* ------------------------------------------------------------------ */
/* Rendering                                                          */
/* ------------------------------------------------------------------ */

static void versyx_render(void)
{
    int width = versyx_width;
    int height = versyx_height;
    int rows = (height - VERSYX_HEADER - VERSYX_FOOTER) / VERSYX_LINE_HEIGHT;
    int columns = (width - 2 * VERSYX_MARGIN) / VERSYX_CHAR_WIDTH;
    int cursor_line = versyx_line_index(versyx_cursor);
    int cursor_column = versyx_cursor - versyx_line_start(versyx_cursor);
    int position;
    int line;
    int row;
    int text_y = VERSYX_HEADER + 6;
    int cursor_x;
    int cursor_y;
    char header[256];
    int used = 0;
    char footer[256];

    if (rows < 1) rows = 1;
    if (columns < 16) columns = 16;

    if (cursor_line < versyx_scroll_line) versyx_scroll_line = cursor_line;
    if (cursor_line >= versyx_scroll_line + rows) {
        versyx_scroll_line = cursor_line - rows + 1;
    }
    if (cursor_column < versyx_scroll_col) versyx_scroll_col = cursor_column;
    if (cursor_column >= versyx_scroll_col + columns) {
        versyx_scroll_col = cursor_column - columns + 1;
    }

    pdesk_begin_frame();
    pdesk_draw_rect(0, 0, width, height, color_background);
    pdesk_draw_rect(0, 0, width, VERSYX_HEADER, color_header);

    used = versyx_append(header, 0, "QnQ Versyx One   ");
    used = versyx_append(header, used, versyx_path);
    if (versyx_modified) used = versyx_append(header, used, " *");
    header[used] = 0;
    versyx_draw_utf8(VERSYX_MARGIN, 7, color_accent, color_header, header);
    versyx_draw_utf8(width - VERSYX_MARGIN - 8 * 17, 7, color_dim,
                     color_header, "Perfix / PDesk SDK");

    /* Locate the first visible line. */
    position = 0;
    line = 0;
    while (line < versyx_scroll_line && position < versyx_length) {
        if (versyx_text[position] == '\n') line++;
        position++;
    }

    for (row = 0; row < rows; row++) {
        int start;
        int end;
        int count;
        int y = text_y + row * VERSYX_LINE_HEIGHT;

        if (position > versyx_length) break;

        end = position;
        while (end < versyx_length && versyx_text[end] != '\n') end++;
        start = position + versyx_scroll_col;
        if (start > end) start = end;
        count = end - start;
        if (count > columns) count = columns;
        if (count > (int)sizeof(versyx_line) - 1) count = (int)sizeof(versyx_line) - 1;
        memcpy(versyx_line, versyx_text + start, (size_t)count);
        versyx_line[count] = 0;

        if (line == cursor_line) {
            pdesk_draw_rect(VERSYX_MARGIN - 4, y - 2, width - 2 * VERSYX_MARGIN + 8,
                            VERSYX_LINE_HEIGHT, color_cursor_line);
        }
        pdesk_draw_text(VERSYX_MARGIN, y, color_text, color_background,
                        versyx_line);

        if (position >= versyx_length) break;
        position = end + 1;
        line++;
    }

    cursor_x = VERSYX_MARGIN + (cursor_column - versyx_scroll_col) * VERSYX_CHAR_WIDTH;
    cursor_y = text_y + (cursor_line - versyx_scroll_line) * VERSYX_LINE_HEIGHT;
    if (cursor_x < VERSYX_MARGIN) cursor_x = VERSYX_MARGIN;
    pdesk_draw_rect(cursor_x, cursor_y + 2, 2, 12, color_accent);

    /* Footer: status + key help. */
    pdesk_draw_rect(0, height - VERSYX_FOOTER, width, VERSYX_FOOTER, color_panel);
    used = versyx_append(footer, 0, versyx_status);
    used = versyx_append(footer, used, "    [строка ");
    used = versyx_append_int(footer, used, cursor_line + 1);
    used = versyx_append(footer, used, ", колонка ");
    used = versyx_append_int(footer, used, cursor_column + 1);
    used = versyx_append(footer, used, "]");
    versyx_draw_utf8(VERSYX_MARGIN, height - VERSYX_FOOTER + 6, color_warn,
                     color_panel, footer);
    versyx_draw_utf8(VERSYX_MARGIN, height - VERSYX_FOOTER + 24, color_dim,
                     color_panel,
                     "Ctrl+S сохранить   Ctrl+R перечитать   Ctrl+Q выход   Esc сохранить и выйти");
}

/* ------------------------------------------------------------------ */
/* Input                                                              */
/* ------------------------------------------------------------------ */

static void versyx_handle_key(int key)
{
    int line;
    int column;
    int rows = (versyx_height - VERSYX_HEADER - VERSYX_FOOTER) / VERSYX_LINE_HEIGHT;

    if (rows < 1) rows = 1;

    if (key >= 0x20 && key <= 0xFF && key != 0x7F) {
        if (key == ' ') {
            /* fall through to insert */
        }
        versyx_insert((char)key);
        return;
    }

    switch (key) {
    case 0x100: /* Enter */
        versyx_insert('\n');
        break;
    case 0x101: /* Backspace */
        versyx_delete_back();
        break;
    case 0x104: /* Delete */
        versyx_delete_forward();
        break;
    case 0x102: /* Tab */
        versyx_insert(' ');
        versyx_insert(' ');
        versyx_insert(' ');
        versyx_insert(' ');
        break;
    case 0x105: /* Home */
        versyx_cursor = versyx_line_start(versyx_cursor);
        break;
    case 0x106: /* End */
        versyx_cursor = versyx_line_end(versyx_cursor);
        break;
    case 0x107: /* Up */
        line = versyx_line_index(versyx_cursor);
        column = versyx_cursor - versyx_line_start(versyx_cursor);
        if (line > 0) versyx_move_to_line(line - 1, column);
        break;
    case 0x108: /* Down */
        line = versyx_line_index(versyx_cursor);
        column = versyx_cursor - versyx_line_start(versyx_cursor);
        if (versyx_line_end(versyx_cursor) < versyx_length) {
            versyx_move_to_line(line + 1, column);
        }
        break;
    case 0x109: /* Left */
        if (versyx_cursor > 0) versyx_cursor--;
        break;
    case 0x10A: /* Right */
        if (versyx_cursor < versyx_length) versyx_cursor++;
        break;
    case 0x10B: /* PageUp */
        line = versyx_line_index(versyx_cursor);
        column = versyx_cursor - versyx_line_start(versyx_cursor);
        if (line > rows) line -= rows;
        else line = 0;
        versyx_move_to_line(line, column);
        break;
    case 0x10C: /* PageDown */
        line = versyx_line_index(versyx_cursor);
        column = versyx_cursor - versyx_line_start(versyx_cursor);
        versyx_move_to_line(line + rows, column);
        break;
    case 0x200 + 's':
    case 0x200 + 'S':
        versyx_save();
        break;
    case 0x200 + 'r':
        versyx_load();
        break;
    case 0x200 + 'q':
        versyx_running = 0;
        break;
    case 0x103: /* Escape */
        if (versyx_modified) versyx_save();
        versyx_running = 0;
        break;
    default:
        break;
    }
}

/* ------------------------------------------------------------------ */
/* Main                                                               */
/* ------------------------------------------------------------------ */

static void versyx_copy_path(const char *source)
{
    int index = 0;
    while (source[index] && index < (int)sizeof(versyx_path) - 1) {
        versyx_path[index] = source[index];
        index++;
    }
    versyx_path[index] = 0;
}

static void versyx_pick_path(void)
{
#ifndef VERSYX_HOST
    if (qnq_argc > 1 && qnq_argv && qnq_argv[1] && qnq_argv[1][0]) {
        versyx_copy_path(qnq_argv[1]);
        return;
    }
#else
    {
        const char *env = getenv("VERSYX_PATH");
        if (env && env[0]) {
            versyx_copy_path(env);
            return;
        }
    }
#endif
    strcpy(versyx_path, VERSYX_PATH);
}

int main(void)
{
    pdesk_event event;

    versyx_pick_path();

#ifndef VERSYX_HOST
    mkdir("/apps/versyx", 0755);
#endif

    versyx_load();

    pdesk_window_create(0, 0, versyx_width, versyx_height, "QnQ Versyx One");
    pdesk_window_show();
    versyx_render();

    while (versyx_running) {
        int result = pdesk_event_poll(&event, 500);
        if (result < 0) break;
        if (result == 0) continue;

        if (event.kind == PDESK_EVENT_CLOSE) {
            if (versyx_modified) versyx_save();
            break;
        }
        if (event.kind == PDESK_EVENT_RESIZE) {
            if (event.width > 200) versyx_width = event.width;
            if (event.height > 150) versyx_height = event.height;
            versyx_render();
            continue;
        }
        if (event.kind == PDESK_EVENT_KEY_DOWN) {
            versyx_handle_key(event.key);
            versyx_render();
            continue;
        }
        if (event.kind == PDESK_EVENT_EXPOSE) {
            versyx_render();
        }
    }

    pdesk_window_close();
    return 0;
}
