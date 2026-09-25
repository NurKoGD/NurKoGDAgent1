import { useCallback, useEffect, useRef } from 'react'

interface Props {
  width: number
  onWidth: (w: number) => void
  min?: number
  max?: number
}

/**
 * 侧栏的拖拽调整手柄。
 *
 * 无障碍考虑（不能只支持鼠标拖）：
 *   · role="separator" + aria-orientation —— 屏幕阅读器知道这是什么
 *   · tabIndex=0 —— 键盘能聚焦到
 *   · 左右方向键调整宽度 —— 键盘用户也能改
 *   · aria-valuenow/min/max —— 报出当前宽度
 */
export default function ResizeHandle({ width, onWidth, min = 180, max = 420 }: Props) {
  const dragging = useRef(false)
  const startX = useRef(0)
  const startW = useRef(width)

  const clamp = useCallback((w: number) => Math.min(max, Math.max(min, w)), [min, max])

  // 用 pointer 事件而不是 mouse 事件 —— 触屏和手写笔也能用
  useEffect(() => {
    function move(e: PointerEvent) {
      if (!dragging.current) return
      onWidth(clamp(startW.current + e.clientX - startX.current))
    }
    function up() {
      if (!dragging.current) return
      dragging.current = false
      document.body.style.cursor = ''
      document.body.style.userSelect = ''
    }
    document.addEventListener('pointermove', move)
    document.addEventListener('pointerup', up)
    return () => {
      document.removeEventListener('pointermove', move)
      document.removeEventListener('pointerup', up)
    }
  }, [clamp, onWidth])

  function down(e: React.PointerEvent) {
    dragging.current = true
    startX.current = e.clientX
    startW.current = width
    // 拖拽时锁住光标和选中状态，否则会选中文字、光标乱跳
    document.body.style.cursor = 'col-resize'
    document.body.style.userSelect = 'none'
    e.preventDefault()
  }

  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label="调整侧栏宽度"
      aria-valuenow={width}
      aria-valuemin={min}
      aria-valuemax={max}
      tabIndex={0}
      onPointerDown={down}
      onKeyDown={(e) => {
        if (e.key === 'ArrowLeft') {
          e.preventDefault()
          onWidth(clamp(width - 16))
        }
        if (e.key === 'ArrowRight') {
          e.preventDefault()
          onWidth(clamp(width + 16))
        }
      }}
      className="group relative w-1 shrink-0 cursor-col-resize bg-transparent transition hover:bg-slate-200 focus:bg-slate-300"
    >
      {/* 视觉提示：中间一条细线，悬停时变明显 */}
      <span
        className="absolute top-1/2 left-1/2 h-8 w-0.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-slate-300 transition group-hover:bg-slate-500 group-focus:bg-slate-600"
        aria-hidden
      />
    </div>
  )
}
