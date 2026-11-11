import { expect, test } from '@playwright/test'

test('navigates through the shell and renders exams returned by the API', async ({ page, request }) => {
  const examTitle = `Prova E2E sintética ${Date.now()}`
  const seededExam = await request.post(`${process.env.API_BASE_URL}/exams`, {
    data: { title: examTitle, total_questions: 3, default_options_count: 4 },
  })
  expect(seededExam.status()).toBe(201)

  await page.goto('/')
  await expect(page).toHaveURL(/\/provas$/)
  await expect(page.getByRole('heading', { name: 'Provas', level: 1 })).toBeVisible()
  await expect(page.getByRole('heading', { name: examTitle })).toBeVisible({ timeout: 15_000 })
  await expect(page.getByText('3 questões').first()).toBeVisible()

  await page.getByRole('link', { name: examTitle }).click()
  await expect(page.getByRole('heading', { name: examTitle })).toBeVisible()

  await page.getByRole('link', { name: 'Novo Gabarito' }).first().click()
  await expect(page.getByRole('heading', { name: 'Nova prova' })).toBeVisible()
  await expect(page).toHaveTitle('Nova Prova | GabaritAI')
})

test('creates, configures, saves, and publishes an answer key', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 900 })
  await page.goto('/provas/novo')
  await page.getByLabel('Título da prova').fill('Prova de Biologia E2E')
  await page.getByLabel('Total de questões').fill('2')
  await page.getByRole('button', { name: 'Criar prova' }).click()

  await expect(page.getByRole('heading', { name: 'Prova de Biologia E2E' })).toBeVisible()
  await page.locator('select[name="options-1"]').selectOption('26')
  const firstQuestion = page.getByRole('radiogroup', { name: 'Resposta da questão 1' })
  await firstQuestion.getByRole('radio', { name: 'Questão 1, alternativa A' }).focus()
  await page.keyboard.press('ArrowRight')
  await expect(firstQuestion.getByRole('radio', { name: 'Questão 1, alternativa B' })).toBeChecked()
  await expect(page.getByRole('status')).toContainText('Questão 1, alternativa B selecionada.')
  await page.locator('.answer-question').nth(0).locator('.answer-bubble').last().click()
  await page.locator('.answer-question').nth(1).locator('.answer-bubble').nth(2).click()
  for (const width of [320, 419, 420, 640, 641, 735, 736, 833, 834, 1023, 1024, 1068, 1069, 1440, 1441]) {
    await page.setViewportSize({ width, height: 900 })
    const hasHorizontalOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)
    expect(hasHorizontalOverflow, `unexpected editor overflow at ${width}px`).toBe(false)
  }
  await page.setViewportSize({ width: 320, height: 900 })
  const bubbleBounds = await page.locator('.answer-question').first().locator('.answer-bubble').last().boundingBox()
  expect(bubbleBounds?.width ?? 0).toBeGreaterThanOrEqual(44)
  expect(bubbleBounds?.height ?? 0).toBeGreaterThanOrEqual(44)

  await page.getByRole('button', { name: 'Salvar gabarito' }).click()
  await expect(page.getByRole('region', { name: 'Gabarito' }).getByText('Gabarito salvo.').first()).toBeVisible()
  await expect(page.getByRole('button', { name: 'Publicar prova' })).toBeEnabled()
  await page.getByRole('button', { name: 'Publicar prova' }).click()
  await expect(page.locator('.exam-status')).toHaveText('Publicada')
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Prova de Biologia E2E' })).toBeVisible()
  await expect(page.getByRole('radio', { name: 'Questão 1, alternativa Z' })).toBeDisabled()
})

test('collapses navigation at 833px and supports keyboard dismissal', async ({ page }) => {
  await page.setViewportSize({ width: 833, height: 900 })
  await page.goto('/provas')
  const toggle = page.getByRole('button', { name: 'Abrir menu' })
  await expect(toggle).toBeVisible()
  await toggle.click()
  await expect(page.getByRole('navigation', { name: 'Navegação principal' }).getByRole('link', { name: 'Resultados' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('button', { name: 'Abrir menu' })).toHaveAttribute('aria-expanded', 'false')
  await expect(toggle).toBeFocused()
})

test('opens future routes directly and renders the not-found page', async ({ page }) => {
  await page.goto('/upload')
  await expect(page.getByRole('heading', { name: 'Upload/Triagem' })).toBeVisible()
  await expect(page.getByText('Funcionalidade prevista para uma próxima entrega.')).toBeVisible()

  await page.goto('/rota-inexistente')
  await expect(page.getByRole('heading', { name: 'Página não encontrada' })).toBeVisible()
})

test('shows a recovery action when a lazy route module fails to load', async ({ page }) => {
  const abortExamModule = (route: import('@playwright/test').Route) => route.abort()
  await page.route('**/src/views/ExamsView.vue*', abortExamModule)
  await page.goto('/provas')
  await expect(page.getByRole('alert')).toContainText('Não foi possível abrir esta página')
  const errorHeading = page.getByRole('heading', { name: 'Não foi possível abrir esta página' })
  await expect(errorHeading).toBeFocused()
  const reloadButton = page.getByRole('button', { name: 'Recarregar página' })
  await expect(reloadButton).toBeVisible()
  await page.unroute('**/src/views/ExamsView.vue*', abortExamModule)
  await reloadButton.click()
  await expect(page.getByRole('heading', { name: 'Provas', level: 1 })).toBeVisible()
})

test('moves keyboard focus through the skip link into page content', async ({ page }) => {
  await page.goto('/provas')
  await expect(page.getByRole('heading', { name: 'Provas', level: 1 })).toBeFocused()
  await page.getByRole('link', { name: 'GabaritAI, início' }).focus()
  await page.keyboard.press('Shift+Tab')
  const skipLink = page.getByRole('link', { name: 'Pular para o conteúdo' })
  await expect(skipLink).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.locator('#app-content')).toBeFocused()
})

test('keeps the shell within the viewport at the documented breakpoints', async ({ page }) => {
  await page.goto('/provas')
  for (const width of [320, 419, 420, 640, 641, 833, 834, 1068, 1069, 1440, 1441]) {
    await page.setViewportSize({ width, height: 900 })
    await expect(page.getByRole('heading', { name: 'Provas', level: 1 })).toBeVisible()
    const hasHorizontalOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)
    expect(hasHorizontalOverflow, `unexpected horizontal overflow at ${width}px`).toBe(false)
    if (width <= 419) {
      const position = await page.getByText(/^\d+–\d+ de \d+$/).boundingBox()
      expect(position?.height ?? 0).toBeLessThan(30)
    }
    const menuToggle = page.getByRole('button', { name: 'Abrir menu' })
    if (width <= 833) await expect(menuToggle).toBeVisible()
    else await expect(menuToggle).toBeHidden()
    if (width === 320) {
      const buttonHeight = await menuToggle.evaluate((element) => element.getBoundingClientRect().height)
      expect(buttonHeight).toBeGreaterThanOrEqual(44)
    }
  }
  await page.setViewportSize({ width: 320, height: 900 })
  await page.screenshot({ path: 'artifacts/provas-320.png', fullPage: true })
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.screenshot({ path: 'artifacts/provas-1440.png', fullPage: true })
})
