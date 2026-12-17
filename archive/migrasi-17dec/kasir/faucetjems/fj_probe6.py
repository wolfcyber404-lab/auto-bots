# fj_probe6.py - pantau captcha_token: setelah SDK load, lalu setelah
# showInterstitial() dipanggil; kalau terisi -> submit + respons.
import json
import sys
import time

sys.path.insert(0, r"C:\Users\botkasir\faucetjems")
import faucetjems_auto as A

GET_TOK = """() => {
  const i = document.querySelector('#claim-form [name="captcha_token"]');
  return i ? i.value : null;
}"""

b = A.FaucetJemsBot()
try:
    b.start()
    b.goto("/")
    p = b.page
    # tunggu SDK adslab.me dimuat
    try:
        p.wait_for_function(
            """() => [...document.scripts].some(
                 s => (s.src||'').includes('adslab.me'))""", timeout=8000)
        print("script adslab.me termuat")
    except Exception as e:
        print("sdk load:", str(e)[:80])
    p.wait_for_timeout(4000)
    print("token setelah load:", repr(p.evaluate(GET_TOK)))
    print("window fns:", p.evaluate(
        """() => ({int: typeof window.showint_adslab,
                   adslab: typeof window.adslabShowInterstitial,
                   ADSLAB_INT: window.ADSLAB_INT || ''})"""))

    # panggil interstitial sungguhan
    r = p.evaluate(
        """async () => {
          try {
            const fn = window.showint_adslab || window.adslabShowInterstitial;
            if (typeof fn !== 'function') return 'no-fn';
            const pr = fn();
            const res = await Promise.race([
              Promise.resolve(pr).then(() => 'resolved').catch(e => 'rej:' + e),
              new Promise(ok => setTimeout(() => ok = 'timeout15', 15000))]);
            return res;
          } catch (e) { return 'err:' + String(e).slice(0,150); }
        }""")
    print("showInterstitial ->", r)
    p.wait_for_timeout(2500)
    tok = p.evaluate(GET_TOK)
    print("token setelah interstitial:", repr(tok))

    # submit dengan token apa adanya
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
