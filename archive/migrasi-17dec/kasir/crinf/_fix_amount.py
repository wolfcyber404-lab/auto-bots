import io, sys, os, subprocess
try:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
except Exception:
    pass
HERE = r"C:\Users\botkasir\crinf"
f = os.path.join(HERE, "crinf_wd_finish.py")
src = open(f, encoding="utf-8").read()
old = '"amount": "%.8f" % pend["amount"],'
new = '"amount": "%.8f" % (__import__("math").floor(float(pend["amount"]) * 100000000) / 100000000),'
if old in src:
    src = src.replace(old, new)
    open(f, "w", encoding="utf-8").write(src)
    print("PATCHED trunc8")
else:
    print("pola lama tidak ada; amount line:", [l for l in src.splitlines() if "amount" in l and "pend" in l])
r = subprocess.run([sys.executable, os.path.join(HERE, "crinf_wd_finish.py"), "--token", "LoIQI2IqGK"],
                   capture_output=True, text=True, cwd=HERE, timeout=120)
print("STDOUT:"); print(r.stdout[:1500])
print("STDERR:", r.stderr[:300])
