# -*- coding: utf-8 -*-
"""Лексер выражений и строковых литералов QnQ 2.2.

Модуль не знает грамматики инструкций: его задачи —

* :func:`split_instructions` — разрезать физическую строку по разделителю
  инструкций ``\\`` (§4 спецификации 2.0) с учётом строковых литералов и
  комментария ``#``;
* :func:`strip_comment` — снять комментарий со строки (совместимость и
  вспомогательные нужды);
* :func:`tokenize` — превратить текст одного выражения в поток токенов.

Лексические правила (см. §3 и §5 v1.1, §2.0-спеки):

* числа: ``INT`` — ``^[0-9]+$``; ``DOUBLE`` — ``^[0-9]+\\.[0-9]*$`` или
  ``^\\.[0-9]+$`` (``1.5``, ``.5``, ``5.`` допустимы); знак — унарный
  оператор;
* строки: двойные кавычки; escape ``\\n \\t \\r \\\\ \\"``; другая
  UTF-8-последовательность (включая кириллицу) допустима как есть;
  неизвестный escape и незакрытая строка — ошибка; сырой перевод строки
  внутри литерала — ошибка;
* имена: ASCII-идентификаторы ``[A-Za-z_][A-Za-z0-9_]*``;
* операторы: ``== != < <= > >= + - * / % && || !`` (``!`` — унарное
  логическое НЕ, ``!=`` — сравнение); скобки/запятые;
* ``;`` — служебный токен ``OP``: часть форм ``Run; ИМЯ[...]`` и
  ``Length; ИМЯ`` (по §2.0). ``:`` тоже токенизируется как ``OP``, чтобы
  парсер мог выдать подсказку про устаревший ``Run:`` из QnQ 1.x.

Позиция токена — ``file``/``line`` переданной строки плюс ``col``
(1-based столбец в тексте выражения). Все ошибки — :class:`QnQError` с
позицией ``file:line``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple

try:  # пакетный импорт (обычный режим)
    from .diagnostics import QnQError
except ImportError:  # pragma: no cover - запуск файла как отдельного модуля
    from diagnostics import QnQError  # type: ignore

__all__ = [
    "Token",
    "TOKEN_KINDS",
    "strip_comment",
    "split_instructions",
    "tokenize",
]

# Виды токенов (§9 v1.1).
INT = "INT"
DOUBLE = "DOUBLE"
STRING = "STRING"
NAME = "NAME"
LBRACE = "LBRACE"
RBRACE = "RBRACE"
LBRACKET = "LBRACKET"
RBRACKET = "RBRACKET"
LPAREN = "LPAREN"
RPAREN = "RPAREN"
COMMA = "COMMA"
OP = "OP"
EOF = "EOF"

TOKEN_KINDS = (
    INT,
    DOUBLE,
    STRING,
    NAME,
    LBRACE,
    RBRACE,
    LBRACKET,
    RBRACKET,
    LPAREN,
    RPAREN,
    COMMA,
    OP,
    EOF,
)

_ESCAPES = {
    "n": "\n",
    "t": "\t",
    "r": "\r",
    "\\": "\\",
    '"': '"',
}

_OPEN_BRACKETS = {
    "{": LBRACE,
    "}": RBRACE,
    "[": LBRACKET,
    "]": RBRACKET,
    "(": LPAREN,
    ")": RPAREN,
    ",": COMMA,
}


@dataclass
class Token:
    """Один токен выражения.

    ``value``: int для INT, float для DOUBLE, str для STRING/NAME/OP,
    текст скобки/запятой для соответствующих видов, ``None`` для EOF.
    """

    kind: str
    value: object
    file: str
    line: int
    col: int = 1

    def __str__(self) -> str:
        return f"{self.kind}({self.value!r})"


def _is_ident_start(ch: str) -> bool:
    return ch.isascii() and (ch.isalpha() or ch == "_")


def _is_ident_part(ch: str) -> bool:
    return ch.isascii() and (ch.isalnum() or ch == "_")


def strip_comment(line: str) -> str:
    """Убрать из строки комментарий ``#``, не находящийся внутри строки.

    Символ ``#`` вне двойных кавычек начинает комментарий до конца строки.
    Внутри строкового литерала ``#`` — обычный символ; обратный слэш
    экранирует следующий символ. Незакрытая строка ошибкой здесь не
    считается: её диагностирует :func:`tokenize`.
    """

    in_string = False
    escaped = False
    i = 0
    while i < len(line):
        ch = line[i]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
        else:
            if ch == '"':
                in_string = True
            elif ch == "#":
                return line[:i]
        i += 1
    return line


def split_instructions(line: str) -> List[Tuple[int, str]]:
    """Разрезать физическую строку на инструкции по ``\\`` (§4 QnQ 2.0).

    Возвращает список ``(колонка, текст_сегмента)`` в порядке следования.
    Колонка — 1-based позиция первого непробельного символа сегмента в
    физической строке (для диагностики). Пустые сегменты (в том числе
    висящий ``\\`` в конце строки) игнорируются.

    Правила:

    * ``\\`` вне строкового литерала — разделитель; внутри строки
      обратный слэш остаётся частью escape-последовательности и
      разделителем не является;
    * ``#`` вне строкового литерала начинает комментарий до конца
      *физической* строки — в том числе после ``\\``; поэтому инструкций
      после ``#`` в этой строке быть не может;
    * незакрытая строка не ошибка этого уровня — её диагностирует
      :func:`tokenize`.

    Отступ берётся вызывающим парсером по началу физической строки и
    одинаков для всех сегментов.
    """

    segments: List[Tuple[int, int]] = []
    start = 0
    end = len(line)
    in_string = False
    escaped = False
    i = 0
    while i < len(line):
        ch = line[i]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            i += 1
            continue
        if ch == '"':
            in_string = True
            i += 1
            continue
        if ch == "#":
            end = i
            break
        if ch == "\\":
            segments.append((start, i))
            start = i + 1
        i += 1
    segments.append((start, end))

    result: List[Tuple[int, str]] = []
    for begin, finish in segments:
        raw = line[begin:finish]
        stripped = raw.strip()
        if not stripped:
            continue
        leading = len(raw) - len(raw.lstrip())
        result.append((begin + leading + 1, stripped))
    return result


def _read_number(text: str, i: int, file: str, line: int) -> Tuple[Token, int]:
    """Прочитать число начиная с ``i``; вернуть (Token, новый_индекс)."""

    n = len(text)
    start = i
    is_double = False
    if text[i] == ".":
        # .5
        is_double = True
        i += 1
        while i < n and text[i].isdigit():
            i += 1
    else:
        while i < n and text[i].isdigit():
            i += 1
        if i < n and text[i] == ".":
            is_double = True
            i += 1
            while i < n and text[i].isdigit():
                i += 1
    spelling = text[start:i]
    if is_double:
        tok = Token(DOUBLE, float(spelling), file, line, start + 1)
    else:
        tok = Token(INT, int(spelling), file, line, start + 1)
    return tok, i


def _read_string(text: str, i: int, file: str, line: int) -> Tuple[Token, int]:
    """Прочитать строковый литерал (``i`` — индекс открывающей кавычки)."""

    n = len(text)
    start = i
    i += 1
    chars: List[str] = []
    while True:
        if i >= n:
            raise QnQError("незакрытая строка (пропущена закрывающая кавычка)",
                           file, line)
        ch = text[i]
        if ch == '"':
            i += 1
            break
        if ch in ("\n", "\r"):
            raise QnQError("сырой перевод строки внутри строкового литерала",
                           file, line)
        if ch == "\\":
            i += 1
            if i >= n:
                raise QnQError("незакрытая строка (пропущена закрывающая кавычка)",
                               file, line)
            esc = text[i]
            if esc not in _ESCAPES:
                raise QnQError(
                    f'неизвестная escape-последовательность "\\{esc}"',
                    file, line,
                )
            chars.append(_ESCAPES[esc])
            i += 1
        else:
            chars.append(ch)
            i += 1
    return Token(STRING, "".join(chars), file, line, start + 1), i


def tokenize(text: str, file: str, line: int) -> List[Token]:
    """Разбить текст выражения на токены; последний токен — ``EOF``.

    Ошибки (неизвестный символ, неизвестный escape, незакрытая строка)
    бросаются как :class:`QnQError` с переданными ``file``/``line``.
    """

    tokens: List[Token] = []
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]

        if ch in " \t\r\n":
            i += 1
            continue

        if ch.isdigit() or (ch == "." and i + 1 < n and text[i + 1].isdigit()):
            tok, i = _read_number(text, i, file, line)
            tokens.append(tok)
            continue

        if ch == '"':
            tok, i = _read_string(text, i, file, line)
            tokens.append(tok)
            continue

        if _is_ident_start(ch):
            start = i
            i += 1
            while i < n and _is_ident_part(text[i]):
                i += 1
            tokens.append(Token(NAME, text[start:i], file, line, start + 1))
            continue

        if ch in "{}[](),":
            tokens.append(Token(_OPEN_BRACKETS[ch], ch, file, line, i + 1))
            i += 1
            continue

        if ch in ":;":
            # `Run; ...` / `Length; ...` — часть формы выражения (2.0);
            # `:` и `Len;` дополнительно нужны для подсказок о 1.x.
            tokens.append(Token(OP, ch, file, line, i + 1))
            i += 1
            continue

        if ch == "=":
            if i + 1 < n and text[i + 1] == "=":
                tokens.append(Token(OP, "==", file, line, i + 1))
                i += 2
                continue
            raise QnQError('неизвестный символ "=" (сравнение записывается "==")',
                           file, line)

        if ch == "!":
            if i + 1 < n and text[i + 1] == "=":
                tokens.append(Token(OP, "!=", file, line, i + 1))
                i += 2
                continue
            # QnQ 2.2: унарное логическое НЕ.
            tokens.append(Token(OP, "!", file, line, i + 1))
            i += 1
            continue

        if ch == "&":
            if i + 1 < n and text[i + 1] == "&":
                tokens.append(Token(OP, "&&", file, line, i + 1))
                i += 2
                continue
            raise QnQError(
                'неизвестный символ "&" (логическое И записывается "&&")',
                file, line,
            )

        if ch == "|":
            if i + 1 < n and text[i + 1] == "|":
                tokens.append(Token(OP, "||", file, line, i + 1))
                i += 2
                continue
            raise QnQError(
                'неизвестный символ "|" (логическое ИЛИ записывается "||")',
                file, line,
            )

        if ch == "<":
            if i + 1 < n and text[i + 1] == "=":
                tokens.append(Token(OP, "<=", file, line, i + 1))
                i += 2
            else:
                tokens.append(Token(OP, "<", file, line, i + 1))
                i += 1
            continue

        if ch == ">":
            if i + 1 < n and text[i + 1] == "=":
                tokens.append(Token(OP, ">=", file, line, i + 1))
                i += 2
            else:
                tokens.append(Token(OP, ">", file, line, i + 1))
                i += 1
            continue

        if ch in "+-*/%":
            tokens.append(Token(OP, ch, file, line, i + 1))
            i += 1
            continue

        raise QnQError(f'неизвестный символ "{ch}"', file, line)

    tokens.append(Token(EOF, None, file, line, n + 1))
    return tokens
