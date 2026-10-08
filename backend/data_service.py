"""数据文件的读取、结构提取与上传落盘。

职责边界很窄：只管"文件和 DataFrame 之间的转换"。
不碰数据库、不碰网络、不知道有 Agent 这回事。
"""
from __future__ import annotations

import re
import uuid
from pathlib import Path

import pandas as pd

SUPPORTED = {".csv", ".xlsx", ".xls"}


def load_dataframe(path: str | Path) -> pd.DataFrame:
    """按扩展名挑对应的读取方式。

    为什么不让调用方自己决定？
      因为"什么时候用 read_csv、什么时候用 read_excel"是**这个模块的知识**，
      调用方不该知道。将来加 parquet 支持，也只改这里。
    """
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".csv":
        return pd.read_csv(path)
    if suffix in {".xlsx", ".xls"}:
        return pd.read_excel(path)
    raise ValueError(f"不支持的文件类型：{suffix}（仅支持 {sorted(SUPPORTED)}）")


def extract_schema(df: pd.DataFrame) -> dict:
    """提取数据的"长相"，用于前端预览和拼进系统提示词。"""
    return {
        "columns": [str(c) for c in df.columns],
        "dtypes": {str(c): str(df[c].dtype) for c in df.columns},
        "row_count": int(len(df)),
        "missing": {str(c): int(df[c].isna().sum()) for c in df.columns},
        # 预览弹窗内部有独立滚动区，保留最多 50 行让用户能浏览更多真实数据；
        # 完整 DataFrame 仍只保存在服务端，Agent 分析使用完整数据。
        "head": df.head(50).to_dict(orient="records"),
        # ↑ orient="records" 让它变成 [{列名: 值}, ...]，
        #   直接就能 json 序列化给前端用
    }


def _safe_name(filename: str) -> str:
    """只保留文件名，并过滤掉路径分隔符等危险字符。

    ⚠️ 为什么必须做这一步：
      用户上传的文件名可能是 "../../../windows/system32/xxx"，
      直接拿来拼路径会把文件写到系统目录去。
      这叫**路径穿越攻击**，是文件上传功能的经典漏洞。
    """
    name = Path(filename).name          # "../a/b.csv" → "b.csv"
    name = re.sub(r"[^0-9A-Za-z_.一-鿿-]", "_", name)
    return name or "upload.csv"


def save_upload(content: bytes, filename: str, dest_dir: str) -> Path:
    """把上传的字节流写到磁盘，返回落盘路径。

    文件名前面加一段随机串，避免同名文件互相覆盖。
    """
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / f"{uuid.uuid4().hex[:8]}_{_safe_name(filename)}"
    target.write_bytes(content)
    return target
