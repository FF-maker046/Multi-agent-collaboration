from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.config import get_data_dir

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS conversation_members (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    agent_key TEXT NOT NULL,
    display_name TEXT NOT NULL,
    role TEXT NOT NULL,
    engine TEXT NOT NULL DEFAULT 'default' CHECK(engine IN ('default', 'codex', 'agy', 'claude', 'deepseek', 'openai', 'custom', 'mock')),
    model TEXT NOT NULL DEFAULT '',
    sandbox TEXT NOT NULL DEFAULT 'workspace-write' CHECK(sandbox IN ('read-only', 'workspace-write')),
    system_prompt TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_conv_members_conv
    ON conversation_members(conversation_id, sort_order);

CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK(role IN ('user', 'assistant', 'system')),
    content TEXT NOT NULL,
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_messages_conv_created
    ON messages(conversation_id, created_at);

CREATE TABLE IF NOT EXISTS memories (
    id TEXT PRIMARY KEY,
    layer TEXT NOT NULL CHECK(layer IN ('profile', 'active', 'knowledge')),
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    tags_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active', 'done', 'archived')),
    pinned INTEGER NOT NULL DEFAULT 0,
    importance INTEGER NOT NULL DEFAULT 3,
    source_conversation_id TEXT,
    source_message_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_memories_layer_status
    ON memories(layer, status, pinned DESC, updated_at DESC);

CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
    title,
    content,
    tags_json,
    content='memories',
    content_rowid='rowid'
);

CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
    INSERT INTO memories_fts(rowid, title, content, tags_json)
    VALUES (new.rowid, new.title, new.content, new.tags_json);
END;

CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, title, content, tags_json)
    VALUES ('delete', old.rowid, old.title, old.content, old.tags_json);
END;

CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, title, content, tags_json)
    VALUES ('delete', old.rowid, old.title, old.content, old.tags_json);
    INSERT INTO memories_fts(rowid, title, content, tags_json)
    VALUES (new.rowid, new.title, new.content, new.tags_json);
END;

CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    engine TEXT NOT NULL CHECK(engine IN ('codex', 'agy', 'claude', 'deepseek', 'openai', 'custom', 'mock')),
    workdir TEXT NOT NULL,
    prompt TEXT NOT NULL,
    sandbox TEXT NOT NULL DEFAULT 'workspace-write' CHECK(sandbox IN ('read-only', 'workspace-write')),
    model TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK(status IN ('pending_approval', 'running', 'completed', 'failed', 'rejected', 'cancelled')),
    conversation_id TEXT,
    summary TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    exit_code INTEGER,
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_tasks_created ON tasks(created_at DESC);

CREATE TABLE IF NOT EXISTS task_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    content TEXT NOT NULL,
    raw_json TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_task_events_task ON task_events(task_id, id);

CREATE TABLE IF NOT EXISTS collab_runs (
    id TEXT PRIMARY KEY,
    conversation_id TEXT,
    title TEXT NOT NULL,
    goal TEXT NOT NULL,
    repo_dir TEXT NOT NULL,
    base_branch TEXT NOT NULL DEFAULT '',
    worktree_branch TEXT NOT NULL DEFAULT '',
    worktree_path TEXT NOT NULL DEFAULT '',
    mode TEXT NOT NULL DEFAULT 'auto' CHECK(mode IN ('auto', 'plan_first')),
    status TEXT NOT NULL CHECK(status IN (
        'planned', 'running', 'awaiting_merge', 'merged', 'discarded', 'failed', 'cancelled'
    )),
    summary TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    diff_stat TEXT NOT NULL DEFAULT '',
    changed_files_json TEXT NOT NULL DEFAULT '[]',
    merge_commit_sha TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_collab_runs_created ON collab_runs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_collab_runs_conv ON collab_runs(conversation_id);

CREATE TABLE IF NOT EXISTS collab_steps (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES collab_runs(id) ON DELETE CASCADE,
    step_order INTEGER NOT NULL,
    wave INTEGER NOT NULL DEFAULT 1,
    role TEXT NOT NULL,
    title TEXT NOT NULL,
    engine TEXT NOT NULL CHECK(engine IN ('codex', 'agy', 'claude', 'deepseek', 'openai', 'custom', 'mock')),
    model TEXT NOT NULL DEFAULT '',
    sandbox TEXT NOT NULL DEFAULT 'workspace-write' CHECK(sandbox IN ('read-only', 'workspace-write')),
    prompt TEXT NOT NULL,
    depends_on_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL CHECK(status IN (
        'pending', 'running', 'completed', 'failed', 'skipped', 'cancelled'
    )),
    output_summary TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    commit_sha TEXT NOT NULL DEFAULT '',
    task_id TEXT,
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_collab_steps_run ON collab_steps(run_id, step_order);

CREATE TABLE IF NOT EXISTS collab_messages (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES collab_runs(id) ON DELETE CASCADE,
    step_id TEXT,
    sender_role TEXT NOT NULL,
    receiver_role TEXT NOT NULL,
    msg_type TEXT NOT NULL CHECK(msg_type IN ('plan', 'handoff', 'result', 'feedback', 'system')),
    content TEXT NOT NULL,
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_collab_messages_run ON collab_messages(run_id, created_at);

CREATE TABLE IF NOT EXISTS custom_agents (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    provider TEXT NOT NULL CHECK(provider IN ('openai_compat', 'cli', 'builtin')),
    base_engine TEXT NOT NULL DEFAULT 'mock',
    base_url TEXT NOT NULL DEFAULT '',
    api_key TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    cli_command TEXT NOT NULL DEFAULT '',
    cli_args_template TEXT NOT NULL DEFAULT '{prompt}',
    icon TEXT NOT NULL DEFAULT 'bot',
    default_sandbox TEXT NOT NULL DEFAULT 'read-only' CHECK(default_sandbox IN ('read-only', 'workspace-write')),
    description TEXT NOT NULL DEFAULT '',
    system_prompt TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workflow_templates (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT 'dev',
    verify_command TEXT NOT NULL DEFAULT '',
    steps_json TEXT NOT NULL DEFAULT '[]',
    is_builtin INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def get_db_path() -> Path:
    return get_data_dir() / "partner.db"


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(str(get_db_path()), timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


@contextmanager
def db_session() -> Iterator[sqlite3.Connection]:
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _migrate_engine_check_constraints(conn: sqlite3.Connection) -> None:
    """无损放宽旧 SQLite 表的 engine CHECK 约束，新增 claude 与 deepseek。"""
    targets: dict[str, tuple[str, list[str]]] = {
        "conversation_members": (
            """
            CREATE TABLE conversation_members (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                agent_key TEXT NOT NULL,
                display_name TEXT NOT NULL,
                role TEXT NOT NULL,
                engine TEXT NOT NULL DEFAULT 'default' CHECK(engine IN ('default', 'codex', 'agy', 'claude', 'deepseek', 'openai', 'custom', 'mock')),
                model TEXT NOT NULL DEFAULT '',
                sandbox TEXT NOT NULL DEFAULT 'workspace-write' CHECK(sandbox IN ('read-only', 'workspace-write')),
                system_prompt TEXT NOT NULL DEFAULT '',
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """,
            ["CREATE INDEX IF NOT EXISTS idx_conv_members_conv ON conversation_members(conversation_id, sort_order)"],
        ),
        "tasks": (
            """
            CREATE TABLE tasks (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                engine TEXT NOT NULL CHECK(engine IN ('codex', 'agy', 'claude', 'deepseek', 'openai', 'custom', 'mock')),
                workdir TEXT NOT NULL,
                prompt TEXT NOT NULL,
                sandbox TEXT NOT NULL DEFAULT 'workspace-write' CHECK(sandbox IN ('read-only', 'workspace-write')),
                model TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL CHECK(status IN ('pending_approval', 'running', 'completed', 'failed', 'rejected', 'cancelled')),
                conversation_id TEXT,
                summary TEXT NOT NULL DEFAULT '',
                error TEXT NOT NULL DEFAULT '',
                exit_code INTEGER,
                created_at TEXT NOT NULL,
                started_at TEXT,
                finished_at TEXT
            )
            """,
            ["CREATE INDEX IF NOT EXISTS idx_tasks_created ON tasks(created_at DESC)"],
        ),
        "collab_steps": (
            """
            CREATE TABLE collab_steps (
                id TEXT PRIMARY KEY,
                run_id TEXT NOT NULL REFERENCES collab_runs(id) ON DELETE CASCADE,
                step_order INTEGER NOT NULL,
                wave INTEGER NOT NULL DEFAULT 1,
                role TEXT NOT NULL,
                title TEXT NOT NULL,
                engine TEXT NOT NULL CHECK(engine IN ('codex', 'agy', 'claude', 'deepseek', 'openai', 'custom', 'mock')),
                model TEXT NOT NULL DEFAULT '',
                sandbox TEXT NOT NULL DEFAULT 'workspace-write' CHECK(sandbox IN ('read-only', 'workspace-write')),
                prompt TEXT NOT NULL,
                depends_on_json TEXT NOT NULL DEFAULT '[]',
                status TEXT NOT NULL CHECK(status IN (
                    'pending', 'running', 'completed', 'failed', 'skipped', 'cancelled'
                )),
                output_summary TEXT NOT NULL DEFAULT '',
                error TEXT NOT NULL DEFAULT '',
                commit_sha TEXT NOT NULL DEFAULT '',
                task_id TEXT,
                created_at TEXT NOT NULL,
                started_at TEXT,
                finished_at TEXT
            )
            """,
            ["CREATE INDEX IF NOT EXISTS idx_collab_steps_run ON collab_steps(run_id, step_order)"],
        ),
    }

    for table, (create_sql, index_sqls) in targets.items():
        row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name=?",
            (table,),
        ).fetchone()
        if not row or not row["sql"]:
            continue
        sql_text = str(row["sql"])
        if "'claude'" in sql_text and "'deepseek'" in sql_text and "'custom'" in sql_text:
            continue

        cols = [r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()]
        col_list = ", ".join(cols)
        tmp_name = f"{table}_legacy_bak"
        conn.execute("PRAGMA foreign_keys=OFF;")
        conn.execute(f"ALTER TABLE {table} RENAME TO {tmp_name};")
        conn.execute(create_sql)
        conn.execute(f"INSERT INTO {table} ({col_list}) SELECT {col_list} FROM {tmp_name};")
        conn.execute(f"DROP TABLE {tmp_name};")
        for idx_sql in index_sqls:
            conn.execute(idx_sql)
        conn.execute("PRAGMA foreign_keys=ON;")


def _migrate_v11_columns(conn: sqlite3.Connection) -> None:
    """幂等补充 V1.1 所需的验收门禁与耗时统计字段。"""
    run_cols = {r["name"] for r in conn.execute("PRAGMA table_info(collab_runs)").fetchall()}
    add_run_cols = [
        ("verify_command", "TEXT NOT NULL DEFAULT ''"),
        ("verify_exit_code", "INTEGER"),
        ("verify_commit_sha", "TEXT NOT NULL DEFAULT ''"),
        ("verify_duration_ms", "INTEGER NOT NULL DEFAULT 0"),
        ("verify_output", "TEXT NOT NULL DEFAULT ''"),
    ]
    for col_name, col_def in add_run_cols:
        if col_name not in run_cols:
            conn.execute(f"ALTER TABLE collab_runs ADD COLUMN {col_name} {col_def};")

    step_cols = {r["name"] for r in conn.execute("PRAGMA table_info(collab_steps)").fetchall()}
    if "duration_ms" not in step_cols:
        conn.execute("ALTER TABLE collab_steps ADD COLUMN duration_ms INTEGER NOT NULL DEFAULT 0;")


def init_db() -> None:
    with db_session() as conn:
        conn.executescript(SCHEMA_SQL)
        _migrate_engine_check_constraints(conn)
        _migrate_v11_columns(conn)
