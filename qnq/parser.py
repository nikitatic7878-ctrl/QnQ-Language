# -*- coding: utf-8 -*-
"""Парсер QnQ 2.2: синтаксис 2.0/2.1, блоки по отступам, AST.

Внутренние контракты §9 спецификации v1.1 не меняются: парсер по-прежнему
строит те же узлы :mod:`qnq.ast` (``Local`` для объявления, ``Set`` для
присваивания, ``Listen`` для ввода, ``RunStmt``/``Call`` для вызовов,
``Loop`` для цикла, ``Len`` для длины), поэтому анализатор и генератор
кода работают без изменений.

Грамматика уровня строк QnQ 2.0 (QnQ 2.1 добавляет формы ниже)::

    Set <выражение>; ИМЯ
    Set ТЕГ[эл1, эл2, ...]; ИМЯ
    Set number|decimal|text ИМЯ[<размер>]     # QnQ 2.1: массив заданного размера
    SetTo; ИМЯ = <выражение>
    SetTo; ИМЯ {<индекс>} = <выражение>
    Tell; <выражение>
    Ask; ИМЯ
    Ask; ИМЯ {<индекс>}
    func ИМЯ[пар1 as number, пар2 as list]; for
    Return; <выражение>            Return;
    Run; ИМЯ[аргументы]
    If <условие>; do
    OrIf <условие>; do
    Or; do
    Repeat <условие>; do
    Break;                         # QnQ 2.2: только внутри Repeat
    Continue;                      # QnQ 2.2: только внутри Repeat
    Connect; "файл.qnq"            # сюда не доходит: обрабатывается load()

В QnQ 2.2 добавлены логические операторы. Приоритет (слабее → сильнее)::

    ||   &&   !   сравнения   + -   * / %   унарные + -   индексы/вызовы

Унарное ``!`` применяется к сравнению целиком: ``!A == B`` — это
``!(A == B)``. ``Break;``/``Continue;`` — инструкции без выражения;
допустимость (только в теле ``Repeat``) проверяет анализатор.

В QnQ 2.1 дополнительно ``Length; ИМЯ{индекс}`` (длина строки в элементе
массива) и встроенные функции (``CharCode``, ``Substr``, ``WriteLine`` и
др.) — последние парсятся как обычные ``Call``/``RunStmt``, их разрешает
анализатор.

Объявление ``Set`` отделяет имя от выражения **последней** точкой с
запятой верхнего уровня (вне строк и ``()``/``[]``/``{}``). В конце
инструкции допускается ещё одна ``;``. Массив заданного размера
распознаётся по первому слову после ``Set``: ``number``, ``decimal`` или
``text`` (тогда дальше обязательны ``ИМЯ[размер]``); иначе — литерал
массива/обычное выражение. Аннотации типов — ``number``,
``decimal``, ``text``, ``list``; во внутреннем AST они хранятся как
``int``/``double``/``str``/``Array`` по контракту §9 v1.1.

Одна физическая строка может содержать несколько инструкций, разделённых
``\\`` (разбор — :func:`qnq.lexer.split_instructions`); отступ общий для
всех сегментов, пустые сегменты игнорируются, комментарий ``#`` действует
до конца физической строки.

Синтаксис QnQ 1.x не поддерживается: вместо него выдаётся ``QnQError`` с
подсказкой «устаревший синтаксис QnQ 1.x: …» и точной заменой.

Все ошибки — :class:`qnq.diagnostics.QnQError` с ``file``/``line``
(для ошибок внутри сегмента в текст добавляется колонка сегмента).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, List, Optional, Tuple

try:  # пакетный импорт (обычный режим)
    from .diagnostics import QnQError
except ImportError:  # pragma: no cover - запуск файла как отдельного модуля
    from diagnostics import QnQError  # type: ignore

from .ast import (
    Binary,
    Break,
    Call,
    Continue,
    DoubleLit,
    Expr,
    Func,
    If,
    IfBranch,
    Index,
    IntLit,
    Len,
    Listen,
    Local,
    Loop,
    Module,
    Param,
    Return,
    RunStmt,
    Set,
    StrLit,
    Tell,
    Unary,
    Var,
)
from .lexer import (
    COMMA,
    DOUBLE,
    EOF,
    INT,
    LBRACE,
    LBRACKET,
    LPAREN,
    NAME,
    OP,
    RBRACKET,
    RBRACE,
    RPAREN,
    STRING,
    Token,
    split_instructions,
    tokenize,
)

__all__ = ["parse", "parse_expression"]

# Один таб = 4 пробела (§2 v1.1).
_TAB_WIDTH = 4

# Приоритеты/наборы операторов (§3 v1.1, §1 v2.2).
_CMP_OPS = ("==", "!=", "<", "<=", ">", ">=")
_ADD_OPS = ("+", "-")
_MUL_OPS = ("*", "/", "%")
_AND_OPS = ("&&",)
_OR_OPS = ("||",)
_NOT_OPS = ("!",)

# Аннотации 2.0 -> внутренние имена типов (контракт ast §9 v1.1).
_ANNOTATIONS = {
    "number": "int",
    "decimal": "double",
    "text": "str",
    "list": "Array",
}
# Старые аннотации 1.x -> новые слова для сообщения о миграции.
_LEGACY_ANNOTATIONS = {
    "int": "number",
    "double": "decimal",
    "str": "text",
    "Array": "list",
}

# Компилированные шаблоны инструкций 2.0. Необязательная завершающая «;»
# снимается до классификации, поэтому формы записаны без неё.
_FUNC_RE = re.compile(
    r"^func\s+([A-Za-z_][A-Za-z0-9_]*)\s*\[(.*?)\]\s*;\s*for$"
)
_IF_RE = re.compile(r"^If\s+(.+?)\s*;\s*do$")
_ORIF_RE = re.compile(r"^OrIf\s+(.+?)\s*;\s*do$")
_OR_RE = re.compile(r"^Or\s*;\s*do$")
_REPEAT_RE = re.compile(r"^Repeat\s+(.+?)\s*;\s*do$")
_SET_DECL_RE = re.compile(r"^Set\s+(.+)$")
_SETTO_RE = re.compile(r"^SetTo\s*;\s*(.*)$")
_TELL_RE = re.compile(r"^Tell\s*;\s*(.*)$")
_ASK_RE = re.compile(r"^Ask\s*;\s*(.*)$")
_RETURN_RE = re.compile(r"^Return\s*;\s*(.*)$")
_BREAK_RE = re.compile(r"^Break\s*;$")
_CONTINUE_RE = re.compile(r"^Continue\s*;$")
_RUN_STMT_RE = re.compile(r"^Run\s*;\s*(.*)$")
_CONNECT_RE = re.compile(r"^Connect\s*;\s*(.*)$")

# Устаревший синтаксис QnQ 1.x: начало строки -> подсказка с заменой (§5).
_LEGACY_LINE_HINTS = (
    (re.compile(r"^Local\b"),
     'устаревший синтаксис QnQ 1.x: объявление теперь "Set <выражение>; ИМЯ"'),
    (re.compile(r"^Set\s*;"),
     'устаревший синтаксис QnQ 1.x: присваивание теперь "SetTo; ИМЯ = значение"'),
    (re.compile(r"^Listen\b"),
     'устаревший синтаксис QnQ 1.x: ввод теперь "Ask; ИМЯ"'),
    (re.compile(r"^Loop\b"),
     'устаревший синтаксис QnQ 1.x: цикл теперь "Repeat <условие>; do"'),
    (re.compile(r"^Len\s*;"),
     'устаревший синтаксис QnQ 1.x: длина теперь "Length; ИМЯ"'),
    (re.compile(r"^Include\b"),
     'устаревший синтаксис QnQ 1.x: '
     'подключение теперь "Connect; \\"файл.qnq\\""'),
    (re.compile(r"^Run\s*:"),
     'устаревший синтаксис QnQ 1.x: вызов теперь "Run; ИМЯ[...]"'),
)

# Подсказки для устаревших выражений 1.x (внутри выражения).
_LEGACY_RUN_EXPR = ('устаревший синтаксис QnQ 1.x: вызов теперь '
                    '"Run; ИМЯ[...]"')
_LEGACY_LEN_EXPR = ('устаревший синтаксис QnQ 1.x: длина теперь '
                    '"Length; ИМЯ"')

# Литерал массива: первый токен — Tag, затем [элементы] до конца выражения.
_ARRAY_LITERAL_RE = re.compile(
    r"^([A-Za-z_][A-Za-z0-9_]*)\s*\[(.*)\]\s*$", re.DOTALL
)

# QnQ 2.1: массив заданного размера — первое слово после Set это имя типа.
_SIZED_DECL_RE = re.compile(
    r"^(number|decimal|text)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\[\s*(.*?)\s*\]$"
)
_SIZED_START_RE = re.compile(r"^(number|decimal|text)\b")
_SIZE_LITERAL_RE = re.compile(r"^[0-9]+$")

_PARAM_RE = re.compile(
    r"^([A-Za-z_][A-Za-z0-9_]*)(?:\s+as\s+([A-Za-z_][A-Za-z0-9_]*))?$"
)
_NAME_FULL_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_KEYWORDS = {
    "func",
    "If",
    "OrIf",
    "Or",
    "Repeat",
    "Set",
    "SetTo",
    "Tell",
    "Ask",
    "Return",
    "Break",
    "Continue",
    "Run",
    "Connect",
    "Length",
}

# Формы, которые сами кончаются на «;» и не должны терять её при снятии
# необязательной завершающей «;» (§2 v2.2: Break;/Continue; — части формы).
_BARE_STMT_RE = re.compile(r"^(?:Return|Break|Continue)\s*;$")

# Порядок важен: SetTo; раньше Set; OrIf раньше Or.
_CLASSIFIERS = (
    ("func", _FUNC_RE),
    ("if", _IF_RE),
    ("orif", _ORIF_RE),
    ("or", _OR_RE),
    ("repeat", _REPEAT_RE),
    ("setto", _SETTO_RE),
    ("set", _SET_DECL_RE),
    ("tell", _TELL_RE),
    ("ask", _ASK_RE),
    ("return", _RETURN_RE),
    ("break", _BREAK_RE),
    ("continue", _CONTINUE_RE),
    ("run", _RUN_STMT_RE),
    ("connect", _CONNECT_RE),
)


# ---------------------------------------------------------------------------
# Вспомогательные функции уровня строк
# ---------------------------------------------------------------------------


def _split_indent(text: str) -> Tuple[int, str]:
    """Вернуть (ширина отступа, текст без отступа); таб = 4 пробела."""

    i = 0
    width = 0
    while i < len(text) and text[i] in " \t":
        width += _TAB_WIDTH if text[i] == "\t" else 1
        i += 1
    return width, text[i:]


def _source_text(source_line: Any) -> str:
    text = getattr(source_line, "text", None)
    if text is None:
        return str(source_line)
    return text


def _source_pos(source_line: Any, index: int) -> Tuple[str, int]:
    file = getattr(source_line, "file", None) or "<input>"
    line = getattr(source_line, "line", None) or index
    return file, line


def _classify(content: str, file: str, line: int) -> Tuple[str, Optional[re.Match]]:
    """Определить вид инструкции 2.0 по тексту сегмента (без отступа)."""

    for regex, hint in _LEGACY_LINE_HINTS:
        if regex.match(content):
            raise QnQError(hint, file, line)

    for kind, regex in _CLASSIFIERS:
        match = regex.match(content)
        if match is not None:
            return kind, match

    word_match = re.match(r"[A-Za-z_][A-Za-z0-9_]*", content)
    if word_match is not None:
        word = word_match.group(0)
        if word in _KEYWORDS:
            raise QnQError(f'неверный синтаксис инструкции "{word}"', file, line)
        raise QnQError(f'неизвестная инструкция "{word}"', file, line)
    raise QnQError("не удалось разобрать строку", file, line)


def _strip_line_trailing_semicolon(content: str) -> str:
    """Снять одну необязательную завершающую «;» (§2 v1.1, §4 v2.0).

    Исключения — ``Return;``, ``Break;``, ``Continue;``: эти формы сами
    оканчиваются на «;», иначе они потеряли бы синтаксический разделитель.
    Двойная «;;» не должна становиться валидной: снимается ровно один символ.
    """

    stripped = content.rstrip()
    if not stripped.endswith(";"):
        return stripped
    if not stripped.endswith(";;") and _BARE_STMT_RE.match(stripped):
        return stripped
    return stripped[:-1].rstrip()


def _split_top_level_commas(text: str) -> List[str]:
    """Разбить текст по запятым вне строк и вложенных скобок."""

    parts: List[str] = []
    start = 0
    depth = 0
    in_string = False
    escaped = False
    for i, ch in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return parts


def _scan_structure(text: str):
    """Генератор (индекс, символ, глубина_скобок) вне строковых литералов."""

    in_string = False
    escaped = False
    depth = 0
    for i, ch in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
            continue
        if ch in "([{":
            depth += 1
            continue
        if ch in ")]}":
            depth -= 1
            continue
        yield i, ch, depth


def _find_last_top_level_semicolon(text: str) -> int:
    """Индекс последней «;» верхнего уровня (вне строк и скобок) или -1."""

    last = -1
    for i, ch, depth in _scan_structure(text):
        if ch == ";" and depth == 0:
            last = i
    return last


def _find_top_level_eq(text: str) -> int:
    """Индекс первого одиночного «=» верхнего уровня или -1.

    Не считается частью ``==``, ``!=``, ``<=``, ``>=`` и не ищется внутри
    строк или вложенных ``()``/``[]``/``{}``.
    """

    for i, ch, depth in _scan_structure(text):
        if ch != "=" or depth != 0:
            continue
        prev = text[i - 1] if i > 0 else ""
        nxt = text[i + 1] if i + 1 < len(text) else ""
        if nxt == "=" or prev in "=!<>":
            continue
        return i
    return -1


# ---------------------------------------------------------------------------
# Поток токенов и парсер выражений (Pratt по грамматике §3 v1.1)
# ---------------------------------------------------------------------------


class _TokenStream:
    """Курсор по списку токенов с удобными проверками."""

    def __init__(self, tokens: List[Token], file: str, line: int) -> None:
        self.tokens = tokens
        self.pos = 0
        self.file = file
        self.line = line

    def peek(self) -> Token:
        if self.pos >= len(self.tokens):
            return self.tokens[-1]
        return self.tokens[self.pos]

    def advance(self) -> Token:
        token = self.peek()
        if self.pos < len(self.tokens) - 1:
            self.pos += 1
        return token

    def at_end(self) -> bool:
        return self.peek().kind == EOF

    def expect(self, kind: str, message: str) -> Token:
        token = self.peek()
        if token.kind != kind:
            raise QnQError(message, token.file, token.line)
        return self.advance()


def _describe_token(token: Token) -> str:
    if token.kind == EOF:
        return "конец выражения"
    if token.kind == STRING:
        return "строковый литерал"
    if token.kind in (INT, DOUBLE):
        return f"число {token.value}"
    if token.kind == NAME:
        return f'имя "{token.value}"'
    if token.kind == OP:
        return f'оператор "{token.value}"'
    return f'"{token.value}"'


def _parse_expression(st: _TokenStream) -> Expr:
    return _parse_or(st)


def _parse_comparison(st: _TokenStream) -> Expr:
    left = _parse_add(st)
    token = st.peek()
    if token.kind == OP and token.value in _CMP_OPS:
        op = st.advance().value
        right = _parse_add(st)
        next_token = st.peek()
        if next_token.kind == OP and next_token.value in _CMP_OPS:
            raise QnQError(
                "сравнение нельзя объединять в цепочку",
                next_token.file,
                next_token.line,
            )
        return Binary(op=op, left=left, right=right,
                      file=token.file, line=token.line)
    return left


def _parse_not(st: _TokenStream) -> Expr:
    """``!`` (QnQ 2.2): слабее сравнений, сильнее ``&&``.

    ``!`` связывает сравнение целиком: ``!A == B`` → ``!(A == B)``.
    Допускается цепочка ``!!X``.
    """

    token = st.peek()
    if token.kind == OP and token.value in _NOT_OPS:
        st.advance()
        operand = _parse_not(st)
        return Unary(op="!", operand=operand,
                     file=token.file, line=token.line)
    return _parse_comparison(st)


def _parse_and(st: _TokenStream) -> Expr:
    left = _parse_not(st)
    while True:
        token = st.peek()
        if token.kind == OP and token.value in _AND_OPS:
            op = st.advance().value
            right = _parse_not(st)
            left = Binary(op=op, left=left, right=right,
                          file=token.file, line=token.line)
        else:
            return left


def _parse_or(st: _TokenStream) -> Expr:
    left = _parse_and(st)
    while True:
        token = st.peek()
        if token.kind == OP and token.value in _OR_OPS:
            op = st.advance().value
            right = _parse_and(st)
            left = Binary(op=op, left=left, right=right,
                          file=token.file, line=token.line)
        else:
            return left


def _parse_add(st: _TokenStream) -> Expr:
    left = _parse_mul(st)
    while True:
        token = st.peek()
        if token.kind == OP and token.value in _ADD_OPS:
            op = st.advance().value
            right = _parse_mul(st)
            left = Binary(op=op, left=left, right=right,
                          file=token.file, line=token.line)
        else:
            return left


def _parse_mul(st: _TokenStream) -> Expr:
    left = _parse_unary(st)
    while True:
        token = st.peek()
        if token.kind == OP and token.value in _MUL_OPS:
            op = st.advance().value
            right = _parse_unary(st)
            left = Binary(op=op, left=left, right=right,
                          file=token.file, line=token.line)
        else:
            return left


def _parse_unary(st: _TokenStream) -> Expr:
    token = st.peek()
    if token.kind == OP and token.value in _ADD_OPS:
        op = st.advance().value
        operand = _parse_unary(st)
        return Unary(op=op, operand=operand,
                     file=token.file, line=token.line)
    return _parse_postfix(st)


def _parse_postfix(st: _TokenStream) -> Expr:
    expr = _parse_primary(st)
    while True:
        token = st.peek()
        if token.kind != LBRACE:
            return expr
        if not isinstance(expr, Var):
            raise QnQError("индексировать можно только имя массива",
                           token.file, token.line)
        st.advance()
        if st.peek().kind == RBRACE:
            raise QnQError("пустой индекс массива",
                           st.peek().file, st.peek().line)
        index = _parse_expression(st)
        st.expect(RBRACE, 'ожидалась закрывающая "}" индекса')
        expr = Index(name=expr.name, index=index,
                     file=token.file, line=token.line)
        if st.peek().kind == LBRACE:
            next_token = st.peek()
            raise QnQError("индексация допускается только на одну глубину",
                           next_token.file, next_token.line)


def _parse_call_args(st: _TokenStream) -> List[Expr]:
    args: List[Expr] = []
    if st.peek().kind == RBRACKET:
        st.advance()
        return args
    while True:
        if st.peek().kind == RBRACKET:
            token = st.peek()
            raise QnQError("пустой аргумент в вызове функции",
                           token.file, token.line)
        args.append(_parse_expression(st))
        token = st.peek()
        if token.kind == COMMA:
            st.advance()
            if st.peek().kind == RBRACKET:
                raise QnQError("лишняя запятая в списке аргументов",
                               token.file, token.line)
            continue
        if token.kind == RBRACKET:
            st.advance()
            return args
        raise QnQError(
            f'ожидалась "," или "]", получено {_describe_token(token)}',
            token.file,
            token.line,
        )


def _parse_primary(st: _TokenStream) -> Expr:
    token = st.peek()

    if token.kind == INT:
        st.advance()
        return IntLit(value=token.value, file=token.file, line=token.line)

    if token.kind == DOUBLE:
        st.advance()
        return DoubleLit(value=token.value, file=token.file, line=token.line)

    if token.kind == STRING:
        st.advance()
        return StrLit(value=token.value, file=token.file, line=token.line)

    if token.kind == NAME:
        st.advance()
        next_token = st.peek()
        # Run; ИМЯ[args] — вызов функции внутри выражения (2.0).
        if token.value == "Run" and next_token.kind == OP \
                and next_token.value == ";":
            st.advance()
            name_token = st.expect(NAME, 'после "Run;" ожидалось имя функции')
            st.expect(LBRACKET, 'после имени функции в "Run;" ожидалась "["')
            args = _parse_call_args(st)
            return Call(name=name_token.value, args=args,
                        file=token.file, line=token.line)
        # Устаревший вызов QnQ 1.x: Run: ИМЯ[...]
        if token.value == "Run" and next_token.kind == OP \
                and next_token.value == ":":
            raise QnQError(_LEGACY_RUN_EXPR, token.file, token.line)
        # Length; ИМЯ — длина строки/массива (2.0); Length; ИМЯ{индекс} — 2.1.
        if token.value == "Length" and next_token.kind == OP \
                and next_token.value == ";":
            st.advance()
            name_token = st.expect(NAME, 'после "Length;" ожидалось имя переменной')
            index: Optional[Expr] = None
            if st.peek().kind == LBRACE:
                st.advance()
                if st.peek().kind == RBRACE:
                    brace_token = st.peek()
                    raise QnQError("пустой индекс массива",
                                   brace_token.file, brace_token.line)
                index = _parse_expression(st)
                st.expect(RBRACE, 'ожидалась закрывающая "}" индекса')
                if st.peek().kind == LBRACE:
                    extra = st.peek()
                    raise QnQError(
                        "индексация допускается только на одну глубину",
                        extra.file, extra.line)
            return Len(name=name_token.value, index=index,
                       file=token.file, line=token.line)
        # Устаревшая длина QnQ 1.x: Len; ИМЯ
        if token.value == "Len" and next_token.kind == OP \
                and next_token.value == ";":
            raise QnQError(_LEGACY_LEN_EXPR, token.file, token.line)
        return Var(name=token.value, file=token.file, line=token.line)

    if token.kind == LPAREN:
        st.advance()
        expr = _parse_expression(st)
        st.expect(RPAREN, 'ожидалась закрывающая ")"')
        return expr

    raise QnQError(
        f"ожидалось выражение, получено {_describe_token(token)}",
        token.file,
        token.line,
    )


def parse_expression(text: str, file: str, line: int) -> Expr:
    """Разобрать одно выражение QnQ 2.0 (без обрамляющих пробелов/«;»).

    Экспортируется для тестов и внутренних нужд парсера; ошибки —
    :class:`QnQError` с переданными ``file``/``line``.
    """

    stripped = text.strip()
    if not stripped:
        raise QnQError("пустое выражение", file, line)
    st = _TokenStream(tokenize(stripped, file, line), file, line)
    expr = _parse_expression(st)
    tail = st.peek()
    if tail.kind != EOF:
        raise QnQError(
            f"лишний текст после выражения: {_describe_token(tail)}",
            tail.file,
            tail.line,
        )
    return expr


def _parse_expression_list_text(text: str, file: str, line: int) -> List[Expr]:
    """Разобрать список выражений через запятую (элементы массива)."""

    st = _TokenStream(tokenize(text, file, line), file, line)
    elements: List[Expr] = []
    if st.at_end():
        return elements
    while True:
        elements.append(_parse_expression(st))
        token = st.peek()
        if token.kind == COMMA:
            st.advance()
            if st.peek().kind == EOF:
                raise QnQError("лишняя запятая в конце списка",
                               token.file, token.line)
            continue
        break
    tail = st.peek()
    if tail.kind != EOF:
        raise QnQError(
            f"лишний текст после списка: {_describe_token(tail)}",
            tail.file,
            tail.line,
        )
    return elements


# ---------------------------------------------------------------------------
# Разбор отдельных инструкций
# ---------------------------------------------------------------------------


def _require_expression(text: str, file: str, line: int, keyword: str) -> Expr:
    stripped = text.strip()
    if not stripped:
        raise QnQError(f"в инструкции {keyword} отсутствует выражение", file, line)
    return parse_expression(stripped, file, line)


def _parse_sized_decl(match: re.Match, file: str, line: int) -> Local:
    """Разобрать ``Set number|decimal|text ИМЯ[<размер>]`` (QnQ 2.1)."""

    elem_keyword = match.group(1)
    name = match.group(2)
    size_text = match.group(3).strip()
    if not size_text:
        raise QnQError(
            "в объявлении массива с размером не указан размер: "
            'ожидается "Set number|decimal|text ИМЯ[размер]"',
            file, line,
        )
    if not _SIZE_LITERAL_RE.match(size_text):
        raise QnQError(
            f'размер массива должен быть целым числом > 0, получено "{size_text}"',
            file, line,
        )
    declared_size = int(size_text)
    if declared_size <= 0:
        raise QnQError(
            "размер массива должен быть целым числом > 0 (получено 0)",
            file, line,
        )
    return Local(name=name, expr=None, elements=None, tag=None,
                 elem_keyword=elem_keyword, declared_size=declared_size,
                 file=file, line=line)


def _parse_set_decl(match: re.Match, file: str, line: int) -> Local:
    """Разобрать объявление ``Set`` (2.0) или массив размера (2.1)."""

    body = match.group(1).strip()
    if not body:
        raise QnQError("в объявлении Set отсутствует выражение", file, line)

    # QnQ 2.1: первое слово после Set — имя типа => массив заданного размера.
    sized_match = _SIZED_DECL_RE.match(body)
    if sized_match is not None:
        return _parse_sized_decl(sized_match, file, line)
    if _SIZED_START_RE.match(body):
        raise QnQError(
            "в объявлении массива с размером ожидалась форма "
            '"Set number|decimal|text ИМЯ[размер]"',
            file, line,
        )

    semi = _find_last_top_level_semicolon(body)
    if semi < 0:
        raise QnQError(
            'в объявлении Set ожидалась точка с запятой перед именем '
            'переменной ("Set <выражение>; ИМЯ")',
            file, line,
        )
    expr_text = body[:semi].strip()
    name_text = body[semi + 1:].strip()

    if not expr_text:
        raise QnQError("в объявлении Set отсутствует выражение", file, line)
    if not name_text:
        raise QnQError("в объявлении Set отсутствует имя переменной", file, line)
    if not _NAME_FULL_RE.match(name_text):
        raise QnQError(f'недопустимое имя переменной "{name_text}"', file, line)

    array_match = _ARRAY_LITERAL_RE.match(expr_text)
    if array_match is not None:
        tag = array_match.group(1)
        elements = _parse_expression_list_text(array_match.group(2), file, line)
        return Local(name=name_text, expr=None, elements=elements, tag=tag,
                     file=file, line=line)

    expr = parse_expression(expr_text, file, line)
    return Local(name=name_text, expr=expr, elements=None, tag=None,
                 file=file, line=line)


def _parse_target(text: str, file: str, line: int, context: str) -> Tuple[str, Optional[Expr]]:
    """Разобрать ``ИМЯ`` или ``ИМЯ {индекс}`` (цель SetTo;/Ask;)."""

    if not text:
        raise QnQError(f"в инструкции {context} ожидалось имя переменной",
                       file, line)
    st = _TokenStream(tokenize(text, file, line), file, line)
    name_token = st.expect(NAME, f"в инструкции {context} ожидалось имя переменной")
    index: Optional[Expr] = None
    if st.peek().kind == LBRACE:
        st.advance()
        if st.peek().kind == RBRACE:
            token = st.peek()
            raise QnQError("пустой индекс массива", token.file, token.line)
        index = _parse_expression(st)
        st.expect(RBRACE, 'ожидалась закрывающая "}" индекса')
    tail = st.peek()
    if tail.kind != EOF:
        raise QnQError(
            f"в инструкции {context} лишний текст: {_describe_token(tail)}",
            tail.file,
            tail.line,
        )
    return name_token.value, index


def _parse_setto(match: re.Match, file: str, line: int) -> Set:
    body = match.group(1).strip()
    if not body:
        raise QnQError("в инструкции SetTo; ожидалось присваивание", file, line)
    eq = _find_top_level_eq(body)
    if eq < 0:
        raise QnQError('в инструкции SetTo; ожидался знак "="', file, line)
    target_text = body[:eq].strip()
    expr_text = body[eq + 1:].strip()
    if not expr_text:
        raise QnQError('в инструкции SetTo; справа от "=" ожидалось выражение',
                       file, line)
    name, index = _parse_target(target_text, file, line, "SetTo")
    expr = parse_expression(expr_text, file, line)
    return Set(name=name, index=index, expr=expr, file=file, line=line)


def _parse_run_stmt(match: re.Match, file: str, line: int) -> RunStmt:
    body = match.group(1).strip()
    if not body:
        raise QnQError('после "Run;" ожидался вызов функции', file, line)
    # Префикс "Run;" — часть формы выражения (§2.0), возвращаем его перед
    # разбором: инструкция Run; обязана иметь вид вызова NAME[...].
    expr = parse_expression("Run; " + body, file, line)
    if not isinstance(expr, Call):
        raise QnQError('инструкция Run; требует вызова вида ИМЯ[...]',
                       file, line)
    return RunStmt(name=expr.name, args=expr.args, file=file, line=line)


def _parse_params(text: str, file: str, line: int) -> List[Param]:
    """Разобрать параметры функции; аннотации 2.0 -> внутренние имена."""

    text = text.strip()
    if not text:
        return []
    params: List[Param] = []
    for part in _split_top_level_commas(text):
        item = part.strip()
        if not item:
            raise QnQError("пустой параметр функции", file, line)
        match = _PARAM_RE.match(item)
        if match is None:
            raise QnQError(f'неверный параметр функции: "{item}"', file, line)
        name = match.group(1)
        annotation = match.group(2)
        if annotation is not None:
            if annotation in _ANNOTATIONS:
                annotation = _ANNOTATIONS[annotation]
            elif annotation in _LEGACY_ANNOTATIONS:
                raise QnQError(
                    "устаревший тип вместо number/decimal/text/list: "
                    f'"as {match.group(2)}" → "as '
                    f'{_LEGACY_ANNOTATIONS[match.group(2)]}"',
                    file, line,
                )
            else:
                raise QnQError(
                    f'неизвестный тип параметра "{annotation}" '
                    "(допустимы number, decimal, text, list)",
                    file, line,
                )
        params.append(Param(name=name, annotation=annotation))
    return params


# ---------------------------------------------------------------------------
# Блоки и главная точка входа
# ---------------------------------------------------------------------------


@dataclass
class _Frame:
    """Открытый блок: заголовок, тело, ожидаемый отступ тела."""

    kind: str                       # 'func' | 'if' | 'loop'
    header_indent: int
    body_indent: Optional[int]
    body: List[Any]
    node: Any
    chain_state: str = "if"         # для if: 'if' | 'orif' | 'or'


def _handle_branch(
    stack: List[_Frame],
    kind: str,
    match: re.Match,
    indent: int,
    file: str,
    line: int,
) -> None:
    """Обработать ``OrIf``/``Or``: продолжить цепочку открытого ``If``."""

    while stack and stack[-1].header_indent > indent:
        stack.pop()

    word = "OrIf" if kind == "orif" else "Or"

    if not stack:
        raise QnQError(f"инструкция {word}; без предшествующего If", file, line)

    frame = stack[-1]
    if frame.header_indent != indent:
        raise QnQError(
            f"инструкция {word}; должна быть на уровне отступа своего If",
            file, line,
        )
    if frame.kind != "if":
        raise QnQError(f"инструкция {word}; без предшествующего If", file, line)
    if frame.chain_state == "or":
        raise QnQError(f"инструкция {word}; не может следовать после Or;",
                       file, line)

    if kind == "orif":
        cond = _require_expression(match.group(1), file, line, "OrIf")
    else:
        cond = None

    branch = IfBranch(cond=cond, body=[], file=file, line=line)
    frame.node.branches.append(branch)
    frame.body = branch.body
    frame.body_indent = None
    frame.chain_state = "orif" if kind == "orif" else "or"


def _process_segment(
    module: Module,
    stack: List[_Frame],
    content: str,
    indent: int,
    file: str,
    line: int,
) -> None:
    """Обработать один сегмент физической строки (одну инструкцию)."""

    kind, match = _classify(content, file, line)
    assert match is not None

    if kind in ("orif", "or"):
        _handle_branch(stack, kind, match, indent, file, line)
        return

    # Закрываем блоки, чей заголовок не глубже текущей инструкции.
    while stack and indent <= stack[-1].header_indent:
        stack.pop()

    if stack:
        top = stack[-1]
        if top.body_indent is None:
            top.body_indent = indent
        elif indent < top.body_indent:
            raise QnQError("несоответствующий отступ", file, line)
        elif indent > top.body_indent:
            raise QnQError("лишний отступ (неожиданное углубление)",
                           file, line)
    elif indent != 0:
        raise QnQError("неожиданный отступ в начале области", file, line)

    target: List[Any] = stack[-1].body if stack else module.items

    if kind == "func":
        if stack:
            raise QnQError(
                "функция может быть объявлена только на верхнем уровне",
                file, line,
            )
        params = _parse_params(match.group(2), file, line)
        func = Func(name=match.group(1), params=params, body=[],
                    file=file, line=line)
        module.items.append(func)
        stack.append(_Frame("func", indent, None, func.body, func))
    elif kind == "if":
        cond = _require_expression(match.group(1), file, line, "If")
        branch = IfBranch(cond=cond, body=[], file=file, line=line)
        node = If(branches=[branch], file=file, line=line)
        target.append(node)
        stack.append(_Frame("if", indent, None, branch.body, node, "if"))
    elif kind == "repeat":
        cond = _require_expression(match.group(1), file, line, "Repeat")
        node = Loop(cond=cond, body=[], file=file, line=line)
        target.append(node)
        stack.append(_Frame("loop", indent, None, node.body, node))
    elif kind == "set":
        target.append(_parse_set_decl(match, file, line))
    elif kind == "setto":
        target.append(_parse_setto(match, file, line))
    elif kind == "tell":
        expr = _require_expression(match.group(1), file, line, "Tell")
        target.append(Tell(expr=expr, file=file, line=line))
    elif kind == "ask":
        target_text = match.group(1).strip()
        name, idx = _parse_target(target_text, file, line, "Ask")
        target.append(Listen(name=name, index=idx, file=file, line=line))
    elif kind == "return":
        rest = match.group(1).strip()
        expr = parse_expression(rest, file, line) if rest else None
        target.append(Return(expr=expr, file=file, line=line))
    elif kind == "break":
        target.append(Break(file=file, line=line))
    elif kind == "continue":
        target.append(Continue(file=file, line=line))
    elif kind == "run":
        target.append(_parse_run_stmt(match, file, line))
    elif kind == "connect":  # pragma: no cover - включается load()
        raise QnQError(
            'директива Connect; должна стоять отдельной строкой: её нельзя '
            'использовать в составе строки с разделителем "\\"',
            file, line,
        )
    else:  # pragma: no cover - защита от рассинхронизации таблиц
        raise QnQError(f'неизвестная инструкция "{kind}"', file, line)


def parse(source_lines: List[Any]) -> Module:
    """Построить :class:`qnq.ast.Module` по списку строк исходника.

    ``source_lines`` — последовательность объектов ``SourceLine``
    (``.file``, ``.line``, ``.text``; контракт §9 v1.1). Каждая физическая
    строка может содержать несколько инструкций через ``\\``; отступ
    берётся по её началу. Возвращает дерево без семантических проверок:
    типы, области видимости и зарезервированные имена — забота
    анализатора.
    """

    module = Module()
    stack: List[_Frame] = []

    for index, source_line in enumerate(source_lines, start=1):
        text = _source_text(source_line)
        file, line = _source_pos(source_line, index)

        cleaned = text.rstrip()
        if not cleaned.strip():
            continue

        indent, _unused = _split_indent(cleaned)
        segments = split_instructions(cleaned)
        if not segments:
            # пустая/комментарийная строка или строка из «\»-разделителей
            continue

        for column, segment in segments:
            content = _strip_line_trailing_semicolon(segment)
            if not content:
                raise QnQError(f"пустая инструкция (колонка {column})",
                               file, line)
            try:
                _process_segment(module, stack, content, indent, file, line)
            except QnQError as exc:
                if "(колонка " in exc.message:
                    raise
                raise QnQError(
                    f"{exc.message} (колонка {column})",
                    exc.file or file,
                    exc.line or line,
                ) from None

    return module
