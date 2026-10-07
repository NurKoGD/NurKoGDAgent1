import { useCallback, useEffect, useMemo, useState } from 'react'
import { chartUrl, getChartSpec, type ChartSpec } from '../lib/api'
import { isChartSpec } from '../lib/chartSpec'
import InteractiveChart from './InteractiveChart'

type ChartState =
  | { id: string; status: 'loading' }
  | { id: string; status: 'interactive'; spec: ChartSpec }
  | { id: string; status: 'image' }
  | { id: string; status: 'error'; message: string }

function isNotFound(error: unknown): boolean {
  return error instanceof Error && /^404\b/.test(error.message)
}

function ChartImage({
  id,
  onError,
}: {
  id: string
  onError: () => void
}) {
  return (
    <div className="mt-3 overflow-hidden rounded-xl border border-line bg-surface">
      <div className="flex items-center justify-between border-b border-line px-3.5 py-2.5">
        <span className="text-sm font-medium text-fg-strong">图表</span>
        <a
          href={chartUrl(id)}
          target="_blank"
          rel="noreferrer"
          className="text-xs text-info hover:underline"
        >
          在新窗口打开 PNG ↗
        </a>
      </div>
      <div className="overflow-x-auto p-2.5">
        <img
          src={chartUrl(id)}
          alt="分析图表"
          onError={onError}
          className="mx-auto max-h-[32rem] max-w-full rounded-lg border border-line bg-paper object-contain"
        />
      </div>
    </div>
  )
}

function LoadingChart({ id }: { id: string }) {
  return (
    <div className="mt-3 rounded-xl border border-line bg-surface p-3.5" aria-busy="true" aria-label={`正在载入图表 ${id}`}>
      <div className="skeleton h-4 w-32 rounded" />
      <div className="skeleton mt-3 h-64 w-full rounded-lg" />
    </div>
  )
}

function ErrorChart({ message }: { message: string }) {
  return (
    <div role="alert" className="mt-3 rounded-xl border border-danger-line bg-danger-soft px-3.5 py-3 text-xs text-danger-strong">
      图表无法显示：{message}
    </div>
  )
}

function ChartItem({
  chart,
  onInteractiveError,
  onImageError,
}: {
  chart: ChartState
  onInteractiveError: () => void
  onImageError: () => void
}) {
  if (chart.status === 'loading') return <LoadingChart id={chart.id} />
  if (chart.status === 'error') return <ErrorChart message={chart.message} />
  if (chart.status === 'image') return <ChartImage id={chart.id} onError={onImageError} />
  return (
    <InteractiveChart
      chartId={chart.id}
      spec={chart.spec}
      imageUrl={chartUrl(chart.id)}
      onLoadError={onInteractiveError}
    />
  )
}

/**
 * 结论区的图表容器。
 *
 * 每个图表独立加载，单张规格异常不会阻塞自然语言结论或其它图表；
 * 规格接口 404 时自动回退为历史 PNG。
 */
export default function ChartResultCard({ chartIds }: { chartIds: string[] }) {
  const key = useMemo(() => chartIds.join('\u0000'), [chartIds])
  const [charts, setCharts] = useState<ChartState[]>(() => chartIds.map((id) => ({ id, status: 'loading' })))

  useEffect(() => {
    let cancelled = false
    const initial = chartIds.map((id) => ({ id, status: 'loading' as const }))
    setCharts(initial)

    for (const id of chartIds) {
      getChartSpec(id)
        .then((response) => {
          if (cancelled) return
          if (!isChartSpec(response.spec)) {
            setCharts((current) => current.map((item) => item.id === id
              ? { id, status: 'error', message: '结构化图表数据格式无效' }
              : item))
            return
          }
          setCharts((current) => current.map((item) => item.id === id
            ? { id, status: 'interactive', spec: response.spec }
            : item))
        })
        .catch((error: unknown) => {
          if (cancelled) return
          if (isNotFound(error)) {
            setCharts((current) => current.map((item) => item.id === id
              ? { id, status: 'image' }
              : item))
          } else {
            setCharts((current) => current.map((item) => item.id === id
              ? { id, status: 'error', message: '结构化图表接口请求失败' }
              : item))
          }
        })
    }

    return () => {
      cancelled = true
    }
  }, [key])

  const setError = useCallback((id: string) => {
    setCharts((current) => current.map((item) => item.id === id
      ? { id, status: 'image' }
      : item))
  }, [])

  const setImageError = useCallback((id: string) => {
    setCharts((current) => current.map((item) => item.id === id
      ? { id, status: 'error', message: 'PNG 图表文件也无法加载' }
      : item))
  }, [])

  if (chartIds.length === 0) return null
  const primary = charts[0]
  const extras = charts.slice(1)

  return (
    <section className="mt-3" aria-label="分析图表结果">
      {primary && (
        <ChartItem
          chart={primary}
          onInteractiveError={() => setError(primary.id)}
          onImageError={() => setImageError(primary.id)}
        />
      )}
      {extras.length > 0 && (
        <details className="mt-3 rounded-xl border border-line bg-surface">
          <summary className="px-3.5 py-2.5 text-xs text-fg-muted">
            还有 {extras.length} 张图表
          </summary>
          <div className="border-t border-line px-3.5 pb-3.5">
            {extras.map((chart) => (
              <ChartItem
                key={chart.id}
                chart={chart}
                onInteractiveError={() => setError(chart.id)}
                onImageError={() => setImageError(chart.id)}
              />
            ))}
          </div>
        </details>
      )}
    </section>
  )
}
