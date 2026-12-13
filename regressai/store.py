import sqlite3, json, os
from pathlib import Path

def connect():
    path=Path(os.getenv('REGRESSAI_DB','data/runs.sqlite3')); path.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(path,timeout=10); db.execute('CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, started TEXT NOT NULL, report TEXT NOT NULL)'); return db

def save(report):
    with connect() as db: db.execute('INSERT OR REPLACE INTO runs VALUES (?,?,?)',(report['id'],report['started'],json.dumps(report)))
def get(run_id):
    with connect() as db: row=db.execute('SELECT report FROM runs WHERE id=?',(run_id,)).fetchone()
    return json.loads(row[0]) if row else None

def history():
    with connect() as db: rows=db.execute('SELECT report FROM runs ORDER BY started DESC LIMIT 50').fetchall()
    return [{k:r.get(k) for k in ('id','started','target','mode','status')}|{'findings':len(r['findings']),'checks':len(r['checks'])} for (raw,) in rows for r in [json.loads(raw)]]
