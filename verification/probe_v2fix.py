# -*- coding: utf-8 -*-
"""Перепроверка фиксов B1/B2 QnQ 2.0: list-инвариантность и Connect; в \\-строке."""
import os
import subprocess
import sys
import tempfile

ROOT = r"C:\VS_Projects\QnQ"
PY = sys.executable
COMPILER = os.path.join(ROOT, "qnq_compiler.py")
WORK = os.path.join(tempfile.gettempdir(), "qnq_v2_fixprobe")


def run(name, src, stdin_text=""):
    d = os.path.join(WORK, name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "main.qnq"), "w", encoding="utf-8", newline="\n") as f:
        f.write(src)
    try:
        p = subprocess.run([PY, COMPILER, "main.qnq", "--run", "-q"], cwd=d,
                           input=stdin_text, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60)
    except subprocess.TimeoutExpired:
        print(f"### {name}: TIMEOUT")
        return None
    print(f"### {name}: rc={p.returncode}")
    print(f"    OUT={p.stdout!r}")
    if p.returncode != 0 or p.stderr.strip():
        print(f"    ERR={p.stderr!r}")
    print(f"    has_main_c={('main.c:' in (p.stderr or ''))} has_c_file={os.path.isfile(os.path.join(d,'main.c'))}")
    return p


SUM_N = ('func Sum[arr as list, n as number]; for\n'
         '    Set 0; Total\n    Set 0; I\n'
         '    Repeat I < n; do\n        SetTo; Total = Total + arr{I}\n        SetTo; I = I + 1\n'
         '    Return; Total\n')
MAXOF_N = ('func MaxOf[arr as list, n as number]; for\n'
           '    Set arr{0}; Best\n    Set 1; I\n'
           '    Repeat I < n; do\n'
           '        If arr{I} > Best; do\n            SetTo; Best = arr{I}\n'
           '        SetTo; I = I + 1\n'
           '    Return; Best\n')
AVG_D = ('func Avg[arr as list, n as number]; for\n'
         '    Set 0.0; Total\n    Set 0; I\n'
         '    Repeat I < n; do\n        SetTo; Total = Total + arr{I}\n        SetTo; I = I + 1\n'
         '    Return; Total / n\n')

CASES = {
    # --- B1: репро из отчёта ---
    "B1_repro": ('func F[arr as list]; for\n    Return; arr{0}\n'
                 'Set T[1, 2]; A\nSet U[1.5]; B\nTell; Run; F[A]\nTell; Run; F[B]\n'),
    "B1_reverse": ('func F[arr as list]; for\n    Return; arr{0}\n'
                   'Set U[1.5]; B\nSet T[1, 2]; A\nTell; Run; F[B]\nTell; Run; F[A]\n'),
    "B1_text_number": ('func F[arr as list]; for\n    Return; arr{0}\n'
                       'Set T["x"]; A\nSet U[2]; B\nTell; Run; F[A]\nTell; Run; F[B]\n'),
    # --- смежное: один тип элемента ---
    "list_number_only": SUM_N + 'Set T[1, 2, 3]; A\nTell; Run; Sum[A, Length; A]\n',
    "list_decimal_only": AVG_D + 'Set U[1.5, 2.5]; B\nTell; Run; Avg[B, Length; B]\n',
    "list_number_avg": AVG_D + 'Set T[1, 2]; A\nTell; Run; Avg[A, Length; A]\n',
    "list_maxof_number": MAXOF_N + 'Set T[3, 9, 4]; A\nTell; Run; MaxOf[A, Length; A]\n',
    "list_text_only": ('func F[arr as list]; for\n    Return; arr{0}\n'
                       'Set T["a", "b"]; A\nTell; Run; F[A]\n'),
    "list_no_calls": ('func F[arr as list]; for\n    Return; arr{0}\nTell; 1\n'),
    # --- вложенные вызовы ---
    "nested_ok": (SUM_N + 'func Wrap[arr as list, n as number]; for\n'
                  '    Return; Run; Sum[arr, n]\n'
                  'Set T[1, 2, 3]; A\nTell; Run; Wrap[A, Length; A]\n'),
    "nested_mixed": (SUM_N + 'func Wrap[arr as list, n as number]; for\n'
                     '    Return; Run; Sum[arr, n]\n'
                     'Set T[1, 2]; A\nSet U[1.5]; B\n'
                     'Tell; Run; Wrap[A, Length; A]\nTell; Run; Wrap[B, Length; B]\n'),
    "nested_decimal_ok": (AVG_D + 'func Wrap[arr as list, n as number]; for\n'
                          '    Return; Run; Avg[arr, n]\n'
                          'Set U[1.5, 2.5]; B\nTell; Run; Wrap[B, Length; B]\n'),
    # --- stdlib рядом с list ---
    "stdlib_with_list": ('Connect; "stdlib.qnq"\n' + SUM_N +
                         'Set T[4, 5, 6]; A\nTell; Run; Sum[A, Length; A]\n'
                         'Tell; Run; Max[Run; Sum[A, Length; A], 10]\n'
                         'Tell; Run; Fact[4]\n'),
    # --- B2 ---
    "B2_repro": 'Tell; 1 \\ Connect; "stdlib.qnq"\nTell; Run; Fact[5]\n',
    "B2_repro2": 'Connect; "stdlib.qnq" \\ Tell; Run; Fact[5]\n',
    "B2_line3": 'Tell; 0\nTell; 1 \\ Connect; "stdlib.qnq"\n',
    "connect_normal": 'Connect; "stdlib.qnq"\nTell; Run; Fact[5]\n',
    # --- регрессии анализа типов ---
    "regress_mixed_array": 'Set T[1, "a"]; A\n',
    "regress_wrong_arg": 'func F[a as number]; for\n    Return; a\nRun; F["s"]\n',
    "regress_param_conflict": 'func F[a]; for\n    Return; a\nRun; F[1]\nRun; F["s"]\n',
}


def main():
    for k, src in CASES.items():
        run(k, src)


if __name__ == "__main__":
    main()
