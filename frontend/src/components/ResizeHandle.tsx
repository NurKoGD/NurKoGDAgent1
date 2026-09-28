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
 * ⚠️ 两个必须注意的地方（都踩过）：
 *
 * ① **必须 `self-stretch`（或 h-full），高度不能是 auto。**
 *    这个组件是 main（flex 容器）的**直接子元素**，才会被拉伸到满高。
 *    如果外面再套一层普通 div，里层高度会退化成 auto，
 *    而内容又是绝对定位的 —— 结果高度变成 0：
 *      · 可点击区域几乎不存在
 *      · top-1/2 参照的是 0 高度，那根线会跑到顶端并上下溢出
 *    所以这里绝对不能包一层 wrapper。
 *
 * ② **视觉线要细，可点击区域要宽。**
 *    只给 1px 宽的话根本抓不住；但做成 10px 的粗线又难看。
 *    做法：元素本身 1px，里面用绝对定位铺一层左右各外扩 4px 的透明区域。
 *
 * 无障碍：
 *   role="separator" + aria-orientation + tabIndex + 方向键调整 ——
 *   拖拽不能只支持鼠标，否则键盘用户永远改不了宽度。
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
    document.addEventListener('pointercancel', up)
    return () => {
      document.removeEventListener('pointermove', move)
      document.removeEventListener('pointerup', up)
      document.removeEventListener('pointercancel', up)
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
      aria-label="调整侧栏宽度，可用左右方向键"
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
      // 关键：h-full 保证它是满高的。外面**不要**再包 wrapper。
      className="group relative hidden h-full w-px shrink-0 cursor-col-resize bg-surface-muted transition focus:bg-surface-muted-strong lg:block"
    >
      {/* 扩大可点击区域：视觉上 1px，实际左右各外扩 4px（共 9px 宽）。
          它盖在侧栏/对话区边缘各 4px 上，这是通行做法 —— 4px 的干扰可忽略。 */}
      <span className="absolute inset-y-0 -right-1 -left-1" aria-hidden />

      {/* 悬停/聚焦时的那根"抓手"：竖直居中的一小段 */}
      <span
        className="pointer-events-none absolute top-1/2 left-1/2 h-10 w-[3px] -translate-x-1/2 -translate-y-1/2 rounded-full bg-surface-muted-strong opacity-0 transition group-hover:opacity-100 group-focus:opacity-100"
        aria-hidden
      />
    </div>
  )
}
