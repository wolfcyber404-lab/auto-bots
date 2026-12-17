from curl_cffi import requests as cr
for imp in ("firefox133", "chrome131", "safari17_0"):
    try:
        r = cr.get("https://orespark.com/i/558", impersonate=imp, timeout=30)
        h = r.text
        print(imp, "->", r.status_code, "len", len(h),
              "| challenge:", "Just a moment" in h,
              "| csrf:", 'name="csrf"' in h,
              "| pick:", "Pick this one" in h)
    except Exception as e:
        print(imp, "ERR", str(e)[:120])
