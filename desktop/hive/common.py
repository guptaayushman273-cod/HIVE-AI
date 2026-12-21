import json
import os
from pathlib import Path
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

ROOT = Path(os.environ.get('HIVE_ROOT', Path(__file__).resolve().parents[1])).resolve()
DATA = ROOT / 'data'
DATA.mkdir(parents=True, exist_ok=True)
DB = DATA / 'hive.sqlite3'
CONFIG = json.loads((ROOT / 'config.json').read_text(encoding='utf-8'))

def now():
    return datetime.now(timezone.utc).isoformat()

@contextmanager
def connect():
    db = sqlite3.connect(DB, timeout=20)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('PRAGMA foreign_keys=ON')
    try:
        with db:
            yield db
    finally:
        db.close()

def initialize():
    with connect() as db:
        db.executescript('''
        CREATE TABLE IF NOT EXISTS control(id INTEGER PRIMARY KEY CHECK(id=1), mode TEXT NOT NULL, epoch INTEGER NOT NULL);
        INSERT OR IGNORE INTO control VALUES(1,'ready',0);
        CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, goal TEXT NOT NULL, status TEXT NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL, plan TEXT NOT NULL DEFAULT '[]', outputs TEXT NOT NULL DEFAULT '[]', result TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '', rating INTEGER, epoch INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS agents(id TEXT PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL, instructions TEXT NOT NULL, created TEXT NOT NULL, uses INTEGER NOT NULL DEFAULT 0, score INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS memories(id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks(id), content TEXT NOT NULL, sources TEXT NOT NULL, status TEXT NOT NULL, created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT NOT NULL, kind TEXT NOT NULL, task_id TEXT, message TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS skills(id TEXT PRIMARY KEY, name TEXT NOT NULL, instructions TEXT NOT NULL, version INTEGER NOT NULL, status TEXT NOT NULL, created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY, text TEXT NOT NULL, created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS source_locations(url TEXT NOT NULL, document_id TEXT NOT NULL REFERENCES documents(id), retrieved TEXT NOT NULL, PRIMARY KEY(url,document_id));
        CREATE TABLE IF NOT EXISTS chats(id TEXT PRIMARY KEY, title TEXT NOT NULL, created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS messages(id TEXT PRIMARY KEY, chat_id TEXT NOT NULL REFERENCES chats(id), task_id TEXT, role TEXT NOT NULL, content TEXT NOT NULL, created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT OR IGNORE INTO settings VALUES('idle_enabled','true');
        INSERT OR IGNORE INTO settings VALUES('last_interaction','0');
        INSERT OR IGNORE INTO settings VALUES('last_background','0');
        ''')
        columns={r['name'] for r in db.execute('PRAGMA table_info(tasks)')}
        if 'sources' not in columns:
            db.execute("ALTER TABLE tasks ADD COLUMN sources TEXT NOT NULL DEFAULT '[]'")
        for name, default in [('learning','{}'),('reused_memory','[]')]:
            if name not in columns:
                db.execute(f"ALTER TABLE tasks ADD COLUMN {name} TEXT NOT NULL DEFAULT '{default}'")
        for name, default in [('kind','legacy'),('chat_id',''),('route',''),('artifact',''),('strategy','{}')]:
            if name not in columns: db.execute(f"ALTER TABLE tasks ADD COLUMN {name} TEXT NOT NULL DEFAULT '{default}'")
        mcols={r['name'] for r in db.execute('PRAGMA table_info(memories)')}
        if 'fingerprint' not in mcols: db.execute("ALTER TABLE memories ADD COLUMN fingerprint TEXT NOT NULL DEFAULT ''")
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS memory_fingerprint ON memories(fingerprint) WHERE fingerprint<>''")
        from .warehouse import pack
        for task in db.execute("SELECT id,sources FROM tasks WHERE sources LIKE '%\"text\"%'").fetchall():
            db.execute('UPDATE tasks SET sources=? WHERE id=?',(json.dumps(pack(db,json.loads(task['sources']))),task['id']))
        from .agent_registry import consolidate
        from .curriculum import seed_curriculum
        consolidate(db)
        seed_curriculum(db)
        from .learning_mode import ensure_schema
        ensure_schema(db)
        db.execute('PRAGMA user_version=6')

def rows(sql, args=()):
    with connect() as db:
        return [dict(r) for r in db.execute(sql, args).fetchall()]

def event(db, kind, message, task_id=None):
    db.execute('INSERT INTO events(time,kind,task_id,message) VALUES(?,?,?,?)', (now(),kind,task_id,message[:6000]))
