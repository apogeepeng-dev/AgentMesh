import { describe, it, expect } from 'vitest'
import { formatCost, formatLatency, isImageDataUrl } from './format'

describe('formatLatency', () => {
  it('毫秒与秒', () => {
    expect(formatLatency(800)).toBe('800ms')
    expect(formatLatency(3200)).toBe('3.2s')
    expect(formatLatency(null)).toBe('-')
  })
})

describe('formatCost', () => {
  it('四位小数', () => {
    expect(formatCost(0.004)).toBe('$0.0040')
  })
})

describe('isImageDataUrl', () => {
  it('识别 data:image/ 前缀', () => {
    expect(isImageDataUrl('data:image/png;base64,xxx')).toBe(true)
    expect(isImageDataUrl('hello')).toBe(false)
    expect(isImageDataUrl(123)).toBe(false)
  })
})
