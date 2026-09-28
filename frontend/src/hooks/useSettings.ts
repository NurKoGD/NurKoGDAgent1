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
