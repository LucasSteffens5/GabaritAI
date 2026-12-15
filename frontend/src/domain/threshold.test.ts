import { describe, expect, it } from 'vitest'
import { formatAutomationThreshold } from './threshold'

describe('formatAutomationThreshold', () => {
  it('shows whole percentage values without decimal places', () => {
    expect(formatAutomationThreshold(0.7)).toBe('70%')
  })

  it('preserves fractional percentage values from configuration', () => {
    expect(formatAutomationThreshold(0.705)).toBe('70,5%')
  })
})
