# fj_probe7.py - tiru alur AdsLab penuh: showint_adslab -> tunggu 6 dtk
# -> klik close -> hasil complete -> isi captcha_token (kalau ada) -> submit.
# AMAN: ada batas waktu internal supaya tak menggantung (alarm300 dtk).
import json
import os
import sys
import threading
import time

sys.path.insert(0, r"C:\Users\botkasir\faucetjems")
import faucetjems_auto as A


def _deadline():
    print("TIMEOUT300 -> keluar paksa", flush=True)
    os._exit(3)


threading.Timer(300, _deadline).start()

b = A.FaucetJemsBot()
try:
    b.start()
    b.goto("/")
    p = b.page
    print("typeof showint:", p.evaluate(
        "() => typeof window.showint_adslab"))

    # jalankan interstitial penuh di halaman, rekam hasil complete
    r = p.evaluate(
        """async () => {
          const out = {steps: []};
          const fn = window.showint_adslab || window.adslabShowInterstitial;
          if (typeof fn !== 'function') return JSON.stringify({err: 'no-fn'});
          let doneP;
          try { doneP = fn(); } catch (e) {
            return JSON.stringify({err: 'throw:' + String(e).slice(0,120)}); }
          out.steps.push('shown');
          // tunggu overlay muncul
          for (let i = 0; i < 30; i++) {
            if (document.getElementById('adslab-overlay')) break;
            await new Promise(r => setTimeout(r, 300));
          }
          out.overlay = !!document.getElementById('adslab-overlay');
          // tunggu tombol close aktif (teks 'X')
          let btn = null;
          for (let i = 0; i < 40; i++) {
            btn = document.getElementById('adslab-action-btn');
            const close = [...document.querySelectorAll('button')]
                .find(x => x.textContent.trim() === 'X');
            if (close) { btn = close; break; }
            await new Promise(r => setTimeout(r, 500));
          }
          out.closeBtn = !!btn;
          if (btn) { btn.click(); out.steps.push('clicked'); }
          const res = await Promise.race([
            doneP.then(v => ({ok: true, v})).catch(e => ({ok: false, e: String(e).slice(0,200)})),
            new Promise(ok => setTimeout(() => ok({ok: false, e: 'wait-timeout'}), 25000))
          ]);
          out.res = res;
          out.tokenField = (document.querySelector(
              '#claim-form [name="captcha_token"]') || {}).value || '';
          return JSON.stringify(out);
        }""")
    print("ADS:", (r or "")[:700])
    d = json.loads(r) if r else {}
    # kalau complete menghasilkan token -> isi ke form
    v = (d.get("res") or {}).get("v") or {}
    print("complete result:", json.dumps(v)[:400])
    tok = d.get("tokenField") or ""
    if isinstance(v, dict):
        for k in ("captcha_token", "token", "captcha", "captchaToken"):
            if v.get(k):
                tok = str(v[k])
                break
    if tok:
        p.evaluate("""(t) => { const i = document.querySelector(
            '#claim-form [name="captcha_token"]'); if (i) i.value = t; }""", tok)
        print("token diisi:", tok[:60])
    else:
        print("token kosong - submit apa adanya")
    res = p.evaluate(
        """async () => {
          const f = document.getElementById('claim-form');
          try {
            const r = await fetch('/claim', {
              method: 'POST', credentials: 'same-origin',
              headers: {'Content-Type':
                        'application/x-www-form-urlencoded'},
              body: new URLSearchParams(new FormData(f))});
            const t = await r.text();
            return JSON.stringify({ok: r.ok, status: r.status, body: t});
          } catch (e) { return JSON.stringify({err: String(e).slice(0,200)}); }
        }""")
    print("SUBMIT:", (res or "")[:500])
except SystemExit:
    raise
except Exception as e:
    print("PROBE ERR:", repr(e)[:300])
finally:
    try:
        b.stop()
    except Exception:
        pass
print("=== SELESAI ===")
