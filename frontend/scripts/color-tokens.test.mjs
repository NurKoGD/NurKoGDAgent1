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

// ── ⚠️ 不透明度陷阱（终审 I1/I2）─────────────────────────

test('⚠️ 遮罩和发丝环的不透明度是语义的一部分，不能再乘一次', () => {
  // bg-black/20 → bg-scrim/20 会被编译成
  //   color-mix(in oklab, var(--scrim) 20%, transparent)
  // 而 --scrim 自己已经带 alpha（浅 0.2 / 深 0.6）→ 实际 alpha 变成
  // 4% / 12%，移动端抽屉的遮罩等于消失了（原来是实打实的 20% 黑）。
  // ring-black/5 同理：5% 的 --line-subtle 两种主题下都是隐形。
  //
  // 这两个类的不透明度是**语义的一部分**，目标 token 自带 alpha，
  // 所以要按"完整类名含不透明度"精确匹配，整段替换。
  assert.equal(migrate('bg-black/20').out, 'bg-scrim')
  assert.equal(migrate('ring-black/5').out, 'ring-line-subtle')
})

test('普通类的不透明度仍然照常保留（别把上一条修过头）', () => {
  assert.equal(migrate('bg-red-50/70').out, 'bg-danger-soft/70')
  assert.equal(migrate('bg-white/50').out, 'bg-surface/50')
})
