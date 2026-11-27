# -*- coding: utf-8 -*-
"""Разведочные пробы QnQ 2.0, часть 2: `\\`-разделитель, Length;, диагностика типов."""
import os
import subprocess
import sys
import tempfile

ROOT = r"C:\VS_Projects\QnQ"
PY = sys.executable
COMPILER = os.path.join(ROOT, "qnq_compiler.py")
WORK = os.path.join(tempfile.gettempdir(), "qnq_v2_probe2")


def run(name, src, stdin_text=""):
    d = os.path.join(WORK, name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "main.qnq"), "w", encoding="utf-8", newline="\n") as f:
        f.write(src)
    try:
        p = subprocess.run([PY, COMPILER, "main.qnq", "--run", "-q"], cwd=d,
                           input=stdin_text, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=30)
    except subprocess.TimeoutExpired as exc:
        print(f"### {name}: TIMEOUT (>30s)")
        print(f"    OUT={(exc.stdout or b'')[:300]!r}")
        return None
    print(f"### {name}: rc={p.returncode}")
    print(f"    OUT={p.stdout!r}")
    if p.returncode != 0 or p.stderr.strip():
        print(f"    ERR={p.stderr!r}")
    return p


CASES = {
    "bsl_if": 'Set 1; X\nIf X > 0; do\n    Tell; "a" \\ Tell; "b" \\ Set 5; Y \\ Tell; Y\n',
    "bsl_repeat": 'Set 0; I\nRepeat I < 2; do\n    Tell; I \\ SetTo; I = I + 1\n',
    "bsl_error_second": 'Tell; 1 \\ Set 5\n',
    "bsl_old_second": 'Tell; 1 \\ Local 5 for Script; X\n',
    "bsl_leading": '\\ Tell; 1\n',
    "bsl_double": 'Tell; 1 \\\\ Tell; 2\n',
    "bsl_comment_mid": 'Tell; 1 \\ # comment \\ Tell; 2\n',
    "bsl_hash_before": 'Tell; 1 # tail \\ Tell; 2\n',
    "bsl_string_backslash": 'Tell; "a\\\\b" \\ Tell; "c"\n',
    "bsl_tab": 'If 1; do\n\tTell; "a" \\ Tell; "b"\n',
    "bsl_trailing_semi": 'Set 5; X; \\ Tell; X;\n',
    "bsl_run_length": 'Set "abc"; S\nfunc F[n as number]; for\n    Return; n\n'
                      'Set Length; S; N \\ Tell; N \\ Tell; Run; F[Length; S]\n',
    "len_in_if": 'Set "abc"; S\nIf Length; S > 2; do\n    Tell; "long"\n',
    "len_in_arg": 'Set "abcd"; S\nfunc F[n as number]; for\n    Return; n * 2\n'
                  'Tell; Run; F[Length; S]\n',
    "diag_number_arr": 'Set T[1, 2]; A\nfunc F[a as number]; for\n    Return; a\nRun; F[A]\n',
    "diag_list_conflict": 'Set T[1, 2]; A\nSet S["x", "y", "z"]; B\n'
                          'func F[arr as list]; for\n    Return; arr{0}\n'
                          'Tell; Run; F[A]\nTell; Run; F[B]\n',
    "diag_decimal_list": 'Set T[1.5]; A\nSet S[2]; B\nfunc F[arr as list]; for\n'
                         '    Return; arr{0}\nRun; F[A]\nRun; F[B]\n',
    "diag_decimal_to_number": 'Set 1; X\nSetTo; X = 2.5\n',
    "diag_compare_text_num": 'Set "a"; S\nIf S == 1; do\n    Tell; 1\n',
    "diag_cond_text": 'Set "a"; S\nIf S; do\n    Tell; 1\n',
    "diag_cond_decimal": 'Set 1.5; D\nIf D; do\n    Tell; 1\n',
    "diag_return_conflict": 'func F[a as number]; for\n    If a > 0; do\n        Return; 1\n'
                            '    Return; 2.5\n',
    "diag_index_decimal": 'Set T[1, 2]; A\nSet 1.5; I\nTell; A{I}\n',
    "diag_len_list": 'func F[arr as list]; for\n    Tell; Length; arr\n',
    "diag_ask_text_param": 'func F[s as text]; for\n    Ask; s\nRun; F["x"]\n',
    "diag_setto_text_param": 'func F[s as text]; for\n    SetTo; s = "y"\nRun; F["x"]\n',
    "diag_void_expr": 'func V[]; for\n    Return;\nSet Run; V[]; X\n',
    "diag_unknown_var": 'Tell; Undeclared\n',
    "diag_dup_set": 'Set 1; X\nSet 2; X\n',
    "diag_reserved_c": 'Set 5; printf\n',
    "old_set_elem": 'Set; A{0} = 1\n',
    "old_local_array": 'Local T[1, 2] for Script; A\n',
    "unknown_kw": 'Foobar; 1\n',
    "empty_file": '',
    "unclosed_if": 'If 1; do\n    Tell; 1\n',
    "reserved_as_func": 'func Set[]; for\n    Return; 1\n',
    "reserved_as_var_as": 'Set 5; as\n',
    "set_extra_semis": 'Set Run; F[]; X;;\nfunc F[]; for\n    Return; 3\n',
}


if __name__ == "__main__":
    for k, src in CASES.items():
        run(k, src)
