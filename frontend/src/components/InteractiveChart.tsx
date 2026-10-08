import * as echarts from 'echarts/core'
import { BarChart, LineChart, PieChart, ScatterChart } from 'echarts/charts'
import {
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  TitleComponent,
  TooltipComponent,
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { Download, Table2, BarChart3 } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import type { ChartSpec } from '../lib/api'
import { buildChartOption, chartTableRows, isChartSpec, type ChartTheme } from '../lib/chartSpec'

echarts.use([
  BarChart,
  LineChart,
  PieChart,
  ScatterChart,
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  TitleComponent,
  TooltipComponent,
  CanvasRenderer,
])

type ChartView = 'chart' | 'table'

interface SelectedPoint {
  series: string
  category: string
  value: string
}

const COLOR_TOKENS = [
  '--info',
  '--ok',
  '--warn',
  '--danger',
  '--event-tool',
  '--event-think',
  '--line-hover',
]

function cssVariable(name: string, fallback: string): string {
  if (typeof window === 'undefined') return fallback
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback
}

function readChartTheme(): ChartTheme {
  return {
    surface: cssVariable('--surface', '#ffffff'),
    fg: cssVariable('--fg', '#334155'),
    fgStrong: cssVariable('--fg-strong', '#0f172a'),
    fgMuted: cssVariable('--fg-muted', '#64748b'),
    line: cssVariable('--line', '#e2e8f0'),
    lineStrong: cssVariable('--line-strong', '#cbd5e1'),
  }
}

function readPalette(): string[] {
  return COLOR_TOKENS.map((name) => cssVariable(name, '')).filter(Boolean)
}

function formatValue(value: unknown, unit?: string | null): string {
  const text = Array.isArray(value) ? value.join(', ') : String(value ?? '')
  return unit ? `${text} ${unit}` : text
}

/**
 * 结构化图表的唯一渲染入口。
 *
 * PNG 仍由后端保留作兼容/降级路径；这里不向后端发送任何交互事件，
 * 所有悬停、点击、缩放、图例和下载都只作用于浏览器中的 ECharts 实例。
 */
export default function InteractiveChart({
  chartId,
  spec,
  imageUrl,
  onLoadError,
}: {
  chartId: string
  spec: ChartSpec
  imageUrl: string
  onLoadError: () => void
}) {
  const containerRef = useRef<HTMLDivElement>(null)
  const chartRef = useRef<echarts.ECharts | null>(null)
  const errorNotifiedRef = useRef(false)
  const onLoadErrorRef = useRef(onLoadError)
  const [view, setView] = useState<ChartView>('chart')
  const [selected, setSelected] = useState<SelectedPoint | null>(null)
  const [theme, setTheme] = useState<ChartTheme>(() => readChartTheme())
  const [palette, setPalette] = useState<string[]>(() => readPalette())
  const rows = useMemo(() => (isChartSpec(spec) ? chartTableRows(spec) : []), [spec])

  useEffect(() => {
    onLoadErrorRef.current = onLoadError
  }, [onLoadError])

  useEffect(() => {
    const root = document.documentElement
    const observer = new MutationObserver(() => {
      setTheme(readChartTheme())
      setPalette(readPalette())
    })
    observer.observe(root, { attributes: true, attributeFilter: ['class', 'style'] })
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    // 数据表视图会把 ECharts 容器从 DOM 中卸载。此时必须先释放旧实例，
    // 切回图表后再针对新容器重新 init；否则 chartRef 会指向已不存在的 DOM。
    if (view !== 'chart') return undefined
    if (!isChartSpec(spec) || !containerRef.current) {
      if (!errorNotifiedRef.current) {
        errorNotifiedRef.current = true
        onLoadErrorRef.current()
      }
      return undefined
    }

    errorNotifiedRef.current = false
    let chart: echarts.ECharts
    try {
      chart = echarts.init(containerRef.current)
    } catch {
      if (!errorNotifiedRef.current) {
        errorNotifiedRef.current = true
        onLoadErrorRef.current()
      }
      return undefined
    }
    chartRef.current = chart

    const handleClick = (params: unknown) => {
      const item = params as { seriesName?: unknown; name?: unknown; value?: unknown }
      setSelected({
        series: String(item.seriesName ?? ''),
        category: String(item.name ?? ''),
        value: formatValue(item.value, spec.unit),
      })
    }
    chart.on('click', handleClick)
    const resizeObserver = new ResizeObserver(() => chart.resize())
    resizeObserver.observe(containerRef.current)

    return () => {
      resizeObserver.disconnect()
      chart.off('click', handleClick)
      chart.dispose()
      chartRef.current = null
    }
  }, [chartId, spec, view])

  useEffect(() => {
    if (view !== 'chart' || !chartRef.current || !isChartSpec(spec)) return
    try {
      chartRef.current.setOption(buildChartOption(spec, palette, theme), true)
    } catch {
      if (!errorNotifiedRef.current) {
        errorNotifiedRef.current = true
        onLoadErrorRef.current()
      }
    }
  }, [palette, spec, theme, view])

  function downloadImage() {
    const chart = chartRef.current
    if (!chart) return
    try {
      const url = chart.getDataURL({
        type: 'png',
        pixelRatio: 2,
        backgroundColor: theme.surface,
      })
      const link = document.createElement('a')
      link.href = url
      link.download = `${spec.title || chartId}.png`
      link.click()
    } catch {
      // 下载失败不应影响结论或让分析页面崩溃。
    }
  }

  const unitLabel = spec.unit ? `（${spec.unit}）` : ''

  return (
    <section className="mt-3 overflow-hidden rounded-xl border border-line bg-surface" aria-label={`${spec.title}图表结果`}>
      <div className="flex flex-wrap items-center gap-2 border-b border-line px-3.5 py-2.5">
        <div className="min-w-0 flex-1">
          <h3 className="truncate text-sm font-medium text-fg-strong">{spec.title}</h3>
          {unitLabel && <p className="text-xs text-fg-muted">单位：{spec.unit}</p>}
        </div>
        <div className="inline-flex rounded-md border border-line-strong p-0.5" role="group" aria-label="图表显示方式">
          <button
            type="button"
            aria-pressed={view === 'chart'}
            onClick={() => setView('chart')}
            className={`inline-flex items-center gap-1 rounded px-2 py-1 text-xs transition ${view === 'chart' ? 'bg-surface-raised text-fg-strong' : 'text-fg-muted hover:bg-surface-sunken'}`}
          >
            <BarChart3 size={13} aria-hidden />
            图表
          </button>
          <button
            type="button"
            aria-pressed={view === 'table'}
            onClick={() => setView('table')}
            className={`inline-flex items-center gap-1 rounded px-2 py-1 text-xs transition ${view === 'table' ? 'bg-surface-raised text-fg-strong' : 'text-fg-muted hover:bg-surface-sunken'}`}
          >
            <Table2 size={13} aria-hidden />
            数据表
          </button>
        </div>
        <button
          type="button"
          onClick={downloadImage}
          className="inline-flex items-center gap-1 rounded-md border border-line-strong px-2 py-1 text-xs text-fg-muted transition hover:bg-surface-sunken hover:text-fg"
          title="下载当前图表为 PNG"
        >
          <Download size={13} aria-hidden />
          下载图片
        </button>
      </div>

      {view === 'chart' ? (
        <>
          <div
            ref={containerRef}
            className="h-72 w-full min-w-0 sm:h-80"
            role="img"
            aria-label={`${spec.title}交互图表，可悬停查看数值，点击数据点查看详情`}
          />
          {selected && (
            <p className="border-t border-line bg-surface-sunken px-3.5 py-2 text-xs text-fg-muted" aria-live="polite">
              已选中：{selected.series && `${selected.series} · `}{selected.category} = {selected.value}
            </p>
          )}
        </>
      ) : (
        <div className="thin-scroll max-w-full overflow-x-auto px-3.5 py-3">
          <table className="w-full border-collapse text-left text-xs" aria-label={`${spec.title}数据表`}>
            <thead>
              <tr>
                <th className="whitespace-nowrap border border-line bg-surface-sunken px-2.5 py-2 font-medium text-fg-strong">分类</th>
                {spec.series.map((series) => (
                  <th key={series.name} className="whitespace-nowrap border border-line bg-surface-sunken px-2.5 py-2 font-medium text-fg-strong">{series.name}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, index) => (
                <tr key={`${String(row.category)}-${index}`}>
                  <td className="whitespace-nowrap border border-line px-2.5 py-2 text-fg">{String(row.category ?? '')}</td>
                  {spec.series.map((series) => (
                    <td key={`${series.name}-${index}`} className="whitespace-nowrap border border-line px-2.5 py-2 tabular-nums text-fg">
                      {formatValue(row[series.name], spec.unit)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* 保留一个可访问的旧图链接，便于排查结构化规格异常时人工查看原始 PNG。 */}
      <a className="sr-only" href={imageUrl}>打开 PNG 图表</a>
    </section>
  )
}
