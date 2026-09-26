# 06 · 工具层 `backend/tools.py` —— 复习笔记

> 对应文件：`backend/tools.py`（计划里的 **T5**）
> 日期：2026-09-26
> 前置：[[03-tool-calling]]、[[05-sandbox]]

---

## 一句话总结

> **工具层是"翻译层"：把模型的 JSON 参数，翻译成真正的函数调用。**
>
> 统一协议：`(args, ctx) -> Observation`
>
> 两条铁律：
> 1. **工具永不抛异常** —— 出问题就返回 `ok=False`，让模型自己看到、自己改
> 2. **`description` 是写给模型看的**，不是写给人看的文档

---

## 它站在哪

```
   模型                      工具层                    沙箱
（只会说 JSON）  ──翻译──▶  （认得函数）  ──────▶  （真正跑代码）
```

模型**没有执行能力**。它只会输出一段 JSON，说"我想调 `run_python`，参数是 `{"code": "..."}`"。
真正把这段 JSON 变成一次函数调用的，是你写的工具层。

**这就是 03 课那条 `REGISTRY` 的正式版。**

---

## 代码地图

| 行号 | 干什么 | 重要度 |
|---|---|---|
| 28-31 | `ToolContext` —— 把 `df` 和 `sandbox` 打包 | ★★ |
| 45-50 | 两个参数模型 `EmptyArgs` / `RunPythonArgs` | ★★ |
| 64-70 | `Tool` Protocol —— "工具长什么样"的约定 | ★★ |
| **81-113** | **工具一 `inspect_data`** | ★★ |
| 92-95 | 它的 `description`（两句话，各管一件事）| ★★★ |
| **124-171** | **工具二 `run_python`** | ★★★ |
| **143-151** | **★ 全项目最该认真写的一段文字** | ★★★ |
| 163-167 | `if not code` —— 永不抛异常的第一道防线 | ★★★ |
| 180-183 | `TOOLS` 注册表（花名册）| ★★ |
| 186-199 | `_to_openai_schema()` —— 自动生成说明书 | ★★ |
| 204 | `TOOL_SCHEMAS` —— 发给模型的那份 | ★★ |

---

## 核心概念 1：为什么要把 `df` 和 `sandbox` 打包？

```python
@dataclass
class ToolContext:
    df: pd.DataFrame
    sandbox: Sandbox
```

工具函数如果直接写 `def run(self, args, df, sandbox)`，会怎样？

**今天没问题。但明天你想加一个「数据库连接」，后天想加一个「用户权限」——**
**每加一样，所有工具的签名都要改一遍，所有调用点也要改。**

打包成一个 `ctx` 之后，工具函数永远只收一个参数。
以后加东西只改 `ToolContext` 这一个类，**所有工具自动就有了**。

> 这个套路有个名字叫「参数对象」。不是什么高深东西，
> 就是"与其传一堆零散参数，不如打包成一个箱子递过去"。

---

## 核心概念 2：加新工具，不改任何现有代码

```python
class Tool(Protocol):
    name: str
    description: str
    args_schema: type[BaseModel]
    def run(self, args: dict, ctx: ToolContext) -> Observation: ...
```

注意：**下面两个工具类都没有继承 `Tool`。**

那 `Tool` 有什么用？它只是说：「只要你有这四样东西，我就把你当工具用。」
这叫**结构化类型**（鸭子类型）——"长得像鸭子、叫起来像鸭子，那就是鸭子"。

**好处很具体**：想加一个「查数据库」的工具？
写一个新类，放进 `TOOLS` 字典，**完事**。不用改 `agent.py`、不用改 `server.py`、不用改前端。

> 对比：如果用继承（`class DbTool(Tool)`），也能跑，但你会开始纠结
> "抽象基类该放哪些方法"、"要不要加个 before_run 钩子"……
> Protocol 逼你想清楚：**我到底只需要哪四样东西？**

---

## 核心概念 3：★ `description` 是写给**模型**看的

这是工具层最反直觉、也最重要的一点。

你平时写注释是给同事看的。但 `description` 是**直接塞进发给模型的提示词里**的 ——
模型就是靠读这段话来决定"现在该不该调这个工具"。

行业调研里有个数字：**工具描述写得好不好，模型决策准确率能从 60% 提到 95%。**

`run_python` 的 description 一共六句话，**每一句都在堵一个具体的坑**：

| 那句话 | 不写会怎样 |
|---|---|
| "数据集已预置为变量 `data`（也可写作 `df`）" | 模型写的代码第一行就 `NameError` |
| "pandas 已导入为 `pd`，numpy 已导入为 `np`，不需要自己 import" | 模型写 `import pandas as pd`，而沙箱白名单里是 `pd`，白折腾 |
| "要看到结果，请使用 `print()`，或把表达式写在代码最后一行" | 模型算完了却看不到输出，**以为失败了，反复重试，白烧 token** ← 最贵的一个坑 |
| "变量在多次调用之间会保留，可以分步计算" | 模型每次调用都重新读一遍数据，又慢又浪费 |
| "调用 `save_chart()` 保存，不要使用 `plt.savefig`" | 模型写 `plt.savefig`，而沙箱屏蔽了文件写入，直接失败 |

**记住这个句式：不写会怎样。**
写工具描述的时候，你不是在写文档，你是在**提前堵住模型会犯的错**。

`inspect_data` 的第二句也是一个道理：

> "在对数据的列名或内容不确定时，**先调用它**来了解数据长什么样。"

为什么必须有这句？因为模型手里有**两个**工具，它得判断"现在该用哪个"。
你不告诉它"不确定时先调我"，它就可能直接去写代码，然后 `KeyError`。

---

## 核心概念 4：❌ 工具永不抛异常

```python
def run(self, args: dict, ctx: ToolContext) -> Observation:
    code = args.get("code")

    if not code or not isinstance(code, str):
        return Observation(
            ok=False,
            result="参数错误：缺少必需的字符串参数 'code'。请重新调用并传入代码。",
        )
```

模型偶尔会忘记给参数（传个空 dict 进来），或者给个 `None`。

**这时候抛异常会怎样？**

```
抛异常 → agent.py 的循环崩了 → 模型再也拿不到结果
       → 它以为自己只是"这一步失败了"，但实际上整次分析结束了
       → 用户看到一个报错，而不是一个自我修正过的答案
```

**返回 `ok=False` 会怎样？**

```
返回 ok=False → 模型读到 "参数错误：请重新调用并传入代码"
              → 它照着改，重新调用 → 这次成功了
              → 用户看到的是"Agent 自己改好了"
```

**这就是「Agent 能自我纠错」的实现方式。**

注意 `not code` 这个小技巧：它同时挡住 **`None`、空字符串、参数缺失** 三种情况。
写 `if code is None` 只能挡住一种。

> 配套测试：`test_run_python_missing_code_arg_returns_error`、
> `test_run_python_error_is_returned_not_raised`

---

## 核心概念 5：说明书是**自动生成**的

```python
TOOL_SCHEMAS = [_to_openai_schema(t) for t in TOOLS.values()]
```

`_to_openai_schema()` 里最关键的一行是：

```python
"parameters": tool.args_schema.model_json_schema(),
```

Pydantic 模型**自己会长出 JSON Schema**，你不用手写。

**手写会怎样？** 改参数时要改两处（Python 里一处、JSON Schema 里一处），
改漏了一处，模型收到的说明书就是错的 —— 而且这种错**不会报错**，
只会表现为"模型老是用错工具"，极其难查。

---

## 自己跑一遍

```bash
PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m backend.tools
```

⚠️ **必须用 `-m`，不能直接 `python backend/tools.py`。**

为什么？文件里有 `from backend.sandbox import ...`：

| 跑法 | `sys.path` 里有什么 | 结果 |
|---|---|---|
| `python backend/tools.py` | `backend/` 那一层 | ❌ 找不到 `backend` 包 |
| `python -m backend.tools` | 项目根目录 | ✅ 正常 |

> **规则：只要文件里有 `from backend.xxx import`，就用 `-m` 跑。**

---

## 自测题

**1. `ToolContext` 不打包，直接把 `df` 和 `sandbox` 当参数传，会有什么问题？**

<details>
<summary>答案</summary>

不是"跑不起来"，是**以后加东西很痛**。每加一个新依赖，
所有工具的签名都要改、所有调用点都要改。打包后永远只收一个参数。
</details>

**2. 为什么 `run_python` 的 description 要写明"用 `print()` 或把表达式写在最后一行"？**

<details>
<summary>答案</summary>

不写的话，模型算完了但看不到输出，会**以为失败**，然后反复重试。
它不会报错，只会**悄悄烧你的 token**。这是最贵的一个坑。
</details>

**3. 模型传了空的 `args` 进来，工具应该抛异常还是返回 `ok=False`？为什么？**

<details>
<summary>答案</summary>

返回 `ok=False`。抛异常会让 `agent.py` 的循环断掉，模型再没有机会改。
返回 `ok=False`，模型能在下一步读到错误信息并自己修正 ——
这就是 Agent 自我纠错的机制。
</details>

**4. `Tool` 是个 Protocol，但两个工具都没继承它。那它是干嘛的？**

<details>
<summary>答案</summary>

它是**约定**，不是父类。只要一个类有 `name`/`description`/`args_schema`/`run`
这四样，就当它是工具。好处：加新工具不用改任何现有代码。
</details>

---

## 下一步

工具层通了 → 该看**谁在调用工具**了：`backend/agent.py` 的主循环。
那是整个项目的心脏，也是 [[04-agent-loop]] 那 30 行的正式版。

见 [[07-主循环-agent-py]]。
