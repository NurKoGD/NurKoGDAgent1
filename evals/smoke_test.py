"""端到端冒烟测试：真启动服务器，走一遍完整的 HTTP 流程。

跑法：python -m evals.smoke_test

这是**答辩前必跑**的一项 —— 它验证整条链路是通的：
  上传 → 建会话 → 提问 → 事件流 → 拿到结论
"""
from __future__ import annotations

import pathlib
import subprocess
import sys
import time

import httpx

PORT = 8123
BASE = f"http://127.0.0.1:{PORT}"


def main() -> int:
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.server:app",
         "--port", str(PORT), "--log-level", "warning"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(60):
            try:
                httpx.get(f"{BASE}/api/sessions", timeout=1)
                break
            except Exception:
                time.sleep(0.5)
        else:
            print("❌ 服务没起来")
            return 1

        c = httpx.Client(base_url=BASE, timeout=30)

        print("① 上传 CSV")
        csv = pathlib.Path("data/sample_sales.csv").read_bytes()
        ds = c.post("/api/datasets",
                    files={"file": ("sample_sales.csv", csv, "text/csv")}).json()
        print(f"   ✓ {ds['schema']['row_count']} 行 × {len(ds['schema']['columns'])} 列")

        print("② 建会话")
        sid = c.post("/api/sessions",
                     json={"dataset_id": ds["dataset_id"], "title": "冒烟测试"}).json()["session_id"]
        print(f"   ✓ {sid[:8]}…")

        print("③ 提问")
        print("   ", c.post(f"/api/sessions/{sid}/ask",
                            json={"question": "哪个月卖得最好？"}).json())

        print("④ 轮询事件")
        last, kinds = 0, []
        for _ in range(120):
            for row in c.get(f"/api/sessions/{sid}/events", params={"after": last}).json():
                last = row["seq"]
                kinds.append(row["type"])
            if kinds and kinds[-1] in ("answer", "stopped", "error"):
                break
            time.sleep(0.5)
        print(f"   ✓ {len(kinds)} 条：{' → '.join(kinds)}")

        print("⑤ 结论")
        events = c.get(f"/api/sessions/{sid}/events").json()
        answer = [e for e in events if e["type"] == "answer"]
        if answer:
            print("   " + answer[-1]["payload"]["text"][:200].replace("\n", " "))

        ok = bool(kinds) and kinds[-1] == "answer"
        print()
        print("✅ 端到端打通" if ok else "⚠️ 没拿到 answer")
        return 0 if ok else 1
    finally:
        proc.terminate()
        proc.wait(timeout=10)


if __name__ == "__main__":
    raise SystemExit(main())
