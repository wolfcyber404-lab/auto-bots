#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""os_chest_test.py - satu bonus chest orespark dari FO."""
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

def solve_gate_captcha(html):
    """Captcha di form faucet_gate_action: target + 4 opsi radio."""
    import imgmatch
    i = html.find("reward_gate_captcha_id")
    seg = html[max(0, i - 2500):i + 3000] if i != -1 else html
    tm = re.search(r'src="(/auth-captcha\.php[^"]*role=target[^"]*)"', seg)
    if not tm:
        tm = re.search(r'Pick this one\s*<img[^>]*src="([^"]+)"', seg)
    opts = re.findall(r'name="reward_gate_captcha_choice" value="([^"]+)"[^>]*><img src="([^"]+)"', seg)
    if not tm or not opts:
        log("gate captcha parse gagal tm=%s opts=%d" % (bool(tm), len(opts)))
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
    log("GET bonus ->", st, "len", len(h))
    open(os.path.join(HERE, "os_bonus.html"), "w", encoding="utf-8").write(h)
    t = clean(h)
    i = t.find("Starter chest")
    log("chest ctx:", t[i:i + 400] if i != -1 else t[:400])
    sec = field(h, "@secury")
    cid = field(h, "reward_gate_captcha_id")
    log("secury=%s gate_cid=%s" % (sec[:12], cid[:12]))
    # ad-gate clicks? cari endpoint di HTML/JS bonus
    for m in sorted(set(re.findall(r"fetch\('([^']+)'", h))):
        log(" fetch:", m[:140])
    for m in sorted(set(re.findall(r"action=\"([^\"]+)\"", h))):
        log(" formaction:", m[:140])
    choice = solve_gate_captcha(h)
    if not choice:
        return 1
    log("choice:", choice[:16])
    # submit verifikasi gate (mungkin perlu ad-click dulu; coba langsung)
    st, url, raw = req("POST", "/user/bonus", {
        "@secury": sec,
        "reward_gate_captcha_id": cid,
        "reward_gate_captcha_choice": choice,
        "faucet_gate_action": "verify",
    }, referer=BASE + "/user/bonus")
    body = raw.decode("utf-8", "replace")
    log("POST verify ->", st, url, "len", len(body))
    tb = clean(body)
    log("text:", tb[:1800])
    for kw in ("invalid", "wrong", "error", "ad", "watch", "claim", "ore", "chest", "success"):
        i = tb.lower().find(kw)
        if i != -1:
            log(" ctx[%s]: %s" % (kw, tb[max(0, i - 120):i + 240][:360]))
            break
    open(os.path.join(HERE, "os_chest_resp.html"), "w", encoding="utf-8").write(body)
    json.dump(JAR, open(os.path.join(HERE, "os_session.json"), "w"))
    return 0

if __name__ == "__main__":
    sys.exit(main())
