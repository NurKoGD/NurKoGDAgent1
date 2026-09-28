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

// 少数几个类的不透明度是**语义的一部分**，不能和普通类一样处理。
//
// 「遮罩本来就该是半透明的」—— 所以目标 token 自带 alpha。
// 如果按普通规则把 /20 也拼回去，就会变成
//     color-mix(in oklab, var(--scrim) 20%, transparent)
// 而 --scrim 自己已经是 rgb(0 0 0 / 0.2) → 实际 alpha = 0.2 × 20% = 4%，
// 遮罩等于消失。ring-black/5 同理，5% 之后两种主题下都隐形。
//
// 所以这些按**完整类名（含不透明度）**精确匹配，整段替换、不再追加 /NN。
export const EXACT_MAP = {
  'bg-black/20': 'bg-scrim',
  'ring-black/5': 'ring-line-subtle',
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
      // 先按"完整类名含不透明度"精确匹配 —— 见 EXACT_MAP 的说明
      const exact = EXACT_MAP[cls + (opacity ?? '')]
      if (exact) return prefix + exact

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
