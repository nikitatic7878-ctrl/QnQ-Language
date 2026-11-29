# -*- coding: utf-8 -*-
"""Модель типов QnQ 2.1 и записи таблицы символов.

Внутренние имена типов остаются прежними (``int``/``double``/``str``/
``array``/``void``) — на них завязаны codegen и анализатор. Пользователю
же показываются имена QnQ 2.0 (спецификация ``docs/v2.0-spec.md`` §3):

    int    → number
    double → decimal
    str    → text
    array  → number[3], decimal[], text[2]
    void   → void

QnQ 2.1 добавляет в `Type` флаг ``buffered``: для ``text``-массивов он
означает, что элементы — независимые буферы ``char[256]`` (а не указатели),
поэтому запись элемента копирует строку (см. ``docs/v2.1-spec.md`` §2).

Единственный источник пользовательских имён типов — :func:`type_name`;
все диагностические сообщения обязаны использовать именно его, чтобы не
утекали внутренние ``int``/``double``/``str``.

Массивы хранят тип элемента и, если он известен на этапе компиляции,
фиксированный размер (для локальных и глобальных массивов). Для
параметров-массивов размер неизвестен (``size is None``). Отдельный тип
``unknown`` используется только на «сборной» фазе анализа (см. analyzer),
в готовом дереве он появляться не должен.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


#: Внутреннее имя kind → пользовательское имя типа QnQ 2.0 (§3).
_DISPLAY_NAMES = {
    "int": "number",
    "double": "decimal",
    "str": "text",
}


@dataclass(frozen=True)
class Type:
    """Тип QnQ. ``frozen`` — чтобы типы можно было класть в множества/словари."""

    kind: str                              # 'int'|'double'|'str'|'void'|'array'|'unknown' (внутренние)
    elem: Optional["Type"] = None          # тип элемента для array
    size: Optional[int] = None             # размер массива (None — неизвестен)
    buffered: bool = False                 # text-массив: элементы — char[256] (2.1)

    def is_array(self) -> bool:
        return self.kind == "array"

    def __str__(self) -> str:
        return type_name(self)


INT = Type("int")
DOUBLE = Type("double")
STR = Type("str")
VOID = Type("void")
UNKNOWN = Type("unknown")


def array_of(elem: Type, size: Optional[int] = None,
             buffered: bool = False) -> Type:
    """Тип массива: элемент, (необязательно) размер и признак буферных элементов.

    ``buffered=True`` используется для ``text``-массивов QnQ 2.1: каждый
    элемент — отдельный буфер ``char[256]``, запись копирует строку.
    """
    return Type("array", elem=elem, size=size, buffered=buffered)


def is_numeric(t: Type) -> bool:
    """Является ли тип числовым (int или double)."""
    return t.kind in ("int", "double")


def is_unknown(t: Type) -> bool:
    return t.kind == "unknown"


def promote_numeric(a: Type, b: Type) -> Type:
    """Общий числовой тип: double, если хотя бы один операнд double."""
    if a.kind == "double" or b.kind == "double":
        return DOUBLE
    return INT


def type_name(t: Type) -> str:
    """Пользовательское имя типа QnQ 2.0 для диагностики и документации.

    ``int`` → ``number``, ``double`` → ``decimal``, ``str`` → ``text``;
    массивы — ``number[3]``, ``decimal[]``, ``text[2]``; ``void`` — ``void``.
    """
    if t.kind == "array":
        elem = type_name(t.elem) if t.elem is not None else "unknown"
        return f"{elem}[{t.size}]" if t.size is not None else f"{elem}[]"
    return _DISPLAY_NAMES.get(t.kind, t.kind)


@dataclass
class Variable:
    """Запись таблицы символов: переменная, параметр или глобал.

    ``is_buffer`` означает, что строка хранится как изменяемый буфер
    ``char[256]`` (глобалы и локальные переменные), в отличие от строкового
    параметра и строкового литерала, которые в C являются ``const char*``.
    """

    name: str                  # имя в QnQ
    c_name: str                # имя в генерируемом C (пока совпадает)
    type: Type
    kind: str                  # 'global' | 'local' | 'param'
    is_buffer: bool = False
    array_size: Optional[int] = None

    def describe(self) -> str:
        """Короткое описание для сообщений об ошибках."""
        return f'{self.name} (тип {type_name(self.type)})'
