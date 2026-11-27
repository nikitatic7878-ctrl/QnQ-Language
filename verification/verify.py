# -*- coding: utf-8 -*-
"""Независимая приёмка QnQ 1.1 (verifier). Пишет тесты в %TEMP%\\qnq_verify.

Никакие ожидания tests/ не используются: все программы написаны заново.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = r"C:\VS_Projects\QnQ"
PY = sys.executable
COMPILER = os.path.join(ROOT, "qnq_compiler.py")
GCC_FLAGS = ["-std=c11", "-Wall", "-Wextra",
             "-finput-charset=UTF-8", "-fexec-charset=UTF-8"]
WORK = os.path.join(tempfile.gettempdir(), "qnq_verify")

RESULTS = []


def run_proc(args, cwd, stdin_text="", env=None):
    return subprocess.run(args, cwd=cwd, input=stdin_text, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", env=env)


def traceback_in(stderr):
    s = (stderr or "")
    return ("Traceback (most recent call last)" in s) or ("KeyError" in s and "Traceback" in s)


def gcc_check(c_path):
    """Собрать сгенерированный C вручную: -Wall -Wextra, ноль диагностик."""
    exe = os.path.splitext(c_path)[0] + "_gccchk.exe"
    p = run_proc(["gcc", c_path, "-o", exe, *GCC_FLAGS], cwd=os.path.dirname(c_path))
    out = ((p.stdout or "") + (p.stderr or "")).strip()
    return p.returncode, out


def add(cid, point, status, detail, evidence):
    RESULTS.append({"id": cid, "point": point, "status": status,
                    "detail": detail, "evidence": evidence})
    mark = "PASS" if status == "PASS" else "FAIL"
    print(f"[{mark}] {cid} ({point}) :: {detail}", flush=True)
    if status != "PASS":
        print("      evidence: " + evidence.replace("\n", "\n      "), flush=True)


def make_case_dir(cid, files, entry="main.qnq"):
    d = os.path.join(WORK, cid.replace("/", "_"))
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


def run_qnq(d, entry, stdin_text="", extra_args=None, env=None):
    args = [PY, COMPILER, entry, "--run", "-q"]
    if extra_args:
        args += extra_args
    return run_proc(args, cwd=d, stdin_text=stdin_text, env=env)


def ev(name, files, point, stdin="", mode="ok", code=0, stdout=None,
       stdout_contains=None, stderr_contains=None, gcc_clean=True,
       entry="main.qnq", env=None, extra_args=None):
    d, entry = make_case_dir(name, files, entry)
    p = run_qnq(d, entry, stdin_text=stdin, env=env, extra_args=extra_args)
    out = (p.stdout or "")
    err = (p.stderr or "")
    out_lines = [ln.rstrip() for ln in out.splitlines()]
    problems = []
    detail_bits = [f"rc={p.returncode}"]

    if traceback_in(err):
        problems.append("TRACEBACK в stderr")
    if mode == "ok":
        if p.returncode != code:
            problems.append(f"rc={p.returncode}, ожидался {code}")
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
                rc, gcc_out = gcc_check(c_path)
                if rc != 0 or gcc_out:
                    problems.append(f"gcc -Wall -Wextra: rc={rc} вывод={gcc_out[:500]!r}")
                detail_bits.append("gcc-clean")
        exe = os.path.join(d, os.path.splitext(entry)[0] + ".exe")
        if not os.path.isfile(exe):
            problems.append("exe не создан")
    elif mode == "err":
        if p.returncode != 1:
            problems.append(f"rc={p.returncode}, ожидался 1")
        for s in (stderr_contains or []):
            if s not in err:
                problems.append(f"stderr не содержит {s!r}")
        if out_lines:
            problems.append(f"непустой stdout при ошибке компиляции: {out_lines!r}")
        c_path = os.path.join(d, os.path.splitext(entry)[0] + ".c")
        if os.path.isfile(c_path) and not (stderr_contains and "предупреждение" in "".join(stderr_contains)):
            # .c при ошибке QnQ не должен появляться; при warning-кейсах mode=ok
            problems.append(".c создан, хотя была ошибка QnQ")
    elif mode == "runerr":
        if p.returncode != 1:
            problems.append(f"rc={p.returncode}, ожидался 1 (ошибка выполнения)")
        for s in (stderr_contains or []):
            if s not in err:
                problems.append(f"stderr не содержит {s!r}")
        exe = os.path.join(d, os.path.splitext(entry)[0] + ".exe")
        if not os.path.isfile(exe):
            problems.append("exe не создан — ошибка не рантайм, а компиляции")

    if stderr_contains and mode == "ok":
        for s in stderr_contains:
            if s not in err:
                problems.append(f"stderr не содержит {s!r}")
    if mode == "ok" and gcc_clean and "warning:" in err:
        problems.append("gcc-предупреждение в stderr компилятора")

    evidence = (f"cd {d} && python {os.path.basename(COMPILER)} {entry} --run -q"
                f" (stdin={stdin!r})\nrc={p.returncode}\nstdout:\n{out}"
                f"\nstderr:\n{err}")
    status = "PASS" if not problems else "FAIL"
    add(name, point, status, "; ".join(problems) if problems else "ok", evidence)
    return status == "PASS"


def H(text):
    return text


def K(cid, src, point, **kw):
    return ev(cid, {"main.qnq": src}, point, **kw)


def main():
    os.makedirs(WORK, exist_ok=True)

    # ================= D1..D25 =================
    K("D1a", 'Local 1.5 * 2 + 1 for Script; D\nTell; D\n', "D1 double в выражении",
      stdout=["4.000000"])
    K("D1b", 'Tell; 5.0 / 2\nTell; 5.0 / 2.0\n', "D1 double в выражении",
      stdout=["2.500000", "2.500000"])
    K("D2a", 'Local 0 for Script; I\nListen; I\nLocal I * 2 for Script; Twice\nTell; Twice\n',
      "D2 порядок инициализации глобалов", stdin="42\n", stdout=["84"])
    K("D2b", 'Tell; "start"\nLocal 1 for Script; A\nTell; A\nLocal A + 1 for Script; B\nTell; B\n',
      "D2 порядок инициализации (порядок исходника)", stdout=["start", "1", "2"])
    K("D3", 'Local 0 for Script; N\nLocal "" for Script; S\nListen; N\nListen; S\nTell; N\nTell; S\n',
      "D3 Listen-строка после числа", stdin="42\nhello world\n",
      stdout=["42", "hello world"])
    K("D4", 'Include; "stdlib.qnq"\n'
            'Tell; Run: Max[3, 7]\nTell; Run: Min[3, 7]\nTell; Run: Abs[-42]\n'
            'Tell; Run: Square[9]\nTell; Run: Cube[3]\nTell; Run: Fact[5]\n'
            'Tell; Run: Pow[2, 10]\nTell; Run: Gcd[48, 36]\n'
            'Tell; Run: IsEven[42]\nTell; Run: IsOdd[7]\n'
            'Tell; Run: Clamp[42, 0, 10]\nTell; Run: SumTo[10]\n'
            'Tell; Run: MaxD[2.5, 1.5]\nTell; Run: MinD[2.5, 1.5]\n',
      "D4 stdlib.qnq",
      stdout=["7", "3", "42", "81", "27", "120", "1024", "12", "1", "1",
              "10", "55", "2.500000", "1.500000"])
    K("D5a", 'Local 1 for Script; X\nTell; X); system("echo PWNED"); //\n',
      "D5 инъекция C через Tell", mode="err",
      stderr_contains=["ошибка"], stdout_contains=None)
    K("D5b", 'Local system("echo PWNED") for Script; V\nTell; V\n',
      "D5 инъекция C через Local", mode="err", stderr_contains=["ошибка"])
    K("D5c", 'func F[a as int]; for\n    Tell; a\nRun: F[1); system("echo PWNED"); //]\n',
      "D5 инъекция C через аргумент Run:", mode="err", stderr_contains=["ошибка"])
    K("D6", 'func F[s as str]; for\n    Listen; s\nRun: F["x"]\n',
      "D6 Listen; в str-параметр", mode="err",
      stderr_contains=["нельзя вводить значение в параметр"])
    K("D7a", 'Local Tag[1, 2, 3] for Script; A\nTell; A{10}\n',
      "D7a OOB константа (чтение)", mode="err",
      stderr_contains=["за границами массива"])
    K("D7b", 'Local Tag[1, 2, 3] for Script; A\nSet; A{3} = 5\n',
      "D7b OOB константа (запись)", mode="err",
      stderr_contains=["за границами массива"])
    K("D7c", 'Local Tag[1, 2, 3] for Script; A\nLocal 5 for Script; I\nTell; A{I}\n',
      "D7c OOB динамический (рантайм)", mode="runerr",
      stderr_contains=["за границами массива"])
    K("D7d", 'Local Tag[1, 2, 3] for Script; A\nLocal -1 for Script; I\nTell; A{I}\n',
      "D7d OOB отрицательный (рантайм)", mode="runerr",
      stderr_contains=["за границами массива"])
    K("D8a", 'Local 10 / 0 for Script; X\nTell; X\n',
      "D8a деление на 0 (литерал)", mode="err",
      stderr_contains=["деление на ноль"])
    K("D8b", 'Local 10 % 0 for Script; X\nTell; X\n',
      "D8b остаток на 0 (литерал)", mode="err",
      stderr_contains=["деление на ноль"])
    K("D8c", 'Local 10 for Script; A\nLocal 0 for Script; Z\nTell; A / Z\n',
      "D8c деление на 0 (рантайм int)", mode="runerr",
      stderr_contains=["деление на ноль"])
    K("D8d", 'Local 10.0 for Script; A\nLocal 0.0 for Script; Z\nTell; A / Z\n',
      "D8d деление на 0 (рантайм double)", mode="runerr",
      stderr_contains=["деление на ноль"])
    K("D9a", 'Local 1 for Script; X\nIf X == 1; do\n    Local 5 for Script; Inner\nTell; Inner\n',
      "D9 утечка области видимости", mode="err",
      stderr_contains=['переменная "Inner" не объявлена'])
    K("D9b", 'Local 1 for Script; X\nIf X == 1; do\n    Local 2 for Script; X\n    Tell; X\nTell; X\n',
      "D9 затенение во вложенной области", stdout=["2", "1"])
    K("D10", 'Local .5 for Script; A\nTell; A\nLocal 5. for Script; B\nTell; B\n'
             'Local .5 + .5 for Script; C\nTell; C\n',
      "D10 .5 и 5.", stdout=["0.500000", "5.000000", "1.000000"])
    K("D11a", 'Tell; "x\\ny"\nTell; "say \\"hi\\""\n'
              'Local "a\\nb" for Script; S\nTell; S\n'
              'Local "c:\\\\d" for Script; T\nTell; T\n',
      "D11 escape-последовательности", stdout=["x", "y", 'say "hi"', "a", "b", r"c:\d"])
    K("D11b", 'Tell; "a\\q"\n', "D11 неизвестный escape", mode="err",
      stderr_contains=["escape"])
    K("D11c", 'Tell; "abc\n', "D11 незакрытая кавычка", mode="err",
      stderr_contains=["незакрытая строка"])
    ev("D12", {
        "main.qnq": 'Include; "lib/a.qnq"\nInclude; "lib/b.qnq"\nTell; Run: A[]\nTell; Run: B[]\n',
        "lib/common.qnq": 'func Common[]; for\n    Return; 21\n',
        "lib/a.qnq": 'Include; "common.qnq"\n\nfunc A[]; for\n    Return; Run: Common[] + 1\n',
        "lib/b.qnq": 'Include; "common.qnq"\n\nfunc B[]; for\n    Return; Run: Common[] + 2\n',
    }, "D12 диамантовый Include", stdout=["22", "23"])
    ev("D13", {
        "main.qnq": 'Include; "lib_bad.qnq"\nTell; "после"\n',
        "lib_bad.qnq": '# строка 1\n# строка 2\nTell; Undeclared\n',
    }, "D13 номера строк после Include", mode="err",
        stderr_contains=["lib_bad.qnq:3"])
    K("D14", 'func F[]; for\n    Return; 5\n\nLocal Run: F[] + 1 for Script; X\nTell; X\n',
      "D14 KeyError в пре-скане", stdout=["6"])
    K("D15", 'Local "abc" for Script; A\nLocal "abb" for Script; B\n'
             'If A > B; do\n    Tell; "gt"\nOr; do\n    Tell; "le"\n'
             'If A < B; do\n    Tell; "lt"\nOr; do\n    Tell; "ge"\n'
             'If A >= B; do\n    Tell; "ge2"\nOr; do\n    Tell; "noge"\n',
      "D15 строковые >/< через strcmp", stdout=["gt", "ge", "ge2"])
    K("D16a", 'Tell; Undeclared\n', "D16 неизвестная переменная", mode="err",
      stderr_contains=['не объявлена'])
    K("D16b", 'Set; Q = 5\n', "D16 Set; к необъявленной", mode="err",
      stderr_contains=['не объявлена'])
    K("D16c", 'Local 5 for Script; int\n', "D16 зарезервированное int", mode="err",
      stderr_contains=["зарезервированное имя"])
    K("D16d", 'Local 5 for Script; main\n', "D16 зарезервированное main", mode="err",
      stderr_contains=["зарезервированное имя"])
    K("D16e", 'Local 5 for Script; printf\n', "D16 зарезервированное printf", mode="err",
      stderr_contains=["зарезервированное имя"])
    K("D16f", 'Local 5 for Script; qnq_evil\n', "D16 префикс qnq_", mode="err",
      stderr_contains=["зарезервированное имя"])
    K("D16g", 'Local 1 for Script; X\nLocal 2 for Script; X\n', "D16 повторный Local",
      mode="err", stderr_contains=["уже объявлена"])
    K("D16h", 'Local (1 + 2 for Script; X\n', "D16 незакрытая скобка", mode="err",
      stderr_contains=["закрыва"])
    K("D17", 'Local "' + "a" * 300 + '" for Script; S\nTell; Len; S\n',
      "D17 обрезка >255 (warning)", stdout=["255"], stderr_contains=["обрезана"])
    K("D18a", 'func F[s as str]; for\n    Set; s = s + "x"\n', "D18 конкатенация в параметр",
      mode="err", stderr_contains=["нельзя изменять параметр"])
    K("D18b", 'func F[s as str]; for\n    Set; s = "x"\n', "D18 Set; в параметр",
      mode="err", stderr_contains=["нельзя изменять параметр"])
    K("D19", 'Local Tag[1, 2, 3] for Script; A\nTell; A\n',
      "D19 массив без индекса", mode="err",
      stderr_contains=["нельзя вывести массив"])
    K("D20", 'Local 2 for Script; N\nLocal Tag[N, N + 1, 3 * 2] for Script; A\n'
             'Tell; A{0}\nTell; A{1}\nTell; A{2}\n',
      "D20 глобальный массив с выражениями", stdout=["2", "3", "6"])
    K("D21", 'Local "ab" for Script; S\nSet; S = S + "cd"\nTell; S\nSet; S = S + S\nTell; S\n',
      "D21 самоконкатенация буфера", stdout=["abcd", "abcdabcd"])
    K("D22", 'Local "привет" for Script; S\nTell; S\n'
             'Local "Привет, " + "мир!" for Script; T\nTell; T\n',
      "D22 кириллица в Local", stdout=["привет", "Привет, мир!"])
    K("D23", 'If 1; do\n    func Inner[]; for\n        Return; 1\n',
      "D23 func внутри блока", mode="err",
      stderr_contains=["только на верхнем уровне"])
    K("D24", 'Local "hello" for Script; S\nTell; Len; S\n',
      "D24 Len; в %d без warning", stdout=["5"])
    ev("D25a", {"main.qnq": 'Tell; "before"\nReturn; 7\n'},
       "D25b --run возвращает код программы", code=7, stdout=["before"], gcc_clean=True)
    # D25 остальное (--version, нет gcc) — в CLI-секции ниже.

    # ================= доп. семантика / регрессии =================
    K("R_unknown_instr", 'Foobar; 1\n', "устойчивость: неизвестная инструкция",
      mode="err", stderr_contains=["неизвестная инструкция"])
    K("R_or_without_if", 'Or; do\n', "устойчивость: Or без If", mode="err",
      stderr_contains=["без предшествующего If"])
    K("R_indent", 'If 1; do\n    Tell; 1\n  Tell; 2\n',
      "устойчивость: несоответствующий отступ", mode="err",
      stderr_contains=["несоответствующий отступ"])
    K("R_double_semi", 'Tell; 1;;\n', "устойчивость: двойная ;", mode="err",
      stderr_contains=["лишн"])
    K("R_trailing_semi", 'Tell; 1;\n', "регресс: одна завершающая ; допустима",
      stdout=["1"])
    K("R_empty", '', "устойчивость: пустой файл", stdout=[])
    K("R_comments", '# только комментарии\n\n# ещё\n', "устойчивость: файл из комментариев",
      stdout=[])
    K("R_unclosed_if_eof", 'If 1; do\n    Tell; 1\n', "устойчивость: незакрытый If в EOF",
      stdout=["1"])
    K("R_tab_indent", 'If 1; do\n\tTell; 1\n', "устойчивость: табы", stdout=["1"])
    K("R_wrong_argc", 'func F[a as int]; for\n    Return; a\nRun: F[1, 2]\n',
      "семантика: неверное число аргументов", mode="err",
      stderr_contains=["ожидает"])
    K("R_unknown_func", 'Run: Nope[]\n', "семантика: Run: неизвестной функции",
      mode="err", stderr_contains=["не объявлена"])
    K("R_len_int", 'Local 5 for Script; X\nTell; Len; X\n',
      "семантика: Len; от int", mode="err", stderr_contains=["применим только"])
    K("R_listen_arr_noidx", 'Local Tag[1, 2, 3] for Script; A\nListen; A\n',
      "семантика: Listen; массива без индекса", mode="err",
      stderr_contains=["требует индекс"])
    K("R_listen_str_elem", 'Local Str["aa", "bb"] for Script; A\nListen; A{0}\n',
      "семантика: Listen; строкового элемента", mode="err",
      stderr_contains=["строковый элемент"])
    K("R_mixed_arr", 'Local Tag[1, "a"] for Script; A\n',
      "семантика: смешанный массив", mode="err",
      stderr_contains=["разных типов"])
    K("R_empty_arr", 'Local Tag[] for Script; A\n', "семантика: пустой массив",
      mode="err", stderr_contains=["пустой массив"])
    K("R_idx_nonint", 'Local Tag[1, 2, 3] for Script; A\nLocal "x" for Script; I\nTell; A{I}\n',
      "семантика: нечисловой индекс", mode="err", stderr_contains=["int"])
    K("R_set_int_from_double", 'Local 1 for Script; I\nSet; I = 2.5\n',
      "семантика: int <- double", mode="err", stderr_contains=["несовместимый тип"])
    K("R_set_double_from_int", 'Local 1 for Script; I\nLocal 2.5 for Script; D\n'
                               'Set; D = I\nTell; D\nSet; D = D + I\nTell; D\n',
      "семантика: double <- int", stdout=["1.000000", "2.000000"])
    K("R_missing_return", 'func F[a as int]; for\n    If a > 0; do\n        Return; 1\n',
      "семантика: не все пути Return", mode="err",
      stderr_contains=["должна возвращать значение"])
    K("R_bare_return", 'func F[a as int]; for\n    If a > 0; do\n        Return; 1\n    Return;\n',
      "семантика: Return; в не-void", mode="err",
      stderr_contains=["должна возвращать значение"])
    K("R_void_expr", 'func V[]; for\n    Return;\nLocal Run: V[] for Script; X\n',
      "семантика: void в выражении", mode="err", stderr_contains=["void"])
    K("R_listen_int_bad", 'Local 0 for Script; N\nListen; N\n',
      "рантайм: некорректный ввод int", mode="runerr", stdin="abc\n",
      stderr_contains=["некорректный ввод"])
    K("R_listen_eof", 'Local 0 for Script; N\nListen; N\n',
      "рантайм: EOF на Listen;", mode="runerr", stdin="",
      stderr_contains=["конец ввода"])
    K("R_listen_empty_str", 'Local "x" for Script; S\nListen; S\nTell; Len; S\n',
      "рантайм: пустая строка Listen; валидна", stdin="\n", stdout=["0"])

    # include-устойчивость
    ev("R_inc_escape", {
        "sub/main.qnq": 'Include; "../outside.qnq"\n',
        "outside.qnq": 'Tell; "outside"\n',
    }, "устойчивость: Include; с ../", entry="sub/main.qnq", mode="err",
        stderr_contains=["пределы"])
    ev("R_inc_abs", {"main.qnq": 'Include; "C:\\Windows\\win.ini"\n'},
       "устойчивость: Include; абсолютный путь", mode="err",
       stderr_contains=["абсолютным путём"])
    ev("R_inc_cycle", {
        "main.qnq": 'Include; "cycle_a.qnq"\n',
        "cycle_a.qnq": 'Include; "cycle_b.qnq"\n',
        "cycle_b.qnq": 'Include; "cycle_a.qnq"\n',
    }, "устойчивость: цикл Include;", mode="err",
        stderr_contains=["циклический Include"])
    ev("R_inc_missing", {"main.qnq": 'Include; "nope.qnq"\n'},
       "устойчивость: Include; не найден", mode="err",
       stderr_contains=["не найден"])
    ev("R_inc_twice", {
        "main.qnq": 'Include; "lib.qnq"\nInclude; "lib.qnq"\nTell; Run: L[]\n',
        "lib.qnq": 'func L[]; for\n    Return; 3\n',
    }, "устойчивость: повторный Include; того же файла", stdout=["3"])

    # invalid UTF-8
    d, entry = make_case_dir("R_bad_utf8", {"main.qnq": ""})
    with open(os.path.join(d, "main.qnq"), "wb") as f:
        f.write(b'Tell; "\xff\xfe\xff"\n')
    p = run_qnq(d, entry)
    ok = p.returncode == 1 and not traceback_in(p.stderr) and (
        "UTF-8" in p.stderr or "декод" in p.stderr)
    add("R_bad_utf8", "устойчивость: не-UTF-8 исходник",
        "PASS" if ok else "FAIL",
        "ok" if ok else f"rc={p.returncode}, stderr={p.stderr[:400]!r}",
        f"rc={p.returncode}\nstdout:\n{p.stdout}\nstderr:\n{p.stderr}")

    # глубокая вложенность
    for depth in (200, 1500):
        lines = [("    " * i) + "If 1; do" for i in range(depth)]
        lines.append(("    " * depth) + "Tell; 1")
        d, entry = make_case_dir(f"R_nest_{depth}", {"main.qnq": "\n".join(lines) + "\n"})
        p = run_qnq(d, entry)
        no_tb = not traceback_in(p.stderr)
        good = no_tb and (p.returncode == 0)
        acceptable = no_tb and (p.returncode == 1 and "слишком сложный" in p.stderr)
        status = "PASS" if good else ("PASS" if acceptable else "FAIL")
        note = ("ok" if good else
                "понятная ошибка RecursionError" if acceptable else
                f"rc={p.returncode}, stderr={p.stderr[:300]!r}")
        add(f"R_nest_{depth}", "устойчивость: глубокая вложенность",
            status, note,
            f"depth={depth}\nrc={p.returncode}\nstdout({len(p.stdout)}b): {p.stdout[:200]!r}"
            f"\nstderr: {p.stderr[:800]}")

    # длинное выражение
    for n in (300, 2000, 6000):
        expr = " + ".join(["1"] * n)
        d, entry = make_case_dir(f"R_long_{n}",
                                 {"main.qnq": f"Local {expr} for Script; S\nTell; S\n"})
        p = run_qnq(d, entry)
        no_tb = not traceback_in(p.stderr)
        good = no_tb and p.returncode == 0 and p.stdout.strip() == str(n)
        acceptable = no_tb and p.returncode == 1 and "слишком сложный" in p.stderr
        status = "PASS" if (good or acceptable) else "FAIL"
        note = "ok" if good else ("понятная ошибка RecursionError" if acceptable
                                  else f"rc={p.returncode}, stderr={p.stderr[:300]!r}")
        add(f"R_long_{n}", "устойчивость: длинное выражение", status, note,
            f"n={n}\nrc={p.returncode}\nstdout: {p.stdout[:200]!r}\nstderr: {p.stderr[:800]}")

    # ================= CLI =================
    d, entry = make_case_dir("CLI", {"main.qnq": 'Tell; 1\n'})
    p = run_proc([PY, COMPILER, "--version"], cwd=d)
    ok = p.returncode == 0 and p.stdout.strip() == "QnQ 1.1" and "Traceback" not in p.stderr
    add("CLI_version", "CLI --version", "PASS" if ok else "FAIL",
        "ok" if ok else f"rc={p.returncode}, out={p.stdout!r}, err={p.stderr!r}",
        f"rc={p.returncode}\nstdout={p.stdout!r}\nstderr={p.stderr!r}")
    p = run_proc([PY, COMPILER], cwd=d)
    ok = p.returncode == 1 and "не указан исходный файл" in p.stderr and not traceback_in(p.stderr)
    add("CLI_noargs", "CLI без аргументов", "PASS" if ok else "FAIL",
        "ok" if ok else f"rc={p.returncode}, err={p.stderr[:300]!r}", f"rc={p.returncode}\n{p.stderr}")
    p = run_proc([PY, COMPILER, "nope.qnq"], cwd=d)
    ok = p.returncode == 1 and "не найден" in p.stderr and not traceback_in(p.stderr)
    add("CLI_missing", "CLI несуществующий файл", "PASS" if ok else "FAIL",
        "ok" if ok else f"rc={p.returncode}, err={p.stderr[:300]!r}", f"rc={p.returncode}\n{p.stderr}")
    p = run_proc([PY, COMPILER, "main.qnq", "-q"], cwd=d)
    ok = (p.returncode == 0 and p.stdout.strip() == ""
          and os.path.isfile(os.path.join(d, "main.c")) and not traceback_in(p.stderr))
    add("CLI_q", "CLI -q (без вывода C)", "PASS" if ok else "FAIL",
        "ok" if ok else f"rc={p.returncode}, stdout={p.stdout[:200]!r}", f"rc={p.returncode}\nstdout={p.stdout[:300]!r}\nstderr={p.stderr[:300]}")
    d2, entry2 = make_case_dir("CLI_o", {"main.qnq": 'Tell; 2\n'})
    out_c = os.path.join(d2, "custom_out.c")
    p = run_proc([PY, COMPILER, "main.qnq", "-q", "-o", out_c], cwd=d2)
    ok = (p.returncode == 0 and os.path.isfile(out_c)
          and not os.path.isfile(os.path.join(d2, "main.c")) and not traceback_in(p.stderr))
    add("CLI_o", "CLI -o", "PASS" if ok else "FAIL",
        "ok" if ok else f"rc={p.returncode}, custom={os.path.isfile(out_c)}, default={os.path.isfile(os.path.join(d2,'main.c'))}",
        f"rc={p.returncode}\nstderr={p.stderr[:300]}")
    p = run_proc([PY, COMPILER, "main.qnq", "--bogus"], cwd=d)
    ok = p.returncode == 2 and not traceback_in(p.stderr)
    add("CLI_bogus", "CLI неизвестный флаг", "PASS" if ok else "FAIL",
        "ok" if ok else f"rc={p.returncode}, err={p.stderr[:200]!r}", f"rc={p.returncode}\n{p.stderr[:400]}")

    # gcc отсутствует
    empty_bin = os.path.join(WORK, "emptybin")
    os.makedirs(empty_bin, exist_ok=True)
    d3, entry3 = make_case_dir("CLI_nogcc", {"main.qnq": 'Tell; 1\n'})
    env = dict(os.environ)
    env["PATH"] = empty_bin
    p = run_proc([PY, COMPILER, "main.qnq", "--run", "-q"], cwd=d3, env=env)
    ok = (p.returncode == 1 and "gcc не найден" in p.stderr and not traceback_in(p.stderr))
    add("CLI_nogcc", "CLI: gcc отсутствует (D25)", "PASS" if ok else "FAIL",
        "ok" if ok else f"rc={p.returncode}, err={p.stderr[:400]!r}",
        f"PATH={empty_bin}\nrc={p.returncode}\nstdout={p.stdout[:300]!r}\nstderr={p.stderr[:800]!r}")

    # ================= примеры и calculator =================
    examples = ["examples/hello.qnq", "examples/arrays.qnq", "examples/strings.qnq",
                "examples/stdlib_demo.qnq", "examples/calculator.qnq", "calculator.qnq"]
    for i, rel in enumerate(examples):
        c_out = os.path.join(WORK, f"ex_{i}.c")
        p = run_proc([PY, COMPILER, rel, "-q", "-o", c_out], cwd=ROOT)
        ok = p.returncode == 0 and os.path.isfile(c_out) and not traceback_in(p.stderr)
        gcc_ok, gcc_out = (None, "")
        if ok:
            gcc_ok, gcc_out = gcc_check(c_out)
            ok = ok and gcc_ok == 0 and gcc_out == ""
        add(f"EX_{os.path.basename(rel)}", f"сборка {rel}", "PASS" if ok else "FAIL",
            "ok" if ok else f"rc={p.returncode}, gcc={gcc_ok}, gcc_out={gcc_out[:400]!r}",
            f"python qnq_compiler.py {rel} -q -o {c_out}\nrc={p.returncode}\n"
            f"gcc rc={gcc_ok}\ngcc out={gcc_out[:1000]}\nstderr={p.stderr[:1000]}")

    # запуск примеров (--run с -o в TEMP, stdin для калькулятора)
    run_specs = [
        ("examples/hello.qnq", "", ["Привет, мир!"]),
        ("examples/calculator.qnq", "7\n3\n3\n", None),
        ("calculator.qnq", "7\n3\n1\n", None),
        ("examples/arrays.qnq", "", None),
        ("examples/strings.qnq", "", None),
        ("examples/stdlib_demo.qnq", "", None),
    ]
    for i, (rel, stdin_text, must) in enumerate(run_specs):
        c_out = os.path.join(WORK, f"exrun_{i}.c")
        p = run_proc([PY, COMPILER, rel, "-q", "-o", c_out, "--run"],
                     cwd=ROOT, stdin_text=stdin_text)
        ok = p.returncode == 0 and not traceback_in(p.stderr)
        if ok and must:
            for s in must:
                if s not in p.stdout:
                    ok = False
        if ok and rel.endswith("calculator.qnq"):
            # 7*3 = 21; 7+3 = 10
            if "21" not in p.stdout and "10" not in p.stdout:
                ok = False
        add(f"EXRUN_{os.path.basename(rel)}", f"запуск {rel}", "PASS" if ok else "FAIL",
            "ok" if ok else f"rc={p.returncode}, out={p.stdout[:200]!r}",
            f"python qnq_compiler.py {rel} -q -o {c_out} --run (stdin={stdin_text!r})\n"
            f"rc={p.returncode}\nstdout:\n{p.stdout[:1500]}\nstderr:\n{p.stderr[:800]}")

    # calculator: деление на 0 (сценарий спеки) и неверная операция
    for i, (stdin_text, must) in enumerate([("7\n0\n4\n", "Деление на ноль"),
                                            ("7\n3\n99\n", "Неверный номер операции")]):
        c_out = os.path.join(WORK, f"calc_{i}.c")
        p = run_proc([PY, COMPILER, "examples/calculator.qnq", "-q", "-o", c_out, "--run"],
                     cwd=ROOT, stdin_text=stdin_text)
        ok = p.returncode == 0 and must in p.stdout and not traceback_in(p.stderr)
        add(f"EXRUN_calc_{i}", "calculator сценарии", "PASS" if ok else "FAIL",
            "ok" if ok else f"rc={p.returncode}, искомое={must!r}, out={p.stdout[-500:]!r}",
            f"stdin={stdin_text!r}\nrc={p.returncode}\nstdout:\n{p.stdout[-1500:]}\nstderr:\n{p.stderr[:500]}")

    # ================= версия / README / CHANGELOG / гигиена =================
    def read(p):
        with open(p, encoding="utf-8") as f:
            return f.read()

    init = read(os.path.join(ROOT, "qnq", "__init__.py"))
    readme = read(os.path.join(ROOT, "readme.md"))
    changelog = read(os.path.join(ROOT, "CHANGELOG.md"))
    checks = []
    checks.append(("версия в qnq/__init__.py", 'QNQ_VERSION = "1.1"' in init))
    checks.append(("версия в readme (v1.1)", "v1.1" in readme or "QnQ 1.1" in readme))
    checks.append(("раздел 1.1 в CHANGELOG", "## 1.1" in changelog))
    missing_d = [f"D{n}" for n in range(1, 26) if f"D{n}" not in changelog]
    checks.append(("CHANGELOG упоминает все D1–D25", not missing_d))
    checks.append(("README: stdlib.qnq существует и описан",
                   os.path.isfile(os.path.join(ROOT, "stdlib.qnq")) and "stdlib.qnq" in readme))
    checks.append(("README честно: VS Code-расширения нет",
                   ("Отдельного расширения для QnQ нет" in readme) or
                   ("расширения" in readme and "нет" in readme)))
    checks.append(("README: раздел ограничений", "Ограничения" in readme))
    checks.append(("README: буфер 256 описан", "256" in readme))
    checks.append(("README: массивы-параметры без границ описаны",
                   "массив" in readme.lower() and "границ" in readme.lower()))
    checks.append(("README: глобалы в порядке исходника описаны",
                   "порядке исходника" in readme))
    checks.append(("README: static-буфер возврата описан",
                   "static" in readme and "буфер" in readme))
    for name, ok in checks:
        add("DOC_" + name, "документация/версия", "PASS" if ok else "FAIL",
            "ok" if ok else "утверждение не найдено/не выполнено",
            f"проверка по тексту файлов проекта: {name} = {ok}; "
            f"отсутствующие D: {missing_d}")
    # CHANGELOG: нет ложного обещания VS Code-расширения?
    bad_promise = ("официальное расширение" in readme.lower()
                   or "официального расширения" in readme.lower())
    add("DOC_no_false_vscode", "документация: нет ложного обещания VS Code",
        "FAIL" if bad_promise else "PASS",
        "есть ложное обещание" if bad_promise else "ok",
        "grep по readme.md: официальное расширение = " + str(bad_promise))

    # гигиена
    junk = []
    for dd, _, ffs in os.walk(ROOT):
        # не трогаем tests/_artifacts, qnq/__pycache__, analysis
        rel = os.path.relpath(dd, ROOT)
        if rel.startswith("tests") or rel.startswith("analysis") or rel.startswith("verification"):
            continue
        for ff in ffs:
            if ff.lower().endswith((".c", ".exe", ".obj", ".o")):
                junk.append(os.path.join(rel, ff) if rel != "." else ff)
    hi = [x for x in ("hi.c", "hi.exe") if os.path.isfile(os.path.join(ROOT, x))]
    add("HYG_root_clean", "гигиена: нет .c/.exe в корне и examples/",
        "PASS" if not junk else "FAIL",
        "ok" if not junk else f"найдены артефакты: {junk}",
        f"найдено: {junk}; остатки hi.c/hi.exe: {hi}")
    add("HYG_hi", "гигиена: hi.c/hi.exe удалены",
        "PASS" if not hi else "FAIL",
        "ok" if not hi else f"найдены: {hi}",
        f"hi.c/hi.exe: {hi}")

    # ================= итог =================
    total = len(RESULTS)
    passed = sum(1 for r in RESULTS if r["status"] == "PASS")
    failed = total - passed
    with open(os.path.join(ROOT, "verification", "results.json"), "w", encoding="utf-8") as f:
        json.dump(RESULTS, f, ensure_ascii=False, indent=1)
    print("\n" + "=" * 70)
    print(f"ИТОГО: {passed}/{total} PASS, {failed} FAIL")
    for r in RESULTS:
        if r["status"] != "PASS":
            print(f"  FAIL {r['id']}: {r['detail']}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
