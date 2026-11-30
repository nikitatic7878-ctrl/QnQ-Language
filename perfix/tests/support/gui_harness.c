/* Host harness: perfix/qnq_perfix_gui.c + pdesk_mock.c.
 *
 * Feeds UTF-8 text into the GUI capture buffer (stdout emulation), finishes the
 * window, and checks the CP866 bytes the GUI layer actually passed to
 * pdesk_draw_text.  Non-ASCII input is given as explicit UTF-8 byte arrays so
 * the test is independent of the host compiler's source charset.
 */

#include <stdio.h>
#include <string.h>

#include "pdesk.h"

void qnq_gui_init(void);
void qnq_gui_write(const char *data, unsigned int length);
int qnq_gui_finish(int exit_code);

extern int mock_event_mode;
extern int mock_poll_calls;
extern int mock_window_create_calls;
extern int mock_window_close_calls;
extern int mock_window_show_calls;
extern int mock_begin_frame_calls;
extern int mock_draw_rect_calls;
extern int mock_draw_text_calls;
extern char mock_created_title[256];
extern int mock_created_w;
extern int mock_created_h;
extern char mock_texts[512][600];
extern int mock_text_lens[512];
extern int mock_text_count;

static int failures = 0;

#define EXPECT(cond, message)                                                \
    do {                                                                     \
        if (!(cond)) {                                                       \
            failures++;                                                      \
            printf("FAIL: %s\n", (message));                                 \
        }                                                                    \
    } while (0)

/* "Привет, QnQ!\n" in UTF-8. */
static const unsigned char utf8_privet[] = {
    0xD0, 0x9F, 0xD1, 0x80, 0xD0, 0xB8, 0xD0, 0xB2, 0xD0, 0xB5, 0xD1, 0x82,
    0x2C, 0x20, 0x51, 0x6E, 0x51, 0x21, 0x0A
};

/* Same text in CP866: П р и в е т , space Q n Q ! newline. */
static const unsigned char cp866_privet[] = {
    0x8F, 0xE0, 0xA8, 0xA2, 0xA5, 0xE2, 0x2C, 0x20, 0x51, 0x6E, 0x51, 0x21,
    0x0A
};

static int find_exact(const unsigned char *want, int length)
{
    int index;
    for (index = 0; index < mock_text_count; index++) {
        if (mock_text_lens[index] != length) continue;
        if (memcmp(mock_texts[index], want, (size_t)length) == 0) return index;
    }
    return -1;
}

static void print_hex(const char *label, const unsigned char *data, int length)
{
    int index;
    printf("%s=[", label);
    for (index = 0; index < length; index++) {
        printf("%s%02X", index ? " " : "", data[index]);
    }
    printf("]\n");
}

static int same_text(const char *left, const char *right)
{
    int index = 0;
    while (left[index] && left[index] == right[index]) index++;
    return left[index] == right[index];
}

int main(int argc, char **argv)
{
    const char *mode = (argc > 1) ? argv[1] : "close";
    int expected_draws;
    int rc;
    int found;

    if (same_text(mode, "escape")) {
        mock_event_mode = 1;
        expected_draws = 4;
    } else if (same_text(mode, "expose")) {
        mock_event_mode = 2;
        expected_draws = 8;
    } else {
        mock_event_mode = 0;
        expected_draws = 4;
    }

    qnq_gui_init();
    EXPECT(mock_window_create_calls == 1, "pdesk_window_create called once");
    EXPECT(same_text(mock_created_title, "QnQ application"),
           "default window title is QnQ application");
    EXPECT(mock_created_w == 680, "window width 680 for an 800px screen");
    EXPECT(mock_created_h == 440, "window height 440 for a 600px screen");
    EXPECT(mock_window_show_calls == 1, "pdesk_window_show called once");

    /* Feed real UTF-8; split even inside a multibyte sequence to make sure the
     * capture buffer keeps raw bytes and conversion happens on paint. */
    qnq_gui_write((const char *)utf8_privet, 1);
    qnq_gui_write((const char *)utf8_privet + 1,
                  (unsigned int)(sizeof(utf8_privet) - 1));
    qnq_gui_write("ascii line\n", 11);

    rc = qnq_gui_finish(42);

    EXPECT(rc == 42, "qnq_gui_finish returns the program exit code");
    EXPECT(mock_window_close_calls == 1, "pdesk_window_close called once");
    EXPECT(mock_draw_text_calls == expected_draws,
           "draw_text calls match painted lines");
    EXPECT(mock_begin_frame_calls == (mock_event_mode == 2 ? 2 : 1),
           "one frame per paint (two after PDESK_EVENT_EXPOSE)");
    EXPECT(mock_draw_rect_calls == (mock_event_mode == 2 ? 4 : 2),
           "background/header rects per frame");

    /* The paint loop drops the trailing '\n' of each source line. */
    found = find_exact(cp866_privet, (int)sizeof(cp866_privet) - 1);
    EXPECT(found >= 0, "a drawn line equals CP866(\"Привет, QnQ!\") без '\\n'");
    if (found >= 0) {
        print_hex("cp866", (const unsigned char *)mock_texts[found],
                  mock_text_lens[found]);
    } else {
        int dump_index;
        for (dump_index = 0; dump_index < mock_text_count; dump_index++) {
            print_hex("drawn", (const unsigned char *)mock_texts[dump_index],
                      mock_text_lens[dump_index]);
        }
    }

    found = find_exact((const unsigned char *)"ascii line",
                       (int)strlen("ascii line"));
    EXPECT(found >= 0, "ASCII line drawn unchanged");

    found = find_exact((const unsigned char *)"QnQ for Perfix",
                       (int)strlen("QnQ for Perfix"));
    EXPECT(found >= 0, "ASCII header drawn unchanged");

    found = find_exact((const unsigned char *)"Esc or close window",
                       (int)strlen("Esc or close window"));
    EXPECT(found >= 0, "ASCII hint drawn unchanged");

    if (mock_event_mode == 0) {
        EXPECT(mock_poll_calls == 1, "closed on PDESK_EVENT_CLOSE");
    } else if (mock_event_mode == 1) {
        EXPECT(mock_poll_calls == 1, "closed on PDESK_KEY_ESCAPE");
    } else {
        EXPECT(mock_poll_calls == 2, "repainted on PDESK_EVENT_EXPOSE");
    }

    printf("gui_mode=%s draws=%d begin_frames=%d polls=%d texts=%d\n",
           mode, mock_draw_text_calls, mock_begin_frame_calls,
           mock_poll_calls, mock_text_count);
    return failures ? 1 : 0;
}
