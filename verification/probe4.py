# -*- coding: utf-8 -*-
"""Быстрые точечные пробы (bug hunting), не входят в официальную таблицу."""
import os
import subprocess
import sys
import tempfile

ROOT = r"C:\VS_Projects\QnQ"
PY = sys.executable
COMPILER = os.path.join(ROOT, "qnq_compiler.py")
WORK = os.path.join(tempfile.gettempdir(), "qnq_probe4")


def run(name, src, stdin_text=""):
    d = os.path.join(WORK, name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "main.qnq"), "w", encoding="utf-8", newline="\n") as f:
        f.write(src)
    p = subprocess.run([PY, COMPILER, "main.qnq", "--run", "-q"], cwd=d,
                       input=stdin_text, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    err = p.stderr or ""
    warn = [ln for ln in err.splitlines()
            if ("warning:" in ln) or ("предупреждение:" in ln)
            or ("error:" in ln and "ошибка:" not in ln)]
    tb = "Traceback" in err
    print(f"### {name}: rc={p.returncode} tb={tb} gccwarn={warn}")
    print(f"    out={p.stdout!r}")
    if p.returncode != 0 or tb or warn:
        print(f"    err={err!r}")
    return p


CASES = {
    "p1_self_assign": 'Local "abc" for Script; S\nSet; S = S\nTell; S\n',
    "p2_len_str_param": 'func L[s as str]; for\n    Return; Len; s\nTell; Run: L["abcd"]\n',
    "p3_set_from_str_func": 'func G[]; for\n    Return; "hi"\nLocal "" for Script; S\n'
                            'Set; S = Run: G[]\nTell; S\n',
    "p4_cmp_in_concat": 'Tell; "eq=" + (1 == 1)\n',
    "p5_str_ne": 'Local "a" for Script; A\nLocal "b" for Script; B\n'
                 'If A != B; do\n    Tell; "ne"\n',
    "p6_arr_str_copy": 'Local Tag["x", "y"] for Script; A\nSet; A{0} = A{1}\nTell; A{0}\n',
    "p7_mixed_eq": 'If 1 == 1.0; do\n    Tell; "eq"\n',
    "p8_global_set_in_func": 'Local "a" for Script; G\nfunc F[]; for\n    Set; G = G + "b"\n'
                             'Run: F[]\nTell; G\n',
    "p9_loop_return": 'func F[n as int]; for\n    If n > 0; do\n        Loop n > 0; do\n'
                      '            Return; n\n    Return; 0\n'
                      'Tell; Run: F[3]\nTell; Run: F[0]\n',
    "p10_concat_paren": 'Tell; "x" + (1 + 2)\n',
    "p11_param_double_use": 'func F[s as str]; for\n    Return; s + s\nTell; Run: F["ab"]\n',
    "p12_multi_concat_assign": 'Local "" for Script; S\nSet; S = "a" + "b" + "c"\nTell; S\n',
    "p13_oob_msg": 'Local Tag[1, 2, 3] for Script; A\nTell; A{10}\n',
    "p14_no_include": 'Tell; Run: Fact[5]\n',
    "p15_global_arr_double": 'Local 1.5 for Script; D\nLocal Tag[D] for Script; A\nTell; A{0}\n',
    "p16_len_in_concat": 'Local "" for Script; S\nTell; "len=" + Len; S\n',
    "p17_dyn_valid": 'Local 0 for Script; N\nListen; N\nLocal Tag[1, 2, 3] for Script; A\n'
                     'Tell; A{N}\n',
    "p18_loop_zero": 'Loop 0; do\n    Tell; 1\nTell; "done"\n',
    "p19_return_in_loop_top": 'Loop 1; do\n    Return; 5\nTell; "no"\n',
    "p20_orif": 'If 0; do\n    Tell; "if"\nOrIf 1; do\n    Tell; "orif"\n',
    "p21_global_init_0": 'Local 1 for Script; G\nfunc F[]; for\n    Return; G\n'
                         'Tell; Run: F[]\n',
    "p22_empty_prog_tell": 'Tell; 1\n\n\n',
    "p23_neg_index_dyn": 'Local Tag[1, 2, 3] for Script; A\nLocal -2 for Script; I\n'
                         'Tell; A{I}\n',
    "p24_len_array_expr": 'Local Tag[1, 2, 3] for Script; A\nTell; Len; A + 1\n',
}

if __name__ == "__main__":
    for k, src in CASES.items():
        stdin = "1\n" if k == "p17_dyn_valid" else ""
        run(k, src, stdin)
