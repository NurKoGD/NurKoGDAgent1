// 样式守卫 —— 盯的是 check-colors 抓不到的那几类问题。
//
// check-colors 只扫 .ts/.tsx 里的**颜色类名**。它抓不到：
//   · index.css 里组件样式用的裸十六进制（深色下 skeleton 会亮成一块白）
//   · 写死的 px 字号（字号设置对它们完全无效）
//   · 配色之间的对比度不达标（深色下危险按钮的文字会糊）
// 这三条都是终审从缝里挑出来的，各配一条守卫，免得以后再漏。

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = fileURLToPath(new URL('..', import.meta.url))
const SRC = join(ROOT, 'src')
const CSS = readFileSync(join(SRC, 'index.css'), 'utf8')

const LIGHT_BLOCK = /:root,\s*\n:root\.light \{([\s\S]*?)\n\}/
const DARK_BLOCK = /:root\.dark \{([\s\S]*?)\n\}/

function walk(dir) {
  const out = []
  for (const name of readdirSync(dir)) {
    const full = join(dir, name)
    if (statSync(full).isDirectory()) out.push(...walk(full))
    else if (/\.(ts|tsx)$/.test(name)) out.push(full)
  }
  return out
}

/** 把 `--name: value;` 解析成 map。 */
function parseVars(body) {
  const out = {}
  for (const m of body.matchAll(/(--[a-z-]+):\s*([^;]+);/g)) out[m[1]] = m[2].trim()
  return out
}

/** WCAG 相对亮度。 */
function luminance(hex) {
  const [r, g, b] = hex
    .replace('#', '')
    .match(/../g)
    .map((h) => parseInt(h, 16) / 255)
    .map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

/** WCAG 对比度。 */
function contrast(fg, bg) {
  const a = luminance(fg)
  const b = luminance(bg)
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
}

// ── I3：index.css 里的裸颜色 ─────────────────────────────

test('index.css 除 token 取值块外，不该出现裸颜色', () => {
  // 组件样式借住在 index.css 里（.skeleton / .thin-scroll 这些），
  // 它们也必须走 token —— 否则深色模式下就是一块白。
  // 只有两个 token 取值块里允许写十六进制，那是定义值的地方。
  // 先剥掉注释 —— 注释里为了解释设计提到十六进制是合理的，不该算违规
  const stripped = CSS
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(LIGHT_BLOCK, '')
    .replace(DARK_BLOCK, '')
  const hits = [...stripped.matchAll(/#[0-9a-fA-F]{3,8}\b|rgba?\(/g)].map((m) => m[0])
  const lines = stripped
    .split('\n')
    .map((l, i) => [i + 1, l])
    .filter(([, l]) => /#[0-9a-fA-F]{3,8}\b|rgba?\(/.test(l))
    .map(([n, l]) => `  ${n}: ${l.trim()}`)
  assert.deepEqual(hits, [], `这些裸颜色要改成 token：\n${lines.join('\n')}`)
})

// ── I4：写死的 px 字号 ───────────────────────────────────

test('字号必须用 rem —— px 写死的不会跟随「字号」设置', () => {
  // 字号设置只驱动 rem。text-[13px] 这类是完全不动的。
  // 后果正落在本功能的卖点上：投影场景最需要放大的
  // 思考链代码块和侧栏标题，恰恰是写死的那些。
  const hits = []
  for (const file of walk(SRC)) {
    readFileSync(file, 'utf8')
      .split('\n')
      .forEach((line, i) => {
        for (const m of line.matchAll(/text-\[\d+(?:\.\d+)?px\]/g)) {
          hits.push(`${relative(ROOT, file).replaceAll('\\', '/')}:${i + 1}  ${m[0]}`)
        }
      })
  }
  assert.deepEqual(hits, [], `这些字号改成 rem（如 text-[0.8125rem]）或语义档（text-xs）：\n  ${hits.join('\n  ')}`)
})

// ── I5：实心块上的文字对比度 ─────────────────────────────

test('实心块上的文字对比度要达到 WCAG AA（4.5:1）', () => {
  // 深色模式的反色机制有个陷阱：--on-emphasis 会翻成深色（#0f172a），
  // 而 --danger-emphasis 两套都是中等亮度红 → 深色下变成"深字压中红"，
  // 只有 3.70:1，比浅色还差。所以危险实心块**不能复用**反色 token，
  // 要有自己的 --on-danger-emphasis。
  const light = parseVars(CSS.match(LIGHT_BLOCK)[1])
  const dark = parseVars(CSS.match(DARK_BLOCK)[1])

  const pairs = [
    ['浅色 · 主按钮/用户气泡', light['--on-emphasis'], light['--emphasis']],
    ['深色 · 主按钮/用户气泡', dark['--on-emphasis'], dark['--emphasis']],
    ['浅色 · 删除按钮', light['--on-danger-emphasis'], light['--danger-emphasis']],
    ['深色 · 删除按钮', dark['--on-danger-emphasis'], dark['--danger-emphasis']],
    ['浅色 · 删除按钮 hover', light['--on-danger-emphasis'], light['--danger-emphasis-hover']],
    ['深色 · 删除按钮 hover', dark['--on-danger-emphasis'], dark['--danger-emphasis-hover']],
  ]

  const bad = []
  for (const [name, fg, bg] of pairs) {
    assert.ok(fg && bg, `${name}: token 缺失（fg=${fg} bg=${bg}）`)
    const r = contrast(fg, bg)
    if (r < 4.5) bad.push(`${name}: ${r.toFixed(2)}:1（${fg} on ${bg}）`)
  }
  assert.deepEqual(bad, [], `对比度不达标：\n  ${bad.join('\n  ')}`)
})

// ── Markdown 结论的接线守卫 ───────────────────────────────
//
// ⚠️ 说实话：这个文件测的是"接线还在不在"，**不是"渲染出来好不好看"**。
//    Markdown 实际渲染成什么样子，只能靠眼睛看（react-markdown 是 .tsx，
//    node --test 跑不了 JSX）。写这两条是为了防"有人重构时把插件摘了，
//    表格静默变成一堆竖线"这种没人会立刻发现的退化。

test('结论用的 Markdown 组件必须挂上 remarkGfm，否则表格渲染不出来', () => {
  // ⚠️ 先剥掉注释再判 —— 不然下面那句"不要加 rehype-raw"的**说明**会把自己绊倒。
  //    （这个假阳性是实测踩到的，不是假想。）
  const src = readFileSync(join(SRC, 'components/Markdown.tsx'), 'utf8')
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/^\s*\/\/.*$/gm, '')

  assert.match(src, /remarkPlugins=\{\[remarkGfm\]\}/, 'remarkGfm 没挂上 —— 表格会退化成纯文本')
  // 安全底线：绝不能引入 raw HTML 渲染
  assert.ok(!/rehype-raw|rehypeRaw/.test(src), '加了 raw HTML 渲染 = 把模型输出当代码执行')
})

test('index.css 必须给 Markdown 的元素配好样式', () => {
  // 没有这些规则的话，标题会跟正文一样大、表格没有边框 ——
  // 渲染是"成功"了，但看起来像坏了。
  const need = [
    '.md-body h1', '.md-body h2', '.md-body h3',
    '.md-body ul', '.md-body ol', '.md-body li',
    '.md-body code', '.md-body pre',
    '.md-table-wrap', '.md-body th', '.md-body td',
    '.md-body strong', '.md-body blockquote', '.md-body a',
  ]
  const missing = need.filter((sel) => !CSS.includes(sel))
  assert.deepEqual(missing, [], `缺这些规则：${missing.join(', ')}`)
})

// ── 变量代入三态的接线守卫 ────────────────────────────────
//
// ⚠️ 又一句实话：这测的是"接线还在不在"，**不是"显示对不对"**。
//    ChatPanel 是 .tsx，node --test 跑不了 JSX，实际显示只能靠眼睛看。
//    写它是为了防"有人重构时把降级态删了，用户再也看不到警告"
//    这种没人会立刻发现的静默退化。

test('ChatPanel 必须实现三种状态，且不能再用盾牌图标', () => {
  // 先剥注释 —— JSX 注释里的 /* */ 也会被剥掉，
  // 所以下面那句"这里原本是 ShieldCheck"的**说明文字**不会把自己绊倒。
  const src = readFileSync(join(SRC, 'components/ChatPanel.tsx'), 'utf8')
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/^\s*\/\/.*$/gm, '')

  // 三种状态现在由纯函数 answerStatus() 判定（在 lib/turns.ts，那边有单测），
  // 这里只钉"三种分支都接上了"。
  assert.match(src, /answerStatus\(turn\) === 'substituted'/, '完全代入态没了')
  assert.match(src, /answerStatus\(turn\) === 'degraded'/, '降级说明没了')
  assert.match(src, /answerStatus\(turn\) === 'none'/, '"什么都不显示"的分支没了')
  assert.match(src, /turn\.unverified\.length > 0/, '老核验条没了')
  // 盾牌图标暗示"认证通过"，是过度承诺 —— 必须不在
  assert.ok(!/ShieldCheck/.test(src), 'ShieldCheck 盾牌图标不能再用（那是过度承诺）')
})

test('查看计算证据必须携带当前轮次并只渲染筛选后的 claims', () => {
  const chatPanel = readFileSync(join(SRC, 'components/ChatPanel.tsx'), 'utf8')
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/^\s*\/\/.*$/gm, '')
  const provenancePanel = readFileSync(join(SRC, 'components/ProvenancePanel.tsx'), 'utf8')
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/^\s*\/\/.*$/gm, '')

  assert.match(chatPanel, /onEvidence=\{\(\) => setEvidenceTurn\(t\)\}/, '按钮没有把当前 Turn 交给侧栏')
  assert.match(chatPanel, /claimIds=\{evidenceTurn\.claimIds\}/, '当前轮 claim ID 没有传给侧栏')
  assert.match(chatPanel, /artifactIds=\{evidenceTurn\.evidenceArtifactIds\}/, '旧事件兼容所需 artifact ID 没有传给侧栏')
  assert.match(provenancePanel, /selectProvenanceClaims\(data\.claims, claimIds, artifactIds, data\.claim_evidence\)/, '侧栏没有按本轮证据筛选')
  assert.match(provenancePanel, /selectedClaims\.map\(\(claim\)/, '侧栏仍可能直接渲染全会话 claims')
})

test('数据预览默认只显示摘要，详细检查使用可关闭弹窗', () => {
  const src = readFileSync(join(SRC, 'components/DataPreview.tsx'), 'utf8')
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/^\s*\/\/.*$/gm, '')

  assert.match(src, /role="dialog"/, '数据检查没有 dialog 语义')
  assert.match(src, /aria-modal="true"/, '数据检查弹窗没有声明模态状态')
  assert.match(src, /event\.key === 'Escape'/, '数据检查弹窗没有 Escape 关闭')
  assert.match(src, /event\.target === event\.currentTarget/, '点击遮罩不会关闭数据检查')
  assert.match(src, /查看数据详情/, '底部摘要没有打开详情的入口')
  assert.match(src, /setDialogOpen\(true\)/, '底部摘要没有打开弹窗状态')
  assert.match(src, /数据样例/, '弹窗没有数据样例区域')
})

test('新对话推荐问题必须根据当前数据集 schema 动态生成', () => {
  const chatPanel = readFileSync(join(SRC, 'components/ChatPanel.tsx'), 'utf8')
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/^\s*\/\/.*$/gm, '')
  const app = readFileSync(join(SRC, 'App.tsx'), 'utf8')
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/^\s*\/\/.*$/gm, '')

  assert.match(chatPanel, /buildQuestionSuggestions\(schema\)/, '空状态没有根据 schema 生成推荐问题')
  assert.doesNotMatch(chatPanel, /const\s+EXAMPLES\s*=/, 'ChatPanel 仍保留写死的推荐问题常量')
  assert.match(app, /<ChatPanel[\s\S]*schema=\{[^}]*dataset\.schema/, 'App 没有把当前数据集 schema 传给 ChatPanel')
})
