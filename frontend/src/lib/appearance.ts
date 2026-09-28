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
  // ⚠️ 别把这些直接丢给 Number()：`Number(null)` 和 `Number('')` 都等于 **0**，
  //    而且 `Number.isFinite(0)` 是 true。于是"从没设置过"会被当成
  //    "用户选了 0 号字"，钳到 14px —— 而不是回落默认的 15px。
  //    首次访问的用户字体会莫名其妙小一档，而且很难查。
  if (n === null || n === undefined || n === '') return DEFAULT_SETTINGS.fontSize

  const v = typeof n === 'number' ? n : Number(n)
  if (!Number.isFinite(v)) return DEFAULT_SETTINGS.fontSize
  return Math.min(18, Math.max(14, Math.round(v)))
}

/**
 * 拿到 localStorage —— **访问这个属性本身就可能抛**。
 *
 * ⚠️ 这是真实存在的失败模式，不是假想：
 *   · Chrome/Edge 的「阻止所有 Cookie / 站点数据」
 *   · 没有 allow-same-origin 的 sandbox iframe（把 demo 嵌进幻灯片/笔记页）
 * 这两种情况下 `window.localStorage` 这个**属性访问**就抛 SecurityError。
 *
 * 后果很具体：异常发生在"传参"那一步，readSettings 内部的 try 根本轮不到，
 * 它会一路冒到 React 的初始化函数 → 整棵树卸载 → **白屏**。
 *
 * 所以全局访问必须自己包一层。拿不到就返回 null，调用方按"没设置过"处理。
 *
 * 参数可注入只是为了能测 —— 生产代码不传。
 */
export function safeStorage(
  win: { localStorage?: Storage } = globalThis as { localStorage?: Storage },
): Storage | null {
  try {
    return win.localStorage ?? null
  } catch {
    return null
  }
}

/** 读设置。**永远不抛异常** —— 读不到或读坏了就用默认值。 */
export function readSettings(
  storage: Pick<Storage, 'getItem'> | null,
): Settings {
  try {
    if (!storage) return DEFAULT_SETTINGS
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
  storage: Pick<Storage, 'setItem'> | null,
  s: Settings,
): void {
  try {
    if (!storage) return
    storage.setItem('theme', s.theme)
    storage.setItem('fontSize', String(s.fontSize))
    storage.setItem('readingWidth', s.width)
  } catch {
    // 同上：写不进去不影响本次使用
  }
}
