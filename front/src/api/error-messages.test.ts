import { describe, expect, it } from 'vitest'
import {
  detectionFailureMessage,
  qualityFailureGuidance,
  qualityFailureLabel,
  userFriendlyApiError,
  userFriendlyApiMessage,
} from './error-messages'

describe('userFriendlyApiError', () => {
  it.each([
    ['network', 'Não foi possível conectar ao serviço. Verifique sua conexão e tente novamente.'],
    ['timeout', 'A operação demorou mais que o esperado. Tente novamente.'],
    ['cancelled', 'A operação foi cancelada.'],
    ['invalid-response', 'O serviço enviou uma resposta inesperada. Tente novamente.'],
  ] as const)('translates the %s error into clear Portuguese', (kind, expected) => {
    expect(userFriendlyApiError({ kind, message: 'Failed to fetch' }, 'Falha ao carregar.')).toBe(expected)
  })

  it('translates unsupported image errors instead of showing server text', () => {
    expect(userFriendlyApiError({
      kind: 'http',
      status: 415,
      body: {
        code: 'UNSUPPORTED_IMAGE_TYPE',
        message: 'Unsupported image format',
        details: [],
        request_id: 'request-1',
      },
    }, 'Falha ao enviar a foto.')).toBe('Formato de imagem não aceito. Envie uma foto JPEG ou PNG.')
  })

  it('keeps a clear, contextual Portuguese server message', () => {
    expect(userFriendlyApiError({
      kind: 'http',
      status: 409,
      body: {
        code: 'STATE_CONFLICT',
        message: 'A resposta já foi decidida.',
        details: [],
        request_id: 'request-2',
      },
    }, 'Falha ao salvar.')).toBe('A resposta já foi decidida.')
  })

  it('uses the operation-specific fallback for unknown runtime errors', () => {
    expect(userFriendlyApiError(new Error('ECONNRESET at /internal/db'), 'Não foi possível carregar a prova.'))
      .toBe('Não foi possível carregar a prova.')
  })
})

describe('detectionFailureMessage', () => {
  it('explains the legacy weak or erased mark in plain Portuguese', () => {
    expect(detectionFailureMessage('Marcação muito fraca/rasura'))
      .toBe('A marcação está fraca ou rasurada. Confira a foto e escolha a resposta.')
  })

  it('explains the unreadable alternative column reported in the original failure', () => {
    expect(detectionFailureMessage('As alternativas não estão separadas em uma coluna legível.'))
      .toBe('Não conseguimos separar as alternativas com segurança. Confira se a questão inteira aparece na foto.')
  })

  it('keeps specific readable Portuguese detection reasons', () => {
    expect(detectionFailureMessage('Há marcas em mais de uma alternativa. Confira a imagem e escolha a resposta.'))
      .toBe('Há marcas em mais de uma alternativa. Confira a imagem e escolha a resposta.')
  })

  it.each([
    'RuntimeError: inference failed at /opt/models/stage2/best.pt',
    'RuntimeError: O serviço de leitura falhou.',
    'MODEL_OUTPUT_INVALID',
    '',
    null,
  ])('hides technical and missing detection reasons: %s', (reason) => {
    expect(detectionFailureMessage(reason))
      .toBe('Não conseguimos confirmar a alternativa marcada. Confira a questão na foto e escolha a resposta.')
  })
})

describe('userFriendlyApiMessage', () => {
  it('does not expose a technical or English background processing error', () => {
    expect(userFriendlyApiMessage('INTERNAL_ERROR', 'RuntimeError: O serviço de inferência falhou.', 'A correção falhou.'))
      .toBe('Ocorreu um problema interno durante o processamento. Tente novamente.')
  })

  it('translates unlisted client error statuses instead of returning an English fallback', () => {
    expect(userFriendlyApiMessage(null, null, 'An unexpected error occurred.', 451))
      .toBe('Não foi possível concluir a solicitação. Confira os dados e tente novamente.')
  })

  it('translates an unavailable server response even when its body is unreadable', () => {
    expect(userFriendlyApiError({ kind: 'http', status: 503, body: null }, 'Falha ao carregar.'))
      .toBe('O servidor encontrou um problema ao processar a solicitação. Tente novamente em instantes.')
  })

  it('uses a readable fallback for an unknown machine code', () => {
    expect(userFriendlyApiMessage('NEW_MACHINE_CODE', 'unexpected worker failure', 'Falha ao processar.'))
      .toBe('Falha ao processar.')
  })

  it('translates unsupported operations and request timeouts', () => {
    expect(userFriendlyApiMessage('HTTP_ERROR', 'Method Not Allowed', 'Não foi possível salvar.', 405))
      .toBe('Esta operação não está disponível neste momento. Confira a ação e tente novamente.')
    expect(userFriendlyApiMessage(null, 'Request Timeout', 'A correção demorou demais.', 408))
      .toBe('A solicitação demorou mais que o esperado. Tente novamente.')
  })
})

describe('qualityFailureLabel', () => {
  it('translates every known quality code and hides unknown codes', () => {
    expect(qualityFailureLabel('BAD_ANGLE')).toBe('Ângulo ruim')
    expect(qualityFailureLabel('CROPPED')).toBe('Cortada')
    expect(qualityFailureLabel('DAMAGED_OR_BLURRY')).toBe('Danificada ou borrada')
    expect(qualityFailureLabel('TOO_DARK')).toBe('Muito escura')
    expect(qualityFailureLabel('NEW_MACHINE_CODE')).toBe('Não foi possível avaliar a qualidade da foto')
    expect(qualityFailureGuidance(['NEW_MACHINE_CODE']))
      .toBe('Envie uma foto nítida, bem iluminada e com a folha inteira visível.')
  })
})
