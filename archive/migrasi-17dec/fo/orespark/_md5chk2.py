import py_compile, hashlib, os
for p in (r"D:\bots\orespark\os_bot_v2.py",):
    b = open(p, "rb").read()
    print("size", len(b), "md5", hashlib.md5(b).hexdigest())
    try:
        py_compile.compile(p, doraise=True)
        print("COMPILE OK")
    except Exception as e:
        print("COMPILE FAIL:", str(e)[:200])
