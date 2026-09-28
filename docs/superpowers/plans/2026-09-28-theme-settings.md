# 外观设置（主题 / 字号 / 阅读宽度）实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 给前端加一个左下角悬浮齿轮打开的设置面板，支持浅色/深色/跟随系统主题、五档字号、三档阅读宽度。

**Architecture:** 先把 211 处硬编码颜色类迁移到语义 CSS 变量（`@theme inline` 中转），再用 `.dark` 类切换整套变量值。纯逻辑（主题解析、映射表、解析正则）抽到独立模块，用 Node 内置 `node --test` 做 TDD；React 部分保持薄。

**Tech Stack:** React 19 · Vite · Tailwind 4 · TypeScript · Node 22 内置测试运行器（**不引入任何新依赖**）

**Spec:** `docs/superpowers/specs/2026-09-28-theme-settings-design.md`

## Global Constraints

- **不引入任何新的 npm 依赖**。测试用 Node 22 内置的 `node --test`。
- **只在分支 `feat/theme-settings` 上做**，master 保持可演示状态。
- 后端代码**一行都不改**。每个任务收尾跑 `pytest backend/tests -q`，应始终为 `93 passed`。
- 所有前端命令在 `frontend/` 目录下执行；所有后端命令在项目根执行，用 `.venv/Scripts/python.exe`。
- 终端是 GBK：跑带中文的 Python 脚本要加 `PYTHONIOENCODING=utf-8 PYTHONUTF8=1`。
- **build 必须显式检查退出码** —— 不要把命令接进管道（`npm run build | tail` 会让管道末端的退出码掩盖真实失败）。
- 颜色类的**唯一真源**是 spec §5 的映射表（47 个类）。代码里的 `TOKEN_MAP` 必须与它逐条一致。

## Review Focus

以下是 spec 隐含、但常规测试不容易覆盖的失败模式，最容易伤到真实使用者。每一条都在对应任务的步骤里有验证。

1. **首次访问，`localStorage` 为空** —— 应该用默认值（跟随系统/15px/标准宽），且**不该闪一下白屏**再变深色。
2. **隐私模式 / `localStorage` 被禁用** —— 读写会抛异常。页面必须照常可用，不能白屏。
3. **"跟随系统"期间用户在系统里切换主题** —— 页面应该跟着切，不需要刷新。
4. **字号拉到 18px** —— Tailwind 的间距也是 `rem`，会一起放大。要确认布局没被挤破。
5. **窄屏 + 移动端抽屉打开** —— 齿轮（`z-40`）和抽屉（`z-30`）的层级不能打架。

---

## 文件结构

| 文件 | 职责 |
|---|---|
| `frontend/src/index.css` | **改**：token 定义（浅/深两套取值）+ `@theme inline` 中转 |
| `frontend/index.html` | **改**：防 FOUC 的内联同步脚本 |
| `frontend/scripts/color-tokens.mjs` | **新增**：46 条映射表（+2 条例外，见 `EXACT_MAP`）+ 解析正则 + `findHardcoded()` + `migrate()`。守卫和迁移共用 |
| `frontend/scripts/color-tokens.test.mjs` | **新增**：上面的测试 |
| `frontend/scripts/check-colors.mjs` | **新增**：守卫 CLI，扫 `src/` 报告残留硬编码 |
| `frontend/scripts/migrate-colors.mjs` | **新增**：一次性迁移 CLI，跑完可删 |
| `frontend/src/lib/appearance.ts` | **新增**：纯逻辑 —— 主题解析、字号钳制、宽度映射、安全读写 localStorage |
| `frontend/src/lib/appearance.test.mjs` | **新增**：上面的测试 |
| `frontend/src/hooks/useSettings.ts` | **新增**：React 薄包装（`useSyncExternalStore` + 副作用）|
| `frontend/src/components/SettingsPanel.tsx` | **新增**：齿轮按钮 + 设置面板 |
| `frontend/src/components/*.tsx` × 8 | **改**：颜色类迁移 |
| `frontend/src/App.tsx` | **改**：挂载面板 + 侧栏底部避让 |
| `frontend/package.json` | **改**：加 `test` / `check:colors` / `migrate:colors` 脚本 |

---

## Task 0: 建分支与测试基建

**Files:**
- Modify: `frontend/package.json`

**Interfaces:**
- Produces: `npm test` → 运行 `node --test`，后续所有任务的测试都靠它

- [ ] **Step 1: 建分支**

```bash
cd D:/A-development-project/GitHubProject/MyProject/NurKoGDAgent1
git checkout -b feat/theme-settings
```

- [ ] **Step 2: 加测试脚本**

修改 `frontend/package.json` 的 `scripts`，加两行（`test` 和后面的 `check:colors` / `migrate:colors`）：

```json
  "scripts": {
    "dev": "vite",
    "build": "tsc -b && vite build",
    "lint": "oxlint",
    "preview": "vite preview",
    "test": "node --test",
    "check:colors": "node scripts/check-colors.mjs",
    "migrate:colors": "node scripts/migrate-colors.mjs"
  },
```

- [ ] **Step 3: 放一个探针测试，确认运行器真的在跑**

创建 `frontend/scripts/_probe.test.mjs`：

```js
import { test } from 'node:test'
import assert from 'node:assert/strict'

test('探针：测试运行器可用', () => {
  assert.equal(1 + 1, 2)
})
```

- [ ] **Step 4: 跑它，确认通过**

```bash
cd frontend && npm test
```
Expected：`# pass 1` / `# fail 0`

- [ ] **Step 5: 故意改坏，确认测试真的会失败**

把 `assert.equal(1 + 1, 2)` 改成 `assert.equal(1 + 1, 3)`，再跑一次。

Expected：`# pass 0` / `# fail 1`

> ⚠️ 这一步不能省。一个"永远通过"的测试运行器比没有更危险 ——
> 它会让你以为有覆盖。**先亲眼看见它红，才相信它绿。**

改回来后删掉探针文件：

```bash
rm frontend/scripts/_probe.test.mjs
```

- [ ] **Step 6: 提交**

```bash
git add frontend/package.json
git commit -m "chore(frontend): 加 node --test 测试基建（零依赖）"
```

---

## Task 1: 颜色类解析模块（TDD）

**Files:**
- Create: `frontend/scripts/color-tokens.mjs`
- Test: `frontend/scripts/color-tokens.test.mjs`

**Interfaces:**
- Produces:
  - `TOKEN_MAP: Record<string, string>` —— **46 条**（源码 47 个类，但键不含不透明度后缀），值是目标 token
  - `findHardcoded(text: string): {cls: string, index: number}[]` —— 找出文本里所有硬编码颜色类
  - `migrate(text: string): {out: string, unknown: string[]}` —— 迁移；表里查不到的类原样保留并记进 `unknown`

- [ ] **Step 1: 写失败测试**

创建 `frontend/scripts/color-tokens.test.mjs`：

```js
import { test } from 'node:test'
import assert from 'node:assert/strict'

import { TOKEN_MAP, findHardcoded, migrate } from './color-tokens.mjs'

// ── 基本替换 ──────────────────────────────────────────────

test('简单类名能查到映射', () => {
  assert.equal(migrate('bg-white').out, 'bg-surface')
  assert.equal(migrate('text-slate-800').out, 'text-fg')
  assert.equal(migrate('border-slate-200').out, 'border-line')
})

test('一行里多个类都换', () => {
  const { out } = migrate('rounded-lg border border-slate-200 bg-white px-4')
  assert.equal(out, 'rounded-lg border border-line bg-surface px-4')
})

// ── ⚠️ 关键陷阱 ───────────────────────────────────────────

test('⚠️ 短类名不能吃掉长类名', () => {
  // 这个测试盯的是一个真实存在的失败模式。
  // 如果实现是朴素的字符串替换：
  //     text.replaceAll('bg-slate-50', 'bg-surface-sunken')
  // 那么 bg-slate-500 会被改成 bg-surface-sunken0 —— 灾难，而且不报错。
  //
  // （bg-slate-500 不在映射表里，这里只是拿它当"更长的类名"的例子。）
  const { out, unknown } = migrate('bg-slate-50 bg-slate-500')
  assert.equal(out, 'bg-surface-sunken bg-slate-500')
  assert.deepEqual(unknown, ['bg-slate-500'])
})

test('不透明度后缀要保留', () => {
  assert.equal(migrate('bg-red-50/70').out, 'bg-danger-soft/70')
})

// ── 变体前缀 ─────────────────────────────────────────────

test('变体前缀原样保留', () => {
  assert.equal(migrate('hover:bg-slate-100').out, 'hover:bg-surface-raised')
  assert.equal(migrate('focus:bg-slate-400').out, 'focus:bg-surface-muted-strong')
  assert.equal(
    migrate('disabled:bg-slate-50').out,
    'disabled:bg-surface-sunken',
  )
  assert.equal(
    migrate('placeholder:text-slate-400').out,
    'placeholder:text-fg-subtle',
  )
})

test('可以叠多个前缀', () => {
  assert.equal(migrate('sm:hover:bg-slate-100').out, 'sm:hover:bg-surface-raised')
})

// ── 不该误伤 ─────────────────────────────────────────────

test('非颜色的工具类不受影响', () => {
  for (const s of ['text-2xl', 'border-2', 'bg-gradient-to-r', 'rounded-md']) {
    assert.equal(migrate(s).out, s, `${s} 不该被改`)
  }
})

test('已经是 token 的类不受影响', () => {
  for (const s of ['bg-surface', 'text-fg', 'border-line']) {
    assert.equal(migrate(s).out, s, `${s} 不该被改`)
  }
})

// ── findHardcoded ────────────────────────────────────────

test('findHardcoded 能找出残留的硬编码类', () => {
  const hits = findHardcoded('rounded-lg bg-slate-200 text-fg')
  assert.deepEqual(hits.map((h) => h.cls), ['bg-slate-200'])
})

test('findHardcoded 对干净的文件返回空', () => {
  assert.deepEqual(findHardcoded('rounded-lg bg-surface text-fg border-line'), [])
})

// ── 映射表本身 ───────────────────────────────────────────

test('映射表条数正确，且没有自相矛盾的值', () => {
  // ⚠️ 是 46 不是 47，别改错。
  //    源码里出现的不同颜色类是 47 个（含 bg-red-50/70），
  //    但 TOKEN_MAP 的键**不含不透明度后缀** —— `/70` 由正则单独捕获后原样拼回，
  //    所以 bg-red-50 一条就覆盖了 bg-red-50 和 bg-red-50/70 两种情况。
  assert.equal(Object.keys(TOKEN_MAP).length, 46)

  for (const [k, v] of Object.entries(TOKEN_MAP)) {
    assert.ok(v.length > 0, `${k} 的目标不能为空`)
    assert.notEqual(k, v, `${k} 不该映射到自己`)
    // 目标必须是 token 名（色板部分不是 Tailwind 内置色板名）
    assert.ok(
      /^(?:[a-z-]+:)*(?:bg|text|border|ring)-[a-z][a-z-]*$/.test(v),
      `${v} 不像一个 token 类`,
    )
    // 键本身不能带不透明度 —— 带了说明理解错了
    assert.ok(!k.includes('/'), `${k} 不该带不透明度后缀`)
  }
})
```

- [ ] **Step 2: 跑测试，确认失败**

```bash
cd frontend && npm test
```
Expected：FAIL —— `Cannot find module './color-tokens.mjs'`

- [ ] **Step 3: 写实现**

创建 `frontend/scripts/color-tokens.mjs`：

```js
// 颜色类 → 语义 token 的映射，以及解析它的正则。
//
// 为什么单独一个模块？守卫脚本（check-colors）和一次性迁移脚本
// （migrate-colors）必须用同一份映射和同一个解析器。两边各写一份的话，
// 早晚会不一致 —— 守卫说"干净了"，迁移却漏了，而且没人发现。
//
// ⚠️ 为什么必须"解析"而不是"字符串替换"：
//     朴素替换 bg-slate-50 → bg-surface-sunken
//     会把 bg-slate-500 变成 bg-surface-sunken0  ← 灾难，且不报错
//   同理 String.replaceAll('bg-red-50', …) 会吃掉 bg-red-50/70 的前缀。
//
// 数据来源：docs/superpowers/specs/2026-09-28-theme-settings-design.md §5

// Tailwind 内置色板名。**正则靠它区分"硬编码颜色"和"我们的 token"** ——
// bg-surface 里的 surface 不是色板名，所以不会被当成硬编码。
const PALETTES = [
  'white', 'black',
  'slate', 'gray', 'zinc', 'neutral', 'stone',
  'red', 'orange', 'amber', 'yellow', 'lime', 'green', 'emerald',
  'teal', 'cyan', 'sky', 'blue', 'indigo', 'violet', 'purple',
  'fuchsia', 'pink', 'rose',
].join('|')

// 会用颜色的工具类前缀。text- 同时也是字号前缀，但字号（text-2xl）
// 不含色板名，所以不会误伤。
const UTILITIES = 'bg|text|border|ring|divide|from|via|to|fill|stroke|outline|decoration'

// 捕获组：
//   1 = 变体前缀（hover: / sm:hover: / disabled: …）
//   2 = 完整类名（工具-色板-色阶），**不含**不透明度
//   3 = 不透明度后缀（/70）
//
// (?<![\w-]) 防止匹配到自定义类名的中间部分。
export const COLOR_CLASS_RE = new RegExp(
  String.raw`(?<![\w-])((?:[a-z][a-z-]*:)*)((?:${UTILITIES})-(?:${PALETTES})(?:-\d{2,3})?)(\/\d+)?`,
  'g',
)

// 46 条。键是**完整类名、不含不透明度后缀** —— 所以 bg-red-50 一条
// 同时覆盖 bg-red-50 和 bg-red-50/70（后者由正则捕获 /70 后原样拼回）。
// 多个原类映射到同一个 token 是故意的 —— 把"具体色阶"收敛成"语义角色"。
export const TOKEN_MAP = {
  // 表面
  'bg-white': 'bg-surface',
  'bg-slate-50': 'bg-surface-sunken',
  'bg-slate-100': 'bg-surface-raised',
  'bg-slate-200': 'bg-surface-muted',
  'bg-slate-300': 'bg-surface-muted-strong',
  'bg-slate-400': 'bg-surface-muted-strong',
  // 强调块（反色）
  'bg-slate-900': 'bg-emphasis',
  'bg-slate-700': 'bg-emphasis-hover',
  'text-white': 'text-on-emphasis',
  'border-slate-800': 'border-emphasis',
  // 文字
  'text-slate-900': 'text-fg-strong',
  'text-slate-800': 'text-fg',
  'text-slate-700': 'text-fg',
  'text-slate-600': 'text-fg-muted',
  'text-slate-500': 'text-fg-muted',
  'text-slate-400': 'text-fg-subtle',
  'text-slate-300': 'text-fg-faint',
  // 边框
  'border-slate-100': 'border-line-subtle',
  'border-slate-200': 'border-line',
  'border-slate-300': 'border-line-strong',
  'border-slate-400': 'border-line-hover',
  'border-slate-500': 'border-line-hover',
  // danger
  'bg-red-50': 'bg-danger-soft',
  'bg-red-100': 'bg-danger-soft-strong',
  'bg-red-600': 'bg-danger-emphasis',
  'bg-red-700': 'bg-danger-emphasis-hover',
  'border-red-200': 'border-danger-line',
  'border-red-300': 'border-danger-line-strong',
  'ring-red-200': 'ring-danger-line',
  'text-red-600': 'text-danger',
  'text-red-700': 'text-danger',
  'text-red-800': 'text-danger-strong',
  'text-red-900': 'text-danger-strong',
  // warn
  'bg-amber-50': 'bg-warn-soft',
  'border-amber-200': 'border-warn-line',
  'text-amber-600': 'text-warn',
  'text-amber-700': 'text-warn-strong',
  'text-amber-800': 'text-warn-strong',
  'text-amber-900': 'text-warn-strong',
  // ok
  'bg-teal-50': 'bg-ok-soft',
  'border-teal-100': 'border-ok-line',
  'text-teal-700': 'text-ok',
  // info
  'bg-blue-50': 'bg-info-soft',
  'text-blue-700': 'text-info',
  // 特殊：遮罩与细环（深色下需要不同取值）
  'bg-black': 'bg-scrim',
  'ring-black': 'ring-line-subtle',
}

/**
 * 找出文本里所有硬编码的颜色类。
 * 返回 [{ cls, index }]，index 是该类在文本中的位置（用于报行号）。
 */
export function findHardcoded(text) {
  const hits = []
  for (const m of text.matchAll(COLOR_CLASS_RE)) {
    hits.push({ cls: m[2], index: m.index })
  }
  return hits
}

/**
 * 把文本里的硬编码颜色类换成 token。
 * 表里查不到的类**原样保留**并记进 unknown —— 调用方必须检查 unknown，
 * 静默跳过等于漏网之鱼。
 */
export function migrate(text) {
  const unknown = []
  const out = text.replace(
    COLOR_CLASS_RE,
    (whole, prefix, cls, opacity) => {
      const target = TOKEN_MAP[cls]
      if (!target) {
        unknown.push(cls)
        return whole
      }
      return prefix + target + (opacity ?? '')
    },
  )
  return { out, unknown }
}
```

- [ ] **Step 4: 跑测试，确认通过**

```bash
cd frontend && npm test
```
Expected：`# pass 11` / `# fail 0`

- [ ] **Step 5: 提交**

```bash
git add frontend/scripts/color-tokens.mjs frontend/scripts/color-tokens.test.mjs
git commit -m "feat(frontend): 颜色类解析模块 —— 46 条映射 + 安全的正则解析"
```

---

## Task 2: 颜色守卫脚本

**Files:**
- Create: `frontend/scripts/check-colors.mjs`

**Interfaces:**
- Consumes: `findHardcoded` from Task 1
- Produces: `npm run check:colors` —— 有残留时打印 `文件:行号  类名` 并以 1 退出；干净时打印 ✅ 并以 0 退出

- [ ] **Step 1: 写实现**

创建 `frontend/scripts/check-colors.mjs`：

```js
// 守卫：扫描 src/ 下是否还有硬编码的颜色类。
//
// 两个用处：
//   ① 证明主题迁移做干净了，没有漏网之鱼
//   ② 以后加新组件时，防止又写回 bg-slate-200
//
// 用法：npm run check:colors
//   干净 → 退出码 0
//   有残留 → 列出 文件:行号 类名，退出码 1

import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'

import { findHardcoded } from './color-tokens.mjs'

const ROOT = fileURLToPath(new URL('..', import.meta.url))
const SRC = join(ROOT, 'src')

// 只扫 .ts / .tsx —— token 的取值本来就该写在 index.css 里，那是它的职责。
const EXTS = ['.ts', '.tsx']

function walk(dir) {
  const out = []
  for (const name of readdirSync(dir)) {
    const full = join(dir, name)
    if (statSync(full).isDirectory()) out.push(...walk(full))
    else if (EXTS.includes(name.slice(name.lastIndexOf('.')))) out.push(full)
  }
  return out
}

let problems = 0

for (const file of walk(SRC)) {
  const lines = readFileSync(file, 'utf8').split('\n')
  lines.forEach((line, i) => {
    for (const hit of findHardcoded(line)) {
      const rel = relative(ROOT, file).replaceAll('\\', '/')
      console.log(`${rel}:${i + 1}  ${hit.cls}`)
      problems++
    }
  })
}

if (problems > 0) {
  console.error(`\n❌ 还有 ${problems} 处硬编码颜色。`)
  console.error('   改成语义 token —— 对照 docs/superpowers/specs/2026-09-28-theme-settings-design.md §5')
  process.exit(1)
}

console.log('✅ 没有残留的硬编码颜色')
```

- [ ] **Step 2: 跑它，确认现在能扫出问题**

```bash
cd frontend && npm run check:colors; echo "EXIT=$?"
```
Expected：列出**大量** `src/components/xxx.tsx:NN  bg-slate-200` 之类，
末尾 `❌ 还有 N 处硬编码颜色`，`EXIT=1`

记下这个 N —— 迁移完成后它会变成 0。

> ⚠️ 如果 N 是 0，说明脚本坏了（源码里明明有 211 处）。
> 这正是"先看见它红"的意义：**守卫必须先证明它抓得到，才配说"干净"。**

- [ ] **Step 3: 提交**

```bash
git add frontend/scripts/check-colors.mjs
git commit -m "feat(frontend): 颜色守卫脚本 —— 扫残留硬编码，防止主题回退"
```

---

## Task 3: token 体系落到 CSS

**Files:**
- Modify: `frontend/src/index.css`

**Interfaces:**
- Produces: 所有 `--color-*` token 类（`bg-surface` / `text-fg` / `border-line` …），
  以及 `:root.light` / `:root.dark` 两套取值 —— Task 4 的迁移目标、Task 5 的主题开关都依赖它

> ⚠️ 本任务**不改任何组件**。组件还写着 `bg-white`，所以**页面视觉完全不变** ——
> 这正是本任务的验收标准：加了 token 但没人用，等于什么都没发生。

- [ ] **Step 1: 在 `index.css` 顶部（`@import "tailwindcss";` 之后）插入 token 体系**

把现有的 `@theme { … }` 块和 `:root { --color-bg … }` 块**整体替换**为：

```css
/* ══════════════════════════════════════════════════════════════
   设计令牌
   ══════════════════════════════════════════════════════════════

   分两层：

     第一层（:root / .dark）—— 真正存值的地方，浅深两套
     第二层（@theme inline）—— 把值"中转"成 Tailwind 工具类

   为什么不直接写 @theme { --color-surface: #fff }？
     那样深色模式就得再定义一遍工具类，做不到"换个值就换肤"。

   为什么是 @theme **inline**？
     加了 inline，bg-surface 会直接编译成 background-color: var(--surface)，
     不再多一层 :root 间接。少了那层，:root 与 .dark 的特异性之争就不存在了。
   ══════════════════════════════════════════════════════════════ */

:root,
:root.light {
  /* 表面 */
  --surface: #ffffff;
  --surface-sunken: #f8fafc;
  --surface-raised: #f1f5f9;
  --surface-muted: #e2e8f0;
  --surface-muted-strong: #cbd5e1;

  /* 强调块（反色）*/
  --emphasis: #0f172a;
  --emphasis-hover: #334155;
  --on-emphasis: #ffffff;

  /* 文字 */
  --fg-strong: #0f172a;
  --fg: #334155;
  --fg-muted: #64748b;
  --fg-subtle: #94a3b8;
  --fg-faint: #cbd5e1;

  /* 边框 */
  --line-subtle: #f1f5f9;
  --line: #e2e8f0;
  --line-strong: #cbd5e1;
  --line-hover: #64748b;

  /* danger */
  --danger-soft: #fef2f2;
  --danger-soft-strong: #fee2e2;
  --danger-line: #fecaca;
  --danger-line-strong: #fca5a5;
  --danger: #b91c1c;
  --danger-strong: #991b1b;
  --danger-emphasis: #dc2626;
  --danger-emphasis-hover: #b91c1c;

  /* warn */
  --warn-soft: #fffbeb;
  --warn-line: #fde68a;
  --warn: #b45309;
  --warn-strong: #92400e;

  /* ok */
  --ok-soft: #f0fdfa;
  --ok-line: #ccfbf1;
  --ok: #0f766e;

  /* info */
  --info-soft: #eff6ff;
  --info: #1d4ed8;

  /* 遮罩 */
  --scrim: rgb(0 0 0 / 0.2);

  /* 事件类型色里 think / tool 是独有的；ok/danger/warn 复用上面的 UI 变量 */
  --event-think: #475569;
  --event-tool: #1d4ed8;

  /* 外观设置 */
  --app-font-size: 15px;
  --reading-width: 48rem;
}

:root.dark {
  --surface: #1e293b;
  --surface-sunken: #0f172a;
  --surface-raised: #334155;
  --surface-muted: #334155;
  --surface-muted-strong: #475569;

  /* ⚠️ 反色：深色模式下强调块必须变**浅**，
     否则深色底上再放深色块就糊在一起了。 */
  --emphasis: #f1f5f9;
  --emphasis-hover: #cbd5e1;
  --on-emphasis: #0f172a;

  --fg-strong: #f8fafc;
  --fg: #e2e8f0;
  --fg-muted: #94a3b8;
  --fg-subtle: #64748b;
  --fg-faint: #475569;

  --line-subtle: #1e293b;
  --line: #334155;
  --line-strong: #475569;
  --line-hover: #94a3b8;

  --danger-soft: #2a1416;
  --danger-soft-strong: #3b1a1d;
  --danger-line: #7f1d1d;
  --danger-line-strong: #991b1b;
  --danger: #fca5a5;
  --danger-strong: #fecaca;
  --danger-emphasis: #dc2626;
  --danger-emphasis-hover: #ef4444;

  --warn-soft: #2a2113;
  --warn-line: #78350f;
  --warn: #fbbf24;
  --warn-strong: #fcd34d;

  --ok-soft: #0f2a26;
  --ok-line: #115e59;
  --ok: #5eead4;

  --info-soft: #172554;
  --info: #93c5fd;

  --scrim: rgb(0 0 0 / 0.6);

  --event-think: #94a3b8;
  --event-tool: #93c5fd;
}

/* 第二层：把上面的值中转成 Tailwind 工具类。
   --color-surface → bg-surface / text-surface / border-surface 全都有。 */
@theme inline {
  --color-surface: var(--surface);
  --color-surface-sunken: var(--surface-sunken);
  --color-surface-raised: var(--surface-raised);
  --color-surface-muted: var(--surface-muted);
  --color-surface-muted-strong: var(--surface-muted-strong);

  --color-emphasis: var(--emphasis);
  --color-emphasis-hover: var(--emphasis-hover);
  --color-on-emphasis: var(--on-emphasis);

  --color-fg-strong: var(--fg-strong);
  --color-fg: var(--fg);
  --color-fg-muted: var(--fg-muted);
  --color-fg-subtle: var(--fg-subtle);
  --color-fg-faint: var(--fg-faint);

  --color-line-subtle: var(--line-subtle);
  --color-line: var(--line);
  --color-line-strong: var(--line-strong);
  --color-line-hover: var(--line-hover);

  --color-danger-soft: var(--danger-soft);
  --color-danger-soft-strong: var(--danger-soft-strong);
  --color-danger-line: var(--danger-line);
  --color-danger-line-strong: var(--danger-line-strong);
  --color-danger: var(--danger);
  --color-danger-strong: var(--danger-strong);
  --color-danger-emphasis: var(--danger-emphasis);
  --color-danger-emphasis-hover: var(--danger-emphasis-hover);

  --color-warn-soft: var(--warn-soft);
  --color-warn-line: var(--warn-line);
  --color-warn: var(--warn);
  --color-warn-strong: var(--warn-strong);

  --color-ok-soft: var(--ok-soft);
  --color-ok-line: var(--ok-line);
  --color-ok: var(--ok);

  --color-info-soft: var(--info-soft);
  --color-info: var(--info);

  --color-scrim: var(--scrim);

  /* ── 事件类型色（思考链用）──
     think / tool 是事件独有的，单列。

     ⚠️ ok / danger / warn **故意复用上面那套 UI 语义变量**，不另起一套。
        原因：它们本来就是同一个概念 ——「错误是红的」，
        思考链的错误行和错误提示框就该是同一个红。
        另起一套的代价是两处颜色会慢慢漂移，而且 ThoughtTrail 里
        写的 text-ok / text-danger / text-warn 会取到哪一套全靠运气。

     ⚠️ 合并带来一个可见的副作用（**不是 bug，走查时别当成 bug**）：
        `--warn` 取的是 #b45309（思考链"已停止"原来用的值），
        所以 4 处琥珀色图标从 #d97706 变深了一档。
        琥珀色的分级收敛了，视觉上更整齐。 */
  --color-think: var(--event-think);
  --color-tool: var(--event-tool);
  --color-ok: var(--ok);
  --color-danger: var(--danger);
  --color-warn: var(--warn);
}
```

- [ ] **Step 2: 字号变量接到 html 上**

在同一文件的 `@layer base` 块里，`html { scroll-behavior: smooth }` 那条**改成**：

```css
  html {
    scroll-behavior: smooth;
    /* 字号由设置驱动。Tailwind 的 text-sm 等是 rem，会跟着缩放。
       注意：px-4 / gap-2 这些间距也是 rem，会一起变大 ——
       这是有意的"整体等比缩放"，视觉才一致。 */
    font-size: var(--app-font-size);
  }
```

- [ ] **Step 3: build 确认没坏**

```bash
cd frontend && npm run build; echo "EXIT=$?"
```
Expected：`EXIT=0`

- [ ] **Step 4: 起服务，确认视觉**完全没变**

```bash
cd frontend && npm run dev
```

浏览器打开，逐页看一眼 —— 上传页、对话页、侧栏。
Expected：**和改动前一模一样**（因为组件还用着 `bg-white` 这些旧类）。

> 这一条是在验证"加 token 没产生副作用"。变了就说明有问题。

- [ ] **Step 5: 提交**

```bash
git add frontend/src/index.css
git commit -m "feat(frontend): 语义 token 体系 + 浅深两套取值（尚未接入组件）"
```

---

## Task 4: 迁移 211 处颜色类

**Files:**
- Create: `frontend/scripts/migrate-colors.mjs`
- Modify: `frontend/src/components/{ResizeHandle,NoSession,DataPreview,Uploader,SessionList,ThoughtTrail,ChatPanel}.tsx`
- Modify: `frontend/src/App.tsx`

**Interfaces:**
- Consumes: `migrate` from Task 1；Task 2 的守卫脚本做验收
- Produces: `src/` 下**零**硬编码颜色类

- [ ] **Step 1: 写迁移脚本**

创建 `frontend/scripts/migrate-colors.mjs`：

```js
// 一次性迁移脚本：把 src/ 下的硬编码颜色类换成语义 token。
//
// 跑法：
//   node scripts/migrate-colors.mjs --dry          # 只看要改什么，不写盘
//   node scripts/migrate-colors.mjs --only ChatPanel.tsx   # 只改一个文件
//   node scripts/migrate-colors.mjs                # 改全部
//
// 为什么要 --only：逐文件迁移 + 每个文件 build 一次，出问题能立刻定位。
//
// 跑完就可以删掉这个文件 —— 它是一次性的。
// 长期的守卫是 check-colors.mjs。

import { readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import { join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'

import { migrate } from './color-tokens.mjs'

const ROOT = fileURLToPath(new URL('..', import.meta.url))
const SRC = join(ROOT, 'src')
const EXTS = ['.ts', '.tsx']

const argv = process.argv
const DRY = argv.includes('--dry')
const onlyIdx = argv.indexOf('--only')
const ONLY = onlyIdx === -1 ? null : argv[onlyIdx + 1]

if (onlyIdx !== -1 && !ONLY) {
  console.error('--only 后面要跟文件名，例如 --only ChatPanel.tsx')
  process.exit(2)
}

function walk(dir) {
  const out = []
  for (const name of readdirSync(dir)) {
    const full = join(dir, name)
    if (statSync(full).isDirectory()) out.push(...walk(full))
    else if (EXTS.includes(name.slice(name.lastIndexOf('.')))) out.push(full)
  }
  return out
}

const files = ONLY
  ? walk(SRC).filter((f) => f.endsWith(ONLY))
  : walk(SRC)

if (ONLY && files.length === 0) {
  console.error(`--only ${ONLY} 没匹配到任何文件`)
  process.exit(2)
}

const unknowns = new Map() // 类名 → 出现次数
let filesChanged = 0
let totalChanged = 0

for (const file of files) {
  const before = readFileSync(file, 'utf8')
  const { out, unknown } = migrate(before)

  for (const u of unknown) unknowns.set(u, (unknowns.get(u) ?? 0) + 1)

  if (out !== before) {
    const rel = relative(ROOT, file).replaceAll('\\', '/')
    const beforeLines = before.split('\n')
    const afterLines = out.split('\n')
    const n = beforeLines.filter((l, i) => l !== afterLines[i]).length
    console.log(`${DRY ? '[dry] ' : ''}${rel}  ${n} 行`)
    filesChanged++
    totalChanged += n
    if (!DRY) writeFileSync(file, out, 'utf8')
  }
}

console.log(`\n${filesChanged} 个文件，${totalChanged} 行${DRY ? '（未写盘）' : ''}`)

if (unknowns.size > 0) {
  console.error('\n❌ 映射表里没有这些类，请先补进 color-tokens.mjs 的 TOKEN_MAP：')
  for (const [cls, n] of [...unknowns].sort((a, b) => b[1] - a[1])) {
    console.error(`   ${cls}  ×${n}`)
  }
  process.exit(1)
}

console.log('✅ 映射表覆盖了全部颜色类')
```

- [ ] **Step 2: 先 dry-run，确认映射覆盖完整**

```bash
cd frontend && node scripts/migrate-colors.mjs --dry; echo "EXIT=$?"
```
Expected：列出 7-8 个文件和改动行数，末尾 `✅ 映射表覆盖了全部颜色类`，`EXIT=0`

**如果报 `❌ 映射表里没有这些类`** —— 停下来，把列出的类补进 `TOKEN_MAP`
（并同步更新 spec §5 和 `color-tokens.test.mjs` 里的 47 这个数字），
再重新 dry-run。**不要在 unknown 非空的情况下真跑。**

- [ ] **Step 3: 逐个文件真跑 + build（8 次）**

按下面的顺序，**每改完一个文件立刻 build 一次**。
出问题就知道是哪个文件，不用二分。

```bash
# 每次把 FILE 换成下面列表里的一个
cd frontend && node scripts/migrate-colors.mjs --only src/components/ResizeHandle.tsx
npm run build; echo "EXIT=$?"
```

顺序（从少到多，先建立信心）：

| # | 文件 | 处数 |
|---|---|---|
| 1 | `src/components/ResizeHandle.tsx` | 3 |
| 2 | `src/components/NoSession.tsx` | 12 |
| 3 | `src/components/DataPreview.tsx` | 17 |
| 4 | `src/App.tsx` | 19 |
| 5 | `src/components/Uploader.tsx` | 22 |
| 6 | `src/components/SessionList.tsx` | 38 |
| 7 | `src/components/ThoughtTrail.tsx` | 42 |
| 8 | `src/components/ChatPanel.tsx` | 58 |

每个文件的 Expected 都是 `EXIT=0`。

- [ ] **Step 4: 守卫必须归零**

```bash
cd frontend && npm run check:colors; echo "EXIT=$?"
```
Expected：`✅ 没有残留的硬编码颜色`，`EXIT=0`

- [ ] **Step 5: 后端没被误伤**

```bash
cd D:/A-development-project/GitHubProject/MyProject/NurKoGDAgent1
PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest backend/tests -q
```
Expected：`93 passed`

- [ ] **Step 6: 视觉走查（浅色）**

```bash
cd frontend && npm run dev
```
把 spec §10 的走查清单在**浅色**下过一遍，重点看：
上传页拖拽态、会话列表 hover/重命名/删除确认、思考链五种事件色、
答案气泡的三种核验条。

Expected：和迁移前**视觉一致**。有任何一处颜色变了 → 查 `TOKEN_MAP` 里那一类的映射。

- [ ] **Step 7: 删掉一次性脚本并提交**

```bash
rm frontend/scripts/migrate-colors.mjs
git add -A frontend/
git commit -m "refactor(frontend): 211 处硬编码颜色迁移到语义 token

由 scripts/migrate-colors.mjs 按 spec §5 的映射表批量执行，
逐文件 build 验证。守卫 npm run check:colors 现在归零。"
```

---

## Task 5: 设置状态与生效（TDD）

**Files:**
- Create: `frontend/src/lib/appearance.ts`
- Test: `frontend/src/lib/appearance.test.mjs`
- Create: `frontend/src/hooks/useSettings.ts`
- Modify: `frontend/index.html`

**Interfaces:**
- Produces:
  - `type ThemeSetting = 'light' | 'dark' | 'system'`
  - `type WidthSetting = 'narrow' | 'normal' | 'wide'`
  - `const FONT_SIZES: number[]` = `[14, 15, 16, 17, 18]`
  - `const WIDTHS: Record<WidthSetting, string>` = `{ narrow: '40rem', normal: '48rem', wide: '56rem' }`
  - `resolveTheme(setting, systemPrefersDark): 'light' | 'dark'`
  - `clampFontSize(n): number`
  - `readSettings(storage): Settings` / `writeSettings(storage, s): void`（storage 可注入，便于测试）
  - `applySettings(s: Settings): void` —— 写 `<html>` 类与 CSS 变量
  - `useSettings(): { settings, setTheme, setFontSize, setWidth }`

- [ ] **Step 1: 写失败测试**

创建 `frontend/src/lib/appearance.test.mjs`：

```js
import { test } from 'node:test'
import assert from 'node:assert/strict'

import {
  DEFAULT_SETTINGS,
  FONT_SIZES,
  WIDTHS,
  clampFontSize,
  readSettings,
  resolveTheme,
  writeSettings,
} from './appearance.ts'

// ── 主题解析 ─────────────────────────────────────────────

test('手动选浅色时，系统是深色也不跟随', () => {
  assert.equal(resolveTheme('light', true), 'light')
})

test('手动选深色时，系统是浅色也不跟随', () => {
  assert.equal(resolveTheme('dark', false), 'dark')
})

test('跟随系统：系统深就深，系统浅就浅', () => {
  assert.equal(resolveTheme('system', true), 'dark')
  assert.equal(resolveTheme('system', false), 'light')
})

// ── 字号钳制 ─────────────────────────────────────────────

test('字号超出范围会被钳到最近的档位', () => {
  assert.equal(clampFontSize(999), 18)
  assert.equal(clampFontSize(1), 14)
  assert.equal(clampFontSize(16), 16)
})

test('字号不是合法数字时回落到默认值', () => {
  assert.equal(clampFontSize(NaN), DEFAULT_SETTINGS.fontSize)
  assert.equal(clampFontSize(undefined), DEFAULT_SETTINGS.fontSize)
})

// ── localStorage 读写（⭐ Review Focus #1 #2）──────────────

test('storage 为空时用默认值', () => {
  const fake = { getItem: () => null }
  assert.deepEqual(readSettings(fake), DEFAULT_SETTINGS)
})

test('⚠️ storage 抛异常时不能崩，回落到默认值', () => {
  // 隐私模式 / 禁用 cookie 时 localStorage 会抛。
  // 页面必须照常可用 —— 不能因为读设置就把整个应用搞白屏。
  const hostile = {
    getItem() { throw new Error('SecurityError: localStorage 被禁用') },
    setItem() { throw new Error('SecurityError: localStorage 被禁用') },
  }
  assert.deepEqual(readSettings(hostile), DEFAULT_SETTINGS)
  assert.doesNotThrow(() => writeSettings(hostile, DEFAULT_SETTINGS))
})

test('存进去的非法主题值被忽略，回落默认', () => {
  const fake = { getItem: (k) => (k === 'theme' ? 'neon' : null) }
  assert.equal(readSettings(fake).theme, DEFAULT_SETTINGS.theme)
})

test('能读回自己写进去的值', () => {
  const store = new Map()
  const fake = {
    getItem: (k) => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => store.set(k, v),
  }
  const s = { theme: 'dark', fontSize: 17, width: 'wide' }
  writeSettings(fake, s)
  assert.deepEqual(readSettings(fake), s)
})

// ── 取值表 ───────────────────────────────────────────────

test('五档字号、三档宽度', () => {
  assert.deepEqual(FONT_SIZES, [14, 15, 16, 17, 18])
  assert.deepEqual(Object.keys(WIDTHS).sort(), ['narrow', 'normal', 'wide'])
})
```

- [ ] **Step 2: 跑测试，确认失败**

```bash
cd frontend && npm test
```
Expected：FAIL —— `Cannot find module './appearance.ts'`

- [ ] **Step 3: 写实现**

创建 `frontend/src/lib/appearance.ts`：

```ts
// 外观设置的**纯逻辑**。
//
// 为什么和 React 分开？—— 这样它能被 node --test 直接测。
// useSettings.ts 只是这层的薄包装，不含判断逻辑。
// 判断逻辑（尤其是"跟随系统"和 localStorage 容错）最容易错，
// 所以让它待在能测的地方。

export type ThemeSetting = 'light' | 'dark' | 'system'
export type WidthSetting = 'narrow' | 'normal' | 'wide'

export interface Settings {
  theme: ThemeSetting
  fontSize: number
  width: WidthSetting
}

export const DEFAULT_SETTINGS: Settings = {
  theme: 'system',
  fontSize: 15,
  width: 'normal',
}

export const FONT_SIZES = [14, 15, 16, 17, 18] as const

export const WIDTHS: Record<WidthSetting, string> = {
  narrow: '40rem',
  normal: '48rem',
  wide: '56rem',
}

const THEMES: ThemeSetting[] = ['light', 'dark', 'system']

/**
 * 把"设置 + 系统偏好"解析成实际要用的主题。
 *
 * ⚠️ 手动选择永远优先于系统 —— 用户明确选了浅色，
 * 就不该被系统的深色覆盖。
 */
export function resolveTheme(
  setting: ThemeSetting,
  systemPrefersDark: boolean,
): 'light' | 'dark' {
  if (setting === 'system') return systemPrefersDark ? 'dark' : 'light'
  return setting
}

/** 把任意输入钳到合法档位；不是数字就用默认值。 */
export function clampFontSize(n: unknown): number {
  const v = typeof n === 'number' ? n : Number(n)
  if (!Number.isFinite(v)) return DEFAULT_SETTINGS.fontSize
  return Math.min(18, Math.max(14, Math.round(v)))
}

/** 读设置。**永远不抛异常** —— 读不到或读坏了就用默认值。 */
export function readSettings(storage: Pick<Storage, 'getItem'>): Settings {
  try {
    const theme = storage.getItem('theme')
    const width = storage.getItem('readingWidth')
    const size = storage.getItem('fontSize')
    return {
      theme: THEMES.includes(theme as ThemeSetting)
        ? (theme as ThemeSetting)
        : DEFAULT_SETTINGS.theme,
      fontSize: clampFontSize(size),
      width:
        width && width in WIDTHS
          ? (width as WidthSetting)
          : DEFAULT_SETTINGS.width,
    }
  } catch {
    // 隐私模式下 localStorage 会抛 SecurityError。
    // 设置读不到不是大事，但**不能让整个应用崩掉**。
    return DEFAULT_SETTINGS
  }
}

/** 写设置。同样**永不抛异常** —— 写不进去最多是"下次打开没记住"。 */
export function writeSettings(
  storage: Pick<Storage, 'setItem'>,
  s: Settings,
): void {
  try {
    storage.setItem('theme', s.theme)
    storage.setItem('fontSize', String(s.fontSize))
    storage.setItem('readingWidth', s.width)
  } catch {
    // 同上：写不进去不影响本次使用
  }
}
```

- [ ] **Step 4: 跑测试，确认通过**

```bash
cd frontend && npm test
```
Expected：`# pass 21`（11 个颜色映射 + 10 个外观逻辑）/ `# fail 0`

- [ ] **Step 5: 写 React 薄包装**

创建 `frontend/src/hooks/useSettings.ts`：

```ts
// 外观设置的 React 包装。**这里不放判断逻辑** —— 那些都在 lib/appearance.ts 里，
// 因为那边能测。这里只负责：连 React 状态、连 DOM、连系统主题变化。

import { useCallback, useEffect, useState } from 'react'

import {
  type Settings,
  type ThemeSetting,
  type WidthSetting,
  WIDTHS,
  DEFAULT_SETTINGS,
  readSettings,
  resolveTheme,
  writeSettings,
} from '../lib/appearance'

/** 把设置写进 DOM：<html> 的主题类 + 两个 CSS 变量。 */
function applyToDom(s: Settings, systemPrefersDark: boolean): void {
  const root = document.documentElement
  const actual = resolveTheme(s.theme, systemPrefersDark)

  // ⚠️ 浅色也显式加类，不要"浅色就不加"。
  // 不加的话，"系统是深色 + 用户手动选浅色"时，CSS 里任何
  // prefers-color-scheme 相关的规则仍会生效，用户会看到深色。
  root.classList.toggle('dark', actual === 'dark')
  root.classList.toggle('light', actual === 'light')

  root.style.setProperty('--app-font-size', `${s.fontSize}px`)
  root.style.setProperty('--reading-width', WIDTHS[s.width])
}

export function useSettings() {
  const [settings, setSettings] = useState<Settings>(() =>
    readSettings(localStorage),
  )
  const [systemDark, setSystemDark] = useState(
    () => window.matchMedia('(prefers-color-scheme: dark)').matches,
  )

  // ⭐ Review Focus #3：系统主题在页面打开期间变化时要跟着切。
  useEffect(() => {
    const mq = window.matchMedia('(prefers-color-scheme: dark)')
    const onChange = (e: MediaQueryListEvent) => setSystemDark(e.matches)
    mq.addEventListener('change', onChange)
    return () => mq.removeEventListener('change', onChange)
  }, [])

  // 设置或系统主题变了就应用到 DOM
  useEffect(() => {
    applyToDom(settings, systemDark)
  }, [settings, systemDark])

  const update = useCallback((patch: Partial<Settings>) => {
    setSettings((prev) => {
      const next = { ...prev, ...patch }
      writeSettings(localStorage, next)
      return next
    })
  }, [])

  return {
    settings,
    setTheme: (theme: ThemeSetting) => update({ theme }),
    setFontSize: (fontSize: number) => update({ fontSize }),
    setWidth: (width: WidthSetting) => update({ width }),
    reset: () => update(DEFAULT_SETTINGS),
  }
}
```

- [ ] **Step 6: 防白屏闪烁的脚本（⭐ Review Focus #1）**

修改 `frontend/index.html`，在 `<head>` 里、**所有其他标签之前**插入：

```html
    <!-- 防 FOUC：在页面绘制之前就把主题类设好。
         为什么必须内联在这里？—— React 挂载要等 JS 下载 + 执行，
         那时第一帧已经画完了。深色模式用户会先看到一闪的白屏。
         这段代码必须**同步、尽早**执行，所以内联且不 defer。
         读不到设置（隐私模式）就什么都不做，用 CSS 里的浅色默认值。 -->
    <script>
      (function () {
        try {
          var t = localStorage.getItem('theme') || 'system'
          var dark =
            t === 'dark' ||
            (t === 'system' &&
              window.matchMedia('(prefers-color-scheme: dark)').matches)
          var r = document.documentElement
          r.classList.add(dark ? 'dark' : 'light')
          var size = parseInt(localStorage.getItem('fontSize'), 10)
          if (size >= 14 && size <= 18) {
            r.style.setProperty('--app-font-size', size + 'px')
          }
          var w = localStorage.getItem('readingWidth')
          var widths = { narrow: '40rem', normal: '48rem', wide: '56rem' }
          if (w && widths[w]) r.style.setProperty('--reading-width', widths[w])
        } catch (e) {
          /* 隐私模式：读不到就用 CSS 里的默认值，不打扰用户 */
        }
      })()
    </script>
```

- [ ] **Step 7: 在浏览器里验证主题真的能切**

`useSettings` 还没被任何组件挂上，所以临时在 `App.tsx` 里调一下：

```bash
cd frontend && npm run dev
```

在浏览器控制台里手动加类，确认深色生效：

```js
document.documentElement.classList.add('dark')
```

Expected：整站变深色，**没有一处还是白的**。

如果发现某个角落还是白/黑的 —— 说明那个文件漏迁了，回 Task 4 检查。

然后 `document.documentElement.classList.remove('dark')` 变回来。

> ⭐ Review Focus #4：把字号调到最大看看布局：
> ```js
> document.documentElement.style.setProperty('--app-font-size', '18px')
> ```
> 走一遍各页面，确认没有被挤破。破了就在 Task 7 收尾时记录为已知问题。

- [ ] **Step 8: 提交**

```bash
git add frontend/src/lib/ frontend/src/hooks/useSettings.ts frontend/index.html
git commit -m "feat(frontend): 外观设置的状态与生效（含防 FOUC 与容错）"
```

---

## Task 6: 设置面板 UI

**Files:**
- Create: `frontend/src/components/SettingsPanel.tsx`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/components/SessionList.tsx`（底部避让）
- Modify: `frontend/src/components/ChatPanel.tsx`（阅读宽度接变量）

**Interfaces:**
- Consumes: `useSettings()` from Task 5
- Produces: `<SettingsPanel />` —— 自包含，自己渲染齿轮和面板

- [ ] **Step 1: 写组件**

创建 `frontend/src/components/SettingsPanel.tsx`：

```tsx
import { Settings, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

import { FONT_SIZES, WIDTHS, type WidthSetting } from '../lib/appearance'
import { useSettings } from '../hooks/useSettings'

const THEME_LABELS = [
  { value: 'light', label: '浅色' },
  { value: 'dark', label: '深色' },
  { value: 'system', label: '跟随系统' },
] as const

const WIDTH_LABELS: { value: WidthSetting; label: string }[] = [
  { value: 'narrow', label: '窄' },
  { value: 'normal', label: '标准' },
  { value: 'wide', label: '宽' },
]

/** 分段控件 —— 三选一。 */
function Segmented<T extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: T
  options: readonly { value: T; label: string }[]
  onChange: (v: T) => void
  label: string
}) {
  return (
    <div role="radiogroup" aria-label={label} className="flex gap-1 rounded-lg bg-surface-sunken p-1">
      {options.map((o) => (
        <button
          key={o.value}
          role="radio"
          aria-checked={value === o.value}
          onClick={() => onChange(o.value)}
          className={`flex-1 rounded-md px-2 py-1.5 text-xs transition ${
            value === o.value
              ? 'bg-surface text-fg-strong shadow-sm'
              : 'text-fg-muted hover:text-fg'
          }`}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}

export default function SettingsPanel() {
  const { settings, setTheme, setFontSize, setWidth, reset } = useSettings()
  const [open, setOpen] = useState(false)
  const panelRef = useRef<HTMLDivElement>(null)
  const btnRef = useRef<HTMLButtonElement>(null)

  // Esc 关闭 + 焦点管理
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpen(false)
        btnRef.current?.focus()
      }
    }
    document.addEventListener('keydown', onKey)
    panelRef.current?.focus()
    return () => document.removeEventListener('keydown', onKey)
  }, [open])

  return (
    <div className="fixed bottom-4 left-4 z-40">
      {open && (
        <>
          {/* 点外面关闭 */}
          <div
            className="fixed inset-0"
            onClick={() => setOpen(false)}
            aria-hidden
          />
          <div
            ref={panelRef}
            tabIndex={-1}
            role="dialog"
            aria-label="外观设置"
            className="absolute bottom-12 left-0 w-72 rounded-xl border border-line bg-surface p-4 shadow-xl outline-none"
          >
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-medium text-fg-strong">外观</h2>
              <button
                onClick={() => setOpen(false)}
                aria-label="关闭设置"
                className="grid size-6 place-items-center rounded-md text-fg-subtle transition hover:bg-surface-raised hover:text-fg"
              >
                <X size={14} aria-hidden />
              </button>
            </div>

            <div className="space-y-4">
              <div>
                <p className="mb-1.5 text-xs text-fg-muted">主题</p>
                <Segmented
                  label="主题"
                  value={settings.theme}
                  options={THEME_LABELS}
                  onChange={setTheme}
                />
              </div>

              <div>
                <div className="mb-1.5 flex items-baseline justify-between">
                  <p className="text-xs text-fg-muted">字号</p>
                  <span className="text-xs tabular-nums text-fg-subtle">
                    {settings.fontSize}px
                  </span>
                </div>
                <Segmented
                  label="字号"
                  value={String(settings.fontSize)}
                  options={FONT_SIZES.map((n) => ({
                    value: String(n),
                    label: String(n),
                  }))}
                  onChange={(v) => setFontSize(Number(v))}
                />
              </div>

              <div>
                <p className="mb-1.5 text-xs text-fg-muted">对话区宽度</p>
                <Segmented
                  label="对话区宽度"
                  value={settings.width}
                  options={WIDTH_LABELS}
                  onChange={setWidth}
                />
                <p className="mt-1 text-[11px] text-fg-subtle">
                  当前 {WIDTHS[settings.width]}
                </p>
              </div>
            </div>

            <button
              onClick={reset}
              className="mt-4 w-full rounded-md py-1.5 text-xs text-fg-subtle transition hover:bg-surface-raised hover:text-fg"
            >
              恢复默认
            </button>
          </div>
        </>
      )}

      <button
        ref={btnRef}
        onClick={() => setOpen((v) => !v)}
        aria-label="外观设置"
        aria-expanded={open}
        className="grid size-9 place-items-center rounded-full border border-line bg-surface text-fg-muted shadow-md transition hover:border-line-hover hover:text-fg"
      >
        <Settings size={16} aria-hidden />
      </button>
    </div>
  )
}
```

- [ ] **Step 2: 挂到 App 上 + 侧栏底部避让**

`frontend/src/App.tsx`：

① 顶部 import 加：
```tsx
import SettingsPanel from './components/SettingsPanel'
```

② 在 `</main>` 之后、最外层 `</div>` 之前插入：

```tsx
      {/* 左下角悬浮设置入口。放在最外层，不随主区域滚动。

          ⚠️ 移动端抽屉（fixed z-30）从左边滑出时会盖住这个齿轮，
             而且齿轮 z-40 反而会浮在抽屉上面 —— 两个浮层打架。
             所以在"窄屏 + 抽屉打开"时把它藏起来。

             为什么用 hidden lg:block 而不是直接条件渲染：
             桌面端 sidebarOpen 也可能是 true，但桌面端侧栏是**静态**的
             （不是抽屉），没有冲突，齿轮不该跟着消失。
             lg:block 正好表达"只有窄屏才受这个条件影响"。 */}
      <div className={sidebarOpen ? 'hidden lg:block' : ''}>
        <SettingsPanel />
      </div>
```

③ `frontend/src/components/SessionList.tsx:101` —— 那个滚动列表
`<ul>` 要给它让出齿轮的位置。把：

```tsx
<ul className="thin-scroll flex-1 overflow-x-hidden overflow-y-auto py-1">
```

改成：

```tsx
{/* pb-14 = 56px，给左下角那个悬浮齿轮让位，
    否则最后一条会话会被它压住点不到 */}
<ul className="thin-scroll flex-1 overflow-x-hidden overflow-y-auto pt-1 pb-14">
```

- [ ] **Step 3: 阅读宽度接到变量**

`frontend/src/components/ChatPanel.tsx`：把两处 `max-w-3xl` 换成
`max-w-[var(--reading-width)]`。

**两处都要改** —— 上面的对话列和下面的输入栏。只改一处会错位。

```tsx
// 改前
<div className="mx-auto w-full max-w-3xl">
// 改后
<div className="mx-auto w-full max-w-[var(--reading-width)]">
```

- [ ] **Step 4: build + 守卫 + 后端**

```bash
cd frontend && npm run build; echo "BUILD_EXIT=$?"
npm run check:colors; echo "COLORS_EXIT=$?"
cd .. && PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest backend/tests -q
```
Expected：`BUILD_EXIT=0`、`COLORS_EXIT=0`、`93 passed`

- [ ] **Step 5: 浏览器验证三个设置都生效**

```bash
cd frontend && npm run dev
```

逐条确认：

1. 点齿轮 → 面板打开；点外面 / 按 Esc → 关闭
2. 主题切「深色」→ **整站**变深（⭐ 重点看：上传页、思考链、答案气泡的核验条、会话列表 hover）
3. 主题切「跟随系统」→ 去系统设置里改深色，**页面不刷新也跟着变**（⭐ Review Focus #3）
4. 字号切 18 → 文字和间距一起变大，布局没破（⭐ Review Focus #4）
5. 宽度切「宽」→ 对话区和输入栏**一起**变宽，没错位
6. 刷新页面 → 三项都保持，且**深色不闪白**（⭐ Review Focus #1）
7. 缩小窗口到移动端宽度 → 开抽屉，确认齿轮不与抽屉打架（⭐ Review Focus #5）

- [ ] **Step 6: 提交**

```bash
git add frontend/src/
git commit -m "feat(frontend): 设置面板 —— 左下角悬浮齿轮，主题/字号/阅读宽度"
```

---

## Task 7: 收尾

**Files:**
- Modify: `docs/开发进度.md`
- Modify: `README.md`（如果提到了前端能力）

- [ ] **Step 1: 全量验证**

```bash
cd D:/A-development-project/GitHubProject/MyProject/NurKoGDAgent1
git branch --show-current                        # 应该是 feat/theme-settings
cd frontend && npm test; echo "TEST=$?"
npm run build; echo "BUILD=$?"
npm run check:colors; echo "COLORS=$?"
cd .. && PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest backend/tests -q
```
Expected：`TEST=0`（21 passed；终审修完后是 28）、`BUILD=0`、`COLORS=0`、`93 passed`

- [ ] **Step 2: 完整走查清单（浅色 + 深色各一遍）**

照 spec §10 的清单逐项过，两种主题下都要看：

- [ ] 上传页（含拖拽悬停/激活态）
- [ ] 数据预览（折叠/展开）
- [ ] 会话列表（hover、重命名中、删除确认）
- [ ] 空状态
- [ ] 对话区：用户气泡、答案气泡、青/琥珀核验条、截断提示
- [ ] 思考链：五种事件色、竖轨、折叠展开
- [ ] 输入框（含 disabled）
- [ ] 侧栏拖拽手柄（hover / focus）
- [ ] 设置面板自身
- [ ] 移动端抽屉 + 遮罩

发现不对的地方，**改 `index.css` 里的取值**，不要回去改组件。

- [ ] **Step 3: 更新开发进度文档**

`docs/开发进度.md`：

① 顶部日期改成今天
② §七「还能做什么」表格里加一行：

```markdown
| 外观设置（主题/字号/宽度）| ~1 天 | ★★★★ **已完成** |
```

③ 新增一节：

```markdown
## 八、外观设置（09-28）

把 211 处硬编码颜色迁移到语义 token，加了设置面板。

- 主题：浅色 / 深色 / 跟随系统
- 字号：14-18px 五档
- 阅读宽度：三档
- 新增加 `npm run check:colors` 守卫，防止以后写回硬编码颜色
- 前端有了测试（`npm test`，Node 内置运行器，零依赖）
```

- [ ] **Step 4: 提交并合回 master**

```bash
git add -A
git commit -m "docs: 开发进度记一笔外观设置"
git checkout master
git merge --no-ff feat/theme-settings
```

> 合并前确认 Step 1 全绿。**演示前不要合 master** ——
> 万一走查发现问题，master 还是干净的。

---

## 完成标准

- [ ] `npm test` 通过（22 个）
- [ ] `npm run build` 退出码 0
- [ ] `npm run check:colors` 退出码 0
- [ ] `pytest backend/tests -q` → 93 passed
- [ ] 三个设置都生效且刷新后保持
- [ ] 深色模式下无"还是白的"角落
- [ ] 深色刷新不闪白
- [ ] 字号 18px 时布局没破
