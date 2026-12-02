#!/usr/bin/env python3
"""Phone Files — browse your Android phone's storage from the Mac over wireless debugging (adb).

Run:  python3 phonefiles.py      then open http://127.0.0.1:8765
Only listens on 127.0.0.1, so nothing on your network can reach it.
"""
import hashlib
import json
import mimetypes
import os
import re
import secrets
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = int(os.environ.get("PHONEFILES_PORT", "8765"))
HERE = Path(__file__).resolve().parent
CACHE = Path.home() / "Library" / "Caches" / "PhoneFiles"
SAVE_DIR = Path.home() / "Downloads" / "Phone Files"
CACHE_LIMIT = 2 * 1024**3  # keep at most ~2 GB of opened files
ADB = shutil.which("adb") or next(
    (p for p in ["/opt/homebrew/bin/adb", "/usr/local/bin/adb",
                 str(Path.home() / "Library/Android/sdk/platform-tools/adb")] if os.path.exists(p)),
    "adb")

SCRCPY = shutil.which("scrcpy") or next(
    (p for p in ["/opt/homebrew/bin/scrcpy", "/usr/local/bin/scrcpy"] if os.path.exists(p)), None)
MIRROR_LOG = Path.home() / "Library" / "Logs" / "PhoneFiles-mirror.log"
QUALITY = {  # tuned for Wi-Fi
    "fast": ["-m", "1024", "-b", "4M", "--max-fps", "30"],
    "balanced": ["-m", "1600", "-b", "8M", "--max-fps", "60"],
    "high": ["-b", "16M", "--max-fps", "60"],
}

state = {"serial": None, "qr": None, "mirror": None}
lock = threading.Lock()


# ---------------------------------------------------------------- adb helpers
def adb(*args, serial=None, timeout=30, check=False):
    cmd = [ADB] + (["-s", serial] if serial else []) + list(args)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError("adb timed out: " + " ".join(args[:2]))
    if check and r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip() or "adb failed")
    return r


def devices():
    out = adb("devices", "-l", timeout=10).stdout.splitlines()[1:]
    devs = []
    for line in out:
        parts = line.split()
        if len(parts) < 2:
            continue
        info = dict(p.split(":", 1) for p in parts[2:] if ":" in p)
        devs.append({
            "serial": parts[0],
            "state": parts[1],
            "model": info.get("model", "").replace("_", " "),
            "wireless": ":" in parts[0] or "_adb-tls-connect" in parts[0],
        })
    # The same phone can show up twice (by IP and by its network name) — keep one entry per phone.
    seen, unique = set(), []
    for d in devs:
        hw = hw_serial(d["serial"]) if d["state"] == "device" else None
        if hw and hw in seen:
            continue
        if hw:
            seen.add(hw)
        unique.append(d)
    return unique


_hw = {}


def hw_serial(serial):
    if serial not in _hw:
        r = adb("shell", "getprop ro.serialno", serial=serial, timeout=5)
        _hw[serial] = r.stdout.strip() or serial
    return _hw[serial]


def current_serial():
    devs = [d for d in devices() if d["state"] == "device"]
    if not devs:
        state["serial"] = None
        return None
    if state["serial"] not in [d["serial"] for d in devs]:
        wireless = [d for d in devs if d["wireless"]]
        state["serial"] = (wireless or devs)[0]["serial"]
    return state["serial"]


def need_serial():
    s = current_serial()
    if not s:
        raise RuntimeError("No phone connected. Turn on Wireless debugging and connect first.")
    return s


def mdns_services():
    out = adb("mdns", "services", timeout=10).stdout.splitlines()
    svcs = []
    for line in out:
        parts = line.split()
        if len(parts) >= 3 and "._tcp" in parts[1]:
            svcs.append({"name": parts[0], "type": parts[1].rstrip("."), "addr": parts[2]})
    return svcs


def auto_connect():
    """Connect to every phone advertising wireless debugging on the network (only works once paired)."""
    connected = []
    for s in mdns_services():
        if s["type"].startswith("_adb-tls-connect"):
            r = adb("connect", s["addr"], timeout=15)
            if "connected" in r.stdout and "cannot" not in r.stdout and "failed" not in r.stdout:
                connected.append(s["addr"])
    return connected


def sh(cmd, serial, timeout=60):
    return adb("shell", cmd, serial=serial, timeout=timeout)


def remote_stat(path, serial):
    r = sh(f"stat -L -c '%s|%Y' -- {shlex.quote(path)}", serial)
    if r.returncode != 0:
        raise RuntimeError("File not found on phone: " + path)
    size, mtime = r.stdout.strip().split("|")
    return int(size), int(mtime)


def list_dir(path, serial):
    q = shlex.quote(path)
    r = sh(f"cd {q} 2>/dev/null || exit 3; stat -L -c '%F|%s|%Y|%n' -- * 2>/dev/null; true", serial)
    if r.returncode == 3:
        raise RuntimeError("Can't open folder: " + path)
    items = []
    for line in r.stdout.splitlines():
        parts = line.split("|", 3)
        if len(parts) != 4:
            continue
        kind, size, mtime, name = parts
        items.append({
            "name": name,
            "dir": kind == "directory",
            "size": int(size) if size.isdigit() else 0,
            "mtime": int(mtime) if mtime.isdigit() else 0,
        })
    items.sort(key=lambda i: (not i["dir"], i["name"].lower()))
    return items


def find_files(root, exts, name, serial):
    conds = [f"-iname {shlex.quote('*.' + e)}" for e in exts] or ["-true"]
    expr = "\\( " + " -o ".join(conds) + " \\)"
    if name:
        expr += f" -iname {shlex.quote('*' + name + '*')}"
    cmd = (f"find {shlex.quote(root.rstrip('/') + '/')} \\( -path '*/Android/data' -o -path '*/Android/obb' "
           f"-o -name '.*' \\) -prune -o -type f {expr} -exec stat -c '%s|%Y|%n' {{}} + 2>/dev/null; true")
    r = sh(cmd, serial, timeout=120)
    items = []
    for line in r.stdout.splitlines():
        parts = line.split("|", 2)
        if len(parts) == 3 and parts[0].isdigit():
            items.append({"path": parts[2], "name": parts[2].rsplit("/", 1)[-1],
                          "size": int(parts[0]), "mtime": int(parts[1]), "dir": False})
    items.sort(key=lambda i: -i["mtime"])
    return items


def cached_copy(path, serial):
    """Pull the file once into the Mac cache; reopening the same unchanged file is instant."""
    size, mtime = remote_stat(path, serial)
    key = hashlib.sha1(f"{serial}|{path}|{size}|{mtime}".encode()).hexdigest()[:16]
    CACHE.mkdir(parents=True, exist_ok=True)
    dest = CACHE / f"{key}{Path(path).suffix.lower()}"
    if dest.exists() and dest.stat().st_size == size:
        os.utime(dest)
        return dest
    tmp = dest.with_suffix(dest.suffix + ".part")
    with open(tmp, "wb") as f:
        p = subprocess.run([ADB, "-s", serial, "exec-out", "cat " + shlex.quote(path)],
                           stdout=f, stderr=subprocess.PIPE, timeout=1800)
    if p.returncode != 0 or tmp.stat().st_size != size:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("Transfer failed: " + (p.stderr.decode(errors="ignore").strip() or "size mismatch"))
    tmp.rename(dest)
    prune_cache()
    return dest


def prune_cache():
    files = sorted((f for f in CACHE.glob("*") if f.is_file()), key=lambda f: f.stat().st_mtime, reverse=True)
    total = 0
    for f in files:
        total += f.stat().st_size
        if total > CACHE_LIMIT:
            f.unlink(missing_ok=True)


def mirror_running():
    p = state["mirror"]
    return bool(p and p.poll() is None)


def start_mirror(opts):
    if not SCRCPY:
        raise RuntimeError("scrcpy isn't installed. Install it with:  brew install scrcpy")
    if mirror_running():
        return
    serial = need_serial()
    model = next((d["model"] for d in devices() if d["serial"] == serial), "") or "Phone"
    args = [SCRCPY, "-s", serial, f"--window-title={model} — Mirror"]
    args += QUALITY.get(opts.get("quality"), QUALITY["balanced"])
    if opts.get("screenOff"):
        args += ["--turn-screen-off", "--stay-awake"]
    if not opts.get("audio", True):
        args += ["--no-audio"]
    if opts.get("onTop"):
        args += ["--always-on-top"]
    env = dict(os.environ, ADB=ADB)
    MIRROR_LOG.parent.mkdir(parents=True, exist_ok=True)
    log = open(MIRROR_LOG, "w")
    p = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, env=env)
    state["mirror"] = p
    for _ in range(25):  # give scrcpy a moment to fail loudly (bad codec, phone locked, etc.)
        if p.poll() is not None:
            tail = MIRROR_LOG.read_text(errors="ignore").strip().splitlines()[-4:]
            err = [l for l in tail if "ERROR" in l] or tail
            raise RuntimeError("Mirror stopped: " + " ".join(err).replace("ERROR:", "").strip())
        time.sleep(0.1)


def stop_mirror():
    p = state["mirror"]
    if p and p.poll() is None:
        p.terminate()
        try:
            p.wait(timeout=3)
        except subprocess.TimeoutExpired:
            p.kill()
    state["mirror"] = None


def unique_path(folder, name):
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / name
    stem, suf, n = dest.stem, dest.suffix, 1
    while dest.exists():
        dest = folder / f"{stem} ({n}){suf}"
        n += 1
    return dest


# ---------------------------------------------------------------- HTTP server
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_json(self, data, code=200):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def body_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    ALLOWED = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}

    def trusted(self, post):
        """Only our own page may use the API: blocks other websites (CSRF) and DNS-rebinding tricks."""
        if self.headers.get("Host", "") not in self.ALLOWED:
            return False
        origin = self.headers.get("Origin")
        if origin and urllib.parse.urlparse(origin).netloc not in self.ALLOWED:
            return False
        # A custom header can't be sent cross-site without a CORS preflight, which this server never approves.
        return not post or self.headers.get("X-PhoneFiles") == "1"

    def do_GET(self):
        if not self.trusted(post=False):
            self.send_error(403)
            return
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        try:
            if u.path == "/":
                body = (HERE / "index.html").read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif u.path == "/api/ping":
                self.send_json({"ok": True})
            elif u.path == "/api/status":
                devs = devices()
                self.send_json({"devices": devs, "serial": current_serial(), "adb": ADB,
                               "mirroring": mirror_running(), "scrcpy": bool(SCRCPY)})
            elif u.path == "/api/ls":
                s = need_serial()
                path = q.get("path", "/sdcard")
                self.send_json({"path": path, "items": list_dir(path, s)})
            elif u.path == "/api/find":
                s = need_serial()
                exts = [e for e in q.get("ext", "").split(",") if e]
                self.send_json({"items": find_files(q.get("root", "/sdcard"), exts, q.get("q", ""), s)})
            elif u.path == "/file":
                self.serve_file(q["path"], q.get("dl") == "1")
            else:
                self.send_error(404)
        except Exception as e:  # noqa: BLE001
            self.send_json({"error": str(e)}, 400)

    def serve_file(self, path, download):
        f = cached_copy(path, need_serial())
        size = f.stat().st_size
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        start, end = 0, size - 1
        rng = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if rng and size:
            if rng.group(1):
                start = int(rng.group(1))
                end = int(rng.group(2)) if rng.group(2) else size - 1
            else:
                start = max(0, size - int(rng.group(2)))
            end = min(end, size - 1)
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        name = urllib.parse.quote(path.rsplit("/", 1)[-1])
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(max(0, end - start + 1)))
        self.send_header("Content-Disposition",
                         f"{'attachment' if download else 'inline'}; filename*=UTF-8''{name}")
        self.end_headers()
        with open(f, "rb") as fh:
            fh.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = fh.read(min(1 << 20, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)

    def do_POST(self):
        if not self.trusted(post=True):
            self.send_error(403)
            return
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        try:
            if u.path == "/api/upload":
                self.upload(q["dir"], urllib.parse.unquote(self.headers["X-Filename"]))
                return
            data = self.body_json()
            if u.path == "/api/connect":
                r = adb("connect", data["addr"].strip(), timeout=15)
                out = (r.stdout + r.stderr).strip()
                ok = "connected" in out and "cannot" not in out and "failed" not in out
                self.send_json({"ok": ok, "message": out})
            elif u.path == "/api/pair":
                r = adb("pair", data["addr"].strip(), data["code"].strip(), timeout=20)
                out = (r.stdout + r.stderr).strip()
                ok = "Successfully paired" in out
                if ok:
                    time.sleep(1.5)
                    auto_connect()
                self.send_json({"ok": ok, "message": out})
            elif u.path == "/api/auto":
                got = auto_connect()
                self.send_json({"ok": bool(got) or bool(current_serial()), "connected": got})
            elif u.path == "/api/select":
                state["serial"] = data["serial"]
                self.send_json({"ok": True})
            elif u.path == "/api/disconnect":
                adb("disconnect", timeout=10)
                state["serial"] = None
                self.send_json({"ok": True})
            elif u.path == "/api/qr/start":
                state["qr"] = {"name": "phonefiles-" + secrets.token_hex(3),
                               "pass": secrets.token_hex(4), "t": time.time()}
                qr = state["qr"]
                self.send_json({"text": f"WIFI:T:ADB;S:{qr['name']};P:{qr['pass']};;"})
            elif u.path == "/api/qr/poll":
                self.send_json(self.qr_poll())
            elif u.path == "/api/open":
                f = cached_copy(data["path"], need_serial())
                nice = CACHE / "open" / data["path"].rsplit("/", 1)[-1]
                nice.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, nice)
                subprocess.run(["open", str(nice)])
                self.send_json({"ok": True})
            elif u.path == "/api/save":
                f = cached_copy(data["path"], need_serial())
                dest = unique_path(SAVE_DIR, data["path"].rsplit("/", 1)[-1])
                shutil.copyfile(f, dest)
                subprocess.run(["open", "-R", str(dest)])
                self.send_json({"ok": True, "saved": str(dest)})
            elif u.path == "/api/mirror":
                start_mirror(data)
                self.send_json({"ok": True})
            elif u.path == "/api/mirror/stop":
                stop_mirror()
                self.send_json({"ok": True})
            elif u.path == "/api/quit":
                self.send_json({"ok": True})
                threading.Thread(target=self.server.shutdown).start()
            else:
                self.send_error(404)
        except Exception as e:  # noqa: BLE001
            self.send_json({"error": str(e)}, 400)

    def qr_poll(self):
        qr = state["qr"]
        if not qr:
            return {"status": "idle"}
        if current_serial() and qr.get("paired"):
            state["qr"] = None
            return {"status": "connected"}
        if qr.get("paired"):
            auto_connect()
            return {"status": "paired"}
        for s in mdns_services():
            if s["name"] == qr["name"] and s["type"].startswith("_adb-tls-pairing"):
                r = adb("pair", s["addr"], qr["pass"], timeout=20)
                if "Successfully paired" in r.stdout + r.stderr:
                    qr["paired"] = True
                    time.sleep(1.5)
                    auto_connect()
                    return {"status": "paired"}
                return {"status": "error", "message": (r.stdout + r.stderr).strip()}
        if time.time() - qr["t"] > 180:
            state["qr"] = None
            return {"status": "expired"}
        return {"status": "waiting"}

    def upload(self, folder, name):
        serial = need_serial()
        name = os.path.basename(name) or "upload"
        n = int(self.headers.get("Content-Length") or 0)
        tmpdir = CACHE / "upload"
        tmpdir.mkdir(parents=True, exist_ok=True)
        tmp = tmpdir / name
        with open(tmp, "wb") as f:
            while n > 0:
                chunk = self.rfile.read(min(1 << 20, n))
                if not chunk:
                    break
                f.write(chunk)
                n -= len(chunk)
        try:
            r = adb("push", str(tmp), folder.rstrip("/") + "/" + name, serial=serial, timeout=1800)
            if r.returncode != 0:
                raise RuntimeError((r.stderr or r.stdout).strip())
        finally:
            tmp.unlink(missing_ok=True)
        self.send_json({"ok": True})


def main():
    if not shutil.which(ADB) and not os.path.exists(ADB):
        sys.exit("adb not found. Install it with:  brew install android-platform-tools")
    adb("start-server", timeout=20)
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        print(f"Already running — opening http://127.0.0.1:{PORT}")
        webbrowser.open(f"http://127.0.0.1:{PORT}")
        return
    threading.Thread(target=auto_connect, daemon=True).start()
    url = f"http://127.0.0.1:{PORT}"
    print(f"Phone Files running at {url}  (Ctrl+C to stop)")
    if "--no-browser" not in sys.argv:
        webbrowser.open(url)
    def on_term(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, on_term)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop_mirror()


if __name__ == "__main__":
    main()
