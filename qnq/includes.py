# -*- coding: utf-8 -*-
"""Загрузка исходников QnQ и обработка директивы ``Connect;``.

Connect; обрабатывается до парсинга: содержимое подключаемого файла
подставляется в поток строк. Каждая строка несёт настоящий файл и номер
строки, поэтому диагностика указывает на реальное место (дефект D13
версии 1.0 — «номера строк врут после Include;» — закрыт).

Правила (см. docs/v2.0-spec.md):

* файл ищется сначала рядом с включающим файлом, затем в каталоге
  компилятора (там лежит ``stdlib.qnq``);
* каждый файл включается не более одного раза (include-once): диамантовые
  включения не приводят к повторному объявлению функций (дефект D12);
* циклическое включение — ошибка с цепочкой файлов;
* включать файлы за пределами каталога проекта и каталога компилятора
  запрещено (дефект «Include; читает произвольный файл»);
* кодировка исходников — UTF-8 (допускается BOM); иначе понятная ошибка.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import List, Optional, Set

from .diagnostics import QnQError

MAX_INCLUDE_DEPTH = 64

_CONNECT_RE = re.compile(r'^Connect\s*;\s*"([^"]*)"\s*;?$')


@dataclass
class SourceLine:
    """Одна строка исходника с точной позицией."""

    file: str
    line: int
    text: str

    def __repr__(self) -> str:  # pragma: no cover - для отладки
        return f"SourceLine({self.file}:{self.line}, {self.text!r})"


def _strip_comment(line: str) -> str:
    """Убирает комментарий ``#``, не трогая строковые литералы и escape.

    Символ ``#`` начинает комментарий в начале строки или после пробела —
    так же, как в v1.x. Внутри строки (в том числе после ``\\"``) он
    остаётся частью литерала.
    """
    in_string = False
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if in_string:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_string = False
        else:
            if ch == '"':
                in_string = True
            elif ch == "#" and (i == 0 or line[i - 1].isspace()):
                return line[:i].rstrip()
        i += 1
    return line.rstrip()


def _display_path(real_path: str) -> str:
    """Короткий путь для диагностики: relative от cwd, если возможно."""
    try:
        rel = os.path.relpath(real_path, os.getcwd())
    except ValueError:  # разные диски на Windows
        return real_path
    return rel if rel and not rel.startswith("..") else real_path


def _within(path: str, root: str) -> bool:
    """Лежит ли путь (уже realpath) внутри корня (тоже realpath)."""
    path = os.path.normcase(path)
    root = os.path.normcase(root)
    return path == root or path.startswith(root + os.sep)


def _read_file(path: str, display: str) -> List[str]:
    try:
        with open(path, encoding="utf-8-sig") as fh:
            return fh.read().splitlines()
    except FileNotFoundError:
        raise QnQError(f'файл не найден: "{display}"') from None
    except UnicodeDecodeError:
        raise QnQError(
            f'файл "{display}" не является корректным UTF-8; '
            f'сохраните исходник в UTF-8'
        ) from None
    except OSError as exc:
        raise QnQError(f'не удалось прочитать "{display}": {exc}') from None


def _resolve_include(raw_path: str, including_dir: str,
                     compiler_dir: str) -> str:
    """Найти файл Connect; и вернуть его absolute realpath или ошибку."""
    if not raw_path:
        raise QnQError('пустое имя файла в Connect;')
    if os.path.isabs(raw_path):
        raise QnQError(
            f'Connect; с абсолютным путём запрещён: "{raw_path}"; '
            f'укажите путь относительно проекта'
        )
    candidates = [
        os.path.normpath(os.path.join(including_dir, raw_path)),
        os.path.normpath(os.path.join(compiler_dir, raw_path)),
    ]
    for cand in candidates:
        if os.path.isfile(cand):
            return os.path.realpath(cand)
    searched = ", ".join(f'"{_display_path(os.path.realpath(c))}"'
                         for c in candidates)
    raise QnQError(
        f'файл Connect; "{raw_path}" не найден (искали: {searched})'
    )


def load(path: str, compiler_dir: str,
         extra_roots: Optional[List[str]] = None) -> List[SourceLine]:
    """Загрузить программу QnQ, развернув все ``Connect;``.

    :param path: путь к главному файлу (как его указал пользователь).
    :param compiler_dir: каталог компилятора (там ищется stdlib.qnq).
    :param extra_roots: дополнительные разрешённые корни для Connect;
        используется тестовым раннером, чтобы включать файлы из tests/.
    """
    main_path = os.path.abspath(path)
    if not os.path.isfile(main_path):
        raise QnQError(f'исходный файл не найден: "{path}"')

    main_real = os.path.realpath(main_path)
    main_dir = os.path.dirname(main_real)
    roots = [main_dir, os.path.realpath(compiler_dir)]
    if extra_roots:
        roots.extend(os.path.realpath(r) for r in extra_roots)

    included: Set[str] = set()
    result: List[SourceLine] = []

    def walk(real_path: str, display: str, stack: List[str]) -> None:
        if os.path.realpath(real_path) in stack:
            chain = " -> ".join(os.path.basename(p) for p in stack + [real_path])
            raise QnQError(f'циклический Connect;: {chain}')
        if real_path in included:
            return  # include-once
        if len(stack) >= MAX_INCLUDE_DEPTH:
            raise QnQError(
                f'слишком глубокая вложенность Connect; (>{MAX_INCLUDE_DEPTH})'
            )
        included.add(real_path)
        stack = stack + [real_path]
        lines = _read_file(real_path, display)
        base_dir = os.path.dirname(real_path)
        for number, text in enumerate(lines, start=1):
            stripped = _strip_comment(text).strip()
            if not stripped:
                result.append(SourceLine(display, number, text))
                continue
            match = _CONNECT_RE.match(stripped)
            if not match:
                result.append(SourceLine(display, number, text))
                continue
            raw_include = match.group(1)
            try:
                target = _resolve_include(raw_include, base_dir, compiler_dir)
            except QnQError as exc:
                raise QnQError(exc.message, display, number) from None
            if not any(_within(target, root) for root in roots):
                raise QnQError(
                    f'Connect; "{raw_include}" выходит за пределы каталога '
                    f'проекта', display, number
                )
            walk(target, _display_path(target), stack)

    walk(main_real, _display_path(main_real), [])
    return result
