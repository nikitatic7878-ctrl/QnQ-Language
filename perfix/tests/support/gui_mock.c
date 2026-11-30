/* Host mock of the PDesk SDK for testing perfix/qnq_perfix_gui.c.
 *
 * Records every draw call so the harness can inspect the CP866 bytes the GUI
 * layer produced.  Event queue is scripted by `mock_event_mode`:
 *   0 — first poll returns PDESK_EVENT_CLOSE
 *   1 — first poll returns PDESK_EVENT_KEY_DOWN (Esc)
 *   2 — first poll returns PDESK_EVENT_EXPOSE, second returns PDESK_EVENT_CLOSE
 */

#include <string.h>

#include "pdesk.h"

int mock_event_mode = 0;
int mock_poll_calls = 0;
int mock_window_create_calls = 0;
int mock_window_close_calls = 0;
int mock_window_show_calls = 0;
int mock_begin_frame_calls = 0;
int mock_draw_rect_calls = 0;
int mock_draw_text_calls = 0;
char mock_created_title[256] = { 0 };
int mock_created_w = 0;
int mock_created_h = 0;

#define MOCK_MAX_TEXTS 512
#define MOCK_TEXT_CAP 600

char mock_texts[MOCK_MAX_TEXTS][MOCK_TEXT_CAP];
int mock_text_lens[MOCK_MAX_TEXTS];
int mock_text_count = 0;

static void mock_store_text(const char *text)
{
    int length = 0;
    if (!text) text = "";
    while (text[length] && length < MOCK_TEXT_CAP - 1) length++;
    if (mock_text_count < MOCK_MAX_TEXTS) {
        int i;
        for (i = 0; i < length; i++) mock_texts[mock_text_count][i] = text[i];
        mock_texts[mock_text_count][length] = 0;
        mock_text_lens[mock_text_count] = length;
        mock_text_count++;
    }
}

int pdesk_window_create(int x, int y, int width, int height, const char *title)
{
    int i = 0;
    (void)x;
    (void)y;
    mock_window_create_calls++;
    mock_created_w = width;
    mock_created_h = height;
    if (title) {
        while (title[i] && i < (int)sizeof(mock_created_title) - 1) {
            mock_created_title[i] = title[i];
            i++;
        }
    }
    mock_created_title[i] = 0;
    return 1;
}

int pdesk_window_show(void)
{
    mock_window_show_calls++;
    return 1;
}

int pdesk_window_close(void)
{
    mock_window_close_calls++;
    return 1;
}

int pdesk_begin_frame(void)
{
    mock_begin_frame_calls++;
    return 1;
}

int pdesk_draw_text(int x, int y, unsigned int foreground,
                    unsigned int background, const char *text)
{
    (void)x;
    (void)y;
    (void)foreground;
    (void)background;
    mock_draw_text_calls++;
    mock_store_text(text);
    return 1;
}

int pdesk_draw_rect(int x, int y, int width, int height, unsigned int color)
{
    (void)x;
    (void)y;
    (void)width;
    (void)height;
    (void)color;
    mock_draw_rect_calls++;
    return 1;
}

int pdesk_draw_rect_outline(int x, int y, int width, int height,
                            unsigned int color)
{
    (void)x;
    (void)y;
    (void)width;
    (void)height;
    (void)color;
    return 1;
}

int pdesk_event_poll(pdesk_event *event, unsigned int timeout_ms)
{
    (void)timeout_ms;
    mock_poll_calls++;
    if (mock_poll_calls > 100) return -1; /* safety: never hang the tests */

    if (mock_event_mode == 2 && mock_poll_calls == 1) {
        event->kind = PDESK_EVENT_EXPOSE;
        return 1;
    }
    if (mock_event_mode == 1) {
        event->kind = PDESK_EVENT_KEY_DOWN;
        event->key = PDESK_KEY_ESCAPE;
        return 1;
    }
    event->kind = PDESK_EVENT_CLOSE;
    return 1;
}

int pdesk_screen_width(void)
{
    return 800;
}

int pdesk_screen_height(void)
{
    return 600;
}
