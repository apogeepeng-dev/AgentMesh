import { useCallback, useEffect, useRef, useState, type RefObject } from 'react'

const BOTTOM_THRESHOLD = 80

/**
 * 让滚动容器“粘”在底部：
 * - 用户本来就在底部 → 新内容到达时自动跟随；
 * - 用户主动往上翻 → 停止自动滚动，避免打断阅读；
 * - 用户滚回底部 → 恢复自动跟随。
 *
 * `signal` 是内容版本（messages / events），每次变化后检查一次是否需要滚到底。
 */
export function useStickToBottom<T extends HTMLElement>(
  ref: RefObject<T>,
  signal: unknown,
) {
  const [stuck, setStuck] = useState(true)
  const stuckRef = useRef(true)

  const updateStuck = useCallback(() => {
    const element = ref.current
    if (!element) return
    const next =
      element.scrollHeight - element.scrollTop - element.clientHeight <=
      BOTTOM_THRESHOLD
    stuckRef.current = next
    setStuck(next)
  }, [ref])

  useEffect(() => {
    const element = ref.current
    if (!element) return
    updateStuck()
    element.addEventListener('scroll', updateStuck, { passive: true })
    return () => element.removeEventListener('scroll', updateStuck)
  }, [ref, updateStuck])

  useEffect(() => {
    const element = ref.current
    if (!element || !stuckRef.current) return
    // 等 DOM 布局完成后再滚，否则 scrollHeight 还是旧值
    const frame = requestAnimationFrame(() => {
      element.scrollTop = element.scrollHeight
    })
    return () => cancelAnimationFrame(frame)
  }, [ref, signal])

  const scrollToBottom = useCallback(() => {
    const element = ref.current
    if (!element) return
    element.scrollTo({ top: element.scrollHeight, behavior: 'smooth' })
    stuckRef.current = true
    setStuck(true)
  }, [ref])

  return { stuck, scrollToBottom }
}
