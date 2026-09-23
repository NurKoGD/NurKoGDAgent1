# 03 · 工具调用 ★ Agent 诞生的瞬间 —— 复习笔记

> 对应文件：`learning/03_tool_calling.py`
> 日期：2026-09-22
> 前置：[[01-hello-llm]]、[[02-structured-output]]

---

## 一句话总结

> **模型能"下单"（`tool_calls`），但"送货"（执行）的是你。**
>
> - `content` 空 / `tool_calls` 满 = **它在要东西**
> - `tool_calls` 变回 `None` = **它干完了**（04 课靠这个信号决定停不停）

---

## 全课地图（先看这个，不然一定迷路）

```
┌────────────── 你的 Python 程序（本机）──────────────┐
│   df                    ← 真实数据（CSV）            │
│   get_month_total()     ← 真正干活的函数             │
└───────────────────────┬─────────────────────────────┘
                        │
          TOOLS 说明书 ──┤ ① 你把「说明书」交给模型
                        │
┌───────────────────────▼─────────────────────────────┐
│            模型（在 DeepSeek 的服务器上）             │
│   它 ✗ 看不见 df                                     │
│   它 ✗ 看不见 get_month_total 的代码                 │
│   它 ✓ 只能看见 TOOLS 里那段文字  ← ★★★              │
└───────────────────────┬─────────────────────────────┘
                        │
        tool_calls 请求单 ┘ ② 它递回来一张"我要这个"的单子
```

---

## 代码地图

| 行号 | 干什么 | 重要度 |
|---|---|---|
| 24-41 | `load_env` + 客户端（同 01/02）| 杂活 |
| 44-45 | 读 CSV 进 `df` | 看一眼 |
| 49-52 | **`get_month_total()` —— Python 世界的工具** | ★★ |
| **55-76** | **`TOOLS` —— 同一个函数的"第二遍写法"（给模型看）** | ★★★ |
| 78 | `QUESTION` | ★ 实验改这里 |
| 83 | `messages` —— **这次只有 user，没有 system** | ★ |
| **86** | **第一次调用：多了 `tools=TOOLS`** | ★★★ |
| 96-97 | 防御代码：模型可能不调工具 | ★★ |
| 100-102 | 解析请求单（`json.loads`）| ★★★ |
| **108** | **`get_month_total(**fn_args)` —— 你替它执行** | ★★★ |
| 113-130 | **两条 `append` —— 必须成对** | ★★★ |
| 132-137 | 第二次调用 | ★★★ |
| 139-165 | 结尾 `print` —— **教学内容，不是代码** | 跑完必读 |

---

## 核心概念 1：同一个工具，写了两遍 ★

**这是 03 最容易糊的地方。**

### 第一遍：给 Python 看的（第 49-52 行）

```python
def get_month_total(month: int) -> float:
    """查询指定月份的销售总额。"""
    sub = df[df["日期"].str.startswith(f"2026-{month:02d}")]
    return float(sub["金额"].sum())
```

逐行拆：

```python
f"2026-{month:02d}"                    # month=3 → "2026-03"（02d = 补足 2 位）
df["日期"].str.startswith("2026-03")   # 每行判断是否以它开头 → True/False
df[ ... ]                              # 用这串 True/False 筛行 → 只剩 3 月
sub["金额"].sum()                      # 把筛选出的金额加起来
float(...)                             # 转普通小数（避开 numpy 类型的坑）
```

> ⚠️ **这个函数，模型完全看不见。** 不在 `messages` 里，也不在 `TOOLS` 里。
> 模型只知道"世界上存在一个叫 `get_month_total` 的东西"，**怎么实现的它一无所知**。
> **这就是它必须"请求你"来执行的原因 —— 它自己干不了。**

### 第二遍：给模型看的（第 58-76 行）

```python
TOOLS = [{
    "type": "function",                        # 固定写法，照抄
    "function": {
        "name": "get_month_total",             # ← 函数名叫什么
        "description": "查询指定月份的销售总额（单位：元）。当用户询问某个月的销售额时使用。",
        "parameters": {                         # ← 参数长什么样
            "type": "object",
            "properties": {
                "month": {"type": "integer", "description": "月份，取值 1 到 12"}
            },
            "required": ["month"],             # ← 必填项
        },
    },
}]
```

字段对照表：

| `TOOLS` 里的字段 | 说的是 | 对应 Python 那边 |
|---|---|---|
| `name` | "我叫什么名字" | `def get_month_total` |
| `description` | **"我干什么的、什么时候该用我"** | 函数的文档字符串 |
| `parameters.properties` | "我能收哪些参数" | 函数的参数列表 |
| `"type": "integer"` | "month 得是整数" | `month: int` |
| `required` | "month 不给不行" | 没有默认值 = 必填 |

### ★ 第 56-57 行那句话是这一课的核心

```python
# 注意：这不是给程序员看的文档，是**给模型看的**。
# 模型只能通过这段描述来理解这个工具是干什么的、参数怎么填。
```

**`description` 写得好不好，直接决定模型能不能用对** —— 因为它**只有这段文字**可以依靠。

> 类比：给一个从没见过你公司系统的新同事写纸条。
> 写"查数据" → 他不知道啥时候该用。
> 写"查询指定月份的销售总额（单位：元）。当用户询问某个月的销售额时使用。" → 一看就懂。

---

## 核心概念 2：字典 vs 对象 —— "翻译回字典"到底在说什么 ★

**实测并排**（同一份数据，两种形态）：

```
【收回来是「对象」】type = ChatCompletionMessage
    msg.model_dump() 内部藏着的字典：
    {
      "content": "I'll look up the sales total for March.",
      "refusal": null,          ← 多余（OpenAI 的字段，DeepSeek 用不上）
      "role": "assistant",
      "annotations": null,      ← 多余
      "audio": null,            ← 多余
      "function_call": null,    ← 多余
      "tool_calls": [{ "id": "call_00_bbkuj49...", "function": {...}, "type": "function", "index": 0 }]
    }

【手写拼的是「字典」】
    {
      "role": "assistant",
      "content": "I'll look up the sales total for March.",
      "tool_calls": [{ "id": "call_00_bbkuj49...", "type": "function", "function": {...} }]
    }
```

**内容完全对得上 —— 同样的 id、同样的 arguments、同样的 content。**

### 两种形态的区别

| | 你**发出去**的 `messages` | 你**收回来**的 `msg` |
|---|---|---|
| 类型 | `dict`（字典）| `ChatCompletionMessage`（**对象**）|
| 取值 | `m["content"]` 方括号 | `msg.content` **点号** |
| 谁方便 | **网络传输**（要 JSON）| **你写代码**（有自动补全）|

### 为什么有两种？因为 SDK 是"翻译官"

```
你写代码 ──[字典]──► SDK ──[JSON]──► 网络 ──► DeepSeek
                                                 │
你写代码 ◄─[对象]── SDK ◄──[解析]── 网络 ◄────────┘
```

### 那为什么不直接 `messages.append(msg)`？

| # | 原因 |
|---|---|
| ① | `msg` 是**对象**，`messages` 里装的全是**字典** —— 类型对不上 |
| ② | 就算转成字典，它带着 4 个没用的 `null` 字段 |
| ③ | **手写 = 你能控制发出去的内容**，最典型的是 `"content": msg.content or ""`（`None` → 空字符串）|

### `messages` 列表为什么非得你自己维护？

因为 **SDK 只负责"这一趟"的收发**，它不知道你要不要记账。而 `messages` 是**你自己维护的对话历史流水账**：

```
📒 流水账
├── user:      3 月份的销售额是多少？
├── assistant: [我要调 get_month_total]     ← 你根据 msg 抄进来的
└── tool:      1925.0                       ← 你执行完抄进来的
```

> **类比**：医生给你一张**检查单**（对象，字段齐全）。你要把它记到自己的**病历本**上（字典）。
> 病历本自己写，但**字段名必须按医院规矩**（`role` / `content` / `tool_calls` 一个都不能错）—— 写错了下次复诊不认。

---

## 核心概念 3：解析请求单（第 100-102 行）

```python
call    = msg.tool_calls[0]                       # 取第 0 张单子（可能有好几张）
fn_name = call.function.name                      # 'get_month_total'
fn_args = json.loads(call.function.arguments)     # {'month': 3}
```

**`msg.tool_calls[0]`** —— 又是 `[]` 取第几个。**是列表，因为模型一次可以要好几个工具**（那个 `index=0` 就是列表编号）。

### ⚠️ `arguments` 是**字符串**，必须 `json.loads`

| 取什么 | 拿到的东西 | 要解析吗 |
|---|---|---|
| `name` | `'get_month_total'` | ❌ 它本来就是**一个名字** |
| `arguments` | `'{"month": 3}'` | ✅ 它是**结构化对象**，存在字符串里 |

**为什么存成字符串？** 参数可能很复杂（嵌套字典/列表），协议统一规定：**参数一律用 JSON 字符串传。**

> 🔁 **02 课的 `json.loads` 在这里第二次出现。**
> 一句话：**模型吐出来的东西永远是字符串，想当数据用，你得自己解析。**

---

## 核心概念 4：第 108 行 —— 全课最关键的一步

```python
result = get_month_total(**fn_args)
```

**`**` 的作用**：把字典拆成一个个参数。

```python
fn_args = {'month': 3}
get_month_total(**fn_args)   # 等于 get_month_total(month=3)
```

### ★★★ 这一步真正在说什么

> **模型不会算。是你算的。**
>
> - 模型**不知道** 3 月的数据有多少行
> - 模型**不知道**怎么按日期筛选
> - 模型**不会**做加法
>
> **它只会"说"。你替它做了这件事。**

> **模型是大脑，你是手。**
> **这个分工是安全的根基** —— 执行权在你手上，你可以拒绝、可以检查、可以记日志。

---

## 核心概念 5：两条 `append` 必须成对（第 113-130 行）

```python
messages.append({
    "role": "assistant",
    "content": msg.content or "",
    "tool_calls": [{"id": call.id, "type": "function",
                    "function": {"name": fn_name, "arguments": call.function.arguments}}],
})
messages.append({
    "role": "tool",
    "tool_call_id": call.id,      # ← 同一个编号
    "content": str(result),       # "1925.0"
})
```

```
assistant 消息 ─── id: call_00_9sYU... ───┐
                                          ├── 配对！
tool 消息 ─────── tool_call_id: call_00_9sYU... ──┘
```

**为什么用编号而不是函数名？** 因为模型一次可能调**好几个同名函数**（比如同时查 3 月和 4 月，都是 `get_month_total`），**光看名字分不清哪个结果配哪个请求。**

---

## ★ 实验实录：注释掉 tool 那条 append

**改动**：把 `"role": "tool"` 那条 `append` 注释掉（4 行），其他不动。

**结果**：

```
🟢 我们执行了它，得到：1925.0          ← 函数执行成功了！
Traceback ...
  File "03_tool_calling.py", line 132
    resp2 = client.chat.completions.create(...)      ← 崩在【第二次调用】
openai.BadRequestError: Error code: 400 - {'error': {'message': "An assistant
message with 'tool_calls' must be followed by tool messages responding to each
'tool_call_id'. (insufficient tool messages following tool_calls message)",
'type': 'invalid_request_error', 'param': None, 'code': 'invalid_request_error'}}
```

### 三个要点

**① 崩的不是执行，是"下一次调用"**
函数执行成功了、`1925.0` 也拿到了。**计算没问题，崩的是"对话记录不完整"。**

**② 报错原文逐句翻译**

```
An assistant message with 'tool_calls'     一条带 tool_calls 的 assistant 消息
must be followed by                        后面必须跟着
tool messages responding to each           回应每一条请求的 tool 消息
'tool_call_id'.
(insufficient tool messages following tool_calls message)
 ↑ 补充说明：tool_calls 消息后面的 tool 消息【数量不足】
```

**`insufficient`（不足）是关键** —— 它在说**数量必须匹配**：

> 1 条请求 → 1 条回复。3 条请求 → 3 条回复。**少一条都不行。**

**③ 400 是什么**

| 状态码 | 含义 |
|---|---|
| **400** | **Bad Request —— 你发的东西不合法，服务器不收** |
| 401 | 没权限（Key 错）|
| 429 | 请求太频繁 |
| 500 | 服务器挂了 |

**400 是在"进门"时被拦下的**，请求根本没送到模型那儿。**这是协议层的规矩，不是模型的错。**

### 为什么非要这么设计？

因为 **模型没有记忆**。服务端要把 `messages` 当成一段**真实对话历史**喂给模型。而"请求了工具却没人回应"是**不可能真实发生过**的对话。

**如果放它进去，模型会怎么想？**

- "我请求了但没人理我……**是不是失败了？我再请求一次**" → **死循环**
- "没人给我结果……**那我自己编一个吧**" → **幻觉**

> **400 是一道保护你的防线。**

### ⚠️ 这个坑在真实开发里的三种形态

| 踩法 | 为什么报同一个错 |
|---|---|
| 一次调 3 个工具，只 append 了 2 条结果 | `insufficient` —— 数量对不上 |
| 工具执行抛异常，你 `continue` 跳过了 | tool 消息一条都没补 |
| 用 `try/except` 吞掉异常，循环继续 | 同上 |

### ★ 工程上的正确写法（项目里必须这么写）

> **工具执行失败，也要 append 一条 tool 消息 —— 内容就是错误信息。**

```python
成功 → messages.append({role: "tool", "content": "1925.0"})
失败 → messages.append({role: "tool", "content": "KeyError: '销售额'..."})   # 一样要发！
```

**不管成功失败，请求单和回复必须成对。**

> 这正好接上 **05 课**：既然那条 tool 消息**必须**发，那发一份能让模型自己修的完整 traceback，比发一句"失败了"强一万倍。

---

## 意外发现：`content` 不是每次都空

**第一次跑 03**：`content = ''`（完全空）
**后来再跑**：`content = "I'll look up the sales total for March."`（说了一句话）

**同一个问题、同一份代码，两次不一样** —— 这就是 01 课说的"**模型是概率机器**"。

> 这解释了 04 课里为什么有：
> ```python
> if msg.content:
>     print(f"💭 第 {step} 步 模型说：{msg.content.strip()}")
> ```
> **有就打印，没有就算了。**
> 也解释了为什么拼字典要写 `msg.content or ""` —— **它可能是 `None`，可能是字符串，两种都得兜住。**

---

## 全课步骤表

| 步骤 | 代码 | 谁在做 | 关键点 |
|---|---|---|---|
| 1 | `TOOLS = [...]` | 你 | **给模型看的说明书** |
| 2 | `create(..., tools=TOOLS)` | 你 → 模型 | 把说明书交出去 |
| 3 | `tool_calls` 有值 | **模型** | 它下单，**它自己决定** |
| 4 | `json.loads(call.function.arguments)` | 你 | 模型给的是**字符串** |
| 5 | `get_month_total(**fn_args)` | **你** | **模型不会算，是你算的** |
| 6 | 两条 `append` | 你 | **必须成对** |
| 7 | 第二次 `create(...)` | 你 → 模型 | 它看到结果，说人话 |
| 8 | `tool_calls = None` | **模型** | "干完了"（04 课靠它停）|

---

## 自测

1. 为什么同一个 `get_month_total` 要写两遍？两遍分别给谁看？
2. `call.function.name` 不用 `json.loads`，为什么 `arguments` 要？
3. `get_month_total(**fn_args)` 这一行的 `**` 是什么意思？这一步为什么是"你"在做？
4. `"id"` 和 `"tool_call_id"` 为什么要用编号配对，而不是用函数名？
5. 注释掉 `"role": "tool"` 那条 append 后，API 报什么错？为什么它要报错？
6. 工具执行**失败**时，还要不要 append tool 消息？

---

## 自测参考答案

> ⚠️ 先自己答一遍再往下看。

**1. 为什么写两遍？**
第一遍（`def get_month_total`）给 **Python 执行**用；第二遍（`TOOLS`）给**模型看**用。
模型看不见你的代码，**只能通过 `TOOLS` 里的 `description` 理解这个工具是干什么的**。

**2. 为什么一个要 loads 一个不要？**
`name` 拿到的是 `'get_month_total'` —— 本来就是**一个名字**，不用解析。
`arguments` 拿到的是 `'{"month": 3}'` —— 它是**结构化的对象存在字符串里**，必须 `json.loads` 才能当字典用。

**3. `**` 是什么意思？为什么是"你"在做？**
`**` 把字典拆成参数：`get_month_total(**{'month': 3})` = `get_month_total(month=3)`。
因为**模型不会读 CSV、不会算加法** —— 它只会"说"。**它是大脑，你是手。**

**4. 为什么用编号配对不用函数名？**
因为模型一次可能调**好几个同名函数**（同时查 3 月和 4 月，都是 `get_month_total`），**光看名字分不清哪个结果配哪个请求**。

**5. 报什么错？为什么？**
`openai.BadRequestError: 400 — An assistant message with 'tool_calls' must be followed by tool messages responding to each 'tool_call_id'. (insufficient tool messages following tool_calls message)`
因为 `messages` 变成了一段**不可能真实发生过的对话**（"我请求了工具，然后没有下文"）。服务端校验不通过，**根本不会把这份历史喂给模型** —— 否则模型可能死循环重试或直接幻觉编造结果。

**6. 失败时还要不要 append？**
**必须 append。** 内容是错误信息。
因为**请求单和回复必须成对** —— 少一条就 400。而且带上完整错误信息，模型才有可能自己修（05 课）。

---

## 下节课（04）预告

★ **手写 ReAct 循环 —— 整个阶梯最核心的一课，项目 `backend/agent.py` 的心脏。**

03 只走了一轮，而且"走两轮"是**你写死的**。04 要把"要不要继续"这个决定**交还给模型**。
