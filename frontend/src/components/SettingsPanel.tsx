import { Settings, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

import { FONT_SIZES, WIDTHS, type WidthSetting } from '../lib/appearance'
import { useSettings } from '../hooks/useSettings'
import ModelProfilesPanel from './ModelProfilesPanel'

const THEME_LABELS = [
  { value: 'light', label: '浅色' },
  { value: 'dark', label: '深色' },
  { value: 'system', label: '跟随系统' },
] as const

const WIDTH_LABELS: { value: WidthSetting; label: string }[] = [
  { value: 'narrow', label: '窄' },
  { value: 'normal', label: '标准' },
  { value: 'wide', label: '宽' },
]

/** 分段控件 —— 三选一。 */
function Segmented<T extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: T
  options: readonly { value: T; label: string }[]
  onChange: (v: T) => void
  label: string
}) {
  return (
    <div role="radiogroup" aria-label={label} className="flex gap-1 rounded-lg bg-surface-sunken p-1">
      {options.map((o) => (
        <button
          key={o.value}
          role="radio"
          aria-checked={value === o.value}
          onClick={() => onChange(o.value)}
          className={`flex-1 rounded-md px-2 py-1.5 text-xs transition ${
            value === o.value
              ? 'bg-surface text-fg-strong shadow-sm'
              : 'text-fg-muted hover:text-fg'
          }`}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}

export default function SettingsPanel() {
  const { settings, setTheme, setFontSize, setWidth, reset } = useSettings()
  const [open, setOpen] = useState(false)
  const panelRef = useRef<HTMLDivElement>(null)
  const btnRef = useRef<HTMLButtonElement>(null)

  // Esc 关闭 + 焦点管理
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpen(false)
        btnRef.current?.focus()
      }
    }
    document.addEventListener('keydown', onKey)
    panelRef.current?.focus()
    return () => document.removeEventListener('keydown', onKey)
  }, [open])

  return (
    <div className="fixed bottom-4 left-4 z-40">
      {open && (
        <>
          {/* 点外面关闭 */}
          <div
            className="fixed inset-0"
            onClick={() => setOpen(false)}
            aria-hidden
          />
          <div
            ref={panelRef}
            tabIndex={-1}
            role="dialog"
            aria-label="外观设置"
            className="thin-scroll absolute bottom-12 left-0 w-72 max-w-[calc(100vw-2rem)] max-h-[calc(100vh-6rem)] overflow-y-auto rounded-xl border border-line bg-surface p-4 shadow-xl outline-none"
          >
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-medium text-fg-strong">外观</h2>
              <button
                onClick={() => setOpen(false)}
                aria-label="关闭设置"
                className="grid size-6 place-items-center rounded-md text-fg-subtle transition hover:bg-surface-raised hover:text-fg"
              >
                <X size={14} aria-hidden />
              </button>
            </div>

            <div className="space-y-4">
              <div>
                <p className="mb-1.5 text-xs text-fg-muted">主题</p>
                <Segmented
                  label="主题"
                  value={settings.theme}
                  options={THEME_LABELS}
                  onChange={setTheme}
                />
              </div>

              <div>
                <div className="mb-1.5 flex items-baseline justify-between">
                  <p className="text-xs text-fg-muted">字号</p>
                  <span className="text-xs tabular-nums text-fg-subtle">
                    {settings.fontSize}px
                  </span>
                </div>
                <Segmented
                  label="字号"
                  value={String(settings.fontSize)}
                  options={FONT_SIZES.map((n) => ({
                    value: String(n),
                    label: String(n),
                  }))}
                  onChange={(v) => setFontSize(Number(v))}
                />
              </div>

              <div>
                <p className="mb-1.5 text-xs text-fg-muted">对话区宽度</p>
                <Segmented
                  label="对话区宽度"
                  value={settings.width}
                  options={WIDTH_LABELS}
                  onChange={setWidth}
                />
                <p className="mt-1 text-[0.6875rem] text-fg-subtle">
                  当前 {WIDTHS[settings.width]}
                </p>
              </div>

              <ModelProfilesPanel />
            </div>

            <button
              onClick={reset}
              className="mt-4 w-full rounded-md py-1.5 text-xs text-fg-subtle transition hover:bg-surface-raised hover:text-fg"
            >
              恢复默认
            </button>
          </div>
        </>
      )}

      <button
        ref={btnRef}
        onClick={() => setOpen((v) => !v)}
        aria-label="外观设置"
        aria-expanded={open}
        className="grid size-9 place-items-center rounded-full border border-line bg-surface text-fg-muted shadow-md transition hover:border-line-hover hover:text-fg"
      >
        <Settings size={16} aria-hidden />
      </button>
    </div>
  )
}
