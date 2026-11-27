# -*- coding: utf-8 -*-
"""Четвёртая волна: границы буфера, тени, пути с пробелами, кириллический ввод."""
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
traceback_in = v.traceback_in


def main():
    # ---------- границы буфера 255/256 ----------
    K("B_255", 'Local "' + "a" * 255 + '" for Script; S\nTell; Len; S\n',
      "границы: ровно 255 символов — без обрезки", stdout=["255"])
    K("B_256", 'Local "' + "a" * 256 + '" for Script; S\nTell; Len; S\n',
      "границы: 256 символов — warning", stdout=["255"],
      stderr_contains=["обрезана до 255"])
    K("B_concat_256",
      'Local "' + "a" * 200 + '" for Script; A\nLocal A + "' + "b" * 100 + '" for Script; B\n'
      'Tell; Len; B\n', "границы: конкатенация >255 — warning", stdout=["255"],
      stderr_contains=["обрезана до 255"])

    # ---------- предупреждение о неаннотированном параметре ----------
    K("B_unannotated_param", 'func F[a]; for\n    Return; a\nTell; 1\n',
      "функции: параметр без аннотации без вызовов (warning, не ошибка)", stdout=["1"],
      stderr_contains=["не имеет аннотации"])

    # ---------- затенение глобала ----------
    K("B_shadow_global",
      'Local 5 for Script; X\nfunc F[]; for\n    Local 1 for Script; X\n'
      '    Return; X\nTell; Run: F[]\nTell; X\n',
      "области: локальная переменная затеняет глобал", stdout=["1", "5"])
    K("B_set_non_array_index", 'Local 5 for Script; A\nSet; A{0} = 1\n',
      "семантика: индекс у не-массива", mode="err",
      stderr_contains=["не является массивом"])

    # ---------- Run: в условии ----------
    K("B_run_in_if",
      'func F[]; for\n    Return; 1\nIf Run: F[] > 0; do\n    Tell; "pos"\n',
      "Run: внутри условия If", stdout=["pos"])

    # ---------- кириллический ввод ----------
    K("B_cyrillic_input",
      'Local "" for Script; S\nListen; S\nTell; S\nTell; Len; S\n',
      "ввод: кириллица UTF-8", stdin="Привет\n", stdout=["Привет", "12"])
    K("B_input_leading_spaces",
      'Local "" for Script; S\nListen; S\nTell; S\n',
      "ввод: ведущие пробелы сохраняются", stdin="  hi\n", stdout=["  hi"])
    K("B_int_trailing_spaces", 'Local 0 for Script; N\nListen; N\nTell; N\n',
      "ввод: int с хвостовыми пробелами", stdin="42   \n", stdout=["42"])
    K("B_int_garbage", 'Local 0 for Script; N\nListen; N\n',
      "ввод: int с мусором — ошибка", mode="runerr", stdin="42abc\n",
      stderr_contains=["некорректный ввод"])
    K("B_double_bad", 'Local 0.0 for Script; D\nListen; D\n',
      "ввод: double с мусором — ошибка", mode="runerr", stdin="abc\n",
      stderr_contains=["ожидалось вещественное число"])

    # ---------- CLI: относительный -o, файл с пробелом, оба флага ----------
    d, entry = make_case_dir("B_cli_rel_out", {"main.qnq": 'Tell; 3\n'})
    p = run_proc([PY, COMPILER, "main.qnq", "-q", "-o", "rel_out.c"], cwd=d)
    ok = (p.returncode == 0 and os.path.isfile(os.path.join(d, "rel_out.c"))
          and not traceback_in(p.stderr))
    add("B_cli_rel_out", "CLI: относительный -o", "PASS" if ok else "FAIL",
        "ok" if ok else f"rc={p.returncode}, err={(p.stderr or '')[:300]!r}",
        f"rc={p.returncode}\nstderr={(p.stderr or '')[:500]}")

    d, entry = make_case_dir("B_cli_space_name", {"my prog.qnq": 'Tell; "space"\n'})
    p = run_proc([PY, COMPILER, "my prog.qnq", "--run", "-q"], cwd=d)
    ok = (p.returncode == 0 and "space" in (p.stdout or "")
          and not traceback_in(p.stderr))
    add("B_cli_space_name", "CLI: путь с пробелом", "PASS" if ok else "FAIL",
        "ok" if ok else f"rc={p.returncode}, out={(p.stdout or '')[:200]!r}",
        f"rc={p.returncode}\nstdout={p.stdout!r}\nstderr={(p.stderr or '')[:500]}")

    d, entry = make_case_dir("B_cli_both", {"main.qnq": 'Tell; 4\n'})
    p = run_proc([PY, COMPILER, "main.qnq", "-q", "--compile", "--run"], cwd=d)
    ok = (p.returncode == 0 and "4" in (p.stdout or "")
          and os.path.isfile(os.path.join(d, "main.exe"))
          and not traceback_in(p.stderr))
    add("B_cli_both", "CLI: --compile --run вместе", "PASS" if ok else "FAIL",
        "ok" if ok else f"rc={p.returncode}, out={(p.stdout or '')[:100]!r}",
        f"rc={p.returncode}\nstdout={p.stdout!r}\nstderr={(p.stderr or '')[:500]}")

    total = len(RESULTS)
    passed = sum(1 for r in RESULTS if r["status"] == "PASS")
    with open(os.path.join(ROOT, "verification", "results_extra3.json"), "w",
              encoding="utf-8") as f:
        json.dump(RESULTS, f, ensure_ascii=False, indent=1)
    print("\n" + "=" * 70)
    print(f"ИТОГО extra3: {passed}/{total} PASS, {total - passed} FAIL")
    for r in RESULTS:
        if r["status"] != "PASS":
            print(f"  FAIL {r['id']}: {r['detail']}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
