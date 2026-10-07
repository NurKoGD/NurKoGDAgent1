"""FastAPI 接口层 —— 把 Agent 内核接到网页上。

**注意这一层的设计取向**：它非常薄。
它不做任何"聪明"的事，只做三件事：
  ① 收 HTTP 请求，转成对下层模块的调用
  ② 把 Agent 产出的事件**写进数据库**
  ③ 让浏览器能**从数据库里把事件读出去**

为什么不让 Agent 直接把事件推给浏览器？
  那样的话断线就丢数据了。走数据库，前端重连时带上最后收到的 seq，
  服务端就能把缺的补上 —— 这就是 SSE 端点那个 `after` 参数的用途。
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import threading
import time
import uuid
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from backend import config

# ⚠️ 这些必须是**本模块的全局名**（不能写成 config.DATA_DIR 直接引用），
#    因为测试会用 monkeypatch 换掉它们。详见 tests/test_server.py
DATA_DIR = config.DATA_DIR
CHART_DIR = config.CHART_DIR
DB_PATH = config.DB_PATH
MAX_STEPS = config.MAX_STEPS

from backend.agent import RunContext, run_analysis  # noqa: E402
from backend.data_service import extract_schema, load_dataframe, save_upload  # noqa: E402
from backend.events import ErrorEvent  # noqa: E402
from backend.llm import LLM, ProbeResult, probe_profile  # noqa: E402
from backend.llm_profiles import (  # noqa: E402
    ENV_PROFILE_ID,
    KeyringSecretStore,
    LLMProfile,
    LLMProfileSnapshot,
    SecretStore,
    SecretStoreUnavailable,
    secret_for_snapshot,
)
from backend.provenance import ProvenanceRecorder, parse_metric_claims  # noqa: E402
from backend.sandbox import Sandbox  # noqa: E402
from backend.store import Store  # noqa: E402
from backend.tools import ToolContext  # noqa: E402

config.load_dotenv()

app = FastAPI(title="数据分析 Agent")

_store: Store | None = None
_secret_store: SecretStore = KeyringSecretStore()


def get_store() -> Store:
    """单例。整个进程共用一个数据库连接。"""
    global _store
    if _store is None:
        _store = Store(DB_PATH)
    return _store


def reset_state_for_tests() -> None:
    """测试用：清掉单例，好让 monkeypatch 的路径生效。"""
    global _store
    if _store is not None:
        _store.close()
    _store = None
    with _cancel_lock:
        _cancel.clear()


# ── 取消机制 ────────────────────────────────────────────────
# 用户点「停止」时，Agent 跑在后台线程里，没法直接杀。
# 所以用一个"旗标"：/stop 把旗标立起来，Agent 循环每轮检查一次。
#
# 为什么不用 Event 之类的高级玩意？—— 一个布尔值够了，
# 而且调试时能一眼看懂现在是什么状态。
_cancel: dict[str, bool] = {}
_cancel_lock = threading.Lock()


def request_stop(session_id: str) -> None:
    with _cancel_lock:
        _cancel[session_id] = True


def clear_stop(session_id: str) -> None:
    with _cancel_lock:
        _cancel.pop(session_id, None)


def stop_requested(session_id: str) -> bool:
    with _cancel_lock:
        return _cancel.get(session_id, False)


# ══════════════════════════════════════════════════════════════
# 请求体模型 —— 让 FastAPI 自动校验入参
# ══════════════════════════════════════════════════════════════


class SessionIn(BaseModel):
    dataset_id: str
    title: str = "新会话"


class AskIn(BaseModel):
    question: str


class RenameIn(BaseModel):
    title: str


class LLMProfileIn(BaseModel):
    name: str
    provider: str
    base_url: str
    model: str
    api_key: str


class LLMProfilePatch(BaseModel):
    name: str | None = None
    provider: str | None = None
    base_url: str | None = None
    model: str | None = None
    api_key: str | None = None
    clear_api_key: bool = False


def _profile_from_row(row: dict) -> LLMProfile:
    return LLMProfile(
        id=row["id"],
        name=row["name"],
        provider=row["provider"],
        base_url=row["base_url"],
        model=row["model"],
        credential_ref=row.get("credential_ref"),
        source=row.get("source", "user"),
        is_active=bool(row.get("is_active", 0)),
        last_test_status=row.get("last_test_status"),
        last_test_message=row.get("last_test_message"),
        created_at=row.get("created_at") or "",
        updated_at=row.get("updated_at") or "",
    )


def _public_profile(row: dict) -> dict:
    profile = _profile_from_row(row)
    has_key = False
    if not profile.is_env_default and profile.credential_ref:
        has_key = _secret_store.has(profile.credential_ref)
    elif profile.is_env_default:
        has_key = bool(os.environ.get("DEEPSEEK_API_KEY"))
    return profile.public_dict(has_api_key=has_key)


def _environment_profile() -> LLMProfile:
    return LLMProfile.environment_default()


def _active_profile_snapshot() -> LLMProfileSnapshot:
    row = get_store().get_active_llm_profile()
    return (_profile_from_row(row) if row else _environment_profile()).snapshot()


def _snapshot_for_row(row: dict) -> LLMProfileSnapshot:
    return _profile_from_row(row).snapshot()


def _validate_profile_values(
    *, name: str, provider: str, base_url: str, model: str
) -> LLMProfile:
    return LLMProfile.new(
        name=name, provider=provider, base_url=base_url, model=model
    )


@app.get("/api/llm-profiles")
async def list_llm_profiles():
    store = get_store()
    profiles = [_public_profile(row) for row in store.list_llm_profiles()]
    env_profile = _environment_profile()
    env_public = env_profile.public_dict(
        has_api_key=bool(os.environ.get("DEEPSEEK_API_KEY"))
    )
    env_public["is_active"] = not any(item["is_active"] for item in profiles)
    profiles.append(env_public)
    active = store.get_active_llm_profile()
    return {
        "profiles": profiles,
        "active_profile_id": active["id"] if active else ENV_PROFILE_ID,
    }


@app.post("/api/llm-profiles")
async def create_llm_profile(body: LLMProfileIn):
    try:
        profile = _validate_profile_values(
            name=body.name,
            provider=body.provider,
            base_url=body.base_url,
            model=body.model,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    store = get_store()
    try:
        profile_id = store.create_llm_profile(
            name=profile.name,
            provider=profile.provider,
            base_url=profile.base_url,
            model=profile.model,
        )
        stored = store.get_llm_profile(profile_id)
        assert stored is not None
        _secret_store.put(stored["credential_ref"], body.api_key)
    except SecretStoreUnavailable as exc:
        if "profile_id" in locals():
            store.delete_llm_profile(profile_id)
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        if "profile_id" in locals():
            store.delete_llm_profile(profile_id)
        raise HTTPException(400, str(exc)) from exc
    return _public_profile(stored)


@app.patch("/api/llm-profiles/{profile_id}")
async def update_llm_profile(profile_id: str, body: LLMProfilePatch):
    store = get_store()
    current = store.get_llm_profile(profile_id)
    if current is None or current.get("source") == "env":
        raise HTTPException(404, "profile not found")
    values = {
        "name": body.name if body.name is not None else current["name"],
        "provider": body.provider if body.provider is not None else current["provider"],
        "base_url": body.base_url if body.base_url is not None else current["base_url"],
        "model": body.model if body.model is not None else current["model"],
    }
    try:
        _validate_profile_values(**values)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    changed_connection = any(
        values[key] != current[key] for key in ("provider", "base_url", "model")
    )
    changes = values
    if changed_connection:
        changes.update(last_test_status=None, last_test_message=None)
    updated = store.update_llm_profile(profile_id, **changes)
    if body.clear_api_key:
        _secret_store.delete(current["credential_ref"])
    if body.api_key is not None:
        if not body.api_key.strip():
            raise HTTPException(400, "api_key must be a non-empty string")
        try:
            _secret_store.put(current["credential_ref"], body.api_key)
        except (SecretStoreUnavailable, ValueError) as exc:
            raise HTTPException(503, str(exc)) from exc
    assert updated is not None
    return _public_profile(updated)


@app.post("/api/llm-profiles/{profile_id}/activate")
async def activate_llm_profile(profile_id: str):
    if profile_id == ENV_PROFILE_ID:
        get_store().deactivate_llm_profiles()
        profile = _environment_profile()
        return profile.public_dict(
            has_api_key=bool(os.environ.get("DEEPSEEK_API_KEY"))
        )
    row = get_store().activate_llm_profile(profile_id)
    if row is None:
        raise HTTPException(404, "profile not found")
    return _public_profile(row)


@app.delete("/api/llm-profiles/{profile_id}")
async def delete_llm_profile(profile_id: str):
    store = get_store()
    row = store.get_llm_profile(profile_id)
    if row is None or row.get("source") == "env":
        raise HTTPException(404, "profile not found")
    deleted = store.delete_llm_profile(profile_id)
    _secret_store.delete(row["credential_ref"])
    active = store.get_active_llm_profile()
    return {
        "ok": True,
        "deleted_id": deleted["id"] if deleted else profile_id,
        "active_profile_id": active["id"] if active else ENV_PROFILE_ID,
    }


@app.post("/api/llm-profiles/{profile_id}/test")
async def test_llm_profile(profile_id: str):
    row = get_store().get_llm_profile(profile_id)
    if row is None or row.get("source") == "env":
        if profile_id == ENV_PROFILE_ID:
            profile = _environment_profile()
        else:
            raise HTTPException(404, "profile not found")
    else:
        profile = _profile_from_row(row)
    try:
        snapshot = profile.snapshot()
        client = LLM.from_snapshot(snapshot, _secret_store)
    except Exception:
        result = ProbeResult.failed()
    else:
        result = probe_profile(client)
    if row is not None and row.get("source") != "env":
        get_store().update_llm_profile(
            profile_id,
            last_test_status=result.status,
            last_test_message=result.message,
        )
    return {
        "ok": result.status != "failed",
        "text_compatible": result.text_compatible,
        "tools_compatible": result.tools_compatible,
        "status": result.status,
        "message": result.message,
    }


# ══════════════════════════════════════════════════════════════
# 数据与会话
# ══════════════════════════════════════════════════════════════


@app.post("/api/datasets")
async def upload_dataset(file: UploadFile):
    """接收上传的文件 → 落盘 → 提取结构 → 入库。"""
    content = await file.read()
    filename = file.filename or "upload.csv"

    path = save_upload(content, filename, DATA_DIR)
    df = load_dataframe(path)
    schema = extract_schema(df)

    name = Path(filename).stem
    dataset_id = get_store().create_dataset(
        name=name, filename=filename, schema=schema, storage_path=str(path)
    )
    get_store().create_dataset_snapshot(
        dataset_id,
        file_hash="sha256:" + hashlib.sha256(content).hexdigest(),
        schema=schema,
    )
    return {"dataset_id": dataset_id, "name": name, "schema": schema}


@app.get("/api/datasets/{did}")
async def get_dataset(did: str):
    """按 id 取数据集信息。

    用途：切换到历史会话时，顶部和预览区要显示**那个会话对应的**数据集，
    而不是当前上传的这份。没有它俩就会对不上。
    """
    ds = get_store().get_dataset(did)
    if ds is None:
        raise HTTPException(404, "dataset not found")
    return {"dataset_id": ds["id"], "name": ds["name"], "schema": ds["schema"]}


@app.post("/api/sessions")
async def create_session(body: SessionIn):
    if get_store().get_dataset(body.dataset_id) is None:
        raise HTTPException(404, "dataset not found")

    store = get_store()
    sid = store.create_session(body.dataset_id, body.title)

    # 把整行数据一并返回。
    # 为什么？—— 前端要把它直接插进列表，如果只给一个 id，
    # 前端还得再拉一次列表才能显示出来，白多一次网络往返。
    # 同理，PATCH 也返回完整行。
    return {"session_id": sid, "session": store.get_session(sid)}


@app.get("/api/sessions")
async def list_sessions():
    return get_store().list_sessions()


@app.patch("/api/sessions/{sid}")
async def rename_session(sid: str, body: RenameIn):
    """改会话标题。"""
    store = get_store()
    if store.get_session(sid) is None:
        raise HTTPException(404, "session not found")
    title = body.title.strip()[:60]
    if not title:
        raise HTTPException(400, "标题不能为空")
    store.update_session_title(sid, title)
    return {"ok": True, "title": title, "session": store.get_session(sid)}


@app.delete("/api/sessions/{sid}")
async def delete_session(sid: str):
    """删除会话及其全部数据（消息、事件、图表）。

    ⚠️ 不可恢复。前端必须二次确认。
    """
    store = get_store()
    if store.get_session(sid) is None:
        raise HTTPException(404, "session not found")

    # 万一这一轮还在跑，先叫停 —— 否则它会把新事件写回一个已删除的会话
    request_stop(sid)

    chart_ids = store.delete_session(sid)

    # 数据库记录删了，磁盘上的 png 也要清掉，否则一直堆着
    removed = 0
    for cid in chart_ids:
        try:
            (Path(CHART_DIR) / f"{cid}.png").unlink(missing_ok=True)
            removed += 1
        except OSError:
            # 删不掉就算了，不该因为一个文件让整个删除失败
            pass
    clear_stop(sid)
    return {"ok": True, "charts_removed": removed}


# ══════════════════════════════════════════════════════════════
# 提问 —— 启动后台任务
# ══════════════════════════════════════════════════════════════


@app.post("/api/sessions/{sid}/ask")
async def ask(sid: str, body: AskIn, background: BackgroundTasks):
    """立刻返回，Agent 在后台线程里跑，结果通过事件流推给前端。

    为什么要"立刻返回"？
      Agent 跑一次要好几秒到几十秒。如果这个接口等它跑完再返回，
      前端会一直转圈，而且看不到中间过程。
      所以：**立刻返回"已开始"，然后前端去 /stream 看进展**。
    """
    store = get_store()
    session = store.get_session(sid)
    if session is None:
        raise HTTPException(404, "session not found")

    store.add_message(sid, "user", body.question)

    # 第一次提问时，把会话标题改成这个问题。
    # 否则列表里全是数据集名（「sample_sales」「sample_sales」…），根本分不清。
    if store.count_user_messages(sid) == 1:
        store.update_session_title(sid, body.question.strip()[:40])

    # 新一轮开始，先把上一轮可能残留的停止旗标清掉
    clear_stop(sid)
    try:
        profile_snapshot = _active_profile_snapshot()
    except Exception as exc:
        raise HTTPException(503, "当前模型配置不可用，请检查模型设置") from exc
    background.add_task(
        _run_agent, sid, session["dataset_id"], body.question, profile_snapshot
    )
    return {"ok": True}


@app.post("/api/sessions/{sid}/stop")
async def stop(sid: str):
    """请求停止这一轮分析。

    注意是"请求" —— Agent 在下一步的间隙才会真正退出，
    不是立刻中断。原因见 agent.py 里 should_stop 的注释。
    """
    if get_store().get_session(sid) is None:
        raise HTTPException(404, "session not found")
    request_stop(sid)
    return {"ok": True}


def _run_agent(
    session_id: str,
    dataset_id: str,
    question: str,
    profile_snapshot: LLMProfileSnapshot | None = None,
) -> None:
    """在后台线程里跑 Agent，把每条事件写进数据库。

    ⚠️ 这个函数里的任何异常都必须被捕获 ——
      后台线程里抛异常不会让请求失败，只会静默死掉，非常难查。
    """
    store = get_store()
    ds = store.get_dataset(dataset_id)
    if ds is None:
        return

    df = load_dataframe(ds["storage_path"])
    run_id = uuid.uuid4().hex
    provenance = ProvenanceRecorder(session_id=session_id, run_id=run_id)
    ctx = RunContext(
        session_id=session_id,
        tool_ctx=ToolContext(
            df=df,
            sandbox=Sandbox(df, CHART_DIR),
            provenance=provenance,
        ),
        max_steps=MAX_STEPS,
        # ⚠️ 接着上次的序号往下发，不能从 1 重来。
        #    同一个会话可以被问很多次，序号撞车会让前端收不到新事件。
        seq=store.max_seq(session_id),
        # 用户点「停止」时这个函数返回 True，循环下一轮就退出
        should_stop=lambda: stop_requested(session_id),
        run_id=run_id,
    )
    ctx.provenance = provenance

    try:
        llm = (
            LLM.from_snapshot(profile_snapshot, _secret_store)
            if profile_snapshot is not None
            else LLM()
        )
        for event in run_analysis(question, llm, ctx):
            store.record_event(event)
            store.save_provenance(ctx.provenance)

            published_chart_ids: set[str] = set()
            for publication in ctx.tool_ctx.sandbox.consume_chart_publications():
                publication_id = publication.get("chart_id")
                if not isinstance(publication_id, str):
                    continue
                published_chart_ids.add(publication_id)
                store.add_chart(
                    session_id,
                    publication_id,
                    str(Path(CHART_DIR) / f"{publication_id}.png"),
                    spec=publication.get("spec"),
                )

            # 出图了就把图表记录存下来，前端才能通过 /api/charts/{id} 取到
            chart_id = getattr(event, "chart_id", None)
            if chart_id and chart_id not in published_chart_ids:
                store.add_chart(
                    session_id, chart_id, str(Path(CHART_DIR) / f"{chart_id}.png")
                )

            # 结论也存一份到消息表，方便以后查看历史
            text = getattr(event, "text", None)
            if event.type == "answer" and text:
                store.add_message(session_id, "assistant", text)

    except Exception as exc:
        # 兜底：把异常也变成一条事件存下来，前端能看到而不是默默失败
        err = ErrorEvent(
            seq=ctx.next_seq(),
            session_id=session_id,
            scope="agent",
            message=repr(exc),
            recoverable=False,
        )
        store.record_event(err)


# ══════════════════════════════════════════════════════════════
# 事件流
# ══════════════════════════════════════════════════════════════


@app.get("/api/sessions/{sid}/events")
async def list_events(sid: str, after: int = 0):
    """一次性取历史事件（不走 SSE）。用于刷新页面后回填。"""
    return [
        _sanitize_visible_event(row)
        for row in get_store().list_events(sid, after_seq=after)
    ]


def _sanitize_visible_event(row: dict) -> dict:
    """Hide legacy machine-readable answer blocks without mutating stored events."""
    if row.get("type") != "answer":
        return row
    payload = row.get("payload")
    if not isinstance(payload, dict) or not isinstance(payload.get("text"), str):
        return row
    visible_text, _, _ = parse_metric_claims(payload["text"])
    if visible_text == payload["text"]:
        return row
    return {**row, "payload": {**payload, "text": visible_text}}


@app.get("/api/sessions/{sid}/provenance")
async def list_provenance(sid: str):
    """读取结构化证据图；与可回放的事件流保持独立。"""
    if get_store().get_session(sid) is None:
        raise HTTPException(404, "session not found")
    return get_store().list_provenance(sid)


@app.get("/api/sessions/{sid}/stream")
async def stream(sid: str, request: Request, after: int = 0):
    """SSE 端点：持续把新事件推给浏览器。

    做法是**轮询数据库**（每 0.25 秒查一次有没有新的 seq）。

    为什么不用内存队列？因为队列里的东西断线就丢了。
    走数据库的话，前端重连时带上位置，就能接着上次的地方继续读。

    `after` 从哪来，有两种情况：
      · 前端主动带上（`?after=N`）—— 新提一个问题时用，
        告诉服务端"我只要 N 之后的事件"，避免把历史重放一遍
        （重放会在遇到历史里的 answer 时立刻结束流）
      · 浏览器自动带的 `Last-Event-ID` 头 —— SSE 断线重连时用
    """
    store = get_store()

    async def gen():
        last = after or int(request.headers.get("last-event-id") or 0)
        deadline = time.time() + 600          # 最长推 10 分钟，防止连接泄漏

        while time.time() < deadline:
            if await request.is_disconnected():
                return

            for row in store.list_events(sid, after_seq=last):
                row = _sanitize_visible_event(row)
                last = row["seq"]
                yield (
                    f"id: {last}\n"
                    f"event: {row['type']}\n"
                    f"data: {json.dumps(row['payload'], ensure_ascii=False)}\n\n"
                )
                if row["type"] in {"answer", "stopped", "error"}:
                    # 这三种事件意味着这一轮结束了
                    yield "event: done\ndata: {}\n\n"
                    return

            await asyncio.sleep(0.25)      # 让出控制权，别把 CPU 占满

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        # X-Accel-Buffering: no —— 防止反向代理缓冲，否则流式就没意义了
    )


# ══════════════════════════════════════════════════════════════
# 图表
# ══════════════════════════════════════════════════════════════


@app.get("/api/charts/{chart_id}")
async def get_chart(chart_id: str):
    row = get_store().get_chart(chart_id)
    if row is None or not Path(row["file_path"]).exists():
        raise HTTPException(404, "chart not found")
    return FileResponse(row["file_path"], media_type="image/png")


@app.get("/api/charts/{chart_id}/spec")
async def get_chart_spec(chart_id: str):
    row = get_store().get_chart(chart_id)
    if row is None or row.get("spec") is None:
        raise HTTPException(404, "interactive chart spec not found")
    return {
        "chart_id": chart_id,
        "render_mode": row.get("render_mode") or "interactive",
        "spec": row["spec"],
        "image_url": f"/api/charts/{chart_id}",
    }
