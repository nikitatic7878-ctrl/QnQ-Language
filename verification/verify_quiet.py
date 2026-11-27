# -*- coding: utf-8 -*-
"""Проверка доработки `-q` (действительно тихий) и того, что предупреждения/ошибки
не глотаются: QnQ-ошибки, QnQ-предупреждения, рантайм-предупреждения/ошибки,
диагностика gcc. Пишет тесты только в %TEMP%."""
import importlib.util
import json
import os
import sys

spec = importlib.util.spec_from_file_location(
    "vmod", os.path.join(os.path.dirname(os.path.abspath(__file__)), "verify.py"))
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)

add = v.add
RESULTS = v.RESULTS
ROOT = v.ROOT
PY = v.PY
COMPILER = v.COMPILER
run_proc = v.run_proc
make_case_dir = v.make_case_dir
WORK = v.WORK


def case(name, files, args, point, stdin_text="", entry="main.qnq",
         rc=0, stdout=None, stderr_has=(), stderr_absent=(),
         stderr_empty=False, gcc_clean=False):
    d, entry = make_case_dir(name, files, entry)
    p = run_proc([PY, COMPILER, entry] + args, cwd=d, stdin_text=stdin_text)
    out = (p.stdout or "")
    err = (p.stderr or "")
    out_lines = [ln.rstrip() for ln in out.splitlines()]
    problems = []
    if "Traceback" in err:
        problems.append("traceback")
    if p.returncode != rc:
        problems.append(f"rc={p.returncode}, ожидался {rc}")
    if stdout is not None and out_lines != stdout:
        problems.append(f"stdout={out_lines!r}, ожидался {stdout!r}")
    for s in stderr_has:
        if s not in err:
            problems.append(f"stderr не содержит {s!r}")
    for s in stderr_absent:
        if s in err:
            problems.append(f"stderr содержит лишнее {s!r}")
    if stderr_empty and err.strip() != "":
        problems.append(f"stderr не пуст: {err!r}")
    if gcc_clean:
        c_path = os.path.join(d, os.path.splitext(entry)[0] + ".c")
        if os.path.isfile(c_path):
            g_rc, g_out = v.gcc_check(c_path)
            if g_rc != 0 or g_out:
                problems.append(f"gcc: {g_out!r}")
    evidence = (f"cd {d} && python qnq_compiler.py {entry} {' '.join(args)}"
                f" (stdin={stdin_text!r})\nrc={p.returncode}\nstdout:\n{out}"
                f"\nstderr:\n{err}")
    add(name, point, "PASS" if not problems else "FAIL",
        "; ".join(problems) if problems else "ok", evidence)
    return p


def main():
    # 1. -q действительно тихий: успешный --run без служебных сообщений
    case("Q1_run_quiet", {"main.qnq": 'Tell; "ok"\n'}, ["--run", "-q"],
         "-q тихий: --run", stdout=["ok"], stderr_empty=True, gcc_clean=True)
    # 2. -q тихий: --compile
    case("Q2_compile_quiet", {"main.qnq": 'Tell; 1\n'}, ["--compile", "-q"],
         "-q тихий: --compile", stdout=[], stderr_empty=True, gcc_clean=True)
    # 3. без -q служебные сообщения выводятся (поведение не сломано)
    case("Q3_verbose_compile", {"main.qnq": 'Tell; 1\n'}, ["--compile"],
         "без -q: [gcc]/[ok] в stderr", stderr_has=["[gcc]", "[ok]"])
    # 4. QnQ-предупреждение не глотается с -q
    case("Q4_warning_kept",
         {"main.qnq": 'func F[a]; for\n    Return; a\nTell; 1\n'},
         ["--run", "-q"], "QnQ-предупреждение видно с -q", stdout=["1"],
         stderr_has=["предупреждение", "не имеет аннотации"],
         stderr_absent=["[gcc]", "[ok]"])
    # 5. QnQ-ошибка не глотается с -q
    case("Q5_error_kept", {"main.qnq": 'Tell; Undeclared\n'}, ["--run", "-q"],
         "QnQ-ошибка видна с -q", rc=1, stdout=[],
         stderr_has=["ошибка", "не объявлена"], stderr_absent=["[gcc]"])
    # 6. рантайм-предупреждение (обрезка строки) видно с -q
    case("Q6_runtime_warning_kept",
         {"main.qnq": 'Local "' + "a" * 300 + '" for Script; S\nTell; Len; S\n'},
         ["--run", "-q"], "рантайм-предупреждение видно с -q", stdout=["255"],
         stderr_has=["предупреждение", "обрезана"])
    # 7. рантайм-ошибка (деление на ноль) видна с -q
    case("Q7_runtime_error_kept",
         {"main.qnq": 'Local 10 for Script; A\nLocal 0 for Script; Z\nTell; A / Z\n'},
         ["--run", "-q"], "рантайм-ошибка видна с -q", rc=1, stdout=[],
         stderr_has=["деление на ноль"])
    # 8. диагностика gcc не глотается с -q: делаем out.exe каталогом,
    #    чтобы gcc не смог записать исполняемый файл.
    d, entry = make_case_dir("Q8_gcc_error_kept", {"main.qnq": 'Tell; 1\n'})
    os.makedirs(os.path.join(d, "out.exe"), exist_ok=True)
    p = run_proc([PY, COMPILER, "main.qnq", "--compile", "-q", "-o", "out.c"], cwd=d)
    err = p.stderr or ""
    ok8 = (p.returncode == 1 and "сборка завершилась с ошибкой" in err
           and ("error" in err.lower() or "cannot" in err.lower()
                or "Permission" in err)
           and "[gcc]" not in err and "[ok]" not in err and "Traceback" not in err)
    add("Q8_gcc_error_kept", "диагностика gcc видна с -q",
        "PASS" if ok8 else "FAIL",
        "ok" if ok8 else f"rc={p.returncode}, stderr={err[:600]!r}",
        f"out.exe сделан каталогом; rc={p.returncode}\nstdout={p.stdout[:300]!r}"
        f"\nstderr:\n{err[:2000]}")
    # 9. --version не затронут
    d2, _ = make_case_dir("Q9_version", {"main.qnq": 'Tell; 1\n'})
    p = run_proc([PY, COMPILER, "--version"], cwd=d2)
    ok9 = p.returncode == 0 and p.stdout.strip() == "QnQ 1.1" and not p.stderr.strip()
    add("Q9_version", "--version", "PASS" if ok9 else "FAIL",
        "ok" if ok9 else f"rc={p.returncode}, out={p.stdout!r}, err={p.stderr!r}",
        f"rc={p.returncode}\nstdout={p.stdout!r}\nstderr={p.stderr!r}")

    total = len(RESULTS)
    passed = sum(1 for r in RESULTS if r["status"] == "PASS")
    with open(os.path.join(ROOT, "verification", "results_quiet.json"), "w",
              encoding="utf-8") as f:
        json.dump(RESULTS, f, ensure_ascii=False, indent=1)
    print("\n" + "=" * 70)
    print(f"ИТОГО quiet: {passed}/{total} PASS, {total - passed} FAIL")
    for r in RESULTS:
        if r["status"] != "PASS":
            print(f"  FAIL {r['id']}: {r['detail']}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
