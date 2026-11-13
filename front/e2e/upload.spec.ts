import { expect, test } from '@playwright/test'

async function makePng(
  page: import('@playwright/test').Page,
  issue: 'valid' | 'dark' | 'cropped' | 'angle' | 'blurry' = 'valid',
): Promise<Buffer> {
  const base64 = await page.evaluate((imageIssue) => {
    const canvas = document.createElement('canvas')
    canvas.width = 800
    canvas.height = 1000
    const context = canvas.getContext('2d')
    if (!context) throw new Error('Canvas is unavailable')
    context.fillStyle = imageIssue === 'dark' ? '#d2d2d2' : '#414e3f'
    context.fillRect(0, 0, canvas.width, canvas.height)
    if (imageIssue === 'angle') {
      context.save()
      context.translate(400, 500)
      context.rotate(15 * Math.PI / 180)
      context.translate(-400, -500)
    }
    context.filter = imageIssue === 'blurry' ? 'blur(4px)' : 'none'
    context.fillStyle = imageIssue === 'dark' ? '#3c3c3c' : '#f5f5f0'
    context.fillRect(imageIssue === 'cropped' ? 0 : 120, 70, imageIssue === 'cropped' ? 680 : 560, 860)
    context.fillStyle = '#23262a'
    for (let line = 0; line < 7; line += 1) {
      context.fillRect(170, 135 + line * 95, 460, 7)
      context.fillRect(170, 152 + line * 95, 370, 3)
    }
    if (imageIssue === 'angle') context.restore()
    return canvas.toDataURL('image/png').split(',')[1]
  }, issue)
  return Buffer.from(base64, 'base64')
}

async function makeReviewScan(page: import('@playwright/test').Page): Promise<Buffer> {
  const base64 = await page.evaluate(() => {
    const canvas = document.createElement('canvas')
    canvas.width = 1200
    canvas.height = 1600
    const context = canvas.getContext('2d')
    if (!context) throw new Error('Canvas is unavailable')
    context.fillStyle = '#414e3f'
    context.fillRect(0, 0, canvas.width, canvas.height)
    context.fillStyle = '#f5f5f0'
    context.fillRect(120, 70, 960, 1460)
    context.fillStyle = '#1d1d1f'
    context.font = '48px sans-serif'
    for (let question = 1; question <= 10; question += 1) {
      context.fillText(`Questão ${question}`, 80, question * 140)
    }
    return canvas.toDataURL('image/png').split(',')[1]
  })
  return Buffer.from(base64, 'base64')
}

test('uploads a mixed batch, replaces a rejected photo, and removes another', async ({ page, request }) => {
  const api = process.env.API_BASE_URL
  const created = await request.post(`${api}/exams`, {
    data: { title: `Triagem E2E ${Date.now()}`, total_questions: 1 },
  })
  expect(created.status()).toBe(201)
  const exam = await created.json() as { id: string; title: string }
  const answerKey = await request.put(`${api}/exams/${exam.id}/answer-key`, {
    data: { questions: [{ question_number: 1, options_count: 4, answer_key: 'A' }] },
  })
  expect(answerKey.status()).toBe(200)
  expect((await request.post(`${api}/exams/${exam.id}/publish`)).status()).toBe(200)

  await page.goto(`/provas/${exam.id}`)
  await expect(page.getByRole('link', { name: 'Enviar fotos' })).toBeVisible()
  await page.getByRole('link', { name: 'Enviar fotos' }).click()
  await expect(page).toHaveURL(new RegExp(`/upload\\?examId=${exam.id}`))
  const goodPng = await makePng(page)
  const darkPng = await makePng(page, 'dark')
  const croppedPng = await makePng(page, 'cropped')
  const angledPng = await makePng(page, 'angle')
  const blurryPng = await makePng(page, 'blurry')
  const transfer = await page.evaluateHandle((base64) => {
    const binary = atob(base64)
    const bytes = Uint8Array.from(binary, (character) => character.charCodeAt(0))
    const dataTransfer = new DataTransfer()
    dataTransfer.items.add(new File([bytes], 'aprovada.png', { type: 'image/png' }))
    return dataTransfer
  }, goodPng.toString('base64'))
  await page.locator('.upload-dropzone').dispatchEvent('drop', { dataTransfer: transfer })
  await page.getByLabel('Selecionar fotos').setInputFiles([
    { name: 'dark.png', mimeType: 'image/png', buffer: darkPng },
    { name: 'cropped.png', mimeType: 'image/png', buffer: croppedPng },
    { name: 'angle.png', mimeType: 'image/png', buffer: angledPng },
    { name: 'blurry.png', mimeType: 'image/png', buffer: blurryPng },
    { name: 'inválida.png', mimeType: 'image/png', buffer: Buffer.from('corrompida') },
  ])
  const identifiers = page.locator('input[aria-label^="Identificador do aluno para"]')
  await identifiers.nth(0).fill('Aluno A')
  await identifiers.nth(1).fill('Aluno B')
  await identifiers.nth(2).fill('Aluno C')
  await identifiers.nth(3).fill('Aluno D')
  await identifiers.nth(4).fill('Aluno E')
  await identifiers.nth(5).fill('Aluno F')
  await page.getByRole('button', { name: 'Enviar lote' }).click()

  const approved = page.getByRole('region', { name: 'Prontas para Correção' })
  const rejected = page.getByRole('region', { name: 'Reprovadas no Quality Gate' })
  await expect(approved).toContainText('Aluno A')
  await expect(rejected).toContainText('Muito escura')
  await expect(rejected).toContainText('Cortada')
  await expect(rejected).toContainText('Ilumine a folha por igual')
  await expect(rejected).toContainText('Inclua a folha inteira')
  await expect(rejected).toContainText('Ângulo ruim')
  await expect(rejected).toContainText('Fotografe de cima, com o celular paralelo à folha.')
  await expect(rejected).toContainText('Danificada ou borrada')
  await expect(rejected).toContainText('Estabilize o celular e foque a câmera na folha.')
  await expect(identifiers).toHaveCount(1)
  await expect(identifiers.first()).toHaveValue('Aluno F')
  await page.reload()
  await expect(rejected).toContainText('Aluno B')

  const darkCard = rejected.locator('article').filter({ hasText: 'Aluno B' })
  const zoomButton = darkCard.getByRole('button', { name: 'Ampliar foto' })
  await zoomButton.focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog', { name: 'Foto de Aluno B' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(zoomButton).toBeFocused()

  await darkCard.getByLabel('Reenviar foto de Aluno B').setInputFiles({
    name: 'nova.png',
    mimeType: 'image/png',
    buffer: goodPng,
  })
  await expect(approved).toContainText('Aluno B')
  await expect(rejected).not.toContainText('Aluno B')

  const croppedCard = rejected.locator('article').filter({ hasText: 'Aluno C' })
  await croppedCard.getByRole('button', { name: 'Excluir', exact: true }).click()
  await page.getByRole('button', { name: 'Confirmar exclusão' }).click()
  await expect(rejected).not.toContainText('Aluno C')
  await expect(page.getByRole('heading', { name: 'Reprovadas no Quality Gate' })).toBeFocused()

  for (const width of [320, 419, 420, 640, 641, 735, 736, 833, 834, 1023, 1024, 1068, 1069, 1440, 1441]) {
    await page.setViewportSize({ width, height: 900 })
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)
    expect(overflow, `Unexpected horizontal overflow at ${width}px`).toBe(false)
  }
})
test('keeps a batch selected and refreshes the list after a lost response', async ({ page, request }) => {
  const api = process.env.API_BASE_URL
  const created = await request.post(`${api}/exams`, {
    data: { title: `Resultado incerto E2E ${Date.now()}`, total_questions: 1 },
  })
  const exam = await created.json() as { id: string }
  await request.put(`${api}/exams/${exam.id}/answer-key`, {
    data: { questions: [{ question_number: 1, options_count: 4, answer_key: 'A' }] },
  })
  await request.post(`${api}/exams/${exam.id}/publish`)
  const png = await makePng(page)
  const existing = await request.post(`${api}/exams/${exam.id}/submissions`, {
    multipart: {
      student_identifier: 'Aluno legado',
      image: { name: 'legado.png', mimeType: 'image/png', buffer: png },
    },
  })
  expect(existing.status()).toBe(201)
  expect((await existing.json()).quality_gate_status).toBe('APPROVED')
  let serverAcceptedRequest = 0
  await page.route('**/api/v1/exams/*/submissions/batch', async (route) => {
    await route.fetch()
    serverAcceptedRequest += 1
    await route.abort('failed')
  })

  await page.goto(`/upload?examId=${exam.id}`)
  await expect(page.getByRole('region', { name: 'Prontas para Correção' })).toContainText('Aluno legado')
  await page.getByLabel('Selecionar fotos').setInputFiles({
    name: 'resultado-incerto.png',
    mimeType: 'image/png',
    buffer: png,
  })
  await page.getByLabel('Identificador do aluno para resultado-incerto.png').fill('Aluno E')
  await page.getByRole('button', { name: 'Enviar lote' }).click()
  await expect(page.getByText(/O servidor pode ter recebido as fotos/)).toBeVisible()
  await expect(page.getByLabel('Identificador do aluno para resultado-incerto.png')).toHaveValue('Aluno E')
  await expect(page.getByRole('button', { name: 'Atualizar lista' })).toBeVisible()
  await page.getByRole('button', { name: 'Atualizar lista' }).click()
  await expect(page.getByRole('region', { name: 'Prontas para Correção' })).toContainText('Aluno E')
  await expect(page.getByRole('button', { name: 'Enviar lote' })).toBeEnabled()
  expect(serverAcceptedRequest).toBe(1)
})

test('grades approved scans and resolves the complete manual review queue', async ({ page, request }) => {
  const api = process.env.API_BASE_URL
  const created = await request.post(`${api}/exams`, {
    data: { title: `Revisão E2E ${Date.now()}`, total_questions: 10 },
  })
  expect(created.status()).toBe(201)
  const exam = await created.json() as { id: string }
  const questions = Array.from({ length: 10 }, (_, index) => ({
    question_number: index + 1,
    options_count: 4,
    answer_key: 'B',
  }))
  expect((await request.put(`${api}/exams/${exam.id}/answer-key`, { data: { questions } })).status()).toBe(200)
  expect((await request.post(`${api}/exams/${exam.id}/publish`)).status()).toBe(200)
  const png = await makeReviewScan(page)
  const upload = await request.post(`${api}/exams/${exam.id}/submissions/batch`, {
    multipart: {
      images: { name: 'review-scan.png', mimeType: 'image/png', buffer: png },
      student_identifiers: 'Aluno revisão',
    },
  })
  expect(upload.status()).toBe(200)
  const submissionId = (await upload.json()).items[0].submission.id as string

  await page.goto(`/upload?examId=${exam.id}`)
  await page.getByRole('button', { name: 'Corrigir fotos aprovadas' }).click()
  await expect(page.getByRole('region', { name: 'Revisão humana pendente' })).toContainText('2 questões')
  await page.getByRole('link', { name: 'Revisar pendências' }).click()
  await expect(page).toHaveURL(new RegExp(`/revisao\\?examId=${exam.id}`))
  await expect(page.getByRole('heading', { name: /Questão/ })).toBeVisible()
  const viewport = page.getByLabel(/Foto\. Use as setas/)
  await expect(viewport.locator('img')).toBeVisible()
  await page.getByRole('button', { name: 'Ampliar foto' }).click()
  const initialTransform = await viewport.locator('img').getAttribute('style')
  await viewport.focus()
  await page.keyboard.press('ArrowDown')
  const pannedTransform = await viewport.locator('img').getAttribute('style')
  expect(pannedTransform).not.toBe(initialTransform)
  await page.getByRole('button', { name: 'Restaurar enquadramento' }).click()

  await page.setViewportSize({ width: 320, height: 900 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false)
  await page.setViewportSize({ width: 833, height: 900 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false)
  await page.setViewportSize({ width: 834, height: 900 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false)

  await page.getByRole('button', { name: 'A', exact: true }).click()
  await page.getByRole('button', { name: 'A', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Revisão concluída' })).toBeVisible()
  const submission = await request.get(`${api}/submissions/${submissionId}`)
  expect(submission.status()).toBe(200)
  const detail = await submission.json() as {
    grading_status: string
    final_grade: number
    answers: { manual_override: string | null; is_uncertain: boolean }[]
  }
  expect(detail.grading_status).toBe('GRADED')
  expect(detail.final_grade).toBe(7)
  expect(detail.answers.filter((answer) => answer.is_uncertain && answer.manual_override).length).toBe(2)
})

test('shows persistent results and an auditable student mirror', async ({ page, request }) => {
  const api = process.env.API_BASE_URL
  const created = await request.post(`${api}/exams`, {
    data: { title: `Resultados E2E ${Date.now()}`, total_questions: 10 },
  })
  expect(created.status()).toBe(201)
  const exam = await created.json() as { id: string }
  const questions = Array.from({ length: 10 }, (_, index) => ({
    question_number: index + 1,
    options_count: 4,
    answer_key: 'A',
  }))
  expect((await request.put(`${api}/exams/${exam.id}/answer-key`, { data: { questions } })).status()).toBe(200)
  expect((await request.post(`${api}/exams/${exam.id}/publish`)).status()).toBe(200)

  const png = await makePng(page)
  const submissionIds: string[] = []
  for (let index = 0; index < 10; index += 1) {
    const uploaded = await request.post(`${api}/exams/${exam.id}/submissions/batch`, {
      multipart: {
        images: { name: `scan-${index}.png`, mimeType: 'image/png', buffer: png },
        student_identifiers: `Aluno ${String(index).padStart(2, '0')}`,
      },
    })
    expect(uploaded.status()).toBe(200)
    const body = await uploaded.json() as { items: { submission: { id: string } }[] }
    submissionIds.push(body.items[0].submission.id)
  }
  const darkPng = await makePng(page, 'dark')
  const rejectedUpload = await request.post(`${api}/exams/${exam.id}/submissions/batch`, {
    multipart: {
      images: { name: 'reprovada.png', mimeType: 'image/png', buffer: darkPng },
      student_identifiers: 'Aluno reprovado',
    },
  })
  expect(rejectedUpload.status()).toBe(200)
  expect((await request.post(`${api}/exams/${exam.id}/grade-batch`)).status()).toBe(200)

  const queueResponse = await request.get(`${api}/exams/${exam.id}/review-queue`)
  const queue = await queueResponse.json() as {
    items: { submission_id: string; questions: { question_number: number }[] }[]
  }
  expect(queue.items.length).toBeGreaterThan(0)
  const reviewedIds = new Set(queue.items.map((item) => item.submission_id))
  for (const item of queue.items) {
    for (const question of item.questions) {
      expect((await request.patch(
        `${api}/submissions/${item.submission_id}/answers/${question.question_number}/resolve`,
        { data: { decision: 'A' } },
      )).status()).toBe(200)
    }
  }

  const reviewedIndex = submissionIds.indexOf([...reviewedIds][0])
  const reviewedName = `Aluno ${String(reviewedIndex).padStart(2, '0')}`
  await page.goto('/resultados')
  await page.getByLabel('Prova publicada').selectOption(exam.id)
  await expect(page).toHaveURL(new RegExp(`/resultados\\?examId=${exam.id}`))
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Resultados por aluno' })).toBeVisible()
  await expect(page.getByText('11', { exact: true })).toBeVisible()
  await expect(
    page.getByRole('row').filter({ hasText: 'Aluno reprovado' }),
  ).toContainText('Foto reprovada')
  const reviewedButton = page.getByRole('button', { name: `Ver espelho de ${reviewedName}` })
  await reviewedButton.focus()
  await page.keyboard.press('Enter')
  const dialog = page.getByRole('dialog', { name: reviewedName })
  await expect(dialog).toBeVisible()
  await expect(dialog.getByText('Revisada manualmente').first()).toBeVisible()
  await expect(dialog.getByRole('img', { name: `Foto da prova de ${reviewedName}` })).toBeVisible()

  for (const width of [320, 833, 834]) {
    await page.setViewportSize({ width, height: 900 })
    expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false)
    const columns = await dialog.locator('.result-detail-layout').evaluate((element) =>
      getComputedStyle(element).gridTemplateColumns.split(' ').length,
    )
    expect(columns).toBe(width < 834 ? 1 : 2)
  }
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  await expect(reviewedButton).toBeFocused()

  await page.getByRole('button', { name: 'Ver espelho de Aluno reprovado' }).click()
  await expect(page.getByRole('dialog', { name: 'Aluno reprovado' })).toContainText('TOO_DARK')
})
