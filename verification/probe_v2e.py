# -*- coding: utf-8 -*-
"""Разведочные пробы QnQ 2.0, часть 5: крайние формы Set/SetTo/Connect/типов."""
import os
import subprocess
import sys
import tempfile

ROOT = r"C:\VS_Projects\QnQ"
PY = sys.executable
COMPILER = os.path.join(ROOT, "qnq_compiler.py")
WORK = os.path.join(tempfile.gettempdir(), "qnq_v2_probe7")


def run(name, src, stdin_text="", files=None):
    d = os.path.join(WORK, name)
    os.makedirs(d, exist_ok=True)
    payload = files or {"main.qnq": src}
    for rel, content in payload.items():
        fp = os.path.join(d, rel)
        par = os.path.dirname(fp)
        if par:
            os.makedirs(par, exist_ok=True)
        with open(fp, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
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


CASES = {
    "set_tab": 'Set\t5; X\nTell; X\n',
    "set_nospace_after_kw": 'Set5; X\n',
    "set_empty_expr": 'Set ; X\n',
    "set_space_semi": 'Set 5 ;X\nTell; X\n',
    "setto_tab": 'Set 0; X\nSetTo;\tX = 4\nTell; X\n',
    "set_escape_newline": 'Set "a\\nb"; S\nTell; S\n',
    "string_ends_backslash": 'Tell; "a\\\\"\n',
    "unterminated_escaped_quote": 'Tell; "a\\"\n',
    "connect_trailing_semi": 'Connect; "stdlib.qnq";\nTell; Run; Fact[5]\n',
    "bom_file": '\ufeffSet 5; X\nTell; X\n',
    "ask_decimal_elem": 'Set T[0.0, 0.0]; A\nAsk; A{0}\nTell; A{0}\n',
    "ask_list_param": 'func F[a as list]; for\n    Ask; a\nRun; F["x"]\n',
    "set_run_length_decl": 'Set "abcd"; S\nfunc F[n as number]; for\n    Return; n\n'
                           'Set Run; F[Length; S]; X\nTell; X\n',
    "unknown_annot": 'func F[a as integer]; for\n    Return; a\n',
    "unknown_annot2": 'func F[a as float]; for\n    Return; a\n',
    "annot_uppercase": 'func F[a as NUMBER]; for\n    Return; a\n',
    "set_missing_name_seg": 'Set 5 \\ Tell; 1\n',
    "setto_missing_rhs_seg": 'Set 0; X \\ SetTo; X = \n',
    "old_second_seg_set": 'Tell; 1 \\ Set; X = 5\n',
    "old_third_seg": 'Tell; 1 \\ Tell; 2 \\ Listen; X\n',
    "array_single": 'Set T[7]; A\nTell; A{0}\n',
    "array_text_escape": 'Set T["a\\nb", "c"]; A\nTell; A{0}\nTell; A{1}\n',
    "array_decimal_div": 'Set T[7.0, 2.0]; A\nTell; A{0} / A{1}\n',
    "list_no_calls_use": 'func F[arr as list]; for\n    Return; arr{0}\nTell; 1\n',
    "int_as_var": 'Set 5; int\n',
    "double_as_var": 'Set 5; double\n',
    "set_declared_after_use": 'Tell; G\nSet 5; G\n',
    "length_string_param": 'func F[s as text]; for\n    Return; Length; s\n'
                           'Tell; Run; F["abcd"]\n',
    "concat_text_decimal": 'Set "x="; S\nTell; S + 1.5\n',
    "div_number_decimal": 'Tell; 7 / 2.0\n',
    "mod_decimal_err": 'Tell; 7 % 2.5\n',
}


def main():
    for k, src in CASES.items():
        if k == "bom_file":
            d = os.path.join(WORK, k)
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, "main.qnq"), "wb") as f:
                f.write(b"\xef\xbb\xbfSet 5; X\nTell; X\n")
            try:
                p = subprocess.run([PY, COMPILER, "main.qnq", "--run", "-q"], cwd=d,
                                   capture_output=True, text=True, encoding="utf-8",
                                   errors="replace", timeout=30)
                print(f"### {k}: rc={p.returncode}")
                print(f"    OUT={p.stdout!r}")
                if p.returncode != 0 or p.stderr.strip():
                    print(f"    ERR={p.stderr!r}")
            except subprocess.TimeoutExpired:
                print(f"### {k}: TIMEOUT")
            continue
        run(k, src, "3.5\n" if k in ("ask_decimal_elem",) else "")


if __name__ == "__main__":
    main()
