import argparse
import getpass
import hashlib
import hmac
import ipaddress
import json
import logging

import os
import re
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from http.cookies import SimpleCookie
from pathlib import Path
from wsgiref.simple_server import WSGIServer, make_server
from socketserver import ThreadingMixIn

ROOT = Path(__file__).resolve().parent
DATA = Path(os.getenv("FRIENDFLIX_DATA", ROOT.parent / "FriendFlix-Daten")).resolve()
FILES = DATA / "media"
ORIGIN = os.getenv("FRIENDFLIX_ORIGIN", "http://127.0.0.1:8765").rstrip("/")
SECURE = ORIGIN.startswith("https://")
MAX_FILE = 100 * 1024 * 1024
WEEK = 7 * 86400
LAN_NETWORKS = tuple(map(ipaddress.IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
FORMATS = {"image/jpeg", "image/png", "image/webp", "video/mp4", "video/webm"}
ASSETS = {"/": "index.html", "/app.js": "app.js", "/style.css": "style.css"}


class Error(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


@contextmanager
def database():
    with closing(sqlite3.connect(DATA / "friendflix.sqlite3", timeout=20, isolation_level="IMMEDIATE")) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        yield db


def initialize():
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    FILES.mkdir(mode=0o700, exist_ok=True)
    with database() as db:
        db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password TEXT NOT NULL, bio TEXT NOT NULL DEFAULT '',
            admin INTEGER NOT NULL DEFAULT 0, active INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS sessions (
            token TEXT PRIMARY KEY, user_id INTEGER REFERENCES users ON DELETE CASCADE,
            expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS invites (token TEXT PRIMARY KEY, expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS albums (
            id INTEGER PRIMARY KEY, title TEXT NOT NULL, owner INTEGER REFERENCES users);
        CREATE TABLE IF NOT EXISTS media (
            id INTEGER PRIMARY KEY AUTOINCREMENT, file TEXT UNIQUE NOT NULL,
            title TEXT NOT NULL, mime TEXT NOT NULL, owner INTEGER REFERENCES users,
            album INTEGER REFERENCES albums ON DELETE SET NULL,
            created INTEGER NOT NULL DEFAULT (unixepoch()));
        CREATE TABLE IF NOT EXISTS likes (
            media INTEGER REFERENCES media ON DELETE CASCADE,
            user_id INTEGER REFERENCES users, PRIMARY KEY(media, user_id));
        CREATE TABLE IF NOT EXISTS comments (
            id INTEGER PRIMARY KEY, media INTEGER REFERENCES media ON DELETE CASCADE,
            user_id INTEGER REFERENCES users, body TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS attempts (
            scope TEXT PRIMARY KEY, count INTEGER NOT NULL, until INTEGER NOT NULL);
        """)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    value = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=32768, r=8, p=1,
                           maxmem=64 * 1024 * 1024)
    return salt + ":" + value.hex()


def field(data, key, limit, minimum=1):
    value = data.get(key)
    if not isinstance(value, str) or not minimum <= len(value.strip()) <= limit:
        raise Error("400 Bad Request", f"{key}: Bitte {minimum} bis {limit} Zeichen eingeben.")
    return value.strip()


def add_user(db, data, admin=0):
    name = field(data, "name", 30, 3)
    password = field(data, "passwort", 128, 12)
    if not re.fullmatch(r"[\w .-]+", name):
        raise Error("400 Bad Request", "Der Name darf Buchstaben, Zahlen, Leerzeichen, Punkte, Bindestriche und Unterstriche enthalten.")
    try:
        return db.execute("INSERT INTO users(name,password,admin) VALUES (?,?,?)",
                          (name, password_hash(password), admin)).lastrowid
    except sqlite3.IntegrityError:
        raise Error("409 Conflict", "Dieser Name ist bereits vergeben.") from None


def session(db, user_id):
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM sessions WHERE expires <= ?", (int(time.time()),))
    db.execute("INSERT INTO sessions VALUES (?,?,?)", (digest(token), user_id, int(time.time()) + WEEK))
    return cookie(token, WEEK)


def cookie(token, age):
    return ("Set-Cookie", f"friendflix={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}"
            + ("; Secure" if SECURE else ""))


def respond(start, status, body, mime="application/json; charset=utf-8", extra=(), length=None):
    if not isinstance(body, bytes) and length is None:
        body = json.dumps(body, ensure_ascii=False).encode()
    headers = [
        ("Content-Type", mime), ("Content-Length", str(len(body) if length is None else length)),
        ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"),
        ("Cache-Control", "private, no-store"),
        ("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; "
         "img-src 'self'; media-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"),
    ]
    if SECURE:
        headers.append(("Strict-Transport-Security", "max-age=31536000"))
    start(status, headers + list(extra))
    return [body] if isinstance(body, bytes) else body


def length_of(env, maximum):
    try:
        length = int(env.get("CONTENT_LENGTH") or 0)
    except ValueError:
        raise Error("400 Bad Request", "Ungültige Dateigröße.") from None
    if length > maximum:
        raise Error("413 Payload Too Large", "Die Anfrage ist zu groß.")
    if length < 1:
        raise Error("400 Bad Request", "Die Anfrage ist leer.")
    return length


def read_json(env):
    if env.get("CONTENT_TYPE", "").split(";")[0] != "application/json":
        raise Error("415 Unsupported Media Type", "Ungültiges Anfrageformat.")
    try:
        data = json.loads(env["wsgi.input"].read(length_of(env, 16384)))
        if isinstance(data, dict):
            return data
    except (ValueError, UnicodeError):
        pass
    raise Error("400 Bad Request", "Ungültige Eingabe.")


def limit_auth(scope):
    now = int(time.time())
    with database() as db:
        db.execute("DELETE FROM attempts WHERE until <= ?", (now,))
        row = db.execute("""INSERT INTO attempts VALUES (?,1,?)
            ON CONFLICT(scope) DO UPDATE SET count=count+1 RETURNING count""", (scope, now + 600)).fetchone()
    if row[0] > 12:
        raise Error("429 Too Many Requests", "Zu viele Versuche. Warte zehn Minuten.")


def require(condition, status="404 Not Found", message="Dieser Eintrag ist nicht verfügbar."):
    if not condition:
        raise Error(status, message)


def permitted(user, obj):
    require(obj and (user["admin"] or obj["owner"] == user["id"]),
            "403 Forbidden", "Dafür fehlt dir die Berechtigung.")


def file_mime(head):
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        return "image/webp"
    if head[4:8] == b"ftyp" and (head[8:12] in (b"isom", b"iso2", b"mp41", b"mp42", b"avc1", b"M4V ", b"dash")
                                or b"mp4" in head[16:64]):
        return "video/mp4"
    if head.startswith(b"\x1a\x45\xdf\xa3") and b"\x42\x82\x84webm" in head:
        return "video/webm"


def upload(env, db, user, token):
    from urllib.parse import unquote
    size = length_of(env, MAX_FILE)
    title = field({"Titel": unquote(env.get("HTTP_X_TITLE", ""))}, "Titel", 100)
    album = env.get("HTTP_X_ALBUM") or None
    if album:
        require(db.execute("SELECT 1 FROM albums WHERE id=?", (album,)).fetchone(),
                "400 Bad Request", "Dieses Album existiert nicht mehr.")
    stream = env["wsgi.input"]
    head = stream.read(min(size, 4096))
    mime = file_mime(head)
    require(mime in FORMATS and mime == env.get("CONTENT_TYPE"), "415 Unsupported Media Type",
            "Erlaubt sind JPEG, PNG, WebP, MP4 und WebM mit passender Dateisignatur.")
    path = FILES / secrets.token_hex(24)
    try:
        with path.open("xb") as output:
            output.write(head)
            remaining = size - len(head)
            while remaining:
                chunk = stream.read(min(remaining, 65536))
                require(chunk, "400 Bad Request", "Der Upload wurde unterbrochen.")
                output.write(chunk)
                remaining -= len(chunk)
        db.execute("BEGIN IMMEDIATE")
        authorized = db.execute("""SELECT 1 FROM sessions s JOIN users u ON u.id=s.user_id
                                   WHERE s.token=? AND s.expires>? AND u.active=1""",
                                (token, int(time.time()))).fetchone()
        require(authorized, "401 Unauthorized", "Bitte melde dich zuerst an.")
        if album:
            require(db.execute("SELECT 1 FROM albums WHERE id=?", (album,)).fetchone(),
                    "400 Bad Request", "Dieses Album existiert nicht mehr.")
        media_id = db.execute("INSERT INTO media(file,title,mime,owner,album) VALUES (?,?,?,?,?)",
                              (path.name, title, mime, user["id"], album)).lastrowid
        db.commit()
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return {"id": media_id}


def stream_file(env, start, row):
    try:
        handle = (FILES / row["file"]).open("rb")
    except FileNotFoundError:
        raise Error("404 Not Found", "Die Datei fehlt.") from None
    size = os.fstat(handle.fileno()).st_size
    first, last = 0, size - 1
    status, headers = "200 OK", [("Accept-Ranges", "bytes")]
    requested = env.get("HTTP_RANGE")
    if requested:
        part = re.fullmatch(r"bytes=(\d{0,20})-(\d{0,20})", requested)
        if part and (part[1] or part[2]):
            if part[1]:
                first = int(part[1])
                last = min(last, int(part[2])) if part[2] else last
            else:
                first = max(0, size - int(part[2]))
        if not part or not (part[1] or part[2]) or first > last:
            handle.close()
            return respond(start, "416 Range Not Satisfiable", b"", "text/plain", extra=[("Content-Range", f"bytes */{size}")])
        status = "206 Partial Content"
        headers.append(("Content-Range", f"bytes {first}-{last}/{size}"))
    count = last - first + 1

    if env["REQUEST_METHOD"] == "HEAD":
        handle.close()
        return respond(start, status, [], row["mime"], headers, count)

    def chunks():
        with handle:
            handle.seek(first)
            left = count
            while left:
                block = handle.read(min(left, 65536))
                if not block:
                    break
                yield block
                left -= len(block)

    return respond(start, status, chunks(), row["mime"], headers, count)


def app(env, start):
    try:
        return route(env, start)
    except Error as error:
        return respond(start, error.status, {"error": error.message})
    except Exception:
        logging.exception("FriendFlix-Anfrage fehlgeschlagen")
        return respond(start, "500 Internal Server Error", {"error": "Die Anfrage konnte nicht verarbeitet werden."})


def route(env, start):
    path, method = env["PATH_INFO"], env["REQUEST_METHOD"]
    if method == "GET" and path in ASSETS:
        asset = ROOT / ASSETS[path]
        mime = {"/": "text/html", "/app.js": "text/javascript", "/style.css": "text/css"}[path]
        return respond(start, "200 OK", asset.read_bytes(), mime + "; charset=utf-8")
    require(path.startswith(("/api/", "/datei/")))
    if method not in ("GET", "HEAD"):
        require(env.get("HTTP_ORIGIN") == ORIGIN, "403 Forbidden", "Diese Anfrage stammt von einer fremden Adresse.")
    cookies = SimpleCookie()
    try:
        cookies.load(env.get("HTTP_COOKIE", ""))
    except Exception:
        pass
    token = digest(cookies["friendflix"].value) if "friendflix" in cookies else ""
    now = int(time.time())
    if method == "POST" and path in ("/api/login", "/api/register"):
        # The supplied Caddy service overwrites this header, and the app port is private.
        peer = env.get("REMOTE_ADDR", "") or "local"
        if os.getenv("FRIENDFLIX_PROXY") == "caddy":
            peer = env.get("HTTP_X_FRIENDFLIX_CLIENT") or peer
        limit_auth(peer)
    with database() as db:
        user = db.execute("""SELECT u.id,u.name,u.bio,u.admin FROM users u JOIN sessions s ON s.user_id=u.id
                             WHERE s.token=? AND s.expires>? AND u.active=1""", (token, now)).fetchone()
        result, headers = {}, []
        if method == "GET" and path == "/api/me":
            result = {"user": dict(user) if user else None}
        elif method == "POST" and path == "/api/login":
            data = read_json(env)
            name = field(data, "name", 30)
            password = field(data, "passwort", 128)
            account = db.execute("SELECT * FROM users WHERE name=?", (name,)).fetchone()
            saved = account["password"] if account else "00000000000000000000000000000000:" + "0" * 128
            valid = hmac.compare_digest(saved, password_hash(password, saved.split(":")[0]))
            require(valid and account and account["active"], "401 Unauthorized", "Anmeldung fehlgeschlagen.")
            db.execute("DELETE FROM sessions WHERE token=?", (token,))
            headers.append(session(db, account["id"]))
        elif method == "POST" and path == "/api/register":
            data = read_json(env)
            invite = digest(field(data, "einladung", 100))
            used = db.execute("DELETE FROM invites WHERE token=? AND expires>?", (invite, now))
            require(used.rowcount == 1, "403 Forbidden", "Die Einladung ist ungültig oder bereits verwendet.")
            headers.append(session(db, add_user(db, data)))
        else:
            require(user, "401 Unauthorized", "Bitte melde dich zuerst an.")
            if method == "POST" and path != "/api/upload":
                db.execute("BEGIN IMMEDIATE")
                user = db.execute("""SELECT u.id,u.name,u.bio,u.admin FROM users u JOIN sessions s ON s.user_id=u.id
                                     WHERE s.token=? AND s.expires>? AND u.active=1""", (token, now)).fetchone()
                require(user, "401 Unauthorized", "Bitte melde dich zuerst an.")
            if method == "GET" and path == "/api/library":
                result = {
                    "media": [dict(row) for row in db.execute("""SELECT m.id,m.title,m.mime,m.owner,m.album,m.created,u.name,
                          (SELECT count(*) FROM likes WHERE media=m.id) AS likes,
                          EXISTS(SELECT 1 FROM likes WHERE media=m.id AND user_id=?) AS liked
                          FROM media m JOIN users u ON u.id=m.owner ORDER BY m.id DESC""", (user["id"],))],
                    "albums": [dict(row) for row in db.execute("SELECT * FROM albums ORDER BY title")],
                    "members": [dict(row) for row in db.execute("SELECT id,name,bio,admin FROM users WHERE active=1 ORDER BY name")],
                }
            elif method == "POST" and path == "/api/logout":
                db.execute("DELETE FROM sessions WHERE token=?", (token,))
                headers.append(cookie("", 0))
            elif method == "POST" and path == "/api/profile":
                db.execute("UPDATE users SET bio=? WHERE id=?", (field(read_json(env), "bio", 300, 0), user["id"]))
            elif method == "POST" and path == "/api/album":
                db.execute("INSERT INTO albums(title,owner) VALUES (?,?)",
                           (field(read_json(env), "Titel", 100), user["id"]))
            elif method == "POST" and path == "/api/upload":
                result = upload(env, db, user, token)
            elif path.startswith("/api/admin/"):
                require(user["admin"], "403 Forbidden", "Nur für die Verwaltung.")
                if method == "POST" and path == "/api/admin/invite":
                    code = secrets.token_urlsafe(18)
                    db.execute("DELETE FROM invites WHERE expires<=?", (now,))
                    db.execute("INSERT INTO invites VALUES (?,?)", (digest(code), now + 3 * 86400))
                    result = {"code": code}
                elif method == "POST" and path == "/api/admin/revoke":
                    db.execute("DELETE FROM invites WHERE token=?", (digest(field(read_json(env), "code", 100)),))
                elif method == "GET" and path == "/api/admin/users":
                    result = [dict(row) for row in db.execute("SELECT id,name,admin,active FROM users ORDER BY name")]
                elif method == "POST" and path == "/api/admin/access":
                    data = read_json(env)
                    target = data.get("id")
                    require(type(target) is int and isinstance(data.get("active"), bool), "400 Bad Request", "Ungültige Eingabe.")
                    changed = db.execute("UPDATE users SET active=? WHERE id=? AND admin=0", (data["active"], target))
                    require(changed.rowcount, "403 Forbidden", "Dieses Konto kann hier nicht geändert werden.")
                    db.execute("DELETE FROM sessions WHERE user_id=?", (target,))
                else:
                    raise Error("404 Not Found", "Diese Funktion existiert nicht.")
            else:
                result = item(env, start, db, user, path, method)
                if path.startswith("/datei/"):
                    return result
        db.commit()
        return respond(start, "200 OK", result, extra=headers)


def item(env, start, db, user, path, method):
    match = re.fullmatch(r"/(datei|api/(?:comments|like|move|delete-media|delete-comment|delete-album))/([0-9]{1,18})", path)
    require(match)
    action, key = match[1], int(match[2])
    if method == "POST" and action == "api/delete-album":
        permitted(user, db.execute("SELECT * FROM albums WHERE id=?", (key,)).fetchone())
        db.execute("DELETE FROM albums WHERE id=?", (key,))
        return {}
    if method == "POST" and action == "api/delete-comment":
        permitted(user, db.execute("SELECT user_id AS owner FROM comments WHERE id=?", (key,)).fetchone())
        db.execute("DELETE FROM comments WHERE id=?", (key,))
        return {}
    media = db.execute("SELECT * FROM media WHERE id=?", (key,)).fetchone()
    require(media)
    if action == "datei" and method in ("GET", "HEAD"):
        return stream_file(env, start, media)
    if action == "api/comments":
        if method == "GET":
            return [dict(row) for row in db.execute("""SELECT c.id,c.body,c.user_id,u.name FROM comments c
                           JOIN users u ON u.id=c.user_id WHERE c.media=? ORDER BY c.id""", (key,))]
        if method == "POST":
            db.execute("INSERT INTO comments(media,user_id,body) VALUES (?,?,?)",
                       (key, user["id"], field(read_json(env), "Kommentar", 1000)))
            return {}
    if method == "POST":
        if action == "api/like":
            liked = db.execute("DELETE FROM likes WHERE media=? AND user_id=?", (key, user["id"])).rowcount
            if not liked:
                db.execute("INSERT INTO likes VALUES (?,?)", (key, user["id"]))
            return {}
        if action == "api/move":
            permitted(user, media)
            album = read_json(env).get("album")
            require(album is None or (type(album) is int and db.execute(
                "SELECT 1 FROM albums WHERE id=?", (album,)).fetchone()),
                "400 Bad Request", "Dieses Album existiert nicht.")
            db.execute("UPDATE media SET album=? WHERE id=?", (album, key))
            return {}
        if action == "api/delete-media":
            permitted(user, media)
            # Remove access first. A Windows file in use may need offline cleanup.
            db.execute("DELETE FROM media WHERE id=?", (key,))
            db.commit()
            try:
                (FILES / media["file"]).unlink(missing_ok=True)
            except OSError:
                logging.warning("Private Datei konnte noch nicht entfernt werden: %s", media["file"])
                return {"pendingCleanup": True}
            return {}
    raise Error("405 Method Not Allowed", "Diese Aktion ist hier nicht verfügbar.")


class LocalServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True

    def get_request(self):
        conn, address = super().get_request()
        conn.settimeout(60)
        return conn, address


def main():
    global ORIGIN
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["serve", "admin", "cleanup"])
    parser.add_argument("--name")
    parser.add_argument("--lan", metavar="IPV4", help="WLAN-Test über die private IPv4-Adresse dieses PCs")
    args = parser.parse_args()
    host = "127.0.0.1"
    if args.lan:
        if args.command != "serve" or ORIGIN != "http://127.0.0.1:8765":
            parser.error("--lan ist nur beim lokalen Start mit serve verfügbar.")
        try:
            address = ipaddress.IPv4Address(args.lan)
        except ValueError:
            parser.error("Bitte die IPv4-Adresse des PCs aus ipconfig angeben.")
        if not any(address in network for network in LAN_NETWORKS):
            parser.error("Bitte eine private IPv4-Adresse aus deinem Heimnetz eingeben.")
        host = str(address)
        ORIGIN = f"http://{host}:8765"
    initialize()
    if args.command == "admin":
        name = args.name or input("Admin-Name: ")
        password = getpass.getpass("Passwort (mindestens 12 Zeichen): ")
        if password != getpass.getpass("Passwort wiederholen: "):
            parser.exit(1, "Passwörter stimmen nicht überein.\n")
        try:
            with database() as db:
                add_user(db, {"name": name, "passwort": password}, admin=1)
        except Error as error:
            parser.exit(1, error.message + "\n")
        print("Admin-Konto erstellt.")
    elif args.command == "cleanup":
        with database() as db:
            known = {row[0] for row in db.execute("SELECT file FROM media")}
        removed = 0
        for path in FILES.iterdir():
            if re.fullmatch(r"[0-9a-f]{48}", path.name) and path.name not in known:
                path.unlink()
                removed += 1
        print(f"{removed} ungenutzte Dateien entfernt.")
    elif ORIGIN == f"http://{host}:8765":
        try:
            server = make_server(host, 8765, app, server_class=LocalServer)
        except OSError as error:
            parser.exit(1, f"Start fehlgeschlagen. Prüfe die IPv4-Adresse und beende ggf. den bisherigen FriendFlix-Server. ({error})\n")
        with server:
            print(f"FriendFlix läuft {'im WLAN' if args.lan else 'lokal'} auf {ORIGIN}", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
    else:
        parser.exit(1, "Für HTTPS bitte die Hosting-Anleitung verwenden.\n")


if __name__ == "__main__":
    main()
