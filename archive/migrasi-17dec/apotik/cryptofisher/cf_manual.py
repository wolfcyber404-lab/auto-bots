"""cf_manual.py - jalankan cf_login.py manual dgn env dari file rahasia."""
import os
import runpy
import sys

env = os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")),
                   ".secrets", "cryptofisher.env")
n = 0
with open(env, encoding="utf-8") as f:
    for ln in f:
        ln = ln.strip()
        if not ln or ln.startswith("#") or "=" not in ln:
            continue
        k, v = ln.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())
        n += 1
print("env dimuat:", n, flush=True)
sys.argv = ["cf_login.py"]
runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "cf_login.py"), run_name="__main__")
