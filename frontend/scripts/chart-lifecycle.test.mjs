import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = fileURLToPath(new URL('..', import.meta.url))
const SOURCE = readFileSync(join(ROOT, 'src/components/InteractiveChart.tsx'), 'utf8')

function effectContaining(fragment) {
  return [...SOURCE.matchAll(/useEffect\(\(\) => \{([\s\S]*?)\n  \}, \[([^\]]*)\]\)/g)]
    .find(([, body]) => body.includes(fragment))
}

test('切回图表时重新创建 ECharts 实例并清理数据表期间的旧实例', () => {
  const initEffect = effectContaining('echarts.init')
  assert.ok(initEffect, '没有找到图表初始化 effect')
  assert.match(initEffect[1], /view\s*!==\s*['"]chart['"]/, '初始化 effect 没有感知当前视图')
  assert.match(initEffect[2], /\bview\b/, '切换图表/数据表不会触发初始化 effect')
  assert.match(initEffect[1], /chart\.dispose\(\)/, '图表 effect 清理时没有释放旧 ECharts 实例')

  const optionEffect = effectContaining('setOption')
  assert.ok(optionEffect, '没有找到图表 option effect')
  assert.match(optionEffect[1], /view\s*!==\s*['"]chart['"]/, 'option effect 仍可能向不可见视图写入实例')
  assert.match(optionEffect[2], /\bview\b/, '切回图表不会重新注入 option')
})
