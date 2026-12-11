import type { ApiClientError } from './client'

const messagesByCode: Record<string, string> = {
  DEPENDENCY_UNAVAILABLE: 'Um serviço necessário está indisponível no momento. Tente novamente em instantes.',
  GRADING_FAILED: 'A correção automática não foi concluída. Revise o serviço e tente novamente.',
  HTTP_ERROR: 'Esta operação não está disponível neste momento. Confira a ação e tente novamente.',
  INTERNAL_ERROR: 'Ocorreu um problema interno durante o processamento. Tente novamente.',
  NOT_FOUND: 'O item solicitado não foi encontrado. Atualize a página e tente novamente.',
  STATE_CONFLICT: 'Esta informação mudou ou não permite essa operação. Atualize a página e confira o estado atual.',
  UNSUPPORTED_IMAGE_TYPE: 'Formato de imagem não aceito. Envie uma foto JPEG ou PNG.',
  UNSUPPORTED_MEDIA_TYPE: 'O formato enviado não é aceito. Confira o arquivo e tente novamente.',
  UPLOAD_TOO_LARGE: 'O arquivo excede o limite de tamanho permitido. Reduza a imagem e tente novamente.',
  VALIDATION_ERROR: 'Não foi possível validar os dados enviados. Confira os campos e o arquivo.',
}

const messagesByStatus: Record<number, string> = {
  400: 'Não foi possível concluir a solicitação. Confira os dados e tente novamente.',
  401: 'Sua sessão expirou. Entre novamente para continuar.',
  403: 'Você não tem permissão para realizar esta ação.',
  404: 'O item solicitado não foi encontrado. Atualize a página e tente novamente.',
  405: 'Esta operação não está disponível neste momento. Confira a ação e tente novamente.',
  408: 'A solicitação demorou mais que o esperado. Tente novamente.',
  409: 'Esta informação mudou ou não permite essa operação. Atualize a página e confira o estado atual.',
  413: 'O arquivo excede o limite de tamanho permitido. Reduza a imagem e tente novamente.',
  415: 'O formato enviado não é aceito. Confira o arquivo e tente novamente.',
  422: 'Não foi possível validar os dados enviados. Confira os campos e o arquivo.',
  429: 'Muitas solicitações foram feitas em pouco tempo. Aguarde um instante e tente novamente.',
}

const qualityReasonLabels: Record<string, string> = {
  BAD_ANGLE: 'Ângulo ruim',
  CROPPED: 'Cortada',
  DAMAGED_OR_BLURRY: 'Danificada ou borrada',
  TOO_DARK: 'Muito escura',
}

const qualityReasonGuidance: Record<string, string> = {
  BAD_ANGLE: 'Fotografe de cima, com o celular paralelo à folha.',
  CROPPED: 'Inclua a folha inteira, com os quatro cantos e uma margem visível.',
  DAMAGED_OR_BLURRY: 'Estabilize o celular e foque a câmera na folha.',
  TOO_DARK: 'Ilumine a folha por igual e evite sombras sobre as respostas.',
}

const legacyDetectionReasons: Record<string, string> = {
  'as alternativas não estão separadas em uma coluna legível.':
    'Não conseguimos separar as alternativas com segurança. Confira se a questão inteira aparece na foto.',
  'leitura ambígua': 'A leitura da resposta ficou ambígua. Confira a foto e escolha a resposta.',
  'baixa confiança': 'A leitura da resposta ficou pouco nítida. Confira a foto e escolha a resposta.',
  'marcação muito fraca/rasura': 'A marcação está fraca ou rasurada. Confira a foto e escolha a resposta.',
}

const genericDetectionFailure =
  'Não conseguimos confirmar a alternativa marcada. Confira a questão na foto e escolha a resposta.'

function isReadablePortugueseMessage(message: string): boolean {
  const normalized = message.trim()
  if (!normalized || normalized.length > 240 || /[\r\n]/.test(normalized)) return false
  if (/traceback|stack trace|exception|errno| at [\w$]+\s*\(|[A-Z]:\\|\/(?:usr|var|opt)\//i.test(normalized)) return false
  if (/\b[\w.]+(?:error|exception)\b|\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b/i.test(normalized)) return false
  return /[ãõçáéíóúâêô]/i.test(normalized)
    || /\b(não|prova|foto|imagem|resposta|envio|questão|gabarito|correção|revisão|serviço|arquivo|opção|alternativa|indisponível|conexão|limite|solicitação|tente|inválid[oa]|permitid[oa]|publicad[oa]|informe|decisão|marcação|leitura|ambígu[oa]|aluno|necessário)\b/i.test(normalized)
}

export function detectionFailureMessage(reason: string | null | undefined): string {
  const normalized = reason?.trim()
  if (!normalized) return genericDetectionFailure

  const legacyMessage = legacyDetectionReasons[normalized.toLocaleLowerCase('pt-BR')]
  if (legacyMessage) return legacyMessage
  return isReadablePortugueseMessage(normalized) ? normalized : genericDetectionFailure
}

export function userFriendlyApiMessage(
  code: string | null | undefined,
  message: string | null | undefined,
  fallback: string,
  status?: number,
): string {
  if (message && isReadablePortugueseMessage(message)) return message.trim()
  if (code && messagesByCode[code]) return messagesByCode[code]
  if (status !== undefined && messagesByStatus[status]) return messagesByStatus[status]
  if (status !== undefined && status >= 400 && status < 500) {
    return 'Não foi possível concluir a solicitação. Confira os dados e tente novamente.'
  }
  if (status !== undefined && status >= 500) {
    return 'O servidor encontrou um problema ao processar a solicitação. Tente novamente em instantes.'
  }
  return fallback
}

export function userFriendlyApiError(error: unknown, fallback: string): string {
  if (!error || typeof error !== 'object' || !('kind' in error)) return fallback
  const apiError = error as ApiClientError
  if (apiError.kind === 'http') {
    return userFriendlyApiMessage(
      apiError.body?.code,
      apiError.body?.message,
      fallback,
      apiError.status,
    )
  }
  switch (apiError.kind) {
    case 'network':
      return 'Não foi possível conectar ao serviço. Verifique sua conexão e tente novamente.'
    case 'timeout':
      return 'A operação demorou mais que o esperado. Tente novamente.'
    case 'cancelled':
      return 'A operação foi cancelada.'
    case 'invalid-response':
      return 'O serviço enviou uma resposta inesperada. Tente novamente.'
    default:
      return fallback
  }
}

export function qualityFailureLabel(reason: string): string {
  return qualityReasonLabels[reason] ?? 'Não foi possível avaliar a qualidade da foto'
}

export function qualityFailureGuidance(reasons: readonly string[]): string {
  const guidance = [...new Set(reasons.map((reason) => qualityReasonGuidance[reason]).filter(Boolean))]
  return guidance.length
    ? guidance.join(' ')
    : 'Envie uma foto nítida, bem iluminada e com a folha inteira visível.'
}
