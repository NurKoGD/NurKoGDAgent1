"""SQLite 存储层。

负责把"数据、会话、消息、事件、图表"存下来。表结构见设计文档 §6。

⚠️ 线程安全：
  Agent 跑在**后台线程**里（往库里写事件），
  而 SSE 接口在**主线程**里（从库里读事件）。
  两个线程共用同一个 sqlite 连接，所以每一步都加锁。
  不加锁会偶发 `sqlite3.ProgrammingError` 或读到半截数据 —— 而且很难复现。
"""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from pathlib import Path

from backend.events import Event

SCHEMA = """
CREATE TABLE IF NOT EXISTS dataset (
    id TEXT PRIMARY KEY, name TEXT, filename TEXT,
    schema_json TEXT, storage_path TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS session (
    id TEXT PRIMARY KEY, dataset_id TEXT, title TEXT,
    status TEXT DEFAULT 'active',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS message (
    id TEXT PRIMARY KEY, session_id TEXT, role TEXT, content TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS trace_event (
    id TEXT PRIMARY KEY, session_id TEXT, seq INTEGER, type TEXT,
    payload_json TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS chart (
    id TEXT PRIMARY KEY, session_id TEXT, file_path TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
"""


def _uid() -> str:
    return uuid.uuid4().hex


class Store:
    def __init__(self, db_path: str) -> None:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        # check_same_thread=False：允许跨线程使用。
        # 但**安全的前提是我们自己加锁**，见上面注释。
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row      # ← 让查询结果能按列名取，比下标好读
        with self._lock:
            self.conn.executescript(SCHEMA)
            self.conn.commit()

    def close(self) -> None:
        with self._lock:
            self.conn.close()

    # ── dataset ─────────────────────────────────────────────
    def create_dataset(
        self, name: str, filename: str, schema: dict, storage_path: str
    ) -> str:
        did = _uid()
        with self._lock:
            self.conn.execute(
                "INSERT INTO dataset (id,name,filename,schema_json,storage_path)"
                " VALUES (?,?,?,?,?)",
                (did, name, filename,
                 json.dumps(schema, ensure_ascii=False), storage_path),
            )
            self.conn.commit()
        return did

    def get_dataset(self, dataset_id: str) -> dict | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM dataset WHERE id=?", (dataset_id,)
            ).fetchone()
        if row is None:
            return None
        return {
            "id": row["id"],
            "name": row["name"],
            "filename": row["filename"],
            "schema": json.loads(row["schema_json"] or "{}"),
            "storage_path": row["storage_path"],
        }

    # ── session ─────────────────────────────────────────────
    def create_session(self, dataset_id: str, title: str) -> str:
        sid = _uid()
        with self._lock:
            self.conn.execute(
                "INSERT INTO session (id,dataset_id,title) VALUES (?,?,?)",
                (sid, dataset_id, title),
            )
            self.conn.commit()
        return sid

    def list_sessions(self) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM session ORDER BY created_at DESC, rowid DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def get_session(self, session_id: str) -> dict | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM session WHERE id=?", (session_id,)
            ).fetchone()
        return dict(row) if row else None

    def update_session_title(self, session_id: str, title: str) -> None:
        """改会话标题。

        用途：建会话时标题就是数据集名，于是列表里全是「sample_sales」，
        完全分不清哪次是哪次。第一次提问后把标题换成问题，一眼就能认。
        """
        with self._lock:
            self.conn.execute(
                "UPDATE session SET title=? WHERE id=?", (title, session_id)
            )
            self.conn.commit()

    def delete_session(self, session_id: str) -> list[str]:
        """删掉一个会话，以及它名下所有数据（消息、事件、图表记录）。

        返回被删掉的图表 id —— 上层拿它去删磁盘上的 png 文件。
        数据库和文件系统不归同一个东西管，只能这样分两步。

        ⚠️ 为什么不顺手把 dataset 也删了？
           因为同一个数据集可以被多个会话共用（「新建对话」就是这个用法）。
           这里删了会连累别的会话。清理孤儿数据集是另一件事，没做。
        """
        with self._lock:
            chart_ids = [
                r["id"]
                for r in self.conn.execute(
                    "SELECT id FROM chart WHERE session_id=?", (session_id,)
                ).fetchall()
            ]
            self.conn.execute("DELETE FROM chart WHERE session_id=?", (session_id,))
            self.conn.execute("DELETE FROM trace_event WHERE session_id=?", (session_id,))
            self.conn.execute("DELETE FROM message WHERE session_id=?", (session_id,))
            self.conn.execute("DELETE FROM session WHERE id=?", (session_id,))
            self.conn.commit()
        return chart_ids

    def count_user_messages(self, session_id: str) -> int:
        """这个会话里用户问过几次。用来判断"是不是第一次提问"。"""
        with self._lock:
            row = self.conn.execute(
                "SELECT COUNT(*) AS c FROM message WHERE session_id=? AND role='user'",
                (session_id,),
            ).fetchone()
        return int(row["c"])

    # ── message ─────────────────────────────────────────────
    def add_message(self, session_id: str, role: str, content: str) -> str:
        mid = _uid()
        with self._lock:
            self.conn.execute(
                "INSERT INTO message (id,session_id,role,content) VALUES (?,?,?,?)",
                (mid, session_id, role, content),
            )
            self.conn.commit()
        return mid

    def list_messages(self, session_id: str) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM message WHERE session_id=? ORDER BY rowid",
                (session_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    # ── trace_event ─────────────────────────────────────────
    def record_event(self, event: Event) -> None:
        """把一条事件存下来。

        这是"事件流"第三次发挥作用：第一次给界面显示，
        第二次给测试断言，**第三次就是这里——存成可回放的历史**。
        """
        with self._lock:
            self.conn.execute(
                "INSERT INTO trace_event (id,session_id,seq,type,payload_json)"
                " VALUES (?,?,?,?,?)",
                (_uid(), event.session_id, event.seq, event.type,
                 event.model_dump_json()),
            )
            self.conn.commit()

    def max_seq(self, session_id: str) -> int:
        """这个会话里现有事件的最大 seq。没有就返回 0。

        ⚠️ 为什么需要它：
          同一个会话里可能被问很多次，每次都会新建一个 RunContext。
          如果每次都从 seq=1 开始发号，就会和上一次的事件**序号撞车**，
          前端按 seq 增量读取时会误判"没有新事件"，直接卡住。

          所以新一轮开始前，要先问一句"上次发到几号了"，接着往下发。
        """
        with self._lock:
            row = self.conn.execute(
                "SELECT MAX(seq) AS m FROM trace_event WHERE session_id=?",
                (session_id,),
            ).fetchone()
        return int(row["m"] or 0)

    def list_events(self, session_id: str, after_seq: int = 0) -> list[dict]:
        """取 seq 大于 after_seq 的事件。

        after_seq 这个参数是给**断线重连**用的：
        前端重连时带上最后收到的 seq，服务端就能只补发缺的那些。
        """
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM trace_event WHERE session_id=? AND seq>? ORDER BY seq",
                (session_id, after_seq),
            ).fetchall()
        return [
            {"seq": r["seq"], "type": r["type"],
             "payload": json.loads(r["payload_json"])}
            for r in rows
        ]

    # ── chart ───────────────────────────────────────────────
    def add_chart(self, session_id: str, chart_id: str, file_path: str) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT OR REPLACE INTO chart (id,session_id,file_path)"
                " VALUES (?,?,?)",
                (chart_id, session_id, file_path),
            )
            self.conn.commit()

    def get_chart(self, chart_id: str) -> dict | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM chart WHERE id=?", (chart_id,)
            ).fetchone()
        return dict(row) if row else None
