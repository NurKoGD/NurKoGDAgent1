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
from backend.llm_profiles import LLMProfile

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
    spec_json TEXT, render_mode TEXT NOT NULL DEFAULT 'image',
    title TEXT, chart_type TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS dataset_snapshot (
    id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL, file_hash TEXT,
    schema_json TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS execution (
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL, run_id TEXT NOT NULL,
    tool_name TEXT NOT NULL, code TEXT NOT NULL, code_hash TEXT NOT NULL,
    started_at TEXT, finished_at TEXT, status TEXT NOT NULL,
    environment_json TEXT
);
CREATE TABLE IF NOT EXISTS artifact (
    id TEXT PRIMARY KEY, execution_id TEXT NOT NULL, kind TEXT NOT NULL,
    name TEXT NOT NULL, value_preview TEXT, schema_json TEXT,
    unit TEXT, source_rows_json TEXT, source_columns_json TEXT,
    parent_artifacts_json TEXT, lineage_quality TEXT NOT NULL,
    numeric_values_json TEXT,
    metric_id TEXT, label TEXT, dimensions_json TEXT, formula TEXT,
    fact_id TEXT, fact_type TEXT, subject TEXT, predicate TEXT, fact_value_json TEXT,
    value_candidates_json TEXT, required_dimensions_json TEXT, context_dimensions_json TEXT
);
CREATE TABLE IF NOT EXISTS claim (
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL, answer_event_id TEXT NOT NULL,
    text TEXT NOT NULL, kind TEXT NOT NULL, value_json TEXT,
    unit TEXT, status TEXT NOT NULL, numeric_evidence_json TEXT,
    metric_ids_json TEXT, semantic_status TEXT, metric_claims_json TEXT, fact_evidence_json TEXT
);
CREATE TABLE IF NOT EXISTS claim_evidence (
    claim_id TEXT NOT NULL, artifact_id TEXT NOT NULL, relation TEXT NOT NULL,
    PRIMARY KEY (claim_id, artifact_id, relation)
);
CREATE TABLE IF NOT EXISTS llm_profile (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, provider TEXT NOT NULL,
    base_url TEXT NOT NULL, model TEXT NOT NULL, credential_ref TEXT,
    source TEXT NOT NULL DEFAULT 'user', is_active INTEGER NOT NULL DEFAULT 0,
    last_test_status TEXT, last_test_message TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);
"""


def _uid() -> str:
    return uuid.uuid4().hex


def _now_iso() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()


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
            chart_columns = {
                row["name"] for row in self.conn.execute("PRAGMA table_info(chart)").fetchall()
            }
            for column, definition in (
                ("spec_json", "TEXT"),
                ("render_mode", "TEXT NOT NULL DEFAULT 'image'"),
                ("title", "TEXT"),
                ("chart_type", "TEXT"),
            ):
                if column not in chart_columns:
                    self.conn.execute(
                        f"ALTER TABLE chart ADD COLUMN {column} {definition}"
                    )
            columns = {
                row["name"] for row in self.conn.execute("PRAGMA table_info(claim)").fetchall()
            }
            if "numeric_evidence_json" not in columns:
                self.conn.execute(
                    "ALTER TABLE claim ADD COLUMN numeric_evidence_json TEXT DEFAULT '[]'"
                )
            for column, definition in (
                ("metric_ids_json", "TEXT DEFAULT '[]'"),
                ("semantic_status", "TEXT DEFAULT 'unverified'"),
                ("metric_claims_json", "TEXT DEFAULT '[]'"),
                ("fact_evidence_json", "TEXT DEFAULT '[]'"),
            ):
                if column not in columns:
                    self.conn.execute(
                        f"ALTER TABLE claim ADD COLUMN {column} {definition}"
                    )
            artifact_columns = {
                row["name"] for row in self.conn.execute("PRAGMA table_info(artifact)").fetchall()
            }
            if "numeric_values_json" not in artifact_columns:
                self.conn.execute(
                    "ALTER TABLE artifact ADD COLUMN numeric_values_json TEXT DEFAULT '[]'"
                )
            for column, definition in (
                ("metric_id", "TEXT"),
                ("label", "TEXT"),
                ("dimensions_json", "TEXT DEFAULT '{}'"),
                ("formula", "TEXT"),
                ("fact_id", "TEXT"),
                ("fact_type", "TEXT"),
                ("subject", "TEXT"),
                ("predicate", "TEXT"),
                ("fact_value_json", "TEXT"),
                ("value_candidates_json", "TEXT DEFAULT '[]'"),
                ("required_dimensions_json", "TEXT DEFAULT '{}'"),
                ("context_dimensions_json", "TEXT DEFAULT '{}'"),
            ):
                if column not in artifact_columns:
                    self.conn.execute(
                        f"ALTER TABLE artifact ADD COLUMN {column} {definition}"
                    )
            self.conn.commit()

    def close(self) -> None:
        with self._lock:
            self.conn.close()

    # ── llm profile ─────────────────────────────────────────
    def create_llm_profile(
        self, *, name: str, provider: str, base_url: str, model: str
    ) -> str:
        profile = LLMProfile.new(
            name=name, provider=provider, base_url=base_url, model=model
        )
        with self._lock:
            self.conn.execute(
                "INSERT INTO llm_profile "
                "(id,name,provider,base_url,model,credential_ref,source,is_active,"
                "last_test_status,last_test_message,created_at,updated_at) "
                "VALUES (?,?,?,?,?,?,?,0,NULL,NULL,?,?)",
                (
                    profile.id,
                    profile.name,
                    profile.provider,
                    profile.base_url,
                    profile.model,
                    profile.credential_ref,
                    profile.source,
                    profile.created_at,
                    profile.updated_at,
                ),
            )
            self.conn.commit()
        return profile.id

    @staticmethod
    def _profile_row(row: sqlite3.Row | None) -> dict | None:
        return dict(row) if row else None

    def list_llm_profiles(self) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM llm_profile WHERE source='user' "
                "ORDER BY created_at DESC, rowid DESC"
            ).fetchall()
        return [dict(row) for row in rows]

    def get_llm_profile(self, profile_id: str) -> dict | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM llm_profile WHERE id=?", (profile_id,)
            ).fetchone()
        return self._profile_row(row)

    def update_llm_profile(self, profile_id: str, **changes) -> dict | None:
        allowed = {"name", "provider", "base_url", "model", "last_test_status", "last_test_message"}
        unknown = set(changes) - allowed
        if unknown:
            raise ValueError(f"unsupported profile fields: {', '.join(sorted(unknown))}")
        if not changes:
            return self.get_llm_profile(profile_id)
        assignments = ", ".join(f"{key}=?" for key in changes)
        values = list(changes.values()) + [_now_iso(), profile_id]
        with self._lock:
            self.conn.execute(
                f"UPDATE llm_profile SET {assignments}, updated_at=? WHERE id=?",
                values,
            )
            self.conn.commit()
        return self.get_llm_profile(profile_id)

    def activate_llm_profile(self, profile_id: str) -> dict | None:
        with self._lock:
            target = self.conn.execute(
                "SELECT id FROM llm_profile WHERE id=? AND source='user'",
                (profile_id,),
            ).fetchone()
            if target is None:
                return None
            self.conn.execute("UPDATE llm_profile SET is_active=0 WHERE source='user'")
            self.conn.execute(
                "UPDATE llm_profile SET is_active=1, updated_at=? WHERE id=?",
                (_now_iso(), profile_id),
            )
            self.conn.commit()
            row = self.conn.execute(
                "SELECT * FROM llm_profile WHERE id=?", (profile_id,)
            ).fetchone()
        return self._profile_row(row)

    def deactivate_llm_profiles(self) -> None:
        """清除个人模型的 active 标记，回退到环境变量默认模型。"""
        with self._lock:
            self.conn.execute(
                "UPDATE llm_profile SET is_active=0, updated_at=? WHERE source='user'",
                (_now_iso(),),
            )
            self.conn.commit()

    def get_active_llm_profile(self) -> dict | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM llm_profile WHERE source='user' AND is_active=1 LIMIT 1"
            ).fetchone()
        return self._profile_row(row)

    def delete_llm_profile(self, profile_id: str) -> dict | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM llm_profile WHERE id=? AND source='user'",
                (profile_id,),
            ).fetchone()
            if row is None:
                return None
            was_active = bool(row["is_active"])
            self.conn.execute("DELETE FROM llm_profile WHERE id=?", (profile_id,))
            if was_active:
                fallback = self.conn.execute(
                    "SELECT id FROM llm_profile WHERE source='user' "
                    "ORDER BY created_at DESC, rowid DESC LIMIT 1"
                ).fetchone()
                if fallback:
                    self.conn.execute(
                        "UPDATE llm_profile SET is_active=1, updated_at=? WHERE id=?",
                        (_now_iso(), fallback["id"]),
                    )
            self.conn.commit()
        return dict(row)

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
            execution_ids = [
                r["id"] for r in self.conn.execute(
                    "SELECT id FROM execution WHERE session_id=?", (session_id,)
                ).fetchall()
            ]
            claim_ids = [
                r["id"] for r in self.conn.execute(
                    "SELECT id FROM claim WHERE session_id=?", (session_id,)
                ).fetchall()
            ]
            if execution_ids:
                placeholders = ",".join("?" for _ in execution_ids)
                self.conn.execute(
                    f"DELETE FROM artifact WHERE execution_id IN ({placeholders})", execution_ids
                )
                self.conn.execute(
                    f"DELETE FROM execution WHERE id IN ({placeholders})", execution_ids
                )
            if claim_ids:
                placeholders = ",".join("?" for _ in claim_ids)
                self.conn.execute(
                    f"DELETE FROM claim_evidence WHERE claim_id IN ({placeholders})", claim_ids
                )
                self.conn.execute(
                    f"DELETE FROM claim WHERE id IN ({placeholders})", claim_ids
                )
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
    def add_chart(
        self,
        session_id: str,
        chart_id: str,
        file_path: str,
        *,
        spec: dict | None = None,
        render_mode: str | None = None,
    ) -> None:
        mode = render_mode or ("interactive" if spec is not None else "image")
        title = spec.get("title") if isinstance(spec, dict) else None
        chart_type = spec.get("chart_type") if isinstance(spec, dict) else None
        with self._lock:
            self.conn.execute(
                "INSERT OR REPLACE INTO chart "
                "(id,session_id,file_path,spec_json,render_mode,title,chart_type)"
                " VALUES (?,?,?,?,?,?,?)",
                (
                    chart_id,
                    session_id,
                    file_path,
                    json.dumps(spec, ensure_ascii=False) if spec is not None else None,
                    mode,
                    title,
                    chart_type,
                ),
            )
            self.conn.commit()

    def get_chart(self, chart_id: str) -> dict | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM chart WHERE id=?", (chart_id,)
            ).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["spec"] = (
            json.loads(result["spec_json"])
            if result.get("spec_json")
            else None
        )
        return result

    # ── structured provenance ───────────────────────────────
    def create_dataset_snapshot(self, dataset_id: str, file_hash: str, schema: dict) -> str:
        snapshot_id = _uid()
        with self._lock:
            self.conn.execute(
                "INSERT INTO dataset_snapshot (id,dataset_id,file_hash,schema_json) VALUES (?,?,?,?)",
                (snapshot_id, dataset_id, file_hash, json.dumps(schema, ensure_ascii=False)),
            )
            self.conn.commit()
        return snapshot_id

    def add_execution(
        self, *, session_id: str, run_id: str, tool_name: str, code: str,
        status: str, environment: dict, code_hash: str | None = None,
        started_at: str | None = None, finished_at: str | None = None,
    ) -> str:
        execution_id = _uid()
        import hashlib
        digest = code_hash or hashlib.sha256(code.encode("utf-8")).hexdigest()
        with self._lock:
            self.conn.execute(
                "INSERT INTO execution "
                "(id,session_id,run_id,tool_name,code,code_hash,started_at,finished_at,status,environment_json) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (execution_id, session_id, run_id, tool_name, code, digest,
                 started_at, finished_at, status, json.dumps(environment, ensure_ascii=False)),
            )
            self.conn.commit()
        return execution_id

    def save_provenance(self, recorder) -> None:
        """Persist recorder records while retaining their immutable ids."""
        with self._lock:
            for record in recorder.executions:
                self.conn.execute(
                    "INSERT OR REPLACE INTO execution "
                    "(id,session_id,run_id,tool_name,code,code_hash,started_at,finished_at,status,environment_json) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (record.id, record.session_id, record.run_id, record.tool_name,
                     record.code, record.code_hash, record.started_at, record.finished_at,
                     record.status, json.dumps(record.environment, ensure_ascii=False)),
                )
            for artifact in recorder.artifacts:
                self.conn.execute(
                    "INSERT OR REPLACE INTO artifact "
                    "(id,execution_id,kind,name,value_preview,schema_json,unit,source_rows_json,source_columns_json,parent_artifacts_json,lineage_quality,numeric_values_json,metric_id,label,dimensions_json,formula,fact_id,fact_type,subject,predicate,fact_value_json,value_candidates_json,required_dimensions_json,context_dimensions_json) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (artifact.id, artifact.execution_id, artifact.kind, artifact.name,
                     artifact.value_preview, json.dumps(artifact.schema, ensure_ascii=False),
                     artifact.unit, json.dumps(artifact.source_rows, ensure_ascii=False),
                     json.dumps(artifact.source_columns, ensure_ascii=False),
                     json.dumps(artifact.parent_artifacts, ensure_ascii=False), artifact.lineage_quality,
                     json.dumps(artifact.numeric_values, ensure_ascii=False),
                     artifact.metric_id, artifact.label,
                     json.dumps(artifact.dimensions, ensure_ascii=False),
                     artifact.formula, artifact.fact_id, artifact.fact_type,
                     artifact.subject, artifact.predicate,
                     json.dumps(artifact.fact_value, ensure_ascii=False),
                     json.dumps(artifact.value_candidates, ensure_ascii=False),
                     json.dumps(artifact.required_dimensions, ensure_ascii=False),
                     json.dumps(artifact.context_dimensions, ensure_ascii=False)),
                )
            for claim in recorder.claims:
                self.conn.execute(
                    "INSERT OR REPLACE INTO claim "
                    "(id,session_id,answer_event_id,text,kind,value_json,unit,status,numeric_evidence_json,metric_ids_json,semantic_status,metric_claims_json,fact_evidence_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (claim.id, claim.session_id, claim.answer_event_id, claim.text, claim.kind,
                     json.dumps(claim.value, ensure_ascii=False), claim.unit, claim.status,
                     json.dumps(claim.numeric_evidence, ensure_ascii=False),
                     json.dumps(claim.metric_ids, ensure_ascii=False), claim.semantic_status,
                     json.dumps(claim.metric_claims, ensure_ascii=False),
                     json.dumps(claim.fact_evidence, ensure_ascii=False)),
                )
            for claim_id, artifact_id, relation in recorder.claim_evidence:
                self.conn.execute(
                    "INSERT OR IGNORE INTO claim_evidence (claim_id,artifact_id,relation) VALUES (?,?,?)",
                    (claim_id, artifact_id, relation),
                )
            self.conn.commit()

    def add_artifact(
        self, *, execution_id: str, kind: str, name: str, value_preview: str,
        schema: dict, source_rows: list[str], source_columns: list[str],
        lineage_quality: str, unit: str | None = None,
        parent_artifacts: list[str] | None = None,
        numeric_values: list[float] | None = None,
        metric_id: str | None = None,
        label: str | None = None,
        dimensions: dict | None = None,
        formula: str | None = None,
        fact_id: str | None = None,
        fact_type: str | None = None,
        subject: str | None = None,
        predicate: str | None = None,
        fact_value=None,
        value_candidates: list | None = None,
        required_dimensions: dict | None = None,
        context_dimensions: dict | None = None,
    ) -> str:
        artifact_id = _uid()
        with self._lock:
            self.conn.execute(
                "INSERT INTO artifact "
                "(id,execution_id,kind,name,value_preview,schema_json,unit,source_rows_json,source_columns_json,parent_artifacts_json,lineage_quality,numeric_values_json,metric_id,label,dimensions_json,formula,fact_id,fact_type,subject,predicate,fact_value_json,value_candidates_json,required_dimensions_json,context_dimensions_json) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (artifact_id, execution_id, kind, name, value_preview,
                 json.dumps(schema, ensure_ascii=False), unit,
                 json.dumps(source_rows, ensure_ascii=False),
                 json.dumps(source_columns, ensure_ascii=False),
                 json.dumps(parent_artifacts or [], ensure_ascii=False), lineage_quality,
                 json.dumps(numeric_values or [], ensure_ascii=False),
                 metric_id, label, json.dumps(dimensions or {}, ensure_ascii=False),
                 formula, fact_id, fact_type, subject, predicate,
                 json.dumps(fact_value, ensure_ascii=False),
                 json.dumps(value_candidates or [], ensure_ascii=False),
                 json.dumps(required_dimensions or {}, ensure_ascii=False),
                 json.dumps(context_dimensions or {}, ensure_ascii=False)),
            )
            self.conn.commit()
        return artifact_id

    def add_claim(
        self, *, session_id: str, answer_event_id: str, text: str,
        kind: str, value, unit: str | None, status: str,
        numeric_evidence: list[dict] | None = None,
        metric_ids: list[str] | None = None,
        semantic_status: str = "unverified",
        fact_evidence: list[dict] | None = None,
    ) -> str:
        claim_id = _uid()
        with self._lock:
            self.conn.execute(
                "INSERT INTO claim (id,session_id,answer_event_id,text,kind,value_json,unit,status,numeric_evidence_json,metric_ids_json,semantic_status,metric_claims_json,fact_evidence_json) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (claim_id, session_id, answer_event_id, text, kind,
                 json.dumps(value, ensure_ascii=False), unit, status,
                 json.dumps(numeric_evidence or [], ensure_ascii=False),
                 json.dumps(metric_ids or [], ensure_ascii=False), semantic_status,
                 json.dumps([], ensure_ascii=False),
                 json.dumps(fact_evidence or [], ensure_ascii=False)),
            )
            self.conn.commit()
        return claim_id

    def add_claim_evidence(self, claim_id: str, artifact_id: str, relation: str) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT OR IGNORE INTO claim_evidence (claim_id,artifact_id,relation) VALUES (?,?,?)",
                (claim_id, artifact_id, relation),
            )
            self.conn.commit()

    def list_provenance(self, session_id: str) -> dict[str, list[dict]]:
        with self._lock:
            snapshots = self.conn.execute(
                "SELECT * FROM dataset_snapshot WHERE dataset_id=(SELECT dataset_id FROM session WHERE id=?) ORDER BY created_at",
                (session_id,),
            ).fetchall()
            executions = self.conn.execute(
                "SELECT * FROM execution WHERE session_id=? ORDER BY started_at, rowid", (session_id,)
            ).fetchall()
            execution_ids = [row["id"] for row in executions]
            artifacts = []
            if execution_ids:
                marks = ",".join("?" for _ in execution_ids)
                artifacts = self.conn.execute(
                    f"SELECT * FROM artifact WHERE execution_id IN ({marks}) ORDER BY rowid", execution_ids
                ).fetchall()
            claims = self.conn.execute(
                "SELECT * FROM claim WHERE session_id=? ORDER BY rowid", (session_id,)
            ).fetchall()
            claim_ids = [row["id"] for row in claims]
            evidence = []
            if claim_ids:
                marks = ",".join("?" for _ in claim_ids)
                evidence = self.conn.execute(
                    f"SELECT * FROM claim_evidence WHERE claim_id IN ({marks}) ORDER BY rowid", claim_ids
                ).fetchall()

        def decode(row: sqlite3.Row) -> dict:
            item = dict(row)
            for key in ("schema_json", "environment_json", "value_json", "fact_value_json", "numeric_evidence_json", "numeric_values_json", "value_candidates_json", "metric_ids_json", "metric_claims_json", "fact_evidence_json", "dimensions_json", "required_dimensions_json", "context_dimensions_json", "source_rows_json", "source_columns_json", "parent_artifacts_json"):
                if key in item:
                    list_fields = {"numeric_evidence_json", "numeric_values_json", "value_candidates_json", "metric_ids_json", "metric_claims_json", "fact_evidence_json", "source_rows_json", "source_columns_json", "parent_artifacts_json"}
                    raw = item.pop(key)
                    item[key.removesuffix("_json")] = json.loads(
                        raw or ("[]" if key in list_fields else "{}")
                    )
            return item

        return {
            "dataset_snapshots": [decode(row) for row in snapshots],
            "executions": [decode(row) for row in executions],
            "artifacts": [decode(row) for row in artifacts],
            "claims": [decode(row) for row in claims],
            "claim_evidence": [decode(row) for row in evidence],
        }
