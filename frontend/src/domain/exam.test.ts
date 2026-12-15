import { describe, expect, it } from 'vitest'
import { answerConfirmationMessage, changeOptionCount, optionLetters, validStudentId } from './exam'
import { canApprovePhoto, hasValidApprovalDetails } from './quality'

describe('exam helpers', () => {
  it('shows only the alternatives allowed by each question', () => {
    expect(optionLetters(5)).toEqual(['A', 'B', 'C', 'D', 'E'])
  })

  it('accepts student identifiers after trimming the outside spaces', () => {
    expect(validStudentId('  AL-07  ')).toBe(true)
    expect(validStudentId('   ')).toBe(false)
  })

  it('clears a correct answer removed by reducing the option count', () => {
    expect(changeOptionCount({ option_count: 5, correct_answer: 'E' }, 4)).toEqual({
      option_count: 4,
      correct_answer: null,
    })
  })

  it('warns that a final answer decision cannot be changed', () => {
    expect(answerConfirmationMessage('B')).toContain('não pode ser alterada')
  })

  it('shows the approval action only for refused photos', () => {
    expect(canApprovePhoto('recusado')).toBe(true)
    expect(canApprovePhoto('na_fila')).toBe(false)
    expect(canApprovePhoto('corrigido')).toBe(false)
  })

  it('requires a responsible person and a reason before approval', () => {
    expect(hasValidApprovalDetails(' Ana ', ' Conferi a imagem ')).toBe(true)
    expect(hasValidApprovalDetails(' ', 'Conferi a imagem')).toBe(false)
    expect(hasValidApprovalDetails('Ana', 'curta')).toBe(false)
  })
})
