# 外观设置（主题 / 字号 / 阅读宽度）设计文档

> 日期：2026-09-28
> 状态：设计已确认，待写实施计划
> 前置：[设计文档](2026-09-21-data-agent-design.md) · [开发进度](../../开发进度.md)

---

## 1. 为什么要做

项目当前**没有任何外观自定义能力**。用户提出要一个左下角悬浮齿轮打开的设置面板，
包含**主题（浅/深/跟随系统）**和**字号 + 阅读宽度**。

**成功标准**（可验证）：

1. 左下角悬浮齿轮 → 点开面板 → 改任何一项**立即生效**，刷新后保持
2. 深色模式**全站一致** —— 没有"这里还是白的"的角落
3. 字号调节能让投影/投屏场景可读
4. 代码里**不再出现硬编码颜色类**，且有一道守卫防止回退

**不做**（明确排除）：

- 自定义强调色 / 调色板编辑器（YAGNI —— 三档主题够用）
- 字体族切换（中文字体支持参差，风险大于收益）
- 设置的后端持久化（这是"每个浏览器各存各的"，和侧栏宽度同类）
- 多语言、快捷键自定义

---

## 2. 现状与核心难点

| | 数量 |
|---|---|
| 硬编码颜色类（`bg-white` / `text-slate-800`…）| **211 处 / 47 个不同的类** |
| 用了语义变量的 | **7 处** |

`frontend/src/index.css` 里**已经有一套 token**（`--color-think` / `--color-tool`…），
注释写着"改主题只改这一处" —— 但只有思考链用了它。

**所以本设计的绝大部分工作量，是把这 211 处迁到 token 体系。**

> 统计口径：`(bg|text|border|ring)-(white|black|slate|amber|teal|red|blue)(-数字)?(/不透明度)?`
> 覆盖 `src/` 下全部 `.ts` / `.tsx`。加新组件后这个数字会变，用 §9.3 的守卫脚本复查。

**前端没有任何测试基建**（`package.json` 无 test 脚本）。
这是风险的来源：迁移是机械的，但没有自动化手段验证"没改坏"。

---

## 3. 设置面板

### 3.1 入口

**视口左下角悬浮按钮**，`fixed bottom-4 left-4`，`z-40`。

⚠️ 侧栏在左，视口左下角正好是**侧栏底部**。所以：

- `SessionList` 底部加 `pb-14`（56px）避让，齿轮不遮会话列表
- 移动端抽屉打开时（`z-30`）齿轮在 `z-40` 会浮在抽屉上 —— 抽屉打开时**隐藏齿轮**

按钮：`lucide-react` 的 `Settings` 图标，`size-9`，圆形，带边框和阴影，
`aria-label="外观设置"`，`aria-expanded` 反映面板开合。

### 3.2 面板

点齿轮 → 弹出一个面板（不是整页设置、不是模态对话框）。

- 定位：齿轮右上方，`absolute bottom-14 left-0`
- 宽度 `w-72`，圆角，阴影，边框
- 点面板外或按 `Esc` 关闭
- 焦点管理：打开时焦点进面板，关闭时回到齿轮

**内容**：

| 分组 | 控件 | 取值 |
|---|---|---|
| 主题 | 三选一（分段控件）| 浅色 / 深色 / 跟随系统 |
| 字号 | 滑块或五档按钮 | 14 / 15 / 16 / 17 / 18 px |
| 阅读宽度 | 三选一 | 窄(640) / 标准(768) / 宽(896) |

每项下方一行小字说明当前值。面板底部一个「恢复默认」文字按钮。

---

## 4. 语义 token 体系

### 4.1 机制

用 **`@theme inline`** 中转，让组件写语义名，值可以按主题切换：

```css
@theme inline {
  --color-surface: var(--surface);
  --color-fg:      var(--fg);
  /* … */
}

:root { --surface: #ffffff; /* 浅色值 */ }
.dark { --surface: #1e293b; /* 深色值 */ }
```

`@theme inline` 会让 `bg-surface` 直接编译成 `background-color: var(--surface)`，
所以 `.dark` 覆盖 `--surface` 就能全局换肤。

> ⚠️ 为什么不用 `@theme { --color-surface: var(--surface) }`（不带 inline）：
> 那样 Tailwind 会生成 `:root { --color-surface: var(--surface) }`，
> 多一层间接，且 `:root` 与 `.dark` 特异性相同时靠源码顺序决胜，容易出玄学问题。

### 4.2 深色模式的挂载

主题类加在 **`<html>`** 上。**浅色和深色都显式加类**（`light` / `dark`），
不要用"浅色就不加类"的写法 —— 那样"系统深色 → 用户手动选浅色"时会漏掉，
因为 `prefers-color-scheme` 的样式仍会生效。

三档的判定：

| 设置 | `<html>` 上的类 |
|---|---|
| 浅色 | `light` |
| 深色 | `dark` |
| 跟随系统 | 由 `matchMedia('(prefers-color-scheme: dark)')` 决定，并**监听变化** |

CSS 里写成 `:root, :root.light { …浅色值… }` / `:root.dark { …深色值… }`。

**防白屏闪烁（FOUC）**：在 `index.html` 的 `<head>` 里放一小段**内联同步脚本**，
在页面绘制前读 `localStorage` 并设好类。不能等 React 挂载 —— 那已经晚了，会闪一下白。

---

## 5. 映射表（迁移脚本的唯一依据）

**47 个源码类 → 46 条映射。** 每个类**有且只有一个**目标 token，没有例外 ——
这是脚本能安全批量执行的前提。

> **两个数字为什么不一样**：源码里出现的不同颜色类是 **47** 个，
> 但映射表的键**不含不透明度后缀** —— `/70` 由正则单独捕获后原样拼回，
> 所以 `bg-red-50` 一条同时覆盖 `bg-red-50` 和 `bg-red-50/70`。
> 写代码时如果看到 46，那不是漏了。

> 多个原类映射到同一个 token 是**故意的**（如 `text-slate-700` 和 `text-slate-800`
> 都归到 `text-fg`）—— 把"具体色阶"收敛成"语义角色"正是这一步的目的。

### 表面

| 现有类 | 处 | token | 用途 |
|---|---|---|---|
| `bg-white` | 18 | `bg-surface` | 卡片 / 气泡 / 侧栏 / header |
| `bg-slate-50` | 14 | `bg-surface-sunken` | 页面底色、hover 底 |
| `bg-slate-100` | 10 | `bg-surface-raised` | 图标容器、hover、拖拽激活 |
| `bg-slate-200` | 3 | `bg-surface-muted` | 拖拽手柄线、思考链竖轨、hover |
| `bg-slate-300` | 1 | `bg-surface-muted-strong` | 手柄"抓手" |
| `bg-slate-400` | 1 | `bg-surface-muted-strong` | 手柄 focus 态 |

### 强调块（反色）

`bg-slate-900` 是用户气泡、发送按钮、主按钮。**深色模式下必须变浅** ——
否则深色底上再放深色块就糊在一起了。

| 现有类 | 处 | token |
|---|---|---|
| `bg-slate-900` | 3 | `bg-emphasis` |
| `bg-slate-700` | 2 | `bg-emphasis-hover` |
| `text-white` | 4 | `text-on-emphasis` |
| `border-slate-800` | 1 | `border-emphasis`（拖拽激活的强边框）|

### 文字

| 现有类 | 处 | token |
|---|---|---|
| `text-slate-900` | 2 | `text-fg-strong` |
| `text-slate-800` | 5 | `text-fg` |
| `text-slate-700` | 14 | `text-fg` |
| `text-slate-600` | 8 | `text-fg-muted` |
| `text-slate-500` | 13 | `text-fg-muted` |
| `text-slate-400` | 22 | `text-fg-subtle` |
| `text-slate-300` | 2 | `text-fg-faint` |

### 边框

| 现有类 | 处 | token |
|---|---|---|
| `border-slate-100` | 1 | `border-line-subtle` |
| `border-slate-200` | 15 | `border-line` |
| `border-slate-300` | 7 | `border-line-strong` |
| `border-slate-400` | 3 | `border-line-hover` |
| `border-slate-500` | 6 | `border-line-hover` |

### 语义色

**每一族都是同一个模式**：`soft`（背景）/ `soft-strong`（更重的背景）/
`line`（边框）/ 无后缀（前景）/ `strong`（更重的前景）/ `emphasis`（实心块）。

| 现有类 | 处 | token |
|---|---|---|
| `bg-red-50` | 5 | `bg-danger-soft` |
| `bg-red-100` | 3 | `bg-danger-soft-strong` |
| `bg-red-600` | 1 | `bg-danger-emphasis` |
| `bg-red-700` | 1 | `bg-danger-emphasis-hover` |
| `border-red-200` | 5 | `border-danger-line` |
| `ring-red-200` | 1 | `ring-danger-line` |
| `border-red-300` | 1 | `border-danger-line-strong` |
| `text-red-600` | 2 | `text-danger` |
| `text-red-700` | 9 | `text-danger` |
| `text-red-800` | 3 | `text-danger-strong` |
| `text-red-900` | 1 | `text-danger-strong` |
| `bg-amber-50` | 2 | `bg-warn-soft` |
| `border-amber-200` | 2 | `border-warn-line` |
| `text-amber-600` | 4 | `text-warn` |
| `text-amber-700` | 2 | `text-warn-strong` |
| `text-amber-800` | 1 | `text-warn-strong` |
| `text-amber-900` | 2 | `text-warn-strong` |
| `bg-teal-50` | 2 | `bg-ok-soft` |
| `border-teal-100` | 1 | `border-ok-line` |
| `text-teal-700` | 3 | `text-ok` |
| `bg-blue-50` | 1 | `bg-info-soft` |
| `text-blue-700` | 1 | `text-info` |

### 其他（2 个特殊处理）

**这两个是不透明度陷阱的例外**：它们的不透明度是语义的一部分（遮罩本来就该是半透明的），目标 token 自带 alpha。
所以按**完整类名（含不透明度）**精确匹配、整段替换，**不再追加** `/NN` ——
否则会变成 `color-mix(var(--scrim) 20%, transparent)`，而 `--scrim` 自己已经是 `rgb(0 0 0 / 0.2)`，实际 alpha 只剩 4%，遮罩等于消失。
（其余所有类的不透明度仍由解析器原样保留。）

| 现有类 | 处 | 映射到 | 为什么 |
|---|---|---|---|
| `bg-black/20` | 1 | `bg-scrim` | 深色下黑色遮罩压深色页面几乎看不见，要更浓 |
| `ring-black/5` | 1 | `ring-line-subtle` | 深色下黑环不可见 |

---

## 6. 取值表

### 6.1 浅色（`:root`）

```
--surface: #ffffff          --fg-strong: #0f172a
--surface-sunken: #f8fafc   --fg: #334155
--surface-raised: #f1f5f9   --fg-muted: #64748b
--surface-muted: #e2e8f0    --fg-subtle: #94a3b8
--surface-muted-strong: #cbd5e1   --fg-faint: #cbd5e1

--emphasis: #0f172a         --line-subtle: #f1f5f9
--emphasis-hover: #334155   --line: #e2e8f0
--on-emphasis: #ffffff      --line-strong: #cbd5e1
                            --line-hover: #64748b

--danger-soft: #fef2f2   --danger-soft-strong: #fee2e2
--danger-line: #fecaca   --danger-line-strong: #fca5a5
--danger: #b91c1c        --danger-strong: #991b1b
--danger-emphasis: #dc2626   --danger-emphasis-hover: #b91c1c

--warn-soft: #fffbeb     --warn-line: #fde68a
--warn: #d97706          --warn-strong: #b45309

--ok-soft: #f0fdfa       --ok-line: #ccfbf1      --ok: #0f766e
--info-soft: #eff6ff     --info: #1d4ed8

--scrim: rgb(0 0 0 / 0.2)
```

### 6.2 深色（`.dark`）

```
--surface: #1e293b          --fg-strong: #f8fafc
--surface-sunken: #0f172a   --fg: #e2e8f0
--surface-raised: #334155   --fg-muted: #94a3b8
--surface-muted: #334155    --fg-subtle: #64748b
--surface-muted-strong: #475569   --fg-faint: #475569

--emphasis: #f1f5f9         --line-subtle: #1e293b
--emphasis-hover: #cbd5e1   --line: #334155
--on-emphasis: #0f172a      --line-strong: #475569
                            --line-hover: #94a3b8

--danger-soft: #2a1416   --danger-soft-strong: #3b1a1d
--danger-line: #7f1d1d   --danger-line-strong: #991b1b
--danger: #fca5a5        --danger-strong: #fecaca
--danger-emphasis: #dc2626   --danger-emphasis-hover: #ef4444

--warn-soft: #2a2113     --warn-line: #78350f
--warn: #fbbf24          --warn-strong: #fcd34d

--ok-soft: #0f2a26       --ok-line: #115e59      --ok: #5eead4
--info-soft: #172554     --info: #93c5fd

--scrim: rgb(0 0 0 / 0.6)
```

### 6.3 事件色（思考链用）

`think` 和 `tool` 是事件独有的，单列。**`ok` / `danger` / `warn` 复用 6.1/6.2 的
UI 语义变量**，不另起一套。

**为什么不另起一套**：它们本来就是同一个概念 ——「错误是红的」。
思考链里那行错误和错误提示框就该是同一个红。分成两套的代价是两边会慢慢漂移，
而且 `ThoughtTrail.tsx` 里写的 `text-ok` / `text-danger` / `text-warn`
会取到哪一套全靠运气。

| token | 浅色 | 深色 |
|---|---|---|
| `--event-think` | `#475569` | `#94a3b8` |
| `--event-tool` | `#1d4ed8` | `#93c5fd` |
| `--ok`（复用）| `#0f766e` | `#5eead4` |
| `--danger`（复用）| `#b91c1c` | `#fca5a5` |
| `--warn`（复用）| `#b45309` | `#fbbf24` |

> ⚠️ **合并带来一个可见副作用（不是 bug）**：`--warn` 取 `#b45309`
> （思考链"已停止"标签原本用的值），所以 4 处琥珀色图标从 `#d97706`
> 变深了一档。琥珀色的分级因此收敛，视觉上更整齐。
> **走查时不要把这个当成回归。**

---

## 7. 字号与阅读宽度

### 字号

`<html>` 上一个 `--app-font-size`，由设置驱动。改动最小化的做法：

- 在 `:root` 定义 `--app-font-size: 15px`
- `html { font-size: var(--app-font-size) }`
- Tailwind 的 `text-sm` 等是 `rem` 单位，会自动跟着缩放

⚠️ 但 `size-9` / `px-4` / `gap-2` 这类**间距**也是 `rem`，会一起变大。
这是**可接受的**（整体等比缩放，视觉一致），但要在实施时确认布局不破。
若有问题，退回"只给文字类换单位"的方案。

### 阅读宽度

`ChatPanel.tsx` 里写死的 `max-w-3xl`（768px）换成 CSS 变量：

```css
:root { --reading-width: 48rem }
```

三档：`40rem`(窄) / `48rem`(标准) / `56rem`(宽)。
输入框那一栏用的是同一个值，必须**一起改**，否则会错位。

---

## 8. 状态与持久化

| key | 值 | 默认 |
|---|---|---|
| `theme` | `'light' \| 'dark' \| 'system'` | `'system'` |
| `fontSize` | `14 \| 15 \| 16 \| 17 \| 18` | `15` |
| `readingWidth` | `'narrow' \| 'normal' \| 'wide'` | `'normal'` |

和现有 `sidebarWidth` / `lastSessionId` 一样存 `localStorage`。

**读取要包 try/catch** —— 隐私模式下 `localStorage` 会抛异常，
不能让整个应用崩掉。读不到就用默认值。

**"跟随系统"要监听变化**：`matchMedia(...).addEventListener('change', ...)`，
这样用户在系统里切深色，页面跟着切（不刷新）。

---

## 9. 迁移策略

### 9.1 脚本，不手改

写一个一次性脚本（Node 或 Python 均可，跑完可删）：

1. 内置第 5 节的映射表
2. 用**正则解析**而不是字符串替换：

```
(?<![\w-])((?:[a-z-]+:)*)(bg|text|border|ring)-([a-z]+)-(\d{2,3})(\/\d+)?
   ↑ 变体前缀      ↑ 工具    ↑ 色板  ↑ 色阶  ↑ 透明度
```

**为什么必须用正则**：朴素的字符串替换会踩这个坑 ——

```
替换 bg-slate-50 → bg-surface-sunken
则   bg-slate-500 → bg-surface-sunken0    ✗ 灾难
```

同理 `bg-red-50` 会吃掉 `bg-red-50/70` 的前缀。
**先解析成结构，再查表回填，不做子串替换。**

3. 变体前缀原样保留：`hover:bg-slate-100` → `hover:bg-surface-raised`，
   `placeholder:text-slate-400` → `placeholder:text-fg-subtle`
4. 表里查不到的类**报错退出**，不要静默跳过 —— 静默跳过 = 漏网之鱼

### 9.2 执行节奏

**逐文件跑，每跑完一个 build 一次**（8 个文件 → 8 次 build）。
出问题立刻知道是哪个文件，不用二分。

顺序（从少到多，先建立信心）：

| # | 文件 | 处数 |
|---|---|---|
| 1 | `ResizeHandle.tsx` | 3 |
| 2 | `NoSession.tsx` | 12 |
| 3 | `DataPreview.tsx` | 17 |
| 4 | `App.tsx` | 19 |
| 5 | `Uploader.tsx` | 22 |
| 6 | `SessionList.tsx` | 38 |
| 7 | `ThoughtTrail.tsx` | 42 |
| 8 | `ChatPanel.tsx` | 58 |
| | **合计** | **211** |

### 9.3 守卫脚本

新增 `frontend/scripts/check-colors.mjs` + `npm run check:colors`：

扫描 `src/**/*.ts` 和 `src/**/*.tsx`（**不扫 `.css`** —— token 的取值本来就该写在
`index.css` 里，那是它的职责），找出残留的硬编码颜色类，
有就列出 `文件:行号` 并以非 0 退出。

无豁免白名单 —— 迁移完成后应该**一个都不剩**。若确实需要例外（比如未来某个
必须用绝对颜色的地方），在脚本里显式列出并写明理由，不要用模糊规则放过。

**这个脚本有两个用处**：证明迁移做干净了；以后加新组件时防止回退。

---

## 10. 验证

| # | 手段 | 保证 |
|---|---|---|
| 1 | 逐文件 `npm run build`（**显式检查退出码**）| 语法/类型没坏 |
| 2 | `npm run check:colors` 返回 0 | 没有漏网的硬编码 |
| 3 | `pytest backend/tests -q` | 后端没被误改（应仍为 93 passed）|
| 4 | 起服务，浅色/深色各走一遍全部界面 | 视觉没坏 |

**第 4 步的走查清单**（每个界面在两种主题下都要看）：

- [ ] 上传页（含拖拽悬停/激活态）
- [ ] 数据预览（折叠/展开）
- [ ] 会话列表（hover、重命名中、删除确认）
- [ ] 空状态（NoSession）
- [ ] 对话区：用户气泡、答案气泡、三档核验条（青/琥珀）、截断提示
- [ ] 思考链：思考/工具/结果/停止/错误 五种事件色、竖轨、折叠展开
- [ ] 输入框（含 disabled）
- [ ] 侧栏拖拽手柄（hover / focus）
- [ ] 设置面板自身
- [ ] 移动端抽屉 + 遮罩（窄窗口）

---

## 11. 风险与兜底

| 风险 | 缓解 |
|---|---|
| 视觉回归（改漏、改错配色）| 逐文件 build + 守卫脚本 + 两种主题走查清单 |
| 深色下某些组合看不清（对比度）| 走查时留意；必要时调 6.2 的值 |
| 字号缩放连带间距变大导致布局破 | `rem` 等比缩放可接受；破了就退回"只换文字单位" |
| 改坏 master 影响答辩演示 | **开分支 `feat/theme-settings`**；master 保持可演示 |
| 迁移是机械替换，最坏是"不好看"不是"不能用" | 出问题 `git checkout master` 立刻恢复 |

---

## 12. 交付物

| 文件 | 动作 |
|---|---|
| `frontend/src/index.css` | 改：token 体系 + 深浅取值 |
| `frontend/index.html` | 改：防 FOUC 内联脚本 |
| `frontend/src/hooks/useSettings.ts` | **新增**：设置的读/写/应用 |
| `frontend/src/components/SettingsPanel.tsx` | **新增**：齿轮 + 面板 |
| `frontend/src/components/*.tsx`（8 个）| 改：颜色类迁移 |
| `frontend/src/App.tsx` | 改：挂载 SettingsPanel + 侧栏避让 |
| `frontend/scripts/check-colors.mjs` | **新增**：守卫脚本 |
| `frontend/package.json` | 改：加 `check:colors` |
| `docs/开发进度.md` | 改：记一笔 |
| `learning/notes/08-*.md` | 可选：如果讲这一课 |
