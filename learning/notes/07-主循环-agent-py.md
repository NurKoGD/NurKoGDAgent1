# 07 · 主循环 `backend/agent.py` ★ 项目心脏 —— 复习笔记

> 对应文件：`backend/agent.py`（计划里的 **T6**）
> 日期：2026-09-26
> 前置：[[04-agent-loop]]、[[06-工具层-tools-py]]

---

## 一句话总结

> **T6 不是新东西。它是 [[04-agent-loop]] 那 30 行，加上"事件流"。**
>
> ```
> 04 课：print(f"🔧 调用 {name}")          ← 直接喊出来
> T6  ：yield ToolCallEvent(tool=name)     ← 把话写进日志，谁想看谁读
> ```
>
> **循环本身一行都没变。** 变的是"输出方式"。

> 💡 当时你说"没用上下文直接写一个莫名其妙的 py 文件，有点无从下手"——
> 症结就在这：你把它当成一个新文件在写。其实它是你**已经写过**的东西，
> 换了个出口而已。**以后再遇到"看不懂的新文件"，先找它和已知东西的对应关系。**

---

## ★ 逐行对照：04 课 → agent.py

**这张表是这一课的全部价值。** 左边你写过，右边只是它的正式版。

| 04 课 | agent.py | 变了什么 |
|---|---|---|
| `messages = [system, user]` | 215-218 行，一样 | ➖ 没变 |
| `for step in range(1, MAX_STEPS+1)` | 220 行 `for _ in range(ctx.max_steps)` | ➖ 没变 |
| `if not msg.tool_calls: print(...); break` | 229-244 行 `if not reply.tool_calls:` → `yield AnswerEvent` + `return` | 🔄 `break` → `return` |
| `if msg.content: print(f"💭 ...")` | 246-261 行 `if reply.content: yield ThinkEvent` | 🔄 print → yield |
| `messages.append({...assistant...})` | 269 行 `messages.append(to_assistant_message(reply))` | 🔄 抽成函数了 |
| `for tc in msg.tool_calls:` | 272 行 `for call in reply.tool_calls:` | ➖ 没变 |
| `fn = REGISTRY.get(name)` | 314 行 `tool = TOOLS.get(call.name)` | ➖ 没变 |
| `if fn is None: result = "错误：..."` | 316-321 行 `Observation(ok=False, ...)` | 🔄 字符串 → 对象 |
| `result = str(fn(**args))` | 324 行 `tool.run(call.args, ctx.tool_ctx)` | 🔄 多包了一层 ctx |
| `messages.append({...tool...})` | 371 行 `to_tool_message(call.id, result_text)` | 🔄 抽成函数了 |
| `else: print("🛑 达到上限")` | 380-412 行（现在会先逼一个结论） `yield StoppedEvent(reason="max_steps")` | 🔄 print → yield |

**右边多出来的只有三样**：事件流（yield）、沙箱（在工具层里）、Pydantic 校验（在 events.py 里）。

---

## 代码地图

| 行号 | 干什么 | 重要度 |
|---|---|---|
| 51-71 | `SYSTEM_PROMPT_TEMPLATE` —— 产品的"灵魂" | ★★★ |
| 53-57 | **语言要求放在最前面**（踩过坑，见下）| ★★★ |
| 82-86 | `FORCE_ANSWER_PROMPT` —— 步数跑满时的收尾指令 | ★★★ |
| **98-128** | **`RunContext` —— 一次运行的共享状态** | ★★★ |
| 109 | `seq: int = 0` —— 序号 | ★★★ |
| 120 | `should_stop` —— 为什么是函数不是布尔值 | ★★★ |
| 122-128 | `next_seq()` / `stop_requested()` | ★★ |
| 131-137 | `_make_event()` —— 统一的事件工厂 | ★★ |
| 140-165 | `_answer_event()` —— 给结论（含数字核验）| ★★ |
| 176-181 | `build_system_prompt(df)` —— 把数据的"长相"拼进提示词 | ★★ |
| **192-412** | **`run_analysis()` —— 主循环本体** | ★★★ |
| 205 | 第一个事件：`QuestionEvent` | ★★ |
| 213 | `corpus` —— 数字核验的语料库 | ★★ |
| 220 | `for _ in range(ctx.max_steps)` | ★★★ |
| 222-224 | 循环开头检查"用户点停止了吗" | ★★ |
| **229-244** | **空白 ①：模型算完了吗** | ★★★ |
| **246-261** | **空白 ②：模型有话说** | ★★★ |
| **282-333** | **空白 ③：执行工具** | ★★★ |
| **371** | **空白 ④：成对追加的第二条** | ★★★ |
| **380-412** | **步数跑满：逼它用已有信息作答**（保险丝）| ★★★ |

---

## 四个空白，逐个说

### 空白 ①：模型算完了吗（agent.py:229-244）

```python
if not reply.tool_calls:
    answer = reply.content or ""          # ← content 可能是 None
    check = audit_detailed(answer, corpus)
    yield _make_event(AnswerEvent, ctx, text=answer, ...)
    return
```

两个要点：

**a) `reply.content or ""` 的兜底不能省。**
模型决定不再调工具时，`content` **理论上**是结论。但实际跑下来，
它有时候会返回 `None`（模型觉得"没什么好说的"）。
不兜底的话，`AnswerEvent(text=None)` 会直接让 Pydantic 校验失败、报错。

**b) 这里是 `return` 不是 `break`。**
04 课用 `break` 跳出循环，后面接着 print。
这里要**结束整个函数**，所以用 `return`。

> 对照测试：`test_immediate_answer_needs_no_tool`、`test_tool_call_cycle_then_answer`

---

### 空白 ②：模型有话说（agent.py:246-261）

```python
if reply.content:
    yield _make_event(ThinkEvent, ctx, text=reply.content)
```

和 04 课那句 `if msg.content: print(...)` **判断条件一模一样**。

**为什么 `if` 不能省？**
模型经常"只调工具、不说话"，这时 `content` 是空字符串或 `None`。
不判断就 `yield`，前端会显示**一行空白的思考**，很难看。

> 这个细节在测试里能看到：`test_tool_call_cycle_then_answer` 里第 1 条
> `content` 是 `None`，所以那个测试的期望事件序列里**没有 think**。

---

### 空白 ③：执行工具（agent.py:282-333）

04 课你写的是：

```python
fn = REGISTRY.get(name)
if fn is None:
    result = f"错误：不存在名为 {name} 的工具"
else:
    result = str(fn(**args))
```

**结构完全一样**，只有两处不同：

```python
tool = TOOLS.get(call.name)

if tool is None:
    obs = Observation(ok=False, result=f"错误：不存在名为 '{call.name}' 的工具")
else:
    try:
        obs = tool.run(call.args, ctx.tool_ctx)
    except Exception as exc:
        obs = Observation(ok=False, result=f"工具执行时发生未预期的异常：{exc!r}")
```

**不同点 ①：返回 `Observation` 对象，不是字符串。**

为什么要包一层？因为要带一个 `ok` 字段：

```
result = "错误：..."          → 前端不知道这是错误还是正常输出，只能当普通文字显示
Observation(ok=False, ...)   → 前端标红、模型知道要改
```

**不同点 ②：多了 `try/except`。**

04 课没写，因为那是学习脚本，崩了就崩了。
这里是生产代码 —— 工具层**承诺**永不抛异常，但万一漏了一个呢？
**一个没兜住的异常 = 整次分析崩掉 = 用户看到报错而不是答案。**
所以这里必须有最后一道防线。

> ⚠️ 注意这个写法：**异常被吃掉，转成了 `ok=False` 的观察结果。**
> 这不是"隐藏错误"，恰恰相反 —— 它让模型**看得到**这个错误并尝试修正。
>
> 对照测试：`test_unknown_tool_returns_error_observation_not_crash`、
> `test_self_correction_after_error`

---

### 空白 ④：成对追加（agent.py:371）

```python
messages.append(to_tool_message(call.id, result_text))
```

**这是新手最容易踩的坑。** 详见下面「核心概念 1」。

---

## 核心概念 1：★ 消息必须**成对**追加

一次工具调用，在 `messages` 里要占**两条**：

```
① assistant 消息 —— "我要调这 3 个工具"（带 tool_calls 字段）
② tool 消息 × N  —— 每个工具一条回执
```

**少一条会怎样？**

```
API 报错：An invalid role 'tool' was provided ...
或者：An assistant message with 'tool_calls' must be followed by tool messages
```

**整次请求被拒。** 不是"结果不对"，是**根本发不出去**。

**这个坑你在 04 课亲手踩过** —— README 里让你把 `"role": "tool"` 那条 `append`
注释掉再跑一次，看到的就是这个错。

### 类比：快递单和回执

- `assistant` 消息 = 你一次下了 3 张快递单
- `tool` 消息 = 每张单子的回执，**必须写清单号**（`tool_call_id`）

少一张回执，快递公司整包拒收 —— 不是"只丢那一件"，是**全退**。

⚠️ **配对靠的是 `call.id`，不是 `call.name`。**
模型一次可能请求调 3 个 `run_python`，名字全一样，**只有 id 能区分**。

> 对照测试：`test_assistant_and_tool_messages_are_paired`
> （它断言 `roles == ["system", "user", "assistant", "tool"]`）

---

## 核心概念 2：报错是**事件**，不是**异常**

这是整个设计的核心判断，值得单独记：

| | 谁的问题 | 谁能修 | 怎么表现 |
|---|---|---|---|
| `ObservationEvent(ok=False)` | 模型写的代码 | **模型自己能修** | 标红，进上下文，它下一步就改 |
| `ErrorEvent` | 我们的系统 | 模型修不了 | API 挂了、解析崩了 |

**报错是一种正常的事件流。** 把这两类混在一起，就会写出
"模型代码写错了 → 整个 Agent 崩掉"这种很蠢的行为。

> 事件定义见 `backend/events.py`：
> `ObservationEvent` 在 125-143 行，`ErrorEvent` 在 173-186 行，
> 那里的注释就是为区分这两者写的。

---

## 核心概念 3：两根"刹车"

```python
for _ in range(ctx.max_steps):          # ← 保险丝 1：转几圈
    if ctx.stop_requested():            # ← 刹车 2：用户点了停止
        yield _make_event(StoppedEvent, ctx, reason="user")
        return
```

**保险丝 1：`max_steps`（默认 10）。**
没有它，模型可能一直调工具停不下来，**一直烧你的 API 费用**。

**刹车 2：`should_stop` —— 为什么是函数不是布尔值？**

```python
should_stop: Callable[[], bool] | None = None    # ✅ 函数
# 而不是
should_stop: bool = False                        # ❌ 布尔值
```

**布尔值在 `RunContext` 构造时就被复制了。** 之后用户在网页上点了「停止」，
外面那个变量变了，`RunContext` 里的还是 `False` —— **停止按钮不起作用**。

传**函数**进去，循环每次调用它，才能读到最新状态。

> 注意检查时机是"**每一步之间**"。如果某一步（比如一次很慢的代码执行）
> 正在跑，停止不会立刻生效，要等这一步结束。
> 这是可接受的折中 —— 真正的中断需要 kill 线程，代价大得多。
>
> 对照测试：`test_stop_request_exits_loop_early`、`test_no_should_stop_means_never_stops`

### ★ 保险丝烧断之后：别让它空手而归（2026-09-26 补）

**这个坑是真踩的。** 我测「哪三个月比较差，**为什么**」，模型一路深挖
（门店 → 支付方式 → 客单价 → 单价 → 每单件数……），10 步跑满，
**然后什么都没给** —— 13 秒、10 次工具调用、**0 个结论**。

**根因：终止判断。** ReAct 循环里"什么时候停"是**模型自己决定的**。

| 问题类型 | 例子 | 有天然终点吗 |
|---|---|---|
| 封闭式 | 「总额是多少」 | ✅ 算出来就完了 |
| 开放式 | 「**为什么**」 | ❌ 永远能再问一层"那又为什么呢" |

原来的处理是撞上限就直接 `yield StoppedEvent` 然后结束 —— 用户拿到 0 个结论。
**但它明明已经掌握了 90% 的信息。**

现在改成三步：

```python
messages.append({"role": "user", "content": FORCE_ANSWER_PROMPT})

try:
    answer = llm.chat(messages).content or ""   # ← 注意：没传 tools
except Exception:
    answer = ""

if answer:
    yield _answer_event(ctx, answer, corpus, truncated=True)
    return
yield _make_event(StoppedEvent, ctx, reason="max_steps")   # 逼不到才发
```

三处细节，每处都有理由：

| 做法 | 为什么 |
|---|---|
| 明确告诉它"步数用完了" | 模型**不知道自己还剩几步**，不说它会以为还能继续调 |
| 这次调用**不给 tools** | 给了它可能又调一次工具，等于白逼 |
| 逼到答案就**不发 StoppedEvent** | 一轮只能有**一个**终态事件，理由见下 |

**最后一句提示词是留给开放式问题的出口**：

> "如果信息不足以完整回答，就说明你已经确认了什么、还有什么没查。"

开放式问题本来就没有唯一答案。让它交一份**诚实的部分结论**，
比逼它硬凑一个完整的要好。实测模型真的会写"我确认了……但尚未下钻……"。

#### 为什么"一个终态事件"这条不变式很重要

`server.py` 和 `useAnalysis.ts` 都假设：**遇到第一个终态事件，这一轮就结束**。

```python
# server.py 的 gen()
if row["type"] in {"answer", "stopped", "error"}:
    yield "event: done\n\n"
    return          # ← 第一个就掐断
```

所以如果同时发 `answer` 和 `stopped`，**谁先到谁赢，另一个被悄悄丢掉** ——
命令行看得到、网页看不到，**同一份事件流在不同消费者那里说法不一致**。

这就破坏了"事件流解耦"的整个卖点。所以"被截断"这个信息改为由
`AnswerEvent.truncated` 字段承载（见 `backend/events.py`），
网页端才能显示「⚠️ 已达步数上限，这是部分结论」。

> **一句话记住**：**一轮运行 = 一个终态事件。**
> 需要表达两件事时，加字段，不要加事件。

> 对照测试：`test_max_steps_forces_final_answer`、
> `test_forced_final_answer_does_not_offer_tools`、
> `test_forced_final_answer_is_marked_truncated`、
> `test_forced_answer_replaces_stopped_event`


---

## 核心概念 4：`seq` —— 一个真实的 bug

```python
seq: int = 0    # 默认 0，第一次 next_seq() 给出 1
```

**踩过的坑**：`RunContext` 每次运行都新建，`seq` 从 1 重来。

后果很具体：同一个会话里**第二次提问**时，新事件的 seq 和上一轮**撞车**了。
前端按 `seq` 增量读事件，看到 seq 全是旧的，以为"没有新事件"，
**直接把上一轮的答案又显示了一遍。**

**修法**：`server.py` 创建 `RunContext` 时传 `store.max_seq(session_id)` 进去。

> 这个 bug 的教训：**序号这种东西，作用域要想清楚**——
> 是"这一次运行的第几步"，还是"这个会话的第几步"？
> 当时默认成了前者，但前端是按后者用的。
>
> 对照测试：`test_seq_continues_across_runs_in_same_session`、`test_max_seq_is_per_session`

---

## 核心概念 5：语言要求为什么放最前面

```python
【语言要求 —— 最重要，请严格遵守】
**你的全部输出都必须使用中文**，包括：
  · 最终结论
  · 调用工具之前说的那句话（用户会直接看到它，英文会显得很突兀）
```

**踩过的坑**：模型经常用英文说"Let me first check the data structure"。
这句**用户会直接看到**，很突兀。

**修法有两处细节：**

1. **位置移到提示词最前面** —— 写在最后面的要求，模型容易忽略
2. **点名具体是哪句话** —— 只说"用中文"，它会觉得"我的结论已经是中文了啊"；
   点明"调用工具之前说的那句话"，它才知道你指的是什么

> 这是**写提示词的通用经验**：要求要具体到"哪一处输出"，
> 否则模型总能找到"我符合要求"的解释。

---

## 实测：数字核验接进来之后

```
问题：哪个月卖得最好？顺便说一下它占全年的百分比

  代码执行输出：全年总额 23476.5 / 9月 2374.5 / 占比 10.11%
  模型结论：    「9 月，销售额 2374.5 元……占全年 10.11%」

  ✅ 结论中 12 个数字均可追溯到代码执行输出
```

**`corpus` 是什么？** 它是数字核验的"证据库"：

```python
corpus: list[str] = [schema]              # 第一个元素是系统提示词
...
corpus.append(obs.result or "")           # 工具执行后追加**完整**结果
```

⚠️ 注意这里追加的是 `obs.result`（**完整**），
不是下面给模型看的 `result_text`（截断到 3000 字）。

**为什么强调"完整"？**

```
用截断版 → 一个数字真算过，只是落在截断线之后
         → 核验器找不到它 → 误报成"模型编的"
         → 用户开始不信任这个提示 → 核验功能废掉
```

**一个动不动就报警的核验器，比没有核验器更糟。**

旧版数值核验已归档至 `legacy/provenance/audit.py`；当前实现详见 `backend/provenance.py` 和 `docs/答辩准备.md` §5。

---

## 自己跑一遍

```bash
# 用假模型（不花钱，2 秒出结果）
PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest backend/tests/test_agent.py -v

# 打真 API 跑一次
PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m backend.agent
```

---

## 自测题

**1. 04 课用 `break` 结束循环，这里为什么用 `return`？**

<details>
<summary>答案</summary>

`break` 只跳出循环，后面还有代码会继续执行。
这里要**结束整个生成器函数**，所以必须 `return`。
</details>

**2. 模型调了 3 个工具，`messages` 里要追加几条消息？分别是什么？**

<details>
<summary>答案</summary>

**4 条**：1 条 assistant（装着全部 3 个请求）+ 3 条 tool（每个一条回执）。
配对靠 `tool_call_id`，不是工具名。
</details>

**3. `should_stop` 为什么必须传函数，不能传布尔值？**

<details>
<summary>答案</summary>

布尔值在构造 `RunContext` 时就被复制了。之后用户点「停止」，
外面变了、里面读到的还是 `False`，**停止按钮失效**。
传函数进去，循环每次调用才能读到最新状态。
</details>

**4. 工具执行抛异常时，为什么吃掉异常转成 `ok=False`，而不是让它冒出去？**

<details>
<summary>答案</summary>

冒出去 = 循环断掉 = 模型再没机会修正 = 用户看到报错而不是答案。
转成 `ok=False` 后，模型能读到错误信息并在下一步自己改 ——
这才是「Agent 能自我纠错」的实现。
</details>

**5. 数字核验的 `corpus` 为什么要存**完整**的 `obs.result`，
而不是给模型看的那份截断版？**

<details>
<summary>答案</summary>

用截断版会把"真算过但落在截断线之后"的数字**误报**成编造。
误报会让用户不信任这个提示，核验功能就废了。
</details>

---

## 到这里，你已经写完 Agent 了

回头看这一路：

| 课 | 你得到了什么 |
|---|---|
| 01 | 会调 LLM，看得懂消息结构 |
| 02 | 结构化输出：从"一段文字"到"程序能用的 JSON" |
| 03 | `tool_calls` 从 `None` 变有值 —— **Agent 诞生的瞬间** |
| 04 | 手写 ReAct 循环 —— **Agent 的心脏** |
| 05 | 沙箱 —— 让模型写的代码能安全跑起来 |
| 06 | 工具层 —— 把 JSON 翻译成函数调用 |
| 07 | 主循环落地 —— **04 课 + 事件流 = 项目内核** |

**剩下的都是工程包装**：事件怎么推给浏览器（SSE）、数据怎么存（SQLite）、
界面怎么画（React）。**那些不是 Agent 知识。**

---

## 下一步（可选）

计划里还剩两个可选任务，都属于"锦上添花"：

- **T16 · MCP 升级** —— 把工具换成标准协议，能接别人的工具生态
- **T17 · LangGraph 重写** —— 用框架重写一遍，对照手写版的差别

以及三个想法池里的功能：
「不懂就问」（模型主动反问）、「错了就记住」（把用户纠正沉淀成规则）。
