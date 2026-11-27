# -*- coding: utf-8 -*-
"""Разведочные пробы QnQ 2.0: изучаем фактическое поведение новых форм и старого синтаксиса."""
import os
import subprocess
import sys
import tempfile

ROOT = r"C:\VS_Projects\QnQ"
PY = sys.executable
COMPILER = os.path.join(ROOT, "qnq_compiler.py")
WORK = os.path.join(tempfile.gettempdir(), "qnq_v2_probe")


def run(name, src, stdin_text=""):
    d = os.path.join(WORK, name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "main.qnq"), "w", encoding="utf-8", newline="\n") as f:
        f.write(src)
    p = subprocess.run([PY, COMPILER, "main.qnq", "--run", "-q"], cwd=d,
                       input=stdin_text, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    print(f"### {name}: rc={p.returncode}")
    print(f"    OUT={p.stdout!r}")
    if p.returncode != 0 or p.stderr.strip():
        print(f"    ERR={p.stderr!r}")
    return p


CASES = {
    "basic_set": 'Set 5; X\nTell; X\nSetTo; X = X + 1\nTell; X\n',
    "array": 'Set T[10, 20, 30]; A\nTell; A{1}\nSetTo; A{2} = 99\nTell; A{2}\nTell; Length; A\n',
    "func_run": 'func Double[x as number]; for\n    Return; x * 2\n'
                'Run; Double[5]\nSet Run; Double[7]; Y\nTell; Y\nTell; Run; Double[3]\n',
    "types_ann": 'func F[a as number, b as decimal, c as text, d as list]; for\n'
                 '    Tell; a\n    Tell; b\n    Tell; c\n    Tell; d{0}\n'
                 'Set T[1,2]; A\nSet "s"; S\nSet 1.5; D\nRun; F[1, 2.5, "x", A]\n'
                 'Tell; S\nTell; D\n',
    "loop_ask_len": 'Set ""; S\nAsk; S\nTell; S\nTell; Length; S\n'
                    'Set 0; I\nRepeat I < 3; do\n    Tell; I\n    SetTo; I = I + 1\n',
    "backslash": 'Set 5; X \\ Tell; X \\ SetTo; X = X + 1 \\ Tell; X\n',
    "backslash_block": 'Set 1; X\nIf X > 0; do\n    Tell; "a" \\ Tell; "b"\n',
    "backslash_hang": 'Tell; 1 \\\nTell; 2\n',
    "backslash_comment": 'Set 5; X \\ Tell; X # хвост\nTell; 9\n',
    "backslash_empty": 'Tell; 1 \\ \\ Tell; 2 \\ \\\n',
    "backslash_run": 'func F[a as number]; for\n    Return; a + 1\n'
                     'Run; F[1] \\ Tell; Length; "abc"\n',
    "backslash_string_bs": 'Tell; "a\\\\b"\n',
    "backslash_string_err": 'Tell; "a\\qb"\n',
    "numbers": 'Tell; .5\nTell; 5.\nTell; 0.5\nTell; 5.0\n',
    "old_local": 'Local 5 for Script; X\n',
    "old_set_semi": 'Set; X = 5\n',
    "old_listen": 'Local 0 for Script; X\nListen; X\n',
    "old_loop": 'Loop 1; do\n    Tell; 1\n',
    "old_len": 'Len; "abc"\n',
    "old_include": 'Include; "stdlib.qnq"\n',
    "old_run_colon": 'Run: Nope[]\n',
    "old_as_int": 'func F[a as int]; for\n    Return; a\n',
    "old_as_double": 'func F[a as double]; for\n    Return; a\n',
    "old_as_str": 'func F[a as str]; for\n    Return; a\n',
    "old_as_array": 'func F[a as Array]; for\n    Return; a{0}\n',
    "diag_types": 'Set ""; S\nSetTo; S = 5\n',
    "diag_array": 'Set T[1,2]; A\nTell; A{5}\n',
    "diag_array2": 'Set T[1,2]; A\nSetTo; A{3} = 1\n',
    "diag_conflict": 'func F[a]; for\n    Return; a\nRun; F[1]\nRun; F["s"]\n',
    "reserved": 'Set 5; Set\n',
    "reserved2": 'Set 5; Tell\n',
    "type_in_msg": 'func F[a as number]; for\n    Return; a\nRun; F["s"]\n',
    "connect": 'Connect; "stdlib.qnq"\nTell; Run; Fact[5]\n',
    "connect_old": 'Connect; "nope.qnq"\n',
}


if __name__ == "__main__":
    for k, src in CASES.items():
        stdin = "hello\n" if k == "loop_ask_len" else ""
        run(k, src, stdin)
