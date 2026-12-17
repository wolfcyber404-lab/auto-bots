"""ss_run2.py - launcher: pastikan Chrome hidup lalu jalankan ss_view2."""
import subprocess
import sys
import time
import urllib.request

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
PROFILE = r"C:\Users\botkasir\spaceshooter\chrome-profile"
PORT = 9224


def up():
    try:
        urllib.request.urlopen("http://127.0.0.1:%d/json/version" % PORT, timeout=3).read()
        return True
    except Exception:
        pass
    subprocess.Popen([CHROME, "--remote-debugging-port=%d" % PORT,
                      "--user-data-dir=" + PROFILE, "--no-first-run",
                      "--no-default-browser-check", "--window-size=1366,900",
                      "about:blank"],
                     creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(30):
        time.sleep(2)
        try:
            urllib.request.urlopen("http://127.0.0.1:%d/json/version" % PORT, timeout=3).read()
            return True
        except Exception:
            continue
    return False


script = sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\botkasir\spaceshooter\ss_view2.py"
print("chrome up:", up(), flush=True)
r = subprocess.run([sys.executable, "-u", script],
                   capture_output=True, text=True, timeout=300, encoding="utf-8", errors="replace")
print(r.stdout[-9000:])
if r.stderr:
    print("ERR:", r.stderr[-1500:])
