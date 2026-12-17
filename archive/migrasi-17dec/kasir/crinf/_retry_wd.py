import io, sys, os, json, subprocess, time
try:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
except Exception:
    pass
HERE = r"C:\Users\botkasir\crinf"
PEND = os.path.join(HERE, "cr_wd_pending.json")
# rekonstruksi pending (amount asli, trunc8 terjadi di finish)
json.dump({"coin":"DASH","coin_id":3,"amount":0.000151867732,
           "address":"Xjc1L51Qtbgdo2ME4E3oQDWhSFuXPaMW9e","ts":int(time.time())},
          open(PEND,"w"))
print("pending direkonstruksi")
r = subprocess.run([sys.executable, os.path.join(HERE, "crinf_wd_finish.py"), "--token", "LoIQI2IqGK"],
                   capture_output=True, text=True, cwd=HERE, timeout=120)
print("STDOUT:"); print(r.stdout[:1800])
print("STDERR:", r.stderr[:300])
