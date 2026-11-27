# -*- coding: utf-8 -*-
"""Разведочные пробы QnQ 2.0, часть 3: list-параметры, старый синтаксис, SetTo, резерв."""
import os
import subprocess
import sys
import tempfile

ROOT = r"C:\VS_Projects\QnQ"
PY = sys.executable
COMPILER = os.path.join(ROOT, "qnq_compiler.py")
WORK = os.path.join(tempfile.gettempdir(), "qnq_v2_probe3")


def run(name, src, stdin_text=""):
    d = os.path.join(WORK, name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "main.qnq"), "w", encoding="utf-8", newline="\n") as f:
        f.write(src)
    try:
        p = subprocess.run([PY, COMPILER, "main.qnq", "--run", "-q"], cwd=d,
                           input=stdin_text, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=30)
    except subprocess.TimeoutExpired:
        print(f"### {name}: TIMEOUT")
        return None
    print(f"### {name}: rc={p.returncode}")
    print(f"    OUT={p.stdout!r}")
    if p.returncode != 0 or p.stderr.strip():
        print(f"    ERR={p.stderr!r}")
    return p


FUNC = 'func F[arr as list]; for\n    Return; arr{0}\n'

CASES = {
    # ---- list-параметры, разные порядки вызовов ----
    "list_num_then_dec": FUNC + 'Set T[1, 2]; A\nSet U[1.5]; B\nTell; Run; F[A]\nTell; Run; F[B]\n',
    "list_dec_then_num": FUNC + 'Set T[1.5]; A\nSet U[2]; B\nTell; Run; F[A]\nTell; Run; F[B]\n',
    "list_text_then_num": FUNC + 'Set T["x"]; A\nSet U[2]; B\nTell; Run; F[A]\nTell; Run; F[B]\n',
    "list_num_then_text": FUNC + 'Set T[2]; A\nSet U["x"]; B\nTell; Run; F[A]\nTell; Run; F[B]\n',
    "list_dec_only": FUNC + 'Set T[1.5, 2.5]; A\nTell; Run; F[A]\n',
    "list_num_only": FUNC + 'Set T[1, 2]; A\nTell; Run; F[A]\n',
    "list_text_only": FUNC + 'Set T["a", "b"]; A\nTell; Run; F[A]\n',
    "list_no_calls": 'func F[arr as list]; for\n    Tell; arr{0}\nTell; 1\n',
    # ---- старый синтаксис, изолированно ----
    "old_Listen_only": 'Listen; X\n',
    "old_Loop_indent": 'If 1; do\n    Loop 1; do\n        Tell; 1\n',
    "old_SetSemi_line3": '# comment\n\nSet; X = 5\n',
    "old_as_int_line3": 'func F[a as number]; for\n    Return; a\nfunc G[b as int]; for\n    Return; b\n',
    "old_run_in_expr": 'Tell; Run: Max[1, 2]\n',
    "old_len_in_expr": 'Set "abc"; S\nTell; Len; S\n',
    "old_include_line2": '# comment\nInclude; "stdlib.qnq"\n',
    # ---- SetTo разбор ----
    "setto_cmp_expr": 'Set 0; X\nSetTo; X = 1 == 1\nTell; X\n',
    "setto_ge_expr": 'Set 0; X\nSet 2; Y\nSetTo; X = Y >= 2\nTell; X\n',
    "setto_elem": 'Set T[1, 2]; A\nSetTo; A{0} = 7\nTell; A{0}\n',
    "setto_nospace": 'Set 0; X\nSetTo;X=5\nTell; X\n',
    "setto_array_too": 'Set T[1, 2]; A\nSetTo; A = A\n',
    # ---- Set: хвостовые ; ----
    "set_one_trailing": 'Set 5; X;\nTell; X;\n',
    "set_run_trailing": 'func F[]; for\n    Return; 3\nSet Run; F[]; X;\nTell; X;\n',
    "set_nested_run": 'func Fact[n as number]; for\n    If n <= 1; do\n        Return; 1\n'
                      '    Return; n * Run; Fact[n - 1]\n'
                      'func Max[a as number, b as number]; for\n    If a > b; do\n        Return; a\n'
                      '    Return; b\nSet Run; Max[Run; Fact[3], 2]; X\nTell; X\n',
    # ---- Connect в сегменте ----
    "connect_midline": 'Tell; 1 \\ Connect; "stdlib.qnq"\n',
    # ---- резерв: все ключевые слова 2.0 как имена ----
    "reserved_ALL": None,  # заполняется в main
    # ---- диагностика: старые имена типов в сообщениях ----
    "d_mixed_arr": 'Set T[1, "a"]; A\n',
    "d_empty_arr": 'Set T[]; A\n',
    "d_return_conflict": 'func F[a as number]; for\n    If a > 0; do\n        Return; 1\n'
                         '    Return; "s"\n',
    "d_param_conflict": 'func F[a]; for\n    Return; a\nRun; F[1]\nRun; F["s"]\n',
    "d_missing_return": 'func F[a as number]; for\n    If a > 0; do\n        Return; 1\n',
    "d_bare_return": 'func F[a as number]; for\n    If a > 0; do\n        Return; 1\n    Return;\n',
    "d_ask_list": 'Ask; A\n',
    "d_ask_text_elem": 'Set T["a", "b"]; A\nAsk; A{0}\n',
    "d_ask_no_idx": 'Set T[1, 2]; A\nAsk; A\n',
    "d_tell_array": 'Set T[1, 2]; A\nTell; A\n',
    "d_tell_void": 'func V[]; for\n    Return;\nTell; Run; V[]\n',
    "d_assign_list": 'Set T[1, 2]; A\nSetTo; X = A\n',
    "d_setto_int_from_dec": 'Set 1; X\nSetTo; X = 2.5\n',
    "d_compare_mixed": 'Set "a"; S\nIf S < 1; do\n    Tell; 1\n',
    "d_len_int": 'Set 5; X\nTell; Length; X\n',
    "d_wrong_argc": 'func F[a as number]; for\n    Return; a\nRun; F[1, 2]\n',
    "d_unknown_func": 'Run; Nope[]\n',
}


def main():
    kws = ["Set", "SetTo", "Tell", "Ask", "func", "Return", "Run", "Repeat", "If",
           "OrIf", "Or", "Length", "Connect", "as", "number", "decimal", "text",
           "list", "for", "do"]
    for k in kws:
        CASES[f"reserved_var_{k}"] = f'Set 5; {k}\n'
    for k in ["Set", "Run", "Length", "Connect", "Repeat", "Ask"]:
        CASES[f"reserved_func_{k}"] = f'func {k}[]; for\n    Return; 1\n'
    for k, src in CASES.items():
        if src is None:
            continue
        run(k, src)


if __name__ == "__main__":
    main()
