# -*- coding: utf-8 -*-
"""Независимая приёмка QnQ 2.0: собственный набор проверок.

Все QnQ-программы пишутся в %TEMP%\\qnq_v2_verify; в проекте — только verification/.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = r"C:\VS_Projects\QnQ"
PY = sys.executable
COMPILER = os.path.join(ROOT, "qnq_compiler.py")
GCC_FLAGS = ["-std=c11", "-Wall", "-Wextra",
             "-finput-charset=UTF-8", "-fexec-charset=UTF-8"]
WORK = os.path.join(tempfile.gettempdir(), "qnq_v2_verify")
RESULTS = []
LEGACY_TYPE_RE = re.compile(r"\b(int|double|str|Array)\b")


def run_proc(args, cwd, stdin_text="", env=None, timeout=120):
    try:
        return subprocess.run(args, cwd=cwd, input=stdin_text, capture_output=True,
                              text=True, encoding="utf-8", errors="replace",
                              env=env, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        class _Timeout:
            returncode = -99
            stdout = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
            stderr = f"TIMEOUT (> {timeout}s)"
        return _Timeout()


def traceback_in(stderr):
    return "Traceback (most recent call last)" in (stderr or "")


def gcc_check(c_path):
    exe = os.path.splitext(c_path)[0] + "_gccchk.exe"
    p = run_proc(["gcc", c_path, "-o", exe, *GCC_FLAGS], cwd=os.path.dirname(c_path))
    out = ((p.stdout or "") + (p.stderr or "")).strip()
    return p.returncode, out


def add(cid, point, status, detail, evidence, suite="v2"):
    RESULTS.append({"id": cid, "point": point, "status": status,
                    "detail": detail, "evidence": evidence, "suite": suite})
    mark = "PASS" if status == "PASS" else ("INFO" if status == "INFO" else "FAIL")
    print(f"[{mark}] {cid} :: {point} :: {detail}", flush=True)
    if status != "PASS":
        print("      " + evidence.replace("\n", "\n      ")[:1200], flush=True)


def make_case_dir(cid, files, entry="main.qnq"):
    d = os.path.join(WORK, re.sub(r"[^0-9A-Za-z_.-]", "_", cid))
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    for rel, content in files.items():
        fp = os.path.join(d, rel)
        parent = os.path.dirname(fp)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(fp, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
    return d, entry


def ev(cid, files, point, stdin="", mode="ok", rc=0, stdout=None,
       stdout_contains=None, stderr_contains=None, stderr_absent=None,
       gcc_clean=True, entry="main.qnq", forbid_legacy_types=False,
       extra_args=None, env=None, suite="v2"):
    d, entry = make_case_dir(cid, files, entry)
    args = [PY, COMPILER, entry, "--run", "-q"] + (extra_args or [])
    p = run_proc(args, cwd=d, stdin_text=stdin, env=env)
    out = p.stdout or ""
    err = p.stderr or ""
    out_lines = [ln.rstrip() for ln in out.splitlines()]
    problems = []
    if traceback_in(err):
        problems.append("TRACEBACK")
    if mode == "ok" and p.returncode != rc:
        problems.append(f"rc={p.returncode}, ожидался {rc}")
    if mode == "ok":
        if stdout is not None and out_lines != stdout:
            problems.append(f"stdout={out_lines!r}, ожидался {stdout!r}")
        if stdout_contains:
            for s in stdout_contains:
                if s not in out:
                    problems.append(f"stdout не содержит {s!r}")
        if gcc_clean:
            c_path = os.path.join(d, os.path.splitext(entry)[0] + ".c")
            if not os.path.isfile(c_path):
                problems.append("не создан .c")
            else:
                grc, gout = gcc_check(c_path)
                if grc != 0 or gout:
                    problems.append(f"gcc -Wall -Wextra: rc={grc} {gout[:400]!r}")
        exe = os.path.join(d, os.path.splitext(entry)[0] + ".exe")
        if not os.path.isfile(exe):
            problems.append("exe не создан")
    elif mode == "err":
        if p.returncode != 1:
            problems.append(f"rc={p.returncode}, ожидался 1")
        if out_lines:
            problems.append(f"непустой stdout при ошибке: {out_lines!r}")
        c_path = os.path.join(d, os.path.splitext(entry)[0] + ".c")
        if os.path.isfile(c_path):
            problems.append(".c создан, хотя была ошибка QnQ")
    elif mode == "runerr":
        if p.returncode != 1:
            problems.append(f"rc={p.returncode}, ожидался 1 (ошибка выполнения)")
        exe = os.path.join(d, os.path.splitext(entry)[0] + ".exe")
        if not os.path.isfile(exe):
            problems.append("exe не создан — ошибка не рантайм")
    for s in (stderr_contains or []):
        if s not in err:
            problems.append(f"stderr не содержит {s!r}")
    for s in (stderr_absent or []):
        if s in err:
            problems.append(f"stderr содержит лишнее {s!r}")
    if forbid_legacy_types:
        m = LEGACY_TYPE_RE.search(err)
        if m:
            problems.append(f"старое имя типа {m.group(0)!r} в диагностике")
    evidence = (f"cd {d} && python qnq_compiler.py {entry} --run -q"
                f" (stdin={stdin!r})\nrc={p.returncode}\nstdout:\n{out}"
                f"\nstderr:\n{err}")
    add(cid, point, "PASS" if not problems else "FAIL",
        "; ".join(problems) if problems else "ok", evidence, suite)
    return p


def K(cid, src, point, **kw):
    return ev(cid, {"main.qnq": src}, point, **kw)


def raw_case(cid, point, data, stdout, suite="v2"):
    d, entry = make_case_dir(cid, {"main.qnq": ""})
    with open(os.path.join(d, "main.qnq"), "wb") as f:
        f.write(data)
    p = run_proc([PY, COMPILER, entry, "--run", "-q"], cwd=d)
    out_lines = [ln.rstrip() for ln in (p.stdout or "").splitlines()]
    ok = p.returncode == 0 and out_lines == stdout and not traceback_in(p.stderr)
    add(cid, point, "PASS" if ok else "FAIL",
        "ok" if ok else f"rc={p.returncode}, stdout={out_lines!r}, stderr={(p.stderr or '')[:400]!r}",
        f"rc={p.returncode}\nstdout:\n{p.stdout}\nstderr:\n{p.stderr}", suite)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def main():
    os.makedirs(WORK, exist_ok=True)

    # ================== 1. НОВЫЙ СИНТАКСИС ==================
    K("V_set_number", 'Set 5; X\nTell; X\n', "Set: number")
    K("V_set_decimal", 'Set 1.5; D\nTell; D\n', "Set: decimal", stdout=["1.500000"])
    K("V_set_text", 'Set "abc"; S\nTell; S\n', "Set: text", stdout=["abc"])
    K("V_set_expr", 'Set 2 + 3 * 4; X\nTell; X\n', "Set: выражение", stdout=["14"])
    K("V_set_array_number", 'Set T[10, 20, 30]; A\nTell; A{1}\n',
      "Set: массив number", stdout=["20"])
    K("V_set_array_decimal", 'Set T[1.5, 2.0, 0.5]; P\nTell; P{0}\nTell; P{2}\n',
      "Set: массив decimal", stdout=["1.500000", "0.500000"])
    K("V_set_array_text", 'Set T["a", "b"]; S\nTell; S{1}\n',
      "Set: массив text", stdout=["b"])
    K("V_set_array_mixed_num", 'Set T[1, 2.5]; A\nTell; A{0}\nTell; A{1}\n',
      "Set: смешанный числовой массив → decimal", stdout=["1.000000", "2.500000"])
    K("V_set_negative", 'Set -1; X\nTell; X\n', "Set: унарный минус", stdout=["-1"])
    K("V_set_5dot", 'Set 5.; X\nTell; X\n', "Set: литерал 5.", stdout=["5.000000"])
    K("V_set_dot5", 'Set .5; X\nTell; X\n', "Set: литерал .5", stdout=["0.500000"])
    K("V_set_semicolon_string", 'Set "a;b"; S\nTell; S\n',
      "Set: ; внутри строки не разделяет имя", stdout=["a;b"])
    K("V_set_multiple_semis", 'Set "x;y"; A\nSet A + ";"; B\nTell; B\n',
      "Set: имя отделяется последней ; верхнего уровня", stdout=["x;y;"])
    K("V_set_trailing_semi", 'Set 5; X;\nTell; X;\n', "Set: одна хвостовая ;", stdout=["5"])

    K("V_setto_number", 'Set 1; X\nSetTo; X = X + 1\nTell; X\n',
      "SetTo;: number", stdout=["2"])
    K("V_setto_element", 'Set T[1, 2]; A\nSetTo; A{0} = 9\nTell; A{0}\n',
      "SetTo;: элемент массива", stdout=["9"])
    K("V_setto_cmp", 'Set 0; X\nSetTo; X = 1 == 1\nTell; X\n',
      "SetTo;: = не путается с ==", stdout=["1"])
    K("V_setto_ge", 'Set 0; X\nSet 5; Y\nSetTo; X = Y >= 5\nTell; X\n',
      "SetTo;: = не путается с >=", stdout=["1"])
    K("V_setto_nospace", 'Set 0; X\nSetTo;X=5\nTell; X\n',
      "SetTo;: без пробелов", stdout=["5"])
    K("V_setto_double_from_num", 'Set 1; N\nSet 0.0; D\nSetTo; D = N\nTell; D\n',
      "SetTo;: number → decimal разрешено", stdout=["1.000000"])
    K("V_setto_int_from_dec_err", 'Set 1; N\nSetTo; N = 2.5\n',
      "SetTo;: decimal → number запрещено", mode="err",
      stderr_contains=["несовместимый тип: нельзя присвоить decimal в number"],
      forbid_legacy_types=True)

    K("V_set_run_decl", 'func Fact[n as number]; for\n    If n <= 1; do\n        Return; 1\n'
                        '    Return; n * Run; Fact[n - 1]\n'
                        'Set Run; Fact[5]; F\nTell; F\n',
      "Set Run; F[]; X — вызов в объявлении", stdout=["120"])
    K("V_set_nested_run", 'func Fact[n as number]; for\n    If n <= 1; do\n        Return; 1\n'
                          '    Return; n * Run; Fact[n - 1]\n'
                          'func Max[a as number, b as number]; for\n    If a > b; do\n        Return; a\n'
                          '    Return; b\nSet Run; Max[Run; Fact[3], 2]; X\nTell; X\n',
      "Run; вложенный в аргументы", stdout=["6"])
    K("V_run_stmt", 'func P[]; for\n    Tell; "p"\nRun; P[]\n',
      "Run;: инструкция", stdout=["p"])
    K("V_run_expr", 'func D[x as number]; for\n    Return; x * 2\nTell; Run; D[3]\n',
      "Run;: выражение", stdout=["6"])
    K("V_run_before_decl", 'Tell; Run; F[]\nfunc F[]; for\n    Return; 7\n',
      "Run;: вызов до объявления", stdout=["7"])
    K("V_run_nonvoid_as_stmt", 'func F[]; for\n    Return; 1\nRun; F[]\nTell; "ok"\n',
      "Run;: не-void как инструкция", stdout=["ok"])

    K("V_ask_number", 'Set 0; N\nAsk; N\nTell; N\n', "Ask;: number",
      stdin="42\n", stdout=["42"])
    K("V_ask_decimal", 'Set 0.0; D\nAsk; D\nTell; D\n', "Ask;: decimal",
      stdin="2.5\n", stdout=["2.500000"])
    K("V_ask_text", 'Set ""; S\nAsk; S\nTell; S\n', "Ask;: text",
      stdin="hello world\n", stdout=["hello world"])
    K("V_ask_mixed", 'Set 0; N\nSet ""; S\nAsk; N\nAsk; S\nTell; N\nTell; S\n',
      "Ask;: число, затем строка", stdin="42\nhello\n", stdout=["42", "hello"])
    K("V_ask_array_elem", 'Set T[0, 0]; A\nAsk; A{1}\nTell; A{1}\n',
      "Ask;: элемент массива", stdin="7\n", stdout=["7"])
    K("V_ask_empty_text", 'Set "x"; S\nAsk; S\nTell; Length; S\n',
      "Ask;: пустая строка допустима", stdin="\n", stdout=["0"])
    K("V_ask_text_param_err", 'func F[s as text]; for\n    Ask; s\nRun; F["x"]\n',
      "Ask;: text-параметр запрещён", mode="err",
      stderr_contains=['нельзя вводить значение в параметр "s"'],
      forbid_legacy_types=True)
    K("V_ask_text_elem_err", 'Set T["a", "b"]; A\nAsk; A{0}\n',
      "Ask;: text-элемент массива запрещён", mode="err",
      stderr_contains=["нельзя вводить строковый элемент массива"],
      forbid_legacy_types=True)
    K("V_ask_no_index_err", 'Set T[1, 2]; A\nAsk; A\n',
      "Ask;: массив без индекса запрещён", mode="err",
      stderr_contains=["Ask; для массива"], forbid_legacy_types=True)

    K("V_repeat_basic", 'Set 0; S\nSet 0; I\nRepeat I < 5; do\n'
                        '    SetTo; S = S + I\n    SetTo; I = I + 1\nTell; S\n',
      "Repeat: сумма 0..4", stdout=["10"])
    K("V_repeat_zero", 'Repeat 0; do\n    Tell; "never"\nTell; "done"\n',
      "Repeat: условие проверяется до итерации", stdout=["done"])
    K("V_repeat_count", 'Set 0; I\nRepeat I < 3; do\n    Tell; I\n    SetTo; I = I + 1\n',
      "Repeat: 3 итерации", stdout=["0", "1", "2"])

    K("V_length_decl", 'Set "abc"; S\nSet Length; S; N\nTell; N\n',
      "Length;: в объявлении", stdout=["3"])
    K("V_length_cond", 'Set "abc"; S\nIf Length; S > 2; do\n    Tell; "long"\n',
      "Length;: в условии", stdout=["long"])
    K("V_length_arg", 'Set "abcd"; S\nfunc F[n as number]; for\n    Return; n * 2\n'
                      'Tell; Run; F[Length; S]\n', "Length;: в аргументе", stdout=["8"])
    K("V_length_array", 'Set T[1, 2, 3, 4]; A\nTell; Length; A\n',
      "Length;: массива", stdout=["4"])
    K("V_length_concat", 'Set "abc"; S\nTell; "len=" + Length; S\n',
      "Length;: в конкатенации", stdout=["len=3"])
    K("V_length_utf8", 'Set "привет"; S\nTell; Length; S\n',
      "Length;: байты UTF-8", stdout=["12"])
    K("V_length_list_err", 'func F[arr as list]; for\n    Tell; Length; arr\n',
      "Length;: для list-параметра запрещён", mode="err",
      stderr_contains=["Length; для массива-параметра"], forbid_legacy_types=True)

    # ================== 2. ТИПЫ ==================
    K("V_types_annotations", 'func F[a as number, b as decimal, c as text, d as list]; for\n'
                             '    Tell; a\n    Tell; b\n    Tell; c\n    Tell; d{0}\n'
                             'Set T[1, 2]; A\nSet "s"; S\nSet 1.5; D\n'
                             'Run; F[1, 2.5, "x", A]\nTell; S\nTell; D\n',
      "типы: все 4 аннотации", stdout=["1", "2.500000", "x", "1", "s", "1.500000"])
    K("V_list_infer_number", 'func F[arr as list]; for\n    Return; arr{0}\n'
                             'Set T[1, 2]; A\nTell; Run; F[A]\n',
      "list: вывод number по вызовам", stdout=["1"])
    K("V_list_infer_text", 'func F[arr as list]; for\n    Return; arr{0}\n'
                           'Set T["a", "b"]; A\nTell; Run; F[A]\n',
      "list: вывод text по вызовам", stdout=["a"])
    K("V_list_infer_decimal", 'func F[arr as list]; for\n    Return; arr{0}\n'
                              'Set T[1.5, 2.5]; A\nTell; Run; F[A]\n',
      "list: вывод decimal по вызовам", stdout=["1.500000"])
    K("V_diag_number_array", 'Set T[1, 2]; A\nfunc F[a as number]; for\n    Return; a\n'
                             'Run; F[A]\n', "диагностика: number[2]", mode="err",
      stderr_contains=["ожидается number, получено number[2]"], forbid_legacy_types=True)
    K("V_diag_list_text", 'Set T[1, 2]; A\nSet S["x", "y", "z"]; B\n'
                          'func F[arr as list]; for\n    Return; arr{0}\n'
                          'Run; F[A]\nRun; F[B]\n',
      "диагностика: number[] и text[3]", mode="err",
      stderr_contains=["ожидается number[], получено text[3]"], forbid_legacy_types=True)
    K("V_diag_cond_text", 'Set "a"; S\nIf S; do\n    Tell; 1\n',
      "диагностика: условие text", mode="err",
      stderr_contains=["условие должно иметь тип number, получено text"],
      forbid_legacy_types=True)
    K("V_diag_cond_decimal", 'Set 1.5; D\nIf D; do\n    Tell; 1\n',
      "диагностика: условие decimal", mode="err",
      stderr_contains=["условие должно иметь тип number, получено decimal"],
      forbid_legacy_types=True)
    K("V_diag_return_conflict", 'func F[a as number]; for\n    If a > 0; do\n        Return; 1\n'
                                '    Return; "s"\n', "диагностика: конфликт возврата",
      mode="err", stderr_contains=["конфликт типов возврата функции", "number, text"],
      forbid_legacy_types=True)
    K("V_diag_param_conflict", 'func F[a]; for\n    Return; a\nRun; F[1]\nRun; F["s"]\n',
      "диагностика: конфликт параметров", mode="err",
      stderr_contains=["конфликт типов параметров", "number, text"],
      forbid_legacy_types=True)
    K("V_diag_compare_mixed", 'Set "a"; S\nIf S == 1; do\n    Tell; 1\n',
      "диагностика: сравнение text с number", mode="err",
      stderr_contains=["нельзя сравнивать text с number"], forbid_legacy_types=True)
    K("V_diag_index_decimal", 'Set T[1, 2]; A\nSet 1.5; I\nTell; A{I}\n',
      "диагностика: индекс decimal", mode="err",
      stderr_contains=["индекс массива должен быть number, получено decimal"],
      forbid_legacy_types=True)
    K("V_diag_len_number", 'Set 5; X\nTell; Length; X\n',
      "диагностика: Length; от number", mode="err",
      stderr_contains=['"X" имеет тип number'], forbid_legacy_types=True)
    K("V_diag_mixed_array", 'Set T[1, "a"]; A\n', "диагностика: смешанный массив",
      mode="err", stderr_contains=["элементы массива разных типов"])
    K("V_diag_setto_param", 'func F[s as text]; for\n    SetTo; s = "y"\nRun; F["x"]\n',
      "диагностика: SetTo; в text-параметр", mode="err",
      stderr_contains=['нельзя изменять параметр "s"'], forbid_legacy_types=True)
    K("V_diag_void", 'func V[]; for\n    Return;\nSet Run; V[]; X\n',
      "диагностика: void в выражении", mode="err",
      stderr_contains=["возвращает void и не может использоваться в выражении"],
      forbid_legacy_types=True)
    K("V_diag_unknown_var", 'Tell; Undeclared\n', "диагностика: неизвестная переменная",
      mode="err", stderr_contains=['переменная "Undeclared" не объявлена'])
    K("V_diag_dup", 'Set 1; X\nSet 2; X\n', "диагностика: повторное Set", mode="err",
      stderr_contains=['"X" уже объявлена'])
    K("V_diag_reserved_c", 'Set 5; printf\n', "диагностика: зарезервированное C-имя",
      mode="err", stderr_contains=["зарезервированное имя"])

    # B1 (исправлен): инвариантность типа элемента `as list`
    SUM_N = ('func Sum[arr as list, n as number]; for\n'
             '    Set 0; Total\n    Set 0; I\n'
             '    Repeat I < n; do\n        SetTo; Total = Total + arr{I}\n        SetTo; I = I + 1\n'
             '    Return; Total\n')
    AVG_D = ('func Avg[arr as list, n as number]; for\n'
             '    Set 0.0; Total\n    Set 0; I\n'
             '    Repeat I < n; do\n        SetTo; Total = Total + arr{I}\n        SetTo; I = I + 1\n'
             '    Return; Total / n\n')
    MAXOF_N = ('func MaxOf[arr as list, n as number]; for\n'
               '    Set arr{0}; Best\n    Set 1; I\n'
               '    Repeat I < n; do\n'
               '        If arr{I} > Best; do\n            SetTo; Best = arr{I}\n'
               '        SetTo; I = I + 1\n'
               '    Return; Best\n')
    MIXED_LIST = ('func F[arr as list]; for\n    Return; arr{0}\n'
                  'Set T[1, 2]; A\nSet U[1.5]; B\n'
                  'Tell; Run; F[A]\nTell; Run; F[B]\n')
    ev("V_list_mixed_numeric", {"main.qnq": MIXED_LIST},
       "B1: number[] + decimal[] → QnQ-ошибка, без gcc", mode="err",
       stderr_contains=["несовместимый тип аргумента", "ожидается number[]",
                        "получено decimal["],
       stderr_absent=["main.c:"], forbid_legacy_types=True)
    ev("V_list_mixed_reverse", {"main.qnq":
        'func F[arr as list]; for\n    Return; arr{0}\n'
        'Set U[1.5]; B\nSet T[1, 2]; A\nTell; Run; F[B]\nTell; Run; F[A]\n'},
       "B1: обратный порядок вызовов — тоже QnQ-ошибка", mode="err",
       stderr_contains=["несовместимый тип аргумента", "ожидается number[]"],
       stderr_absent=["main.c:"], forbid_legacy_types=True)
    K("V_list_number_only", SUM_N + 'Set T[1, 2, 3]; A\nTell; Run; Sum[A, Length; A]\n',
      "B1: list только number[] работает", stdout=["6"])
    K("V_list_decimal_only", AVG_D + 'Set U[1.5, 2.5]; B\nTell; Run; Avg[B, Length; B]\n',
      "B1: list только decimal[] работает", stdout=["2.000000"])
    K("V_list_number_avg", AVG_D + 'Set T[1, 2]; A\nTell; Run; Avg[A, Length; A]\n',
      "B1: number[] в decimal-арифметике", stdout=["1.500000"])
    K("V_list_maxof_number", MAXOF_N + 'Set T[3, 9, 4]; A\nTell; Run; MaxOf[A, Length; A]\n',
      "B1: MaxOf на number[]", stdout=["9"])
    K("V_list_nested_ok", SUM_N + 'func Wrap[arr as list, n as number]; for\n'
                                  '    Return; Run; Sum[arr, n]\n'
                                  'Set T[1, 2, 3]; A\nTell; Run; Wrap[A, Length; A]\n',
      "B1: вложенные вызовы list-параметров", stdout=["6"])
    ev("V_list_nested_mixed", {"main.qnq":
        SUM_N + 'func Wrap[arr as list, n as number]; for\n'
                '    Return; Run; Sum[arr, n]\n'
                'Set T[1, 2]; A\nSet U[1.5]; B\n'
                'Tell; Run; Wrap[A, Length; A]\nTell; Run; Wrap[B, Length; B]\n'},
       "B1: смешение через вложенный вызов — QnQ-ошибка", mode="err",
       stderr_contains=["несовместимый тип аргумента"], stderr_absent=["main.c:"],
       forbid_legacy_types=True)
    K("V_list_stdlib", 'Connect; "stdlib.qnq"\n' + SUM_N +
      'Set T[4, 5, 6]; A\nTell; Run; Sum[A, Length; A]\n'
      'Tell; Run; Max[Run; Sum[A, Length; A], 10]\nTell; Run; Fact[4]\n',
      "B1: stdlib рядом с list-параметром", stdout=["15", "15", "24"])

    # ================== 3. СТАРЫЙ СИНТАКСИС: ОТКАЗ С ПОДСКАЗКАМИ ==================
    OLD = [
        ("V_old_local", 'Local 5 for Script; X\n',
         'устаревший синтаксис QnQ 1.x: объявление теперь "Set <выражение>; ИМЯ"'),
        ("V_old_local_array", 'Local T[1, 2] for Script; A\n',
         'устаревший синтаксис QnQ 1.x: объявление теперь "Set <выражение>; ИМЯ"'),
        ("V_old_set_semi", 'Set; X = 5\n',
         'устаревший синтаксис QnQ 1.x: присваивание теперь "SetTo; ИМЯ = значение"'),
        ("V_old_set_elem", 'Set; A{0} = 1\n',
         'устаревший синтаксис QnQ 1.x: присваивание теперь "SetTo; ИМЯ = значение"'),
        ("V_old_listen", 'Listen; X\n',
         'устаревший синтаксис QnQ 1.x: ввод теперь "Ask; ИМЯ"'),
        ("V_old_loop", 'Loop 1; do\n    Tell; 1\n',
         'устаревший синтаксис QnQ 1.x: цикл теперь "Repeat <условие>; do"'),
        ("V_old_len", 'Len; S\n',
         'устаревший синтаксис QnQ 1.x: длина теперь "Length; ИМЯ"'),
        ("V_old_include", 'Include; "stdlib.qnq"\n',
         'устаревший синтаксис QnQ 1.x: подключение теперь "Connect; \\"файл.qnq\\""'),
        ("V_old_run_colon", 'Run: Nope[]\n',
         'устаревший синтаксис QnQ 1.x: вызов теперь "Run; ИМЯ[...]"'),
        ("V_old_as_int", 'func F[a as int]; for\n    Return; a\n',
         'устаревший тип вместо number/decimal/text/list: "as int" → "as number"'),
        ("V_old_as_double", 'func F[a as double]; for\n    Return; a\n',
         'устаревший тип вместо number/decimal/text/list: "as double" → "as decimal"'),
        ("V_old_as_str", 'func F[a as str]; for\n    Return; a\n',
         'устаревший тип вместо number/decimal/text/list: "as str" → "as text"'),
        ("V_old_as_array", 'func F[a as Array]; for\n    Return; a{0}\n',
         'устаревший тип вместо number/decimal/text/list: "as Array" → "as list"'),
    ]
    for cid, src, hint in OLD:
        K(cid, src, "отказ 1.x с подсказкой", mode="err", stderr_contains=[hint])
    K("V_old_run_in_expr", 'Tell; Run: Max[1, 2]\n', "отказ 1.x: Run: в выражении",
      mode="err", stderr_contains=['вызов теперь "Run; ИМЯ[...]"'])
    K("V_old_len_in_expr", 'Set "abc"; S\nTell; Len; S\n', "отказ 1.x: Len; в выражении",
      mode="err", stderr_contains=['длина теперь "Length; ИМЯ"'])
    K("V_old_line3", '# comment\n\nSet; X = 5\n', "отказ 1.x: номер строки 3",
      mode="err", stderr_contains=["main.qnq:3:", "присваивание теперь"])
    K("V_old_indented", 'If 1; do\n    Loop 1; do\n        Tell; 1\n',
      "отказ 1.x: внутри блока, колонка 5", mode="err",
      stderr_contains=["main.qnq:2:", "цикл теперь", "(колонка 5)"])
    K("V_old_as_line3", 'func F[a as number]; for\n    Return; a\nfunc G[b as int]; for\n    Return; b\n',
      "отказ 1.x: as int в строке 3", mode="err",
      stderr_contains=["main.qnq:3:", "устаревший тип"])
    K("V_old_second_segment", 'Tell; 1 \\ Local 5 for Script; X\n',
      "отказ 1.x: во втором сегменте, колонка 11", mode="err",
      stderr_contains=["main.qnq:1:", "объявление теперь", "(колонка 11)"])

    # ================== 4. `\`-РАЗДЕЛИТЕЛЬ ==================
    K("V_bsl_multi", 'Set 5; X \\ Tell; X \\ SetTo; X = X + 1 \\ Tell; X\n',
      "\\: несколько инструкций", stdout=["5", "6"])
    K("V_bsl_if", 'Set 1; X\nIf X > 0; do\n    Tell; "a" \\ Tell; "b" \\ Set 5; Y \\ Tell; Y\n',
      "\\: внутри If-блока", stdout=["a", "b", "5"])
    K("V_bsl_repeat", 'Set 0; I\nRepeat I < 2; do\n    Tell; I \\ SetTo; I = I + 1\n',
      "\\: внутри Repeat-блока", stdout=["0", "1"])
    K("V_bsl_run", 'func F[a as number]; for\n    Return; a + 1\n'
                   'Set "abc"; S\nSet Length; S; N \\ Tell; N \\ Tell; Run; F[1]\n',
      "\\: с Run; и Length;", stdout=["3", "2"])
    K("V_bsl_hang", 'Tell; 1 \\\nTell; 2\n', "\\: висящий в конце строки", stdout=["1", "2"])
    K("V_bsl_hang_spaces", 'Tell; 1 \\   \nTell; 2\n', "\\: висящий с пробелами",
      stdout=["1", "2"])
    K("V_bsl_double", 'Tell; 1 \\\\ Tell; 2\n', "\\: два подряд (пустой сегмент)",
      stdout=["1", "2"])
    K("V_bsl_leading", '\\ Tell; 1\n', "\\: ведущий разделитель", stdout=["1"])
    K("V_bsl_only", '\\\\\\\\\nTell; 1\n', "\\: строка только из разделителей", stdout=["1"])
    K("V_bsl_trailing_semi", 'Set 5; X; \\ Tell; X;\n', "\\: ; в каждом сегменте",
      stdout=["5"])
    K("V_bsl_tab_indent", 'If 1; do\n\tTell; "a" \\ Tell; "b"\n',
      "\\: таб-отступ общий для сегментов", stdout=["a", "b"])
    K("V_bsl_comment_after", 'Set 5; X \\ Tell; X # хвост\nTell; 9\n',
      "\\: # после сегмента — до конца строки", stdout=["5", "9"])
    K("V_bsl_comment_kills", 'Tell; 1 \\ # comment \\ Tell; 2\nTell; 3\n',
      "\\: # убивает остаток физической строки", stdout=["1", "3"])
    K("V_bsl_hash_before", 'Tell; 1 # tail \\ Tell; 2\n', "\\: # до разделителя",
      stdout=["1"])
    K("V_bsl_string_bslash", 'Tell; "a\\\\b" \\ Tell; "c"\n',
      "\\: \\\\ в литерале — не разделитель", stdout=[r"a\b", "c"])
    K("V_bsl_string_bslash_only", 'Tell; "a\\\\b"\n', "\\: \\\\ в литерале",
      stdout=[r"a\b"])
    K("V_bsl_string_space_literal", 'Tell; "a # b"\n', "\\: # внутри литерала",
      stdout=["a # b"])
    K("V_bsl_err_second", 'Tell; 1 \\ Set 5\n', "\\: ошибка 2-го сегмента — колонка 11",
      mode="err", stderr_contains=["main.qnq:1:", "(колонка 11)"])
    K("V_bsl_err_third", 'Tell; 1 \\ Tell; 2 \\ Set 5\n',
      "\\: ошибка 3-го сегмента — колонка 21", mode="err",
      stderr_contains=["main.qnq:1:", "(колонка 21)"])
    K("V_bsl_err_block", 'If 1; do\n    Tell; 1 \\ Set 5\n',
      "\\: ошибка в блоке — физическая строка 2", mode="err",
      stderr_contains=["main.qnq:2:", "(колонка 15)"])
    K("V_bsl_err_analysis", 'If 1; do\n    Tell; 1 \\ Tell; Undeclared\n',
      "\\: ошибка анализа во 2-м сегменте", mode="err",
      stderr_contains=["main.qnq:2:", 'переменная "Undeclared" не объявлена'])
    # B2 (исправлен): Connect; в `\`-строке — понятная ошибка + документировано
    K("V_bsl_connect_segment",
      'Tell; 1 \\ Connect; "stdlib.qnq"\nTell; Run; Fact[5]\n',
      "B2: Connect; в сегменте — понятная ошибка", mode="err",
      stderr_contains=["Connect;", "отдельной строкой", "разделителем"])
    K("V_bsl_connect_leading",
      'Connect; "stdlib.qnq" \\ Tell; Run; Fact[5]\n',
      "B2: Connect; + \\ в начале строки — понятная ошибка", mode="err",
      stderr_contains=["Connect;", "отдельной строкой", "(колонка 1)"])
    K("V_connect_normal_ok", 'Connect; "stdlib.qnq"\nTell; Run; Fact[5]\n',
      "B2: обычный Connect; отдельной строкой работает", stdout=["120"])
    # не-UTF-8 исходник: понятная ошибка, не traceback
    d, entry = make_case_dir("V_non_utf8", {"main.qnq": ""})
    with open(os.path.join(d, "main.qnq"), "wb") as f:
        f.write(b'Tell; "\xff\xfe\xff"\n')
    p = run_proc([PY, COMPILER, entry, "--run", "-q"], cwd=d)
    ok = (p.returncode == 1 and not traceback_in(p.stderr)
          and ("UTF-8" in (p.stderr or "") or "декод" in (p.stderr or "")))
    add("V_non_utf8", "устойчивость: не-UTF-8 исходник", "PASS" if ok else "FAIL",
        "ok" if ok else f"rc={p.returncode}, err={(p.stderr or '')[:400]!r}",
        f"rc={p.returncode}\nstdout={p.stdout!r}\nstderr={p.stderr}")

    # CRLF-исходник с `\`-разделителем
    d, entry = make_case_dir("V_bsl_crlf", {"main.qnq": ""})
    with open(os.path.join(d, "main.qnq"), "wb") as f:
        f.write('Set 5; X \\ Tell; X\r\n'.encode("utf-8"))
    p = run_proc([PY, COMPILER, entry, "--run", "-q"], cwd=d)
    out_lines = [ln.rstrip() for ln in (p.stdout or "").splitlines()]
    ok = p.returncode == 0 and out_lines == ["5"] and not traceback_in(p.stderr)
    add("V_bsl_crlf", "устойчивость: CRLF + \\", "PASS" if ok else "FAIL",
        "ok" if ok else f"rc={p.returncode}, out={out_lines!r}, err={(p.stderr or '')[:300]!r}",
        f"rc={p.returncode}\nstdout={p.stdout!r}\nstderr={p.stderr}")

    # ================== 5. ЧИСЛА ==================
    K("V_numbers_all", 'Tell; .5\nTell; 5.\nTell; 0.5\nTell; 5.0\nTell; 123\n',
      "числа: .5/5./0.5/5.0/123",
      stdout=["0.500000", "5.000000", "0.500000", "5.000000", "123"])

    # ================== 6. РЕЗЕРВИРОВАННЫЕ ИМЕНА ==================
    KWS = ["Set", "SetTo", "Tell", "Ask", "func", "Return", "Run", "Repeat", "If",
           "OrIf", "Or", "Length", "Connect", "as", "number", "decimal", "text",
           "list", "for", "do"]
    for kw in KWS:
        K(f"V_reserved_var_{kw}", f'Set 5; {kw}\n', f"резерв QnQ-имени {kw}",
          mode="err", stderr_contains=["зарезервированное имя"])
    for kw in ["Set", "Run", "Length", "Connect", "Repeat", "Ask", "Tell", "func"]:
        K(f"V_reserved_func_{kw}", f'func {kw}[]; for\n    Return; 1\n',
          f"резерв имени функции {kw}", mode="err",
          stderr_contains=["зарезервированное имя"])

    # ================== 7. WARNING / `-q` ==================
    K("V_warn_unannotated", 'func F[a]; for\n    Return; a\nTell; 1\n',
      "предупреждение о неаннотированном параметре", stdout=["1"],
      stderr_contains=["предупреждение", "принят тип number"],
      stderr_absent=["принят тип int"])
    K("V_truncation_warn", 'Set "' + "a" * 300 + '"; S\nTell; Length; S\n',
      "предупреждение об обрезке строки", stdout=["255"],
      stderr_contains=["обрезана до 255"])
    K("V_quiet_ok", 'Tell; "ok"\n', "-q: тихий успешный запуск", stdout=["ok"],
      gcc_clean=True)
    if True:
        # отдельная проверка пустоты stderr для -q
        d, entry = make_case_dir("V_quiet_stderr", {"main.qnq": 'Tell; "ok"\n'})
        p = run_proc([PY, COMPILER, "main.qnq", "--run", "-q"], cwd=d)
        ok = p.returncode == 0 and (p.stderr or "").strip() == "" and "ok" in (p.stdout or "")
        add("V_quiet_stderr", "-q: stderr пуст", "PASS" if ok else "FAIL",
            "ok" if ok else f"rc={p.returncode}, stderr={(p.stderr or '')[:300]!r}",
            f"rc={p.returncode}\nstdout={p.stdout!r}\nstderr={p.stderr!r}")

    # ================== 8. РАНТАЙМ ==================
    K("V_div_zero_const", 'Set 10 / 0; X\nTell; X\n', "деление на 0 (литерал)",
      mode="err", stderr_contains=["деление на ноль"])
    K("V_div_zero_rt", 'Set 10; A\nSet 0; Z\nTell; A / Z\n', "деление на 0 (рантайм)",
      mode="runerr", stderr_contains=["деление на ноль"])
    K("V_oob_const", 'Set T[1, 2, 3]; A\nTell; A{10}\n', "OOB const",
      mode="err", stderr_contains=["за границами массива"], forbid_legacy_types=True)
    K("V_oob_dyn", 'Set T[1, 2, 3]; A\nSet 5; I\nTell; A{I}\n', "OOB динамический",
      mode="runerr", stderr_contains=["за границами массива"])
    K("V_ask_bad_int", 'Set 0; N\nAsk; N\n', "рантайм: некорректный int",
      mode="runerr", stdin="abc\n", stderr_contains=["некорректный ввод"])
    K("V_ask_eof", 'Set 0; N\nAsk; N\n', "рантайм: EOF", mode="runerr",
      stdin="", stderr_contains=["конец ввода"])
    K("V_ask_long_line", 'Set "x"; S\nSet "x"; T\nAsk; S\nAsk; T\n'
                         'Tell; Length; S\nTell; T\n',
      "рантайм: длинная строка обрезается и не ломает ввод",
      stdin="y" * 300 + "\nok\n", stdout=["255", "ok"],
      stderr_contains=["строка ввода обрезана"])

    # ================== 9. СЕМАНТИКА (регрессии 1.1 на новом синтаксисе) ==================
    K("V_sem_scope_leak", 'Set 1; X\nIf X == 1; do\n    Set 5; Inner\nTell; Inner\n',
      "области: утечка из блока", mode="err",
      stderr_contains=['переменная "Inner" не объявлена'])
    K("V_sem_shadow", 'Set 1; X\nIf X == 1; do\n    Set 2; X\n    Tell; X\nTell; X\n',
      "области: затенение", stdout=["2", "1"])
    K("V_sem_func_recursion", 'func F[n as number]; for\n    If n <= 1; do\n        Return; 1\n'
                              '    Return; n * Run; F[n - 1]\nTell; Run; F[5]\n',
      "функции: рекурсия", stdout=["120"])
    K("V_sem_missing_return", 'func F[a as number]; for\n    If a > 0; do\n        Return; 1\n',
      "функции: не все пути Return", mode="err",
      stderr_contains=["должна возвращать значение"])
    K("V_sem_wrong_argc", 'func F[a as number]; for\n    Return; a\nRun; F[1, 2]\n',
      "функции: неверное число аргументов", mode="err",
      stderr_contains=["ожидает 1 аргумент"])
    K("V_sem_unknown_func", 'Run; Nope[]\n', "функции: неизвестная функция",
      mode="err", stderr_contains=['функция "Nope" не объявлена'])
    K("V_sem_global_order", 'Tell; "start"\nSet 0; I\nAsk; I\nSet I * 2; Twice\nTell; Twice\n',
      "глобалы: порядок инициализации (D2)", stdin="42\n", stdout=["start", "84"])
    K("V_sem_string_cmp", 'Set "abc"; A\nSet "abb"; B\nIf A > B; do\n    Tell; "gt"\n'
                          'Or; do\n    Tell; "le"\n', "строки: сравнение >", stdout=["gt"])
    K("V_sem_cyrillic", 'Set "привет"; S\nTell; S\nSet "Привет, " + "мир!"; T\nTell; T\n',
      "строки: кириллица", stdout=["привет", "Привет, мир!"])
    K("V_sem_escape", 'Tell; "x\\ny"\nTell; "say \\"hi\\""\n'
                      'Set "a\\nb"; S\nTell; S\nSet "c:\\\\d"; T\nTell; T\n',
      "строки: escape", stdout=["x", "y", 'say "hi"', "a", "b", r"c:\d"])
    K("V_sem_concat_numbers", 'Set 5; N\nTell; "N=" + N\nTell; "D=" + 1.5\n',
      "строки: конкатенация с числами", stdout=["N=5", "D=1.500000"])
    K("V_sem_setto_self_concat", 'Set "ab"; S\nSetTo; S = S + "cd"\nTell; S\n'
                                 'SetTo; S = S + S\nTell; S\n',
      "строки: самоконкатенация буфера", stdout=["abcd", "abcdabcd"])
    K("V_sem_glob_array_expr", 'Set 2; N\nSet T[N, N + 1, 3 * 2]; A\n'
                               'Tell; A{0}\nTell; A{1}\nTell; A{2}\n',
      "глобальный массив с выражениями (D20)", stdout=["2", "3", "6"])
    K("V_sem_string_compare_ops", 'Set "b"; A\nSet "a"; B\nIf A >= B; do\n    Tell; "ge"\n'
                                  'If A != B; do\n    Tell; "ne"\n', "строки: >= и !=",
      stdout=["ge", "ne"])
    K("V_sem_precedence", 'Tell; 2 + 3 * 4\nTell; (2 + 3) * 4\nTell; 7 / 2\nTell; 7 % 3\n',
      "выражения: приоритет и деление", stdout=["14", "20", "3", "1"])

    # ================== 10. УСТОЙЧИВОСТЬ ==================
    K("V_empty_file", '', "устойчивость: пустой файл", stdout=[])
    K("V_comments_only", '# только комментарии\n\n# ещё\n', "устойчивость: только комментарии")
    K("V_unclosed_if", 'If 1; do\n    Tell; 1\n', "устойчивость: незакрытый If в EOF",
      stdout=["1"])
    K("V_broken_quote", 'Tell; "abc\n', "устойчивость: битая кавычка", mode="err",
      stderr_contains=["незакрытая строка"])
    K("V_unknown_keyword", 'Foobar; 1\n', "устойчивость: неизвестная инструкция",
      mode="err", stderr_contains=['неизвестная инструкция "Foobar"'])
    K("V_bad_escape", 'Tell; "a\\q"\n', "устойчивость: неизвестный escape", mode="err",
      stderr_contains=["неизвестная escape-последовательность"])
    ev("V_connect_escape2", {"sub/main.qnq": 'Connect; "../outside.qnq"\n',
                             "outside.qnq": 'Tell; 1\n'},
       "устойчивость: Connect; ../ из подкаталога", entry="sub/main.qnq", mode="err",
       stderr_contains=["пределы"])
    K("V_connect_abs", 'Connect; "C:\\Windows\\win.ini"\n',
      "устойчивость: Connect; абсолютный путь", mode="err",
      stderr_contains=["абсолютным путём"])
    K("V_connect_missing", 'Connect; "nope.qnq"\n', "Connect;: файл не найден",
      mode="err", stderr_contains=["не найден"])
    ev("V_connect_cycle", {"main.qnq": 'Connect; "cycle_a.qnq"\n',
                           "cycle_a.qnq": 'Connect; "cycle_b.qnq"\n',
                           "cycle_b.qnq": 'Connect; "cycle_a.qnq"\n'},
       "Connect;: цикл", mode="err", stderr_contains=["циклический"])
    ev("V_connect_twice", {
        "main.qnq": 'Connect; "lib.qnq"\nConnect; "lib.qnq"\nTell; Run; L[]\n',
        "lib.qnq": 'func L[]; for\n    Return; 3\n',
    }, "Connect;: include-once", stdout=["3"])
    ev("V_connect_diamond", {
        "main.qnq": 'Connect; "lib/a.qnq"\nConnect; "lib/b.qnq"\nTell; Run; A[]\nTell; Run; B[]\n',
        "lib/common.qnq": 'func Common[]; for\n    Return; 21\n',
        "lib/a.qnq": 'Connect; "common.qnq"\n\nfunc A[]; for\n    Return; Run; Common[] + 1\n',
        "lib/b.qnq": 'Connect; "common.qnq"\n\nfunc B[]; for\n    Return; Run; Common[] + 2\n',
    }, "Connect;: диамант", stdout=["22", "23"])
    ev("V_connect_line_numbers", {
        "main.qnq": 'Connect; "lib_bad.qnq"\nTell; "после"\n',
        "lib_bad.qnq": '# строка 1\n# строка 2\nTell; Undeclared\n',
    }, "Connect;: номера строк после включения", mode="err",
        stderr_contains=["lib_bad.qnq:3"])
    ev("V_connect_nested2", {
        "main.qnq": 'Connect; "sub/a.qnq"\nTell; 1\n',
        "sub/a.qnq": 'Connect; "b.qnq"\n',
        "sub/b.qnq": 'Tell; 2\n',
    }, "Connect;: относительный путь из подкаталога", stdout=["2", "1"])

    for depth in (200, 1500):
        lines = [("    " * i) + "If 1; do" for i in range(depth)]
        lines.append(("    " * depth) + "Tell; 1")
        d, entry = make_case_dir(f"V_nest_{depth}",
                                 {"main.qnq": "\n".join(lines) + "\n"})
        p = run_proc([PY, COMPILER, entry, "--run", "-q"], cwd=d)
        no_tb = not traceback_in(p.stderr)
        good = no_tb and p.returncode == 0
        acceptable = no_tb and p.returncode == 1 and "слишком сложный" in (p.stderr or "")
        add(f"V_nest_{depth}", "устойчивость: глубокая вложенность",
            "PASS" if (good or acceptable) else "FAIL",
            "ok" if good else ("понятная ошибка RecursionError" if acceptable
                               else f"rc={p.returncode}, err={(p.stderr or '')[:300]!r}"),
            f"depth={depth}\nrc={p.returncode}\nstderr={(p.stderr or '')[:800]}")
    expr = " + ".join(["1"] * 3000)
    d, entry = make_case_dir("V_long_expr", {"main.qnq": f"Set {expr}; S\nTell; S\n"})
    p = run_proc([PY, COMPILER, entry, "--run", "-q"], cwd=d)
    no_tb = not traceback_in(p.stderr)
    acceptable = no_tb and ((p.returncode == 0 and (p.stdout or "").strip() == "3000")
                            or (p.returncode == 1 and "слишком сложный" in (p.stderr or "")))
    add("V_long_expr", "устойчивость: длинное выражение",
        "PASS" if acceptable else "FAIL",
        "ok" if acceptable else f"rc={p.returncode}, err={(p.stderr or '')[:300]!r}",
        f"rc={p.returncode}\nstdout={(p.stdout or '')[:200]!r}\nstderr={(p.stderr or '')[:800]}")

    # ================== 11. CLI ==================
    d, _ = make_case_dir("V_cli", {"main.qnq": 'Tell; 1\n'})
    p = run_proc([PY, COMPILER, "--version"], cwd=d)
    ok = p.returncode == 0 and p.stdout.strip() == "QnQ 2.0" and not p.stderr.strip()
    add("V_cli_version", "CLI --version → QnQ 2.0", "PASS" if ok else "FAIL",
        "ok" if ok else f"rc={p.returncode}, out={p.stdout!r}, err={p.stderr!r}",
        f"rc={p.returncode}\nstdout={p.stdout!r}\nstderr={p.stderr!r}")
    p = run_proc([PY, COMPILER], cwd=d)
    ok = p.returncode == 1 and "не указан исходный файл" in (p.stderr or "") and not traceback_in(p.stderr)
    add("V_cli_noargs", "CLI без аргументов", "PASS" if ok else "FAIL",
        "ok" if ok else f"rc={p.returncode}, err={(p.stderr or '')[:200]!r}",
        f"rc={p.returncode}\n{p.stderr}")
    p = run_proc([PY, COMPILER, "nope.qnq"], cwd=d)
    ok = p.returncode == 1 and "не найден" in (p.stderr or "") and not traceback_in(p.stderr)
    add("V_cli_missing", "CLI: несуществующий файл", "PASS" if ok else "FAIL",
        "ok" if ok else f"rc={p.returncode}, err={(p.stderr or '')[:200]!r}",
        f"rc={p.returncode}\n{p.stderr}")
    p = run_proc([PY, COMPILER, "main.qnq", "-q"], cwd=d)
    ok = (p.returncode == 0 and (p.stdout or "").strip() == ""
          and os.path.isfile(os.path.join(d, "main.c")))
    add("V_cli_q", "CLI -q: без вывода C", "PASS" if ok else "FAIL",
        "ok" if ok else f"rc={p.returncode}, stdout={(p.stdout or '')[:200]!r}",
        f"rc={p.returncode}\nstdout={(p.stdout or '')[:300]!r}\nstderr={(p.stderr or '')[:300]}")
    d2, _ = make_case_dir("V_cli_o", {"main.qnq": 'Tell; 2\n'})
    out_c = os.path.join(d2, "custom_out.c")
    p = run_proc([PY, COMPILER, "main.qnq", "-q", "-o", out_c], cwd=d2)
    ok = p.returncode == 0 and os.path.isfile(out_c) and not os.path.isfile(os.path.join(d2, "main.c"))
    add("V_cli_o", "CLI -o", "PASS" if ok else "FAIL",
        "ok" if ok else f"rc={p.returncode}, c={os.path.isfile(out_c)}",
        f"rc={p.returncode}\nstderr={(p.stderr or '')[:300]}")
    d3, _ = make_case_dir("V_cli_compile", {"main.qnq": 'Tell; "ok"\n'})
    p = run_proc([PY, COMPILER, "main.qnq", "-q", "--compile"], cwd=d3)
    ok = (p.returncode == 0 and os.path.isfile(os.path.join(d3, "main.exe"))
          and os.path.isfile(os.path.join(d3, "main.c")))
    add("V_cli_compile", "CLI --compile", "PASS" if ok else "FAIL",
        "ok" if ok else f"rc={p.returncode}, err={(p.stderr or '')[:300]!r}",
        f"rc={p.returncode}\nstderr={(p.stderr or '')[:500]}")
    d4, _ = make_case_dir("V_cli_exit", {"main.qnq": 'Tell; "before"\nReturn; 7\n'})
    p = run_proc([PY, COMPILER, "main.qnq", "--run", "-q"], cwd=d4)
    ok = p.returncode == 7 and "before" in (p.stdout or "")
    add("V_cli_exit", "CLI --run возвращает код программы", "PASS" if ok else "FAIL",
        "ok" if ok else f"rc={p.returncode}, out={(p.stdout or '')[:100]!r}",
        f"rc={p.returncode}\nstdout={p.stdout!r}\nstderr={(p.stderr or '')[:200]}")

    # ================== 12. CALCULATOR / EXAMPLES / STDLIB ==================
    for i, rel in enumerate(["examples/hello.qnq", "examples/arrays.qnq",
                             "examples/strings.qnq", "examples/stdlib_demo.qnq",
                             "examples/calculator.qnq", "calculator.qnq"]):
        c_out = os.path.join(WORK, f"ex_{i}.c")
        p = run_proc([PY, COMPILER, rel, "-q", "-o", c_out], cwd=ROOT)
        ok = p.returncode == 0 and os.path.isfile(c_out) and not traceback_in(p.stderr)
        gout = ""
        if ok:
            grc, gout = gcc_check(c_out)
            ok = grc == 0 and not gout
        add(f"V_build_{os.path.basename(rel)}", f"сборка {rel}", "PASS" if ok else "FAIL",
            "ok" if ok else f"rc={p.returncode}, gcc={gout[:300]!r}",
            f"python qnq_compiler.py {rel} -q -o {c_out}\nrc={p.returncode}\n"
            f"gcc out={gout[:800]}\nstderr={(p.stderr or '')[:500]}")
    run_specs = [
        ("examples/hello.qnq", "", ["Привет, мир!"]),
        ("examples/arrays.qnq", "", ["Сумма элементов: 240"]),
        ("examples/strings.qnq", "", ["Сравнение ==: строки совпадают"]),
        ("examples/stdlib_demo.qnq", "", ["Max[3, 7] = 7", "Fact[5] = 120",
                                          "MaxD[2.5, 1.5] = 2.500000"]),
        ("examples/calculator.qnq", "7\n3\n3\n", ["21"]),
        ("calculator.qnq", "7\n3\n1\n", ["10"]),
    ]
    for i, (rel, stdin_text, must) in enumerate(run_specs):
        c_out = os.path.join(WORK, f"exrun_{i}.c")
        p = run_proc([PY, COMPILER, rel, "-q", "-o", c_out, "--run"],
                     cwd=ROOT, stdin_text=stdin_text)
        ok = p.returncode == 0 and not traceback_in(p.stderr)
        if ok:
            for s in must:
                if s not in (p.stdout or ""):
                    ok = False
                    break
        add(f"V_run_{os.path.basename(rel)}", f"запуск {rel}", "PASS" if ok else "FAIL",
            "ok" if ok else f"rc={p.returncode}, out={(p.stdout or '')[-400:]!r}",
            f"rc={p.returncode}\nstdout:\n{(p.stdout or '')[-1500:]}\nstderr={(p.stderr or '')[:400]}")
    # 4 сценария калькулятора (+, ×, деление на 0, неверная операция)
    for i, (stdin_text, must) in enumerate([
            ("7\n3\n1\n", "10"), ("7\n3\n3\n", "21"),
            ("7\n0\n4\n", "Деление на ноль"), ("7\n3\n99\n", "Неверный номер операции")]):
        c_out = os.path.join(WORK, f"calc_{i}.c")
        p = run_proc([PY, COMPILER, "examples/calculator.qnq", "-q", "-o", c_out, "--run"],
                     cwd=ROOT, stdin_text=stdin_text)
        ok = p.returncode == 0 and must in (p.stdout or "") and not traceback_in(p.stderr)
        add(f"V_calc_{i}", "calculator: сценарий", "PASS" if ok else "FAIL",
            "ok" if ok else f"rc={p.returncode}, out={(p.stdout or '')[-500:]!r}",
            f"stdin={stdin_text!r}\nrc={p.returncode}\nstdout:\n{(p.stdout or '')[-1500:]}")
    # stdlib: все 14 функций через Connect;
    K("V_stdlib_all", 'Connect; "stdlib.qnq"\n'
                      'Tell; Run; Max[3, 7]\nTell; Run; Min[3, 7]\nTell; Run; Abs[-42]\n'
                      'Tell; Run; Square[9]\nTell; Run; Cube[3]\nTell; Run; Fact[5]\n'
                      'Tell; Run; Pow[2, 10]\nTell; Run; Gcd[48, 36]\n'
                      'Tell; Run; IsEven[42]\nTell; Run; IsOdd[7]\n'
                      'Tell; Run; Clamp[42, 0, 10]\nTell; Run; SumTo[10]\n'
                      'Tell; Run; MaxD[2.5, 1.5]\nTell; Run; MinD[2.5, 1.5]\n',
      "Connect; stdlib: все 14 функций",
      stdout=["7", "3", "42", "81", "27", "120", "1024", "12", "1", "1",
              "10", "55", "2.500000", "1.500000"])
    # calculator.qnq == examples/calculator.qnq
    with open(os.path.join(ROOT, "calculator.qnq"), "rb") as f1, \
            open(os.path.join(ROOT, "examples", "calculator.qnq"), "rb") as f2:
        same = f1.read() == f2.read()
    add("V_calc_copy", "calculator.qnq — копия examples/calculator.qnq",
        "PASS" if same else "FAIL", "ok" if same else "файлы различаются",
        f"hash equal = {same}")

    # ================== 13. README / VERSION / CHANGELOG ==================
    readme = read(os.path.join(ROOT, "readme.md"))
    changelog = read(os.path.join(ROOT, "CHANGELOG.md"))
    init = read(os.path.join(ROOT, "qnq", "__init__.py"))
    cli_src = read(os.path.join(ROOT, "qnq_compiler.py"))
    checks = [
        ("--version == QnQ 2.0", (run_proc([PY, COMPILER, "--version"], cwd=ROOT).stdout or "").strip() == "QnQ 2.0"),
        ("__init__ QNQ_VERSION = 2.0", 'QNQ_VERSION = "2.0"' in init),
        ("README: заголовок v2.0", "QnQ (v2.0)" in readme),
        ("README: установка QnQ 2.0", "# QnQ 2.0" in readme),
        ("CHANGELOG: раздел 2.0", "## 2.0" in changelog),
        ("CHANGELOG: карта замен", ("Local" in changelog and "SetTo;" in changelog)),
        ("CLI docstring 2.0", "QnQ 2.0" in cli_src),
        ("README: раздел «Миграция 1.x → 2.0»", "Миграция 1.x → 2.0" in readme),
        ("README: stdlib таблица 14 функций",
         all(f"`{fn}[" in readme for fn in
             ["Max", "Min", "Abs", "Square", "Cube", "Fact", "Pow", "Gcd",
              "IsEven", "IsOdd", "Clamp", "SumTo", "MaxD", "MinD"])),
        ("README: честно про отсутствие VS Code-расширения",
         "Отдельного расширения для QnQ нет" in readme),
        ("README: ограничение буфера 256", "256" in readme),
        ("README: Connect; только отдельной строкой (B2 fix)",
         "только отдельной строкой" in readme),
        ("CHANGELOG: ограничение Connect; задокументировано (B2 fix)",
         "только отдельной строкой" in changelog),
    ]
    for name, ok in checks:
        add("V_doc_" + re.sub(r"[^0-9A-Za-z]+", "_", name)[:60], "документация/версия",
            "PASS" if ok else "FAIL", "ok" if ok else "утверждение не найдено",
            f"check: {name} = {ok}")

    # README: старый синтаксис только в разделе «Миграция 1.x → 2.0»
    lines = readme.splitlines()
    try:
        mstart = next(i for i, ln in enumerate(lines)
                      if ln.startswith("## ") and "Миграция 1.x → 2.0" in ln)
    except StopIteration:
        mstart = -1
    mend = len(lines)
    if mstart >= 0:
        for i in range(mstart + 1, len(lines)):
            if lines[i].startswith("## "):
                mend = i
                break
    old_patterns = [
        (r"\bLocal\b(?![а-яА-Я])", "Local"),
        (r"for\s+Script\b", "for Script"),
        (r"\bSet;\s", "Set;"),
        (r"\bListen;", "Listen;"),
        (r"\bLoop\s", "Loop "),
        (r"\bLen;", "Len;"),
        (r"\bInclude;", "Include;"),
        (r"\bRun:", "Run:"),
        (r"\bas\s+(int|double|str|Array)\b", "as int/double/str/Array"),
    ]
    violations = []
    for idx, line in enumerate(lines, start=1):
        in_migr = (mstart + 1) <= idx <= mend
        if in_migr:
            continue
        for pat, name in old_patterns:
            if re.search(pat, line):
                violations.append((idx, name, line.strip()[:100]))
    add("V_readme_no_old_syntax", "README: старый синтаксис только в разделе миграции",
        "PASS" if not violations else "FAIL",
        "ok" if not violations else f"нарушения: {violations[:5]}",
        f"migration section lines {mstart + 1}-{mend}; violations={violations[:10]}")

    # README quick start: код из раздела реально работает
    try:
        qs_start = next(i for i, ln in enumerate(lines) if "Быстрый старт" in ln)
        qs_block = []
        inside = False
        for ln in lines[qs_start:]:
            if ln.strip().startswith("```python"):
                inside = True
                continue
            if inside and ln.strip() == "```":
                break
            if inside:
                qs_block.append(ln)
        qs_src = "\n".join(qs_block) + "\n"
        d, entry = make_case_dir("V_readme_quickstart", {"main.qnq": qs_src})
        p = run_proc([PY, COMPILER, entry, "--run", "-q"], cwd=d, stdin_text="Вася\n")
        ok = (p.returncode == 0
              and "Как тебя зовут?" in (p.stdout or "")
              and "Привет, Вася!" in (p.stdout or "")
              and "Сумма чисел от 1 до 5: 15" in (p.stdout or ""))
        add("V_readme_quickstart", "README: пример быстрого старта работает",
            "PASS" if ok else "FAIL",
            "ok" if ok else f"rc={p.returncode}, out={(p.stdout or '')[-500:]!r}, err={(p.stderr or '')[:300]!r}",
            f"src:\n{qs_src}\nrc={p.returncode}\nstdout:\n{p.stdout}\nstderr:\n{p.stderr}")
    except StopIteration:
        add("V_readme_quickstart", "README: пример быстрого старта работает", "FAIL",
            "раздел не найден", "")
    # README: пример с `\`
    K("V_readme_backslash_demo", 'Set 5; X \\ Tell; X \\ SetTo; X = X + 1\n',
      "README: пример с \\ работает", stdout=["5"])
    # README: пример Connect; "stdlib.qnq"
    K("V_readme_connect_demo", 'Connect; "stdlib.qnq"\nSet Run; Fact[5]; F\nTell; F\n',
      "README: пример Connect; stdlib работает", stdout=["120"])

    # ================== 14. ГИГИЕНА ==================
    junk = []
    for dd, _, ffs in os.walk(ROOT):
        rel = os.path.relpath(dd, ROOT)
        if rel.startswith("tests") or rel.startswith("analysis") or rel.startswith("verification"):
            continue
        for ff in ffs:
            if ff.lower().endswith((".c", ".exe", ".obj", ".o")):
                junk.append(os.path.join(rel, ff) if rel != "." else ff)
    add("V_hygiene", "гигиена: нет .c/.exe в корне и examples/",
        "PASS" if not junk else "FAIL",
        "ok" if not junk else f"найдены: {junk}", f"найдено: {junk}")
    old_in_src = []
    for rel in ["stdlib.qnq", "calculator.qnq", "examples/hello.qnq",
                "examples/calculator.qnq", "examples/arrays.qnq",
                "examples/strings.qnq", "examples/stdlib_demo.qnq"]:
        txt = read(os.path.join(ROOT, rel))
        for pat, name in old_patterns:
            if re.search(pat, txt):
                old_in_src.append((rel, name))
    add("V_src_no_old_syntax", "stdlib/calculator/examples без старого синтаксиса",
        "PASS" if not old_in_src else "FAIL",
        "ok" if not old_in_src else f"найдено: {old_in_src}", f"{old_in_src}")

    # ================== 15. QA-НАБОР В КОПИИ ==================
    qa_dst = os.path.join(tempfile.gettempdir(), "qnq_v2_qacopy")
    try:
        shutil.rmtree(qa_dst, ignore_errors=True)
        os.makedirs(qa_dst)
        shutil.copytree(os.path.join(ROOT, "qnq"), os.path.join(qa_dst, "qnq"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(os.path.join(ROOT, "tests"), os.path.join(qa_dst, "tests"),
                        ignore=shutil.ignore_patterns("_artifacts", "__pycache__"))
        for f in ["qnq_compiler.py", "stdlib.qnq", "calculator.qnq"]:
            shutil.copy2(os.path.join(ROOT, f), os.path.join(qa_dst, f))
        p = run_proc(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                      "-File", os.path.join(qa_dst, "tests", "run_tests.ps1")],
                     cwd=qa_dst, timeout=900)
        tail = ((p.stdout or "") + (p.stderr or ""))
        m = re.search(r"ИТОГО:\s*(\d+)\s*OK,\s*(\d+)\s*FAIL", tail)
        okr, fail = (int(m.group(1)), int(m.group(2))) if m else (-1, -1)
        ok = p.returncode == 0 and okr == 161 and fail == 0
        add("V_qa_suite", "qa-набор в копии проекта: 161/161 OK", "PASS" if ok else "FAIL",
            "ok" if ok else f"rc={p.returncode}, итого={okr} OK / {fail} FAIL",
            f"copy={qa_dst}\nrc={p.returncode}\n{tail[-3000:]}")
    except Exception as exc:  # noqa: BLE001
        add("V_qa_suite", "qa-набор в копии проекта: 159/159 OK", "FAIL",
            f"исключение: {exc}", repr(exc))

    # ================== ИТОГ ==================
    total = len(RESULTS)
    passed = sum(1 for r in RESULTS if r["status"] == "PASS")
    failed = total - passed
    with open(os.path.join(ROOT, "verification", "results_v2.json"), "w",
              encoding="utf-8") as f:
        json.dump(RESULTS, f, ensure_ascii=False, indent=1)
    print("\n" + "=" * 70)
    print(f"ИТОГО V2: {passed}/{total} PASS, {failed} FAIL")
    for r in RESULTS:
        if r["status"] != "PASS":
            print(f"  FAIL {r['id']}: {r['detail']}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
