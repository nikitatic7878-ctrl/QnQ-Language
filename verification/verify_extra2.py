# -*- coding: utf-8 -*-
"""Третья волна состязательных проверок QnQ 1.1: предупреждения gcc,
строковые функции, глобальные массивы, массивы-параметры, CLI --compile."""
import importlib.util
import json
import os
import sys

spec = importlib.util.spec_from_file_location(
    "vmod", os.path.join(os.path.dirname(os.path.abspath(__file__)), "verify.py"))
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)

K = v.K
ev = v.ev
add = v.add
RESULTS = v.RESULTS
WORK = v.WORK
ROOT = v.ROOT
PY = v.PY
COMPILER = v.COMPILER
run_proc = v.run_proc
make_case_dir = v.make_case_dir
gcc_check = v.gcc_check
traceback_in = v.traceback_in


def main():
    # ---------- gcc -Wall -Wextra: неиспользуемые сущности ----------
    K("G_unused_local", 'Local 5 for Script; Unused\nTell; 1\n',
      "gcc: неиспользуемая локальная", stdout=["1"])
    K("G_unused_param", 'func F[a as int]; for\n    Return; 1\nTell; Run: F[5]\n',
      "gcc: неиспользуемый параметр", stdout=["1"])
    K("G_set_not_used", 'Local 0 for Script; I\nSet; I = 1\nTell; 2\n',
      "gcc: set-but-not-used", stdout=["2"])
    K("G_unused_str", 'Local "abc" for Script; S\nTell; 1\n',
      "gcc: неиспользуемая строка", stdout=["1"])
    K("G_unused_arr", 'Local Tag[1, 2] for Script; A\nTell; 1\n',
      "gcc: неиспользуемый массив", stdout=["1"])
    K("G_unused_double", 'Local 1.5 for Script; D\nTell; 1\n',
      "gcc: неиспользуемый double", stdout=["1"])
    K("G_unused_func", 'func F[]; for\n    Return; "x"\nTell; 1\n',
      "gcc: неиспользуемая функция со строковым возвратом", stdout=["1"])
    K("G_sibling_branches",
      'If 1; do\n    Local 1 for Script; X\n    Tell; X\nOr; do\n'
      '    Local 2 for Script; X\n    Tell; X\n',
      "gcc: одинаковые имена в соседних ветках", stdout=["1"])
    K("G_loop_local",
      'Local 0 for Script; I\nLoop I < 3; do\n    Local I * 10 for Script; V\n'
      '    Tell; V\n    Set; I = I + 1\n',
      "gcc: локальная в теле Loop", stdout=["0", "10", "20"])
    K("G_global_str_concat",
      'Local "a" for Script; A\nLocal A + "b" for Script; B\nTell; B\n',
      "gcc: глобальная строка через конкатенацию", stdout=["ab"])
    K("G_many_concat",
      'Tell; "a" + "b" + "c" + "d" + "e" + "f" + "g" + "h"\n',
      "gcc: длинная цепочка конкатенаций", stdout=["abcdefgh"])

    # ---------- строковые функции ----------
    K("S_func_str_param_return",
      'func Greet[n as str]; for\n    Return; "Hi, " + n\n'
      'Tell; Run: Greet["Bob"]\n', "строки: str-параметр и возврат строки",
      stdout=["Hi, Bob"])
    K("S_func_str_return_local",
      'func F[]; for\n    Return; "hello"\n'
      'Local Run: F[] for Script; A\nTell; A\n', "строки: возврат строки в Local",
      stdout=["hello"])
    K("S_str_return_unused", 'func F[]; for\n    Return; "x"\nRun: F[]\nTell; 2\n',
      "функции: результат строковой функции отброшен", stdout=["2"])
    K("S_branch_returns_string",
      'func F[a as int]; for\n    If a > 0; do\n        Return; "pos"\n'
      '    Or; do\n        Return; "neg"\n'
      'Tell; Run: F[1]\nTell; Run: F[-1]\n',
      "функции: строковый возврат из веток", stdout=["pos", "neg"])

    # ---------- глобальные массивы ----------
    K("S_global_double_array",
      'Local 1.5 for Script; D\nLocal Tag[D, D * 2] for Script; A\n'
      'Tell; A{0}\nTell; A{1}\n', "глобальный double-массив с выражениями",
      stdout=["1.500000", "3.000000"])
    K("S_global_str_array",
      'Local "x" for Script; G\nLocal Tag[G, "y"] for Script; A\n'
      'Tell; A{0}\nTell; A{1}\n', "глобальный str-массив с выражениями",
      stdout=["x", "y"])
    K("S_len_global_array", 'Local Tag[1, 2, 3, 4] for Script; A\nTell; Len; A\n',
      "массивы: Len; глобального массива", stdout=["4"])

    # ---------- массивы-параметры ----------
    K("S_arr_param_double",
      'func F[arr as Array]; for\n    Return; arr{0}\n'
      'Local Tag[1.5, 2.5] for Script; A\nTell; Run: F[A]\n',
      "параметры: вывод double-элемента", stdout=["1.500000"])
    K("S_arr_param_str",
      'func F[arr as Array]; for\n    Return; arr{0}\n'
      'Local Tag["a", "b"] for Script; A\nTell; Run: F[A]\n',
      "параметры: вывод str-элемента", stdout=["a"])
    K("S_arr_param_conflict",
      'func F[arr as Array]; for\n    Return; arr{0}\n'
      'Local Tag[1, 2] for Script; A\nLocal Tag["a", "b"] for Script; B\n'
      'Tell; Run: F[A]\nTell; Run: F[B]\n',
      "параметры: конфликт типа элемента массива", mode="err",
      stderr_contains=["конфликт"])
    K("S_arr_to_int_param",
      'func F[a as int]; for\n    Return; a\n'
      'Local Tag[1, 2] for Script; A\nRun: F[A]\n',
      "параметры: массив в int-параметр — ошибка", mode="err",
      stderr_contains=["несовместимый тип аргумента"])
    K("S_scalar_to_array_param",
      'func F[arr as Array]; for\n    Tell; arr{0}\nRun: F[5]\n',
      "параметры: скаляр в Array-параметр — ошибка", mode="err",
      stderr_contains=["несовместимый тип аргумента"])
    K("S_listen_into_int_param",
      'func F[a as int]; for\n    Listen; a\nRun: F[5]\n',
      "ввод: Listen; в int-параметр — ошибка", mode="err",
      stderr_contains=["нельзя вводить значение в параметр"])

    # ---------- OOB запись / ввод ----------
    K("S_dyn_oob_write",
      'Local Tag[1, 2, 3] for Script; A\nLocal 5 for Script; I\nSet; A{I} = 1\n',
      "массивы: динамический OOB при Set;", mode="runerr",
      stderr_contains=["за границами массива"])
    K("S_listen_oob",
      'Local Tag[0, 0, 0] for Script; A\nLocal 5 for Script; I\nListen; A{I}\n',
      "массивы: динамический OOB при Listen;", mode="runerr",
      stderr_contains=["за границами массива"])

    # ---------- include: stdlib-диамант, вложенные относительные пути ----------
    ev("S_inc_stdlib_diamond", {
        "main.qnq": 'Include; "lib1.qnq"\nInclude; "lib2.qnq"\n'
                    'Tell; Run: One[]\nTell; Run: Two[]\n',
        "lib1.qnq": 'Include; "stdlib.qnq"\nfunc One[]; for\n    Return; Run: Fact[4]\n',
        "lib2.qnq": 'Include; "stdlib.qnq"\nfunc Two[]; for\n    Return; Run: Max[2, 9]\n',
    }, "include: stdlib в диаманте", stdout=["24", "9"])
    ev("S_inc_nested_relative", {
        "main.qnq": 'Include; "sub/a.qnq"\nTell; 1\n',
        "sub/a.qnq": 'Include; "b.qnq"\n',
        "sub/b.qnq": 'Tell; 2\n',
    }, "include: относительный путь из подкаталога", stdout=["2", "1"])
    ev("S_inc_nested_error_line", {
        "main.qnq": 'Include; "sub/a.qnq"\n',
        "sub/a.qnq": 'Include; "b.qnq"\n',
        "sub/b.qnq": '# строка 1\nTell; Undeclared\n',
    }, "include: номер строки во вложенном файле", mode="err",
        stderr_contains=["b.qnq:2"])
    ev("S_inc_semicolon", {
        "main.qnq": 'Include; "lib.qnq";\nTell; Run: L[]\n',
        "lib.qnq": 'func L[]; for\n    Return; 3\n',
    }, "include: завершающая ; в Include;", stdout=["3"])
    K("S_comment_after_include", '# Include; "nope.qnq"\nTell; 1\n',
      "include: закомментированный Include;", stdout=["1"])
    K("S_quoted_hash", 'Tell; "say \\"#\\""\n', "строки: # внутри кавычек",
      stdout=['say "#"'])

    # ---------- CLI --compile / ошибка записи ----------
    d, entry = make_case_dir("S_cli_compile", {"main.qnq": 'Tell; "ok"\n'})
    c_out = os.path.join(d, "out", "prog.c")
    os.makedirs(os.path.dirname(c_out), exist_ok=True)
    p = run_proc([PY, COMPILER, "main.qnq", "-q", "-o", c_out, "--compile"], cwd=d)
    exe = os.path.splitext(c_out)[0] + ".exe"
    ok = (p.returncode == 0 and os.path.isfile(c_out) and os.path.isfile(exe)
          and not traceback_in(p.stderr))
    run_out = ""
    if ok:
        rp = run_proc([exe], cwd=d)
        run_out = rp.stdout
        ok = rp.returncode == 0 and "ok" in rp.stdout
    add("S_cli_compile", "CLI --compile -o", "PASS" if ok else "FAIL",
        "ok" if ok else f"rc={p.returncode}, c={os.path.isfile(c_out)}, exe={os.path.isfile(exe)}",
        f"rc={p.returncode}\nstdout={p.stdout[:300]!r}\nstderr={p.stderr[:500]!r}\nexe stdout={run_out!r}")

    d, entry = make_case_dir("S_cli_bad_out", {"main.qnq": 'Tell; 1\n'})
    bad = os.path.join(d, "no_such_dir_xyz", "out.c")
    p = run_proc([PY, COMPILER, "main.qnq", "-q", "-o", bad], cwd=d)
    ok = p.returncode == 1 and "не удалось записать" in p.stderr and not traceback_in(p.stderr)
    add("S_cli_bad_out", "CLI: -o в несуществующий каталог", "PASS" if ok else "FAIL",
        "ok" if ok else f"rc={p.returncode}, err={p.stderr[:300]!r}",
        f"rc={p.returncode}\nstderr={p.stderr[:500]}")

    # ---------- семантика типов ----------
    K("S_set_str_from_int", 'Local "" for Script; S\nSet; S = 5\n',
      "семантика: int в str без конкатенации — ошибка", mode="err",
      stderr_contains=["несовместимый тип"])
    K("S_tell_double_first", 'Tell; 1.5 + "x"\n',
      "строки: double слева от конкатенации", stdout=["1.500000x"])
    K("S_tell_int_first", 'Tell; 5 + "x"\n',
      "строки: int слева от конкатенации", stdout=["5x"])

    total = len(RESULTS)
    passed = sum(1 for r in RESULTS if r["status"] == "PASS")
    with open(os.path.join(ROOT, "verification", "results_extra2.json"), "w",
              encoding="utf-8") as f:
        json.dump(RESULTS, f, ensure_ascii=False, indent=1)
    print("\n" + "=" * 70)
    print(f"ИТОГО extra2: {passed}/{total} PASS, {total - passed} FAIL")
    for r in RESULTS:
        if r["status"] != "PASS":
            print(f"  FAIL {r['id']}: {r['detail']}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
