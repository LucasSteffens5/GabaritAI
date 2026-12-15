export function optionLetters(count: number): string[] {
  return Array.from({ length: Math.max(0, Math.min(26, count)) }, (_, index) => String.fromCharCode(65 + index))
}

export function validStudentId(value: string): boolean {
  return value.trim().length >= 1 && value.trim().length <= 200
}

export function changeOptionCount<T extends { option_count: number; correct_answer: string | null }>(
  question: T,
  optionCount: number,
): T {
  const validAnswers = optionLetters(optionCount)
  return {
    ...question,
    option_count: optionCount,
    correct_answer: validAnswers.includes(question.correct_answer ?? '') ? question.correct_answer : null,
  }
}

export function answerConfirmationMessage(answer: string): string {
  const label = answer === 'BRANCO' ? 'Em branco' : answer === 'ANULADA' ? 'Anulada' : `alternativa ${answer}`
  return `Confirmar ${label} para esta questão? A decisão não pode ser alterada.`
}
