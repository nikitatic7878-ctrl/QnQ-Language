#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""QnQ 2.1 — компилятор языка QnQ в C.

Запуск:

    python qnq_compiler.py main.qnq             # main.qnq -> main.c
    python qnq_compiler.py main.qnq --compile   # + сборка main.exe через gcc
    python qnq_compiler.py main.qnq --run       # сборка и запуск
    python qnq_compiler.py --version            # версия компилятора

Коды возврата: 0 — успех (для --run — код запущенной программы),
1 — ошибка компиляции, сборки или запуска.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# Флаги gcc: строгие предупреждения (генерируемый код обязан быть чистым),
# UTF-8 исходники и исполняемая кодировка.
_GCC_FLAGS = [
    "-std=c11",
    "-Wall",
    "-Wextra",
    "-finput-charset=UTF-8",
    "-fexec-charset=UTF-8",
]


def _reconfigure_stdio() -> None:
    """Принудительно UTF-8 для stdout/stderr (кириллица при redirect, D16)."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):      # старые Python / странный TTY
            pass


def _error(message: str) -> None:
    print(f"ошибка: {message}", file=sys.stderr)


def _build_parser() -> argparse.ArgumentParser:
    from qnq import QNQ_VERSION

    parser = argparse.ArgumentParser(
        prog=os.path.basename(__file__),
        description=(
            "QnQ 2.1 — облегчённый статически типизируемый язык, "
            "транслируемый в C. Читает .qnq, генерирует .c и по флагам "
            "собирает .exe."
        ),
    )
    parser.add_argument(
        "input", nargs="?",
        help="исходный файл QnQ (например, main.qnq)",
    )
    parser.add_argument(
        "-o", "--output",
        help="имя выходного C-файла (по умолчанию — рядом с исходником)",
    )
    parser.add_argument(
        "--compile", action="store_true",
        help="собрать исполняемый файл компилятором gcc",
    )
    parser.add_argument(
        "--run", action="store_true",
        help="собрать и сразу запустить программу",
    )
    parser.add_argument(
        "-q", "--quiet", action="store_true",
        help="не выводить сгенерированный C-код на экран",
    )
    parser.add_argument(
        "--version", action="version", version=f"QnQ {QNQ_VERSION}",
    )
    return parser


def _exe_name(c_file: str) -> str:
    suffix = ".exe" if os.name == "nt" else ""
    return os.path.splitext(c_file)[0] + suffix


def _compile_c(c_file: str, exe_file: str, quiet: bool = False) -> int:
    """Собрать C-файл через gcc. Возвращает код возврата (0 — успех)."""
    gcc = shutil.which("gcc")
    if gcc is None:
        _error("gcc не найден в PATH; установите MinGW/GCC для сборки")
        return 1
    if not quiet:
        print(f"[gcc] {c_file} -> {exe_file}", file=sys.stderr)
    try:
        result = subprocess.run(
            [gcc, c_file, "-o", exe_file, *_GCC_FLAGS],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as exc:
        _error(f"не удалось запустить gcc: {exc}")
        return 1
    output = (result.stdout or "") + (result.stderr or "")
    if output.strip():
        print(output.strip(), file=sys.stderr)
    if result.returncode != 0:
        _error("сборка завершилась с ошибкой")
        return 1
    if not quiet:
        print("[ok] сборка прошла успешно", file=sys.stderr)
    return 0


def _run_exe(exe_file: str, quiet: bool = False) -> int:
    if not quiet:
        print(f"[run] {exe_file}", file=sys.stderr)
    if not os.path.isfile(exe_file):
        _error(f'исполняемый файл не найден: "{exe_file}"')
        return 1
    try:
        return subprocess.run([os.path.abspath(exe_file)]).returncode
    except OSError as exc:
        _error(f"не удалось запустить программу: {exc}")
        return 1


def main(argv=None) -> int:
    _reconfigure_stdio()
    args = _build_parser().parse_args(argv)

    if not args.input:
        _error('не указан исходный файл (python qnq_compiler.py main.qnq)')
        return 1

    # Импорт компилятора отложен: --version и --help работают всегда.
    try:
        from qnq import analyzer, codegen, includes, parser
        from qnq.diagnostics import QnQError
    except ImportError as exc:  # pragma: no cover - защита неполной установки
        _error(f"установка QnQ неполна ({exc}); проверьте каталог qnq/")
        return 1

    try:
        source_lines = includes.load(args.input, SCRIPT_DIR)
        module = parser.parse(source_lines)
        analysis = analyzer.analyze(module)
    except QnQError as exc:
        print(exc.format(), file=sys.stderr)
        return 1
    except RecursionError:
        _error("исходник слишком сложный для разбора (глубокие выражения)")
        return 1

    for warning in analysis.warnings:
        print(warning.format(), file=sys.stderr)

    c_code = codegen.generate(analysis)

    c_file = args.output or (os.path.splitext(args.input)[0] + ".c")
    try:
        with open(c_file, "w", encoding="utf-8") as fh:
            fh.write(c_code)
    except OSError as exc:
        _error(f'не удалось записать "{c_file}": {exc}')
        return 1

    if not args.quiet:
        print(c_code)

    if args.compile or args.run:
        exe_file = _exe_name(c_file)
        status = _compile_c(c_file, exe_file, quiet=args.quiet)
        if status != 0:
            return status
        if args.run:
            return _run_exe(exe_file, quiet=args.quiet)
    return 0


if __name__ == "__main__":
    sys.exit(main())
