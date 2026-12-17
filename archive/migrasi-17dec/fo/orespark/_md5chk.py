import py_compile, hashlib
p = r"D:\bots\orespark\os_bot.py"
b = open(p, "rb").read()
print("size", len(b), "md5", hashlib.md5(b).hexdigest())
print("head", b[:20])
try:
    py_compile.compile(p, doraise=True)
    print("COMPILE_REMOTE_OK")
except Exception as e:
    print("COMPILE FAIL:", e)
lines = b.decode("utf-8", "replace").split("\n")
for i in range(104, 112):
    print(i+1, lines[i][:100])
