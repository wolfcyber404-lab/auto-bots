# fj_probe8.py - jalankan alur iklan AdsLab asli halaman (showint_adslab),
# pantau captcha_token setelahnya, lalu submit klaim.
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
    print("showint:", p.evaluate("() => typeof window.showint_adslab"),
          "| adslabShow:", p.evaluate(
              "() => typeof window.adslabShowInterstitial"))
    r = p.evaluate(
        """async () => {
          const out = {steps: []};
          const fn = window.showint_adslab || window.adslabShowInterstitial;
          if (typeof fn !== 'function') return JSON.stringify({err: 'no-fn'});
          let doneP;
          try { doneP = fn(); } catch (e) {
            return JSON.stringify({err: 'throw:' + String(e).slice(0,150)});
          }
          out.steps.push('shown');
          // tunggu overlay iklan
          for (let i = 0; i < 40; i++) {
            if (document.getElementById('adslab-overlay')) break;
            await new Promise(r => setTimeout(r, 300));
          }
          out.overlay = !!document.getElementById('adslab-overlay');
          // klik tombol close 'X' kalau ada
          let clicked = false;
          for (let i = 0; i < 50; i++) {
            const btn = document.getElementById('adslab-action-btn');
            const close = [...document.querySelectorAll('button')]
                .find(x => x.textContent.trim() === 'X');
            const t = btn || close;
            if (t) { t.click(); clicked = true; break; }
            await new Promise(r => setTimeout(r, 400));
          }
          out.clicked = clicked;
          const res = await Promise.race([
            doneP.then(v => ({ok: true, v})).catch(e =>
                ({ok: false, e: String(e).slice(0,200)})),
            new Promise(ok => setTimeout(() => ok({ok: false, e: 'timeout40'}),
                                         40000))
          ]);
          out.res = res;
          out.token = (document.querySelector(
              '#claim-form [name="captcha_token"]') || {}).value || '';
          out.anyResp = [...document.querySelectorAll(
              '#claim-form input[type=hidden]')].map(i =>
              i.name + '=' + String(i.value).slice(0, 40));
          return JSON.stringify(out);
        }""")
    print("ADS:", (r or "")[:900])
    d = json.loads(r) if r else {}
    tok = d.get("token") or ""
    if tok:
        p.evaluate("""(t) => { const i = document.querySelector(
            '#claim-form [name="captcha_token"]'); if (i) i.value = t; }""", tok)
    print("submit...")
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
except Exception as e:
    print("PROBE ERR:", repr(e)[:300])
finally:
    try:
        b.stop()
    except Exception:
        pass
print("=== SELESAI ===")
