#!/usr/bin/env python3
import os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import os_bot as ob

st, url, raw = ob.req("GET", "/user/bonus")
h = raw.decode("utf-8", "replace")
t = ob.clean(h)
print("len", len(h))
m = re.search(r"Next chest in\s*([0-9]+):([0-9]{2})", t)
print("mnc:", m.group(0) if m else None)
i = t.find("Next chest")
print("ctx:", t[max(0, i - 80):i + 120] if i != -1 else "NOT FOUND")
print("cid present:", "reward_gate_captcha_id" in h)
print("JAR:", list(ob.JAR))
