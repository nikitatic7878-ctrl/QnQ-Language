#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Тесты perfix-порта QnQ (QnQ -> Perfix: i686 freestanding ELF).

Проверки (без сети, детерминированные):
  1. Host-тест GUI-слоя (perfix/qnq_perfix_gui.c + мок pdesk_*):
     UTF-8 -> CP866 в pdesk_draw_text, ASCII не испорчен, окно закрывается по
     PDESK_EVENT_CLOSE / Esc, перерисовка по PDESK_EVENT_EXPOSE.
  2. Host-тест runtime (perfix/qnq_perfix.c, -DQNQ_PERFIX_HOST + хук
     qnq_host_syscall): UTF-8->CP866 (в т.ч. разрыв последовательности между
     двумя write), malloc/calloc/realloc/free/brk, string-функции,
     __udivdi3/__umoddi3/__divdi3/__moddi3, exit/_exit через syscall 1.
  3. Проверка правил ELF-загрузчика Perfix (kernel/src/exec.rs) на реальных
     сборках и на синтетических "плохих" ELF (валидатор обязан их отклонять).
  4. E2E: perfix/build.py для examples/hello.qnq и examples/report.qnq --gui,
     пакет build/perfix/<name>/ (ELF + APP.MANIFEST + icon.bmp).
  5. Host-прогон сгенерированного C: hello (содержит "Привет") и
     calculator (stdin 7/3/3 -> 21).

Только чтение исходников perfix/**; все временные файлы — в perfix/tests/_work.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import struct
import subprocess
import sys

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(TESTS_DIR))          # .../QnQ
PERFIX = os.path.join(ROOT, "perfix")
SUPPORT = os.path.join(TESTS_DIR, "support")
WORK = os.path.join(TESTS_DIR, "_work")
QNQ_COMPILER = os.path.join(ROOT, "qnq_compiler.py")
BUILD_PY = os.path.join(PERFIX, "build.py")
DEFAULT_OUT = os.path.join(ROOT, "build", "perfix")

# ---- правила загрузчика Perfix (kernel/src/exec.rs) ----------------------
PROGRAM_MIN_VADDR = 0x01000000
PROGRAM_MAX_VADDR = 0xE0000000
HEAP_VADDR = 0x40000000
HEAP_SIZE = 8 * 1024 * 1024
PT_LOAD = 1
PT_DYNAMIC = 2
PT_INTERP = 3

results: list[tuple[str, bool]] = []


class TestFailure(RuntimeError):
    pass


# ----------------------------------------------------------------------
# Общие помощники
# ----------------------------------------------------------------------

def read_text(path: str) -> str:
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read()


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tail(text: str, limit: int = 1200) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return "..." + text[-limit:]


def run(cmd: list[str], cwd: str | None = None, env: dict | None = None,
        timeout: int = 300, stdin: bytes | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, env=env, timeout=timeout,
                          input=stdin, capture_output=True)


def require_file(path: str, what: str) -> None:
    if not os.path.isfile(path):
        raise TestFailure(f"{what}: файл не найден: {path}")


def prepare_work() -> None:
    if os.path.isdir(WORK):
        shutil.rmtree(WORK)
    os.makedirs(os.path.join(WORK, "include"), exist_ok=True)
    os.makedirs(os.path.join(WORK, "host"), exist_ok=True)


def resolve_zig(explicit: str | None) -> str | None:
    candidates = [explicit, os.environ.get("ZIG"), shutil.which("zig")]
    for candidate in candidates:
        if not candidate:
            continue
        path = os.path.abspath(candidate)
        if os.path.isdir(path):
            for name in ("zig.exe", "zig"):
                inside = os.path.join(path, name)
                if os.path.isfile(inside):
                    return inside
        elif os.path.isfile(path):
            return path
    return None


# ----------------------------------------------------------------------
# 1. GUI host test
# ----------------------------------------------------------------------

_gui_exe: str | None = None


def gui_include_dir(perfix_dir: str) -> str:
    include = os.path.join(WORK, "include")
    source = os.path.join(perfix_dir, "plibc", "include", "pdesk.h")
    require_file(source, "SDK-заголовок pdesk.h")
    shutil.copyfile(source, os.path.join(include, "pdesk.h"))
    return include


def build_gui_test(perfix_dir: str) -> tuple[str, str]:
    global _gui_exe
    if _gui_exe:
        return _gui_exe, ""
    include = gui_include_dir(perfix_dir)
    exe = os.path.join(WORK, "gui_test.exe")
    cmd = [
        "gcc", "-std=c11", "-O1", "-Wall", "-Wextra",
        "-I" + PERFIX, "-I" + include,
        os.path.join(PERFIX, "qnq_perfix_gui.c"),
        os.path.join(SUPPORT, "gui_mock.c"),
        os.path.join(SUPPORT, "gui_harness.c"),
        "-o", exe,
    ]
    result = run(cmd, cwd=ROOT)
    if result.returncode != 0:
        raise TestFailure("gcc не собрал GUI-тест: " + tail(
            (result.stdout + result.stderr).decode("utf-8", "replace")))
    _gui_exe = exe
    return exe, "gcc -std=c11 -O1 -Wall -Wextra"


def run_gui_mode(perfix_dir: str, mode: str) -> str:
    exe, _ = build_gui_test(perfix_dir)
    result = run([exe, mode], cwd=WORK)
    stdout = result.stdout.decode("utf-8", "replace")
    if result.returncode != 0:
        raise TestFailure(f"GUI-тест ({mode}) вернул {result.returncode}: "
                          + tail(stdout + result.stderr.decode("utf-8", "replace")))
    if "FAIL:" in stdout:
        raise TestFailure(f"GUI-тест ({mode}): " + tail(stdout))
    evidence = ""
    for line in stdout.splitlines():
        if line.startswith("cp866=") or line.startswith("gui_mode="):
            evidence = line if not evidence else evidence + "; " + line
    return evidence


# ----------------------------------------------------------------------
# 2. Runtime host test
# ----------------------------------------------------------------------

_runtime_exe: str | None = None
_runtime_build_note = ""

# Host-ABI runtime: указатели в shim-вызовах имеют тип uintptr_t, поэтому
# 64-битный host может передавать настоящие адреса. Это необходимое условие
# для host-теста (без него int 0x80-обёртка обрезала бы стек-указатели).
HOST_ABI_MARKER = "int qnq_host_syscall(unsigned int number, uintptr_t"


def build_runtime_test(perfix_dir: str) -> tuple[str, str]:
    global _runtime_exe, _runtime_build_note
    if _runtime_exe:
        return _runtime_exe, _runtime_build_note
    runtime_source = os.path.join(PERFIX, "qnq_perfix.c")
    require_file(runtime_source, "runtime perfix-порта")
    if HOST_ABI_MARKER not in read_text(runtime_source):
        raise TestFailure(
            "perfix/qnq_perfix.c не поддерживает 64-bit host-ABI "
            "(-DQNQ_PERFIX_HOST: указатели должны быть uintptr_t); "
            "host-тест runtime невозможен без этого")
    include = gui_include_dir(perfix_dir)
    exe = os.path.join(WORK, "runtime_test.exe")
    cmd = [
        "gcc", "-std=c11", "-O1", "-fno-builtin",
        "-DQNQ_PERFIX_HOST",
        "-I" + PERFIX, "-I" + include,
        runtime_source,
        os.path.join(SUPPORT, "runtime_harness.c"),
        "-o", exe,
    ]
    result = run(cmd, cwd=ROOT)
    if result.returncode != 0:
        raise TestFailure("gcc не собрал host-runtime-тест: " + tail(
            (result.stdout + result.stderr).decode("utf-8", "replace")))
    _runtime_exe = exe
    _runtime_build_note = ("исходный qnq_perfix.c (-DQNQ_PERFIX_HOST, host ABI "
                           "uintptr_t); gcc -std=c11 -O1 -fno-builtin")
    return exe, _runtime_build_note


def run_runtime_mode(perfix_dir: str, mode: str) -> str:
    exe, note = build_runtime_test(perfix_dir)
    result = run([exe, mode], cwd=WORK)
    stdout = result.stdout.decode("utf-8", "replace")
    stderr = result.stderr.decode("utf-8", "replace")
    if mode in ("exit", "_exit"):
        expected = 7 if mode == "exit" else 9
        if result.returncode != expected:
            raise TestFailure(
                f"режим {mode}: код возврата {result.returncode}, ожидался {expected}")
        return f"exit code {expected} через syscall 1; {note}"
    if result.returncode != 0:
        raise TestFailure(f"режим {mode}: код {result.returncode}: " + tail(stdout + stderr))
    if "FAIL:" in stdout:
        raise TestFailure(f"режим {mode}: " + tail(stdout))
    return f"{note}" if not stdout.strip() else f"{note}; {tail(stdout, 300)}"


# ----------------------------------------------------------------------
# 3. ELF-валидатор по правилам Perfix (kernel/src/exec.rs)
# ----------------------------------------------------------------------

def validate_elf_bytes(data: bytes) -> list[str]:
    """Возвращает заметки о валидном ELF или бросает TestFailure."""
    fail = lambda message: (_ for _ in ()).throw(TestFailure(message))
    if len(data) < 52:
        fail("файл короче ELF-заголовка")
    if data[:4] != b"\x7fELF":
        fail("нет ELF-магии")
    if data[4] != 1:
        fail("ELF не 32-битный (EI_CLASS != ELFCLASS32)")
    if data[5] != 1:
        fail("ELF не little-endian")
    e_type = struct.unpack_from("<H", data, 16)[0]
    e_machine = struct.unpack_from("<H", data, 18)[0]
    e_version = struct.unpack_from("<I", data, 20)[0]
    entry = struct.unpack_from("<I", data, 24)[0]
    phoff = struct.unpack_from("<I", data, 28)[0]
    phentsize = struct.unpack_from("<H", data, 42)[0]
    phnum = struct.unpack_from("<H", data, 44)[0]
    if e_type != 2:
        fail(f"e_type={e_type}, ожидался ET_EXEC (2)")
    if e_machine != 3:
        fail(f"e_machine={e_machine}, ожидался EM_386 (3)")
    if e_version != 1:
        fail(f"e_version={e_version}, ожидался 1")
    if phnum == 0:
        fail("нет program headers")
    if phentsize < 32 or phnum > 256:
        fail(f"phentsize={phentsize}/phnum={phnum} вне допустимого")
    if phoff + phentsize * phnum > len(data):
        fail("таблица program headers выходит за файл")

    loads: list[tuple[int, int]] = []
    entry_inside = False
    for index in range(phnum):
        offset = phoff + index * phentsize
        (p_type, p_offset, p_vaddr, _p_paddr, p_filesz,
         p_memsz, p_flags, _p_align) = struct.unpack_from("<8I", data, offset)
        if p_type == PT_INTERP:
            fail("ELF содержит PT_INTERP (динамический загрузчик)")
        if p_type == PT_DYNAMIC:
            fail("ELF содержит PT_DYNAMIC")
        if p_type != PT_LOAD:
            continue
        if p_filesz > p_memsz:
            fail(f"PT_LOAD 0x{p_vaddr:08x}: p_filesz > p_memsz")
        if p_offset + p_filesz > len(data):
            fail(f"PT_LOAD 0x{p_vaddr:08x}: данные вне файла")
        memory_end = p_vaddr + p_memsz
        if p_memsz:
            if p_vaddr < PROGRAM_MIN_VADDR:
                fail(f"сегмент 0x{p_vaddr:08x} ниже PROGRAM_MIN_VADDR "
                     f"(0x{PROGRAM_MIN_VADDR:08x})")
            if memory_end > PROGRAM_MAX_VADDR:
                fail(f"сегмент заканчивается в MMIO-области: 0x{memory_end:08x}")
            heap_end = HEAP_VADDR + HEAP_SIZE
            if p_vaddr < heap_end and HEAP_VADDR < memory_end:
                fail(f"сегмент 0x{p_vaddr:08x}-0x{memory_end:08x} перекрывает "
                     f"кучу приложения 0x{HEAP_VADDR:08x}+")
            if p_vaddr <= entry < memory_end:
                entry_inside = True
        loads.append((p_vaddr, memory_end))
    if not loads:
        fail("нет ни одного PT_LOAD")
    loads.sort()
    for (start, end), (next_start, _) in zip(loads, loads[1:]):
        if next_start < end:
            fail("PT_LOAD-сегменты пересекаются")
    if not entry_inside:
        fail(f"точка входа 0x{entry:08x} вне PT_LOAD")
    return [
        f"ELF32 i386 ET_EXEC, entry 0x{entry:08x}",
        "PT_LOAD: " + ", ".join(f"0x{s:08x}-0x{e:08x}" for s, e in loads),
    ]


def _synthetic_elf() -> bytearray:
    """Минимальный валидный ELF: заголовок + один PT_LOAD [0x08048000, +16)."""
    phoff = 52
    code_offset = phoff + 32
    total = code_offset + 16
    data = bytearray(total)
    data[0:4] = b"\x7fELF"
    data[4] = 1          # ELFCLASS32
    data[5] = 1          # ELFDATA2LSB
    data[6] = 1          # EV_CURRENT
    struct.pack_into("<H", data, 16, 2)      # ET_EXEC
    struct.pack_into("<H", data, 18, 3)      # EM_386
    struct.pack_into("<I", data, 20, 1)      # e_version
    struct.pack_into("<I", data, 24, 0x08048000)  # e_entry
    struct.pack_into("<I", data, 28, phoff)  # e_phoff
    struct.pack_into("<H", data, 40, 52)     # e_ehsize
    struct.pack_into("<H", data, 42, 32)     # e_phentsize
    struct.pack_into("<H", data, 44, 1)      # e_phnum
    struct.pack_into("<8I", data, phoff,
                     PT_LOAD, code_offset, 0x08048000, 0x08048000,
                     16, 16, 5, 0x1000)
    data[code_offset:code_offset + 16] = b"\x90" * 16
    return data


def _expect_reject(name: str, mutate) -> str:
    data = _synthetic_elf()
    mutate(data)
    try:
        validate_elf_bytes(bytes(data))
    except TestFailure:
        return name
    raise TestFailure(f"валидатор принял плохой ELF: {name}")


def check_elf_rules() -> str:
    # позитивный контроль: синтетический корректный ELF должен проходить
    validate_elf_bytes(bytes(_synthetic_elf()))
    checked = []
    checked.append(_expect_reject("bad-magic", lambda d: d.__setitem__(0, 0)))
    checked.append(_expect_reject("elf64", lambda d: d.__setitem__(4, 2)))
    checked.append(_expect_reject("big-endian", lambda d: d.__setitem__(5, 2)))
    checked.append(_expect_reject("pie", lambda d: struct.pack_into("<H", d, 16, 3)))
    checked.append(_expect_reject("not-i386", lambda d: struct.pack_into("<H", d, 18, 62)))
    checked.append(_expect_reject("bad-version", lambda d: struct.pack_into("<I", d, 20, 2)))
    checked.append(_expect_reject("no-phdrs", lambda d: struct.pack_into("<H", d, 44, 0)))
    checked.append(_expect_reject("bad-phentsize", lambda d: struct.pack_into("<H", d, 42, 16)))
    checked.append(_expect_reject("phdr-out-of-file",
                                  lambda d: struct.pack_into("<I", d, 28, len(d))))
    checked.append(_expect_reject("pt-interp", lambda d: struct.pack_into("<I", d, 52, PT_INTERP)))
    checked.append(_expect_reject("pt-dynamic", lambda d: struct.pack_into("<I", d, 52, PT_DYNAMIC)))
    checked.append(_expect_reject("filesz-gt-memsz",
                                  lambda d: struct.pack_into("<I", d, 52 + 16, 32)))
    checked.append(_expect_reject("segment-out-of-file",
                                  lambda d: struct.pack_into("<I", d, 52 + 4, 200)))
    checked.append(_expect_reject("below-min-vaddr",
                                  lambda d: struct.pack_into("<I", d, 52 + 8, 0x00100000)))
    checked.append(_expect_reject("above-max-vaddr",
                                  lambda d: struct.pack_into("<I", d, 52 + 8, 0xDFFFF000)))
    checked.append(_expect_reject("heap-overlap",
                                  lambda d: struct.pack_into("<I", d, 52 + 8, 0x3FF00000)))
    checked.append(_expect_reject("entry-outside-load",
                                  lambda d: struct.pack_into("<I", d, 24, 0x08000000)))

    # два пересекающихся PT_LOAD
    def overlapping(d):
        phoff = 52
        struct.pack_into("<H", d, 44, 2)
        d.extend(b"\x00" * 32)
        struct.pack_into("<8I", d, phoff + 32,
                         PT_LOAD, len(d) - 8, 0x08048008, 0x08048008,
                         8, 8, 5, 0x1000)
    checked.append(_expect_reject("segments-overlap", overlapping))
    return "позитивный контроль + отклонено: " + ", ".join(checked)


# ----------------------------------------------------------------------
# 4. E2E сборка через build.py
# ----------------------------------------------------------------------

_zig_path: str | None = None


def zig() -> str:
    if not _zig_path:
        raise TestFailure("zig не найден: передайте --zig PATH или добавьте zig в PATH")
    return _zig_path


def build_env() -> dict:
    env = dict(os.environ)
    cache = os.path.join(DEFAULT_OUT, ".zig-cache")
    os.makedirs(cache, exist_ok=True)
    env["ZIG_GLOBAL_CACHE_DIR"] = cache
    env["ZIG_LOCAL_CACHE_DIR"] = cache
    return env


def e2e_build(example: str, name: str, gui: bool, perfix_dir: str) -> str:
    os.makedirs(DEFAULT_OUT, exist_ok=True)
    cmd = [sys.executable, BUILD_PY,
           os.path.join(PERFIX, "examples", example + ".qnq"),
           "--name", name, "--zig", zig(),
           "--out", DEFAULT_OUT, "--perfix-dir", perfix_dir]
    if gui:
        cmd.append("--gui")
    result = run(cmd, cwd=ROOT, env=build_env())
    stdout = result.stdout.decode("utf-8", "replace")
    stderr = result.stderr.decode("utf-8", "replace")
    if result.returncode != 0:
        raise TestFailure(f"build.py {example} вернул {result.returncode}: "
                          + tail(stdout + "\n" + stderr))

    package = os.path.join(DEFAULT_OUT, name.lower())
    expected = [f"{name}.elf", "APP.MANIFEST", "icon.bmp"]
    for filename in expected:
        if not os.path.isfile(os.path.join(package, filename)):
            raise TestFailure(f"в пакете нет {filename}: {package}")

    manifest = read_text(os.path.join(package, "APP.MANIFEST"))
    if f"AppName: {name}" not in manifest:
        raise TestFailure("в APP.MANIFEST нет AppName: " + name)
    if f"Executable: /apps/{name.lower()}/{name}.elf" not in manifest:
        raise TestFailure("в APP.MANIFEST неверный путь Executable")
    if f"Icon: /apps/{name.lower()}/icon.bmp" not in manifest:
        raise TestFailure("в APP.MANIFEST неверный путь Icon")
    if gui and "Console: true" in manifest:
        raise TestFailure("GUI-манифест не должен содержать Console: true")
    if not gui and "Console: true" not in manifest:
        raise TestFailure("консольный манифест должен содержать Console: true")

    sizes = {f: os.path.getsize(os.path.join(package, f)) for f in expected}
    return (f"пакет {os.path.relpath(package, ROOT)}; "
            f"ELF {sizes[f'{name}.elf']} б, icon {sizes['icon.bmp']} б; "
            + ("build.py: правила загрузчика выполнены"
               if "правила загрузчика Perfix" in stdout else "build.py без self-check"))


def e2e_elf(example: str, name: str) -> str:
    path = os.path.join(DEFAULT_OUT, name.lower(), f"{name}.elf")
    require_file(path, f"ELF сборки {example}")
    with open(path, "rb") as handle:
        data = handle.read()
    notes = validate_elf_bytes(data)
    return f"{os.path.relpath(path, ROOT)}: " + "; ".join(notes)


# ----------------------------------------------------------------------
# 5. Host-прогон сгенерированного C
# ----------------------------------------------------------------------

def host_run_example(example: str, stdin: bytes, expectations: list[str]) -> str:
    exe_dir = os.path.join(WORK, "host")
    source_c = os.path.join(exe_dir, example + ".c")
    exe = os.path.join(exe_dir, example + ".exe")
    cmd = [sys.executable, QNQ_COMPILER,
           os.path.join(PERFIX, "examples", example + ".qnq"),
           "-o", source_c, "-q"]
    result = run(cmd, cwd=ROOT)
    if result.returncode != 0:
        raise TestFailure(f"qnq_compiler.py для {example}.qnq вернул "
                          f"{result.returncode}: " + tail(
                              (result.stdout + result.stderr).decode("utf-8", "replace")))
    require_file(source_c, f"сгенерированный C для {example}")

    result = run(["gcc", "-std=c11", "-O1", source_c, "-o", exe], cwd=ROOT)
    if result.returncode != 0:
        raise TestFailure(f"gcc не собрал {example}.c: " + tail(
            (result.stdout + result.stderr).decode("utf-8", "replace")))

    result = run([exe], cwd=exe_dir, stdin=stdin, timeout=60)
    output = result.stdout.decode("utf-8", "replace")
    if result.returncode != 0:
        raise TestFailure(f"{example}.exe вернул {result.returncode}: "
                          + tail(output + result.stderr.decode("utf-8", "replace")))
    for expected in expectations:
        if expected not in output:
            raise TestFailure(
                f"в выводе {example}.exe нет {expected!r}; вывод: " + tail(output))
    marker = " | ".join(expectations)
    return f"stdout содержит {marker}"


# ----------------------------------------------------------------------
# Прогон проверок
# ----------------------------------------------------------------------

def main(argv=None) -> int:
    global _zig_path
    parser = argparse.ArgumentParser(
        description="Тесты perfix-порта QnQ (host-моки, runtime, ELF, E2E)")
    parser.add_argument("--zig", help="путь к zig (файл или каталог); "
                                      "по умолчанию — zig в PATH")
    parser.add_argument("--perfix-dir", default=None,
                        help="каталог исходников Perfix (plibc/include + "
                             "plibc/csrc/libc.c); по умолчанию _perfix_ref")
    args = parser.parse_args(argv)

    perfix_dir = os.path.abspath(args.perfix_dir or
                                 os.environ.get("PERFIX_DIR") or
                                 os.path.join(ROOT, "_perfix_ref"))
    if not os.path.isfile(os.path.join(perfix_dir, "plibc", "include", "pdesk.h")):
        print(f"FAIL setup — нет исходников Perfix в {perfix_dir} "
              f"(--perfix-dir)", file=sys.stderr)
        return 1

    _zig_path = resolve_zig(args.zig)

    print("Тесты perfix-порта QnQ")
    print(f"  корень:      {ROOT}")
    print(f"  perfix-dir:  {perfix_dir}")
    print(f"  zig:         {_zig_path or 'НЕ НАЙДЕН'}")
    print(f"  work:        {WORK}")
    prepare_work()
    for source in ("qnq_perfix.c", "qnq_perfix_gui.c"):
        path = os.path.join(PERFIX, source)
        if os.path.isfile(path):
            print(f"  {source}: sha256 {sha256_file(path)[:16]}")
    print()

    def check(name: str, function) -> None:
        try:
            detail = function()
            results.append((name, True))
            print(f"PASS {name}" + (f" — {detail}" if detail else ""))
        except TestFailure as error:
            results.append((name, False))
            print(f"FAIL {name} — {error}")
        except subprocess.TimeoutExpired:
            results.append((name, False))
            print(f"FAIL {name} — таймаут команды")
        except Exception as error:  # noqa: BLE001 - тест должен показать причину
            results.append((name, False))
            print(f"FAIL {name} — неожиданная ошибка: {error!r}")

    # --- host GUI ---
    check("host_gui_close_event",
          lambda: run_gui_mode(perfix_dir, "close"))
    check("host_gui_escape_key",
          lambda: run_gui_mode(perfix_dir, "escape"))
    check("host_gui_expose_repaint",
          lambda: run_gui_mode(perfix_dir, "expose"))

    # --- host runtime ---
    check("host_runtime_utf8", lambda: run_runtime_mode(perfix_dir, "utf8"))
    check("host_runtime_strings", lambda: run_runtime_mode(perfix_dir, "strings"))
    check("host_runtime_alloc", lambda: run_runtime_mode(perfix_dir, "alloc"))
    check("host_runtime_div", lambda: run_runtime_mode(perfix_dir, "div"))
    check("host_runtime_div_signed",
          lambda: run_runtime_mode(perfix_dir, "div_signed"))
    check("host_runtime_exit", lambda: run_runtime_mode(perfix_dir, "exit"))
    check("host_runtime__exit", lambda: run_runtime_mode(perfix_dir, "_exit"))

    # --- ELF-правила (unit) ---
    check("elf_loader_rules", check_elf_rules)

    # --- E2E ---
    check("e2e_build_hello",
          lambda: e2e_build("hello", "Hello", False, perfix_dir))
    check("e2e_elf_hello", lambda: e2e_elf("hello", "Hello"))
    check("e2e_build_report_gui",
          lambda: e2e_build("report", "Report", True, perfix_dir))
    check("e2e_elf_report", lambda: e2e_elf("report", "Report"))

    # --- host-прогон сгенерированного C ---
    check("host_run_hello",
          lambda: host_run_example("hello", b"", ["Привет"]))
    check("host_run_calculator",
          lambda: host_run_example("calculator", b"7\n3\n3\n", ["21"]))

    passed = sum(1 for _, ok in results if ok)
    failed = len(results) - passed
    print()
    print(f"ИТОГО: {passed} PASS, {failed} FAIL")
    if failed:
        print("Проваленные проверки: " +
              ", ".join(name for name, ok in results if not ok))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
