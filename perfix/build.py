#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""QnQ -> Perfix build tool.

Compiles a QnQ program into a freestanding i686 ELF application for Perfix
(PDesk SDK / plibc) and lays out the /apps/<name> directory with its
APP.MANIFEST and icon.

Usage (from the QnQ repository root):

    python perfix/build.py perfix/examples/hello.qnq --name Hello
    python perfix/build.py perfix/examples/report.qnq --name Report --gui
    python perfix/build.py app.qnq --name App --perfix-dir C:\\perfix

Toolchain:
    * Zig 0.17.x (works on Windows/Linux/macOS): pass --zig PATH or put zig on
      PATH.  Zig is used both as the i686 freestanding compiler and as the
      ELF linker (ld.lld), so no Linux/multilib toolchain is required.

The Perfix checkout supplies `plibc/include` and `plibc/csrc/libc.c`; pass it
with --perfix-dir or the PERFIX_DIR environment variable.

License: GPL-3.0.
"""

from __future__ import annotations

import argparse
import os
import shutil
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
COMPILER = os.path.join(ROOT, "qnq_compiler.py")

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except (AttributeError, ValueError):
        pass

IMAGE_BASE = 0x08048000           # Linux i386 default, inside Perfix limits
PROGRAM_MIN_VADDR = 0x01000000    # Perfix kernel/src/exec.rs
PROGRAM_MAX_VADDR = 0xE0000000
HEAP_START = 0x40000000
HEAP_END = 0x40800000

CFLAGS = [
    "-m32",
    "-march=pentium2",       # Perfix targets Pentium II: no SSE/MMX
    "-ffreestanding",
    "-fno-builtin",
    "-fno-stack-protector",
    "-fno-pic",
    "-fno-pie",
    "-fno-common",
    "-Os",
    "-std=gnu11",
]


def log(message: str) -> None:
    print(message, flush=True)


def fail(message: str) -> "NoReturn":  # noqa: F821 - documented helper
    print(f"ошибка: {message}", file=sys.stderr, flush=True)
    raise SystemExit(1)


# ----------------------------------------------------------------------
# Toolchain discovery
# ----------------------------------------------------------------------

def find_zig(explicit: str | None) -> str | None:
    candidates = []
    if explicit:
        candidates.append(explicit)
    env = os.environ.get("ZIG")
    if env:
        candidates.append(env)
    found = shutil.which("zig")
    if found:
        candidates.append(found)

    for candidate in candidates:
        path = os.path.abspath(candidate)
        if os.path.isdir(path):
            for name in ("zig.exe", "zig"):
                inside = os.path.join(path, name)
                if os.path.isfile(inside):
                    return inside
        if os.path.isfile(path):
            return path
    return None


def find_perfix_dir(explicit: str | None) -> str:
    candidates = [explicit, os.environ.get("PERFIX_DIR"),
                  os.path.join(ROOT, "_perfix_ref")]
    for candidate in candidates:
        if not candidate:
            continue
        path = os.path.abspath(candidate)
        if os.path.isfile(os.path.join(path, "plibc", "include", "pdesk.h")) and \
           os.path.isfile(os.path.join(path, "plibc", "csrc", "libc.c")):
            return path
    fail("не найден исходник Perfix (plibc/include + plibc/csrc/libc.c); "
         "укажите --perfix-dir PATH или переменную PERFIX_DIR")


# ----------------------------------------------------------------------
# Build steps
# ----------------------------------------------------------------------

def generate_c(source: str, output_c: str, gui: bool) -> None:
    cmd = [sys.executable, COMPILER, source, "-o", output_c, "-q"]
    result = subprocess.run(cmd, cwd=ROOT)
    if result.returncode != 0:
        fail(f"компилятор QnQ завершился с кодом {result.returncode}")


def theme_flags(title: str) -> list[str]:
    return [f'-DQNQ_PERFIX_APP_TITLE="{title}"']


def compile_objects(zig: str, perfix: str, workdir: str, app_c: str,
                    gui: bool, title: str) -> list[str]:
    include = os.path.join(perfix, "plibc", "include")
    common = CFLAGS + ["-I" + include, "-I" + HERE]
    if gui:
        common += ["-DQNQ_PERFIX_GUI"] + theme_flags(title)

    sources = [
        (app_c, "app.o", common),
        (os.path.join(HERE, "qnq_perfix.c"), "runtime.o", common),
        (os.path.join(perfix, "plibc", "csrc", "libc.c"), "libc.o", common),
    ]
    if gui:
        sources.append((os.path.join(HERE, "qnq_perfix_gui.c"), "gui.o", common))

    objects = []
    for source, name, flags in sources:
        obj = os.path.join(workdir, name)
        cmd = [zig, "cc", "-target", "x86-freestanding"] + flags + [
            "-c", source, "-o", obj]
        result = subprocess.run(cmd, capture_output=True, text=True,
                                encoding="utf-8", errors="replace")
        if result.returncode != 0:
            fail(f"zig cc не собрал {os.path.basename(source)}:\n"
                 + (result.stderr or result.stdout))
        objects.append(obj)
    return objects


def link_elf(zig: str, workdir: str, objects: list[str]) -> str:
    elf = os.path.join(workdir, "app.elf")
    cmd = [zig, "cc", "-target", "x86-freestanding", "-m32", "-nostdlib",
           "-static", "-Wl,-e,_start",
           f"-Wl,--image-base=0x{IMAGE_BASE:08x}", "-o", elf] + objects
    result = subprocess.run(cmd, capture_output=True, text=True,
                            encoding="utf-8", errors="replace")
    if result.returncode != 0:
        fail("компоновка ELF не удалась:\n" + (result.stderr or result.stdout))
    return elf


# ----------------------------------------------------------------------
# ELF validation (mirrors Perfix kernel/src/exec.rs checks)
# ----------------------------------------------------------------------

def validate_elf(path: str) -> list[str]:
    data = open(path, "rb").read()
    notes = []

    if len(data) < 52 or data[:4] != b"\x7fELF":
        fail("файл не является ELF")
    if data[4] != 1:
        fail("ELF не 32-битный")
    if data[5] != 1:
        fail("ELF не little-endian")
    if struct.unpack_from("<H", data, 16)[0] != 2:
        fail("ELF не ET_EXEC (PIE/динамический файл Perfix не загрузит)")
    if struct.unpack_from("<H", data, 18)[0] != 3:
        fail("ELF не для i386")

    entry = struct.unpack_from("<I", data, 24)[0]
    phoff = struct.unpack_from("<I", data, 28)[0]
    phentsize, phnum = struct.unpack_from("<HH", data, 42)[0], \
        struct.unpack_from("<H", data, 44)[0]
    if phentsize != 32:
        fail("неверный размер program header")

    loads = []
    entry_inside = False
    for index in range(phnum):
        offset = phoff + index * phentsize
        p_type, p_offset, p_vaddr, _, p_filesz, p_memsz = struct.unpack_from(
            "<IIIIII", data, offset)
        if p_type == 3:
            fail("ELF содержит PT_INTERP/PT_DYNAMIC; Perfix такие не грузит")
        if p_type != 1:
            continue
        if p_filesz > p_memsz:
            fail("неверный PT_LOAD: filesz > memsz")
        if p_offset + p_filesz > len(data):
            fail("PT_LOAD выходит за границы файла")
        memory_end = p_vaddr + p_memsz
        if p_memsz and p_vaddr < PROGRAM_MIN_VADDR:
            fail(f"сегмент 0x{p_vaddr:08x} перекрывает память ядра Perfix "
                 f"(минимум 0x{PROGRAM_MIN_VADDR:08x})")
        if p_memsz and memory_end > PROGRAM_MAX_VADDR:
            fail(f"сегмент заканчивается в MMIO-области (0x{memory_end:08x})")
        if p_memsz and p_vaddr < HEAP_END and HEAP_START < memory_end:
            fail("сегмент перекрывает кучу программы Perfix")
        if p_vaddr <= entry < memory_end:
            entry_inside = True
        loads.append((p_vaddr, memory_end))

    loads.sort()
    for (start, end), (next_start, _) in zip(loads, loads[1:]):
        if next_start < end:
            fail("PT_LOAD-сегменты пересекаются")
    if not loads:
        fail("в ELF нет ни одного PT_LOAD")
    if not entry_inside:
        fail(f"точка входа 0x{entry:08x} вне PT_LOAD")

    notes.append(f"ELF32 i386 ET_EXEC, entry 0x{entry:08x}")
    notes.append("сегменты: " + ", ".join(
        f"0x{start:08x}-0x{end:08x}" for start, end in loads))
    notes.append("правила загрузчика Perfix (exec.rs) выполнены")
    return notes


# ----------------------------------------------------------------------
# Packaging
# ----------------------------------------------------------------------

def write_manifest(directory: str, name: str, gui: bool, app_id: str,
                   elf_name: str | None = None) -> None:
    folder = app_id.split(".")[-1]
    executable = elf_name or f"{name}.elf"
    lines = [
        f"AppName: {name}",
        f"AppID: {app_id}",
        "Version: 1.0.0",
        f"Executable: /apps/{folder}/{executable}",
        f"Icon: /apps/{folder}/icon.bmp",
        "Category: Utility",
        "ShowInDock: true",
        "ShowInPerforator: true",
    ]
    if not gui:
        lines.append("Console: true")
    with open(os.path.join(directory, "APP.MANIFEST"), "w",
              encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")


def write_icon(path: str, size: int = 48, letter: str = "Q") -> None:
    """48x48 24-bit BMP: dark tile with a bright letter."""
    glyphs = {
        "Q": [
            "01110",
            "10001",
            "10001",
            "10001",
            "10001",
            "10101",
            "01110",
            "00011",
        ],
        "V": [
            "10001",
            "10001",
            "10001",
            "10001",
            "10001",
            "01010",
            "01010",
            "00100",
        ],
    }
    glyph = glyphs.get(letter, glyphs["Q"])
    background = (14, 26, 40)
    accent = (78, 193, 255)
    pixels = []
    for y in range(size - 1, -1, -1):
        row = []
        for x in range(size):
            gx = (x - 8) * 5 // (size - 16)
            gy = (y - 6) * 8 // (size - 16)
            inside = 0 <= gx < 5 and 0 <= gy < 8 and glyph[gy][gx] == "1"
            row.append(accent if inside else background)
        pixels.append(row)

    stride = size * 3
    padding = (4 - stride % 4) % 4
    pixel_bytes = b"".join(
        b"".join(bytes(pixel) for pixel in row) + b"\x00" * padding
        for row in pixels)
    file_size = 14 + 40 + len(pixel_bytes)
    header = struct.pack("<2sIHHI", b"BM", file_size, 0, 0, 54)
    info = struct.pack("<IiiHHIIiiII", 40, size, size, 1, 24, 0,
                       len(pixel_bytes), 2835, 2835, 0, 0)
    with open(path, "wb") as handle:
        handle.write(header + info + pixel_bytes)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="build.py",
        description="Сборка QnQ-программы в приложение Perfix (i686 ELF + APP.MANIFEST)")
    parser.add_argument("source", nargs="?", help="исходный файл QnQ")
    parser.add_argument("--editor", action="store_true",
                        help="собрать редактор QnQ Versyx One вместо QnQ-программы")
    parser.add_argument("--name", help="имя приложения (по умолчанию — имя файла)")
    parser.add_argument("--app-id", help="AppID манифеста (по умолчанию qnq.<name>)")
    parser.add_argument("--gui", action="store_true",
                        help="GUI-приложение PDesk: вывод QnQ показывается в окне")
    parser.add_argument("--out", default=os.path.join(ROOT, "build", "perfix"),
                        help="каталог результатов")
    parser.add_argument("--perfix-dir", help="каталог с исходниками Perfix")
    parser.add_argument("--zig", help="путь к zig (файл или каталог)")
    parser.add_argument("--keep-c", action="store_true",
                        help="сохранить сгенерированный C в пакете")
    args = parser.parse_args(argv)

    if args.editor:
        source = os.path.join(HERE, "versyx", "versyx_one.c")
        name = "QnQ Versyx One"
        app_id = args.app_id or "qnq.versyx"
        elf_name = "VersyxOne.elf"
        logo = "V"
        gui = False          # редактор рисует сам, вывод QnQ не перехватывается
        manifest_gui = True  # без Console: приложение окна, не консольное
        title = name
    else:
        if not args.source:
            parser.error("нужен исходный файл QnQ или флаг --editor")
        source = os.path.abspath(args.source)
        if not os.path.isfile(source):
            fail(f"нет файла {source}")

        name = args.name or os.path.splitext(os.path.basename(source))[0]
        if not name.replace("_", "").replace("-", "").isalnum():
            fail("имя приложения должно состоять из букв, цифр, '-' и '_'")
        app_id = args.app_id or f"qnq.{name.lower()}"
        elf_name = f"{name}.elf"
        logo = "Q"
        gui = args.gui
        manifest_gui = args.gui
        title = name

    zig = find_zig(args.zig)
    if not zig:
        fail("не найден zig; скачайте https://ziglang.org/download/ и передайте "
             "--zig PATH (или добавьте zig в PATH). Zig нужен как кросс-компилятор "
             "i686 и ELF-линкер.")
    perfix = find_perfix_dir(args.perfix_dir)

    out_root = os.path.abspath(args.out)
    package = os.path.join(out_root, app_id.split(".")[-1])
    os.makedirs(package, exist_ok=True)

    # Zig needs a writable cache; the user profile may be read-only.
    cache = os.path.join(out_root, ".zig-cache")
    os.makedirs(cache, exist_ok=True)
    os.environ.setdefault("ZIG_GLOBAL_CACHE_DIR", cache)
    os.environ.setdefault("ZIG_LOCAL_CACHE_DIR", cache)

    if args.editor:
        log(f"[1/5] редактор: {os.path.relpath(source, ROOT)}")
    else:
        log(f"[1/5] QnQ -> C: {os.path.relpath(source, ROOT)}")

    with tempfile.TemporaryDirectory(prefix="qnq-perfix-") as workdir:
        if args.editor:
            app_c = source
        else:
            app_c = os.path.join(workdir, "app.c")
            generate_c(source, app_c, args.gui)

        log(f"[2/5] i686 freestanding: zig cc ({os.path.basename(zig)})")
        objects = compile_objects(zig, perfix, workdir, app_c, gui, title)

        log("[3/5] компоновка ELF")
        elf = link_elf(zig, workdir, objects)

        log("[4/5] проверка ELF по правилам загрузчика Perfix")
        for note in validate_elf(elf):
            log("      " + note)

        target_elf = os.path.join(package, elf_name)
        shutil.copyfile(elf, target_elf)
        if args.keep_c:
            shutil.copyfile(app_c, os.path.join(package, "app.c"))

    log("[5/5] пакет /apps/" + app_id.split(".")[-1])
    write_manifest(package, name, manifest_gui, app_id, elf_name)
    write_icon(os.path.join(package, "icon.bmp"), letter=logo)
    if not args.editor:
        shutil.copyfile(source, os.path.join(package, os.path.basename(source)))

    size = os.path.getsize(target_elf)
    log(f"готово: {os.path.relpath(package, ROOT)}")
    log(f"        {elf_name}  {size} байт")
    log(f"        APP.MANIFEST, icon.bmp")
    log("установка: скопировать каталог в /apps/ на диске Perfix и перезагрузить PDesk")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
