"""ss_sess_test.py - uji bikin session TRAWL berulang, cetak kode HTTP."""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("TRAWL_API", "http://192.168.1.33:8191")
import trawl_captcha as tc  # noqa: E402

for i in range(6):
    sid = "probe%d-%d" % (i, int(time.time()))
    c, r = tc._call("POST", "/sessions", {"id": sid, "keepPage": True}, timeout=60)
    print("%d: http=%s body=%s" % (i, c, json.dumps(r)[:200]))
    if c == 201:
        tc._drop(sid)
    else:
        # lihat health pool
        ch, rh = tc._call("GET", "/health", timeout=20)
        print("   health pool:", json.dumps(rh.get("pool")) if isinstance(rh, dict) else rh)
        time.sleep(10)
print("SELESAI")
