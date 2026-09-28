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
