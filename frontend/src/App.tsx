import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowLeft, ArrowRight, BookOpenCheck, Check, CheckCheck, ChevronDown, CircleHelp,
  ClipboardList, CloudUpload, FileCheck2, FileImage, GraduationCap, LoaderCircle,
  Plus, RefreshCw, Search, ShieldCheck, Sparkles, Upload, X,
} from 'lucide-react'
import { changeOptionCount, optionLetters, validStudentId } from './domain/exam'
import { canApprovePhoto, hasValidApprovalDetails } from './domain/quality'
import { formatAutomationThreshold } from './domain/threshold'

type Question = { position: number; printed_number: number; option_count: number; correct_answer: string | null }
type Health = { reader_ready: boolean; automation_threshold: number; threshold_is_experimental: boolean }
type Exam = { id: number; title: string; published: boolean; questions: Question[]; created_at: string }
type Answer = {
  expected_number: number; detected_number: number | null; candidate: string | null; confidence: number;
  status: string; reason: string | null; final_answer: string | null; correct_answer?: string;
  result?: string; decision_source?: string; bbox?: number[]; link_method?: string
}
type Detection = { label: string; confidence: number; bbox: number[] }
type DetectionData = { width?: number; height?: number; items?: Detection[] } | unknown[]
type Submission = {
  id: string; exam_id: number; batch_id: string; student_id: string; image_url: string;
  image_version: number; status: string; answers: Answer[]; detections: DetectionData; grade: number | null;
  image_confidence: number | null; identified_questions: number; confirmed_correct: number; confirmed_total: number;
  provisional_grade: number | null; automation_threshold: number;
  quality_reasons: string[]; approval: { responsible: string; justification: string } | null; failure: string | null;
}
type ReviewResult = { exam: Exam; summary: Record<string, number | null>; items: Submission[]; total_filtered: number }
type ExamBatch = { id: string; rows: Submission[] }

const statusText: Record<string, string> = {
  rascunho: 'Rascunho', aguardando: 'Aguardando correção', na_fila: 'Na fila', processando: 'Processando',
  revisao_vinculos: 'Revisar respostas', revisao_respostas: 'Revisar respostas', corrigido: 'Corrigido',
  recusado: 'Foto recusada', falha: 'Falha na leitura',
}

async function api<T = any>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init)
  const body = response.status === 204 ? null : await response.json().catch(() => null)
  if (!response.ok) throw new Error(body?.detail ?? `Erro ${response.status}`)
  return body as T
}

function json(method: string, value?: unknown): RequestInit {
  return { method, headers: { 'Content-Type': 'application/json' }, body: value === undefined ? undefined : JSON.stringify(value) }
}

function App() {
  const [exams, setExams] = useState<Exam[]>([])
  const [selected, setSelected] = useState<Exam | null>(null)
  const [tab, setTab] = useState<'gabarito' | 'fotos' | 'revisao' | 'resultados'>('gabarito')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [health, setHealth] = useState<Health | null>(null)
  const [creating, setCreating] = useState(false)
  const [newTitle, setNewTitle] = useState('')
  const [newCount, setNewCount] = useState(10)
  const [newOptions, setNewOptions] = useState(4)
  const [draftFiles, setDraftFiles] = useState<File[]>([])
  const [studentIds, setStudentIds] = useState<string[]>([])
  const [examBatches, setExamBatches] = useState<Record<number, ExamBatch>>({})
  const selectedExamIdRef = useRef<number | null>(selected?.id ?? null)
  selectedExamIdRef.current = selected?.id ?? null
  const selectedBatch = selected ? examBatches[selected.id] : undefined
  const [reviews, setReviews] = useState<Submission[]>([])
  const [results, setResults] = useState<ReviewResult | null>(null)
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState('')
  const [selectedSubmission, setSelectedSubmission] = useState<any>(null)
  const [approvalSubmission, setApprovalSubmission] = useState<Submission | null>(null)
  const [notice, setNotice] = useState('')
  const thresholdPercent = health ? formatAutomationThreshold(health.automation_threshold) : ''

  const selectExam = (exam: Exam | null) => {
    selectedExamIdRef.current = exam?.id ?? null
    setSelected(exam)
    setDraftFiles([])
    setStudentIds([])
    setSelectedSubmission(null)
    setApprovalSubmission(null)
    setNotice('')
    setError('')
  }

  const refreshExams = useCallback(async () => {
    const rows = await api<Exam[]>('/api/exams')
    setExams(rows)
    if (selected) setSelected(rows.find((exam) => exam.id === selected.id) ?? null)
  }, [selected])

  useEffect(() => {
    refreshExams().catch((e) => setError(e.message))
    api('/api/health').then(setHealth).catch(() => setHealth(null))
  }, [])

  const refreshBatch = useCallback(async (examId: number, batchId: string) => {
    const data = await api<{ submissions: Submission[] }>(`/api/batches/${batchId}`)
    setExamBatches((current) => current[examId]?.id === batchId
      ? { ...current, [examId]: { id: batchId, rows: data.submissions } }
      : current)
  }, [])

  const refreshReviews = useCallback(async () => {
    if (!selected) return
    setReviews(await api<Submission[]>(`/api/exams/${selected.id}/reviews`))
  }, [selected])

  const refreshResults = useCallback(async () => {
    if (!selected?.published) return
    const params = new URLSearchParams({ search, status: filter })
    setResults(await api<ReviewResult>(`/api/exams/${selected.id}/results?${params}`))
  }, [selected, search, filter])

  useEffect(() => {
    if (!selected || !selectedBatch || tab !== 'fotos') return
    const examId = selected.id
    const batchId = selectedBatch.id
    refreshBatch(examId, batchId).catch(() => undefined)
    const timer = window.setInterval(() => refreshBatch(examId, batchId).catch(() => undefined), 1800)
    return () => window.clearInterval(timer)
  }, [selected?.id, selectedBatch?.id, tab, refreshBatch])

  useEffect(() => {
    if (tab !== 'revisao') return
    refreshReviews().catch((e) => setError(e.message))
    const timer = window.setInterval(() => refreshReviews().catch(() => undefined), 3000)
    return () => window.clearInterval(timer)
  }, [tab, refreshReviews])

  useEffect(() => {
    if (tab === 'resultados') refreshResults().catch((e) => setError(e.message))
  }, [tab, refreshResults])

  useEffect(() => {
    if (tab !== 'resultados') return
    const timer = window.setInterval(() => refreshResults().catch(() => undefined), 3000)
    return () => window.clearInterval(timer)
  }, [tab, refreshResults])

  const run = async <T,>(operation: () => Promise<T>, success?: (value: T) => void) => {
    setError('')
    setBusy(true)
    try { const value = await operation(); success?.(value) }
    catch (e) { setError(e instanceof Error ? e.message : 'Algo deu errado.') }
    finally { setBusy(false) }
  }

  const createExam = () => run(async () => {
    if (!newTitle.trim()) throw new Error('Informe o título da prova.')
    const exam = await api<Exam>('/api/exams', json('POST', { title: newTitle, question_count: newCount, option_count: newOptions }))
    return exam
  }, (exam) => {
    setExams((current) => [exam, ...current]); selectExam(exam); setTab('gabarito'); setCreating(false)
    setNewTitle('')
  })

  const saveExam = () => selected && run(async () => api<Exam>(`/api/exams/${selected.id}`, json('PUT', {
    title: selected.title,
    questions: selected.questions.map((question, index) => ({ ...question, position: index + 1 })),
  })), (saved) => { setSelected(saved); setExams((rows) => rows.map((item) => item.id === saved.id ? saved : item)) })

  const publish = () => selected && run(async () => {
    if (!window.confirm('Depois de publicar, o gabarito fica bloqueado. Deseja publicar?')) return null
    await api(`/api/exams/${selected.id}`, json('PUT', { title: selected.title, questions: selected.questions }))
    return api<Exam>(`/api/exams/${selected.id}/publish`, { method: 'POST' })
  }, (saved) => { if (saved) { setSelected(saved); setExams((rows) => rows.map((item) => item.id === saved.id ? saved : item)); setTab('fotos') } })

  const uploadBatch = () => selected && run(async () => {
    const examId = selected.id
    if (!draftFiles.length) throw new Error('Adicione pelo menos uma foto.')
    if (draftFiles.some((file, index) => !validStudentId(studentIds[index] ?? ''))) throw new Error('Informe o identificador de cada aluno.')
    const form = new FormData()
    draftFiles.forEach((file) => form.append('files', file))
    studentIds.slice(0, draftFiles.length).forEach((student) => form.append('students', student))
    return { examId, ...(await api<any>(`/api/exams/${examId}/batches`, { method: 'POST', body: form })) }
  }, (response) => {
    setExamBatches((current) => ({ ...current, [response.examId]: { id: response.batch_id, rows: response.created } }))
    if (selectedExamIdRef.current === response.examId) {
      setDraftFiles([]); setStudentIds([])
      if (response.rejected.length) setError(response.rejected.map((item: any) => `${item.filename}: ${item.reason}`).join(' · '))
    }
  })

  const processBatch = () => selected && selectedBatch && run(async () => api(`/api/batches/${selectedBatch.id}/process`, { method: 'POST' }), () => { refreshBatch(selected.id, selectedBatch.id); refreshResults() })

  const saveReviewAnswers = (submission: Submission, decisions: { question_number: number; answer: string }[]) => run(async () => {
    await api(`/api/submissions/${submission.id}/answers`, json('PUT', {
      image_version: submission.image_version,
      decisions,
    }))
  }, () => { refreshReviews(); refreshResults() })

  const replaceReviewPhoto = (submission: Submission, photo: File) => run(async () => {
    const form = new FormData()
    form.append('file', photo)
    await api(`/api/submissions/${submission.id}/photo`, { method: 'PUT', body: form })
  }, () => { refreshReviews(); refreshResults() })

  const openMirror = (submissionId: string) => run(async () => api(`/api/submissions/${submissionId}`), setSelectedSubmission)

  const handleNewFiles = (files: FileList | null) => {
    if (!files) return
    const newFiles = Array.from(files).slice(0, 20 - draftFiles.length)
    setDraftFiles((current) => [...current, ...newFiles])
    setStudentIds((current) => [...current, ...newFiles.map(() => '')])
  }

  const updateQuestion = (position: number, changes: Partial<Question>) => {
    if (!selected) return
    setSelected({ ...selected, questions: selected.questions.map((q) => q.position === position ? { ...q, ...changes } : q) })
  }

  const dashboard = useMemo(() => ({ total: exams.length, published: exams.filter((exam) => exam.published).length }), [exams])

  return <div className="app-shell">
    <aside className="sidebar">
      <button className="brand" onClick={() => selectExam(null)} aria-label="Ir para provas">
        <span className="brand-mark"><GraduationCap size={22} /></span><span>gabarit<span className="brand-ai">AI</span><small>Correção inteligente</small></span>
      </button>
      <div className="side-label">ESPAÇO DO PROFESSOR</div>
      <button className={`side-link ${!selected ? 'active' : ''}`} onClick={() => selectExam(null)}><ClipboardList size={18} /> Minhas provas</button>
      {selected && <div className="side-current"><span className="current-dot" />{selected.title}</div>}
      <div className="sidebar-bottom">
        <div className="support-card"><CircleHelp size={19} /><div><strong>Precisa de ajuda?</strong><p>Revise as dicas de fotografia antes de enviar.</p></div></div>
        <div className="local-tag"><span /> Dados salvos neste computador</div>
      </div>
    </aside>

    <main className="main-area">
      <header className="topbar"><div className="crumb"><span>GabaritAI</span><ChevronDown size={14} /><b>{selected?.title ?? 'Visão geral'}</b></div><div className="top-actions"><span className="cpu-badge"><span /> Execução local · CPU</span><div className="avatar">P</div></div></header>
      {error && <div className="error-banner" role="alert"><CircleHelp size={17} /><span>{error}</span><button onClick={() => setError('')}><X size={16} /></button></div>}
      {notice && <div className="success-banner global" role="status"><Check size={16} /><span>{notice}</span><button onClick={() => setNotice('')} aria-label="Fechar aviso"><X size={15} /></button></div>}

      {!selected ? <section className="page-content">
        <div className="welcome-row"><div><p className="eyebrow">SEU ESPAÇO DE CORREÇÃO</p><h1>Olá, professor <span className="wave">✦</span></h1><p className="subhead">Prepare o gabarito e deixe as fotos fazerem o resto.</p></div><button className="button primary" onClick={() => setCreating(true)}><Plus size={18} /> Criar prova</button></div>
        <div className="overview-grid"><div className="overview-card"><div className="overview-icon blue"><BookOpenCheck size={19} /></div><div><span>Provas criadas</span><strong>{dashboard.total}</strong></div><span className="overview-foot">em seu espaço</span></div><div className="overview-card"><div className="overview-icon green"><FileCheck2 size={19} /></div><div><span>Publicadas</span><strong>{dashboard.published}</strong></div><span className="overview-foot">prontas para corrigir</span></div><div className="overview-card helper-overview"><div className="overview-icon lilac"><Sparkles size={19} /></div><div><span>Primeira vez aqui?</span><strong>Comece pelo gabarito</strong><small>Depois, envie as fotos da turma.</small></div></div></div>
        <div className="section-head"><div><h2>Suas provas</h2><p>Continue um rascunho ou abra uma prova publicada.</p></div><span className="count-pill">{exams.length} {exams.length === 1 ? 'prova' : 'provas'}</span></div>
        {exams.length === 0 ? <div className="empty-state"><div className="empty-illustration"><FileCheck2 size={30} /></div><h3>Sua primeira prova começa aqui</h3><p>Cadastre as questões e o gabarito. Você poderá salvar e voltar depois.</p><button className="button primary" onClick={() => setCreating(true)}><Plus size={17} /> Criar primeira prova</button></div> : <div className="exam-list">{exams.map((exam) => <button className="exam-card" key={exam.id} onClick={() => { selectExam(exam); setTab(exam.published ? 'fotos' : 'gabarito') }}><div className="exam-symbol"><BookOpenCheck size={20} /></div><div className="exam-card-main"><strong>{exam.title}</strong><span>{exam.questions.length} questões · {exam.published ? 'Gabarito publicado' : 'Atualizada recentemente'}</span></div><span className={`status-pill ${exam.published ? 'published' : 'draft'}`}><i />{exam.published ? 'Publicada' : 'Rascunho'}</span><ArrowRight className="exam-arrow" size={18} /></button>)}</div>}
      </section> : <>
        <div className="exam-heading"><div><button className="back-link" onClick={() => selectExam(null)}><ArrowLeft size={15} /> Minhas provas</button><h1>{selected.title}</h1><p>{selected.questions.length} questões <span className="separator">·</span> {selected.published ? 'Gabarito publicado' : 'Rascunho'}</p></div><span className={`status-pill ${selected.published ? 'published' : 'draft'}`}><i />{selected.published ? 'Publicada' : 'Em edição'}</span></div>
        <nav className="tabs" aria-label="Etapas da correção">
          <Tab active={tab === 'gabarito'} disabled={selected.published} onClick={() => setTab('gabarito')} number="1" label="Gabarito" />
          <Tab active={tab === 'fotos'} disabled={!selected.published} onClick={() => setTab('fotos')} number="2" label="Fotos" />
          <Tab active={tab === 'revisao'} disabled={!selected.published} onClick={() => setTab('revisao')} number="3" label="Revisão" />
          <Tab active={tab === 'resultados'} disabled={!selected.published} onClick={() => setTab('resultados')} number="4" label="Resultados" />
        </nav>

        {tab === 'gabarito' && <section className="work-area">
          <div className="work-intro"><div><h2>Monte o gabarito</h2><p>Confira a numeração impressa e selecione uma resposta por questão.</p></div><div className="answer-count"><CheckCheck size={17} /><b>{selected.questions.filter((q) => q.correct_answer).length}</b> de {selected.questions.length} preenchidas</div></div>
          <div className="hint-box"><ShieldCheck size={19} /><p><strong>Uma dica</strong> Se a prova tiver duas versões com respostas diferentes, crie um gabarito separado para cada versão.</p></div>
          <div className="question-table"><div className="question-table-head"><span>QUESTÃO</span><span>NÚMERO NA FOLHA</span><span>ALTERNATIVAS</span><span>RESPOSTA CERTA</span></div>
            {selected.questions.map((question) => <div className="question-row" key={question.position}><span className="question-position">{String(question.position).padStart(2, '0')}</span><label className="sr-label">Número impresso da questão {question.position}<input type="number" min="1" value={question.printed_number} onChange={(e) => updateQuestion(question.position, { printed_number: Number(e.target.value) })} disabled={selected.published} /></label><label className="sr-label">Quantidade de alternativas da questão {question.position}<select value={question.option_count} disabled={selected.published} onChange={(e) => updateQuestion(question.position, changeOptionCount(question, Number(e.target.value)))}>{[2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26].map((count) => <option value={count} key={count}>{count} opções</option>)}</select></label><div className="letter-picker">{optionLetters(question.option_count).map((letter) => <button key={letter} disabled={selected.published} aria-pressed={question.correct_answer === letter} onClick={() => updateQuestion(question.position, { correct_answer: letter })}>{letter}</button>)}</div></div>)}
          </div>
          <div className="form-footer"><span>Você pode salvar e continuar mais tarde.</span><div><button className="button subtle" onClick={() => selectExam(null)}>Cancelar</button>{selected.published ? <button className="button primary" onClick={() => setTab('fotos')}>Ir para fotos <ArrowRight size={17} /></button> : <><button className="button outline" disabled={busy} onClick={saveExam}>{busy ? <LoaderCircle className="spin" size={16} /> : null} Salvar rascunho</button><button className="button primary" disabled={busy || selected.questions.some((q) => !q.correct_answer)} onClick={publish}>Publicar gabarito <ArrowRight size={17} /></button></>}</div></div>
        </section>}

        {tab === 'fotos' && <section className="work-area">
          <div className="work-intro"><div><h2>Fotos dos alunos</h2><p>Uma foto por aluno. Identifique cada envio para encontrar o resultado depois.</p></div><span className="cpu-badge"><span /> Correção local</span></div>
          <div className="photo-tips"><div className="tip-icon"><Sparkles size={18} /></div><div><strong>Para uma boa leitura</strong><span>Fotografe de cima, com os quatro cantos visíveis, boa luz e foco nas marcações.</span></div></div>
          <label className="dropzone"><input type="file" accept="image/jpeg,image/png" multiple capture="environment" onChange={(event) => handleNewFiles(event.target.files)} /><div className="drop-icon"><CloudUpload size={24} /></div><strong>Solte as fotos aqui ou <em>escolha arquivos</em></strong><span>JPEG ou PNG · até 10 MiB cada · no máximo 20 fotos por lote</span></label>
          {draftFiles.length > 0 && <div className="upload-drafts"><div className="upload-drafts-head"><h3>Fotos para enviar <span>{draftFiles.length}</span></h3><button className="text-button" onClick={() => { setDraftFiles([]); setStudentIds([]) }}>Remover todas</button></div>{draftFiles.map((file, index) => <div className="upload-row" key={`${file.name}-${index}`}><img src={URL.createObjectURL(file)} alt="Prévia da prova" /><div className="upload-file"><strong>{file.name}</strong><span>{(file.size / 1024 / 1024).toFixed(1)} MiB</span></div><label className="sr-label">Identificador do aluno para {file.name}<input placeholder="Ex.: AL-07" value={studentIds[index] ?? ''} onChange={(e) => setStudentIds((all) => all.map((id, position) => position === index ? e.target.value : id))} /></label><button className="icon-button" aria-label={`Remover ${file.name}`} onClick={() => { setDraftFiles((all) => all.filter((_, position) => position !== index)); setStudentIds((all) => all.filter((_, position) => position !== index)) }}><X size={17} /></button></div>)}<div className="align-right"><button className="button primary" disabled={busy} onClick={uploadBatch}><Upload size={17} /> Enviar {draftFiles.length} {draftFiles.length === 1 ? 'foto' : 'fotos'}</button></div></div>}
          {selectedBatch && <div className="batch-panel"><div className="batch-title"><div><span className="eyebrow">LOTE ATUAL</span><h3>Acompanhamento das fotos</h3></div><button className="button primary" disabled={!selectedBatch.rows.some((row) => ['aguardando','falha'].includes(row.status)) || busy} onClick={processBatch}><Sparkles size={17} /> Corrigir fotos aprovadas</button></div><div className="batch-list">{selectedBatch.rows.map((row) => <SubmissionRow key={row.id} row={row} onOpen={() => openMirror(row.id)} onApprove={() => { setNotice(''); setApprovalSubmission(row) }} />)}</div><p className="subtle-note">Você pode sair desta tela. O progresso fica salvo neste computador.</p></div>}
          {health && <div className={`model-note ${health.reader_ready ? 'ready' : 'warning'}`}><span className="model-pip" /><div><strong>{health.reader_ready ? 'Leitor disponível' : 'Peso não encontrado'}</strong><small>{health.reader_ready && health.threshold_is_experimental ? `A automação usa um limite experimental de ${thresholdPercent}. Leituras incertas pedem sua revisão.` : 'Confira se o peso está montado no Docker.'}</small></div></div>}
        </section>}

        {tab === 'revisao' && <section className="work-area">
          <div className="work-intro"><div><h2>Revisão das respostas</h2><p>Resolva cada dúvida para liberar a nota do aluno.</p></div><button className="button outline" onClick={() => refreshReviews()}><RefreshCw size={16} /> Atualizar</button></div>
          {reviews.length === 0 ? <EmptyCard title="Tudo em dia" text="Quando uma leitura precisar de conferência, ela aparecerá aqui." icon={<CheckCheck size={26} />} /> : <div className="review-list">{reviews.map((submission) => <AnswerReviewCard key={submission.id} submission={submission} questions={selected.questions} busy={busy} onApprove={() => setApprovalSubmission(submission)} onReplace={(photo) => replaceReviewPhoto(submission, photo)} onSave={(decisions) => saveReviewAnswers(submission, decisions)} />)}</div>}
        </section>}

        {tab === 'resultados' && <section className="work-area">
          <div className="work-intro"><div><h2>Resultados da turma</h2><p>Confira as notas e abra o espelho de cada correção.</p></div><button className="button outline" onClick={() => refreshResults()}><RefreshCw size={16} /> Atualizar</button></div>
          {results && <><div className="result-stats"><Stat label="Envios" value={results.summary.total} caption="na prova" /><Stat label="Corrigidas" value={results.summary.corrected} caption="com nota" /><Stat label="Em revisão" value={results.summary.in_review} caption="aguardando você" /><Stat label="Média da turma" value={results.summary.average == null ? '—' : Number(results.summary.average).toFixed(2).replace('.', ',')} caption={results.summary.average == null ? 'sem notas' : 'de 10 pontos'} /></div><div className="results-toolbar"><label className="search-box"><Search size={17} /><input placeholder="Buscar aluno" value={search} onChange={(e) => setSearch(e.target.value)} /></label><select value={filter} onChange={(e) => setFilter(e.target.value)}><option value="">Todas as situações</option><option value="corrigido">Corrigidas</option><option value="revisao_vinculos">Conferir questões</option><option value="revisao_respostas">Revisar respostas</option><option value="recusado">Foto recusada</option><option value="aguardando">Aguardando correção</option></select></div><div className="results-table"><div className="results-head"><span>ALUNO</span><span>SITUAÇÃO</span><span>NOTA</span><span>DETALHE</span></div>{results.items.map((row) => <div className="results-row" key={row.id}><div className="student-cell"><span className="student-avatar">{row.student_id.slice(0, 1).toUpperCase()}</span><strong>{row.student_id}</strong></div><span className={`status-pill ${row.status === 'corrigido' ? 'published' : row.status.includes('revisao') ? 'review' : 'draft'}`}><i />{statusText[row.status]}</span><strong className="grade-cell">{row.grade == null ? 'Sem nota' : row.grade.toFixed(2).replace('.', ',')}</strong><button className="details-link" onClick={() => openMirror(row.id)}>Abrir espelho <ArrowRight size={15} /></button></div>)}{results.items.length === 0 && <div className="table-empty">Ainda não há envios neste filtro.</div>}</div><div className="result-foot">Maior nota <b>{results.summary.highest == null ? '—' : Number(results.summary.highest).toFixed(2).replace('.', ',')}</b><span>·</span> Menor nota <b>{results.summary.lowest == null ? '—' : Number(results.summary.lowest).toFixed(2).replace('.', ',')}</b></div></>}
        </section>}
      </>}
    </main>

    {creating && <div className="modal-backdrop" role="presentation" onMouseDown={(e) => { if (e.target === e.currentTarget) setCreating(false) }}><section className="modal-card" role="dialog" aria-modal="true" aria-labelledby="create-title"><button className="modal-close" onClick={() => setCreating(false)} aria-label="Fechar"><X size={18} /></button><div className="modal-icon"><BookOpenCheck size={22} /></div><p className="eyebrow">NOVA PROVA</p><h2 id="create-title">Vamos começar pelo básico</h2><p>Você poderá ajustar cada questão e salvar seu gabarito em seguida.</p><label className="field-label">Nome da prova<input autoFocus maxLength={200} placeholder="Ex.: Ciências · Turma B" value={newTitle} onChange={(e) => setNewTitle(e.target.value)} /></label><div className="field-grid"><label className="field-label">Quantidade de questões<input type="number" min="1" max="200" value={newCount} onChange={(e) => setNewCount(Number(e.target.value))} /></label><label className="field-label">Opções por questão<select value={newOptions} onChange={(e) => setNewOptions(Number(e.target.value))}>{[2,3,4,5,6].map((n) => <option key={n} value={n}>{n} opções</option>)}</select></label></div><button className="button primary full" disabled={busy} onClick={createExam}>{busy ? <LoaderCircle className="spin" size={17} /> : null} Criar e preencher gabarito <ArrowRight size={17} /></button></section></div>}

    {approvalSubmission && <QualityApproval key={approvalSubmission.id} row={approvalSubmission} onClose={() => setApprovalSubmission(null)} onDone={() => {
      setApprovalSubmission(null)
      refreshBatch(approvalSubmission.exam_id, approvalSubmission.batch_id)
      if (selectedExamIdRef.current === approvalSubmission.exam_id) {
        setNotice('Foto aprovada e adicionada à fila de correção.')
        refreshReviews()
      }
    }} />}
    {selectedSubmission && <div className="modal-backdrop mirror-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) setSelectedSubmission(null) }}><section className="mirror-modal" role="dialog" aria-modal="true" aria-label="Espelho da correção"><div className="mirror-head"><div><span className="eyebrow">ESPELHO DA CORREÇÃO</span><h2>{selectedSubmission.student_id}</h2><p>{selectedSubmission.exam?.title}</p></div><button className="modal-close static" onClick={() => setSelectedSubmission(null)} aria-label="Fechar"><X size={18} /></button></div><div className="mirror-layout"><div className="mirror-image"><AnnotationImage src={selectedSubmission.image_url} alt={`Prova de ${selectedSubmission.student_id}`} detections={selectedSubmission.detections} /></div><div className="mirror-detail"><div className="mirror-grade"><span>Nota</span><strong>{selectedSubmission.grade == null ? 'Sem nota' : Number(selectedSubmission.grade).toFixed(2).replace('.', ',')}</strong><small>{statusText[selectedSubmission.status]}</small></div><div className="mirror-confidence"><span title={`Média das confianças dos rótulos detectados nesta imagem. O limite de ${formatAutomationThreshold(selectedSubmission.automation_threshold)} é aplicado por questão.`}>Confiança da leitura <CircleHelp size={13} /></span><b>{formatConfidence(selectedSubmission.image_confidence)}</b></div>{selectedSubmission.provisional_grade != null && selectedSubmission.grade == null && <div className="mirror-provisional">Nota parcial {formatGrade(selectedSubmission.provisional_grade)} · {selectedSubmission.confirmed_correct} acertos confirmados</div>}{selectedSubmission.answers?.map((answer: Answer) => <div className="mirror-answer" key={answer.expected_number}><span>Questão {answer.expected_number}</span><div><b>{answer.final_answer ?? 'Pendente'}</b><em>{answer.correct_answer ? `Gabarito ${answer.correct_answer}` : ''}</em></div><small>{answer.result === 'correct' ? 'Acerto' : answer.result === 'incorrect' ? 'Erro' : answer.reason ?? 'Em revisão'} · {answer.decision_source === 'automatic' ? 'Automática' : answer.decision_source === 'human' ? 'Revisada' : 'Pendente'}</small></div>)}{selectedSubmission.failure && <div className="error-inline">{selectedSubmission.failure}<button className="button outline" onClick={() => run(() => api(`/api/submissions/${selectedSubmission.id}/retry`, { method: 'POST' }), () => { setSelectedSubmission(null); refreshResults() })}>Tentar de novo</button></div>}</div></div></section></div>}
    {busy && <div className="busy-indicator" aria-live="polite"><LoaderCircle className="spin" size={15} /> Salvando</div>}
  </div>
}

function Tab({ active, disabled, onClick, number, label }: { active: boolean; disabled: boolean; onClick: () => void; number: string; label: string }) {
  return <button className={`tab-button ${active ? 'active' : ''} ${disabled ? 'disabled' : ''}`} disabled={disabled} onClick={onClick}><span>{active ? <Check size={13} /> : number}</span>{label}</button>
}

function formatConfidence(value: number | null | undefined) {
  return value == null ? 'Indisponível' : `${(value * 100).toFixed(1).replace('.', ',')}%`
}

function formatGrade(value: number) {
  return Number(value).toFixed(2).replace('.', ',')
}

function detectionItems(value: DetectionData): Detection[] {
  if (!Array.isArray(value)) return value?.items ?? []
  return value.flatMap((item) => Array.isArray(item) ? item : [item]).filter((item): item is Detection =>
    !!item && typeof item === 'object' && 'bbox' in item && Array.isArray((item as Detection).bbox),
  )
}

const detectionNames: Record<string, { label: string; short: string; color: string }> = {
  question_block: { label: 'Bloco da questão', short: 'Questão', color: '#3977e8' },
  question_number: { label: 'Número da questão', short: 'Número', color: '#8b5bd5' },
  option_marked: { label: 'Alternativa marcada', short: 'Marcada', color: '#15936d' },
  option_unmarked: { label: 'Alternativa sem marca', short: 'Sem marca', color: '#7d8796' },
}

function AnnotationImage({ src, alt, detections }: { src: string; alt: string; detections: DetectionData }) {
  const items = detectionItems(detections)
  const processingDone = Array.isArray(detections)
    ? detections.some((item) => Array.isArray(item))
    : Array.isArray(detections.items)
  const [show, setShow] = useState(true)
  const [size, setSize] = useState({ width: 1, height: 1 })
  const [active, setActive] = useState<number | null>(null)
  const [pinned, setPinned] = useState<number | null>(null)
  const activeIndex = pinned ?? active
  const activeItem = activeIndex == null ? null : items[activeIndex]
  const activeDetail = activeItem ? detectionNames[activeItem.label] ?? { label: activeItem.label, short: 'Detecção', color: '#e58b24' } : null
  const tooltipPosition = activeItem ? {
    left: `${Math.max(5, Math.min(95, (activeItem.bbox[0] + activeItem.bbox[2]) / 2 / size.width * 100))}%`,
    top: `${Math.max(5, Math.min(95, (activeItem.bbox[1] + activeItem.bbox[3]) / 2 / size.height * 100))}%`,
  } : undefined
  return <div className="annotation-frame">
    <img src={src} alt={alt} onLoad={(event) => setSize({ width: event.currentTarget.naturalWidth, height: event.currentTarget.naturalHeight })} />
    {items.length > 0 && <button className="annotation-toggle" type="button" aria-pressed={show} onClick={() => { setShow((visible) => !visible); setPinned(null); setActive(null) }}>{show ? 'Ocultar marcações' : 'Mostrar marcações'}</button>}
    {show && items.length > 0 && <svg className="annotation-layer" viewBox={`0 0 ${size.width} ${size.height}`} preserveAspectRatio="none" aria-label="Detecções feitas na imagem">
      {items.map((item, index) => {
        const [left, top, right, bottom] = item.bbox
        const detail = detectionNames[item.label] ?? { label: item.label, short: 'Detecção', color: '#e58b24' }
        return <g key={`${item.label}-${index}`} className="annotation-mark" style={{ color: detail.color }} onMouseEnter={() => setActive(index)} onMouseLeave={() => setActive((current) => current === index && pinned !== index ? null : current)} onFocus={() => setActive(index)} onBlur={() => setActive((current) => current === index && pinned !== index ? null : current)} onClick={() => setPinned((current) => current === index ? null : index)} onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); setPinned((current) => current === index ? null : index) } }} tabIndex={0} role="button" aria-label={`${detail.label}, confiança ${formatConfidence(item.confidence)}`}>
          <rect className="annotation-box" x={left} y={top} width={Math.max(1, right - left)} height={Math.max(1, bottom - top)} />
          <rect className="annotation-tag" x={left} y={Math.max(0, top - 24)} width={Math.max(52, detail.short.length * 8 + 13)} height="22" rx="4" />
          <text className="annotation-tag-text" x={left + 6} y={Math.max(15, top - 9)}>{detail.short}</text>
        </g>
      })}
    </svg>}
    {processingDone && items.length === 0 && <div className="annotation-empty">O processamento não identificou regiões para marcar nesta imagem.</div>}
    {show && activeItem && activeDetail && <div className="annotation-tooltip" style={tooltipPosition}><strong>{activeDetail.label}</strong><span>Confiança {formatConfidence(activeItem.confidence)}</span></div>}
  </div>
}

function SubmissionRow({ row, onOpen, onApprove }: { row: Submission; onOpen: () => void; onApprove: () => void }) {
  const reason = row.failure || row.quality_reasons.join(' · ') || 'Foto pronta para correção.'
  return <div className="batch-entry"><button className="batch-row" onClick={onOpen}><img src={row.image_url} alt="Miniatura da prova" /><div><strong>{row.student_id}</strong><span>{reason}</span></div><span className={`status-pill ${row.status === 'corrigido' ? 'published' : row.status.includes('revisao') ? 'review' : 'draft'}`}><i />{statusText[row.status]}</span><ArrowRight size={16} /></button>{canApprovePhoto(row.status) && <button className="button primary quality-approve-trigger" onClick={onApprove}><Check size={15} /> Aprovar mesmo assim</button>}</div>
}

function AnswerReviewCard({ submission, questions, busy, onApprove, onReplace, onSave }: {
  submission: Submission
  questions: Question[]
  busy: boolean
  onApprove: () => void
  onReplace: (photo: File) => void
  onSave: (decisions: { question_number: number; answer: string }[]) => void
}) {
  const pending = submission.answers
    .filter((answer) => answer.status === 'link_review' || answer.status === 'answer_review')
    .sort((left, right) => left.expected_number - right.expected_number)
  const [choices, setChoices] = useState<Record<number, string>>({})
  const [expanded, setExpanded] = useState(false)
  const [replacementPhoto, setReplacementPhoto] = useState<File | null>(null)
  const selectedCount = pending.filter((answer) => choices[answer.expected_number]).length
  const imageUrl = `${submission.image_url}?v=${submission.image_version}`

  return <article className="review-card">
    <div className="review-photo">
      <AnnotationImage src={imageUrl} alt={`Prova de ${submission.student_id}`} detections={submission.detections} />
      <button className="zoom-link" onClick={() => setExpanded(true)}>Ampliar foto</button>
    </div>
    <div className="review-content">
      <div className="review-student">
        <div><span className="eyebrow">ALUNO</span><h3>{submission.student_id}</h3></div>
        <span className={`status-pill ${submission.status === 'recusado' ? 'draft' : 'review'}`}><i />{statusText[submission.status]}</span>
      </div>
      <div className="review-confidence"><span title={`Média das confianças dos rótulos detectados nesta imagem. O limite de ${formatAutomationThreshold(submission.automation_threshold)} é aplicado por questão.`}>Confiança da leitura <CircleHelp size={13} /></span><b>{formatConfidence(submission.image_confidence)}</b><small>{submission.identified_questions} de {questions.length} questões identificadas · limite automático {formatAutomationThreshold(submission.automation_threshold)}</small></div>
      {submission.confirmed_total > 0 && <div className="review-confirmed">{submission.confirmed_correct} acertos confirmados · nota parcial {formatGrade(submission.provisional_grade ?? 0)}</div>}
      {pending.length > 0 ? <>
        <div className="review-progress"><span>{selectedCount} de {pending.length} respondidas</span><span>Confira a foto e marque a alternativa do aluno.</span></div>
        <div className="manual-question-list">
          {pending.map((answer) => {
            const optionCount = questions.find((question) => question.printed_number === answer.expected_number)?.option_count ?? 4
            const choice = choices[answer.expected_number]
            return <section className="manual-question" key={answer.expected_number} aria-label={`Questão ${answer.expected_number}`}>
              <h4>Questão {answer.expected_number}</h4>
              <div className="decision-buttons" role="group" aria-label={`Alternativa marcada na questão ${answer.expected_number}`}>
                {optionLetters(optionCount).map((letter) => <button key={letter} aria-pressed={choice === letter} onClick={() => setChoices((current) => ({ ...current, [answer.expected_number]: letter }))}>{letter}</button>)}
                <button className={`text-decision ${choice === 'BRANCO' ? 'selected' : ''}`} aria-pressed={choice === 'BRANCO'} onClick={() => setChoices((current) => ({ ...current, [answer.expected_number]: 'BRANCO' }))}>Em branco</button>
                <button className={`text-decision ${choice === 'ANULADA' ? 'selected' : ''}`} aria-pressed={choice === 'ANULADA'} onClick={() => setChoices((current) => ({ ...current, [answer.expected_number]: 'ANULADA' }))}>Anulada</button>
              </div>
            </section>
          })}
        </div>
        <button className="button primary review-save" disabled={busy || selectedCount !== pending.length} onClick={() => onSave(pending.map((answer) => ({ question_number: answer.expected_number, answer: choices[answer.expected_number] })))}>
          Salvar revisão <ArrowRight size={16} />
        </button>
        <details className="review-replace">
          <summary>Não consegue ler? Enviar outra foto</summary>
          <div><input type="file" accept="image/jpeg,image/png" onChange={(event) => setReplacementPhoto(event.target.files?.[0] ?? null)} /><button className="button outline" disabled={busy || !replacementPhoto} onClick={() => replacementPhoto && onReplace(replacementPhoto)}>{replacementPhoto ? 'Substituir foto' : 'Escolher foto JPEG ou PNG'}</button></div>
        </details>
      </> : submission.status === 'recusado' ? <div className="pending-answers"><p>Esta foto precisa ser aprovada antes de entrar na correção.</p><button className="button primary" onClick={onApprove}><Check size={16} /> Conferir foto</button></div> : null}
    </div>
    {expanded && <div className="review-image-overlay" role="dialog" aria-modal="true" aria-label={`Foto da prova de ${submission.student_id}`} onMouseDown={(event) => { if (event.target === event.currentTarget) setExpanded(false) }}>
      <button className="modal-close" onClick={() => setExpanded(false)} aria-label="Fechar foto"><X size={18} /></button>
      <AnnotationImage src={imageUrl} alt={`Foto ampliada da prova de ${submission.student_id}`} detections={submission.detections} />
    </div>}
  </article>
}

function QualityApproval({ row, onClose, onDone }: { row: Submission; onClose: () => void; onDone: () => void }) {
  const [responsible, setResponsible] = useState('')
  const [justification, setJustification] = useState('')
  const [photo, setPhoto] = useState<File | null>(null)
  const [localError, setLocalError] = useState('')
  const [busy, setBusy] = useState(false)
  const approve = async () => {
    setBusy(true); setLocalError('')
    try { await api(`/api/submissions/${row.id}/approve`, json('POST', { image_version: row.image_version, responsible, justification })); onDone() }
    catch (e) { setLocalError(e instanceof Error ? e.message : 'Não foi possível aprovar a foto.') }
    finally { setBusy(false) }
  }
  const replace = async () => {
    if (!photo) return
    const form = new FormData(); form.append('file', photo); setBusy(true); setLocalError('')
    try { await api(`/api/submissions/${row.id}/photo`, { method: 'PUT', body: form }); onDone() }
    catch (e) { setLocalError(e instanceof Error ? e.message : 'Não foi possível trocar a foto.') }
    finally { setBusy(false) }
  }
  return <div className="modal-backdrop quality-approval-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget && !busy) onClose() }}><section className="modal-card quality-approval-modal" role="dialog" aria-modal="true" aria-labelledby="quality-approval-title"><button className="modal-close" disabled={busy} onClick={onClose} aria-label="Fechar"><X size={18} /></button><div className="modal-icon"><ShieldCheck size={21} /></div><p className="eyebrow">QUALIDADE DA FOTO</p><h2 id="quality-approval-title">Aprovar mesmo assim?</h2><p>A aprovação libera esta foto para análise. Reflexo, claridade ou falta de foco ainda podem impedir a leitura das respostas.</p><div className="quality-preview"><img src={row.image_url} alt={`Foto enviada por ${row.student_id}`} /><span>{row.student_id}</span></div><div className="quality-reasons"><strong>Motivos da recusa</strong><ul>{row.quality_reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul></div><div className="quality-warning"><CircleHelp size={17} /><span>A aprovação não altera o limite de confiança. Leituras incertas continuarão pendentes para revisão.</span></div><label className="field-label">Responsável<input minLength={2} maxLength={120} value={responsible} onChange={(event) => setResponsible(event.target.value)} /></label><label className="field-label">Justificativa<input minLength={8} maxLength={500} value={justification} onChange={(event) => setJustification(event.target.value)} /></label><div className="quality-modal-actions"><button className="button subtle" disabled={busy} onClick={onClose}>Cancelar</button><button className="button primary" disabled={busy || !hasValidApprovalDetails(responsible, justification)} onClick={approve}>{busy ? <LoaderCircle className="spin" size={15} /> : <Check size={15} />} Aprovar e corrigir</button></div><details className="quality-replace"><summary>Prefiro enviar outra foto</summary><input type="file" accept="image/jpeg,image/png" onChange={(event) => setPhoto(event.target.files?.[0] ?? null)} /><button className="button outline" disabled={busy || !photo} onClick={replace}>{photo ? `Enviar ${photo.name}` : 'Escolher foto JPEG ou PNG'}</button></details>{localError && <small className="error-text" role="alert">{localError}</small>}</section></div>
}

function Stat({ label, value, caption }: { label: string; value: string | number | null; caption: string }) {
  return <div className="stat-card"><span>{label}</span><strong>{value ?? '—'}</strong><small>{caption}</small></div>
}

function EmptyCard({ title, text, icon }: { title: string; text: string; icon: React.ReactNode }) {
  return <div className="empty-state compact"><div className="empty-illustration">{icon}</div><h3>{title}</h3><p>{text}</p></div>
}

export default App
