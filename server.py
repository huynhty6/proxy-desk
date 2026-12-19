import ipaddress
import json
import os
import platform
import re
import secrets
import sqlite3
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

import requests
from flask import Flask, abort, jsonify, request


app = Flask(__name__)
app.config.update(MAX_CONTENT_LENGTH=2_000_000, TRUSTED_HOSTS=["127.0.0.1", "localhost"])
DATA = Path(os.environ.get("PROXY_DESK_DATA", Path.home() / ".proxy-desk"))
ECHO = "https://api64.ipify.org?format=json"
lock = threading.Lock()
job = {"running": False, "total": 0, "done": 0, "cancel": False, "error": ""}


@contextmanager
def database():
    with closing(sqlite3.connect(DATA / "desk.sqlite", timeout=15)) as db:
        db.row_factory = sqlite3.Row
        with db:
            yield db


def initialize():
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    with database() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS proxy (
            id INTEGER PRIMARY KEY, url TEXT UNIQUE NOT NULL, endpoint TEXT NOT NULL,
            scheme TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'new',
            ip TEXT, ms INTEGER, checked INTEGER, detail TEXT NOT NULL DEFAULT '')""")


def parse_proxy(line, default):
    if not line or len(line) > 1600 or any(c.isspace() or ord(c) < 32 for c in line):
        raise ValueError
    if "://" not in line:
        parts = line.split(":", 3)
        if len(parts) == 4 and parts[1].isdigit() and not line.startswith("["):
            host, port, user, password = parts
            line = f"{quote(user, safe='')}:{quote(password, safe='')}@{host}:{port}"
        line = default + "://" + line
    p = urlsplit(line)
    if (p.scheme not in ("http", "socks5", "socks5h") or not p.hostname
            or not p.port or p.path not in ("", "/") or p.query or p.fragment):
        raise ValueError
    host = p.hostname.encode("idna").decode()
    if ":" in host:
        host = f"[{ipaddress.IPv6Address(host)}]"
    elif not re.fullmatch(r"[A-Za-z0-9.-]+", host):
        raise ValueError
    endpoint = f"{host}:{p.port}"
    auth = ""
    if p.username is not None:
        if not p.username:
            raise ValueError
        auth = quote(unquote(p.username), safe="")
        if p.password is not None:
            auth += ":" + quote(unquote(p.password), safe="")
        auth += "@"
    scheme = "http" if p.scheme == "http" else "socks5h"
    return f"{scheme}://{auth}{endpoint}", endpoint, scheme


def probe(url):
    start = time.monotonic()
    try:
        with requests.Session() as session:
            session.trust_env = False
            with session.get(ECHO, proxies={"https": url}, timeout=(5, 8),
                             allow_redirects=False, stream=True) as response:
                if response.status_code != 200:
                    return "bad", None, None, f"Dịch vụ đo trả HTTP {response.status_code}"
                data = response.raw.read(513, decode_content=True)
                if len(data) > 512:
                    raise ValueError
                addr = ipaddress.ip_address(json.loads(data)["ip"])
                if not addr.is_global:
                    raise ValueError
        return "ok", str(addr), round(1000 * (time.monotonic() - start)), ""
    except requests.Timeout:
        reason = "Hết thời gian chờ"
    except requests.exceptions.SSLError:
        reason = "Không xác minh được TLS"
    except (requests.RequestException, OSError):
        reason = "Không kết nối được qua proxy"
    except (ValueError, TypeError, KeyError):
        reason = "Phản hồi IP không hợp lệ"
    return "bad", None, None, reason


def run_job(rows):
    def worker(row):
        with lock:
            if job["cancel"]:
                return
        state, ip, ms, detail = probe(row["url"])
        with database() as db:
            db.execute("""UPDATE proxy SET state=?, ip=?, ms=?, detail=?, checked=?
                          WHERE id=?""", (state, ip, ms, detail, int(time.time()), row["id"]))
        with lock:
            job["done"] += 1
    try:
        with ThreadPoolExecutor(max_workers=6) as pool:
            for _ in pool.map(worker, rows):
                pass
    except Exception:
        app.logger.error("Proxy check batch failed")
        with lock:
            job["error"] = "Lượt kiểm tra gặp lỗi. Hãy kiểm tra lại các dòng còn thiếu."
    finally:
        with lock:
            job["running"] = False


@app.before_request
def local_requests():
    password = app.config.get("DESK_PASSWORD")
    if password:
        auth = request.authorization
        supplied = (auth.password or "").encode() if auth and auth.type == "basic" else b""
        if not secrets.compare_digest(supplied, password) or auth.username != "admin":
            return "", 401, {"WWW-Authenticate": 'Basic realm="Tram mang", charset="UTF-8"'}
    if request.method == "POST":
        if not request.is_json or request.headers.get("X-Proxy-Desk") != "1":
            abort(403)
        origin = request.headers.get("Origin")
        if origin and origin != request.host_url.rstrip("/"):
            abort(403)


@app.after_request
def protect_response(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
    return response


@app.get("/")
def home():
    return app.send_static_file("index.html")


@app.get("/api/proxies")
def proxies():
    with database() as db:
        rows = db.execute("""SELECT id, endpoint, scheme, state, ip, ms, checked, detail
                             FROM proxy ORDER BY id""").fetchall()
    with lock:
        return jsonify(rows=[dict(r) for r in rows], job=dict(job))


@app.post("/api/import")
def import_proxies():
    data = request.get_json()
    if not isinstance(data, dict) or not isinstance(data.get("lines"), str):
        abort(400)
    default = data.get("scheme", "http")
    lines = data["lines"].splitlines()
    if default not in ("http", "socks5") or len(lines) > 5000:
        return jsonify(error="Mỗi lần nhập tối đa 5.000 dòng HTTP hoặc SOCKS5."), 400
    invalid, added, existing = [], 0, 0
    with database() as db:
        for number, raw in enumerate(lines, 1):
            if not raw.strip():
                continue
            try:
                parsed = parse_proxy(raw.strip(), default)
            except (ValueError, UnicodeError):
                invalid.append(number)
                continue
            result = db.execute("INSERT OR IGNORE INTO proxy(url,endpoint,scheme) VALUES(?,?,?)", parsed)
            added += result.rowcount
            existing += 1 - result.rowcount
    return jsonify(added=added, existing=existing, invalid=invalid)


@app.post("/api/check")
def check():
    data = request.get_json()
    if not isinstance(data, dict):
        abort(400)
    ident = data.get("id")
    if ident is not None and type(ident) is not int:
        abort(400)
    with lock:
        if job["running"]:
            return jsonify(error="Đang có một lượt kiểm tra."), 409
        with database() as db:
            if ident is None:
                rows = db.execute("SELECT id,url FROM proxy ORDER BY id").fetchall()
            else:
                rows = db.execute("SELECT id,url FROM proxy WHERE id=?", (ident,)).fetchall()
        if not rows:
            return jsonify(error="Không có proxy để kiểm tra."), 400
        job.update(running=True, cancel=False, total=len(rows), done=0, error="")
        threading.Thread(target=run_job, args=(rows,), daemon=True).start()
    return jsonify(queued=len(rows)), 202


@app.post("/api/cancel")
def cancel():
    with lock:
        if job["running"]:
            job["cancel"] = True
    return jsonify(ok=True)


@app.route("/api/client", methods=["GET", "POST"])
def local_client():
    action = "status"
    if request.method == "POST":
        data = request.get_json()
        if not isinstance(data, dict) or data.get("action") not in ("start", "stop"):
            abort(400)
        action = data["action"]
    if platform.system() != "Linux":
        return jsonify(available=False, status="Chức năng này dùng client EarnApp trên Linux.")
    from shutil import which
    binary = which("earnapp", path="/usr/local/bin:/usr/bin:/bin")
    if not binary:
        return jsonify(available=False, status="Chưa tìm thấy lệnh earnapp trên máy Linux.")
    try:
        if action != "status":
            change = subprocess.run([binary, action], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    stdin=subprocess.DEVNULL, timeout=10)
            if change.returncode:
                return jsonify(error=f"earnapp {action} trả mã {change.returncode}. Kiểm tra quyền của tài khoản chạy dashboard."), 409
        status = subprocess.run([binary, "status"], capture_output=True, text=True, errors="replace",
                                stdin=subprocess.DEVNULL, timeout=6)
    except subprocess.TimeoutExpired:
        return jsonify(error="Client chưa phản hồi kịp. Đọc lại trạng thái trước khi thử lại."), 504
    except OSError:
        return jsonify(error="Không gọi được chương trình earnapp."), 503
    output = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", status.stdout).strip()
    return jsonify(available=True, status=output[:800] or f"earnapp status trả mã {status.returncode}.")


def create_app():
    credentials = Path(os.environ["CREDENTIALS_DIRECTORY"])
    password = (credentials / "admin-password").read_bytes().strip()
    if not password:
        raise RuntimeError("Missing dashboard password")
    app.config.update(DESK_PASSWORD=password, TRUSTED_HOSTS=None)
    initialize()
    return app


if __name__ == "__main__":
    raise SystemExit("Trên Ubuntu, chạy: sudo bash install.sh")
