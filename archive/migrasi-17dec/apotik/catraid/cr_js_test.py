import sys, time, json
sys.path.insert(0, r"C:\Users\sshuser")
import trawl_captcha as tc

def p(*a):
    print(*a, flush=True)

sid = "cr-js2-%d" % (int(time.time()) % 1000000)
p("session:", tc._new_session(sid))
try:
    c, r = tc._scrape(sid, "https://catraid.com/user/battle", solve=False,
                      max_timeout_ms=60000)
    p("scrape:", c)

    # A) async IIFE — timeout pendek dulu utk cek apakah eval menunggu promise
    jsA = ("(async()=>{const r=await fetch('/user/battle?state=1',"
           "{credentials:'same-origin'});const t=await r.text();"
           "return r.status+'|'+t.slice(0,60);})()")
    t0 = time.time()
    vA = tc._ev(sid, jsA, timeout=15)
    p("A async:", repr(vA)[:200], "| %.1fs" % (time.time() - t0))

    # B) sync XHR
    jsB = ("(()=>{const x=new XMLHttpRequest();"
           "x.open('GET','/user/battle?state=1',false);x.send();"
           "return x.status+'|'+x.responseText.slice(0,60);})()")
    t0 = time.time()
    vB = tc._ev(sid, jsB, timeout=15)
    p("B syncxhr:", repr(vB)[:200], "| %.1fs" % (time.time() - t0))

    # C) sync XHR POST body urlencoded
    jsC = ("(()=>{const x=new XMLHttpRequest();"
           "x.open('POST','/user/battle',false);"
           "x.setRequestHeader('Content-Type',"
           "'application/x-www-form-urlencoded; charset=UTF-8');"
           "x.setRequestHeader('X-Requested-With','XMLHttpRequest');"
           "x.send('foo=1');return x.status+'|'+x.responseText.slice(0,60);})()")
    t0 = time.time()
    vC = tc._ev(sid, jsC, timeout=15)
    p("C post:", repr(vC)[:200], "| %.1fs" % (time.time() - t0))
finally:
    tc._drop(sid)
p("SELESAI")
