import sys, re, time, json
sys.path.insert(0, r"C:\Users\botkasir\crinf")
import crinf_bot as B
import trawl_captcha as tc
st, body = B.req("GET", "/faucet/")
info = B.parse_faucet(body)
print("countdown=", repr(info.get("countdown")), "csrf ok=", bool(info.get("csrf")))
print("prev_top=", B.top_claim_line(info.get("last5",""))[:70])
t0 = time.time()
tok = tc.solve_turnstile(B.BASE + "/faucet/", sitekey=B.SITEKEY, timeout=120, tag="utest")
print("solve %.1fs tok=%s" % (time.time()-t0, (tok[:25]+"...") if tok else "None"), "err=", tc.LAST_ERROR[:120])
if not tok: sys.exit(0)
st, body = B.req("POST", "/faucet/", {
    "csrfmiddlewaretoken": info["csrf"], "coin_type": "1",
    "created_at": B.created_at_now(), "captcha_type": "cf-turnstile",
    "cf-turnstile-response": tok}, referer=B.BASE + "/faucet/")
t = B.clean(body)
print("POST http=", st)
lm = re.search(r"LAST FIVE CLAIMS\s*(.*?)\s*CONDITIONS", t)
last5 = lm.group(1)[:260] if lm else t[:260]
print("last5 baru:", last5[:250])
for kw in ("Invalid", "success", "Congratulations", "already", "CLAIM AGAIN IN"):
    i = t.find(kw)
    if i != -1: print("ctx[%s]:" % kw, t[max(0,i-70):i+160].replace("\n"," ")[:230])
new_top = B.top_claim_line(last5)
print("top berubah:", new_top != B.top_claim_line(info.get("last5","")))
