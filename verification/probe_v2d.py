# -*- coding: utf-8 -*-
"""Разведочные пробы QnQ 2.0, часть 4: позиции ошибок, крайние формы."""
import os
import subprocess
import sys
import tempfile

ROOT = r"C:\VS_Projects\QnQ"
PY = sys.executable
COMPILER = os.path.join(ROOT, "qnq_compiler.py")
WORK = os.path.join(tempfile.gettempdir(), "qnq_v2_probe5")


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


CASES = {
    "block_seg_analysis_err": 'If 1; do\n    Tell; 1 \\ Tell; Undeclared\n',
    "block_seg_parse_err": 'If 1; do\n    Tell; 1 \\ Set 5\n',
    "set_5dot": 'Set 5.; X\nTell; X\n',
    "set_dot5": 'Set .5; X\nTell; X\n',
    "connect_with_seg": 'Connect; "stdlib.qnq" \\ Tell; Run; Fact[5]\n',
    "setto_noeq": 'Set 0; X\nSetTo; X == 1\n',
    "ask_ints": 'Set T[0, 0]; A\nSet ""; S\nAsk; A{0}\nAsk; S\nTell; A{0}\nTell; S\n',
    "set_str_semicolon": 'Set "a;b"; S \\ Tell; S\n',
    "set_neg": 'Set -1; X\nTell; X\n',
    "old_run_expr_set": 'Set Run: Fact[1]; X\n',
    "old_set_second": 'Tell; 1 \\ Set; X = 5\n',
    "length_non_name": 'Set 5; X\nTell; Length; X + 1\n',
    "repeat_return": 'Set 0; I\nRepeat I < 5; do\n    SetTo; I = I + 1\n    If I == 2; do\n        Return; 7\nTell; "no"\n',
    "hash_segment_indent": 'If 1; do\n    Tell; "a" # tail\n    Tell; "b"\n',
    "crlf_backslash": None,
    "set_array_tag_reserved": 'Set Run[1, 2]; A\nTell; A{0}\n',
    "empty_segments_only": '\\\\\\\\\nTell; 1\n',
    "string_with_bslash_space": 'Tell; "a\\ b"\n',
    "set_multi_toplevel_semis": 'Set "x;y"; A\nSet A + ";"; B\nTell; B\n',
    "double_hash_in_string": 'Tell; "a # b" \\ Tell; "c"\n',
    "old_run_inside_if": 'If 1; do\n    Run: Nope[]\n',
    "column_seg3": 'Tell; 1 \\ Tell; 2 \\ Set 5\n',
}


def main():
    for k, src in CASES.items():
        if src is None:
            # CRLF + обратный слэш
            d = os.path.join(WORK, k)
            os.makedirs(d, exist_ok=True)
            data = 'Set 5; X \\ Tell; X\r\n'.encode("utf-8")
            with open(os.path.join(d, "main.qnq"), "wb") as f:
                f.write(data)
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
        run(k, src)


if __name__ == "__main__":
    main()
