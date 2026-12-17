import sys, re, time
sys.path.insert(0, r"D:\bots\orespark")
import os_bot as B
print("CURL flag awal:", B._CURL)
st, url, raw = B.req("GET", "/i/558")
h = raw.decode("utf-8", "replace")
print("GET", st, "len", len(h), "CURL flag:", B._CURL, "url", url[:60])
csrf = B.field(h, "csrf"); cid = B.field(h, "captcha_id")
tm = re.search(r"Pick this one\s*<img[^>]*src=\"([^\"]+)\"", h)
opts = re.findall(r"name=\"captcha_choice\" value=\"([^\"]+)\"[^>]*><img src=\"([^\"]+)\"", h)
print("csrf:", csrf[:16], "cid:", cid[:16], "tm:", bool(tm), "opts:", len(opts))
if not (tm and opts):
    print("PARSE GAGAL - ctx:", B.clean(h)[:200]); sys.exit(0)
import imgmatch
tgt = B.fetch_img(tm.group(1).replace("&amp;", "&"))
opt_imgs = [B.fetch_img(u.replace("&amp;", "&")) for _, u in opts]
print("imgs ok:", tgt.size, len(opt_imgs))
ranked = imgmatch.match3(tgt, opt_imgs)
choice = opts[ranked[0][1]][0]
print("choice:", choice, "rank:", [r[1] for r in ranked])
st, url, raw = B.req("POST", "/#login", {
    "csrf": csrf, "auth_action": "smart",
    "login": B.EMAIL, "pass": B.PW,
    "captcha_id": cid, "captcha_choice": choice,
    "agree_terms": "1"}, referer=B.BASE + "/i/558")
body = raw.decode("utf-8", "replace")
print("POST", st, "url", url[:70])
print("Logout:", "Logout" in body, "| err:", ("error" in body.lower()))
t = B.clean(body)
print("ctx:", t[:300])
print("is_logged_in:", B.is_logged_in())
