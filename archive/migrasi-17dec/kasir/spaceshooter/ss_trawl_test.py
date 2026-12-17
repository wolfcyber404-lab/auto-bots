"""ss_trawl_test.py - uji scrape TRAWL ke spaceshooter (cookies + timeout panjang)."""
import json
import os
import sys
import time

sys.path.insert(0, "/root")
os.environ.setdefault("TRAWL_API", "http://192.168.1.33:8191")
import trawl_captcha as tc  # noqa: E402

URL = "https://spaceshooter.net/dashboard"
CK = "_ga=GA1.1.1653293663.1796937034; bitmedia_fid=eyJmaWQiOiI1NTJlM2QwMDA4NTc1ZjU3ODg4NzVlYmIzNzIyOTczMCIsImZpZ25vdWEiOiJlMWU5ODgyOWU5MzEyZWVkYmU1YjI2OWFkMzRmYmJmZCJ9; ci_session=lllfo5p3np2i2fjcg0jolllq5gfej3h0; uf=21349236285028b95dae52be447a446b; utt=Asia/Jakarta; ls=id-ID,id,en-US,en,zh-TW,zh-CN; accountValidate=7444; _ga_930XKJJY64=GS2.1.s1796954130$o2$g1$t1796954180$j10$l0$h0"

cookies = []
for kv in CK.split("; "):
    if "=" in kv:
        k, v = kv.split("=", 1)
        cookies.append({"name": k, "value": v, "domain": ".spaceshooter.net", "path": "/"})

for attempt in range(3):
    sid = "sstest%d" % int(time.time())
    if not tc._new_session(sid):
        print("session gagal")
        continue
    t0 = time.time()
    c, r = tc._scrape(sid, URL, solve=False, max_timeout_ms=90000, cookies=cookies)
    print("attempt %d -> http=%s (%.0fs) err=%s" % (
        attempt, c, time.time() - t0, json.dumps(r.get("error"))[:160]))
    if c == 200:
        # baca isi halaman utk cek login/CF
        v = tc._ev(sid, "document.title + ' | ' + location.href + ' | ' + (document.body.innerText||'').replace(/\\s+/g,' ').slice(0,220)", timeout=30)
        print("ISI:", str(v)[:400])
        tc._drop(sid)
        break
    tc._drop(sid)
    time.sleep(5)
print("SELESAI")
