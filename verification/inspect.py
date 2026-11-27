# -*- coding: utf-8 -*-
import sys
import json

path = sys.argv[1] if len(sys.argv) > 1 else "verification/results.json"
only = sys.argv[2].split(",") if len(sys.argv) > 2 else None
data = json.load(open(path, encoding="utf-8"))
for x in data:
    if only is not None and x["id"] not in only and x["status"] == "PASS":
        continue
    print("=" * 60)
    print(x["id"], "|", x["status"], "|", x["point"])
    print("detail:", x["detail"])
    print(x["evidence"][:2000])
