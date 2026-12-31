"""フォントプレビューのサーバー。fonts/ を読み取り、コメントを data/ のSQLiteに保存する。"""
import hashlib
import json
import logging
import os
import sqlite3
import threading
from contextlib import closing
from datetime import datetime
from pathlib import Path

from flask import Flask, Response, jsonify, request, send_file

from fontinfo import PARSER_VERSION, extract_face, read_faces

BASE = Path(__file__).resolve().parent
SUFFIXES = {".ttf": "font/ttf", ".otf": "font/otf", ".ttc": "font/collection",
            ".otc": "font/collection", ".woff": "font/woff", ".woff2": "font/woff2"}
MAX_COMMENT = 20_000
SAMPLE_PREFIX = "sample:"
LIST_KEYS = ("family", "familyEn", "style", "fullName", "version", "kind", "weight",
             "weightName", "format", "axes", "widths")

SCHEMA = """
CREATE TABLE IF NOT EXISTS comments (
  path TEXT NOT NULL,              -- fonts/ からの相対パス
  face INTEGER NOT NULL,           -- TTC内の番号(通常は0)
  ps_name TEXT NOT NULL,           -- ファイル名が変わったときの照合用
  label TEXT NOT NULL,
  comment TEXT NOT NULL DEFAULT '',
  comment_version TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (path, face)
);
CREATE TABLE IF NOT EXISTS parsed (
  path TEXT PRIMARY KEY,
  signature TEXT NOT NULL,
  json TEXT NOT NULL
);
"""


def face_id(path, face):
    return hashlib.sha256(f"{path}#{face}".encode("utf-8", "surrogateescape")).hexdigest()[:16]


class Library:
    def __init__(self, font_dir, sample_dir, data_dir):
        self.font_dir, self.sample_dir, self.data_dir = font_dir, sample_dir, data_dir
        self.db_path = data_dir / "fonts.db"
        self.face_dir = data_dir / "faces"
        self.lock = threading.RLock()
        self.cache = {}  # path → (signature, {"faces":[…]} または {"error":…})
        font_dir.mkdir(parents=True, exist_ok=True)
        self.face_dir.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.executescript(SCHEMA)

    def connect(self):
        db = sqlite3.connect(self.db_path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    @staticmethod
    def _files(root):
        found = []
        for folder, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for name in names:
                file = Path(folder, name)
                if not name.startswith(".") and file.suffix.lower() in SUFFIXES and file.is_file():
                    found.append(file)
        return sorted(found)

    def _parse(self, db, key, file, signature):
        cached = self.cache.get(key)
        if cached and cached[0] == signature:
            return cached[1]
        row = db.execute("SELECT * FROM parsed WHERE path=?", (key,)).fetchone()
        if row and row["signature"] == signature:
            result = json.loads(row["json"])
        else:
            try:
                result = {"faces": read_faces(file)}
                db.execute("INSERT OR REPLACE INTO parsed VALUES (?,?,?)",
                           (key, signature, json.dumps(result, ensure_ascii=False)))
            except Exception as e:  # 壊れたファイルが1つあっても一覧は出す
                logging.warning("読み取れません: %s (%s: %s)", file, type(e).__name__, e)
                result = {"error": "フォントとして読み取れませんでした"}
        self.cache[key] = (signature, result)
        return result

    def scan(self):
        """現在のフォント一覧とエラー、コメント行を返す。"""
        with self.lock, closing(self.connect()) as db, db:
            files = [(f.relative_to(self.font_dir).as_posix(), f) for f in self._files(self.font_dir)]
            is_sample = not files
            if is_sample:
                files = [(SAMPLE_PREFIX + f.name, f) for f in self._files(self.sample_dir)]
            fonts, errors = {}, []
            for key, file in files:
                shown = key.removeprefix(SAMPLE_PREFIX)
                try:
                    shown.encode("utf-8")
                    st = file.stat()
                except UnicodeEncodeError:
                    errors.append({"file": os.fsencode(shown).decode("utf-8", "replace"),
                                   "error": "ファイル名の文字コードがUTF-8ではありません"})
                    continue
                except FileNotFoundError:
                    continue
                signature = f"{PARSER_VERSION}-{st.st_size}-{st.st_mtime_ns}-{st.st_ctime_ns}"
                result = self._parse(db, key, file, signature)
                if "error" in result:
                    errors.append({"file": shown, "error": result["error"]})
                    continue
                for index, info in enumerate(result["faces"]):
                    fid = face_id(key, index)
                    token = hashlib.sha256(signature.encode()).hexdigest()[:12]
                    fonts[fid] = {"id": fid, "key": key, "face": index, "path": file,
                                  "faces": len(result["faces"]), "file": shown,
                                  "size": st.st_size, "mtime": st.st_mtime,
                                  "token": token, "info": info}
            present = {key for key, _ in files}
            self._sync_comments(db, fonts, present)
            rows = {(r["path"], r["face"]): dict(r) for r in db.execute("SELECT * FROM comments")}
            shown_rows = {(f["key"], f["face"]) for f in fonts.values()}
            orphans = [r for k, r in rows.items() if r["comment"] and k not in shown_rows
                       and k[0] not in present]
            for f in fonts.values():
                f["row"] = rows[(f["key"], f["face"])]
            return {"fonts": fonts, "errors": errors, "sample": is_sample, "orphans": orphans}

    @staticmethod
    def _sync_comments(db, fonts, present):
        """コメントはパスに結び付ける。上書きしてもパスは同じなので残る。
        初めて見るパスには、ファイルが消えた同名フォント(PostScript名)のコメントを引き継ぐ。"""
        for f in fonts.values():
            where = (f["key"], f["face"])
            info = f["info"]
            label = info["fullName"] or info["family"] or f["file"]
            known = db.execute("SELECT 1 FROM comments WHERE path=? AND face=?", where).fetchone()
            if known:
                db.execute("UPDATE comments SET ps_name=?, label=? WHERE path=? AND face=?"
                           " AND (ps_name<>? OR label<>?)",
                           (info["psName"], label, *where, info["psName"], label))
                continue
            lost = [r for r in db.execute(
                "SELECT * FROM comments WHERE ps_name=? AND ps_name<>'' AND comment<>''",
                (info["psName"],)) if r["path"] not in present]
            if len(lost) == 1:
                db.execute("UPDATE comments SET path=?, face=?, label=? WHERE path=? AND face=?",
                           (*where, label, lost[0]["path"], lost[0]["face"]))
            else:
                db.execute("INSERT INTO comments (path, face, ps_name, label) VALUES (?,?,?,?)",
                           (*where, info["psName"], label))

    def save_comment(self, font, comment):
        now = datetime.now().astimezone().isoformat(timespec="seconds")
        with self.lock, closing(self.connect()) as db, db:
            db.execute("UPDATE comments SET comment=?, comment_version=?, updated_at=?"
                       " WHERE path=? AND face=?",
                       (comment, font["info"]["version"], now, font["key"], font["face"]))
        return {"comment": comment, "commentVersion": font["info"]["version"], "updatedAt": now}

    def face_file(self, font, repair=False):
        """ブラウザに渡すファイル。コレクションの1書体や補正版は、別ファイルに作って保存しておく。"""
        if not repair and font["faces"] == 1 and font["path"].suffix.lower() not in (".ttc", ".otc"):
            return font["path"], SUFFIXES[font["path"].suffix.lower()]
        target = self.face_dir / f"{font['id']}-{font['token']}{'-repaired' if repair else ''}.bin"
        with self.lock:
            if not target.exists():
                data = extract_face(font["path"], font["face"], repair)
                for old in self.face_dir.glob(f"{font['id']}-*"):
                    if font["token"] not in old.name:
                        old.unlink()
                tmp = target.with_suffix(".tmp")
                tmp.write_bytes(data)
                tmp.replace(target)
        return target, "font/otf" if font["info"]["outline"] == "CFF" else "font/ttf"


def comment_fields(row):
    return {"comment": row["comment"], "commentVersion": row["comment_version"],
            "updatedAt": row["updated_at"]}


def create_app(font_dir=None, data_dir=None, sample_dir=None):
    fonts = Path(font_dir or os.environ.get("FONT_DIR") or BASE / "fonts").expanduser().resolve()
    data = Path(data_dir or os.environ.get("FONT_DATA") or BASE / "data").expanduser().resolve()
    library = Library(fonts, Path(sample_dir or BASE / "sample"), data)

    app = Flask(__name__, static_folder="static", static_url_path="/static")
    app.config["MAX_CONTENT_LENGTH"] = 256 * 1024
    app.json.ensure_ascii = False

    def fail(message, code):
        return jsonify(error=message), code

    @app.after_request
    def headers(response: Response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        if "Cache-Control" not in response.headers or not response.cache_control.max_age:
            response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/")
    def index():
        return send_file(BASE / "static" / "index.html")

    @app.get("/api/fonts")
    def list_fonts():
        state = library.scan()
        items = [{"id": f["id"], "file": f["file"], "token": f["token"],
                  "hasComment": bool(f["row"]["comment"]),
                  **{k: f["info"][k] for k in LIST_KEYS}} for f in state["fonts"].values()]
        items.sort(key=lambda f: ((f["family"] or f["file"]).casefold(), f["weight"] or 0, f["file"]))
        return jsonify(
            fonts=items, errors=state["errors"], sample=state["sample"], fontDir=str(fonts),
            orphans=[{"file": r["path"].removeprefix(SAMPLE_PREFIX), "label": r["label"],
                      **comment_fields(r)} for r in state["orphans"]])

    @app.get("/api/fonts/<fid>")
    def font_detail(fid):
        font = library.scan()["fonts"].get(fid)
        if not font:
            return fail("フォントが見つかりません", 404)
        return jsonify(id=fid, file=font["file"], face=font["face"], faces=font["faces"],
                       size=font["size"], mtime=font["mtime"], token=font["token"],
                       **font["info"], **comment_fields(font["row"]))

    @app.put("/api/fonts/<fid>/comment")
    def put_comment(fid):
        body = request.get_json(silent=True)
        comment = body.get("comment") if isinstance(body, dict) else None
        if not isinstance(comment, str):
            return fail("コメントの形式が正しくありません", 400)
        if len(comment) > MAX_COMMENT:
            return fail(f"コメントは{MAX_COMMENT:,}文字までです", 400)
        font = library.scan()["fonts"].get(fid)
        if not font:
            return fail("フォントが見つかりません。一覧を更新してください", 404)
        return jsonify(library.save_comment(font, comment.strip()))

    @app.get("/font/<fid>")
    def font_file(fid):
        font = library.scan()["fonts"].get(fid)
        if not font:
            return fail("フォントが見つかりません", 404)
        try:
            path, mime = library.face_file(font, request.args.get("repair") == "1")
        except Exception:
            logging.exception("書体を取り出せません: %s", font["file"])
            return fail("書体を取り出せませんでした", 500)
        fresh = request.args.get("v") == font["token"]
        response = send_file(path, mimetype=mime, max_age=31536000 if fresh else 0)
        if fresh:
            response.cache_control.private = True
            response.cache_control.public = None
            response.cache_control.no_cache = None
        return response

    return app


if __name__ == "__main__":
    from waitress import serve

    logging.basicConfig(level=logging.INFO)
    host, port = os.environ.get("HOST", "127.0.0.1"), int(os.environ.get("PORT", "8096"))
    print(f"http://{host}:{port}/")
    serve(create_app(), host=host, port=port, threads=4)
