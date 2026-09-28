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
