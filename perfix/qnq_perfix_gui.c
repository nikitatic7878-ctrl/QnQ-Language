/* QnQ -> Perfix: PDesk presentation layer.
 *
 * QnQ programs talk to the world through `Tell;`/`Ask;`.  In GUI mode the
 * runtime redirects fd 1 (stdout) into a text buffer and this module shows it
 * in a real PDesk window after main() returns.  That keeps the language and
 * the generated C untouched: every QnQ program that only prints becomes a
 * windowed Perfix application.
 *
 * Limitations (documented): PDesk text is CP866, so the module converts
 * UTF-8 Cyrillic; `Ask;` needs a console, GUI mode has no keyboard input yet.
 *
 * License: GPL-3.0.
 */

#include <stddef.h>
#include <stdint.h>

#include "pdesk.h"
#include "qnq_perfix.h"

#ifndef QNQ_PERFIX_APP_TITLE
#  define QNQ_PERFIX_APP_TITLE "QnQ application"
#endif

#define QNQ_GUI_TEXT_CAPACITY 65536
#define QNQ_GUI_CHAR_WIDTH 8
#define QNQ_GUI_LINE_HEIGHT 16
#define QNQ_GUI_MARGIN 12
#define QNQ_GUI_WIDTH 640
#define QNQ_GUI_HEIGHT 460

static char qnq_gui_text[QNQ_GUI_TEXT_CAPACITY];
static unsigned int qnq_gui_length;

static const unsigned int qnq_color_background = 0x00101820u;
static const unsigned int qnq_color_header = 0x001c2a38u;
static const unsigned int qnq_color_text = 0x00e8f0f8u;
static const unsigned int qnq_color_accent = 0x004ec1ffu;

static char qnq_cp866_char(unsigned int code)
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

/* Converts a UTF-8 string to CP866, truncated to `capacity` bytes. */
static int qnq_cp866(const char *utf8, char *out, int capacity)
{
    const unsigned char *s = (const unsigned char *)utf8;
    int length = 0;

    while (*s && length < capacity) {
        unsigned int code = *s;
        if (code < 0x80u) {
            out[length++] = (char)code;
            s++;
        } else if ((code & 0xE0u) == 0xC0u && s[1]) {
            code = ((code & 0x1Fu) << 6) | (s[1] & 0x3Fu);
            out[length++] = qnq_cp866_char(code);
            s += 2;
        } else if ((code & 0xF0u) == 0xE0u && s[1] && s[2]) {
            code = ((code & 0x0Fu) << 12) | ((s[1] & 0x3Fu) << 6) |
                   (s[2] & 0x3Fu);
            out[length++] = qnq_cp866_char(code);
            s += 3;
        } else {
            out[length++] = '?';
            s++;
        }
    }
    out[length] = 0;
    return length;
}

static int qnq_gui_width(void)
{
    int width = pdesk_screen_width();
    if (width < 320) width = QNQ_GUI_WIDTH;
    if (width > 900) width = 900;
    return width - 120;
}

static int qnq_gui_height(void)
{
    int height = pdesk_screen_height();
    if (height < 200) height = QNQ_GUI_HEIGHT;
    if (height > 700) height = 700;
    return height - 160;
}

void qnq_gui_write(const char *data, unsigned int length)
{
    unsigned int index;
    for (index = 0; index < length; index++) {
        if (qnq_gui_length + 1 < QNQ_GUI_TEXT_CAPACITY) {
            qnq_gui_text[qnq_gui_length++] = data[index];
        }
    }
    qnq_gui_text[qnq_gui_length] = 0;
}

void qnq_gui_init(void)
{
    qnq_gui_length = 0;
    qnq_gui_text[0] = 0;
    pdesk_window_create(0, 0, qnq_gui_width(), qnq_gui_height(),
                        QNQ_PERFIX_APP_TITLE);
    pdesk_window_show();
}

/* Draws the captured text one source line per row, top-down. */
static void qnq_gui_paint(void)
{
    char line[512];
    int width = qnq_gui_width();
    int height = qnq_gui_height();
    int max_columns = (width - 2 * QNQ_GUI_MARGIN) / QNQ_GUI_CHAR_WIDTH;
    int max_rows = (height - 28 - QNQ_GUI_MARGIN) / QNQ_GUI_LINE_HEIGHT;
    int row = 0;
    unsigned int index = 0;

    if (max_columns < 8) max_columns = 8;
    if (max_columns > (int)sizeof(line) - 1) max_columns = (int)sizeof(line) - 1;
    if (max_rows < 1) max_rows = 1;

    pdesk_begin_frame();
    pdesk_draw_rect(0, 0, width, height, qnq_color_background);
    pdesk_draw_rect(0, 0, width, 28, qnq_color_header);
    pdesk_draw_text(QNQ_GUI_MARGIN, 6, qnq_color_accent, qnq_color_header,
                    "QnQ for Perfix");
    pdesk_draw_text(width - QNQ_GUI_MARGIN - 8 * 19, 6, 0x00c0ccd8u,
                    qnq_color_header, "Esc or close window");

    while (qnq_gui_text[index] && row < max_rows) {
        char converted[512];
        int length = 0;

        /* Take one source line (up to '\n' or the end of the buffer). */
        while (qnq_gui_text[index] && qnq_gui_text[index] != '\n' &&
               length < (int)sizeof(line) - 1) {
            line[length++] = qnq_gui_text[index++];
        }
        if (qnq_gui_text[index] == '\n') index++;
        line[length] = 0;

        length = qnq_cp866(line, converted, max_columns);
        (void)length;
        pdesk_draw_text(QNQ_GUI_MARGIN,
                        28 + QNQ_GUI_MARGIN / 2 + row * QNQ_GUI_LINE_HEIGHT,
                        qnq_color_text, qnq_color_background, converted);
        row++;
    }
}

int qnq_gui_finish(int exit_code)
{
    pdesk_event event;

    qnq_gui_paint();

    for (;;) {
        int polled = pdesk_event_poll(&event, 500);
        if (polled < 0) break;
        if (polled == 0) continue;
        if (event.kind == PDESK_EVENT_CLOSE) break;
        if (event.kind == PDESK_EVENT_KEY_DOWN &&
            event.key == PDESK_KEY_ESCAPE) {
            break;
        }
        if (event.kind == PDESK_EVENT_EXPOSE) {
            qnq_gui_paint();
        }
    }

    pdesk_window_close();
    return exit_code;
}
