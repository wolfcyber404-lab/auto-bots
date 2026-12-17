import sys, re, time
sys.path.insert(0, r"D:\bots\orespark")
import os_bot as B
import imgmatch
for attempt in range(1, 4):
    print("=== attempt", attempt, "===")
    B.JAR.clear()
    st, url, raw = B.req("GET", "/i/558")
    html = raw.decode("utf-8", "replace")
    print("GET", st, "url", url[:60], "len", len(html))
    csrf = B.field(html, "csrf"); cid = B.field(html, "captcha_id")
    tm = re.search(r'Pick this one\s*<img[^>]*src="([^"]+)"', html)
    opts = re.findall(r'name="captcha_choice" value="([^"]+)"[^>]*><img src="([^"]+)"', html)
    print("csrf", bool(csrf), "cid", bool(cid), "tm", bool(tm), "opts", len(opts))
    if not (csrf and tm and opts):
        t = B.clean(html)
        print("CTX:", t[:200].replace("\n", " "))
        if "Just a moment" in html: print("*** CF CHALLENGE ***")
        time.sleep(3); continue
    try:
        tgt = B.fetch_img(tm.group(1).replace("&amp;", "&"))
        opt_imgs = [B.fetch_img(u.replace("&amp;", "&")) for _, u in opts]
        print("imgs", tgt.size, len(opt_imgs))
        ranked = imgmatch.match3(tgt, opt_imgs)
        choice = opts[ranked[0][1]][0]
        print("choice", choice, "rank", [r[1] for r in ranked])
    except Exception as e:
        print("IMG ERR:", repr(e)[:200]); time.sleep(3); continue
    st, url, raw = B.req("POST", "/#login", {
        "csrf": csrf, "auth_action": "smart",
        "login": B.EMAIL, "pass": B.PW,
        "captcha_id": cid, "captcha_choice": choice,
        "agree_terms": "1"}, referer=B.BASE + "/i/558")
    body = raw.decode("utf-8", "replace")
    print("POST", st, "url", url[:60], "Logout:", "Logout" in body)
    if "Logout" in body:
        print("LOGIN OK"); break
    t = B.clean(body)
    print("CTX2:", t[:250].replace("\n", " "))
    time.sleep(3)
