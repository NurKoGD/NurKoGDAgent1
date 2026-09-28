import { test } from 'node:test'
import assert from 'node:assert/strict'

import {
  DEFAULT_SETTINGS,
  FONT_SIZES,
  WIDTHS,
  clampFontSize,
  readSettings,
  resolveTheme,
  safeStorage,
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

// ── ⭐ Review Focus #2 的真实失败路径（终审 C1 补）────────────

test('⚠️ 访问 localStorage 全局就抛时，safeStorage 必须返回 null 而不是崩', () => {
  // 前一组测试注入的是"方法会抛"的对象，走的还是 readSettings 内部的 try ——
  // 那条路径**永远碰不到真实的失败模式**，是给人虚假安全感的测试。
  //
  // 真实世界里，**访问 window.localStorage 这个属性本身**就可能抛
  // SecurityError：Chrome/Edge 的「阻止所有 Cookie / 站点数据」，
  // 以及没有 allow-same-origin 的 sandbox iframe（比如把 demo 嵌进幻灯片）。
  // 那时异常发生在"传参"这一步，readSettings 里的 try 根本轮不到 ——
  // 它会一路冒到 React 的初始化函数，整棵树卸载 → 白屏。
  const hostile = {
    get localStorage() {
      throw new Error('SecurityError: 访问 localStorage 被拒绝')
    },
  }
  assert.equal(safeStorage(hostile), null)
})

test('拿不到 storage 时，读写都不能崩、要用默认值', () => {
  assert.deepEqual(readSettings(null), DEFAULT_SETTINGS)
  assert.doesNotThrow(() => writeSettings(null, DEFAULT_SETTINGS))
})
