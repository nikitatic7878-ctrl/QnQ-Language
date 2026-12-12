# -*- coding: utf-8 -*-
"""Семантический анализ QnQ 2.1: области видимости, вывод и проверка типов.

Модуль реализует правила анализа QnQ (поведение §4/§7 спецификации v1.1
не менялось в 2.0; изменились только ключевые слова и имена типов):

* области видимости ``global``/``local``/``param`` с блочными вложенными
  областями и запретом затенения внутри одной области;
* двухфазный анализ: сначала «сборная» (lenient) фаза, которая выводит типы
  параметров по всем вызовам ``Run;`` и типы возврата по всем ``Return;``
  (до 8 проходов до сходимости), затем строгая (strict) фаза, которая
  проверяет все правила и бросает :class:`qnq.diagnostics.QnQError`;
* проверка типов во всех конструкциях, константные индексы, запрет ``void``
  в выражениях, анализ всех путей возврата, зарезервированные имена
  (ключевые слова QnQ 2.0 и имена встроенных 2.1), повторные объявления,
  предупреждения о неоднозначностях;
* аннотации параметров QnQ 2.0 (``number``/``decimal``/``text``/``list``);
  сообщения пользователю используют имена типов QnQ 2.0 через
  :func:`qnq.types.type_name`; внутренние kind не менялись.

Возможности QnQ 2.1 (:file:`docs/v2.1-spec.md`):

* реестр встроенных функций (:data:`BUILTIN_NAMES`, :data:`_BUILTIN_SIGNATURES`)
  с проверкой арности/типов; ``void``-встроенные — только как инструкция;
* sized-объявления ``Set number|decimal|text ИМЯ[N];`` — массив заданного
  размера (1..1_000_000), тип элемента по ключевому слову;
* буферные ``text``-массивы (``Type.buffered=True``): литералы и sized,
  ``SetTo;`` элемента копирует строку, ``Length; ИМЯ{idx}`` — длина строки,
  запрет передачи ``text``-массива в параметр ``as list``;
* массивы ``number``/``decimal`` в ``as list`` инвариантны по типу элемента.

Возможности QnQ 2.2 (:file:`docs/v2.2-spec.md`):

* логические операторы ``&&``/``||`` (оба операнда и результат — ``number``,
  short-circuit на стороне codegen) и унарный ``!`` (операнд/результат
  ``number``);
* ``Break;``/``Continue;`` — только внутри тела ``Repeat`` (счётчик
  :attr:`_Checker.loop_depth`, на любой глубине вложенных ``If``);
* новые встроенные: аргументы командной строки (``ArgCount``/``Arg``),
  файлы (``OpenAppend``/``Seek``/``FileSize``/``Exists``/``ReadAll``),
  строки (``Trim``/``Replace``/``StartsWith``/``EndsWith``/``ToLower``/
  ``ToUpper``/``ParseDecimal``) и ``Exit`` (только как инструкция);
  их имена — в резерве.

Контракт мутаций AST (§9): анализатор заполняет ``expr.type``,
``Var.variable``, ``Index.variable``, ``Call.function`` (``None`` — для
встроенной), ``Len.variable``, ``Local.declared``, ``Set.variable``,
``Listen.variable``, ``RunStmt.function`` (``None`` — для встроенной),
``Binary.is_concat``/``Binary.str_compare``, ``Func.info`` и ``Func.c_name``.
Генератор кода работает только с результатом строгой фазы.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from . import ast
from .diagnostics import QnQError, Warning
from .types import (
    DOUBLE,
    INT,
    STR,
    UNKNOWN,
    VOID,
    Type,
    Variable,
    array_of,
    is_numeric,
    is_unknown,
    promote_numeric,
    type_name,
)


__all__ = ["FunctionInfo", "Analysis", "analyze", "BUILTIN_NAMES"]


# ---------------------------------------------------------------------------
# Зарезервированные имена (§4.3)
# ---------------------------------------------------------------------------

#: Ключевые слова C11 (и близких стандартов, чтобы имена не конфликтовали с C).
_C_KEYWORDS = frozenset(
    """
    auto break case char const continue default do double else enum extern
    float for goto if inline int long register restrict return short signed
    sizeof static struct switch typedef union unsigned void volatile while
    _Alignas _Alignof _Atomic _Bool _Complex _Generic _Imaginary _Noreturn
    _Static_assert _Thread_local alignas alignof bool constexpr false nullptr
    static_assert thread_local true typeof typeof_unqual
    """.split()
)

#: Имена функций стандартной библиотеки C, с которыми не должны конфликтовать
#: генерируемые идентификаторы (§4.3: ``printf``, ``scanf``, ``strlen``, …).
_C_LIBRARY = frozenset(
    """
    printf scanf strlen malloc calloc realloc free fgets snprintf sprintf
    sscanf vprintf vfprintf vsnprintf strcmp strncmp strcpy strncpy strcat
    strncat memcpy memmove memset memcmp strchr strrchr strstr strcspn strspn
    strtok strerror strdup strndup strcasecmp strncasecmp strcoll strxfrm
    exit abort atexit getchar putchar puts fputs gets fputc putc ferror feof
    clearerr fopen fclose fread fwrite fprintf fflush fseek ftell rewind
    remove rename perror getline ungetc setvbuf tmpfile tmpnam
    atoi atol atoll atof strtol strtoul strtoll strtoull strtod rand srand
    abs labs llabs div ldiv qsort bsearch time clock getenv system setlocale
    tolower toupper isdigit isalpha isalnum isspace isupper islower ispunct
    isprint isxdigit iscntrl isgraph
    sin cos tan asin acos atan atan2 sqrt pow floor ceil fabs log log10 exp
    fmod round
    """.split()
)

_RESERVED_EXTRA = frozenset({"main"})

_RESERVED_PREFIX = "qnq_"

#: Ключевые слова QnQ 2.0 (docs/v2.0-spec.md §6): их нельзя использовать
#: как имена переменных, параметров и функций. Часть из них совпадает с
#: ключевыми словами C11, часть добавляется только в QnQ (Set, Tell, …).
_QNQ_KEYWORDS_2_0 = frozenset(
    """
    Set SetTo Tell Ask func Return Run Repeat If OrIf Or Length Connect as
    number decimal text list for do
    """.split()
)

#: Ключевые слова QnQ 2.2 (§2 v2.2): управляющие инструкции внутри Repeat.
_QNQ_KEYWORDS_2_2 = frozenset({"Break", "Continue"})

#: Аннотации типов параметров (§9 v1.1 сохраняется в 2.0): пользовательские
#: имена QnQ 2.0 и внутренние имена AST → внутренний kind. ``list``/``Array``
#: — массив, тип элемента выводится по вызовам.
#:
#: Парсер QnQ 2.0 нормализует пользовательские ``as number|decimal|text|list``
#: во внутренние имена §9 (``int|double|str|Array``), поэтому здесь приняты
#: оба варианта. Диагностику устаревших аннотаций 1.x (§5 v2.0) выдаёт парсер
#: на этапе разбора — в AST старые имена попадают уже как внутренние.
_ANNOTATION_KINDS = {
    "number": "int",
    "decimal": "double",
    "text": "str",
    "list": "array",
    "int": "int",
    "double": "double",
    "str": "str",
    "Array": "array",
}

#: Ключевые слова для sized-объявлений QnQ 2.1: ``Set number A[10];``.
#: Значение — внутренний kind; ``elem_keyword`` в Local может прийти как в
#: пользовательском виде (``number``), так и нормализованным парсером.
_ELEM_KEYWORD_KINDS = {
    "number": "int",
    "decimal": "double",
    "text": "str",
    "int": "int",
    "double": "double",
    "str": "str",
}

#: Допустимый диапазон размеров sized-массивов (§2 v2.1).
_MIN_DECLARED_SIZE = 1
_MAX_DECLARED_SIZE = 1_000_000

#: Встроенные функции QnQ 2.1 (§1 v2.1): имя → (типы аргументов, результат).
#: Аргументы проверяются по обычным правилам совместимости (number принимает
#: int, decimal — int/double, text — только str). ``void``-встроенные
#: допустимы только как инструкция ``Run; ...``.
_BUILTIN_SIGNATURES = {
    # -- строки (§1.1) --
    "CharCode": ([STR, INT], INT),
    "Chr": ([INT], STR),
    "Substr": ([STR, INT, INT], STR),
    "IndexOf": ([STR, STR], INT),
    "ParseInt": ([STR], INT),
    "ToText": ([INT], STR),
    # -- файлы и стандартный вывод (§1.2) --
    "OpenRead": ([STR], INT),
    "OpenWrite": ([STR], INT),
    "ReadLine": ([INT], STR),
    "Eof": ([INT], INT),
    "Write": ([INT, STR], VOID),
    "WriteLine": ([INT, STR], VOID),
    "Close": ([INT], VOID),
    "WriteOut": ([STR], VOID),
    "WriteOutLine": ([STR], VOID),
    "Fail": ([STR], VOID),
    # -- QnQ 2.2: аргументы командной строки (§3) --
    "ArgCount": ([], INT),
    "Arg": ([INT], STR),
    # -- QnQ 2.2: файловый ввод-вывод (§4) --
    "OpenAppend": ([STR], INT),
    "Seek": ([INT, INT], INT),
    "FileSize": ([INT], INT),
    "Exists": ([STR], INT),
    "ReadAll": ([INT], STR),
    # -- QnQ 2.2: строки (§5) --
    "Trim": ([STR], STR),
    "Replace": ([STR, STR, STR], STR),
    "StartsWith": ([STR, STR], INT),
    "EndsWith": ([STR, STR], INT),
    "ToLower": ([STR], STR),
    "ToUpper": ([STR], STR),
    "ParseDecimal": ([STR], DOUBLE),
    # -- QnQ 2.2: выход (§6) --
    "Exit": ([INT], VOID),
}

#: Публичный список встроенных имён: codegen определяет встроенную по имени.
BUILTIN_NAMES = frozenset(_BUILTIN_SIGNATURES)


def _is_reserved(name: str) -> bool:
    """Зарезервировано ли имя для переменной/функции.

    §4.3 v1.1 + §6 v2.0 + §1 v2.1 + §2 v2.2: ключевые слова QnQ/C11,
    ``main``, имена C-функций, префикс ``qnq_`` и имена встроенных функций.
    """
    if name in _RESERVED_EXTRA:
        return True
    if name in _QNQ_KEYWORDS_2_0 or name in _QNQ_KEYWORDS_2_2:
        return True
    if name in BUILTIN_NAMES:
        return True
    if name in _C_KEYWORDS or name in _C_LIBRARY:
        return True
    return name.startswith(_RESERVED_PREFIX)


def _is_text_array(t: Type) -> bool:
    """Является ли тип ``text``-массивом (буферным массивом строк, §2 v2.1)."""
    return (t.kind == "array" and t.elem is not None
            and t.elem.kind == "str")


def _parse_declared_size(raw, node):
    """Разобрать и проверить размер sized-объявления (§2 v2.1).

    Возвращает целое число 1..1_000_000; при нарушении — QnQError с позицией.
    ``raw`` может быть int (парсер уже разобрал) или str (сырой текст).
    """
    if isinstance(raw, bool):  # bool — подкласс int, отсекаем отдельно
        raise _error("размер массива должен быть целым числом", node)
    if isinstance(raw, int):
        size = raw
    elif isinstance(raw, str):
        text = raw.strip()
        try:
            size = int(text, 10)
        except ValueError:
            raise _error(
                f'размер массива должен быть целым числом, получено "{raw}"',
                node,
            )
    else:
        raise _error("размер массива должен быть целым числом", node)
    if not (_MIN_DECLARED_SIZE <= size <= _MAX_DECLARED_SIZE):
        raise _error(
            f'размер массива должен быть от {_MIN_DECLARED_SIZE} до '
            f'{_MAX_DECLARED_SIZE}, получено {size}',
            node,
        )
    return size


def _elem_type_for_keyword(keyword, node) -> Type:
    """Тип элемента sized-объявления по ключевому слову (§2 v2.1)."""
    kind = _ELEM_KEYWORD_KINDS.get(keyword)
    if kind == "int":
        return INT
    if kind == "double":
        return DOUBLE
    if kind == "str":
        return STR
    raise _error(
        f'неизвестный тип элемента массива "{keyword}": '
        f'ожидается number, decimal или text',
        node,
    )


def _local_sized_info(stmt):
    """Вернуть (elem_keyword, declared_size) для sized-Local, иначе (None, None).

    Поля ``elem_keyword``/``declared_size`` добавляет парсер 2.1 (§4 v2.1);
    читаем защитно, чтобы анализатор работал и со старым AST.
    """
    elem_keyword = getattr(stmt, "elem_keyword", None)
    declared_size = getattr(stmt, "declared_size", None)
    return elem_keyword, declared_size


def _is_break_stmt(node) -> bool:
    """Является ли узел инструкцией ``Break;`` (§2 v2.2).

    Класс ``ast.Break`` появляется в AST вместе с парсером 2.2; читаем его
    защитно через ``getattr``, чтобы модуль работал и до этой правки.
    """
    break_class = getattr(ast, "Break", None)
    return break_class is not None and isinstance(node, break_class)


def _is_continue_stmt(node) -> bool:
    """Является ли узел инструкцией ``Continue;`` (§2 v2.2)."""
    continue_class = getattr(ast, "Continue", None)
    return continue_class is not None and isinstance(node, continue_class)


def _is_jump_stmt(node) -> bool:
    """``Break;`` или ``Continue;`` (обе инструкции без выражения)."""
    return _is_break_stmt(node) or _is_continue_stmt(node)


def _validate_annotation(annotation: str, node) -> None:
    """Проверить аннотацию типа параметра (§3 v2.0).

    В AST допускаются как внутренние имена §9 (``int``/``double``/``str``/
    ``Array``), так и пользовательские ``number``/``decimal``/``text``/
    ``list``. Всё остальное — ошибка.
    """
    if annotation in _ANNOTATION_KINDS:
        return
    raise _error(
        f'неизвестная аннотация типа "{annotation}": '
        f'ожидается number, decimal, text или list',
        node,
    )


# ---------------------------------------------------------------------------
# Публичные структуры (§9)
# ---------------------------------------------------------------------------


@dataclass
class FunctionInfo:
    """Полное описание функции: узел AST, параметры и тип возврата."""

    node: object                       # ast.Func
    params: List[Variable]
    return_type: Type


@dataclass
class Analysis:
    """Результат анализа: AST с аннотациями, глобалы и функции в порядке исходника."""

    module: object                     # ast.Module
    globals: List[Variable] = field(default_factory=list)
    functions: List[FunctionInfo] = field(default_factory=list)
    warnings: List[Warning] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Вспомогательные функции
# ---------------------------------------------------------------------------


def _error(message: str, node) -> QnQError:
    """Создать QnQError с позицией узла AST (у узлов есть поля file/line)."""
    return QnQError(message, getattr(node, "file", None), getattr(node, "line", None))


def _arguments_word(n: int) -> str:
    """Русская форма слова «аргумент» для сообщений (1 аргумент, 2 аргумента…)."""
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} аргумент"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return f"{n} аргумента"
    return f"{n} аргументов"


def _literal_number(expr) -> Optional[float]:
    """Числовое значение литерала (с учётом унарного знака) или None."""
    if isinstance(expr, ast.IntLit):
        return expr.value
    if isinstance(expr, ast.DoubleLit):
        return expr.value
    if isinstance(expr, ast.Unary) and expr.op in ("+", "-"):
        value = _literal_number(expr.operand)
        if value is not None:
            return -value if expr.op == "-" else value
    return None


def _const_int(expr) -> Optional[int]:
    """Целое значение константного выражения (литерал + унарный знак)."""
    if isinstance(expr, ast.IntLit):
        return expr.value
    if isinstance(expr, ast.Unary) and expr.op in ("+", "-"):
        value = _const_int(expr.operand)
        if value is not None:
            return -value if expr.op == "-" else value
    return None


def _resolve_elem_type(elem_types: List[Type]) -> Type:
    """Тип элемента массива по наблюдённым типам.

    Типы элементов массива-параметра инвариантны: C-указатель нельзя
    привести из ``int*`` в ``double*``, поэтому смешение ``number[]`` и
    ``decimal[]`` в вызовах одной функции не «расширяется» до ``decimal``
    (это давало английскую ошибку gcc), а трактуется как неоднозначность
    по §4.9 — элемент ``number``. Несовместимый вызов затем ловится
    проверкой аргументов с понятной диагностикой QnQ.
    """
    known = [t for t in elem_types if not is_unknown(t)]
    if not known:
        return INT  # неоднозначность — по §4.9 для ``as list`` принимаем number
    kinds = {t.kind for t in known}
    if kinds == {"str"}:
        return STR
    if kinds <= {"int", "double"} and len(kinds) == 1:
        return INT if "int" in kinds else DOUBLE
    # Смешение number/decimal или text с числами — неоднозначно: number.
    return INT



def _resolve_scalar(types: List[Type]):
    """Общий скалярный тип; возвращает (type, conflict)."""
    kinds = {t.kind for t in types}
    if kinds <= {"int", "double"}:
        return (DOUBLE if "double" in kinds else INT), False
    if kinds == {"str"}:
        return STR, False
    return INT, True


def _effective_params(func, current: List[Type]) -> List[Type]:
    """Типы параметров, известные на начало очередного lenient-прохода."""
    result: List[Type] = []
    for i, param in enumerate(func.params):
        kind = _ANNOTATION_KINDS.get(param.annotation)
        if kind == "int":
            result.append(INT)
        elif kind == "double":
            result.append(DOUBLE)
        elif kind == "str":
            result.append(STR)
        elif kind == "array":
            cur = current[i] if i < len(current) else None
            if cur is not None and cur.kind == "array" and cur.elem is not None:
                result.append(cur)
            else:
                result.append(array_of(UNKNOWN, None))
        else:
            result.append(current[i] if i < len(current) else UNKNOWN)
    return result


def _resolve_param_type(func, index: int, param, observed: List[Type],
                        report: bool) -> Type:
    """Вывести итоговый тип параметра по аннотации и наблюдённым аргументам."""
    observed = [t for t in observed if not is_unknown(t)]
    annotation_kind = _ANNOTATION_KINDS.get(param.annotation)
    if annotation_kind == "int":
        return INT
    if annotation_kind == "double":
        return DOUBLE
    if annotation_kind == "str":
        return STR
    if annotation_kind == "array":
        elems = [t.elem for t in observed
                 if t.kind == "array" and t.elem is not None
                 and not is_unknown(t.elem)]
        if not elems and not report:
            return array_of(UNKNOWN, None)
        return array_of(_resolve_elem_type(elems), None)

    arrays = [t for t in observed if t.kind == "array"]
    scalars = [t for t in observed if t.kind != "array"]

    # В промежуточных проходах пустой набор наблюдений — это «пока
    # неизвестно» (UNKNOWN), а не int: иначе ранний дефолт int загрязнял бы
    # накопленные наблюдения и давал ложные конфликты.
    if arrays and scalars and report:
        raise _error(
            f'конфликт типов параметров функции "{func.name}": '
            f'параметр "{param.name}" вызывается и с массивом, и со скаляром',
            func,
        )
    if arrays and not scalars:
        elems = [t.elem for t in arrays if t.elem is not None
                 and not is_unknown(t.elem)]
        if not elems and not report:
            return array_of(UNKNOWN, None)
        return array_of(_resolve_elem_type(elems), None)
    if arrays:
        return UNKNOWN if not report else INT
    if not scalars:
        return UNKNOWN if not report else INT

    resolved, conflict = _resolve_scalar(scalars)
    if conflict:
        if report:
            kinds = ", ".join(sorted({type_name(t) for t in scalars}))
            raise _error(
                f'конфликт типов параметров функции "{func.name}": '
                f'параметр "{param.name}" вызывается с типами {kinds}',
                func,
            )
        return INT
    return resolved


def _resolve_return_type(func, observed: List[Type], report: bool) -> Type:
    """Вывести тип возврата функции по всем ``Return; <expr>``."""
    observed = [t for t in observed if not is_unknown(t)]
    if not observed:
        return VOID
    # Массивы нельзя возвращать; строгая фаза сообщит об этом точнее,
    # поэтому здесь считаем возврат скалярным и даём не-void тип.
    scalars = [t for t in observed if t.kind != "array"]
    if not scalars:
        return INT
    resolved, conflict = _resolve_scalar(scalars)
    if conflict:
        if report:
            kinds = ", ".join(sorted({type_name(t) for t in scalars}))
            raise _error(
                f'конфликт типов возврата функции "{func.name}": {kinds}',
                func,
            )
        return INT
    return resolved


def _always_returns(body: List[object]) -> bool:
    """Заканчиваются ли все пути исполнения блока явным ``Return;``."""
    for stmt in body:
        if isinstance(stmt, ast.Return):
            return True
        if isinstance(stmt, ast.If):
            branches = list(stmt.branches)
            if not branches or branches[-1].cond is not None:
                continue  # нет ветки Or — путь «мимо» возможен
            if all(_always_returns(branch.body) for branch in branches):
                return True
    return False


def _has_value_return(body: List[object]) -> bool:
    """Есть ли в теле функции хотя бы один ``Return; <expr>``."""
    for stmt in body:
        if isinstance(stmt, ast.Return) and stmt.expr is not None:
            return True
        if isinstance(stmt, ast.If):
            for branch in stmt.branches:
                if _has_value_return(branch.body):
                    return True
        elif isinstance(stmt, ast.Loop):
            if _has_value_return(stmt.body):
                return True
    return False


# ---------------------------------------------------------------------------
# Фаза сбора (lenient): обход без ошибок, сбор вызовов и возвратов
# ---------------------------------------------------------------------------


class _LenientCollector:
    """Мягкий проход по дереву: копит типы аргументов вызовов и возвратов.

    Ошибки не бросаются: неизвестные типы обозначаются ``UNKNOWN`` и не
    участвуют в выводе (§7). Наблюдения накапливаются между проходами —
    так типы только уточняются и не «осциллируют» между проходами.
    """

    def __init__(self, funcs: Dict[str, object], effective: Dict[str, List[Type]],
                 ret_types: Dict[str, Type],
                 observed_calls: Dict[str, List[List[Type]]],
                 observed_returns: Dict[str, List[Type]]) -> None:
        self.funcs = funcs
        self.effective = effective
        self.ret_types = ret_types
        self.observed_calls = observed_calls
        self.observed_returns = observed_returns
        self.globals: Dict[str, Type] = {}
        self.scopes: List[Dict[str, Type]] = []
        self.current_func: Optional[str] = None

    # -- обход ---------------------------------------------------------

    def run(self, module) -> None:
        for item in module.items:
            if isinstance(item, ast.Func):
                self._func(item)
            else:
                self._stmt(item, top=True)

    def _func(self, func) -> None:
        previous = self.current_func
        self.current_func = func.name
        scope: Dict[str, Type] = {}
        types = self.effective.get(func.name, [])
        for i, param in enumerate(func.params):
            param_type = types[i] if i < len(types) else UNKNOWN
            scope[param.name] = param_type
        self.scopes.append(scope)
        for stmt in func.body:
            self._stmt(stmt, top=False)
        self.scopes.pop()
        self.current_func = previous
        # Живое уточнение типа возврата: вызовы этого же прохода ниже по
        # исходнику сразу видят посчитанный тип (быстрая сходимость цепочек).
        resolved = _resolve_return_type(func, self.observed_returns[func.name],
                                        report=False)
        self.ret_types[func.name] = resolved

    def _stmt(self, stmt, top: bool) -> None:
        if isinstance(stmt, ast.Local):
            var_type = self._local_type(stmt)
            if top:
                self.globals[stmt.name] = var_type
            else:
                self.scopes[-1][stmt.name] = var_type
        elif isinstance(stmt, ast.Set):
            self._expr(stmt.expr)
            if stmt.index is not None:
                self._expr(stmt.index)
        elif isinstance(stmt, ast.Tell):
            self._expr(stmt.expr)
        elif isinstance(stmt, ast.Listen):
            if stmt.index is not None:
                self._expr(stmt.index)
        elif isinstance(stmt, ast.RunStmt):
            arg_types = [self._expr(arg) for arg in stmt.args]
            self._record_call(stmt.name, arg_types)
        elif isinstance(stmt, ast.Return):
            if stmt.expr is not None:
                return_type = self._expr(stmt.expr)
                if (self.current_func is not None
                        and return_type.kind not in ("void", "unknown")):
                    self.observed_returns[self.current_func].append(return_type)
        elif isinstance(stmt, ast.If):
            for branch in stmt.branches:
                if branch.cond is not None:
                    self._expr(branch.cond)
                self.scopes.append({})
                for inner in branch.body:
                    self._stmt(inner, top=False)
                self.scopes.pop()
        elif isinstance(stmt, ast.Loop):
            self._expr(stmt.cond)
            self.scopes.append({})
            for inner in stmt.body:
                self._stmt(inner, top=False)
            self.scopes.pop()
        elif isinstance(stmt, ast.Func):
            # Вложенные функции запрещены парсером; мягко игнорируем.
            self._func(stmt)

    def _record_call(self, name: str, arg_types: List[Type]) -> None:
        """Запомнить типы аргументов вызова для вывода типов параметров."""
        observed = self.observed_calls.get(name)
        if observed is None:
            return
        for i, arg_type in enumerate(arg_types):
            if (i < len(observed)
                    and arg_type.kind not in ("void", "unknown")):
                observed[i].append(arg_type)

    def _local_type(self, stmt) -> Type:
        elem_keyword, declared_size = _local_sized_info(stmt)
        if elem_keyword is not None or declared_size is not None:
            # Sized-объявление 2.1: в lenient-фазе не бросаем ошибок —
            # некорректный размер/тип проверит строгая фаза.
            kind = _ELEM_KEYWORD_KINDS.get(elem_keyword)
            elem = {"int": INT, "double": DOUBLE, "str": STR}.get(kind)
            if elem is None:
                elem = UNKNOWN
            size = None
            try:
                parsed = int(str(declared_size).strip(), 10)
                if _MIN_DECLARED_SIZE <= parsed <= _MAX_DECLARED_SIZE:
                    size = parsed
            except (TypeError, ValueError):
                size = None
            return array_of(elem, size, buffered=(elem.kind == "str"))
        if stmt.expr is not None:
            var_type = self._expr(stmt.expr)
            return var_type if var_type.kind != "void" else UNKNOWN
        if stmt.elements is not None:
            if not stmt.elements:
                return array_of(INT, 0)
            elem_types = [self._expr(elem) for elem in stmt.elements]
            elem = self._lenient_elem(elem_types)
            return array_of(elem, len(stmt.elements),
                            buffered=(elem.kind == "str"))
        return UNKNOWN

    @staticmethod
    def _lenient_elem(elem_types: List[Type]) -> Type:
        known = [t for t in elem_types if not is_unknown(t)]
        if not known:
            return UNKNOWN
        if all(is_numeric(t) for t in known):
            result = INT
            for t in known:
                result = promote_numeric(result, t)
            return result
        if all(t.kind == "str" for t in known):
            return STR
        return UNKNOWN

    # -- выражения -----------------------------------------------------

    def _lookup(self, name: str) -> Type:
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return self.globals.get(name, UNKNOWN)

    def _expr(self, expr) -> Type:
        if isinstance(expr, ast.IntLit):
            return INT
        if isinstance(expr, ast.DoubleLit):
            return DOUBLE
        if isinstance(expr, ast.StrLit):
            return STR
        if isinstance(expr, ast.Var):
            return self._lookup(expr.name)
        if isinstance(expr, ast.Index):
            self._expr(expr.index)
            base = self._lookup(expr.name)
            if base.kind == "array" and base.elem is not None:
                return base.elem
            return UNKNOWN
        if isinstance(expr, ast.Call):
            arg_types = [self._expr(arg) for arg in expr.args]
            if expr.name in _BUILTIN_SIGNATURES:
                # Встроенные 2.1: результат известен из реестра, их вызовы
                # не участвуют в выводе типов пользовательских параметров.
                result = _BUILTIN_SIGNATURES[expr.name][1]
                return result if result.kind != "void" else UNKNOWN
            self._record_call(expr.name, arg_types)
            return_type = self.ret_types.get(expr.name)
            if return_type is None or return_type.kind in ("void", "unknown"):
                return UNKNOWN
            return return_type
        if isinstance(expr, ast.Len):
            index = getattr(expr, "index", None)
            if index is not None:
                self._expr(index)
            return INT
        if isinstance(expr, ast.Binary):
            left = self._expr(expr.left)
            right = self._expr(expr.right)
            if expr.op in ("==", "!=", "<", "<=", ">", ">="):
                return INT
            if expr.op in ("&&", "||"):
                # Логика QnQ 2.2 (§1): результат number 0/1.
                return INT
            if expr.op == "%":
                return INT
            if expr.op == "+" and (left.kind == "str" or right.kind == "str"):
                return STR
            if left.kind == "array" or right.kind == "array":
                return UNKNOWN
            if is_unknown(left) or is_unknown(right):
                return UNKNOWN
            if left.kind == "str" or right.kind == "str":
                return UNKNOWN
            if is_numeric(left) and is_numeric(right):
                return promote_numeric(left, right)
            return UNKNOWN
        if isinstance(expr, ast.Unary):
            operand = self._expr(expr.operand)
            if expr.op == "!":
                # Логическое НЕ QnQ 2.2 (§1): результат number 0/1.
                return INT
            return operand if operand.kind != "void" else UNKNOWN
        return UNKNOWN


# ---------------------------------------------------------------------------
# Строгая фаза: проверка всех правил §4 с мутацией AST
# ---------------------------------------------------------------------------


class _Checker:
    """Строгий проход: области видимости, проверка типов, диагностика."""

    def __init__(self, analysis: Analysis, functions: Dict[str, FunctionInfo]) -> None:
        self.analysis = analysis
        self.functions = functions
        self.global_scope: Dict[str, Variable] = {}
        self.scopes: List[Dict[str, Variable]] = [self.global_scope]
        self.current: Optional[FunctionInfo] = None
        # Уникальные C-имена: при затенении (local vs global, вложенный блок
        # vs внешний) генерируемый C не должен объявлять `int X = X + 1;`,
        # где X в инициализаторе — сам объявляемый X (неверная семантика и
        # -Wuninitialized). Codegen использует Variable.c_name, поэтому
        # развязка делается здесь (§4.2 разрешает затенение, §9 — c_name).
        self.used_c_names: set = set(functions.keys())
        # Отложенные ошибки «void в выражении»: вызов функции, объявленной
        # ниже по исходнику, чей тип возврата не вывелся из-за ошибки в её
        # теле. Так настоящая ошибка (в теле) сообщается раньше (§4.1).
        self.deferred: List[QnQError] = []
        # Глубина вложенности в Repeat: Break;/Continue; допустимы только
        # внутри тела цикла (§2 v2.2).
        self.loop_depth = 0

    # -- инфраструктура -------------------------------------------------

    def _allocate_c_name(self, qnq_name: str) -> str:
        """Выдать уникальное C-имя для переменной/параметра."""
        candidate = qnq_name
        counter = 1
        while candidate in self.used_c_names:
            candidate = f"{qnq_name}_{counter}"
            counter += 1
        self.used_c_names.add(candidate)
        return candidate

    def run(self) -> None:
        for item in self.analysis.module.items:
            if isinstance(item, ast.Func):
                self._check_func(item, self.functions[item.name])
            else:
                self._stmt(item, top=True)
        if self.deferred:
            raise self.deferred[0]

    def _lookup(self, name: str, node) -> Variable:
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        raise _error(f'переменная "{name}" не объявлена', node)

    def _check_decl_name(self, name: str, node) -> None:
        if _is_reserved(name):
            raise _error(f'зарезервированное имя: "{name}"', node)
        if name in self.functions:
            raise _error(f'имя "{name}" уже используется функцией', node)
        if name in self.scopes[-1]:
            raise _error(f'"{name}" уже объявлена', node)

    def _declare(self, var: Variable, top: bool) -> None:
        var.c_name = self._allocate_c_name(var.name)
        self.scopes[-1][var.name] = var
        if top:
            self.analysis.globals.append(var)

    # -- функции --------------------------------------------------------

    def _check_func(self, func, info: FunctionInfo) -> None:
        scope: Dict[str, Variable] = {}
        seen = set()
        for var in info.params:
            if _is_reserved(var.name):
                raise _error(f'зарезервированное имя: "{var.name}"', func)
            if var.name in self.functions:
                raise _error(f'имя "{var.name}" уже используется функцией', func)
            if var.name in seen:
                raise _error(f'параметр "{var.name}" уже объявлен', func)
            seen.add(var.name)
            var.c_name = self._allocate_c_name(var.name)
            scope[var.name] = var

        previous = self.current
        self.current = info
        self.scopes.append(scope)
        for stmt in func.body:
            self._stmt(stmt, top=False)
        self.scopes.pop()
        self.current = previous

        if info.return_type.kind != "void" and not _always_returns(func.body):
            raise _error(
                f'функция "{func.name}" должна возвращать значение: '
                f'не все пути заканчиваются Return;',
                func,
            )

    # -- инструкции -----------------------------------------------------

    def _stmt(self, stmt, top: bool) -> None:
        if isinstance(stmt, ast.Func):
            raise _error('функция может быть объявлена только на верхнем уровне', stmt)
        if isinstance(stmt, ast.Local):
            self._check_local(stmt, top)
        elif isinstance(stmt, ast.Set):
            self._check_set(stmt)
        elif isinstance(stmt, ast.Tell):
            self._check_tell(stmt)
        elif isinstance(stmt, ast.Listen):
            self._check_listen(stmt)
        elif isinstance(stmt, ast.RunStmt):
            self._check_run_stmt(stmt)
        elif isinstance(stmt, ast.Return):
            self._check_return(stmt)
        elif isinstance(stmt, ast.If):
            self._check_if(stmt)
        elif isinstance(stmt, ast.Loop):
            self._check_loop(stmt)
        elif _is_break_stmt(stmt):
            self._check_break(stmt)
        elif _is_continue_stmt(stmt):
            self._check_continue(stmt)
        else:  # pragma: no cover - защита от неизвестного узла
            raise _error('внутренняя ошибка анализатора: неизвестная инструкция', stmt)

    def _check_local(self, stmt, top: bool) -> None:
        name = stmt.name
        self._check_decl_name(name, stmt)

        elem_keyword, declared_size = _local_sized_info(stmt)
        if elem_keyword is not None or declared_size is not None:
            # Sized-объявление 2.1: `Set number ИМЯ[1024];` (§2 v2.1).
            elem = _elem_type_for_keyword(elem_keyword, stmt)
            size = _parse_declared_size(declared_size, stmt)
            var_type = array_of(elem, size, buffered=(elem.kind == "str"))
        elif stmt.expr is not None:
            var_type = self._expr(stmt.expr)
            if var_type.kind == "array":
                raise _error(
                    f'нельзя присвоить массив переменной "{name}": '
                    f'массив используется только с индексом',
                    stmt,
                )
            if var_type.kind == "void":
                raise _error(f'выражение для "{name}" имеет тип void', stmt)
        elif stmt.elements is not None:
            if not stmt.elements:
                raise _error('пустой массив: нужен хотя бы один элемент', stmt)
            elem_types = [self._expr(elem) for elem in stmt.elements]
            elem = self._common_elem_type(elem_types, stmt)
            # Литералы text-массивов в 2.1 буферные: char A[N][256] (§2 v2.1).
            var_type = array_of(elem, len(stmt.elements),
                                buffered=(elem.kind == "str"))
        else:
            raise _error(f'для Set "{name}" не указано значение', stmt)

        var = Variable(
            name=name,
            c_name=name,
            type=var_type,
            kind="global" if top else "local",
            is_buffer=(var_type.kind == "str"),
            array_size=var_type.size if var_type.kind == "array" else None,
        )
        stmt.declared = var
        self._declare(var, top)

    def _common_elem_type(self, elem_types: List[Type], node) -> Type:
        if all(is_numeric(t) for t in elem_types):
            result = INT
            for t in elem_types:
                result = promote_numeric(result, t)
            return result
        if all(t.kind == "str" for t in elem_types):
            return STR
        raise _error('элементы массива разных типов', node)

    def _check_set(self, stmt) -> None:
        var = self._lookup(stmt.name, stmt)
        if var.kind == "param" and (var.type.kind != "array" or stmt.index is None):
            raise _error(f'нельзя изменять параметр "{var.name}"', stmt)

        if stmt.index is not None:
            if var.type.kind != "array":
                raise _error(
                    f'переменная "{var.name}" не является массивом: '
                    f'индекс применим только к массиву',
                    stmt,
                )
            self._check_index(var, stmt.index)
            target = var.type.elem
        else:
            if var.type.kind == "array":
                raise _error(
                    f'массив "{var.name}" нельзя присвоить без индекса', stmt
                )
            target = var.type

        value_type = self._expr(stmt.expr)
        self._check_assign(target, value_type, stmt)
        stmt.variable = var

    def _check_assign(self, target: Type, value: Type, node) -> None:
        if target.kind == "array" or value.kind == "array":
            raise _error('несовместимый тип: массив нельзя присвоить без индекса', node)
        if target.kind == "str":
            if value.kind != "str":
                raise _error(
                    f'несовместимый тип: ожидается {type_name(target)}, '
                    f'получено {type_name(value)}',
                    node,
                )
            return
        if target.kind == "int":
            if value.kind != "int":
                raise _error(
                    f'несовместимый тип: нельзя присвоить '
                    f'{type_name(value)} в {type_name(target)}',
                    node,
                )
            return
        if target.kind == "double":
            if value.kind not in ("int", "double"):
                raise _error(
                    f'несовместимый тип: нельзя присвоить '
                    f'{type_name(value)} в {type_name(target)}',
                    node,
                )
            return
        raise _error(f'несовместимый тип: {type_name(target)}', node)

    def _check_tell(self, stmt) -> None:
        value_type = self._expr(stmt.expr)
        if value_type.kind == "array":
            raise _error('нельзя вывести массив без индекса', stmt)
        if value_type.kind == "void":
            raise _error('нельзя вывести выражение типа void', stmt)

    def _check_listen(self, stmt) -> None:
        var = self._lookup(stmt.name, stmt)
        if var.kind == "param":
            raise _error(
                f'нельзя вводить значение в параметр "{var.name}"', stmt
            )
        if stmt.index is not None:
            if var.type.kind != "array":
                raise _error(
                    f'переменная "{var.name}" не является массивом: '
                    f'индекс применим только к массиву',
                    stmt,
                )
            self._check_index(var, stmt.index)
            elem = var.type.elem
            if elem.kind == "str":
                raise _error(
                    f'нельзя вводить строковый элемент массива "{var.name}"',
                    stmt,
                )
            if elem.kind not in ("int", "double"):
                raise _error(
                    f'нельзя вводить элемент массива типа {type_name(elem)}',
                    stmt,
                )
        else:
            if var.type.kind == "array":
                raise _error(
                    f'Ask; для массива "{var.name}" требует индекс', stmt
                )
            if var.type.kind not in ("int", "double", "str"):
                raise _error(
                    f'Ask; не поддерживает тип {type_name(var.type)}', stmt
                )
        stmt.variable = var

    def _check_run_stmt(self, stmt) -> None:
        if stmt.name in _BUILTIN_SIGNATURES:
            self._check_builtin_args(stmt.name, stmt.args, stmt)
            # Маркер встроенной по контракту с codegen (§4 v2.1).
            stmt.function = None
            return
        info = self.functions.get(stmt.name)
        if info is None:
            raise _error(f'функция "{stmt.name}" не объявлена', stmt)
        self._check_call_args(stmt.name, info, stmt.args, stmt)
        stmt.function = info

    def _check_return(self, stmt) -> None:
        if self.current is None:
            # Return; верхнего уровня main задаёт код возврата процесса.
            if stmt.expr is None:
                return
            value_type = self._expr(stmt.expr)
            if value_type.kind != "int":
                raise _error(
                    f'код возврата main должен быть {type_name(INT)}, '
                    f'получено {type_name(value_type)}',
                    stmt,
                )
            return

        func_info = self.current
        expected = func_info.return_type
        func_name = func_info.node.name

        if stmt.expr is None:
            if expected.kind != "void":
                raise _error(
                    f'функция "{func_name}" должна возвращать значение: '
                    f'"Return;" без выражения',
                    stmt,
                )
            return

        value_type = self._expr(stmt.expr)
        if value_type.kind == "array":
            raise _error(
                f'нельзя вернуть массив из функции "{func_name}": '
                f'используйте элемент или Length;',
                stmt,
            )
        if expected.kind == "void":
            # Тип возврата не вывелся из-за ошибки в теле (например, в
            # недостижимом для вывода выражении). Откладываем сообщение,
            # чтобы сначала проверить тела функций и сообщить настоящую
            # причину; если причина не найдётся, ошибка будет выдана в конце.
            self.deferred.append(_error(
                f'функция "{func_name}" не возвращает значение',
                stmt,
            ))
            return
        if expected.kind == "str":
            ok = value_type.kind == "str"
        elif expected.kind == "int":
            ok = value_type.kind == "int"
        elif expected.kind == "double":
            ok = value_type.kind in ("int", "double")
        else:  # pragma: no cover - прочие типы возврата невозможны
            ok = False
        if not ok:
            raise _error(
                f'несовместимый тип возврата функции "{func_name}": '
                f'ожидается {type_name(expected)}, '
                f'получено {type_name(value_type)}',
                stmt,
            )

    def _check_if(self, stmt) -> None:
        for branch in stmt.branches:
            if branch.cond is not None:
                cond_type = self._expr(branch.cond)
                if cond_type.kind != "int":
                    raise _error(
                        f'условие должно иметь тип {type_name(INT)}, '
                        f'получено {type_name(cond_type)}',
                        branch.cond,
                    )
            self.scopes.append({})
            for inner in branch.body:
                self._stmt(inner, top=False)
            self.scopes.pop()

    def _check_loop(self, stmt) -> None:
        cond_type = self._expr(stmt.cond)
        if cond_type.kind != "int":
            raise _error(
                f'условие цикла должно иметь тип {type_name(INT)}, '
                f'получено {type_name(cond_type)}',
                stmt.cond,
            )
        self.scopes.append({})
        self.loop_depth += 1
        try:
            for inner in stmt.body:
                self._stmt(inner, top=False)
        finally:
            self.loop_depth -= 1
        self.scopes.pop()

    def _check_break(self, stmt) -> None:
        """``Break;`` допустим только внутри тела Repeat (§2 v2.2)."""
        if self.loop_depth == 0:
            raise _error('Break; вне Repeat', stmt)

    def _check_continue(self, stmt) -> None:
        """``Continue;`` допустим только внутри тела Repeat (§2 v2.2)."""
        if self.loop_depth == 0:
            raise _error('Continue; вне Repeat', stmt)

    # -- вызовы ---------------------------------------------------------

    def _check_call_args(self, name: str, info: FunctionInfo,
                         args: List[object], node) -> None:
        if len(args) != len(info.params):
            raise _error(
                f'функция "{name}" ожидает '
                f'{_arguments_word(len(info.params))}, '
                f'передано {len(args)}',
                node,
            )
        for i, (arg, param) in enumerate(zip(args, info.params)):
            arg_type = self._expr(arg)
            # text-массивы (буферные и литералы) нельзя передавать в параметр
            # `as list` (§2 v2.1): передавайте элементы или number-массивы.
            if _is_text_array(arg_type) and param.type.kind == "array":
                raise _error(
                    'text-массив нельзя передать в параметр as list',
                    arg,
                )
            if not self._arg_compatible(param.type, arg_type):
                raise _error(
                    f'несовместимый тип аргумента {i + 1} функции "{name}": '
                    f'ожидается {type_name(param.type)}, '
                    f'получено {type_name(arg_type)}',
                    arg,
                )

    def _check_builtin_args(self, name: str, args: List[object], node) -> Type:
        """Проверить аргументы встроенной функции 2.1 и вернуть её результат."""
        param_types, result = _BUILTIN_SIGNATURES[name]
        if len(args) != len(param_types):
            raise _error(
                f'встроенная функция "{name}" ожидает '
                f'{_arguments_word(len(param_types))}, '
                f'передано {len(args)}',
                node,
            )
        for i, (arg, param_type) in enumerate(zip(args, param_types)):
            arg_type = self._expr(arg)
            if not self._arg_compatible(param_type, arg_type):
                raise _error(
                    f'несовместимый тип аргумента {i + 1} встроенной '
                    f'функции "{name}": ожидается {type_name(param_type)}, '
                    f'получено {type_name(arg_type)}',
                    arg,
                )
        return result

    @staticmethod
    def _arg_compatible(param: Type, arg: Type) -> bool:
        if param.kind == "array":
            if arg.kind != "array" or arg.elem is None:
                return False
            return _elem_compatible(param.elem or INT, arg.elem)
        if arg.kind == "array":
            return False
        if param.kind == "str":
            return arg.kind == "str"
        if param.kind == "int":
            return arg.kind == "int"
        if param.kind == "double":
            return arg.kind in ("int", "double")
        return False

    # -- выражения ------------------------------------------------------

    def _expr(self, expr) -> Type:
        if isinstance(expr, ast.IntLit):
            expr.type = INT
            return INT
        if isinstance(expr, ast.DoubleLit):
            expr.type = DOUBLE
            return DOUBLE
        if isinstance(expr, ast.StrLit):
            expr.type = STR
            return STR
        if isinstance(expr, ast.Var):
            var = self._lookup(expr.name, expr)
            expr.variable = var
            expr.type = var.type
            return var.type
        if isinstance(expr, ast.Index):
            return self._check_index_expr(expr)
        if isinstance(expr, ast.Call):
            return self._check_call_expr(expr)
        if isinstance(expr, ast.Len):
            return self._check_len(expr)
        if isinstance(expr, ast.Binary):
            return self._check_binary(expr)
        if isinstance(expr, ast.Unary):
            return self._check_unary(expr)
        raise _error('внутренняя ошибка анализатора: неизвестное выражение', expr)

    def _check_index_expr(self, expr) -> Type:
        var = self._lookup(expr.name, expr)
        if var.type.kind != "array":
            raise _error(
                f'переменная "{var.name}" не является массивом: '
                f'индекс применим только к массиву',
                expr,
            )
        self._check_index(var, expr.index)
        expr.variable = var
        expr.type = var.type.elem
        return var.type.elem

    def _check_index(self, var: Variable, index_expr) -> None:
        index_type = self._expr(index_expr)
        if index_type.kind != "int":
            raise _error(
                f'индекс массива должен быть {type_name(INT)}, '
                f'получено {type_name(index_type)}',
                index_expr,
            )
        size = var.type.size
        if size is not None:
            constant = _const_int(index_expr)
            if constant is not None and not (0 <= constant < size):
                raise _error(
                    f'индекс {constant} за границами массива '
                    f'"{var.name}" (размер {size})',
                    index_expr,
                )

    def _check_call_expr(self, expr) -> Type:
        if expr.name in _BUILTIN_SIGNATURES:
            result = self._check_builtin_args(expr.name, expr.args, expr)
            # Маркер встроенной по контракту с codegen (§4 v2.1).
            expr.function = None
            expr.type = result
            if result.kind == "void":
                if expr.name == "Exit":
                    # §6/§8 v2.2: Exit допустим только как инструкция.
                    raise _error(
                        'Exit[...] допускается только как инструкция', expr
                    )
                raise _error(
                    f'встроенная функция "{expr.name}" возвращает void и '
                    f'не может использоваться в выражении',
                    expr,
                )
            return result
        info = self.functions.get(expr.name)
        if info is None:
            raise _error(f'функция "{expr.name}" не объявлена', expr)
        self._check_call_args(expr.name, info, expr.args, expr)
        expr.function = info
        expr.type = info.return_type
        if info.return_type.kind == "void":
            message = (
                f'функция "{expr.name}" возвращает void и не может '
                f'использоваться в выражении'
            )
            # Если в теле функции есть Return; <expr>, значит тип возврата
            # не вывелся из-за ошибки в самом теле (функция объявлена ниже по
            # исходнику). Не сообщаем вводящий в заблуждение «void», а
            # откладываем ошибку: тело будет проверено дальше и сообщит
            # настоящую причину (§4.1). Если же тело проверку пройдёт,
            # отложенная ошибка всё равно будет выдана в конце.
            if _has_value_return(info.node.body):
                expr.type = INT  # чтобы не каскадировать ошибки дальше
                self.deferred.append(_error(message, expr))
                return INT
            raise _error(message, expr)
        return info.return_type

    def _check_len(self, expr) -> Type:
        var = self._lookup(expr.name, expr)
        index = getattr(expr, "index", None)
        if index is not None:
            # QnQ 2.1: `Length; ИМЯ{индекс}` — длина строки в элементе
            # text-массива (§2 v2.1). Для number/decimal-массивов неприменимо.
            if var.type.kind != "array":
                raise _error(
                    f'переменная "{var.name}" не является массивом: '
                    f'Length; с индексом применим только к массиву',
                    expr,
                )
            self._check_index(var, index)
            if var.type.elem is None or var.type.elem.kind != "str":
                raise _error(
                    f'Length; по элементу применим только к '
                    f'{type_name(STR)}-массиву, "{var.name}" имеет тип '
                    f'{type_name(var.type)}',
                    expr,
                )
            expr.variable = var
            expr.type = INT
            return INT
        if var.type.kind == "str":
            pass
        elif var.type.kind == "array":
            if var.type.size is None:
                raise _error(
                    f'Length; для массива-параметра "{var.name}" невозможен: '
                    f'размер неизвестен',
                    expr,
                )
        else:
            raise _error(
                f'Length; применим только к {type_name(STR)} или массиву, '
                f'"{var.name}" имеет тип {type_name(var.type)}',
                expr,
            )
        expr.variable = var
        expr.type = INT
        return INT

    def _check_binary(self, expr) -> Type:
        left = self._expr(expr.left)
        right = self._expr(expr.right)
        expr.is_concat = False
        expr.str_compare = False
        op = expr.op
        is_comparison = op in ("==", "!=", "<", "<=", ">", ">=")

        if op in ("&&", "||"):
            # Логические операторы QnQ 2.2 (§1): оба операнда — number
            # (сравнение уже даёт number 0/1), результат number 0/1.
            # Short-circuit обеспечивает codegen через C && / ||.
            for operand in (left, right):
                if operand.kind != "int":
                    raise _error(
                        f'оператор "{op}" требует {type_name(INT)}, '
                        f'получен {type_name(operand)}',
                        expr,
                    )
            expr.type = INT
            return INT

        if left.kind == "array" or right.kind == "array":
            raise _error(
                'использование массива без индекса в выражении', expr
            )

        if is_comparison:
            if left.kind == "str" and right.kind == "str":
                expr.str_compare = True
                expr.type = INT
                return INT
            if is_numeric(left) and is_numeric(right):
                expr.type = INT
                return INT
            if left.kind == "str" or right.kind == "str":
                other = type_name(right) if left.kind == "str" else type_name(left)
                raise _error(
                    f'нельзя сравнивать {type_name(STR)} с {other}',
                    expr,
                )
            raise _error(
                f'сравнение не применимо к {type_name(left)} и {type_name(right)}',
                expr,
            )

        if op in ("+", "-", "*", "/"):
            if left.kind == "str" or right.kind == "str":
                if op != "+":
                    raise _error(
                        f'операция "{op}" не применима к {type_name(STR)}: '
                        f'{type_name(STR)} поддерживает только '
                        f'конкатенацию "+"',
                        expr,
                    )
                for operand in (left, right):
                    if operand.kind not in ("str", "int", "double"):
                        raise _error(
                            f'операция "+" не применима к {type_name(operand)}',
                            expr,
                        )
                expr.is_concat = True
                expr.type = STR
                return STR
            if not (is_numeric(left) and is_numeric(right)):
                raise _error(
                    f'операция "{op}" не применима к '
                    f'{type_name(left)} и {type_name(right)}',
                    expr,
                )
            if op in ("/", "%"):
                self._check_division_by_zero(expr, expr.right)
            result = promote_numeric(left, right)
            expr.type = result
            return result

        if op == "%":
            if left.kind != "int" or right.kind != "int":
                raise _error(
                    f'операция "%" применима только к {type_name(INT)}', expr
                )
            self._check_division_by_zero(expr, expr.right)
            expr.type = INT
            return INT

        raise _error(f'неизвестная операция "{op}"', expr)

    @staticmethod
    def _check_division_by_zero(expr, right) -> None:
        value = _literal_number(right)
        if value is not None and value == 0:
            raise _error('деление на ноль', expr)

    def _check_unary(self, expr) -> Type:
        operand_type = self._expr(expr.operand)
        if expr.op == "!":
            # Логическое НЕ QnQ 2.2 (§1): операнд number, результат number 0/1.
            if operand_type.kind != "int":
                raise _error(
                    f'оператор "!" требует {type_name(INT)}, '
                    f'получен {type_name(operand_type)}',
                    expr,
                )
            expr.type = INT
            return INT
        if operand_type.kind == "array":
            raise _error(
                'использование массива без индекса в выражении', expr
            )
        if not is_numeric(operand_type):
            raise _error(
                f'операция "{expr.op}" не применима к '
                f'{type_name(operand_type)}',
                expr,
            )
        expr.type = operand_type
        return operand_type


def _elem_compatible(param_elem: Type, arg_elem: Type) -> bool:
    """Совместим ли тип элемента массива-аргумента с типом элемента параметра.

    Массивы в C передаются указателем, поэтому тип элемента обязан
    совпадать точно: ``number[]`` нельзя передать в ``decimal[]`` (и
    наоборот) без создания временного массива. Числового «расширения» для
    массивов нет — иначе gcc ругался бы английским сообщением.
    """
    if is_unknown(param_elem) or is_unknown(arg_elem):
        return True
    return param_elem.kind == arg_elem.kind


# ---------------------------------------------------------------------------
# Точка входа
# ---------------------------------------------------------------------------

_MAX_PASSES = 8


def analyze(module) -> Analysis:
    """Проанализировать модуль и вернуть :class:`Analysis` (§9).

    Бросает :class:`qnq.diagnostics.QnQError` при любом нарушении §4.
    """
    items = list(module.items)
    funcs = [item for item in items if isinstance(item, ast.Func)]

    # -- проверка объявлений функций ------------------------------------
    funcs_by_node: Dict[str, object] = {}
    for func in funcs:
        if _is_reserved(func.name):
            raise _error(f'зарезервированное имя: "{func.name}"', func)
        if func.name in funcs_by_node:
            raise _error(f'функция "{func.name}" уже объявлена', func)
        for param in func.params:
            if param.annotation is not None:
                _validate_annotation(param.annotation, func)
        funcs_by_node[func.name] = func

    # -- двухфазный вывод типов (§7) ------------------------------------
    # Начальное состояние: аннотации известны, остальные типы UNKNOWN.
    param_state: Dict[str, List[Type]] = {}
    ret_state: Dict[str, Type] = {}
    for func in funcs:
        params: List[Type] = []
        for param in func.params:
            kind = _ANNOTATION_KINDS.get(param.annotation)
            if kind == "int":
                params.append(INT)
            elif kind == "double":
                params.append(DOUBLE)
            elif kind == "str":
                params.append(STR)
            elif kind == "array":
                params.append(array_of(UNKNOWN, None))
            else:
                params.append(UNKNOWN)
        param_state[func.name] = params
        ret_state[func.name] = UNKNOWN

    # Наблюдения накапливаются между проходами: типы только уточняются,
    # поэтому вывод не осциллирует и цепочки вызовов сходятся.
    observed_calls: Dict[str, List[List[Type]]] = {
        func.name: [[] for _ in func.params] for func in funcs
    }
    observed_returns: Dict[str, List[Type]] = {
        func.name: [] for func in funcs
    }

    for _ in range(_MAX_PASSES):
        snapshot_params = {
            name: list(types) for name, types in param_state.items()
        }
        snapshot_returns = dict(ret_state)
        effective = {
            func.name: _effective_params(func, param_state[func.name])
            for func in funcs
        }
        collector = _LenientCollector(
            funcs_by_node,
            effective,
            dict(ret_state),
            observed_calls,
            observed_returns,
        )
        collector.run(module)

        new_params: Dict[str, List[Type]] = {}
        new_returns: Dict[str, Type] = {}
        for func in funcs:
            new_params[func.name] = [
                _resolve_param_type(
                    func,
                    i,
                    param,
                    observed_calls[func.name][i],
                    report=False,
                )
                for i, param in enumerate(func.params)
            ]
            new_returns[func.name] = _resolve_return_type(
                func, observed_returns[func.name], report=False
            )
        param_state = new_params
        ret_state = new_returns
        if new_params == snapshot_params and new_returns == snapshot_returns:
            break

    # Итоговые типы параметров + диагностика конфликтов (в strict-фазе
    # сообщения точнее, но конфликт типов параметров нужно поймать здесь).
    final_params: Dict[str, List[Type]] = {}
    for func in funcs:
        final_params[func.name] = [
            _resolve_param_type(
                func,
                i,
                param,
                observed_calls[func.name][i],
                report=True,
            )
            for i, param in enumerate(func.params)
        ]

    # Дополнительные проходы с уже известными параметрами: тип возврата
    # зависит от типов параметров (``Return; x``), а не наоборот, поэтому
    # здесь он доуточняется без риска осцилляции. Живое обновление типов
    # возврата в течение прохода быстро протаскивает цепочки вызовов.
    for _ in range(_MAX_PASSES):
        snapshot_returns = dict(ret_state)
        collector = _LenientCollector(
            funcs_by_node,
            {func.name: final_params[func.name] for func in funcs},
            ret_state,
            observed_calls,
            observed_returns,
        )
        collector.run(module)
        new_returns = {
            func.name: _resolve_return_type(
                func, observed_returns[func.name], report=False
            )
            for func in funcs
        }
        ret_state = new_returns
        if new_returns == snapshot_returns:
            break

    final_returns: Dict[str, Type] = {}
    for func in funcs:
        final_returns[func.name] = _resolve_return_type(
            func, observed_returns[func.name], report=True
        )

    # -- предупреждения о неоднозначностях ------------------------------
    warnings: List[Warning] = []
    for func in funcs:
        for i, param in enumerate(func.params):
            if param.annotation is None and not observed_calls[func.name][i]:
                warnings.append(
                    Warning(
                        f'параметр "{param.name}" функции "{func.name}" '
                        f'не имеет аннотации типа и вызовов; '
                        f'принят тип {type_name(INT)}',
                        func.file,
                        func.line,
                    )
                )

    # -- FunctionInfo ---------------------------------------------------
    functions: List[FunctionInfo] = []
    functions_by_name: Dict[str, FunctionInfo] = {}
    for func in funcs:
        params: List[Variable] = []
        for i, param in enumerate(func.params):
            param_type = final_params[func.name][i]
            params.append(
                Variable(
                    name=param.name,
                    c_name=param.name,
                    type=param_type,
                    kind="param",
                    is_buffer=False,
                    array_size=(
                        param_type.size if param_type.kind == "array" else None
                    ),
                )
            )
        info = FunctionInfo(
            node=func,
            params=params,
            return_type=final_returns[func.name],
        )
        func.info = info
        func.c_name = func.name
        functions.append(info)
        functions_by_name[func.name] = info

    analysis = Analysis(
        module=module,
        globals=[],
        functions=functions,
        warnings=warnings,
    )

    # -- строгая фаза ---------------------------------------------------
    _Checker(analysis, functions_by_name).run()
    return analysis
