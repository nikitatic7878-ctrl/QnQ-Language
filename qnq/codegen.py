"""Генерация C11 по результату анализа QnQ 2.2 (docs/v2.2-spec.md).

Синтаксис языка 2.2 — 2.1 плюс логические ``&&``/``||``/``!``, ``Break;``/
``Continue;``, аргументы командной строки и новые строковые/файловые
встроенные функции; архитектура компилятора и контракты §9 спецификации
v1.1 не меняются, поэтому генератор по-прежнему работает с AST и
результатом анализа, а не с текстом инструкций. Имена C-классов самого AST
(``Local``, ``Set``, ``Listen``, ``RunStmt``, ``Loop``, ``Break``,
``Continue``) — это внутренние имена контракта, к синтаксису 2.x отношения
не имеют.

Модуль читает ``expr.type``, ``Var.variable``, ``Index.variable``,
``Call.function``, ``Len.variable``, ``Len.index``, ``Local.declared``,
``Set.variable``, ``Listen.variable``, ``RunStmt.function``,
``Binary.is_concat``/``Binary.str_compare``, ``Unary.op``, ``Func.c_name``,
``Analysis.globals``/``Analysis.functions``, ``Type.buffered`` и не
заглядывает во внутренности анализатора. Имена типов в диагностике берутся
из ``types.type_name`` (единственное место).
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from . import ast as qast
from .diagnostics import QnQError
from .runtime_c import RUNTIME_C
from .types import type_name

__all__ = ["generate"]

STR_BUFFER_SIZE = 256

_HEADER = r"""/* Сгенерировано компилятором QnQ 2.2 — не редактируйте вручную. */
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <errno.h>
#include <limits.h>
#include <stdarg.h>
#include <sys/stat.h>

#ifdef _WIN32
#  include <windows.h>
#endif
"""

_CMP_OPS = ("==", "!=", "<", "<=", ">", ">=")
_LOGIC_OPS = ("&&", "||")

# Встроенные функции QnQ (2.1–2.2, docs/v2.1-spec.md §1–§2, v2.2-spec.md §3–§6):
# имя QnQ -> C-хелпер.
_BUILTIN_HELPERS = {
    # 2.1: строки
    "CharCode": "qnq_char_code",
    "Chr": "qnq_chr",
    "Substr": "qnq_substr",
    "IndexOf": "qnq_index_of",
    "ParseInt": "qnq_parse_int",
    "ToText": "qnq_to_text",
    # 2.1: файлы и вывод
    "OpenRead": "qnq_open_read",
    "OpenWrite": "qnq_open_write",
    "ReadLine": "qnq_read_line",
    "Eof": "qnq_eof",
    "Write": "qnq_write",
    "WriteLine": "qnq_write_line",
    "Close": "qnq_close",
    "WriteOut": "qnq_write_out",
    "WriteOutLine": "qnq_write_out_line",
    "Fail": "qnq_fail",
    # 2.2: аргументы командной строки
    "ArgCount": "qnq_arg_count",
    "Arg": "qnq_arg_text",
    # 2.2: строки
    "Trim": "qnq_trim",
    "Replace": "qnq_replace",
    "StartsWith": "qnq_starts_with",
    "EndsWith": "qnq_ends_with",
    "ToLower": "qnq_to_lower",
    "ToUpper": "qnq_to_upper",
    "ParseDecimal": "qnq_parse_decimal",
    # 2.2: файлы
    "OpenAppend": "qnq_open_append",
    "Seek": "qnq_seek",
    "FileSize": "qnq_file_size",
    "Exists": "qnq_exists",
    "ReadAll": "qnq_read_all",
    # 2.2: выход
    "Exit": "qnq_exit",
}


# ---------------------------------------------------------------------------
# C-литералы
# ---------------------------------------------------------------------------

def _c_string_literal(text: str) -> str:
    """Экранирует произвольную строку в C-литерал (UTF-8-байты сохраняются)."""
    out = ['"']
    for ch in text:
        code = ord(ch)
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        elif ch == "\r":
            out.append("\\r")
        elif code < 0x20 or code == 0x7F:
            out.append("\\%03o" % code)
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def _c_printf_literal(text: str) -> str:
    """C-литерал для строки-формата printf: знак % удваивается."""
    return _c_string_literal(text.replace("%", "%%"))


def _c_double_literal(value: float) -> str:
    """C-литерал double: всегда с точкой или экспонентой."""
    text = repr(float(value))
    if text in ("inf", "-inf", "nan"):
        # Недостижимо для литералов QnQ, но не генерируем невалидный C.
        return "(0.0 / 0.0)" if text == "nan" else ("(1.0 / 0.0)" if text == "inf" else "(-1.0 / 0.0)")
    if "." not in text and "e" not in text and "E" not in text:
        text += ".0"
    return text


# ---------------------------------------------------------------------------
# Классы C-типов, соответствующие Type из qnq/types.py
# ---------------------------------------------------------------------------

def _scalar_ctype(type_) -> str:
    kind = type_.kind
    if kind == "int":
        return "int"
    if kind == "double":
        return "double"
    if kind == "str":
        return "const char*"
    raise QnQError(
        "внутренняя ошибка генерации: недопустимый скалярный тип %s" % type_name(type_)
    )


def _elem_ctype(elem_type) -> str:
    if elem_type.kind == "str":
        return "const char*"
    return _scalar_ctype(elem_type)


def _pointer_ctype(elem_type) -> str:
    """Тип массива-параметра (аннотация `list`): указатель на элемент."""
    if elem_type.kind == "str":
        return "const char**"
    if elem_type.kind == "int":
        return "int*"
    if elem_type.kind == "double":
        return "double*"
    raise QnQError(
        "внутренняя ошибка генерации: недопустимый тип элемента массива %s"
        % type_name(elem_type)
    )


def _return_ctype(type_) -> str:
    kind = type_.kind
    if kind == "void":
        return "void"
    if kind == "str":
        return "const char*"
    return _scalar_ctype(type_)


def _func_c_name(info) -> str:
    node = getattr(info, "node", None)
    if node is not None:
        c_name = getattr(node, "c_name", None)
        if c_name:
            return c_name
        return node.name
    raise QnQError("внутренняя ошибка генерации: у функции нет узла AST")


class _Generator:
    """Одноразовый генератор C-файла для одного Analysis."""

    def __init__(self, analysis) -> None:
        self.analysis = analysis
        self._lines: List[str] = []
        self._level = 0
        self._tmp_count = 0
        self._return_type = None
        self._ret_buffer: Optional[str] = None
        self._ret_label: Optional[str] = None
        # id(Variable) глобалов, чьё объявление уже содержит инициализатор
        # (литеральные text-массивы) — их не нужно инициализировать в main.
        self._inline_global_inits = set()

    # -- вывод строк -------------------------------------------------------
    def _line(self, text: str = "") -> None:
        self._lines.append(("    " * self._level + text) if text else "")

    def _new_tmp(self) -> str:
        name = "qnq_tmp_%d" % self._tmp_count
        self._tmp_count += 1
        return name

    def _capture(self, fn, arg=None) -> Tuple[List[str], str]:
        """Выполняет fn(arg), собирая порождённые строки отдельно от основного буфера."""
        saved = self._lines
        self._lines = []
        try:
            result = fn(arg)
            captured = self._lines
        finally:
            self._lines = saved
        return captured, result

    def _emit_captured(self, lines: List[str], extra_levels: int = 0) -> None:
        pad = "    " * extra_levels
        for line in lines:
            self._lines.append(pad + line if line else line)

    # -- верхний уровень ---------------------------------------------------
    def generate(self) -> str:
        out: List[str] = [
            _HEADER.rstrip("\n"),
            "",
            RUNTIME_C.strip("\n"),
            "",
        ]

        global_decls = self._global_declarations()
        if global_decls:
            out.extend(global_decls)
            out.append("")

        ret_decls = []
        for info in self.analysis.functions:
            if info.return_type.kind == "str":
                name = self._ret_name(info)
                ret_decls.append("static char %s[%d];" % (name, STR_BUFFER_SIZE))
        if ret_decls:
            out.extend(ret_decls)
            out.append("")

        prototypes = [self._prototype(info) for info in self.analysis.functions]
        if prototypes:
            out.extend(prototypes)
            out.append("")

        for info in self.analysis.functions:
            out.extend(self._render_function(info))
            out.append("")

        out.extend(self._render_main())
        return "\n".join(out) + "\n"

    # -- глобалы -----------------------------------------------------------
    @staticmethod
    def _is_buffered_array(type_) -> bool:
        """text-массив: элементы — независимые буферы char[256] (§2)."""
        return type_.kind == "array" and bool(getattr(type_, "buffered", False))

    def _global_declarations(self) -> List[str]:
        """Объявления глобалов в порядке исходника (литеральные text-массивы — с инициализатором)."""
        declarations: List[str] = []
        seen = set()
        for item in self.analysis.module.items:
            if isinstance(item, qast.Local) and getattr(item.declared, "kind", None) == "global":
                declarations.append(self._global_declaration_for(item))
                seen.add(id(item.declared))
        for var in self.analysis.globals:
            if id(var) not in seen:
                declarations.append(self._global_declaration(var))
        return declarations

    def _global_declaration_for(self, stmt) -> str:
        initializer = self._buffered_array_initializer(stmt.declared, stmt.elements)
        if initializer is not None:
            self._inline_global_inits.add(id(stmt.declared))
            return initializer
        return self._global_declaration(stmt.declared)

    def _global_declaration(self, var) -> str:
        type_ = var.type
        c_name = var.c_name
        if type_.kind == "str":
            if var.is_buffer:
                return "char %s[%d];" % (c_name, STR_BUFFER_SIZE)
            return "const char* %s;" % c_name
        if type_.kind == "array":
            size = self._array_size(var)
            if self._is_buffered_array(type_):
                return "char %s[%d][%d];" % (c_name, size, STR_BUFFER_SIZE)
            return "%s %s[%d];" % (_elem_ctype(type_.elem), c_name, size)
        return "%s %s;" % (_scalar_ctype(type_), c_name)

    def _buffered_array_initializer(self, var, elements) -> Optional[str]:
        """`char A[N][256] = {"a", "b"};`, если все элементы — короткие литералы."""
        if not self._is_buffered_array(var.type) or not elements:
            return None
        parts: List[str] = []
        for element in elements:
            if not isinstance(element, qast.StrLit):
                return None
            if len(element.value.encode("utf-8")) > STR_BUFFER_SIZE - 1:
                return None
            parts.append(_c_string_literal(element.value))
        size = self._array_size(var)
        return "char %s[%d][%d] = {%s};" % (
            var.c_name, size, STR_BUFFER_SIZE, ", ".join(parts))

    def _local_array_declaration(self, var, elements) -> Optional[str]:
        """Объявление локального массива; для литерального text-массива — с инициализатором."""
        return self._buffered_array_initializer(var, elements)

    @staticmethod
    def _array_size(var) -> int:
        size = var.array_size
        if size is None:
            size = var.type.size
        if size is None:
            raise QnQError("внутренняя ошибка генерации: размер массива %r неизвестен" % var.name)
        return size

    def _emit_global_init(self, stmt) -> None:
        var = stmt.declared
        if id(var) in self._inline_global_inits:
            return
        type_ = var.type
        c_name = var.c_name
        if type_.kind == "array":
            if self._is_buffered_array(type_):
                for index, element in enumerate(stmt.elements or []):
                    self._emit_buffered_element_assign(
                        var, str(index), "%s[%d]" % (var.name, index), element)
                return
            for index, element in enumerate(stmt.elements or []):
                self._emit_element_assign(c_name, type_.elem, index, element)
        elif type_.kind == "str":
            self._assign_string(c_name, stmt.expr)
        else:
            value = self._expr(stmt.expr)
            self._line("%s = %s;" % (c_name, value))

    def _text_array_label(self, var, index) -> str:
        """Человекочитаемое имя элемента для предупреждения об обрезке."""
        if isinstance(index, int):
            inside = str(index)
        elif isinstance(index, qast.IntLit):
            inside = str(index.value)
        else:
            inside = "..."
        return "%s[%s]" % (var.name, inside)

    def _emit_buffered_element_assign(self, var, index_text: str, label: str, expr) -> None:
        """Копирование строки в буфер элемента text-массива."""
        is_concat = isinstance(expr, qast.Binary) and getattr(expr, "is_concat", False)
        value = self._str_expr(expr)
        if not is_concat and self._references_variable(expr, var.c_name):
            tmp = self._new_tmp()
            self._line(
                'qnq_str_fmt(%s, sizeof %s, %s, "%%s", %s);'
                % (tmp, tmp, _c_string_literal("временная строка"), value)
            )
            value = tmp
        self._line(
            'qnq_str_fmt(%s[%s], %d, %s, "%%s", %s);'
            % (var.c_name, index_text, STR_BUFFER_SIZE, _c_string_literal(label), value)
        )

    # -- функции -----------------------------------------------------------
    @staticmethod
    def _ret_name(info) -> str:
        return "qnq_ret_" + _func_c_name(info)

    def _param_ctype(self, var) -> str:
        if var.type.kind == "array":
            return _pointer_ctype(var.type.elem)
        return _scalar_ctype(var.type)

    def _prototype(self, info) -> str:
        params = ", ".join(self._param_ctype(param) for param in info.params) or "void"
        return "%s %s(%s);" % (_return_ctype(info.return_type), _func_c_name(info), params)

    def _render_function(self, info) -> List[str]:
        node = info.node
        params = ", ".join(
            "%s %s" % (self._param_ctype(param), param.c_name) for param in info.params
        ) or "void"
        header = "%s %s(%s)" % (_return_ctype(info.return_type), _func_c_name(info), params)

        def emit() -> None:
            for param in info.params:
                self._line("(void)%s;" % param.c_name)
            for stmt in node.body:
                self._emit_stmt(stmt)

        saved_return = (self._return_type, self._ret_buffer, self._ret_label)
        self._return_type = info.return_type
        if info.return_type.kind == "str":
            self._ret_buffer = self._ret_name(info)
            self._ret_label = "возврат функции " + _func_c_name(info)
        else:
            self._ret_buffer = None
            self._ret_label = None
        try:
            body, tmp_used = self._render_body(emit)
        finally:
            self._return_type, self._ret_buffer, self._ret_label = saved_return

        lines = [header, "{"]
        for index in range(tmp_used):
            lines.append("    char qnq_tmp_%d[%d];" % (index, STR_BUFFER_SIZE))
        lines.extend(body)
        lines.append("}")
        return lines

    def _render_main(self) -> List[str]:
        def emit() -> None:
            for item in self.analysis.module.items:
                if isinstance(item, qast.Func):
                    continue
                if isinstance(item, qast.Local) and getattr(item.declared, "kind", None) == "global":
                    self._emit_global_init(item)
                else:
                    self._emit_stmt(item)
            self._line("return 0;")

        body, tmp_used = self._render_body(emit)
        lines = ["int main(int qnq_cli_argc, char **qnq_cli_argv)", "{"]
        for index in range(tmp_used):
            lines.append("    char qnq_tmp_%d[%d];" % (index, STR_BUFFER_SIZE))
        # Аргументы командной строки (2.2, §3): сохраняем до тела программы.
        lines.append("    qnq_main_argc = qnq_cli_argc;")
        lines.append("    qnq_main_argv = qnq_cli_argv;")
        lines.append("#ifdef _WIN32")
        lines.append("    SetConsoleOutputCP(CP_UTF8);")
        lines.append("#endif")
        lines.extend(body)
        lines.append("}")
        return lines

    def _render_body(self, emitter) -> Tuple[List[str], int]:
        saved = (self._lines, self._level, self._tmp_count)
        self._lines, self._level, self._tmp_count = [], 1, 0
        try:
            emitter()
            body = self._lines
            tmp_used = self._tmp_count
        finally:
            self._lines, self._level, self._tmp_count = saved
        return body, tmp_used

    # -- инструкции --------------------------------------------------------
    def _emit_stmt(self, stmt) -> None:
        break_cls = getattr(qast, "Break", None)
        if break_cls is not None and isinstance(stmt, break_cls):
            self._line("break;")
            return
        continue_cls = getattr(qast, "Continue", None)
        if continue_cls is not None and isinstance(stmt, continue_cls):
            self._line("continue;")
            return
        if isinstance(stmt, qast.Local):
            self._emit_local(stmt)
        elif isinstance(stmt, qast.Set):
            self._emit_set(stmt)
        elif isinstance(stmt, qast.Tell):
            self._emit_tell(stmt)
        elif isinstance(stmt, qast.Listen):
            self._emit_listen(stmt)
        elif isinstance(stmt, qast.RunStmt):
            helper = self._builtin_helper(stmt)
            if helper is not None:
                self._line("%s;" % self._builtin_call(helper, stmt.args))
            else:
                self._line("%s;" % self._call_expr_from(stmt.function, stmt.args))
        elif isinstance(stmt, qast.Return):
            self._emit_return(stmt)
        elif isinstance(stmt, qast.If):
            self._emit_if(stmt)
        elif isinstance(stmt, qast.Loop):
            self._emit_loop(stmt)
        else:
            raise QnQError(
                "внутренняя ошибка генерации: неизвестная инструкция %r"
                % type(stmt).__name__,
                getattr(stmt, "file", None),
                getattr(stmt, "line", None),
            )

    def _emit_local(self, stmt) -> None:
        var = stmt.declared
        type_ = var.type
        c_name = var.c_name
        if type_.kind == "array":
            size = self._array_size(var)
            if self._is_buffered_array(type_):
                initializer = self._local_array_declaration(var, stmt.elements)
                if initializer is not None:
                    self._line(initializer)
                    self._line("(void)%s;" % c_name)
                    return
                self._line("char %s[%d][%d];" % (c_name, size, STR_BUFFER_SIZE))
                self._line("(void)%s;" % c_name)
                for index, element in enumerate(stmt.elements or []):
                    self._emit_buffered_element_assign(
                        var, str(index), "%s[%d]" % (var.name, index), element)
                return
            self._line("%s %s[%d];" % (_elem_ctype(type_.elem), c_name, size))
            self._line("(void)%s;" % c_name)
            for index, element in enumerate(stmt.elements or []):
                self._emit_element_assign(c_name, type_.elem, index, element)
            return
        if type_.kind == "str":
            self._line("char %s[%d];" % (c_name, STR_BUFFER_SIZE))
            self._line("(void)%s;" % c_name)
            self._assign_string(c_name, stmt.expr)
            return
        value = self._expr(stmt.expr)
        self._line("%s %s = %s;" % (_scalar_ctype(type_), c_name, value))
        self._line("(void)%s;" % c_name)

    def _emit_element_assign(self, array_c_name: str, elem_type, index: int, expr) -> None:
        if elem_type.kind == "str":
            value = self._str_expr(expr)
        else:
            value = self._expr(expr)
        self._line("%s[%d] = %s;" % (array_c_name, index, value))

    def _emit_set(self, stmt) -> None:
        var = stmt.variable
        type_ = var.type
        c_name = var.c_name
        if stmt.index is not None:
            elem_type = type_.elem
            index = self._index_value(stmt.index, var)
            if elem_type.kind == "str":
                if self._is_buffered_array(type_):
                    self._emit_buffered_element_assign(
                        var, index, self._text_array_label(var, stmt.index), stmt.expr)
                    return
                value = self._str_expr(stmt.expr)
                self._line("%s[%s] = %s;" % (c_name, index, value))
                return
            value = self._expr(stmt.expr)
            self._line("%s[%s] = %s;" % (c_name, index, value))
            return
        if type_.kind == "str":
            self._assign_string(c_name, stmt.expr)
            return
        value = self._expr(stmt.expr)
        self._line("%s = %s;" % (c_name, value))

    def _emit_tell(self, stmt) -> None:
        expr = stmt.expr
        type_ = expr.type
        if type_.kind == "str":
            if isinstance(expr, qast.StrLit):
                text = expr.value + "\n"
                self._line("printf(%s);" % _c_printf_literal(text))
                return
            if isinstance(expr, qast.Binary) and getattr(expr, "is_concat", False):
                fmt, args = self._format_parts(expr)
                fmt += "\n"
                self._line("printf(%s%s);" % (_c_string_literal(fmt), self._args_suffix(args)))
                return
            self._line('printf("%%s\\n", %s);' % self._str_expr(expr))
            return
        if type_.kind == "int":
            self._line('printf("%%d\\n", %s);' % self._expr(expr))
            return
        if type_.kind == "double":
            self._line('printf("%%f\\n", %s);' % self._expr(expr))
            return
        raise QnQError(
            "внутренняя ошибка генерации: недопустимый тип вывода %s" % type_name(type_),
            getattr(expr, "file", None),
            getattr(expr, "line", None),
        )

    def _emit_listen(self, stmt) -> None:
        var = stmt.variable
        type_ = var.type
        if stmt.index is not None:
            elem_type = type_.elem
            target = "%s[%s]" % (var.c_name, self._index_value(stmt.index, var))
            if elem_type.kind == "int":
                self._line("qnq_read_int(&%s);" % target)
            elif elem_type.kind == "double":
                self._line("qnq_read_double(&%s);" % target)
            elif elem_type.kind == "str" and self._is_buffered_array(type_):
                self._line("qnq_read_input_line(%s, %d);" % (target, STR_BUFFER_SIZE))
            else:
                raise QnQError(
                    "внутренняя ошибка генерации: ввод строкового элемента массива не поддерживается",
                    getattr(stmt, "file", None),
                    getattr(stmt, "line", None),
                )
            return
        if type_.kind == "int":
            self._line("qnq_read_int(&%s);" % var.c_name)
        elif type_.kind == "double":
            self._line("qnq_read_double(&%s);" % var.c_name)
        elif type_.kind == "str":
            self._line("qnq_read_input_line(%s, sizeof %s);" % (var.c_name, var.c_name))
        else:
            raise QnQError(
                "внутренняя ошибка генерации: недопустимый тип ввода %s" % type_name(type_),
                getattr(stmt, "file", None),
                getattr(stmt, "line", None),
            )

    def _emit_return(self, stmt) -> None:
        return_type = self._return_type
        if stmt.expr is None:
            if return_type is not None and return_type.kind == "void":
                self._line("return;")
            else:
                self._line("return 0;")
            return
        if return_type is not None and return_type.kind == "str":
            ret = self._ret_buffer
            label = _c_string_literal(self._ret_label or "возвращаемое значение")
            expr = stmt.expr
            if isinstance(expr, qast.Binary) and getattr(expr, "is_concat", False):
                fmt, args = self._format_parts(expr)
                self._line(
                    "qnq_str_fmt(%s, sizeof %s, %s, %s%s);"
                    % (ret, ret, label, _c_string_literal(fmt), self._args_suffix(args))
                )
            else:
                value = self._str_expr(expr)
                self._line('qnq_str_fmt(%s, sizeof %s, %s, "%%s", %s);' % (ret, ret, label, value))
            self._line("return %s;" % ret)
            return
        value = self._expr(stmt.expr)
        self._line("return %s;" % value)

    # -- ветвление и циклы -------------------------------------------------
    def _emit_if(self, stmt) -> None:
        branches = stmt.branches
        first = branches[0]
        cond_lines, cond = self._capture(self._expr, first.cond)
        self._emit_captured(cond_lines)
        self._line("if (%s) {" % cond)
        self._level += 1
        for child in first.body:
            self._emit_stmt(child)
        self._level -= 1
        self._emit_if_rest(branches, 1)

    def _emit_if_rest(self, branches, index: int) -> None:
        """Печатает закрытие текущей ветви и остаток цепочки OrIf/Or."""
        if index >= len(branches):
            self._line("}")
            return
        branch = branches[index]
        if branch.cond is None:
            self._line("} else {")
            self._level += 1
            for child in branch.body:
                self._emit_stmt(child)
            self._level -= 1
            self._line("}")
            return
        cond_lines, cond = self._capture(self._expr, branch.cond)
        if not cond_lines:
            self._line("} else if (%s) {" % cond)
            self._level += 1
            for child in branch.body:
                self._emit_stmt(child)
            self._level -= 1
            self._emit_if_rest(branches, index + 1)
            return
        # Условие требует временных строковых буферов: вставляем их в else-блок,
        # поэтому цепочка продолжается вложенным if (поведение идентично else if).
        self._line("} else {")
        self._level += 1
        self._emit_captured(cond_lines, extra_levels=1)
        self._line("if (%s) {" % cond)
        self._level += 1
        for child in branch.body:
            self._emit_stmt(child)
        self._level -= 1
        self._emit_if_rest(branches, index + 1)
        self._level -= 1
        self._line("}")

    def _emit_loop(self, stmt) -> None:
        self._level += 1
        cond_lines, cond = self._capture(self._expr, stmt.cond)
        self._level -= 1
        if not cond_lines:
            self._line("while (%s) {" % cond)
            self._level += 1
            for child in stmt.body:
                self._emit_stmt(child)
            self._level -= 1
            self._line("}")
            return
        # Условие требует временных буферов: вычисляем его на каждой итерации.
        self._line("for (;;) {")
        self._level += 1
        self._emit_captured(cond_lines, extra_levels=1)
        self._line("if (!(%s)) {" % cond)
        self._level += 1
        self._line("break;")
        self._level -= 1
        self._line("}")
        for child in stmt.body:
            self._emit_stmt(child)
        self._level -= 1
        self._line("}")

    # -- строковые записи --------------------------------------------------
    def _assign_string(self, dest_c_name: str, expr) -> None:
        """Запись строки в буфер char[256] через qnq_str_fmt (без пересечения src/dst)."""
        if self._references_variable(expr, dest_c_name):
            tmp = self._new_tmp()
            self._emit_str_format(tmp, "sizeof %s" % tmp, dest_c_name, expr)
            self._line(
                'qnq_str_fmt(%s, sizeof %s, "%s", "%%s", %s);'
                % (dest_c_name, dest_c_name, dest_c_name, tmp)
            )
            return
        self._emit_str_format(dest_c_name, "sizeof %s" % dest_c_name, dest_c_name, expr)

    def _emit_str_format(self, dst: str, dst_size: str, label: str, expr) -> None:
        if isinstance(expr, qast.Binary) and getattr(expr, "is_concat", False):
            fmt, args = self._format_parts(expr)
        else:
            fmt = "%s"
            args = [self._str_expr(expr)]
        self._line(
            "qnq_str_fmt(%s, %s, %s, %s%s);"
            % (dst, dst_size, _c_string_literal(label), _c_string_literal(fmt), self._args_suffix(args))
        )

    def _references_variable(self, expr, c_name: str) -> bool:
        variable = getattr(expr, "variable", None)
        if variable is not None and getattr(variable, "c_name", None) == c_name:
            return True
        if isinstance(expr, qast.Binary):
            return self._references_variable(expr.left, c_name) or self._references_variable(expr.right, c_name)
        if isinstance(expr, qast.Unary):
            return self._references_variable(expr.operand, c_name)
        if isinstance(expr, qast.Index):
            return self._references_variable(expr.index, c_name)
        if isinstance(expr, qast.Call):
            return any(self._references_variable(arg, c_name) for arg in expr.args)
        return False

    # -- выражения ---------------------------------------------------------
    def _expr(self, expr) -> str:
        if isinstance(expr, qast.IntLit):
            return str(expr.value)
        if isinstance(expr, qast.DoubleLit):
            return _c_double_literal(expr.value)
        if isinstance(expr, qast.StrLit):
            return _c_string_literal(expr.value)
        if isinstance(expr, qast.Var):
            return expr.variable.c_name
        if isinstance(expr, qast.Index):
            return self._index_expr(expr)
        if isinstance(expr, qast.Len):
            return self._len_expr(expr)
        if isinstance(expr, qast.Call):
            helper = self._builtin_helper(expr)
            if helper is not None:
                return self._builtin_call(helper, expr.args)
            return self._call_expr_from(expr.function, expr.args)
        if isinstance(expr, qast.Unary):
            operand = self._expr(expr.operand)
            if expr.op == "!":
                return "(!%s)" % operand
            if expr.op == "-":
                return "(-%s)" % operand
            return "(+%s)" % operand
        if isinstance(expr, qast.Binary):
            return self._binary_expr(expr)
        raise QnQError(
            "внутренняя ошибка генерации: неизвестное выражение %r" % type(expr).__name__,
            getattr(expr, "file", None),
            getattr(expr, "line", None),
        )

    def _binary_expr(self, expr) -> str:
        op = expr.op
        type_ = expr.type
        if getattr(expr, "str_compare", False):
            left = self._str_expr(expr.left)
            right = self._str_expr(expr.right)
            return "(strcmp(%s, %s) %s 0)" % (left, right, op)
        if getattr(expr, "is_concat", False):
            return self._str_expr(expr)
        if op in _LOGIC_OPS:
            # C && и || сами гарантируют short-circuit; если правый операнд
            # требует временных буферов (конкатенация в сравнении), вставляем
            # вычисления через оператор запятая внутрь правой части.
            left = self._expr(expr.left)
            right_lines, right = self._capture(self._expr, expr.right)
            if right_lines:
                prefix = ", ".join(
                    line.strip().rstrip(";") for line in right_lines if line.strip())
                right = "(%s, %s)" % (prefix, right)
            return "(%s %s %s)" % (left, op, right)
        if op in _CMP_OPS:
            left = self._expr(expr.left)
            right = self._expr(expr.right)
            return "(%s %s %s)" % (left, op, right)
        if op in ("/", "%"):
            self._reject_literal_zero_divisor(expr)
            left = self._expr(expr.left)
            right = self._expr(expr.right)
            if op == "%":
                return "qnq_mod_int(%s, %s)" % (left, right)
            if type_.kind == "double":
                return "qnq_div_double(%s, %s)" % (left, right)
            return "qnq_div_int(%s, %s)" % (left, right)
        left = self._expr(expr.left)
        right = self._expr(expr.right)
        return "(%s %s %s)" % (left, op, right)

    @staticmethod
    def _reject_literal_zero_divisor(expr) -> None:
        right = expr.right
        if isinstance(right, qast.IntLit) and right.value == 0:
            raise QnQError("деление на ноль", getattr(expr, "file", None), getattr(expr, "line", None))
        if isinstance(right, qast.DoubleLit) and right.value == 0.0:
            raise QnQError("деление на ноль", getattr(expr, "file", None), getattr(expr, "line", None))

    def _str_expr(self, expr) -> str:
        if isinstance(expr, qast.StrLit):
            return _c_string_literal(expr.value)
        if isinstance(expr, qast.Binary) and getattr(expr, "is_concat", False):
            tmp = self._new_tmp()
            fmt, args = self._format_parts(expr)
            self._line(
                "qnq_str_fmt(%s, sizeof %s, %s, %s%s);"
                % (tmp, tmp, _c_string_literal("временная строка"),
                   _c_string_literal(fmt), self._args_suffix(args))
            )
            return tmp
        if isinstance(expr, qast.Var):
            return expr.variable.c_name
        if isinstance(expr, qast.Index):
            return self._index_expr(expr)
        if isinstance(expr, qast.Call):
            helper = self._builtin_helper(expr)
            if helper is not None:
                return self._builtin_call(helper, expr.args)
            return self._call_expr_from(expr.function, expr.args)
        if isinstance(expr, qast.Len):
            return self._len_expr(expr)
        raise QnQError(
            "внутренняя ошибка генерации: не распознано строковое выражение (%s)" % type(expr).__name__,
            getattr(expr, "file", None),
            getattr(expr, "line", None),
        )

    def _format_parts(self, expr) -> Tuple[str, List[str]]:
        """Разворачивает конкатенацию в printf-подобный формат и список аргументов."""
        fmt_parts: List[str] = []
        args: List[str] = []
        for atom in self._flatten_concat(expr):
            kind = atom.type.kind
            if kind == "str":
                fmt_parts.append("%s")
                args.append(self._str_expr(atom))
            elif kind == "int":
                fmt_parts.append("%d")
                args.append(self._expr(atom))
            elif kind == "double":
                fmt_parts.append("%f")
                args.append(self._expr(atom))
            else:
                raise QnQError(
                    "внутренняя ошибка генерации: недопустимый операнд конкатенации (%s)" % type_name(atom.type),
                    getattr(atom, "file", None),
                    getattr(atom, "line", None),
                )
        return "".join(fmt_parts), args

    def _flatten_concat(self, expr) -> List[object]:
        if isinstance(expr, qast.Binary) and getattr(expr, "is_concat", False):
            return self._flatten_concat(expr.left) + self._flatten_concat(expr.right)
        return [expr]

    @staticmethod
    def _args_suffix(args: List[str]) -> str:
        return "".join(", " + arg for arg in args)

    @staticmethod
    def _builtin_helper(node) -> Optional[str]:
        """C-хелпер для встроенного вызова или None (у встроенных function is None)."""
        if getattr(node, "function", None) is not None:
            return None
        return _BUILTIN_HELPERS.get(getattr(node, "name", ""))

    def _builtin_call(self, helper: str, args) -> str:
        if not args:
            return "%s()" % helper
        return "%s(%s)" % (helper, ", ".join(self._call_arg(arg) for arg in args))

    def _call_expr_from(self, info, args) -> str:
        name = _func_c_name(info)
        if not args:
            return "%s()" % name
        values = [self._call_arg(arg) for arg in args]
        return "%s(%s)" % (name, ", ".join(values))

    def _call_arg(self, expr) -> str:
        if expr.type.kind == "str":
            return self._str_expr(expr)
        return self._expr(expr)

    def _index_expr(self, expr) -> str:
        var = expr.variable
        return "%s[%s]" % (var.c_name, self._index_value(expr.index, var))

    def _index_value(self, index_expr, var) -> str:
        if isinstance(index_expr, qast.IntLit):
            return str(index_expr.value)
        value = self._expr(index_expr)
        size = var.array_size
        if size is None:
            size = var.type.size
        if size is not None and var.kind != "param":
            return "qnq_check_index(%s, %d)" % (value, size)
        return value

    def _len_expr(self, expr) -> str:
        var = expr.variable
        index = getattr(expr, "index", None)
        if index is not None:
            # Length; ИМЯ{индекс} — длина строки в буферном элементе text-массива.
            return "(int)strlen(%s[%s])" % (var.c_name, self._index_value(index, var))
        if var.type.kind == "array":
            size = var.array_size
            if size is None:
                size = var.type.size
            if size is None:
                raise QnQError(
                    "внутренняя ошибка генерации: размер массива %r неизвестен" % var.name,
                    getattr(expr, "file", None),
                    getattr(expr, "line", None),
                )
            return str(size)
        return "(int)strlen(%s)" % var.c_name


def generate(analysis) -> str:
    """Возвращает исходный текст C11 для проанализированной программы."""
    return _Generator(analysis).generate()

