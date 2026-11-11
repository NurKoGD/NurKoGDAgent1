# 文档索引

> 项目所有文档的入口。**新会话从这里开始找。**

## 核心文档

| 文档 | 内容 | 什么时候看 |
|---|---|---|
| ★ [开发进度](开发进度.md) | 验收标准 / 任务清单 / 差异化落地状态 / 已知限制 | **问"做到哪了"时** |
| ★ [学习进度](学习进度.md) | 学习阶梯 / 笔记索引 / 概念自查清单 | **问"学到哪了"时** |
| [设计文档](superpowers/specs/2026-09-21-data-agent-design.md) | 架构、组件、数据模型、学习路线、两周计划 | **要理解设计时** |
| [实施计划](superpowers/plans/2026-09-21-data-agent.md) | 17 个任务 / 108 个步骤，含可运行代码 | **动手开发时** |
| [答辩准备](答辩准备.md) | 老师的问题+话术、竞品分析、演示脚本、追问备答 | **答辩前必读** |
| ★ [答辩全流程讲稿](答辩全流程讲稿.md) | 从开场、架构、演示到创新点、追问和边界的完整讲稿 | **按顺序练习答辩** |
| ★ [可信度提示与证据链说明](可信度提示与证据链说明.md) | 单独解释 Execution、Artifact、Fact、Claim 及可信度状态 | **理解可信度提示时** |
| [待定事项与想法池](待定事项与想法池.md) | 讨论过未决定的功能、砍掉的理由、决策记录 | **有余力时挑做** |
| [开源参考清单](开源参考清单.md) | 学习+开发两用的开源项目，含"带着什么问题读" | **遇到问题时** |
| ★ [架构图解](架构图解.md) | **五层各自干什么、数据怎么在层间变形**，含端到端时序图与边界路径 | **不理解系统怎么跑时** |
| [源码解读](源码解读.md) | 项目结构与已写代码的详细解读，含 Python 语法速查 | **看不懂代码时** |

## 学习材料

| 位置 | 内容 |
|---|---|
| [learning/README.md](../learning/README.md) | 教学说明、每课教法、必做实验 |
| `learning/01-05*.py` | 学习阶梯，5 课，全部可独立运行 |
| [learning/notes/](../learning/notes/) | 学习笔记（7 篇，见[学习进度](学习进度.md)§四）|

## 代码对应关系

```
learning/01_hello_llm.py       →  backend/llm.py          ✅
learning/03_tool_calling.py    →  backend/tools.py        ✅
learning/04_agent_loop.py      →  backend/agent.py        ✅
learning/05_sandbox.py         →  backend/sandbox.py      ✅
                               →  backend/events.py       ✅
```

## 快速命令

```bash
# 跑测试
.venv/Scripts/python.exe -m pytest backend/tests -q

# ★ 数字溯源演示（不打 API，2 秒，确定性）
PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m evals.demo_provenance

# 命令行跑一次真的分析
PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m backend.cli data/sample_sales.csv "哪个月卖得最好？"

# 对照实验：大模型直接读 vs 跑代码算
PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m evals.compare

# 生成演示数据
PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe evals/make_sample_data.py

# 学习阶梯
PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe learning/01_hello_llm.py
```

## 当前进度

**见 [开发进度.md](开发进度.md)（开发）和 [学习进度.md](学习进度.md)（学习）。**

> 那两份是**活的文档**，每次有实质进展都会更新。
> 不要在别处另写一份进度 —— 会不同步。

