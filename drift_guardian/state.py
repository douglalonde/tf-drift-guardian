import sqlite3, hashlib, time, os

class State:
    def __init__(self, path):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("""create table if not exists findings(
            id text primary key, project text, address text, action text, diff text,
            actor text, confidence text, status text, jira text, first_seen real, last_notified real)""")
        self.db.commit()

    @staticmethod
    def fid(project, address, diff):
        return hashlib.sha1(("%s|%s|%s" % (project, address, diff)).encode()).hexdigest()[:12]

    def get(self, fid):
        r = self.db.execute("select id,project,address,action,diff,actor,confidence,status,jira from findings where id=?", (fid,)).fetchone()
        return None if not r else dict(zip("id project address action diff actor confidence status jira".split(), r))

    def upsert_new(self, f):
        self.db.execute("insert or ignore into findings values(?,?,?,?,?,?,?,?,?,?,?)",
            (f["id"], f["project"], f["address"], f["action"], f["diff"], f.get("actor"), f.get("confidence"), "new", None, time.time(), None))
        self.db.commit()

    def set(self, fid, **kw):
        for k, v in kw.items():
            self.db.execute("update findings set %s=? where id=?" % k, (v, fid))
        self.db.commit()
