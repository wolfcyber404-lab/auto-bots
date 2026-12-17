#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
trawl_shortlink.py — bypass shortlink lewat TRAWL (+fallback).
===============================================================
Rantai strategi (berurutan, berhenti saat berhasil):
  1. TRAWL   : browser di WSL (port 8191) — navigate + klik tombol
               (Skip/Continue/Get Link/...) + tunggu timer + auto-solve
               captcha (solve=True) sampai URL keluar dari host shortlink.
  2. SeleniumBase (UC mode) : Chrome lokal anti-detect — dipakai kalau
               TRAWL gagal/eror. (opsional, di-import lazy)
  3. bypasslab.site (web, gratis tanpa license) — via browser juga,
               dipakai kalau SeleniumBase gagal. (opsional)

Kontrak untuk bot (limefaucet dsb):
    import trawl_shortlink as SL
    dest = SL.bypass(url)        # -> URL tujuan final (str)
    # atau sebagai solver:
    slv = SL.TrawlShortlinkSolver()   # punya .shortlink(url), .supports_shortlink

Fakta target (Des 2026):
  - bitcotasks.com/start/<id>:<blob>  -> halaman timer + tombol skip
  - octoclix.com/shortlink/<hash>     -> mirip, ada rantai iklan
  Kredit masuk ke akun faucet (LimeFaucet dsb) setelah shortlink
  diselesaikan sampai halaman tujuan.
"""
import json
import re
import time

TRAWL_API = "http://192.168.1.33:8191"

# host shortlink yang boleh ditinggali selama proses (di luar ini = selesai)
KNOWN_HOSTS = ("bitcotasks.com", "octoclix.com")

BTN_RX = (r"skip|continue|next|get\s*link|proceed|verify|go\s*to|open|"
          r"claim|start|lanjut|lewati|buka|enter|access|unlock")

POPUP_BLOCK = ("(() => { try { window.open = function(){ return null; };"
               " return 'ok'; } catch(e){ return String(e); } })()")


def _log(msg):
    print("[sl %s] %s" % (time.strftime("%H:%M:%S"), msg), flush=True)


# ------------------------------------------------------------------ TRAWL
def _trawl():
    import trawl_captcha as T
    return T


def _ev_retry(T, sid, expr, tries=4, timeout=45):
    last = None
    for i in range(tries):
        try:
            return T._ev(sid, expr, timeout=timeout)
        except Exception as e:
            last = e
            time.sleep(1.5)
    raise RuntimeError("eval gagal: %s" % last)


def _page_state(T, sid):
    """-> (url, host, title, buttons_json)"""
    expr = ("JSON.stringify({u:location.href,h:location.host,"
            "t:document.title,ready:document.readyState})")
    raw = _ev_retry(T, sid, expr, timeout=30)
    try:
        d = json.loads(raw) if isinstance(raw, str) else (raw or "{}")
    except Exception:
        d = {}
    return d


def _buttons(T, sid):
    expr = (
        "(() => { const rx = /%s/i; const out = []; "
        " const els = document.querySelectorAll("
        "'a,button,input[type=button],input[type=submit],[role=button]');"
        " for (const el of els) {"
        "  const txt = (el.innerText || el.value || el.getAttribute('aria-label') || '').trim();"
        "  const href = el.href || '';"
        "  if (!rx.test(txt) && !rx.test(href)) continue;"
        "  const r = el.getBoundingClientRect();"
        "  if (r.width < 4 || r.height < 4) continue;"
        "  out.push({txt: txt.slice(0,50), tag: el.tagName,"
        "            href: href.slice(0,140),"
        "            x: Math.round(r.x + r.width/2),"
        "            y: Math.round(r.y + r.height/2)});"
        "  if (out.length >= 8) break; }"
        " return JSON.stringify(out); })()" % BTN_RX
    )
    raw = _ev_retry(T, sid, expr, timeout=30)
    try:
        return json.loads(raw) if isinstance(raw, str) else []
    except Exception:
        return []


def _click(T, sid, btn):
    # coba klik element via teks/href dulu, lalu koordinat
    expr = (
        "(() => { const rx = /%s/i;"
        " const els = document.querySelectorAll("
        "'a,button,input[type=button],input[type=submit],[role=button]');"
        " for (const el of els) {"
        "  const txt = (el.innerText || el.value || '').trim();"
        "  const href = el.href || '';"
        "  if ((rx.test(txt) || rx.test(href)) && txt === %s) {"
        "    el.click(); return 'clicked:' + txt.slice(0,30); } }"
        " return 'notfound'; })()" % (BTN_RX, json.dumps(btn.get("txt", "")))
    )
    try:
        r = _ev_retry(T, sid, expr, timeout=25)
        if isinstance(r, str) and r.startswith("clicked"):
            return True
    except Exception:
        pass
    # fallback: dispatch click di koordinat (elementFromPoint)
    expr2 = (
        "(() => { const el = document.elementFromPoint(%d, %d);"
        " if (!el) return 'noel';"
        " const t = el.closest('a,button,[role=button]') || el;"
        " t.click(); return 'clicked-xy'; })()"
        % (int(btn.get("x", 10)), int(btn.get("y", 10)))
    )
    try:
        r = _ev_retry(T, sid, expr2, timeout=25)
        return isinstance(r, str) and "clicked" in r
    except Exception:
        return False


def _timer_seconds(T, sid):
    """Deteksi hitung mundur di halaman -> detik (None kalau tak ada)."""
    expr = (
        "(() => { const t = document.body ? document.body.innerText : '';"
        " let m = t.match(/(\\d+)\\s*(?:seconds?|secs?|detik)/i);"
        " if (m) return parseInt(m[1],10);"
        " const el = document.querySelector('[id*=count],[id*=timer],[id*=time]');"
        " if (el) { const m2 = (el.innerText||'').match(/\\d+/);"
        "   if (m2) return parseInt(m2[0],10); }"
        " return 0; })()"
    )
    try:
        r = _ev_retry(T, sid, expr, timeout=20)
        return int(r) if str(r).isdigit() and int(r) > 0 else None
    except Exception:
        return None


def _host_of(url):
    try:
        return re.sub(r"^www\.", "", url.split("/")[2].lower())
    except Exception:
        return ""


def _is_destination(host, start_host):
    """True kalau host bukan bagian lagi dari shortlink."""
    if not host:
        return False
    if host == start_host:
        return False
    for kh in KNOWN_HOSTS:
        if host == kh or host.endswith("." + kh):
            return False
    # host shortlink lain yang tak dikenal: anggap tujuan hanya jika
    # start_host juga tak dikenal (rantai antar shortlink) -> tetap jalan
    return True


def bypass_trawl(url, timeout=240):
    """-> URL tujuan final via TRAWL; raise RuntimeError kalau gagal."""
    T = _trawl()
    sid = "sl-%d" % (int(time.time() * 1000) % 100000000)
    ok = False
    for n in range(3):
        if T._new_session(sid):
            ok = True
            break
        time.sleep(6)
    if not ok:
        raise RuntimeError("sesi TRAWL gagal dibuat")
    try:
        c, _ = T._scrape(sid, url, solve=True, max_timeout_ms=60000)
        if c not in (200, None):
            # scrape boleh None; yang penting halaman hidup
            pass
        _ev_retry(T, sid, POPUP_BLOCK, timeout=20)
        start_host = _host_of(url)
        t_end = time.time() + timeout
        steps = 0
        last_url = url
        while time.time() < t_end:
            st = _page_state(T, sid)
            cur = st.get("u") or ""
            host = st.get("h") or _host_of(cur)
            if cur and cur != last_url:
                _log("pindah: %s" % cur[:110])
                last_url = cur
            if cur and _is_destination(host, start_host) and \
                    not re.search(r"/(?:start|shortlink)/", cur):
                # pastikan bukan iklan popunder host lain dari shortlink
                if host not in ("google.com",) and steps >= 1:
                    _log("tujuan: %s" % cur[:110])
                    return cur
                if host not in ("google.com",) and _host_of(url) != host:
                    # langkah pertama boleh langsung tujuan
                    return cur
            # timer?
            secs = _timer_seconds(T, sid)
            if secs and secs <= 30:
                _log("timer %ds -> tunggu" % secs)
                time.sleep(min(secs, 25) + 1)
                continue
            # klik tombol
            btns = _buttons(T, sid)
            clicked = False
            for b in btns:
                if _click(T, sid, b):
                    _log("klik: %s" % b.get("txt", "")[:40])
                    steps += 1
                    clicked = True
                    time.sleep(3)
                    break
            if not clicked:
                # tak ada tombol -> reload ringan / tunggu
                time.sleep(4)
                try:
                    T._ev(T, sid, "location.reload()", timeout=20)
                except Exception:
                    pass
                time.sleep(4)
            if steps > 40:
                raise RuntimeError("terlalu banyak langkah (%d)" % steps)
        raise RuntimeError("timeout %ds (langkah=%d)" % (timeout, steps))
    finally:
        try:
            T._drop(sid)
        except Exception:
            pass


# ------------------------------------------------------- solver adapter
class TrawlShortlinkSolver:
    """Adapter agar cocok dengan interface solver limefaucet_auto."""
    supports_shortlink = True
    name = "trawl"

    def __init__(self, timeout=240):
        self.timeout = timeout

    def shortlink(self, url: str) -> str:
        # rantai penuh: khusus bitcotasks -> seleniumbase -> bypasslab
        return bypass(url, timeout=self.timeout)

    def balance(self):
        return None          # gratis -> tak ada saldo token

    def turnstile(self, *a, **k):
        raise RuntimeError("UNSOLVABLE: pakai turnstile_server lokal")


# ------------------------------------------------------------ entry point
def bypass(url, timeout=240, strategies=("trawl", "seleniumbase",
                                         "bypasslab")):
    """Coba semua strategi sampai berhasil. -> URL tujuan final."""
    errs = []
    host = _host_of(url)
    # BitcoTasks = puzzle drag -> khusus jalur Playwright (mouse asli)
    if "bitcotasks" in host:
        strategies = ("bitcotasks",) + tuple(strategies)
    for name in strategies:
        t0 = time.time()
        try:
            if name == "bitcotasks":
                dest = _bypass_bitcotasks(url, timeout=timeout)
            elif name == "trawl":
                dest = bypass_trawl(url, timeout=timeout)
            elif name == "seleniumbase":
                dest = _bypass_seleniumbase(url, timeout=timeout)
            elif name == "bypasslab":
                dest = _bypass_bypasslab(url, timeout=timeout)
            else:
                continue
            _log("OK [%s] %.1fs -> %s" % (name, time.time() - t0,
                                          str(dest)[:100]))
            return dest
        except Exception as e:
            errs.append("%s: %s" % (name, str(e)[:160]))
            _log("gagal [%s]: %s" % (name, str(e)[:160]))
    raise RuntimeError("semua strategi gagal | " + " || ".join(errs))


def _bypass_bitcotasks(url, timeout=300):
    """BitcoTasks: slider puzzle -> Playwright Chrome (CDP input asli).

    Jalur sintetis mustahil (isTrusted native non-configurable, semua
    fungsi puzzle di dalam closure show_captcha) -> wajib mouse asli.
    """
    import os as _os
    import sys as _sys
    here = _os.path.dirname(_os.path.abspath(__file__))
    if here not in _sys.path:
        _sys.path.insert(0, here)
    import sl_bc_pw
    dest = sl_bc_pw.solve(url)
    if not dest:
        raise RuntimeError("sl_bc_pw.solve tak menghasilkan tujuan")
    return dest


def _bypass_seleniumbase(url, timeout=240):
    """Fallback 2: SeleniumBase UC mode (Chrome lokal anti-detect)."""
    try:
        from seleniumbase import SB
    except Exception as e:
        raise RuntimeError("seleniumbase belum terpasang: %s" % e)
    start_host = _host_of(url)
    with SB(uc=True, headless=True) as sb:
        sb.open(url)
        t_end = time.time() + timeout
        steps = 0
        while time.time() < t_end:
            cur = sb.get_current_url()
            host = _host_of(cur)
            if cur and _is_destination(host, start_host) and \
                    not re.search(r"/(?:start|shortlink)/", cur):
                return cur
            clicked = False
            for el in sb.find_elements(
                    "css selectors",
                    "a, button, input[type=button], input[type=submit]"):
                try:
                    txt = (el.text or el.get_attribute("value") or "").strip()
                    if re.search(BTN_RX, txt, re.I) and el.is_displayed():
                        sb.uc_click(el)
                        steps += 1
                        clicked = True
                        break
                except Exception:
                    continue
            if not clicked:
                try:
                    secs = int(re.search(r"(\d+)\s*(?:seconds?|detik)",
                                         sb.get_text("body"), re.I).group(1))
                except Exception:
                    secs = 0
                if 0 < secs <= 30:
                    time.sleep(min(secs, 25) + 1)
                else:
                    time.sleep(4)
            if steps > 40:
                break
        raise RuntimeError("seleniumbase timeout")


def _bypass_bypasslab(url, timeout=240):
    """Fallback 3: situs bypasslab.site (gratis tanpa license) via browser.

    Halaman depan mereka punya kotak 'Paste your link' + tombol Bypass;
    hasilnya URL tujuan yang sama dengan yang didapat shortlink asli.
    """
    try:
        from seleniumbase import SB
    except Exception as e:
        raise RuntimeError("seleniumbase dibutuhkan utk bypasslab: %s" % e)
    with SB(uc=True, headless=True) as sb:
        sb.open("https://bypasslab.site/")
        t_end = time.time() + timeout
        # isi kotak input utama
        box = None
        for sel in ("input[type=text]", "input[type=url]",
                    "textarea", "input:not([type=hidden])"):
            els = sb.find_elements("css selectors", sel)
            for el in els:
                try:
                    if el.is_displayed():
                        box = el
                        break
                except Exception:          # noqa: BLE001
                    pass
            if box:
                break
        if not box:
            raise RuntimeError("kotak input bypasslab tak ketemu")
        box.send_keys(url)
        # klik tombol bypass/unlock
        clicked = False
        for el in sb.find_elements("css selectors",
                                   "button, input[type=submit]"):
            try:
                txt = (el.text or el.get_attribute("value") or "").strip()
                if re.search(r"bypass|unlock|start|go", txt, re.I):
                    el.click()
                    clicked = True
                    break
            except Exception:
                continue
        if not clicked:
            raise RuntimeError("tombol bypass tak ketemu")
        # tunggu hasil: link tujuan muncul di halaman
        while time.time() < t_end:
            time.sleep(3)
            body = sb.get_text("body")
            m = re.search(r"https?://(?!bypasslab\.site)[^\s\"'<>]+", body)
            if m:
                dest = m.group(0)
                if _host_of(dest) != _host_of(url):
                    return dest
        raise RuntimeError("bypasslab: hasil tak muncul")


if __name__ == "__main__":
    import sys
    u = sys.argv[1] if len(sys.argv) > 1 else None
    if not u:
        print("pakai: python trawl_shortlink.py <url>")
        raise SystemExit(2)
    print("HASIL:", bypass(u))
