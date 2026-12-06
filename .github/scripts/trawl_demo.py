#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""trawl_demo.py — uji TRAWL lewat POST /scrape (stdlib saja).

Dipakai workflow .github/workflows/trawl-demo.yml. Dua target:
  1. kontrol  — halaman biasa (harusnya Tier 1, cepat)
  2. target   — halaman yang diharapkan dijaga Cloudflare

Tiap target di-sapu 2x supaya kelihatan efek reuse sesi
(first request vs repeat).
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

API = "http://127.0.0.1:8191"
OUT_JSON = "trawl-demo.json"


def scrape(url, **kw):
    """-> (data, error, http_code, wall_seconds)."""
    body = json.dumps(dict({"url": url, "maxTimeout": 120000}, **kw)).encode()
    req = urllib.request.Request(
        API + "/scrape", data=body,
        headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            data = json.loads(r.read() or b"{}")
        err, code = None, 200
    except urllib.error.HTTPError as e:
        raw = e.read() or b"{}"
        try:
            data = json.loads(raw)
        except ValueError:
            data = {"error": raw[:300].decode("utf-8", "replace")}
        err = "%s: %s" % (e.code, data.get("error") or data.get("message") or "?")
        code = e.code
    except Exception as e:                       # noqa: BLE001
        data, err, code = {}, "%s: %s" % (type(e).__name__, e), 0
    return data, err, code, time.time() - t0


def title_of(html):
    m = re.search(r"<title[^>]*>(.*?)</title>", html or "", re.I | re.S)
    if not m:
        return "(tanpa <title>)"
    return re.sub(r"\s+", " ", m.group(1)).strip()[:70]


def main():
    raw = (sys.argv[1] if len(sys.argv) > 1 else "").strip() or \
        "https://example.com,https://nowsecure.nl"
    urls = [u.strip() for u in raw.split(",") if u.strip()]
    if len(urls) == 1:
        cases = [("target-1", urls[0])]
    else:
        # yang pertama = kontrol (halaman biasa), sisanya target uji
        cases = [("kontrol", urls[0])] + \
            [("target-%d" % i, u) for i, u in enumerate(urls[1:], 1)]

    print("=" * 78)
    print("TRAWL demo — API %s" % API)
    print("=" * 78)

    results = []
    for label, url in cases:
        for pass_no in (1, 2):
            data, err, code, wall = scrape(url)
            row = {"label": label, "url": url, "pass": pass_no,
                   "http": code, "wallSec": round(wall, 2), "error": err}
            if err is None:
                html = data.get("html") or ""
                row.update({
                    "tier": data.get("tier"),
                    "statusCode": data.get("statusCode"),
                    "totalMs": data.get("totalMs"),
                    "sessionCached": data.get("sessionCached"),
                    "timings": data.get("timings"),
                    "captchasSolved": data.get("captchasSolved") or [],
                    "waf": (data.get("waf") or {}).get("products") or [],
                    "htmlBytes": len(html),
                    "title": title_of(html),
                    "finalUrl": data.get("url"),
                    "userAgent": data.get("userAgent"),
                })
                fn = "trawl-demo-%s-p%d.html" % (label, pass_no)
                with open(fn, "w", encoding="utf-8") as f:
                    f.write(html)
                row["file"] = fn
            results.append(row)

            head = "%-9s ke-%d  " % (label, pass_no)
            if err:
                print("%sGAGAL  http=%s  %.1fs  %s" % (head, code, wall, err))
                for t in (data.get("timings") or []):
                    print("            tier %s: %s %sms%s" % (
                        t.get("tier"), t.get("status"), t.get("durationMs"),
                        "  (%s)" % t.get("reason") if t.get("reason") else ""))
            else:
                print("%sTIER %s  status=%s  totalMs=%s  wall=%.1fs  "
                      "cached=%s  html=%dB" % (
                          head, data.get("tier"), data.get("statusCode"),
                          data.get("totalMs"), wall, data.get("sessionCached"),
                          len(data.get("html") or "")))
                print("            title=%r" % row["title"])
                if row["waf"]:
                    print("            waf=%s" % ", ".join(row["waf"]))
                if row["captchasSolved"]:
                    print("            captcha terpecahkan: %s" %
                          ", ".join(row["captchasSolved"]))
                for t in (data.get("timings") or []):
                    print("            tier %s: %s %sms%s" % (
                        t.get("tier"), t.get("status"), t.get("durationMs"),
                        "  (%s)" % t.get("reason") if t.get("reason") else ""))
            print()

    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)

    # --- ringkasan ---
    print("=" * 78)
    seen = set()
    for r in results:
        if not r["label"].startswith("target") or r["label"] in seen:
            continue
        seen.add(r["label"])
        ok = [x for x in results
              if x["label"] == r["label"] and not x["error"]]
        if ok:
            first = ok[0]
            print("KESIMPULAN %s (%s): BERHASIL — tier %s, %s ms, "
                  "status %s" % (r["label"], r["url"], first.get("tier"),
                                 first.get("totalMs"),
                                 first.get("statusCode")))
            print("  judul halaman: %s" % first.get("title"))
        else:
            print("KESIMPULAN %s (%s): GAGAL — lihat baris 'timings' "
                  "di atas untuk penyebabnya." % (r["label"], r["url"]))
    print("Ringkasan tersimpan di %s" % OUT_JSON)
    print("=" * 78)


if __name__ == "__main__":
    main()
