"""Run history and page images. Uses Postgres when DATABASE_URL is set, otherwise a local SQLite file."""
import io, json, os, sqlite3, threading, time, uuid
from pathlib import Path

HERE = Path(__file__).parent
class Store:
    def __init__(self, folder=None, url=None):
        self.reference = json.loads((HERE / "data/reference.json").read_text())
        self.url = url if url is not None else ("" if folder else os.getenv("DATABASE_URL", "").strip())
        self.dir = Path(folder or os.getenv("DATA_DIR", HERE.parent / "var"))
        self.lock, self.db = threading.RLock(), None
        blob = "bytea" if self.url else "blob"
        self._run("create table if not exists runs(id text primary key, created double precision, body text)")
        self._run(f"create table if not exists pages(run_id text, n integer, body {blob}, primary key(run_id, n))")
        for r in self.all():  # a restart mid-run would otherwise leave it spinning forever
            if r["status"] == "running": r["status"], r["error"] = "failed", "The server restarted during this run. Upload the invoice again."; self.save(r)

    def _connect(self):
        if self.url:
            import psycopg
            return psycopg.connect(self.url, autocommit=True, prepare_threshold=None, connect_timeout=15)
        self.dir.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(self.dir / "runs.db", check_same_thread=False, isolation_level=None)

    def _run(self, sql, args=()):
        """One statement. Free databases drop idle connections, so reconnect and try again."""
        if self.url: sql = sql.replace("?", "%s")
        with self.lock:
            for attempt in range(4):
                try:
                    if self.db is None: self.db = self._connect()
                    cur = self.db.execute(sql, args)
                    return cur.fetchall() if cur.description else []
                except Exception as e:
                    if not self.url or type(e).__name__ not in ("OperationalError", "InterfaceError", "AdminShutdown") or attempt == 3: raise
                    try: self.db and self.db.close()
                    except Exception: pass
                    self.db = None; time.sleep(.5 * attempt)

    def create(self, filename, stages, seeded=False, sample=None):
        run = dict(id=uuid.uuid4().hex[:10], created=time.time(), filename=filename[:120], seeded=seeded, sample=sample, status="running", stages=stages, pages=0, scanned=False,
                   reader=None, fields=None, boxes={}, vendor_id=None, po_number=None, decision=None, human=None, error=None)
        # "on conflict" makes this safe to repeat if the connection dropped after the first try was saved
        self._run("insert into runs values(?,?,?) on conflict (id) do nothing", (run["id"], run["created"], self._dump(run)))
        return run
    @staticmethod
    def _dump(run): return json.dumps(run).replace("\\u0000", "")  # Postgres-safe text
    def save(self, run):
        # update only: a run that finishes after "Reset demo" must not reappear
        self._run("update runs set body=? where id=?", (self._dump(run), run["id"]))
    def get(self, id):
        r = self._run("select body from runs where id=?", (id,))
        return json.loads(r[0][0]) if r else None
    def all(self): return [json.loads(r[0]) for r in self._run("select body from runs order by created desc")]
    @staticmethod
    def replaced(runs):
        """Ids of sample runs that were later run again. They stay in the history but no longer use up PO balance."""
        seen, old = set(), set()
        for r in runs:  # newest first
            if k := r.get("sample"): (old.add(r["id"]) if k in seen else seen.add(k))
        return old
    def save_pages(self, id, images):
        for i, im in enumerate(images):
            b = io.BytesIO(); im.save(b, "JPEG", quality=80)
            self._run("insert into pages values(?,?,?) on conflict (run_id, n) do nothing", (id, i, b.getvalue()))
    def page(self, id, n):
        r = self._run("select body from pages where run_id=? and n=?", (id, n)); return bytes(r[0][0]) if r else None
    def clear(self): self._run("delete from runs"); self._run("delete from pages")
