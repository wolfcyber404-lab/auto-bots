"""ss_diag.py - diagnosa TRAWL utk spaceshooter: halaman termuat? widget ada?"""
import json
import os
import sys
import time

os.environ.setdefault("TRAWL_API", "http://192.168.1.33:8191")
sys.path.insert(0, r"C:\Users\botkasir\spaceshooter")
import trawl_captcha as tc  # noqa: E402

tc.VERBOSE = True
URL = "https://spaceshooter.net/faucet/ltc"
sid = "diag-%d" % int(time.time())
print("new session:", tc._new_session(sid))
c, r = tc._scrape(sid, URL, solve=False, max_timeout_ms=60000)
print("scrape1 http=", c, json.dumps(r)[:400])
v = tc._ev(sid, "document.title + ' | ' + location.href.slice(0,80)", timeout=30)
print("title:", v)
v2 = tc._ev(sid, "JSON.stringify({hc: document.querySelectorAll('.h-captcha').length, "
                 "ifr: Array.from(document.querySelectorAll('iframe')).filter(i=>(i.src||'').includes('hcaptcha')).length, "
                 "btn: (document.querySelector('form[action*=verify] button')||{}).innerText || 'none', "
                 "cf: document.title.includes('moment')||document.body.innerText.includes('Ray ID')})", timeout=30)
print("page:", v2)
# coba solve sungguhan
c, r = tc._scrape(sid, tc._hash_url(URL, "dg1"), solve=True, max_timeout_ms=120000)
print("scrape2 http=", c, "tier=", r.get("tier"), "solved=", r.get("captchasSolved"),
      "err=", json.dumps(r.get("error"))[:200])
v3 = tc._ev(sid, tc._GET_HC, timeout=25)
print("token len:", len(v3) if isinstance(v3, str) else v3)
v4 = tc._ev(sid, "document.title", timeout=20)
print("title akhir:", v4)
tc._drop(sid)
print("SELESAI")
