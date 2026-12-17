#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""os_chest2.py - klaim 1 chest orespark: start -> click -> tunggu -> captcha -> verify."""
import io, json, os, re, sys, time
import urllib.request, urllib.error, urllib.parse
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
BASE = "https://orespark.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
JAR = json.load(open(os.path.join(HERE, "os_session.json")))

def log(*a): print(*a, flush=True)

def _ck(hdrs):
    try:
        vals = hdrs.get_all("Set-Cookie") or []
    except Exception:
        vals = []
    for v in vals:
        m = re.match(r"([^=]+)=([^;]*)", v)
        if m:
            JAR[m.group(1)] = m.group(2)

def req(method, path, data=None, referer=None, timeout=60):
    url = path if path.startswith("http") else BASE + path
    body = urllib.parse.urlencode(data, doseq=True).encode() if data is not None else None
    r = urllib.request.Request(url, data=body, method=method)
    r.add_header("User-Agent", UA)
    if JAR:
        r.add_header("Cookie", "; ".join("%s=%s" % kv for kv in JAR.items()))
    if body:
        r.add_header("Content-Type", "application/x-www-form-urlencoded; charset=UTF-8")
    if referer:
        r.add_header("Referer", referer)
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            _ck(resp.headers)
            return resp.status, resp.geturl(), resp.read()
    except urllib.error.HTTPError as e:
        _ck(e.headers)
        return e.code, e.geturl(), e.read()

def clean(html):
    t = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", html)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", t).strip()

def field(html, name):
    m = re.search(r'name="%s"[^>]*value="([^"]*)"' % re.escape(name), html)
    return m.group(1) if m else ""

def fetch_img(u):
    full = u if u.startswith("http") else BASE + (u if u.startswith("/") else "/" + u)
    s2, _, b2 = req("GET", full)
    return Image.open(io.BytesIO(b2)).convert("RGB")

def gate_info(html):
    i = html.find("data-reward-gate ")
    seg = html[i:i + 300] if i != -1 else ""
    wait = re.search(r'data-wait="([0-9]+)"', seg)
    clicks = re.search(r'data-clicks="([0-9]+)"', seg)
    n_ads = len(re.findall(r"data-gate-ad", html))
    return (int(wait.group(1)) if wait else 2, int(clicks.group(1)) if clicks else 0, n_ads)

def solve_captcha(html):
    import imgmatch
    i = html.find("reward_gate_captcha_id")
    seg = html[max(0, i - 2500):i + 3000] if i != -1 else html
    tm = re.search(r'src="([^"]*role=target[^"]*)"', seg)
    opts = re.findall(r'name="reward_gate_captcha_choice" value="([^"]+)"[^>]*><img src="([^"]+)"', seg)
    if not tm or not opts:
        return None
    tgt = fetch_img(tm.group(1).replace("&amp;", "&"))
    opt_imgs = [fetch_img(u.replace("&amp;", "&")) for _, u in opts]
    ranked = imgmatch.match3(tgt, opt_imgs)
    for sc, idx, hn, hc in ranked:
        log(" opt%d score=%.3f headncc=%.3f hist=%.3f" % (idx, float(sc), float(hn), float(hc)))
    return opts[ranked[0][1]][0]

def main():
    st, url, raw = req("GET", "/user/bonus")
    h = raw.decode("utf-8", "replace")
    sec = field(h, "@secury")
    cid = field(h, "reward_gate_captcha_id")
    wait, clicks0, n_ads = gate_info(h)
    log("gate wait=%ss clicks0=%d ads=%s sec=%s cid=%s" % (wait, clicks0, n_ads, sec[:10], cid[:12]))

    for action in ("start", "click"):
        st, url, raw = req("POST", "/user/bonus",
                           {"@secury": sec, "faucet_gate_action": action},
                           referer=BASE + "/user/bonus")
        log("%s -> %s %s len=%d %s" % (action, st, url, len(raw), raw[:160]))
        time.sleep(1)
    time.sleep(wait + 2)

    # segarkan halaman utk captcha terbaru + clicks
    st, url, raw = req("GET", "/user/bonus")
    h = raw.decode("utf-8", "replace")
    sec = field(h, "@secury")
    cid = field(h, "reward_gate_captcha_id")
    wait, clicks1, n_ads = gate_info(h)
    log("segar: clicks=%d cid=%s" % (clicks1, cid[:12]))
    choice = solve_captcha(h)
    if not choice:
        log("captcha gagal parse")
        return 1
    log("choice:", choice[:16])
    st, url, raw = req("POST", "/user/bonus", {
        "@secury": sec,
        "reward_gate_captcha_id": cid,
        "reward_gate_captcha_choice": choice,
        "faucet_gate_action": "verify",
    }, referer=BASE + "/user/bonus")
    body = raw.decode("utf-8", "replace")
    log("verify ->", st, url, "len", len(body))
    t = clean(body)
    i = t.find("Starter chest")
    log("ctx:", t[i:i + 500] if i != -1 else t[:500])
    for kw in ("invalid", "wrong", "error", "success", "ore", "claimed", "opened"):
        j = t.lower().find(kw)
        if j != -1:
            log(" [%s]: %s" % (kw, t[max(0, j - 110):j + 220][:330]))
            break
    open(os.path.join(HERE, "os_chest2_resp.html"), "w", encoding="utf-8").write(body)
    json.dump(JAR, open(os.path.join(HERE, "os_session.json"), "w"))
    # saldo game sesudah
    st, url, raw = req("GET", "/user/game")
    tg = clean(raw.decode("utf-8", "replace"))
    i = tg.find("Withdraw")
    log("game ctx:", tg[max(0, i - 60):i + 200] if i != -1 else tg[:300])
    return 0

if __name__ == "__main__":
    sys.exit(main())
