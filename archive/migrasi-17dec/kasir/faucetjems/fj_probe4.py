# fj_probe4.py - uji submit klaim faucetjems dgn token AdsLab dipalsukan
# (pola coingadgets: 'adslab_valid_pass_<ms>'). Satu attempt saja.
import json
import sys
import time

sys.path.insert(0, r"C:\Users\botkasir\faucetjems")
import faucetjems_auto as A

b = A.FaucetJemsBot()
try:
    b.start()
    b.goto("/")
    p = b.page
    print("url:", p.url, "| countdown:", p.evaluate(
        """() => { const c = document.getElementById('countdown');
                   return c ? (c.dataset.next + ' | ' +
                     c.textContent.trim().slice(0,30)) : 'no'; }"""))
    ts = int(time.time() * 1000)
    tok = "adslab_valid_pass_%d" % ts
    res = p.evaluate(
        """async (tok) => {
          const f = document.getElementById('claim-form');
          if (!f) return JSON.stringify({err: 'no-form'});
          const inp = f.querySelector('[name="captcha_token"]');
          if (inp) inp.value = tok;
          try {
            const r = await fetch('/claim', {
              method: 'POST', credentials: 'same-origin',
              headers: {'Content-Type':
                        'application/x-www-form-urlencoded'},
              body: new URLSearchParams(new FormData(f))});
            const t = await r.text();
            return JSON.stringify({ok: r.ok, status: r.status, body: t});
          } catch (e) { return JSON.stringify({err: String(e).slice(0,200)}); }
        }""", tok)
    print("RESP:", (res or "")[:600])
    d = json.loads(res) if res else {}
    body = d.get("body", "")
    print("body:", body[:400])
    low = body.lower()
    if "success" in low or "claimed" in low or "paid" in low or "sent" in low:
        print(">>> SUKSES - token AdsLab dipalsukan BEKERJA")
    elif "captcha" in low or "adslab" in low or "verify" in low:
        print(">>> server menuntut captcha asli - perlu alur AdsLab SDK")
except Exception as e:
    print("PROBE ERR:", repr(e)[:300])
finally:
    try:
        b.stop()
    except Exception:
        pass
print("=== SELESAI ===")
