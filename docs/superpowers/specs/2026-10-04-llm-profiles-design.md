# 模型 API 配置与切换设计文档

> 日期：2026-10-04
> 状态：设计已确认，待实施计划
> 范围：本机个人用户；多个模型配置；随时切换

---

## 1. 目标与边界

项目当前通过 OpenAI Python SDK 的 Chat Completions 接口调用 DeepSeek：

```text
LLM() → DEEPSEEK_* 环境变量 → OpenAI(base_url=...) → chat.completions.create(...)
```

用户需要在前端配置多个第三方模型，并能够在它们之间切换。目标是让兼容 OpenAI Chat Completions 的服务可以通过配置接入，同时保留现有 `.env` 启动方式。

成功标准：

1. 用户可以创建、编辑、测试、启用、删除多个模型配置。
2. API Key 不进入浏览器 `localStorage`、SQLite、SSE 事件、聊天消息、日志或错误响应。
3. 启用模型后，新发起的分析使用该模型；已经开始的分析继续使用开始时的模型，不被中途切换影响。
4. 前端明确区分“连接成功”和“支持本项目所需的工具调用”。
5. 未配置任何模型时，现有 `.env` 中的 DeepSeek 配置继续可用。
6. 模型服务不兼容工具调用时，在连接测试阶段给出可理解的提示，而不是让用户等到分析中途才发现。

明确不做：

- 不做账号、登录、多租户或云端同步。
- 不做每个聊天会话单独绑定模型；模型选择是本机个人用户级别的当前配置。
- 不做厂商专用 SDK 适配器；首版只支持 OpenAI Chat Completions 兼容协议。
- 不把 API Key 加密后放进项目数据库作为首选方案。

---

## 2. 兼容性模型

第三方服务不是只要有一个 `base_url` 就一定能用。当前 Agent 依赖以下协议能力：

| 能力 | 用途 | 首版要求 |
|---|---|---|
| `POST /chat/completions` | 普通对话与 ReAct 循环 | 必须 |
| `model` / `messages` | 指定模型与上下文 | 必须 |
| `tools` | 把 `inspect_data`、`run_python` 暴露给模型 | 必须 |
| `tool_calls` | 模型请求执行分析工具 | 必须 |
| OpenAI 风格鉴权 | `Authorization: Bearer <key>` | 默认要求 |

典型可配置服务包括 DeepSeek、OpenAI、OpenRouter、通义千问兼容入口以及其他明确声明兼容该协议的网关。只支持厂商自有 SDK、Responses API、特殊签名鉴权或纯文本接口的服务，首版不会被误报为完整兼容。

“提供商”只是预设名称和默认 URL，不是兼容性保证。最终状态由测试接口返回的能力结果决定。

---

## 3. 配置数据与密钥边界

### 3.1 SQLite 中保存的元数据

新增 `llm_profile` 表：

```text
id                  TEXT PRIMARY KEY
name                TEXT NOT NULL
provider            TEXT NOT NULL
base_url            TEXT NOT NULL
model               TEXT NOT NULL
credential_ref      TEXT NULL
source              TEXT NOT NULL       # user | env
is_active           INTEGER NOT NULL DEFAULT 0
last_test_status    TEXT NULL           # unknown | text_ok | tools_ok | failed
last_test_message   TEXT NULL
created_at          TEXT NOT NULL
updated_at          TEXT NOT NULL
```

数据库只保存 `credential_ref`，不保存 `api_key`。`credential_ref` 为应用生成的稳定引用，例如 `llm-profile:<profile_id>`。

### 3.2 系统凭据管理器

API Key 使用 Python `keyring` 写入操作系统凭据存储：

```text
service = NurKoGDAgent1
username = llm-profile:<profile_id>
password = <API Key>
```

Windows 使用 Windows Credential Manager；其他系统由 `keyring` 选择对应的系统后端。若系统凭据后端不可用，保存操作失败并返回说明，不降级为明文写入数据库。

从 API 返回的配置只包含：

```json
{
  "id": "...",
  "name": "DeepSeek 主模型",
  "provider": "deepseek",
  "base_url": "https://api.deepseek.com",
  "model": "deepseek-chat",
  "has_api_key": true,
  "source": "user",
  "is_active": true,
  "last_test_status": "tools_ok"
}
```

绝不返回 `api_key`、`credential_ref` 的可用凭据值或完整请求头。

### 3.3 `.env` 兼容配置

保留：

```env
DEEPSEEK_API_KEY=...
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-chat
```

当用户还没有保存任何个人配置时，接口提供一个只读的“环境变量默认配置”视图；后台仍可直接使用现有 `LLM()` 默认逻辑。用户创建并启用个人配置后，新的分析优先使用该配置。环境变量默认配置不可编辑、不可删除，避免升级后原有启动方式失效。

---

## 4. 后端接口设计

统一前缀：`/api/llm-profiles`。

### 4.1 列表

```text
GET /api/llm-profiles
```

返回配置列表和当前启用配置：

```json
{
  "profiles": [],
  "active_profile_id": "env-default"
}
```

列表不返回密钥。返回 `has_api_key`，让前端知道是否需要补填密钥。

### 4.2 创建

```text
POST /api/llm-profiles
```

请求：

```json
{
  "name": "OpenAI 小模型",
  "provider": "openai",
  "base_url": "https://api.openai.com/v1",
  "model": "gpt-4o-mini",
  "api_key": "sk-..."
}
```

服务端校验名称、URL、模型名；API Key 写入系统凭据管理器后只返回配置元数据。

### 4.3 修改

```text
PATCH /api/llm-profiles/{id}
```

`api_key` 缺省表示保留旧密钥；显式 `clear_api_key: true` 才清除密钥。修改 URL 或模型名后，`last_test_status` 重置为 `unknown`。

### 4.4 启用与删除

```text
POST   /api/llm-profiles/{id}/activate
DELETE /api/llm-profiles/{id}
```

启用操作在事务内保证最多一个 `is_active=1`。删除用户配置时同步删除系统凭据；若删除当前配置，自动回退到环境变量默认配置或另一个可用配置。环境变量默认配置不可删除。

### 4.5 测试连接

```text
POST /api/llm-profiles/{id}/test
```

测试使用该配置当前保存的密钥，不改变启用状态。分两层返回：

```json
{
  "ok": true,
  "text_compatible": true,
  "tools_compatible": true,
  "status": "tools_ok",
  "message": "连接成功，支持工具调用"
}
```

测试流程：

1. 发送一个最小文本请求，确认鉴权、URL、模型名有效。
2. 发送一个强制调用探针函数的工具请求，确认响应中能解析 OpenAI 风格 `tool_calls`。
3. 只保存测试状态和脱敏错误摘要，不保存响应中的密钥或完整请求内容。

若文本请求成功但工具探针失败，返回 `text_ok`，前端明确提示“可对话但不能用于完整数据分析”。

### 4.6 分析时的模型快照

`POST /api/sessions/{sid}/ask` 不把 API Key 暴露给前端。服务端在接收请求时读取当前启用配置，生成不可变的 `LLMProfileSnapshot`：

```text
profile_id / provider / base_url / model / credential_ref
```

后台线程只使用这个快照构造 `LLM`。用户之后切换配置，不会改变已经启动的线程。

---

## 5. 模型工厂与调用层

`backend/llm.py` 保留通用 `LLM` 接口，新增显式配置入口：

```python
LLM(
    model=profile.model,
    api_key=secret_store.get(profile.credential_ref),
    base_url=profile.base_url,
)
```

`LLM()` 无参数时继续读取 `.env`，保证 CLI、旧脚本和现有测试兼容。推荐增加一个薄的 `backend/llm_profiles.py`，负责：

- 配置数据模型与预设；
- 配置 CRUD 和凭据读写；
- 从配置快照构造 `LLM`；
- 不把存储和 HTTP 逻辑塞回 Agent 内核。

Agent 内核签名不改变：

```python
run_analysis(question, llm, ctx)
```

这样模型配置属于服务层依赖注入，不会污染内核和溯源逻辑。

---

## 6. 前端交互设计

现有左下角齿轮面板保留，在“外观”下方增加“模型连接”区域。模型配置是个人设置，不放进每个会话的聊天内容中。

### 6.1 配置列表

列表项显示：

- 配置名称；
- 提供商和模型名；
- 当前使用标记；
- 连接状态（未测试、可对话、支持工具、失败）；
- 测试、启用、编辑、删除操作。

列表不显示 API Key，只显示“已配置”或“未配置”。

### 6.2 编辑表单

表单字段：

- 配置名称；
- 提供商预设：DeepSeek、OpenAI、OpenRouter、通义千问兼容接口、自定义；
- API Base URL；
- 模型名称；
- API Key（密码输入框）；
- 保存；
- 保存并测试。

选择预设只填充默认 URL，用户仍可修改。保存按钮在异步请求期间禁用并显示状态；字段错误显示在字段附近。删除使用确认操作，避免误删当前配置。

API Key 只存在表单 React 状态和服务端请求体中，不写入 `localStorage`。关闭面板或保存后清空表单中的密钥字段。

### 6.3 响应式与可访问性

- 复用现有语义颜色 token、间距、圆角和 `lucide-react` 图标；不新增硬编码颜色。
- 面板继续支持 `Esc` 关闭、点击外部关闭和焦点回收。
- 所有图标按钮带 `aria-label`；表单字段使用显式 `<label>`。
- 测试连接、保存、删除等操作必须有禁用和错误状态，不依赖 hover 才能理解。
- 配置较多时列表可滚动，不能撑出视口或遮挡聊天输入框。

---

## 7. 错误处理与安全

| 场景 | 后端行为 | 前端提示 |
|---|---|---|
| API Key 缺失 | 拒绝测试/启用分析 | “请先填写 API Key” |
| URL 不合法 | 400 | “请输入完整的 API Base URL” |
| 鉴权失败 | 不重试，记录脱敏摘要 | “API Key 无效或已过期” |
| 模型不存在 | 不重试，记录脱敏摘要 | “模型名称不可用” |
| 文本成功、工具失败 | 状态 `text_ok` | “可对话，但不支持完整数据分析” |
| 凭据管理器不可用 | 不落盘，返回 503 | “系统凭据存储不可用，未保存密钥” |
| 当前配置被删除 | 自动回退 | 顶部状态切换为回退配置 |

禁止：

- 在异常文本中包含 `Authorization` 请求头；
- 把 OpenAI SDK 异常对象完整返回给浏览器；
- 把 API Key 写入事件、消息、分析代码、模型提示词或数据库；
- 为了兼容第三方而放宽数据沙箱导入白名单。

---

## 8. 测试计划

### 后端

- 配置元数据 CRUD 与环境默认配置回退；
- API Key 只进入凭据存储，列表、事件、消息和异常响应均无密钥；
- 只能有一个 active profile；
- 删除当前配置后正确回退；
- `LLM()` 无参数仍读取 `.env`；显式配置正确传给 OpenAI 客户端；
- 文本连接测试成功；
- 工具调用测试成功、文本成功但工具失败、鉴权失败和模型不存在；
- 分析启动后切换配置，当前线程仍使用原始快照。

### 前端

- 列表加载、创建、编辑、启用和删除；
- API Key 不写入 `localStorage`；
- 保存并测试的加载、成功、失败状态；
- `text_ok` 与 `tools_ok` 显示不同提示；
- 默认配置不可编辑、不可删除；
- 配置列表较长时面板仍可滚动；
- TypeScript 构建、现有外观和事件流测试全部通过。

---

## 9. 实施顺序

1. 先写配置模型、凭据存储和 Store 迁移测试；
2. 实现配置 CRUD、启用、删除回退和连接测试 API；
3. 把 `LLMProfileSnapshot` 接到服务层的 `_run_agent`，保持 Agent 内核不变；
4. 增加前端 API 类型与模型设置组件；
5. 接入现有 `SettingsPanel`，补异步和可访问性状态；
6. 完成后端、前端测试与构建，更新 `docs/开发进度.md`。

实施完成后，用户仍可通过 `.env` 启动项目，也可以在前端创建多个个人模型配置并随时切换。
