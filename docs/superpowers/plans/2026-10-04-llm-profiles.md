# 模型 API 配置与切换实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为本机个人用户增加多个 OpenAI Chat Completions 兼容模型配置，支持安全保存、连接测试、启用切换，并让新分析使用当前配置而运行中的分析保持原模型快照。

**Architecture:** 在服务层新增模型配置模块和凭据存储适配器。SQLite 保存配置元数据，操作系统凭据管理器保存 API Key；`LLM` 继续提供通用 Chat Completions 客户端，`server._run_agent` 在分析开始时读取当前配置并注入一个不可变快照，Agent 内核签名不变。前端在现有设置面板中增加模型配置区域，通过 REST API 管理配置，不把密钥写入浏览器存储。

**Tech Stack:** Python 3 · FastAPI · SQLite · `keyring` · OpenAI Python SDK · Pydantic · React · TypeScript · Tailwind semantic tokens · Node `--test` · pytest

---

## 文件边界

| 文件 | 责任 |
|---|---|
| `backend/llm_profiles.py` | 配置数据模型、提供商预设、凭据存储适配器、环境默认配置、模型快照和客户端工厂 |
| `backend/llm.py` | 保留现有无参数 `.env` 行为，增加显式配置客户端构造和可注入客户端测试 seam |
| `backend/store.py` | `llm_profile` 表、迁移、配置元数据 CRUD、active 原子切换 |
| `backend/server.py` | 模型配置 REST API、连接测试、分析启动时捕获配置快照 |
| `backend/tests/test_llm_profiles.py` | 配置模型、预设、凭据隔离、快照和连接探针测试 |
| `backend/tests/test_store.py` | SQLite 配置表、迁移、active 和删除回退测试 |
| `backend/tests/test_server.py` | REST API、密钥不泄露、运行快照测试 |
| `backend/requirements.txt` / `backend/requirements.lock.txt` | 增加 `keyring` 运行依赖并锁定版本 |
| `frontend/src/lib/api.ts` | 模型配置 API 类型与请求函数 |
| `frontend/src/lib/llmProfiles.ts` | 前端纯函数：预设、表单校验、状态文案和脱敏展示 |
| `frontend/src/lib/llmProfiles.test.mjs` | 前端模型配置纯逻辑测试 |
| `frontend/src/components/ModelProfilesPanel.tsx` | 配置列表、编辑表单、测试/启用/删除交互 |
| `frontend/src/components/SettingsPanel.tsx` | 挂载模型配置区域并保持现有外观设置 |
| `docs/开发进度.md` / `.env.example` / `README.md` | 记录配置方式、兼容边界和验证结果 |

---

### Task 1: 建立模型配置领域对象与凭据边界

**Files:**
- Create: `backend/llm_profiles.py`
- Modify: `backend/requirements.txt`
- Modify: `backend/requirements.lock.txt`
- Test: `backend/tests/test_llm_profiles.py`

- [ ] **Step 1: 写配置领域的失败测试**

在 `backend/tests/test_llm_profiles.py` 中先测试以下公开行为：

```python
def test_profile_validates_openai_compatible_fields():
    profile = LLMProfile.new(
        name="OpenAI 小模型",
        provider="openai",
        base_url="https://api.openai.com/v1",
        model="gpt-4o-mini",
    )
    assert profile.provider == "openai"
    assert profile.base_url == "https://api.openai.com/v1"
    assert profile.is_env_default is False


def test_provider_presets_fill_only_default_url_and_model():
    preset = provider_preset("deepseek")
    assert preset.base_url == "https://api.deepseek.com"
    assert preset.model == "deepseek-chat"
    assert provider_preset("custom").base_url == ""


def test_secret_store_never_returns_secret_in_profile_metadata(tmp_path):
    secrets = MemorySecretStore()
    profile = LLMProfile.new(
        name="测试", provider="custom", base_url="https://example.test/v1", model="m"
    )
    secrets.put(profile.credential_ref, "secret-key")
    public = profile.public_dict(has_api_key=secrets.has(profile.credential_ref))
    assert public["has_api_key"] is True
    assert "api_key" not in public
    assert "secret-key" not in str(public)


def test_snapshot_copies_connection_fields_without_exposing_key():
    profile = LLMProfile.new(
        name="测试", provider="custom", base_url="https://example.test/v1", model="m"
    )
    snapshot = profile.snapshot()
    assert snapshot.profile_id == profile.id
    assert snapshot.base_url == profile.base_url
    assert not hasattr(snapshot, "api_key")
```

- [ ] **Step 2: 运行失败测试确认缺少实现**

运行：`pytest backend/tests/test_llm_profiles.py -q`

预期：FAIL，提示 `backend.llm_profiles` 或 `LLMProfile` 尚未定义。

- [ ] **Step 3: 增加最小领域实现**

实现以下边界：

- `LLMProfile` 为 dataclass，字段包含 `id`、`name`、`provider`、`base_url`、`model`、`credential_ref`、`source`、`is_active`、`last_test_status`、`last_test_message`、时间字段。
- `LLMProfile.new()` 生成 UUID，并把凭据引用设为 `llm-profile:<id>`。
- `LLMProfile.public_dict()` 只返回前端需要的元数据和 `has_api_key`，不返回密钥和 `credential_ref`。
- `LLMProfileSnapshot` 只包含运行时需要的 profile id、provider、base URL、model、credential ref；密钥由服务层在构造客户端时单独读取。
- `provider_preset()` 支持 `deepseek`、`openai`、`openrouter`、`qwen`、`custom`，未知 provider 返回 `ValueError`。
- 定义 `SecretStore` Protocol、`KeyringSecretStore` 和测试用 `MemorySecretStore`。生产实现调用 `keyring.get_password/set_password/delete_password`；不可用时抛出明确的 `SecretStoreUnavailable`，不回退明文。
- URL 必须是 `http` 或 `https` 且有主机；名称、模型名非空并限制长度。

将 `keyring>=25.6` 写入 `requirements.txt`，在锁文件中记录当前环境安装版本。

- [ ] **Step 4: 运行配置领域测试**

运行：`pytest backend/tests/test_llm_profiles.py -q`

预期：所有配置、预设、凭据隔离和快照测试 PASS。

- [ ] **Step 5: 提交独立变更**

```powershell
git add backend/llm_profiles.py backend/tests/test_llm_profiles.py backend/requirements.txt backend/requirements.lock.txt
git commit -m "feat: add llm profile domain and secret storage"
```

### Task 2: 扩展 LLM 客户端与兼容性探针

**Files:**
- Modify: `backend/llm.py`
- Modify: `backend/llm_profiles.py`
- Test: `backend/tests/test_llm.py`
- Test: `backend/tests/test_llm_profiles.py`

- [ ] **Step 1: 写显式配置和探针的失败测试**

扩展 Fake OpenAI client 测试，验证：

```python
def test_llm_explicit_config_passes_model_key_and_base_url(monkeypatch):
    fake = RecordingOpenAI()
    monkeypatch.setattr("backend.llm.OpenAI", lambda **kwargs: fake)
    client = LLM(model="m", api_key="k", base_url="https://example.test/v1")
    client.chat([{"role": "user", "content": "hi"}])
    assert fake.init_kwargs == {
        "api_key": "k",
        "base_url": "https://example.test/v1",
    }
    assert fake.last_request["model"] == "m"


def test_probe_reports_text_only_when_tool_calls_are_missing():
    result = probe_profile(fake_client=text_reply_client())
    assert result.status == "text_ok"
    assert result.text_compatible is True
    assert result.tools_compatible is False


def test_probe_reports_tools_ok_for_openai_style_tool_call():
    result = probe_profile(fake_client=tool_call_reply_client())
    assert result.status == "tools_ok"
    assert result.tools_compatible is True
```

- [ ] **Step 2: 运行测试确认失败**

运行：`pytest backend/tests/test_llm.py backend/tests/test_llm_profiles.py -q`

预期：显式客户端参数和 `probe_profile` 测试 FAIL，而原有 `FakeLLM` 测试保持 PASS。

- [ ] **Step 3: 实现显式客户端构造和连接探针**

调整 `LLM`：

- 保留 `LLM(model=None, api_key=None, base_url=None)` 的调用签名和 `.env` 默认值。
- 将 OpenAI 客户端导入改为模块级可 monkeypatch 的名称，或提供 `client_factory` 仅用于测试；不要改变生产请求格式。
- 新增 `LLM.from_snapshot(snapshot, secret_store)`，读取密钥后构造客户端；没有密钥抛出 `MissingAPIKey`。
- `probe_profile()` 先发一个最小文本请求，再发带一个简单工具 schema 的请求；只判断响应是否包含可解析的 `tool_calls`，不执行工具。
- 将 SDK 鉴权、网络、模型不存在异常转换为不含请求头和密钥的 `ProbeResult(status="failed", message="连接失败，请检查地址、模型名或 API Key")`。

- [ ] **Step 4: 运行客户端与探针测试**

运行：`pytest backend/tests/test_llm.py backend/tests/test_llm_profiles.py -q`

预期：所有测试 PASS，原有无参数 `.env` 行为不变。

- [ ] **Step 5: 提交独立变更**

```powershell
git add backend/llm.py backend/llm_profiles.py backend/tests/test_llm.py backend/tests/test_llm_profiles.py
git commit -m "feat: support explicit llm profiles and compatibility probes"
```

### Task 3: 增加 SQLite 配置表与元数据 CRUD

**Files:**
- Modify: `backend/store.py`
- Test: `backend/tests/test_store.py`

- [ ] **Step 1: 写数据库失败测试**

新增测试覆盖：

```python
def test_profile_crud_does_not_store_api_key(store):
    profile_id = store.create_llm_profile(
        name="测试", provider="custom", base_url="https://example.test/v1", model="m"
    )
    profile = store.get_llm_profile(profile_id)
    assert profile["name"] == "测试"
    assert "api_key" not in profile
    columns = {row["name"] for row in store.conn.execute("PRAGMA table_info(llm_profile)")}
    assert "api_key" not in columns


def test_activate_llm_profile_leaves_only_one_active(store):
    first = store.create_llm_profile(
        name="第一个", provider="custom", base_url="https://one.test/v1", model="m1"
    )
    second = store.create_llm_profile(
        name="第二个", provider="custom", base_url="https://two.test/v1", model="m2"
    )
    store.activate_llm_profile(second)
    assert store.get_active_llm_profile()["id"] == second
    assert store.get_llm_profile(first)["is_active"] == 0


def test_delete_active_profile_returns_fallback_candidate(store):
    first = store.create_llm_profile(
        name="第一个", provider="custom", base_url="https://one.test/v1", model="m1"
    )
    second = store.create_llm_profile(
        name="第二个", provider="custom", base_url="https://two.test/v1", model="m2"
    )
    store.activate_llm_profile(first)
    store.delete_llm_profile(first)
    assert store.get_active_llm_profile()["id"] == second
```

以上两个测试使用完整的 `name/provider/base_url/model` 参数，不使用真实密钥。

- [ ] **Step 2: 运行失败测试**

运行：`pytest backend/tests/test_store.py -q`

预期：FAIL，提示配置表或 Store 方法不存在。

- [ ] **Step 3: 实现表结构、迁移和 CRUD**

- 在 `SCHEMA` 增加 `llm_profile` 表，不增加 `api_key` 列。
- `Store.__init__` 对已有数据库使用 `PRAGMA table_info` 做幂等迁移，补齐新列但不破坏已有溯源表。
- 增加 `create_llm_profile`, `list_llm_profiles`, `get_llm_profile`, `update_llm_profile`, `activate_llm_profile`, `get_active_llm_profile`, `delete_llm_profile`。
- 激活时在同一把锁和事务中把全部用户配置设为非 active，再启用目标配置。
- 删除当前配置后按创建时间选择另一个用户配置；没有用户配置时返回 `None`，由服务层回退环境默认配置。
- `last_test_status`、`last_test_message` 更新只保存脱敏消息。

- [ ] **Step 4: 运行 Store 测试**

运行：`pytest backend/tests/test_store.py -q`

预期：已有 Store/溯源测试和新增配置测试全部 PASS。

- [ ] **Step 5: 提交数据库变更**

```powershell
git add backend/store.py backend/tests/test_store.py
git commit -m "feat: persist llm profile metadata"
```

### Task 4: 增加模型配置 REST API 与分析快照

**Files:**
- Modify: `backend/server.py`
- Modify: `backend/llm_profiles.py`
- Modify: `backend/tests/test_server.py`

- [ ] **Step 1: 写 REST API 失败测试**

测试以下行为：

```python
def test_list_llm_profiles_hides_api_key(client):
    response = client.get("/api/llm-profiles")
    assert response.status_code == 200
    assert "api_key" not in response.text


def test_create_and_activate_profile(client):
    created = client.post("/api/llm-profiles", json={
        "name": "测试模型", "provider": "custom",
        "base_url": "https://example.test/v1", "model": "m", "api_key": "secret",
    })
    assert created.status_code == 200
    profile_id = created.json()["id"]
    assert "secret" not in created.text
    activated = client.post(f"/api/llm-profiles/{profile_id}/activate")
    assert activated.status_code == 200
    assert activated.json()["is_active"] is True


def test_profile_test_returns_tools_status_without_leaking_sdk_error(client, monkeypatch):
    monkeypatch.setattr(server, "probe_profile", lambda *args, **kwargs: ProbeResult.text_only())
    response = client.post("/api/llm-profiles/profile-id/test")
    assert response.json()["status"] == "text_ok"
    assert "Authorization" not in response.text
```

为测试 fixture 注入临时 DB、临时 `MemorySecretStore` 和探针替身；禁止访问真实厂商网络。

- [ ] **Step 2: 运行失败测试**

运行：`pytest backend/tests/test_server.py -q`

预期：新增端点返回 404 或未实现错误，而现有接口测试保持原状。

- [ ] **Step 3: 实现请求模型、端点和环境默认配置**

- 增加 `LLMProfileIn`、`LLMProfilePatch`，严格校验名称、URL、模型和 provider；`api_key` 只写入 `SecretStore`。
- `GET /api/llm-profiles` 返回用户配置和一个不可编辑的 env-default 元数据项；永远不返回密钥。
- 实现创建、更新、activate、delete、test 五个端点；删除同步清除凭据；当前删除后返回回退配置。
- 测试端点调用 `probe_profile`，更新 `last_test_status/message`，错误消息使用脱敏函数移除 URL 中可能携带的 token、Authorization、API key 字段。
- 增加服务级 `get_active_profile_snapshot()`：优先读取 active 用户配置，没有时读取 `.env`，在提交后台任务前完成快照。
- 修改 `ask()`：先调用 `get_active_profile_snapshot()`，再传给 `background.add_task(_run_agent, sid, session["dataset_id"], body.question, profile_snapshot)`。
- 修改 `_run_agent()`：用 `LLM.from_snapshot(snapshot, secret_store)` 构造本轮 LLM；如果快照密钥已被删除，记录可见的 `ErrorEvent`，不输出密钥。

- [ ] **Step 4: 增加运行快照测试**

用 monkeypatch 替换 `server.LLM.from_snapshot`，验证：

1. `ask` 读取 active 配置后把 profile id 传入后台任务；
2. 之后改变 active 配置不会改变已捕获的 snapshot；
3. 未配置用户 profile 时使用 env-default；
4. 删除 profile 后不影响其他会话。

- [ ] **Step 5: 运行服务端测试**

运行：`pytest backend/tests/test_server.py -q`

预期：现有接口测试与新增配置、密钥隔离、快照测试全部 PASS。

- [ ] **Step 6: 提交后端 API 变更**

```powershell
git add backend/server.py backend/llm_profiles.py backend/tests/test_server.py
git commit -m "feat: add llm profile api and run snapshots"
```

### Task 5: 增加前端 API 类型与纯逻辑

**Files:**
- Modify: `frontend/src/lib/api.ts`
- Create: `frontend/src/lib/llmProfiles.ts`
- Create: `frontend/src/lib/llmProfiles.test.mjs`

- [ ] **Step 1: 写前端纯逻辑失败测试**

覆盖：

```javascript
test('预设只填充 base url 和 model', () => {
  assert.deepEqual(providerPreset('deepseek'), {
    provider: 'deepseek', base_url: 'https://api.deepseek.com', model: 'deepseek-chat'
  })
})

test('表单校验拒绝缺少名称、模型和密钥的新配置', () => {
  assert.deepEqual(validateProfileForm({ name: '', base_url: 'bad', model: '', api_key: '' }), [
    '请填写配置名称', '请输入完整的 API Base URL', '请填写模型名称', '请填写 API Key'
  ])
})

test('状态文案区分文本兼容和工具兼容', () => {
  assert.equal(statusLabel('text_ok'), '可对话，但不支持完整数据分析')
  assert.equal(statusLabel('tools_ok'), '支持工具调用')
})
```

- [ ] **Step 2: 运行失败测试**

运行：`npm test -- --test-name-pattern="预设|表单校验|状态文案"`

预期：FAIL，因为 `frontend/src/lib/llmProfiles.ts` 尚不存在。

- [ ] **Step 3: 实现前端类型、API 函数和纯逻辑**

- 在 `api.ts` 增加 `LLMProfile`, `LLMProfileInput`, `LLMProfileList`, `ProbeResult` 类型。
- 增加 `listLLMProfiles`, `createLLMProfile`, `updateLLMProfile`, `activateLLMProfile`, `deleteLLMProfile`, `testLLMProfile`，所有函数都通过既有 `check()` 处理 HTTP 错误。
- `llmProfiles.ts` 增加 provider preset、状态标签、表单校验、`isEditable` 和 `hasSecret` 纯函数；不读写 `localStorage`。

- [ ] **Step 4: 运行前端纯逻辑测试**

运行：`npm test -- --test-name-pattern="预设|表单校验|状态文案"`

预期：新增测试和现有前端测试 PASS。

- [ ] **Step 5: 提交前端 API 变更**

```powershell
git add frontend/src/lib/api.ts frontend/src/lib/llmProfiles.ts frontend/src/lib/llmProfiles.test.mjs
git commit -m "feat: add frontend llm profile api helpers"
```

### Task 6: 在设置面板接入多个模型配置交互

**Files:**
- Create: `frontend/src/components/ModelProfilesPanel.tsx`
- Modify: `frontend/src/components/SettingsPanel.tsx`
- Modify: `frontend/src/lib/llmProfiles.test.mjs`

- [ ] **Step 1: 写交互契约测试**

在现有 Node 纯逻辑测试中补充表单状态行为：保存时不把 `api_key` 写入 localStorage，关闭或保存成功后清空表单密钥，默认 env 配置不可编辑/删除。

- [ ] **Step 2: 运行失败测试**

运行：`npm test -- --test-name-pattern="密钥|默认配置"`

预期：FAIL，交互辅助函数尚未实现。

- [ ] **Step 3: 实现 `ModelProfilesPanel`**

- 打开设置面板时请求配置列表，显示名称、provider/model、`has_api_key`、状态和当前启用标记。
- 新增/编辑表单使用显式 `<label>` 和密码输入框；切换 provider 预设只填充 URL/model，不覆盖用户已经修改的值，除非用户选择预设后确认。
- 保存、保存并测试、启用、删除都有 loading/disabled/error 状态；删除当前配置前使用确认操作。
- API Key 只保存在组件 state，不调用 `localStorage`；保存成功、关闭或切换编辑对象时清空密钥 state。
- 使用 lucide 图标并为图标按钮添加 `aria-label`；面板内容使用 `max-height` 和滚动容器。
- `text_ok` 显示“可对话，但不支持完整数据分析”，`tools_ok` 显示“支持工具调用”。

- [ ] **Step 4: 挂载到 `SettingsPanel`**

在现有“外观”分组下面增加“模型连接”分组或折叠区域；保留 Esc、点击外部关闭、焦点管理和“恢复默认”外观操作。不要把 API Key 写入外观设置 hook。

- [ ] **Step 5: 运行前端测试和构建**

运行：`npm test` 和 `npm run build`

预期：所有前端测试 PASS，TypeScript 与 Vite 构建成功。

- [ ] **Step 6: 提交前端配置面板**

```powershell
git add frontend/src/components/ModelProfilesPanel.tsx frontend/src/components/SettingsPanel.tsx frontend/src/lib/llmProfiles.test.mjs
git commit -m "feat: add model profile settings panel"
```

### Task 7: 完成文档、回归验证与安全检查

**Files:**
- Modify: `.env.example`
- Modify: `README.md`
- Modify: `docs/开发进度.md`
- Test: all backend and frontend tests

- [ ] **Step 1: 更新用户文档**

在 `.env.example` 保留并说明旧的 DeepSeek 兼容配置；在 `README.md` 增加：

- 第三方服务必须兼容 Chat Completions 和 tools/tool_calls；
- 前端“模型连接”配置流程；
- API Key 由本机系统凭据管理器保存；
- 文本兼容但不支持工具调用的模型不能用于完整数据分析。

在 `docs/开发进度.md` 记录实现日期、接口、密钥边界和测试数量。

- [ ] **Step 2: 执行后端完整回归**

运行：`pytest backend/tests -q`

预期：全部 PASS；允许已有 pandas/Starlette 依赖警告，但不能有测试失败。

- [ ] **Step 3: 执行前端完整回归**

运行：`npm test`、`npm run build`、`npm run check:colors`

预期：全部 PASS，构建产物成功，新增组件没有硬编码颜色类。

- [ ] **Step 4: 执行密钥静态检查**

运行：

```powershell
rg -n "api_key|Authorization|secret-key|DEEPSEEK_API_KEY" backend frontend --glob '!backend/tests/**'
```

人工确认：生产代码中只出现字段名、环境变量读取和凭据存储调用；没有日志、事件序列化、SQLite INSERT 或前端 localStorage 写入 API Key 的路径。

- [ ] **Step 5: 执行差异检查并记录结果**

运行：`git diff --check` 和 `git status --short`。确认不改动用户已有的无关文件，不把密钥、数据库文件或构建产物加入提交。

- [ ] **Step 6: 提交文档与最终变更**

```powershell
git add .env.example README.md docs/开发进度.md
git commit -m "docs: document personal llm profile configuration"
```

---

## 验收顺序

完成全部任务后按以下顺序手工验收：

1. 启动后端和前端，确认没有个人配置时环境变量模型仍可用；
2. 在设置面板新增两个配置，确认列表只显示“已配置”，不显示密钥；
3. 分别测试一个支持工具调用的服务和一个文本兼容但工具不兼容的服务；
4. 启用配置 A，发起一个分析，再切换到配置 B，确认当前分析继续使用 A，下一轮使用 B；
5. 删除当前配置，确认自动回退且聊天功能仍可用；
6. 重启后端，确认配置元数据仍存在，凭据由系统凭据管理器读取，浏览器 localStorage 中没有 API Key。
