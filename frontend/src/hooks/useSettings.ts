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
  safeStorage,
  writeSettings,
} from '../lib/appearance'

/** 把设置写进 DOM：<html> 的主题类 + 两个 CSS 变量。 */
function applyToDom(s: Settings, systemPrefersDark: boolean): void {
  const root = document.documentElement
  const actual = resolveTheme(s.theme, systemPrefersDark)

  // ⚠️ 浅色也显式加类，不要"浅色就不加"。
  // 理由：`:root, :root.light` 是同一组取值，两者同特异性，靠**源码顺序**决胜。
  // 只加 dark 的话，将来任何人在 index.css 里补一条 `:root.light` 的例外规则，
  // "系统深色 + 手动选浅色"就会静默失效。两个类都显式设，这个坑不存在。
  root.classList.toggle('dark', actual === 'dark')
  root.classList.toggle('light', actual === 'light')

  root.style.setProperty('--app-font-size', `${s.fontSize}px`)
  root.style.setProperty('--reading-width', WIDTHS[s.width])
}

export function useSettings() {
  // ⚠️ 不要直接写 readSettings(localStorage) ——
  //    `localStorage` 这个**属性访问**本身就可能抛 SecurityError，
  //    而那一刻还在 useState 的初始化函数里，异常会冒穿整棵 React 树 → 白屏。
  //    safeStorage() 把访问包进 try，拿不到就返回 null（按"没设置过"处理）。
  const [settings, setSettings] = useState<Settings>(() =>
    readSettings(safeStorage()),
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
      writeSettings(safeStorage(), next)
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
