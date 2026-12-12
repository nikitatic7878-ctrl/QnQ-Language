/* QnQ 2.1 -> Perfix runtime: freestanding i686 C11, no libc dependency.
 *
 * The generated QnQ C file is ordinary C11 that uses <stdio.h>, <stdlib.h> and
 * <string.h>. On Perfix those headers come from plibc; the symbols plibc's C
 * part does not define (startup, syscalls, malloc, several string functions)
 * are provided here.  Everything is self-contained and GPL-3.0, same license
 * as QnQ and Perfix.
 *
 * Targets:
 *   - default          console application (Perfix shell / pterm), Tell; and
 *                      Ask; work through file descriptors 1 and 0;
 *   - QNQ_PERFIX_GUI   PDesk window: fd 1 is captured into a text screen and
 *                      shown in a window after main() returns (see
 *                      qnq_perfix_gui.c).
 */

#include <stddef.h>
#include <stdarg.h>

#ifndef QNQ_PERFIX_H
#define QNQ_PERFIX_H

/* C entry point of the QnQ program (generated file).  QnQ 2.2 programs use
 * argc/argv (ArgCount/Arg); plain C tools may still define main(void). */
int main(int argc, char **argv);

#ifdef QNQ_PERFIX_GUI
void qnq_gui_init(void);
int qnq_gui_finish(int exit_code);
void qnq_gui_write(const char *data, unsigned int length);
#endif

#endif /* QNQ_PERFIX_H */
