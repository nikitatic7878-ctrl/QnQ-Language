#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
QnQ -> C — прототип компилятора (пятая итерация)
================================================

Транслирует файл с авторским синтаксисом QnQ в код C и (по желанию)
собирает его компилятором gcc.

Поддерживаемые конструкции QnQ -> C:
    Local "Helloworld" for Script; HW   ->  const char* HW = "Helloworld";
    Local 5 for Script; X               ->  int X = 5;
    Local X + 5 * 2 for Script; Result  ->  int Result = X + 5 * 2;
    Local Run: GetInt[] * 2 for Script; V -> int V = GetInt() * 2;
    Local Array[10, 20, 30] for Script; A -> int A[] = {10, 20, 30};
    Local Len; HW for Script; S          ->  int S = strlen(HW);
    Local A + " " + B for Script; C      ->  char C[256];
                                            snprintf(C, sizeof(C), "%s %s", A, B);
    Set; X = 20                         ->  X = 20;
    Set; A{1} = 50                      ->  A[1] = 50;
    Listen; X                           ->  scanf("%d", &X);  / %lf / fgets
    Tell; "Hello"                       ->  printf("Hello\\n");
    func FuncName[]; for                ->  void FuncName() {
    func Add[a as int, b as str]; for   ->  void Add(int a, const char* b) {
    func Proc[arr as Array, n]; for     ->  void Proc(int* arr, int n) {
    Return; X                           ->  return X;
    If HW >= 4; do                      ->  if (HW >= 4) {
    OrIf X == 3; do                     ->  } else if (X == 3) {
    Or; do                              ->  } else {
    Loop X < 10; do                     ->  while (X < 10) {
    Run: MyFunc[]                       ->  MyFunc();
    Include; "stdlib.qnq"               ->  подставляет файл (ищется и в
                                            папке компилятора)

Блоки `func ...; for`, `If ...; do` и `Loop ...; do` закрываются
автоматически по отступам исходника (как в Python).

Что нового в пятой итерации:
  * Listen; Имя — ввод с клавиатуры: scanf для int/double, безопасный
    fgets для строк. Строки под Listen; объявляются буфером char[256].
  * Конкатенация строк в выражениях (Local, Set;, Tell;) компилируется
    в snprintf (Local A + " " + B for Script; C -> char C[256] + snprintf).
  * Массивы можно передавать в функции: func Proc[arr as Array, n]; for
    -> void Proc(int* arr, int n); тип указателя выводится по вызовам.
  * stdlib.qnq — стандартная библиотека QnQ (Max, Min, Square, Fact, ...);
    Include; "stdlib.qnq" работает из любой папки (файл ищется и рядом
    с компилятором).



Запуск:
    python qnq_compiler.py main.qnq             # main.qnq -> main.c
    python qnq_compiler.py main.qnq --compile   # + сборка main.exe через gcc
    python qnq_compiler.py main.qnq --run       # сборка и запуск
"""

import argparse
import os
import re
import subprocess
import sys

# Папка компилятора: здесь ищется stdlib.qnq и другие общие библиотеки.
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# ----------------------------------------------------------------------
# Константы и регулярные выражения
# ----------------------------------------------------------------------

INDENT_UNIT = 4  # один уровень отступа = 4 пробела
TAB_WIDTH = 4    # табуляция приравнивается к TAB_WIDTH пробелам

# Local <значение> for Script; <имя>
_LOCAL_RE = re.compile(
    r'^Local\s+(.+?)\s+for\s+Script\s*;\s*([A-Za-z_][A-Za-z0-9_]*)\s*;?$'
)
# Tell; <выражение>
_TELL_RE = re.compile(r'^Tell\s*;\s*(.+?)\s*;?$')
# func <имя>[<параметры>]; for   (параметр: "имя" или "имя as тип")
_FUNC_RE = re.compile(
    r'^func\s+([A-Za-z_][A-Za-z0-9_]*)\s*\[\s*(.*?)\s*\]\s*;\s*for\s*;?$'
)
# If <условие>; do
_IF_RE = re.compile(r'^If\s+(.+?)\s*;\s*do\s*;?$')
# OrIf <условие>; do   ->   } else if (<условие>) {
_ORIF_RE = re.compile(r'^OrIf\s+(.+?)\s*;\s*do\s*;?$')
# Or; do   ->   } else {
_OR_RE = re.compile(r'^Or\s*;\s*do\s*;?$')
# Run: <имя>[<аргументы>]
_RUN_RE = re.compile(
    r'^Run\s*:\s*([A-Za-z_][A-Za-z0-9_]*)\s*\[\s*(.*?)\s*\]\s*;?$'
)
# Loop <условие>; do   ->   while (<условие>) {
_LOOP_RE = re.compile(r'^Loop\s+(.+?)\s*;\s*do\s*;?$')
# Set; <имя>[{индекс}] = <выражение>
_SET_RE = re.compile(
    r'^Set\s*;\s*([A-Za-z_][A-Za-z0-9_]*)(\{[^{}]*\})?\s*=\s*(.+?)\s*;?$'
)
# Return; <выражение>  (значение может отсутствовать -> return;)
_RETURN_RE = re.compile(r'^Return\s*;?\s*(.*?)\s*;?$')
# Listen; <имя>[{индекс}]  (ввод с клавиатуры)
_LISTEN_RE = re.compile(
    r'^Listen\s*;\s*([A-Za-z_][A-Za-z0-9_]*)(\{[^{}]*\})?'
)
# Include; "файл.qnq"
_INCLUDE_RE = re.compile(r'^Include\s*;\s*"([^"]+)"\s*;?$')
# Литерал массива: Тег[элемент, элемент, ...]
_ARRAY_LIT_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*\s*\[(.*)\]\s*$')
# Терм вызова функции в выражении: Run: Имя[
_CALL_START_RE = re.compile(r'Run\s*:\s*([A-Za-z_][A-Za-z0-9_]*)')
# Терм длины: Len; Переменная
_LEN_RE = re.compile(r'Len\s*;\s*([A-Za-z_][A-Za-z0-9_]*)')

_INT_RE = re.compile(r'^-?\d+$')
_FLOAT_RE = re.compile(r'^-?\d+\.\d+$')
_NAME_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')
_IDENT_RE = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')
# Допустимые символы в выражениях (математика, сравнения, Run:/Len;, строки)
_EXPR_SAFE_RE = re.compile(r'^[A-Za-z0-9_."\s+*/()<>=!{}\[\]:;,%-]+$')

# Псевдонимы типов QnQ -> C-типы ('array' — параметр-массив, указатель)
_TYPE_ALIASES = {
    'str': 'const char*', 'string': 'const char*', 'text': 'const char*',
    'int': 'int', 'integer': 'int',
    'double': 'double', 'float': 'double',
    'array': 'array', 'arr': 'array',
}
# Обратное отображение C-тип -> внутреннее имя типа (для таблицы имён)
_CTYPE_TO_SYMBOL = {
    'const char*': 'str', 'int': 'int', 'double': 'double',
    'int*': 'arr:int', 'double*': 'arr:double', 'const char**': 'arr:str',
}
_SYMBOL_TO_CTYPE = {'str': 'const char*', 'int': 'int', 'double': 'double'}
# C-типы указателей для массивов по типу элемента
_ARRAY_CTYPE = {'str': 'const char**', 'int': 'int*', 'double': 'double*'}


class QnQError(Exception):
    """Ошибка разбора или трансляции QnQ-кода."""


# ----------------------------------------------------------------------
# Подготовка строк исходника
# ----------------------------------------------------------------------

def strip_comment(line):
    """Удаляет комментарий `# ...`, не трогая `#` внутри строковых литералов."""
    in_string = False
    for i, ch in enumerate(line):
        if ch == '"':
            in_string = not in_string
        elif ch == '#' and not in_string and (i == 0 or line[i - 1].isspace()):
            return line[:i].rstrip()
    return line.rstrip()


def indent_width(line):
    """Ширина отступа строки в символах (табуляция -> TAB_WIDTH пробелов)."""
    line = line.replace('\t', ' ' * TAB_WIDTH)
    return len(line) - len(line.lstrip(' '))


def is_string_literal(value):
    """Является ли значение одним строковым литералом (без конкатенаций)."""
    return (value.count('"') == 2 and value.startswith('"')
            and value.endswith('"'))


def split_args(s):
    """Разбивает список по запятым.

    Запятые внутри строковых литералов, скобок [] (аргументы/массивы)
    и {} (индексы массивов) не считаются разделителями.
    """
    args = []
    current = []
    in_string = False
    depth = 0
    for ch in s:
        if ch == '"':
            in_string = not in_string
            current.append(ch)
        elif not in_string and ch in '[{':
            depth += 1
            current.append(ch)
        elif not in_string and ch in ']}':
            depth -= 1
            current.append(ch)
        elif ch == ',' and not in_string and depth == 0:
            args.append(''.join(current).strip())
            current = []
        else:
            current.append(ch)
    tail = ''.join(current).strip()
    if tail:
        args.append(tail)
    return args


def normalize_type(raw):
    """Приводит название типа QnQ к C-типу."""
    key = raw.strip().lower()
    if key not in _TYPE_ALIASES:
        raise QnQError(f'неизвестный тип "{raw}" (доступны: str, int, double)')
    return _TYPE_ALIASES[key]


# ----------------------------------------------------------------------
# Директива Include (подключение файлов)
# ----------------------------------------------------------------------

def _resolve_include_path(path, base_dir):
    """Ищет файл Include: сначала рядом с включающим файлом, затем в
    папке компилятора (там лежит stdlib.qnq)."""
    candidates = [
        os.path.normpath(os.path.join(base_dir, path)),
        os.path.normpath(os.path.join(SCRIPT_DIR, path)),
    ]
    for cand in candidates:
        if os.path.isfile(cand):
            return cand
    return candidates[0]   # первый кандидат — для сообщения об ошибке


def preprocess_includes(lines, base_dir, seen=None):
    """Рекурсивно подставляет содержимое файлов из Include; "...".

    Вызывается до токенизации: команда Include; заменяется на содержимое
    подключаемого файла, поэтому все функции/переменные из него
    попадают в общие таблицы и прототипы.
    """
    if seen is None:
        seen = set()
    out = []
    for line_no, raw_line in enumerate(lines, start=1):
        stripped = strip_comment(raw_line).strip()
        m = _INCLUDE_RE.match(stripped)
        if not m:
            out.append(raw_line)
            continue
        path = m.group(1)
        full_path = _resolve_include_path(path, base_dir)
        real_path = os.path.realpath(full_path)
        if real_path in seen:
            raise QnQError(
                f'строка {line_no}: циклический Include; "{path}"'
            )
        if not os.path.isfile(full_path):
            raise QnQError(
                f'строка {line_no}: файл Include; "{path}" не найден'
            )
        with open(full_path, encoding='utf-8-sig') as fh:
            content = fh.read()
        seen.add(real_path)
        included = preprocess_includes(content.splitlines(),
                                       os.path.dirname(full_path), seen)
        seen.discard(real_path)
        # Сохраняем отступ строки Include, чтобы файл вложился в блок.
        prefix = raw_line[:len(raw_line) - len(raw_line.lstrip())]
        if prefix:
            included = [prefix + ln if ln.strip() else ln for ln in included]
        out.extend(included)
    return out


# ----------------------------------------------------------------------
# Синтаксическое дерево
# ----------------------------------------------------------------------

class Node:
    """Узел дерева разбора.

    kind: 'root' | 'func' | 'if' | 'elif' | 'else' | 'stmt'
    Для 'if': payload — условие основного If, branches — список веток
    ('elif'/'else'). Для 'elif': payload — условие. Для 'else' — без payload.
    content_indent — минимальная ширина отступа, при которой строка
    считается телом данного блока.
    """

    __slots__ = ('kind', 'raw', 'line_no', 'indent', 'content_indent',
                 'name', 'payload', 'children', 'branches')

    def __init__(self, kind, raw, line_no, indent=0):
        self.kind = kind
        self.raw = raw
        self.line_no = line_no
        self.indent = indent
        self.content_indent = indent + 1
        self.name = None
        self.payload = None
        self.children = []
        self.branches = []


def classify(line, line_no):
    """Определяет тип строки QnQ и создаёт узел дерева."""
    m = _FUNC_RE.match(line)
    if m:
        node = Node('func', line, line_no)
        node.name = m.group(1)
        node.payload = m.group(2).strip()  # параметры функции (если были)
        return node
    m = _IF_RE.match(line)
    if m:
        node = Node('if', line, line_no)
        node.payload = m.group(1).strip()  # условие
        return node
    m = _ORIF_RE.match(line)
    if m:
        node = Node('elif', line, line_no)
        node.payload = m.group(1).strip()  # условие
        return node
    m = _OR_RE.match(line)
    if m:
        return Node('else', line, line_no)
    m = _LOOP_RE.match(line)
    if m:
        node = Node('loop', line, line_no)
        node.payload = m.group(1).strip()  # условие
        return node
    if (_LOCAL_RE.match(line) or _TELL_RE.match(line)
            or _RUN_RE.match(line) or _SET_RE.match(line)
            or _RETURN_RE.match(line) or _LISTEN_RE.match(line)):
        return Node('stmt', line, line_no)
    raise QnQError(
        f'строка {line_no}: не удалось распознать команду: "{line}"'
    )


def parse(source_text):
    """Строит дерево блоков из текста QnQ (вложенность задаётся отступами)."""
    root = Node('root', '', 0)
    root.content_indent = 0
    stack = [root]
    for line_no, raw_line in enumerate(source_text.splitlines(), start=1):
        line = strip_comment(raw_line)
        if not line:
            continue
        width = indent_width(line)
        node = classify(line.strip(), line_no)

        # OrIf/Or продолжают цепочку ближайшего If на этом уровне отступа.
        if node.kind in ('elif', 'else'):
            last = None
            while len(stack) > 1 and stack[-1].content_indent > width:
                last = stack.pop()
            if last is not None and last.kind != 'if':
                raise QnQError(
                    f'строка {line_no}: "{node.raw}" должно следовать за If '
                    f'(предыдущий блок — {last.kind})'
                )
            if last is None and stack[-1].kind != 'if':
                raise QnQError(
                    f'строка {line_no}: OrIf/Or без предшествующего If'
                )
            owner = last if last is not None else stack[-1]
            owner.branches.append(node)
            node.indent = width
            node.content_indent = width + 1
            if last is not None:
                stack.append(owner)  # возвращаем If в стек, чтобы цепочка продолжилась
            stack.append(node)
            continue

        # Обычные строки: закрываем блоки, чьё тело начинается глубже.
        while len(stack) > 1 and stack[-1].content_indent > width:
            stack.pop()
        stack[-1].children.append(node)
        if node.kind in ('func', 'if', 'loop'):
            node.indent = width
            node.content_indent = width + 1
            stack.append(node)
    return root


# ----------------------------------------------------------------------
# Генератор C-кода
# ----------------------------------------------------------------------

class Generator:
    """Генерирует C-код по дереву разбора."""

    def __init__(self, root):
        self.root = root
        self.func_table = {}       # имя функции -> узел 'func'
        self.param_types = {}      # имя функции -> [(имя_параметра, C_тип)]
        self.global_symbols = {}   # имя переменной -> тип ('str'|'int'|'double')
        self.uses_strings = False  # нужен ли #include <string.h>
        self.warnings = []         # предупреждения компилятора QnQ
        self.mutated_vars = set()  # переменные, изменяемые командой Set
        self.return_types = {}     # функция -> C-тип возврата (None = void)
        self.arrays = {}           # массив -> (тип_элемента, фиксированный_размер)
        self.listen_vars = set()   # переменные, читаемые через Listen;
        self.buffer_vars = set()   # строки-буферы char[N] (Listen;/конкатенация)
        self._current_ret = None   # тип возврата в текущем контексте

        self._collect_functions()
        self._collect_mutated()
        self._collect_listen_vars()
        # Таблицы типов зависят друг от друга (глобалы -> параметры ->
        # возврат -> глобалы), поэтому анализируем до сходимости.
        for _ in range(4):
            self.warnings = []   # предупреждения пересчитываются заново
            before = (dict(self.global_symbols),
                      dict(self.param_types), dict(self.return_types))
            self._collect_global_symbols()
            self._infer_param_types()
            self._infer_return_types()
            after = (dict(self.global_symbols),
                     dict(self.param_types), dict(self.return_types))
            if before == after:
                break

    # ------------------------------------------------------------------
    # Анализ программы
    # ------------------------------------------------------------------

    def _walk_subtree(self, node):
        """Итератор по узлу и всем его потомкам (включая ветки if/else)."""
        yield node
        for child in node.children:
            yield from self._walk_subtree(child)
        for branch in node.branches:
            yield from self._walk_subtree(branch)

    def _walk(self):
        """Итератор по всем узлам дерева разбора."""
        yield from self._walk_subtree(self.root)

    def _collect_functions(self):
        """Собирает объявления функций и проверяет их уникальность."""
        for node in self._walk():
            if node.kind != 'func':
                continue
            if node.name in self.func_table:
                raise QnQError(
                    f'строка {node.line_no}: функция "{node.name}" '
                    f'уже объявлена'
                )
            self.func_table[node.name] = node

    def _collect_global_symbols(self):
        """Строит глобальную таблицу имён по всем командам Local.

        Для выражений тип выводится через _expr_type (по уже известным
        переменным и литералам). Проход идёт в порядке следования кода,
        поэтому зависимости обычно уже лежат в таблице.
        """
        for node in self._walk():
            if node.kind != 'stmt':
                continue
            # Set в строку-буфер с конкатенацией: цель должна быть буфером.
            m_set = _SET_RE.match(node.raw)
            if m_set:
                target = m_set.group(1)
                if (self.global_symbols.get(target) == 'str'
                        and self._try_concat(m_set.group(3).strip(),
                                             self.global_symbols)):
                    self.buffer_vars.add(target)
                continue
            m = _LOCAL_RE.match(node.raw)
            if not m:
                continue
            value = m.group(1).strip()
            name = m.group(2)
            m_arr = _ARRAY_LIT_RE.match(value)
            if m_arr:
                elements = [e for e in split_args(m_arr.group(1)) if e.strip()]
                elem_type = self._array_elem_type(elements, self.global_symbols)
                self.global_symbols[name] = 'arr:' + elem_type
                self.arrays[name] = (elem_type, len(elements))
                continue
            var_type = self._value_type(value)
            if var_type is None:
                if self._try_concat(value, self.global_symbols):
                    self.buffer_vars.add(name)   # конкатенация -> буфер
                var_type = self._expr_type(value, self.global_symbols)
            if var_type:
                self.global_symbols[name] = var_type

    def _value_type(self, value):
        """Тип значения Local: 'str' | 'int' | 'double' | None."""
        if value.startswith('"'):
            return 'str'
        if _INT_RE.match(value):
            return 'int'
        if _FLOAT_RE.match(value):
            return 'double'
        return None

    def _expr_type(self, expr, symbols):
        """Тип выражения: 'str' | 'int' | 'double'.

        Учитываются: строки, дробные литералы, double-переменные, элементы
        массивов, вызовы функций (по типу их возврата) и Len (число).
        """
        # Len; X — всегда число: убираем его, чтобы не мешал анализу типов.
        if _LEN_RE.search(expr):
            expr = _LEN_RE.sub(' ', expr)
        if '"' in expr:
            return 'str'
        if _FLOAT_RE.search(expr):
            return 'double'
        expr_type = 'int'
        for var in _IDENT_RE.findall(expr):
            var_type = symbols.get(var)
            if var_type is None:
                continue
            if var_type.startswith('arr:'):
                var_type = var_type[4:]   # тип элемента массива
            if var_type == 'str':
                return 'str'
            if var_type == 'double':
                expr_type = 'double'
        for m in _CALL_START_RE.finditer(expr):
            ret = self.return_types.get(m.group(1))
            if ret == 'const char*':
                return 'str'
            if ret == 'double':
                expr_type = 'double'
        return expr_type

    def _array_elem_type(self, elements, symbols):
        """Общий тип элементов массива (по литералам и выражениям)."""
        types = set()
        for e in elements:
            t = self._value_type(e)
            if t is None:
                t = self._expr_type(e, symbols)
            types.add(t)
        if len(types) == 1:
            return types.pop()
        # Смешанные типы: берём самый «вместительный» и предупреждаем.
        if 'str' in types:
            chosen = 'str'
        elif 'double' in types:
            chosen = 'double'
        else:
            chosen = 'int'
        self.warnings.append(
            f'массив с элементами разных типов {sorted(types)}; '
            f'используется {chosen}'
        )
        return chosen

    def _collect_mutated(self):
        """Собирает имена переменных, изменяемых командой Set."""
        for node in self._walk():
            if node.kind != 'stmt':
                continue
            m = _SET_RE.match(node.raw)
            if m:
                self.mutated_vars.add(m.group(1))

    def _collect_listen_vars(self):
        """Собирает переменные, читаемые через Listen;.

        Такие строки объявляются буфером char[256], чтобы fgets было куда
        писать.
        """
        for node in self._walk():
            if node.kind != 'stmt':
                continue
            m = _LISTEN_RE.match(node.raw)
            if m:
                var = m.group(1)
                self.listen_vars.add(var)
                self.buffer_vars.add(var)

    def _collect_calls(self):
        """Собирает все вызовы Run: в любых выражениях.

        имя функции -> список списков аргументов (ищет Run: F[...] не только
        в отдельных командах, но и внутри Local/Tell/Set/условий).
        """
        calls = {}
        for node in self._walk():
            if node.kind != 'stmt':
                continue
            text = node.raw
            n = len(text)
            i = 0
            while i < n:
                if text[i] == '"':
                    j = text.find('"', i + 1)
                    i = (j + 1) if j != -1 else n
                    continue
                m = _CALL_START_RE.match(text, i)
                if m:
                    name = m.group(1)
                    k = m.end()
                    while k < n and text[k] in ' \t':
                        k += 1
                    if k < n and text[k] == '[':
                        close = self._match_bracket(text, k)
                        if close != -1:
                            calls.setdefault(name, []).append(
                                split_args(text[k + 1:close]))
                            i = close + 1
                            continue
                    i = m.end()
                    continue
                i += 1
        return calls

    def _infer_arg_type(self, arg):
        """Тип аргумента вызова: литерал, переменная, массив или выражение."""
        if arg.startswith('"') and arg.endswith('"') and len(arg) >= 2:
            return 'str'
        if _INT_RE.match(arg):
            return 'int'
        if _FLOAT_RE.match(arg):
            return 'double'
        if _EXPR_SAFE_RE.match(arg):
            t = self.global_symbols.get(arg)
            if t and t.startswith('arr:'):
                return t   # сам массив (не элемент)
            return self._expr_type(arg, self.global_symbols)
        return None

    def _infer_param_types(self):
        """Определяет C-типы параметров всех функций.

        Приоритет: явная аннотация `имя as тип` > типы аргументов во всех
        вызовах Run: > по умолчанию int.
        """
        calls = self._collect_calls()
        for name, node in self.func_table.items():
            specs = [s for s in split_args(node.payload) if s.strip()]
            params = []
            for spec in specs:
                if ' as ' in spec:
                    pname, ptype = spec.split(' as ', 1)
                    pname = pname.strip()
                    explicit = normalize_type(ptype)
                else:
                    pname = spec.strip()
                    explicit = None
                if not _NAME_RE.match(pname):
                    raise QnQError(
                        f'строка {node.line_no}: неверное имя параметра '
                        f'"{pname}" функции "{name}"'
                    )
                params.append((pname, explicit))

            resolved = []
            for idx, (pname, explicit) in enumerate(params):
                if explicit == 'array':
                    ctype = self._resolve_array_param(pname, name, idx, calls)
                elif explicit:
                    ctype = explicit
                else:
                    types = set()
                    for args in calls.get(name, []):
                        if idx < len(args):
                            inferred = self._infer_arg_type(args[idx].strip())
                            if inferred:
                                types.add(inferred)
                    if len(types) == 1:
                        t = types.pop()
                        if t.startswith('arr:'):
                            ctype = _ARRAY_CTYPE[t[4:]]
                        else:
                            ctype = _SYMBOL_TO_CTYPE[t]
                    else:
                        ctype = 'int'
                        if len(types) > 1:
                            self.warnings.append(
                                f'функция {name}: параметр {pname} получает '
                                f'разные типы в вызовах {sorted(types)}; '
                                f'используется int'
                            )
                resolved.append((pname, ctype))
            self.param_types[name] = resolved

    def _resolve_array_param(self, pname, func_name, idx, calls):
        """Тип параметра-массива: указатель по типу массива из вызовов."""
        elem_types = set()
        for args in calls.get(func_name, []):
            if idx < len(args):
                t = self._infer_arg_type(args[idx].strip())
                if t and t.startswith('arr:'):
                    elem_types.add(t[4:])
        if len(elem_types) == 1:
            return _ARRAY_CTYPE[elem_types.pop()]
        if len(elem_types) > 1:
            self.warnings.append(
                f'функция {func_name}: параметр-массив {pname} получает '
                f'массивы разных типов {sorted(elem_types)}; используется int*'
            )
        return 'int*'

    # ------------------------------------------------------------------
    # Трансляция выражений и команд
    # ------------------------------------------------------------------

    def _infer_return_types(self):
        """Определяет C-тип возврата функций по командам Return.

        None — void; иначе C-тип ('int' | 'double' | 'const char*').
        При разных типах возврата в одной функции выдаётся
        предупреждение и выбирается int.
        """
        for name, node in self.func_table.items():
            scope = dict(self.global_symbols)
            for pname, ctype in self.param_types[name]:
                scope[pname] = _CTYPE_TO_SYMBOL[ctype]

            types = set()
            has_bare_return = False
            for sub in self._walk_subtree(node):
                if sub.kind != 'stmt':
                    continue
                m = _RETURN_RE.match(sub.raw)
                if not m:
                    continue
                value = m.group(1).strip()
                if not value:
                    has_bare_return = True
                    continue
                ret_type = self._value_type(value)
                if ret_type is None:
                    ret_type = self._expr_type(value, scope)
                types.add(ret_type)

            if not types:
                self.return_types[name] = None          # void
            elif len(types) == 1:
                self.return_types[name] = _SYMBOL_TO_CTYPE[types.pop()]
            else:
                self.return_types[name] = 'int'
                self.warnings.append(
                    f'функция {name}: разные типы возврата {sorted(types)}; '
                    f'используется int'
                )
            if has_bare_return and types:
                self.warnings.append(
                    f'функция {name}: есть Return без значения, но функция '
                    f'возвращает результат'
                )

    def _is_string_operand(self, expr, symbols):
        """Строка ли операнд: литерал, переменная str, элемент str-массива,
        либо вызов функции, возвращающей строку."""
        if expr.startswith('"') and expr.endswith('"') and len(expr) >= 2:
            return True
        if symbols.get(expr) == 'str':
            return True
        m_idx = re.match(r'^([A-Za-z_][A-Za-z0-9_]*)\{.*\}$', expr)
        if m_idx:
            vt = symbols.get(m_idx.group(1))
            if vt and vt.startswith('arr:'):
                return vt[4:] == 'str'
        m = _CALL_START_RE.match(expr)
        if m:
            return self.return_types.get(m.group(1)) == 'const char*'
        return False

    @staticmethod
    def _loc(line_no):
        """Префикс «строка N: » для сообщений об ошибках (может быть None)."""
        return f'строка {line_no}: ' if line_no else ''

    def _split_top_level_plus(self, expr):
        """Разбивает выражение по + вне скобок, кавычек и индексов."""
        parts = []
        current = []
        depth = 0
        in_string = False
        for ch in expr:
            if ch == '"':
                in_string = not in_string
                current.append(ch)
            elif not in_string and ch in '([{':
                depth += 1
                current.append(ch)
            elif not in_string and ch in ')]}':
                depth -= 1
                current.append(ch)
            elif not in_string and ch == '+' and depth == 0:
                parts.append(''.join(current))
                current = []
            else:
                current.append(ch)
        tail = ''.join(current)
        if tail.strip():
            parts.append(tail)
        return parts

    def _try_concat(self, expr, symbols, line_no=None):
        """Если expr — цепочка + хотя бы с одним строковым операндом,
        возвращает (формат_snprintf, [C-операнды]), иначе None."""
        parts = self._split_top_level_plus(expr)
        if len(parts) < 2:
            return None
        fmt = []
        operands = []
        has_string = False
        for part in parts:
            part = part.strip()
            if not part:
                continue
            if self._is_string_operand(part, symbols):
                has_string = True
                fmt.append('%s')
            elif self._expr_type(part, symbols) == 'double':
                fmt.append('%f')
            else:
                fmt.append('%d')
            operands.append(self._translate_expr(part, symbols, line_no))
        if not has_string:
            return None
        return ''.join(fmt), operands

    def translate_condition(self, cond, symbols, line_no=None):
        """Переводит условие If/OrIf/Loop, включая безопасное сравнение строк."""
        if not _EXPR_SAFE_RE.match(cond):
            raise QnQError(f'недопустимое выражение в условии: "{cond}"')
        m = re.match(r'^(.*?)\s*(==|!=)\s*(.*)$', cond)
        if m:
            lhs_raw = m.group(1).strip()
            op = m.group(2)
            rhs_raw = m.group(3).strip()
            lhs = self._translate_expr(lhs_raw, symbols, line_no)
            rhs = self._translate_expr(rhs_raw, symbols, line_no)
            if self._is_string_operand(lhs_raw, symbols) or \
                    self._is_string_operand(rhs_raw, symbols):
                self.uses_strings = True
                cmp = '==' if op == '==' else '!='
                return f'strcmp({lhs}, {rhs}) {cmp} 0'
            return f'{lhs} {op} {rhs}'
        m = re.match(r'^(.*?)\s*(>=|<=|>|<)\s*(.*)$', cond)
        if m:
            lhs_raw = m.group(1).strip()
            op = m.group(2)
            rhs_raw = m.group(3).strip()
            if self._is_string_operand(lhs_raw, symbols) or \
                    self._is_string_operand(rhs_raw, symbols):
                self.warnings.append(
                    f'строковое сравнение "{cond}" оператором {op} '
                    f'транслируется как есть; поддерживаются только == и !='
                )
            lhs = self._translate_expr(lhs_raw, symbols, line_no)
            rhs = self._translate_expr(rhs_raw, symbols, line_no)
            return f'{lhs} {op} {rhs}'
        return self._translate_expr(cond, symbols, line_no)

    def build_printf(self, arg, symbols, line_no=None):
        """Строит вызов printf для аргумента команды Tell."""
        if arg.startswith('"') and arg.endswith('"') and len(arg) >= 2:
            text = arg[1:-1]
            text = text.replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%')
            return f'printf("{text}\\n");'
        if _INT_RE.match(arg):
            return f'printf("%d\\n", {arg});'
        if _FLOAT_RE.match(arg):
            return f'printf("%f\\n", {arg});'
        var_type = symbols.get(arg)
        if var_type == 'int':
            return f'printf("%d\\n", {arg});'
        if var_type == 'double':
            return f'printf("%f\\n", {arg});'
        if var_type == 'str':
            return f'printf("%s\\n", {arg});'
        if _EXPR_SAFE_RE.match(arg):
            # Конкатенация строк: разворачиваем в несколько аргументов printf.
            concat = self._try_concat(arg, symbols, line_no)
            if concat:
                fmt, operands = concat
                return f'printf("{fmt}\\n", {", ".join(operands)});'
            # Выражение (математика, вызовы, массивы): формат по типу.
            expr_type = self._expr_type(arg, symbols)
            fmt = {'int': 'd', 'double': 'f', 'str': 's'}.get(expr_type, 's')
            arg_c = self._translate_expr(arg, symbols, line_no)
            return f'printf("%{fmt}\\n", {arg_c});'
        return f'printf("%s\\n", {arg});'   # строки (и неизвестные имена)

    def translate_stmt(self, node, symbols):
        """Превращает команду QnQ (узел 'stmt') в строку кода C."""
        m = _LOCAL_RE.match(node.raw)
        if m:
            return self._emit_local(node, m, symbols)

        m = _SET_RE.match(node.raw)
        if m:
            var_name = m.group(1)
            index_spec = m.group(2)
            value = m.group(3).strip()
            if var_name not in symbols:
                self.warnings.append(
                    f'строка {node.line_no}: переменная "{var_name}" '
                    f'не объявлена (Set)'
                )
            if not _EXPR_SAFE_RE.match(value):
                raise QnQError(
                    f'строка {node.line_no}: недопустимое выражение '
                    f'в Set: "{value}"'
                )
            if index_spec:
                idx = self._translate_expr(index_spec[1:-1].strip(),
                                           symbols, node.line_no)
                target = f'{var_name}[{idx}]'
            else:
                target = var_name
            if var_name in self.buffer_vars:
                # Запись в строку-буфер — безопасный snprintf.
                concat = self._try_concat(value, symbols, node.line_no)
                if concat:
                    fmt, operands = concat
                    if any(var_name in op for op in operands):
                        self.warnings.append(
                            f'строка {node.line_no}: Set; пишет в буфер '
                            f'"{var_name}" из него же (пересечение буферов '
                            f'в snprintf) — неопределённое поведение'
                        )
                    return (f'snprintf({target}, sizeof({target}), "{fmt}", '
                            f'{", ".join(operands)});')
                value_c = self._translate_expr(value, symbols, node.line_no)
                if var_name in value_c:
                    self.warnings.append(
                        f'строка {node.line_no}: Set; пишет в буфер '
                        f'"{var_name}" из него же (пересечение буферов '
                        f'в snprintf) — неопределённое поведение'
                    )
                return f'snprintf({target}, sizeof({target}), "%s", {value_c});'
            value_c = self._translate_expr(value, symbols, node.line_no)
            return f'{target} = {value_c};'

        m = _LISTEN_RE.match(node.raw)
        if m:
            return self._emit_listen(node, m, symbols)

        m = _TELL_RE.match(node.raw)
        if m:
            return self.build_printf(m.group(1).strip(), symbols, node.line_no)

        m = _RUN_RE.match(node.raw)
        if m:
            return self._translate_call(node, m, symbols)

        m = _RETURN_RE.match(node.raw)
        if m:
            value = m.group(1).strip()
            if not value:
                if self._current_ret == '__main__':
                    return 'return 0;'
                if self._current_ret is None:
                    return 'return;'   # void-функция
                return 'return 0;'
            if not _EXPR_SAFE_RE.match(value):
                raise QnQError(
                    f'строка {node.line_no}: недопустимое выражение '
                    f'в Return: "{value}"'
                )
            if self._try_concat(value, symbols, node.line_no):
                raise QnQError(
                    f'строка {node.line_no}: конкатенация строк в Return '
                    f'не поддерживается (сначала соберите строку через Local)'
                )
            value_c = self._translate_expr(value, symbols, node.line_no)
            return f'return {value_c};'

        raise QnQError(f'строка {node.line_no}: неизвестная команда: "{node.raw}"')

    def _emit_local(self, node, match, symbols):
        """Транслирует Local: литерал, выражение, массив или Len; X."""
        value = match.group(1).strip()
        name = match.group(2)

        # Литерал массива: Local Array[10, 20, 30] for Script; M
        m_arr = _ARRAY_LIT_RE.match(value)
        if m_arr:
            elements = [e for e in split_args(m_arr.group(1)) if e.strip()]
            if not elements:
                raise QnQError(f'строка {node.line_no}: пустой массив')
            elem_type = self._array_elem_type(elements, symbols)
            elements_c = [self._translate_expr(e, symbols, node.line_no)
                          for e in elements]
            symbols[name] = 'arr:' + elem_type
            self.arrays[name] = (elem_type, len(elements))
            if elem_type == 'str':
                self.uses_strings = True
            ctype = _SYMBOL_TO_CTYPE[elem_type]
            return f'{ctype} {name}[] = {{{", ".join(elements_c)}}};'

        if not _EXPR_SAFE_RE.match(value):
            raise QnQError(
                f'строка {node.line_no}: недопустимое выражение '
                f'в Local: "{value}"'
            )
        value_c = self._translate_expr(value, symbols, node.line_no)
        var_type = self._value_type(value)
        if var_type is None:
            var_type = self._expr_type(value, symbols)
        symbols[name] = var_type
        if var_type == 'str':
            # Строки-буферы: для Listen; и конкатенации.
            concat = self._try_concat(value, symbols, node.line_no)
            if name in self.buffer_vars or concat:
                self.buffer_vars.add(name)
                if is_string_literal(value):
                    return f'char {name}[256] = {value_c};'
                if concat:
                    fmt, operands = concat
                    return (f'char {name}[256];\n'
                            f'snprintf({name}, sizeof({name}), "{fmt}", '
                            f'{", ".join(operands)});')
                return (f'char {name}[256];\n'
                        f'snprintf({name}, sizeof({name}), "%s", {value_c});')
            self.uses_strings = True
            return f'const char* {name} = {value_c};'
        if var_type == 'int':
            return f'int {name} = {value_c};'
        return f'double {name} = {value_c};'

    def _emit_listen(self, node, match, symbols):
        """Listen; Имя[{индекс}] — ввод с клавиатуры по типу переменной."""
        var_name = match.group(1)
        index_spec = match.group(2)
        var_type = symbols.get(var_name)
        if var_type is None:
            raise QnQError(
                f'строка {node.line_no}: Listen; к неизвестной '
                f'переменной "{var_name}"'
            )
        if var_type.startswith('arr:'):
            var_type = var_type[4:]   # тип элемента массива
        target = var_name
        if index_spec:
            idx = self._translate_expr(index_spec[1:-1].strip(),
                                       symbols, node.line_no)
            target = f'{var_name}[{idx}]'
        if var_type == 'int':
            return f'scanf("%d", &{target});'
        if var_type == 'double':
            return f'scanf("%lf", &{target});'
        if var_type == 'str':
            self.uses_strings = True
            return (f'fgets({target}, sizeof({target}), stdin);\n'
                    f'{target}[strcspn({target}, "\\n")] = 0;')
        raise QnQError(
            f'строка {node.line_no}: Listen; применим к int, double и str; '
            f'"{var_name}" имеет тип {var_type}'
        )

    def _translate_call(self, node, match, symbols):
        """Переводит Run: Имя[аргументы] в вызов функции на C."""
        func_name = match.group(1)
        args = [a for a in split_args(match.group(2))]
        translated = [self._translate_expr(a.strip(), symbols, node.line_no)
                      for a in args]
        self._validate_call(func_name, len(translated), node.line_no)
        return f'{func_name}({", ".join(translated)});'

    def _validate_call(self, func_name, argc, line_no):
        """Проверяет существование функции и количество аргументов."""
        if func_name not in self.func_table:
            raise QnQError(
                f'{self._loc(line_no)}вызов неизвестной функции '
                f'"{func_name}" (не найдено объявление func)'
            )
        expected = len(self.param_types[func_name])
        if argc != expected:
            raise QnQError(
                f'{self._loc(line_no)}функция {func_name} ожидает '
                f'{expected} аргументов, передано {argc}'
            )

    def _translate_expr(self, expr, symbols, line_no=None):
        """Переводит выражение QnQ в C-выражение.

        Заменяет Run: F[args] на вызов F(args), Len; X — на strlen(X) или
        размер массива, а {индекс} массива — на [индекс].
        """
        out = []
        i = 0
        n = len(expr)
        while i < n:
            ch = expr[i]
            if ch == '"':
                j = expr.find('"', i + 1)
                if j == -1:
                    j = n - 1
                out.append(expr[i:j + 1])
                i = j + 1
                continue
            m = _CALL_START_RE.match(expr, i)
            if m:
                name = m.group(1)
                k = m.end()
                while k < n and expr[k] in ' \t':
                    k += 1
                if k < n and expr[k] == '[':
                    close = self._match_bracket(expr, k)
                    if close != -1:
                        args = [a for a in split_args(expr[k + 1:close])]
                        translated = [
                            self._translate_expr(a.strip(), symbols, line_no)
                            for a in args
                        ]
                        self._validate_call(name, len(translated), line_no)
                        out.append(f'{name}({", ".join(translated)})')
                        i = close + 1
                        continue
                # Run: не является вызовом функции — оставляем как есть.
                out.append(m.group(0))
                i = m.end()
                continue
            m = _LEN_RE.match(expr, i)
            if m:
                out.append(self._translate_len(m.group(1), symbols, line_no))
                i = m.end()
                continue
            if ch == '{':
                out.append('[')
                i += 1
                continue
            if ch == '}':
                out.append(']')
                i += 1
                continue
            out.append(ch)
            i += 1
        return ''.join(out)

    def _translate_len(self, var, symbols, line_no):
        """Len; X: strlen(X) для строки или фиксированный размер массива."""
        var_type = symbols.get(var)
        if var_type is None:
            raise QnQError(
                f'{self._loc(line_no)}Len; применяется к неизвестной '
                f'переменной "{var}"'
            )
        if var_type.startswith('arr:'):
            if var in self.arrays:
                return str(self.arrays[var][1])
            raise QnQError(
                f'{self._loc(line_no)}размер массива-параметра "{var}" '
                f'неизвестен; передайте его отдельным аргументом'
            )
        if var_type == 'str':
            self.uses_strings = True
            return f'strlen({var})'
        raise QnQError(
            f'{self._loc(line_no)}Len; применим только к строкам и массивам; '
            f'"{var}" имеет тип {var_type}'
        )

    def _match_bracket(self, text, start):
        """Ищет парную ] для [ на позиции start (с учётом вложенности)."""
        depth = 0
        n = len(text)
        i = start
        while i < n:
            ch = text[i]
            if ch == '"':
                j = text.find('"', i + 1)
                i = (j + 1) if j != -1 else n
                continue
            if ch == '[':
                depth += 1
            elif ch == ']':
                depth -= 1
                if depth == 0:
                    return i
            i += 1
        return -1

    # ------------------------------------------------------------------
    # Генерация C-файла
    # ------------------------------------------------------------------

    def emit_block(self, node, out, depth, symbols):
        """Рекурсивно выводит узел дерева в виде кода C."""
        pad = '    ' * depth
        if node.kind == 'func':
            ret_ctype = self.return_types.get(node.name)
            ret = 'void' if ret_ctype is None else ret_ctype
            params = ', '.join(
                f'{ctype} {name}' for name, ctype in self.param_types[node.name]
            )
            out.append(f'{pad}{ret} {node.name}({params}) {{')
            scope = dict(self.global_symbols)
            for name, ctype in self.param_types[node.name]:
                scope[name] = _CTYPE_TO_SYMBOL[ctype]
            prev_ret = self._current_ret
            self._current_ret = ret_ctype
            for child in node.children:
                self.emit_block(child, out, depth + 1, scope)
            self._current_ret = prev_ret
            if ret_ctype is not None:
                out.append(pad + '    return 0;')  # страховка от непустых путей
            out.append(f'{pad}}}')
        elif node.kind == 'if':
            cond = self.translate_condition(node.payload, symbols, node.line_no)
            out.append(f'{pad}if ({cond}) {{')
            for child in node.children:
                self.emit_block(child, out, depth + 1, symbols)
            for branch in node.branches:
                if branch.kind == 'elif':
                    cond = self.translate_condition(branch.payload, symbols,
                                                    branch.line_no)
                    out.append(f'{pad}}} else if ({cond}) {{')
                else:
                    out.append(f'{pad}}} else {{')
                for child in branch.children:
                    self.emit_block(child, out, depth + 1, symbols)
            out.append(f'{pad}}}')
        elif node.kind == 'loop':
            cond = self.translate_condition(node.payload, symbols, node.line_no)
            out.append(f'{pad}while ({cond}) {{')
            for child in node.children:
                self.emit_block(child, out, depth + 1, symbols)
            out.append(f'{pad}}}')
        elif node.kind == 'stmt':
            code = self.translate_stmt(node, symbols)
            for code_line in code.split('\n'):
                out.append(pad + code_line)

    def _global_runtime_init(self, node, symbols):
        """Для глобала с выражением возвращает (нулевое_объявление, присваивание).

        Инициализатор глобальной переменной в C должен быть константой,
        поэтому выражение вычисляется в начале main.
        """
        m = _LOCAL_RE.match(node.raw)
        name = m.group(2)
        value = m.group(1).strip()
        concat = self._try_concat(value, symbols, node.line_no)
        if concat:
            fmt, operands = concat
            self.buffer_vars.add(name)
            return (f'char {name}[256];',
                    f'snprintf({name}, sizeof({name}), "{fmt}", '
                    f'{", ".join(operands)});')
        var_type = self._expr_type(value, symbols)
        value_c = self._translate_expr(value, symbols, node.line_no)
        if name in self.buffer_vars and var_type == 'str':
            return (f'char {name}[256];',
                    f'snprintf({name}, sizeof({name}), "%s", {value_c});')
        mutable = name in self.mutated_vars
        if var_type == 'str':
            self.uses_strings = True
            ptr = 'char*' if mutable else 'const char*'
            return f'{ptr} {name} = 0;', f'{name} = {value_c};'
        if var_type == 'int':
            return f'int {name} = 0;', f'{name} = {value_c};'
        return f'double {name} = 0.0;', f'{name} = {value_c};'

    def _emit_global_decl(self, node, symbols, mutable):
        """Транслирует глобальное Local в объявление на верхнем уровне.

        Изменяемые строки объявляются как char*, неизменяемые — как
        const char* (оба варианта безопасны: Set только переназначает
        указатель и не меняет содержимое строки).
        """
        line = self.translate_stmt(node, symbols)
        if mutable and line.startswith('const char*'):
            line = 'char*' + line[len('const char*'):]
        return line

    def generate(self):
        """Собирает весь C-файл и возвращает его текст."""
        functions = [n for n in self.root.children if n.kind == 'func']
        top_nodes = [n for n in self.root.children if n.kind != 'func']

        # Глобальные переменные — Local на верхнем уровне вне функций;
        # остальные команды попадают в int main().
        # Глобалы с выражением в инициализаторе нельзя задать константой C:
        # объявляем их нулевыми и инициализируем в начале main.
        global_decls = []
        global_runtime = []
        main_nodes = []
        for node in top_nodes:
            if node.kind == 'stmt' and _LOCAL_RE.match(node.raw):
                value = _LOCAL_RE.match(node.raw).group(1).strip()
                concat = self._try_concat(value, self.global_symbols)
                if (_ARRAY_LIT_RE.match(value)
                        or (self._value_type(value) is not None and not concat)):
                    global_decls.append(node)
                else:
                    global_runtime.append(node)
            else:
                main_nodes.append(node)

        main_symbols = dict(self.global_symbols)

        out = []
        # Глобальные объявления переменных (видны всем функциям).
        for node in global_decls:
            var_name = _LOCAL_RE.match(node.raw).group(2)
            out.append(self._emit_global_decl(node, main_symbols,
                                              var_name in self.mutated_vars))
        for node in global_runtime:
            zero_decl, _assign = self._global_runtime_init(node, main_symbols)
            out.append(zero_decl)
        if global_decls or global_runtime:
            out.append('')

        # Прототипы всех функций — чтобы вызовы работали в любом порядке.
        for fn in functions:
            params = ', '.join(
                f'{ctype} {name}' for name, ctype in self.param_types[fn.name]
            )
            ret_ctype = self.return_types.get(fn.name)
            ret = 'void' if ret_ctype is None else ret_ctype
            out.append(f'{ret} {fn.name}({params});')
        if functions:
            out.append('')

        for fn in functions:
            self.emit_block(fn, out, 0, {})
            out.append('')

        out.append('int main() {')
        out.append('#ifdef _WIN32')
        out.append('    SetConsoleOutputCP(CP_UTF8);')
        out.append('#endif')
        self._current_ret = '__main__'
        # Инициализация глобалов с выражением (константой они быть не могут).
        for node in global_runtime:
            _zero_decl, assign = self._global_runtime_init(node, main_symbols)
            out.append('    ' + assign)
        for node in main_nodes:
            self.emit_block(node, out, 1, main_symbols)
        self._current_ret = None
        out.append('    return 0;')
        out.append('}')

        body = '\n'.join(out) + '\n'

        header = ['#include <stdio.h>']
        if self.uses_strings:
            header.append('#include <string.h>')
        header.extend([
            '#ifdef _WIN32',
            '#include <windows.h>',
            '#endif',
            '',
        ])
        return '\n'.join(header) + body

    def report_warnings(self):
        """Выводит предупреждения в stderr."""
        for warning in self.warnings:
            print(f'Предупреждение QnQ: {warning}', file=sys.stderr)


def generate_c(root):
    """Генерирует C-код по дереву разбора (обёртка над Generator)."""
    gen = Generator(root)
    code = gen.generate()
    gen.report_warnings()
    return code


# ----------------------------------------------------------------------
# Сборка и запуск
# ----------------------------------------------------------------------

def compile_c(c_file, exe_file):
    """Собирает C-файл компилятором gcc."""
    print(f'[gcc] {c_file} -> {exe_file}')
    result = subprocess.run(
        ['gcc', c_file, '-o', exe_file,
         '-finput-charset=UTF-8', '-fexec-charset=UTF-8'],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        print(result.stdout, file=sys.stderr)
        print(result.stderr, file=sys.stderr)
        sys.exit(1)
    print('[gcc] сборка прошла успешно')


def run_exe(exe_file):
    """Запускает скомпилированную программу."""
    print(f'[run] {exe_file}')
    return subprocess.run([exe_file]).returncode


def main():
    parser = argparse.ArgumentParser(
        prog=os.path.basename(__file__),
        description='Прототип компилятора QnQ -> C (вторая итерация).',
    )
    parser.add_argument(
        'input', nargs='?', default='main.qnq',
        help='исходный файл QnQ (по умолчанию: main.qnq)',
    )
    parser.add_argument(
        '-o', '--output',
        help='выходной C-файл (по умолчанию: рядом с входным, расширение .c)',
    )
    parser.add_argument(
        '--compile', action='store_true',
        help='дополнительно собрать .exe компилятором gcc',
    )
    parser.add_argument(
        '--run', action='store_true',
        help='собрать .exe и сразу запустить его',
    )
    parser.add_argument(
        '-q', '--quiet', action='store_true',
        help='не выводить сгенерированный C-код на экран',
    )
    args = parser.parse_args()

    if not os.path.isfile(args.input):
        print(f'Ошибка: исходный файл "{args.input}" не найден.', file=sys.stderr)
        return 1

    try:
        with open(args.input, encoding='utf-8-sig') as fh:
            source = fh.read()
        lines = preprocess_includes(source.splitlines(),
                                    os.path.dirname(args.input))
        root = parse('\n'.join(lines))
        c_code = generate_c(root)
    except QnQError as exc:
        print(f'Ошибка QnQ: {exc}', file=sys.stderr)
        return 1
    except OSError as exc:
        print(f'Ошибка ввода-вывода: {exc}', file=sys.stderr)
        return 1

    c_file = args.output or (os.path.splitext(args.input)[0] + '.c')
    try:
        with open(c_file, 'w', encoding='utf-8') as fh:
            fh.write(c_code)
    except OSError as exc:
        print(f'Ошибка записи "{c_file}": {exc}', file=sys.stderr)
        return 1

    if not args.quiet:
        print(c_code)
    print(f'[ok] C-код сохранён в "{c_file}"')

    if args.run or args.compile:
        exe_file = os.path.splitext(c_file)[0] + '.exe'
        compile_c(c_file, exe_file)
        if args.run:
            return run_exe(exe_file)
    return 0


if __name__ == '__main__':
    sys.exit(main())





