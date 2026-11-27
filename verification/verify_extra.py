# -*- coding: utf-8 -*-
"""Дополнительные (состязательные) проверки QnQ 1.1, помимо D1-D25."""
import json
import os
import sys

# Импорт хелперов из verify.py без запуска main()
import importlib.util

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


def probe(name, src, point, stdin_text="", files=None):
    d, entry = make_case_dir(name, files or {"main.qnq": src})
    p = run_proc([PY, COMPILER, entry, "--run", "-q"], cwd=d, stdin_text=stdin_text)
    print(f"[INFO] {name} ({point})")
    print(f"       rc={p.returncode}")
    print(f"       stdout={ (p.stdout or '')!r}")
    print(f"       stderr={ (p.stderr or '')!r}")
    add(name, point, "INFO",
        f"rc={p.returncode}, stdout={(p.stdout or '')[:300]!r}, "
        f"stderr={(p.stderr or '')[:300]!r}",
        f"rc={p.returncode}\nstdout:\n{p.stdout}\nstderr:\n{p.stderr}")
    return p


def main():
    # ---------- строки / проценты / инъекции ----------
    K("E_percent_tell", 'Tell; "100%"\nTell; "%d %s"\nTell; "a # b"  # комментарий\n',
      "строки: % в Tell и # в строке", stdout=["100%", "%d %s", "a # b"])
    K("E_percent_local", 'Local "50%" for Script; S\nTell; S\n'
                         'Local "a\\"b" for Script; T\nTell; T\n',
      "строки: % и кавычка в Local", stdout=["50%", 'a"b'])
    K("E_inject_string", 'Local "a\\"; system(\\"echo PWNED\\"); //" for Script; S\n'
                         'Tell; S\n',
      "безопасность: C-код внутри строки инертен",
      stdout=['a"; system("echo PWNED"); //'])
    K("E_concat_num", 'Local 5 for Script; N\nTell; "N=" + N\n'
                      'Tell; "D=" + 1.5\nTell; "a" + 1 + "b" + 2\n',
      "строки: конкатенация с числами", stdout=["N=5", "D=1.500000", "a1b2"])
    K("E_set_str_copy", 'Local "abc" for Script; A\nLocal "" for Script; B\n'
                        'Set; B = A\nTell; B\n', "строки: копирование Set;", stdout=["abc"])
    K("E_set_str_expr", 'Local 7 for Script; N\nLocal "" for Script; S\n'
                        'Set; S = "n=" + N\nTell; S\n', "строки: Set; из выражения",
      stdout=["n=7"])
    K("E_empty_tell", 'Tell; ""\n', "строки: Tell; пустой строки", stdout=[""])
    K("E_len_utf8", 'Local "привет" for Script; S\nTell; Len; S\n',
      "строки: Len; в байтах UTF-8", stdout=["12"])

    # ---------- арифметика / сравнения / приоритеты ----------
    K("E_arith", 'Tell; 7 / 2\nTell; -7 / 2\nTell; 7 % 3\n'
                 'Tell; 2 + 3 * 4\nTell; (2 + 3) * 4\n'
                 'Tell; 1.0 + 2\nTell; 3.0 * 2\nTell; -1.5\nTell; +5\n',
      "арифметика: деление/приоритет/унарные",
      stdout=["3", "-3", "1", "14", "20", "3.000000", "6.000000",
              "-1.500000", "5"])
    K("E_cmp_mixed", 'If 1 < 1.5; do\n    Tell; "lt"\nIf "abc" == "abc"; do\n'
                     '    Tell; "eq"\nIf 1 != 2; do\n    Tell; "ne"\n',
      "сравнения: смешанные числовые и строковые", stdout=["lt", "eq", "ne"])
    K("E_cond_double_err", 'If 1.5; do\n    Tell; 1\n',
      "семантика: условие double — ошибка", mode="err",
      stderr_contains=["условие должно иметь тип int"])
    K("E_cond_str_err", 'If "a"; do\n    Tell; 1\n',
      "семантика: условие str — ошибка", mode="err",
      stderr_contains=["условие должно иметь тип int"])
    K("E_chain_cmp_err", 'If 1 < 2 < 3; do\n    Tell; 1\n',
      "семантика: цепочечное сравнение — ошибка", mode="err",
      stderr_contains=["ошибка"])

    # ---------- массивы ----------
    K("E_len_array", 'Local Tag[1, 2, 3] for Script; A\nTell; Len; A\n'
                     'Local Tag["ab", "c"] for Script; B\nTell; Len; B\n'
                     'Tell; B{0}\n',
      "массивы: Len; и строковые элементы", stdout=["3", "2", "ab"])
    K("E_arr_str_set", 'Local Tag["a", "b"] for Script; A\nSet; A{0} = "z"\n'
                       'Tell; A{0}\n', "массивы: Set; строкового элемента", stdout=["z"])
    K("E_arr_int_set_double", 'Local Tag[1, 2] for Script; A\nSet; A{0} = 2.5\n',
      "массивы: double в int-массив — ошибка", mode="err",
      stderr_contains=["несовместимый тип"])
    K("E_arr_double", 'Local Tag[1, 2.5] for Script; A\nTell; A{0}\nTell; A{1}\n',
      "массивы: смешанный числовой → double", stdout=["1.000000", "2.500000"])
    K("E_arr_param", 'func F[arr as Array]; for\n    Set; arr{0} = 9\n'
                     'Local Tag[1, 2, 3] for Script; A\nRun: F[A]\nTell; A{0}\n',
      "массивы: передача в функцию и запись", stdout=["9"])
    K("E_arr_param_len", 'func F[arr as Array]; for\n    Tell; Len; arr\n',
      "массивы: Len; от массива-параметра — ошибка", mode="err",
      stderr_contains=["массива-параметра"])
    K("E_arr_const_expr", 'Local Tag[10, 20, 30] for Script; A\nTell; A{1 + 1}\n',
      "массивы: индекс-выражение", stdout=["30"])
    K("E_arr_dyn_expr_oob", 'Local Tag[10, 20, 30] for Script; A\nTell; A{1 + 3}\n',
      "массивы: динамический OOB из выражения", mode="runerr",
      stderr_contains=["за границами массива"])
    K("E_arr_neg_const", 'Local Tag[10, 20, 30] for Script; A\nTell; A{-1}\n',
      "массивы: отрицательный константный индекс — ошибка", mode="err",
      stderr_contains=["за границами массива"])

    # ---------- функции / области видимости / возврат ----------
    K("E_func_forward", 'Tell; Run: F[]\nfunc F[]; for\n    Return; 1\n',
      "функции: вызов до объявления", stdout=["1"])
    K("E_func_stmt_nonvoid", 'func F[]; for\n    Return; 1\nRun: F[]\nTell; "ok"\n',
      "функции: вызов не-void как инструкция", stdout=["ok"])
    K("E_func_void_stmt", 'func V[]; for\n    Tell; "v"\nRun: V[]\n',
      "функции: void-вызов", stdout=["v"])
    K("E_func_recursion", 'func F[n as int]; for\n'
                          '    If n <= 1; do\n        Return; 1\n'
                          '    Return; n * Run: F[n - 1]\n'
                          'Tell; Run: F[5]\n', "функции: рекурсия", stdout=["120"])
    K("E_func_return_in_loop", 'func F[n as int]; for\n'
                               '    Local 0 for Script; I\n'
                               '    Loop I < n; do\n        Return; I\n'
                               '    Return; -1\n'
                               'Tell; Run: F[3]\nTell; Run: F[0]\n',
      "функции: Return внутри Loop", stdout=["0", "-1"])
    K("E_func_loop_no_return", 'func F[n as int]; for\n'
                               '    Local 0 for Script; I\n'
                               '    Loop I < n; do\n        Return; 1\n',
      "функции: Return только в Loop — не все пути", mode="err",
      stderr_contains=["должна возвращать значение"])
    K("E_func_if_all_returns", 'func F[a as int]; for\n'
                               '    If a > 0; do\n        Return; 1\n'
                               '    Or; do\n        Return; 0\n'
                               'Tell; Run: F[5]\nTell; Run: F[-1]\n',
      "функции: все ветки If возвращают", stdout=["1", "0"])
    K("E_func_global", 'Local 1 for Script; G\nfunc Inc[]; for\n'
                       '    Set; G = G + 1\nRun: Inc[]\nTell; G\n',
      "функции: запись глобала из функции", stdout=["2"])
    K("E_func_void_tell", 'func V[]; for\n    Return;\nTell; Run: V[]\n',
      "функции: void в Tell — ошибка", mode="err", stderr_contains=["void"])
    K("E_func_bad_annot", 'func F[a as float]; for\n    Return; a\n',
      "функции: неизвестная аннотация", mode="err",
      stderr_contains=["неизвестный тип параметра"])
    K("E_func_param_conflict", 'func F[a]; for\n    Return; a\n'
                                'Run: F[1]\nRun: F["s"]\n',
      "функции: конфликт типов параметра", mode="err",
      stderr_contains=["конфликт типов параметров"])
    K("E_func_name_conflict", 'func F[]; for\n    Return; 1\nLocal 5 for Script; F\n',
      "функции: имя функции и переменной", mode="err", stderr_contains=["ошибка"])
    K("E_func_dup", 'func F[]; for\n    Return; 1\nfunc F[]; for\n    Return; 2\n',
      "функции: повторное объявление", mode="err",
      stderr_contains=["уже объявлена"])
    K("E_param_shadow_local", 'func F[a as int]; for\n    Local 2 for Script; a\n',
      "функции: Local с именем параметра", mode="err",
      stderr_contains=["уже объявлен"])
    K("E_reserved_strlen", 'Local 5 for Script; strlen\n',
      "имена: зарезервированная strlen", mode="err",
      stderr_contains=["зарезервированное имя"])
    K("E_reserved_malloc", 'Local 5 for Script; malloc\n',
      "имена: зарезервированная malloc", mode="err",
      stderr_contains=["зарезервированное имя"])
    K("E_cyrillic_var", 'Local 5 for Script; Имя\n',
      "имена: кириллический идентификатор — ошибка", mode="err",
      stderr_contains=["ошибка"])

    # ---------- прочие конструкции ----------
    K("E_loop_sum", 'Local 0 for Script; I\nLocal 0 for Script; S\n'
                    'Loop I < 5; do\n    Set; S = S + I\n    Set; I = I + 1\n'
                    'Tell; S\n', "Loop: сумма", stdout=["10"])
    K("E_orif_after_or", 'If 1; do\n    Tell; 1\nOr; do\n    Tell; 2\n'
                         'OrIf 1; do\n    Tell; 3\n',
      "If/Or: OrIf после Or — ошибка", mode="err",
      stderr_contains=["после Or"])
    K("E_scope_branch_leak", 'If 0; do\n    Local 5 for Script; X\nOr; do\n    Tell; X\n',
      "области: переменная ветки не видна в Or;", mode="err",
      stderr_contains=["не объявлена"])
    K("E_tell_missing", 'Tell;\n', "синтаксис: Tell; без выражения", mode="err",
      stderr_contains=["неверный синтаксис"])
    K("E_set_missing_eq", 'Local 1 for Script; X\nSet; X 5\n',
      "синтаксис: Set; без =", mode="err", stderr_contains=["ожидался знак"])
    K("E_local_no_name", 'Local 5 for Script\n', "синтаксис: Local без имени",
      mode="err", stderr_contains=["неверный синтаксис"])
    K("E_run_expr_nested", 'func F[a as int]; for\n    Return; a * 2\n'
                           'Tell; Run: F[Run: F[3]]\n',
      "Run: вложенный в выражение", stdout=["12"])
    K("E_run_unknown_expr", 'Local Run: Nope[] for Script; X\n',
      "Run: неизвестной функции в выражении", mode="err",
      stderr_contains=["не объявлена"])

    # ---------- ввод ----------
    K("E_listen_double", 'Local 0.0 for Script; D\nListen; D\nTell; D\n',
      "ввод: double", stdin="2.5\n", stdout=["2.500000"])
    K("E_listen_arr_double", 'Local Tag[0.0, 0.0] for Script; A\nListen; A{1}\nTell; A{1}\n',
      "ввод: double в элемент массива", stdin="3.5\n", stdout=["3.500000"])
    K("E_listen_long_input", 'Local "x" for Script; S\nLocal "x" for Script; T\n'
                             'Listen; S\nListen; T\nTell; Len; S\nTell; T\n',
      "ввод: длинная строка обрезается и не ломает следующий ввод",
      stdin="y" * 300 + "\nok\n", stdout=["255", "ok"],
      stderr_contains=["строка ввода обрезана"])
    K("E_long_tell", 'Tell; "' + "z" * 300 + '"\n',
      "строки: Tell длинного литерала не обрезается", stdout=["z" * 300])

    # ---------- include ----------
    files = {"main.qnq": ""}
    for i in range(1, 71):
        if i == 70:
            files[f"f{i}.qnq"] = 'Tell; 1\n'
        else:
            files[f"f{i}.qnq"] = f'Include; "f{i + 1}.qnq"\n'
    files["main.qnq"] = 'Include; "f1.qnq"\n'
    ev("E_inc_depth", files, "Include;: слишком глубокая вложенность",
       mode="err", stderr_contains=["слишком глубокая"])

    # ---------- BOM / CRLF / без перевода строки ----------
    def raw_case(name, point, data, stdout):
        d, entry = make_case_dir(name, {"main.qnq": ""})
        with open(os.path.join(d, "main.qnq"), "wb") as f:
            f.write(data)
        p = run_proc([PY, COMPILER, entry, "--run", "-q"], cwd=d)
        out_lines = [ln.rstrip() for ln in (p.stdout or "").splitlines()]
        ok = p.returncode == 0 and out_lines == stdout and not traceback_in(p.stderr)
        add(name, point, "PASS" if ok else "FAIL",
            "ok" if ok else f"rc={p.returncode}, stdout={out_lines!r}, stderr={(p.stderr or '')[:300]!r}",
            f"rc={p.returncode}\nstdout:\n{p.stdout}\nstderr:\n{p.stderr}")

    raw_case("E_bom", "кодировка: UTF-8 BOM",
             b'\xef\xbb\xbfTell; 1\n', ["1"])
    raw_case("E_crlf", "кодировка: CRLF",
             b'Tell; 1\r\nTell; 2\r\n', ["1", "2"])
    raw_case("E_no_final_newline", "кодировка: без финального перевода строки",
             b'Tell; 42', ["42"])

    # ---------- CLI help ----------
    d, entry = make_case_dir("E_help", {"main.qnq": 'Tell; 1\n'})
    p = run_proc([PY, COMPILER, "--help"], cwd=d)
    ok = p.returncode == 0 and "usage" in (p.stdout or "").lower() and not traceback_in(p.stderr)
    add("E_help", "CLI: --help", "PASS" if ok else "FAIL",
        "ok" if ok else f"rc={p.returncode}, out={(p.stdout or '')[:200]!r}",
        f"rc={p.returncode}\nstdout:\n{p.stdout[:1000]}\nstderr:\n{p.stderr[:300]}")

    # ---------- спорные / резервные наблюдения (INFO) ----------
    probe("P_global_before_local", 'Tell; G\nLocal 5 for Script; G\n',
          "СПОРНО: использование глобала до его Local в main (спека §4.14 = ошибка)")
    probe("P_func_before_global", 'func F[]; for\n    Return; G\n'
                                  'Local 5 for Script; G\nTell; Run: F[]\n',
          "СПОРНО: функция видит глобал, объявленный ниже (спека §4.14)")
    probe("P_return_double_main", 'Tell; "x"\nReturn; 1.5\n',
          "СПОРНО: Return; double в main (спека §15: int)")
    probe("P_return_str_main", 'Return; "x"\n',
          "СПОРНО: Return; строки в main (спека §15: int)")
    probe("P_return_in_if_top", 'If 1; do\n    Return; 3\nTell; "no"\n',
          "СПОРНО: Return; внутри If верхнего уровня main")

    total = len(RESULTS)
    passed = sum(1 for r in RESULTS if r["status"] == "PASS")
    with open(os.path.join(ROOT, "verification", "results_extra.json"), "w",
              encoding="utf-8") as f:
        json.dump(RESULTS, f, ensure_ascii=False, indent=1)
    print("\n" + "=" * 70)
    print(f"ИТОГО extra: {passed}/{total} PASS, {total - passed} не-PASS")
    for r in RESULTS:
        if r["status"] != "PASS":
            print(f"  {r['status']} {r['id']}: {r['detail']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
