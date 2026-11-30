# Тесты perfix-порта QnQ

Проверки порта QnQ → Perfix (i686 freestanding). Только чтение `perfix/**`;
временные файлы пишутся в `perfix/tests/_work/` (игнорируется). E2E-проверки по
ТЗ пересобирают пакеты в `build/perfix/` через `perfix/build.py` — это
штатный выход сборки, исходники не меняются.

## Запуск

Из корня репозитория:

```powershell
python perfix\tests\run_tests.py --zig C:\path\to\zig.exe
```

Аргументы:

* `--zig PATH` — путь к zig (файл или каталог). Если не задан: `$ZIG`, затем
  `zig` из `PATH`. Без zig host-проверки выполняются, а E2E-проверки падают
  с понятным сообщением.
* `--perfix-dir PATH` — каталог исходников Perfix (нужны
  `plibc/include/pdesk.h` и `plibc/csrc/libc.c`). По умолчанию `$PERFIX_DIR`,
  затем `_perfix_ref`.

Итог: `PASS`/`FAIL` по каждой проверке, строка `ИТОГО: N PASS, M FAIL`,
код возврата 1 при любом FAIL. Для каждой E2E-сборки печатаются точка входа и
сегменты ELF, для GUI — реальные CP866-байты, переданные в `pdesk_draw_text`.

## Что проверяется

### Host-тест GUI-слоя (`qnq_perfix_gui.c` + мок `pdesk_*`)

`support/gui_mock.c` записывает вызовы PDesk SDK; `support/gui_harness.c`
проверяет:

* `pdesk_window_create/show` и размер окна 680×440 для экрана 800×600;
* UTF-8 `«Привет, QnQ!»`, поданный в `qnq_gui_write` (в т.ч. разрывом внутри
  последовательности), доходит до `pdesk_draw_text` как CP866:
  `8F E0 A8 A2 A5 E2 2C 20 51 6E 51 21`;
* ASCII (`QnQ for Perfix`, `Esc or close window`, `ascii line`) не испорчен;
* `qnq_gui_finish(42)` возвращает 42 и закрывает окно;
* цикл событий завершается по `PDESK_EVENT_CLOSE` (режим `close`) и по
  `PDESK_KEY_ESCAPE` (режим `escape`); `PDESK_EVENT_EXPOSE` вызывает
  перерисовку (режим `expose`, два кадра).

### Host-тест runtime (`qnq_perfix.c` + `-DQNQ_PERFIX_HOST`)

`support/runtime_harness.c` реализует хук `qnq_host_syscall` и режимы:

* `utf8` — UTF-8→CP866 через `write(1, ...)`: полная строка, последовательность,
  разорванная между двумя `write`, ASCII без изменений, неподдерживаемый
  ведущий байт → `?`;
* `strings` — `strlen`/`strcmp`/`strncmp`/`strchr`/`strrchr`/`strcpy`/`strcat`/
  `memcpy`/`memmove`/`memset`/`memcmp` (вызовы через `volatile`-указатели, чтобы
  не сработали builtins);
* `alloc` — `malloc`/`calloc`/`realloc`/`free`/`brk` (bump-аллокатор: выравнивание,
  непересечение блоков, нулевой `calloc`, сохранение данных `realloc`);
* `div` — `__udivdi3`/`__umoddi3`; `div_signed` — `__divdi3`/`__moddi3`
  (в т.ч. отрицательные операнды; здесь был найден и исправлен баг runtime);
* `exit` / `_exit` — код процесса 7/9 через syscall 1.

Runtime-исходник должен иметь host-ABI (`qnq_host_syscall` с `uintptr_t` для
указателей), иначе host-тест невозможен: 64-битный хост не может передать
стек-указатели через 32-битный ABI. Тест падает с явным сообщением, если ABI
пропал.

### ELF по правилам загрузчика Perfix (`kernel/src/exec.rs`)

`validate_elf_bytes` независимо проверяет: ELF32/LE, ET_EXEC, EM_386,
`e_version`, таблицу program headers, отсутствие `PT_INTERP`/`PT_DYNAMIC`,
`filesz ≤ memsz`, диапазон `[0x01000000, 0xE0000000)`, непересечение с кучей
`[0x40000000, 0x40800000)`, непересечение PT_LOAD и точку входа внутри
PT_LOAD. Проверяется на реальных `Hello.elf`/`Report.elf` и на 18 синтетических
«плохих» ELF (валидатор обязан каждый отклонить).

### E2E `perfix/build.py`

`hello.qnq --name Hello` и `report.qnq --name Report --gui`: код 0, пакет
`build/perfix/<name>/` с `<Name>.elf`, `APP.MANIFEST`, `icon.bmp`; содержимое
манифеста (`AppName`, пути `Executable`/`Icon`, `Console: true` только для
консольного приложения); ELF разбирается независимым валидатором. Zig-кэш —
`build/perfix/.zig-cache` (`ZIG_GLOBAL_CACHE_DIR`/`ZIG_LOCAL_CACHE_DIR`).

### Host-прогон сгенерированного C

`qnq_compiler.py perfix/examples/hello.qnq` → gcc хоста → запуск: вывод содержит
`Привет`. Для `calculator.qnq` со stdin `7\n3\n3\n` в выводе есть `21`.

## Что не проверено (честно)

* Ничего не исполнялось на реальном Perfix/QEMU: загрузчик ядра, `int 0x80` и
  отрисовка PDesk проверены только статически (правила ELF) и через host-моки.
* Syscall-путь i686 (`int 0x80`) не исполнялся — на хосте его заменяет
  `qnq_host_syscall`; проверены конвертация/аллокация/строки/деление/exit.
* Файловые syscall'ы runtime (`open/read/lseek/close` для файлов) и libc-часть
  plibc (`csrc/libc.c`: printf/fopen/strtod) host-тестами не покрыты.
* Передача параметров PDesk через структуру `EAX=0x500` не проверялась: мок
  перехватывает вызовы на уровне функций `pdesk_*`, а не ABI syscall'а.
* GUI-режим `Ask;`/клавиатурный ввод не поддерживается самим портом
  (задокументированное ограничение) — не тестируется.
* Побайтовая воспроизводимость `.elf` между сборками не проверяется.
