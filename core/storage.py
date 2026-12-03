"""Хранилище данных: SQLite (по умолчанию) или Firebase Firestore + резервная копия в GitHub.

Оба бэкенда реализуют один документный интерфейс:
insert / get / update / find / all / dump / load.
Коллекции: users, classes, tasks, submissions, achievements, reports.
"""
import base64
import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone

COLLECTIONS = ["users", "classes", "tasks", "submissions", "achievements", "reports", "lessons", "trainer_results", "journal", "journal_events"]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id() -> str:
    return uuid.uuid4().hex[:16]


class SQLiteStore:
    name = "SQLite"

    def __init__(self, path: str = "school.db"):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()
        with self.lock:
            self.conn.execute("CREATE TABLE IF NOT EXISTS docs (coll TEXT, id TEXT, data TEXT, "
                              "PRIMARY KEY (coll, id))")
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_coll ON docs(coll)")
            self.conn.commit()

    def insert(self, coll, doc):
        doc = dict(doc)
        doc.setdefault("id", new_id())
        doc.setdefault("created_at", now_iso())
        with self.lock:
            self.conn.execute("INSERT OR REPLACE INTO docs VALUES (?,?,?)",
                              (coll, doc["id"], json.dumps(doc, ensure_ascii=False)))
            self.conn.commit()
        return doc

    def get(self, coll, doc_id):
        with self.lock:
            row = self.conn.execute("SELECT data FROM docs WHERE coll=? AND id=?", (coll, doc_id)).fetchone()
        return json.loads(row[0]) if row else None

    def update(self, coll, doc_id, fields):
        doc = self.get(coll, doc_id)
        if doc is None:
            return None
        doc.update(fields)
        return self.insert(coll, doc)

    def find(self, coll, **eq):
        sql, params = "SELECT data FROM docs WHERE coll=?", [coll]
        for k, v in eq.items():
            sql += f" AND json_extract(data, '$.{k}') = ?"
            params.append(v)
        with self.lock:
            rows = self.conn.execute(sql, params).fetchall()
        return [json.loads(r[0]) for r in rows]

    def all(self, coll):
        return self.find(coll)

    def delete(self, coll, doc_id):
        with self.lock:
            self.conn.execute("DELETE FROM docs WHERE coll=? AND id=?", (coll, doc_id))
            self.conn.commit()

    def dump(self):
        return {c: self.all(c) for c in COLLECTIONS}

    def load(self, data):
        n = 0
        for c in COLLECTIONS:
            for d in data.get(c, []):
                self.insert(c, d)
                n += 1
        return n


class FirestoreStore:
    """Firebase Firestore с кэшем в памяти.

    Бесплатный тариф: 50 000 чтений и 20 000 записей в день. Без кэша каждая страница аналитики
    перечитывала бы тысячи документов. Поэтому коллекция читается из Firestore ОДИН раз
    (и затем раз в REFRESH_SEC), а все поиски идут по памяти; записи сразу уходят в Firestore
    и в кэш (write-through). Все сессии Streamlit работают в одном процессе — кэш общий.
    """
    name = "Firebase Firestore"
    REFRESH_SEC = 1800

    def __init__(self, service_account: dict, client=None, database_id: str = ""):
        if client is None:
            import firebase_admin
            from firebase_admin import credentials, firestore
            if not firebase_admin._apps:
                firebase_admin.initialize_app(credentials.Certificate(dict(service_account)))
            db_id = (database_id or "").strip()
            # базу с именем, отличным от (default), указывают в secrets: FIRESTORE_DATABASE = "имя"
            client = firestore.client(database_id=db_id) if db_id and db_id != "(default)" else firestore.client()
        self.database_id = (database_id or "(default)").strip()
        self.db = client
        self.project_id = dict(service_account or {}).get("project_id", "")
        self._cache, self._loaded_at = {}, {}
        self.lock = threading.RLock()
        self.reads = 0

    def _coll(self, coll):
        import time
        with self.lock:
            if coll not in self._cache or time.time() - self._loaded_at[coll] > self.REFRESH_SEC:
                docs = {}
                for snap in self.db.collection(coll).stream():
                    d = snap.to_dict() or {}
                    d.setdefault("id", snap.id)
                    docs[d["id"]] = d
                self.reads += len(docs)
                self._cache[coll], self._loaded_at[coll] = docs, time.time()
            return self._cache[coll]

    def insert(self, coll, doc):
        doc = dict(doc)
        doc.setdefault("id", new_id())
        doc.setdefault("created_at", now_iso())
        self.db.collection(coll).document(doc["id"]).set(doc)
        with self.lock:
            self._coll(coll)[doc["id"]] = doc
        return dict(doc)

    def get(self, coll, doc_id):
        d = self._coll(coll).get(doc_id)
        return dict(d) if d else None

    def update(self, coll, doc_id, fields):
        doc = self.get(coll, doc_id)
        if doc is None:
            return None
        doc.update(fields)
        return self.insert(coll, doc)

    def find(self, coll, **eq):
        return [dict(d) for d in list(self._coll(coll).values())
                if all(d.get(k) == v for k, v in eq.items())]

    def all(self, coll):
        return self.find(coll)

    def delete(self, coll, doc_id):
        self.db.collection(coll).document(doc_id).delete()
        with self.lock:
            self._coll(coll).pop(doc_id, None)

    def refresh(self):
        with self.lock:
            self._cache.clear()
            self._loaded_at.clear()

    def dump(self):
        return {c: self.all(c) for c in COLLECTIONS}

    def load(self, data):
        """Пакетная запись (по 400 документов), чтобы перенос данных шёл быстро."""
        n = 0
        for c in COLLECTIONS:
            docs = [dict(d) for d in data.get(c, []) if d.get("id")]
            for i in range(0, len(docs), 400):
                batch = self.db.batch()
                for d in docs[i:i + 400]:
                    batch.set(self.db.collection(c).document(d["id"]), d)
                batch.commit()
                with self.lock:
                    cache = self._coll(c)
                    for d in docs[i:i + 400]:
                        cache[d["id"]] = d
                n += len(docs[i:i + 400])
        return n


def firebase_config(secret_get):
    """Ключ Firebase из secrets: раздел [firebase] ИЛИ целый JSON-файл в FIREBASE_JSON."""
    raw = secret_get("FIREBASE_JSON")
    if raw:
        cfg = json.loads(raw) if isinstance(raw, str) else dict(raw)
    else:
        fb = secret_get("firebase")
        cfg = dict(fb) if fb else None
    if cfg and "private_key" in cfg:
        cfg["private_key"] = cfg["private_key"].replace("\\n", "\n")  # если \n попали как текст
    return cfg


# ---------- Резервная копия в GitHub (Contents API) ----------

def _gh(cfg):
    import requests
    return requests, {"Authorization": f"Bearer {cfg['token']}", "Accept": "application/vnd.github+json"}


def github_backup(store, cfg: dict) -> str:
    """cfg: token, repo ('owner/name'), branch, path. Сохраняет все данные в JSON-файл репозитория."""
    requests, headers = _gh(cfg)
    url = f"https://api.github.com/repos/{cfg['repo']}/contents/{cfg.get('path', 'data/backup.json')}"
    branch = cfg.get("branch", "main")
    sha = None
    r = requests.get(url, headers=headers, params={"ref": branch}, timeout=20)
    if r.status_code == 200:
        sha = r.json().get("sha")
    content = json.dumps(store.dump(), ensure_ascii=False, indent=1).encode("utf-8")
    body = {"message": f"backup {now_iso()}", "branch": branch,
            "content": base64.b64encode(content).decode()}
    if sha:
        body["sha"] = sha
    r = requests.put(url, headers=headers, json=body, timeout=30)
    r.raise_for_status()
    return r.json()["commit"]["html_url"]


def github_restore(store, cfg: dict) -> int:
    requests, headers = _gh(cfg)
    url = f"https://api.github.com/repos/{cfg['repo']}/contents/{cfg.get('path', 'data/backup.json')}"
    headers = dict(headers, Accept="application/vnd.github.raw+json")
    r = requests.get(url, headers=headers, params={"ref": cfg.get("branch", "main")}, timeout=30)
    r.raise_for_status()
    data = r.json()
    store.load(data)
    return sum(len(v) for v in data.values())


# ---------- Отдельные файлы в GitHub (планы уроков) ----------

def _contents_url(cfg, path):
    from urllib.parse import quote
    return f"https://api.github.com/repos/{cfg['repo']}/contents/{quote(path)}"


def github_save_file(cfg: dict, path: str, text: str, message: str) -> str:
    """Создаёт или обновляет файл в репозитории. Возвращает ссылку на файл."""
    requests, headers = _gh(cfg)
    url, branch = _contents_url(cfg, path), cfg.get("branch", "main")
    body = {"message": message, "branch": branch,
            "content": base64.b64encode(text.encode("utf-8")).decode()}
    r = requests.get(url, headers=headers, params={"ref": branch}, timeout=20)
    if r.status_code == 200:
        body["sha"] = r.json().get("sha")
    r = requests.put(url, headers=headers, json=body, timeout=30)
    r.raise_for_status()
    return r.json()["content"]["html_url"]


def github_list_dir(cfg: dict, folder: str) -> list:
    """Список файлов папки: [{name, path, html_url}]. Нет папки — пустой список."""
    requests, headers = _gh(cfg)
    r = requests.get(_contents_url(cfg, folder), headers=headers,
                     params={"ref": cfg.get("branch", "main")}, timeout=20)
    if r.status_code == 404:
        return []
    r.raise_for_status()
    return [{"name": f["name"], "path": f["path"], "html_url": f["html_url"]}
            for f in r.json() if f.get("type") == "file"]


def github_read_file(cfg: dict, path: str) -> str:
    requests, headers = _gh(cfg)
    headers = dict(headers, Accept="application/vnd.github.raw+json")
    r = requests.get(_contents_url(cfg, path), headers=headers,
                     params={"ref": cfg.get("branch", "main")}, timeout=20)
    r.raise_for_status()
    return r.content.decode("utf-8")
