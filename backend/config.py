"""集中读取配置。

为什么单独一个文件？
  如果每个模块都自己 os.environ.get(...)，改一个配置项要翻好几个文件。
  收拢到一处，改只改这里。

⚠️ 关于路径：全部基于**项目根目录**，不基于"当前工作目录"。
  因为测试可能在别的目录跑，用相对路径会找不到文件。
"""
from __future__ import annotations

import os
from pathlib import Path

# 本文件在 backend/ 下，parents[1] 就是项目根
ROOT = Path(__file__).resolve().parents[1]

DATA_DIR = str(ROOT / "data")
CHART_DIR = str(ROOT / "data" / "charts")
DB_PATH = str(ROOT / "data" / "app.db")

MAX_STEPS = int(os.environ.get("MAX_STEPS", "10"))


def load_dotenv(path: str | Path | None = None) -> None:
    """极简 .env 读取，避免引入 python-dotenv 依赖。

    只处理 KEY=VALUE 这种最简单的情况 —— 够用就行。
    用 setdefault 而不是直接赋值：**已存在的环境变量优先**，
    这样临时想覆盖某个配置，在命令行 set 一下就行，不用改文件。
    """
    p = Path(path) if path else ROOT / ".env"
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip())
