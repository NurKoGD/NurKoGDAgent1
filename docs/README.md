# 文档索引

> 项目所有文档的入口。**新会话从这里开始找。**

## 核心文档

| 文档 | 内容 | 什么时候看 |
|---|---|---|
| [设计文档](superpowers/specs/2026-09-21-data-agent-design.md) | 架构、组件、数据模型、学习路线、两周计划 | **要理解设计时** |
| [实施计划](superpowers/plans/2026-09-21-data-agent.md) | 17 个任务 / 108 个步骤，含可运行代码 | **动手开发时** |
| [答辩准备](答辩准备.md) | 老师的问题+话术、竞品分析、演示脚本、追问备答 | **答辩前必读** |
| [待定事项与想法池](待定事项与想法池.md) | 讨论过未决定的功能、砍掉的理由、决策记录 | **有余力时挑做** |
| [开源参考清单](开源参考清单.md) | 学习+开发两用的开源项目，含"带着什么问题读" | **遇到问题时** |
| [源码解读](源码解读.md) | 项目结构与已写代码的详细解读，含 Python 语法速查 | **看不懂代码时** |

## 学习材料

| 位置 | 内容 |
|---|---|
| [learning/README.md](../learning/README.md) | 教学说明、每课教法、必做实验 |
| `learning/01-05*.py` | 学习阶梯，5 课，全部可独立运行 |
| [learning/notes/](../learning/notes/) | 学习笔记（每课一篇）|

## 代码对应关系

```
learning/01_hello_llm.py       →  backend/llm.py        (T3 你在写)
learning/03_tool_calling.py    →  backend/tools.py      (T5 待做)
learning/04_agent_loop.py      →  backend/agent.py      (T6 待做)
learning/05_sandbox.py         →  backend/sandbox.py    (✅ 已完成)
                               →  backend/events.py     (✅ 已完成)
```

## 快速命令

```bash
# 跑测试
.venv/Scripts/python.exe -m pytest backend/tests -q

# 生成演示数据
PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe evals/make_sample_data.py

# 数字溯源实验
PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe evals/verify_number_audit.py

# 学习阶梯
PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe learning/01_hello_llm.py
```

## 当前进度（2026-09-23）

| 模块 | 状态 |
|---|---|
| T1 骨架 / T2 事件定义 / T4 沙箱 | ✅ 完成 |
| **T3 `llm.py`** | ⏳ **进行中（用户负责）** |
| T5 工具层 / T6 主循环 | ⬜ 待做 |
| store / data_service / server / frontend | ⬜ 待做（Claude 负责）|
