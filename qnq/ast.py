# -*- coding: utf-8 -*-
"""Абстрактное синтаксическое дерево QnQ 2.2.

Модуль содержит только датаклассы (без логики), по контракту §9
спецификации v1.1 с дополнениями §4 спецификации v2.1. Дерево строится парсером (:mod:`qnq.parser`) и затем
мутируется анализатором (:mod:`qnq.analyzer`), который добавляет к узлам
вычисленные поля (``expr.type``, ``Var.variable``, ``Call.function`` и
т.п.). Поэтому датаклассы не ``frozen`` и не используют ``__slots__``:
произвольные атрибуты должны быть допустимы.

Соглашения:

* ``Module.items`` — список :class:`Stmt` и :class:`Func` в порядке
  исходника (включая глобальные ``Set``, инструкции ``main`` и функции).
* У каждой инструкции и каждого выражения есть ``file`` и ``line`` —
  позиция в *исходном* файле (с учётом ``Connect;``).
* Блок ``If`` хранит ветки в ``branches``; у ``OrIf`` есть условие, у
  ``Or`` условие ``None``. ``IfBranch.file/line`` — позиция заголовка
  ветки (``If``/``OrIf``/``Or``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Union

__all__ = [
    "Module",
    "Stmt",
    "Local",
    "Set",
    "Tell",
    "Listen",
    "RunStmt",
    "Return",
    "Break",
    "Continue",
    "IfBranch",
    "If",
    "Loop",
    "Param",
    "Func",
    "Expr",
    "IntLit",
    "DoubleLit",
    "StrLit",
    "Var",
    "Index",
    "Call",
    "Len",
    "Binary",
    "Unary",
]


@dataclass
class Module:
    """Вся программа: элементы верхнего уровня в порядке исходника."""

    items: List[object] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Инструкции
# ---------------------------------------------------------------------------


@dataclass
class Stmt:
    """Базовая инструкция: позиция в исходном файле."""

    file: str
    line: int


@dataclass
class Local(Stmt):
    """Объявление ``Set``: обычное, литерал массива или массив заданного размера.

    * обычное объявление: ``expr`` задано, ``elements is None``, ``tag is None``;
    * литерал массива: ``expr is None``, ``elements`` — элементы,
      ``tag`` — идентификатор в квадратных скобках (игнорируется анализатором);
    * объявление с размером (QnQ 2.1, ``Set number ИМЯ[N];``): ``expr is None``,
      ``elements is None``, ``tag is None``, ``elem_keyword`` — ключевое слово
      типа элемента (``'number'``/``'decimal'``/``'text'``), ``declared_size`` —
      размер (целое > 0).
    """

    name: str
    expr: Optional["Expr"]
    elements: Optional[List["Expr"]]
    tag: Optional[str]
    elem_keyword: Optional[str] = None
    declared_size: Optional[Union[int, str]] = None


@dataclass
class Set(Stmt):
    """``Set; NAME = <expr>`` / ``Set; NAME {idx} = <expr>``."""

    name: str
    index: Optional["Expr"]
    expr: "Expr"


@dataclass
class Tell(Stmt):
    """``Tell; <expr>``."""

    expr: "Expr"


@dataclass
class Listen(Stmt):
    """``Ask; NAME`` / ``Ask; NAME {idx}``."""

    name: str
    index: Optional["Expr"]


@dataclass
class RunStmt(Stmt):
    """``Run; NAME [args...]`` как инструкция (результат отбрасывается)."""

    name: str
    args: List["Expr"]


@dataclass
class Return(Stmt):
    """``Return; <expr>`` или ``Return;`` (``expr is None``)."""

    expr: Optional["Expr"]


@dataclass
class Break(Stmt):
    """``Break;`` — выход из ближайшего ``Repeat`` (QnQ 2.2).

    Допустимость (только внутри тела цикла) проверяет анализатор; парсер
    строит узел в любом месте.
    """


@dataclass
class Continue(Stmt):
    """``Continue;`` — переход к проверке условия ближайшего ``Repeat`` (2.2)."""


@dataclass
class IfBranch:
    """Одна ветка конструкции ``If``/``OrIf``/``Or``.

    ``cond is None`` — ветка ``Or;``. ``file/line`` — позиция заголовка
    ветки. ``body`` — инструкции тела (без ``Func``: функции только
    верхнего уровня).
    """

    cond: Optional["Expr"]
    body: List["Stmt"]
    file: str
    line: int


@dataclass
class If(Stmt):
    """``If <expr>; do`` с цепочкой ``OrIf``/``Or``."""

    branches: List[IfBranch]


@dataclass
class Loop(Stmt):
    """``Loop <expr>; do``."""

    cond: "Expr"
    body: List["Stmt"]


@dataclass
class Param:
    """Параметр функции.

    ``annotation`` — ``'int'``, ``'double'``, ``'str'``, ``'Array'`` или
    ``None``, если тип не указан (выводится анализатором по вызовам).
    """

    name: str
    annotation: Optional[str]


@dataclass
class Func:
    """``func NAME [params]; for`` — функция верхнего уровня."""

    name: str
    params: List[Param]
    body: List[Stmt]
    file: str
    line: int


# ---------------------------------------------------------------------------
# Выражения
# ---------------------------------------------------------------------------


@dataclass
class Expr:
    """Базовое выражение: позиция в исходном файле."""

    file: str
    line: int


@dataclass
class IntLit(Expr):
    """Целочисленный литерал (``123``)."""

    value: int


@dataclass
class DoubleLit(Expr):
    """Вещественный литерал (``1.5``, ``.5``, ``5.``)."""

    value: float


@dataclass
class StrLit(Expr):
    """Строковый литерал; ``value`` уже без кавычек и с раскрытыми escape."""

    value: str


@dataclass
class Var(Expr):
    """Обращение к переменной/параметру по имени."""

    name: str


@dataclass
class Index(Expr):
    """Чтение элемента массива: ``NAME { expr }`` (глубина ровно одна)."""

    name: str
    index: "Expr"


@dataclass
class Call(Expr):
    """Вызов функции в выражении: ``Run; NAME[args]``."""

    name: str
    args: List["Expr"]


@dataclass
class Len(Expr):
    """``Length; NAME`` или ``Length; NAME{index}`` (QnQ 2.1).

    ``index is None`` — длина строки или число элементов массива; иначе —
    длина строки в элементе ``text``-массива (или иной покомпонентный смысл,
    который проверяет анализатор).
    """

    name: str
    index: Optional["Expr"] = None


@dataclass
class Binary(Expr):
    """Бинарная операция.

    ``op`` — один из ``+ - * / %`` либо ``== != < <= > >=``.
    """

    op: str
    left: "Expr"
    right: "Expr"


@dataclass
class Unary(Expr):
    """Унарная операция ``+`` или ``-``."""

    op: str
    operand: "Expr"
