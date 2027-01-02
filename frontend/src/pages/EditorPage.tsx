import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import {
  AlertCircle,
  ArrowLeft,
  ArrowUpRight,
  Check,
  CheckCircle2,
  ChevronDown,
  Download,
  FileCode,
  Image as ImageIcon,
  Library,
  Loader2,
  Presentation,
  Puzzle,
  Save,
  Sparkles,
  Square,
  Upload,
  Wand2,
  X,
  XCircle,
} from 'lucide-react'
import { figuresApi, generateApi, projectsApi } from '../services/api'
import { useApp } from '../contexts/AppContext'
import { useToast } from '../components/Toast'
import DrawIOEditor, { type DrawIOEditorHandle } from '../components/DrawIOEditor'
import ReferenceGallery from '../components/ReferenceGallery'
import type { FigureQuality, GenerationMode, GenerationStep, ProjectDiagramData, Run } from '../types'

const DEFAULT_NAME = '未命名图表'
const MAX_REFERENCE_BYTES = 8 * 1024 * 1024

const MODE_OPTIONS: { id: GenerationMode; label: string; sub: string; icon: typeof Wand2 }[] = [
  { id: 'auto', label: '自动', sub: '智能选择', icon: Wand2 },
  { id: 'draft', label: '草稿', sub: '可编辑流程图', icon: FileCode },
  { id: 'generate', label: '图像', sub: '高保真插图', icon: ImageIcon },
  { id: 'assembly', label: '组装', sub: '结构化图表', icon: Puzzle },
]

const MODE_LABELS: Record<GenerationMode, string> = {
  auto: '自动',
  draft: '草稿',
  generate: '图像',
  assembly: '组装',
}

const QUICK_PROMPTS = [
  {
    label: 'RAG 方法流程',
    text: '生成一张 Retrieval-Augmented Generation (RAG) 方法流程图，从左到右包含：文档切分与向量化、向量检索、上下文构建、大模型生成、引用校验五个模块，简洁学术风格。',
  },
  {
    label: '模型训练流程',
    text: '生成一个机器学习训练流程图，包含数据预处理、模型训练、模型评估和模型部署四个阶段，横向布局，简洁学术风格。',
  },
]

const STEP_LABELS: Record<string, string> = {
  analyzing: '分析需求',
  planning: '分析需求并规划结构',
  generating: '生成内容中',
  enhancing: '图像后处理增强',
  quality_check: '质量校验',
  compiling: '编译图表并校验布局',
  quality_report: '质量评估完成',
  blueprint: '创建结构蓝图',
  components: '生成组件元素',
  assembly: '组装最终图表',
  image: '生成概念预览图',
  complete: '完成',
  finished: '完成',
}

interface LiveStep extends GenerationStep {
  key: string
}

interface EditorLocationState {
  initialPrompt?: string
  initialMode?: GenerationMode
  selectedReferenceImage?: string
  referenceImageName?: string
}

interface ReferenceState {
  preview: string
  base64: string
  name?: string
}

function formatClock(date: Date): string {
  return new Intl.DateTimeFormat('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false }).format(date)
}

function formatServerTime(value?: string): string {
  if (!value) return ''
  const normalized = /Z$|[+-]\d{2}:?\d{2}$/.test(value) ? value : `${value}Z`
  const date = new Date(normalized)
  if (Number.isNaN(date.getTime())) return ''
  return formatClock(date)
}

function deriveProjectName(prompt: string): string {
  const firstLine = prompt.trim().split('\n')[0].replace(/\s+/g, ' ').trim()
  if (!firstLine) return DEFAULT_NAME
  return firstLine.length > 26 ? `${firstLine.slice(0, 26)}…` : firstLine
}

function sanitizeFileName(name: string): string {
  const clean = name.trim().replace(/[\\/:*?"<>|]+/g, '-').replace(/\s+/g, ' ')
  return (clean || 'labcanvas-figure').slice(0, 60)
}

function blobToDataUrl(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result))
    reader.onerror = () => reject(new Error('图片读取失败'))
    reader.readAsDataURL(blob)
  })
}

function triggerDownload(url: string, filename: string, revoke = false) {
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  anchor.style.display = 'none'
  document.body.appendChild(anchor)
  anchor.click()
  window.setTimeout(() => {
    document.body.removeChild(anchor)
    if (revoke) URL.revokeObjectURL(url)
  }, 200)
}

function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  triggerDownload(url, filename, true)
}

async function svgToPngBlob(svgText: string, scale = 2): Promise<Blob> {
  const sourceUrl = URL.createObjectURL(new Blob([svgText], { type: 'image/svg+xml;charset=utf-8' }))
  try {
    const image = new Image()
    await new Promise<void>((resolve, reject) => {
      image.onload = () => resolve()
      image.onerror = () => reject(new Error('SVG 渲染失败'))
      image.src = sourceUrl
    })
    const width = image.naturalWidth || 1200
    const height = image.naturalHeight || 800
    const canvas = document.createElement('canvas')
    canvas.width = width * scale
    canvas.height = height * scale
    const context = canvas.getContext('2d')
    if (!context) throw new Error('浏览器不支持 Canvas 导出')
    context.fillStyle = '#FFFFFF'
    context.fillRect(0, 0, canvas.width, canvas.height)
    context.drawImage(image, 0, 0, canvas.width, canvas.height)
    return await new Promise<Blob>((resolve, reject) => {
      canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error('PNG 编码失败'))), 'image/png')
    })
  } finally {
    URL.revokeObjectURL(sourceUrl)
  }
}

async function downloadImageSource(source: string, filename: string) {
  if (source.startsWith('data:') || source.startsWith('blob:')) {
    triggerDownload(source, filename)
    return
  }
  try {
    const response = await fetch(source)
    if (!response.ok) throw new Error(`HTTP ${response.status}`)
    const blob = await response.blob()
    downloadBlob(blob, filename)
  } catch {
    window.open(source, '_blank', 'noopener')
    throw new Error('浏览器无法直接下载远程图片，已在新标签页打开，请手动保存')
  }
}

function finishRunning(steps: LiveStep[]): LiveStep[] {
  return steps.map((step) => (step.status === 'running' ? { ...step, status: 'complete' as const } : step))
}

function applyLiveEvent(prev: LiveStep[], data: any): LiveStep[] {
  const stepId = String(data?.step ?? data?.name ?? '').trim()
  if (!stepId) return prev
  const message = typeof data?.message === 'string' ? data.message.trim() : ''
  const key = `${stepId}-${prev.length}`

  if (stepId === 'mode_selected') {
    const selected = MODE_LABELS[data?.mode as GenerationMode]
    return [
      ...finishRunning(prev),
      { key, id: stepId, label: selected ? `已选择「${selected}」模式` : '已选择生成模式', status: 'complete' },
    ]
  }
  if (stepId === 'canceled') {
    return prev
  }
  if (stepId === 'error' || data?.status === 'error') {
    return [...finishRunning(prev), { key, id: 'error', label: message || '生成失败', status: 'error' }]
  }
  if (stepId === 'complete' || stepId === 'finished') {
    return finishRunning(prev)
  }

  const isMilestone = stepId.endsWith('_complete') || stepId === 'prompt_ready' || stepId === 'quality_report'
  const label = message || STEP_LABELS[stepId] || stepId
  if (isMilestone) {
    const baseId = stepId.replace(/_complete$/, '')
    const runningIndex = prev.findIndex(
      (step) => step.status === 'running' && (step.id === stepId || step.id === baseId)
    )
    if (runningIndex >= 0) {
      return prev.map((step, index) =>
        index === runningIndex ? { ...step, id: stepId, label, status: 'complete' } : step
      )
    }
    return [...finishRunning(prev), { key, id: stepId, label, status: 'complete' }]
  }

  const trackable = ['planning', 'generating', 'enhancing', 'quality_check', 'blueprint', 'components', 'assembly', 'image']
  if (trackable.includes(stepId) || stepId.startsWith('iteration')) {
    const runningIndex = prev.findIndex((step) => step.id === stepId && step.status === 'running')
    if (runningIndex >= 0) {
      return prev.map((step, index) => (index === runningIndex ? { ...step, label } : step))
    }
    return [...finishRunning(prev), { key, id: stepId, label, status: 'running' }]
  }
  return [...finishRunning(prev), { key, id: stepId, label, status: 'running' }]
}

async function readSseStream(response: Response, onEvent: (data: any, eventId?: string) => void) {
  const reader = response.body?.getReader()
  if (!reader) throw new Error('当前浏览器不支持流式响应')
  const decoder = new TextDecoder()
  let buffer = ''
  let dataLines: string[] = []
  let eventId: string | undefined

  const flushEvent = () => {
    if (dataLines.length === 0) {
      eventId = undefined
      return
    }
    const raw = dataLines.join('\n')
    dataLines = []
    const id = eventId
    eventId = undefined
    if (!raw || raw === '[DONE]') return
    try {
      onEvent(JSON.parse(raw), id)
    } catch {
      /* ignore malformed event payloads */
    }
  }

  const handleLine = (line: string) => {
    const clean = line.endsWith('\r') ? line.slice(0, -1) : line
    if (clean === '') {
      flushEvent()
      return
    }
    if (clean.startsWith(':')) return
    const colon = clean.indexOf(':')
    const field = colon === -1 ? clean : clean.slice(0, colon)
    let value = colon === -1 ? '' : clean.slice(colon + 1)
    if (value.startsWith(' ')) value = value.slice(1)
    if (field === 'data') dataLines.push(value)
    else if (field === 'id') eventId = value
  }

  while (true) {
    const { done, value } = await reader.read()
    buffer += decoder.decode(value || new Uint8Array(), { stream: !done })
    let newlineIndex = buffer.indexOf('\n')
    while (newlineIndex >= 0) {
      handleLine(buffer.slice(0, newlineIndex))
      buffer = buffer.slice(newlineIndex + 1)
      newlineIndex = buffer.indexOf('\n')
    }
    if (done) break
  }
  if (buffer.trim()) handleLine(buffer)
  flushEvent()
}

const sleep = (ms: number) => new Promise((resolve) => window.setTimeout(resolve, ms))
const TERMINAL_RUN_STATUSES = new Set(['succeeded', 'failed', 'canceled', 'interrupted'])

export default function EditorPage() {
  const { projectId: routeProjectId } = useParams<{ projectId?: string }>()
  const navigate = useNavigate()
  const location = useLocation()
  const toast = useToast()
  const { generationMode, setGenerationMode, apiKeyConfigured, settingsLoaded } = useApp()

  const [projectId, setProjectId] = useState<string | null>(routeProjectId ?? null)
  const [projectName, setProjectName] = useState(DEFAULT_NAME)
  const [prompt, setPrompt] = useState('')
  const [xml, setXml] = useState<string | null>(null)
  const [svg, setSvg] = useState<string | null>(null)
  const [quality, setQuality] = useState<FigureQuality | null>(null)
  const [qualityOpen, setQualityOpen] = useState(false)
  const [imageUrl, setImageUrl] = useState<string | null>(null)
  const [reference, setReference] = useState<ReferenceState | null>(null)
  const [loadingReference, setLoadingReference] = useState(false)
  const [galleryOpen, setGalleryOpen] = useState(false)

  const [isGenerating, setIsGenerating] = useState(false)
  const [progressMessage, setProgressMessage] = useState('')
  const [steps, setSteps] = useState<LiveStep[]>([])
  const [generationError, setGenerationError] = useState<string | null>(null)

  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle')
  const [savedAt, setSavedAt] = useState<string | null>(null)
  const [loadingProject, setLoadingProject] = useState(Boolean(routeProjectId))
  const [projectError, setProjectError] = useState<string | null>(null)
  const [exportOpen, setExportOpen] = useState(false)
  const [refining, setRefining] = useState(false)

  const editorRef = useRef<DrawIOEditorHandle>(null)
  const promptRef = useRef<HTMLTextAreaElement>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const abortRef = useRef<AbortController | null>(null)
  const runIdRef = useRef<string | null>(null)
  const loadedProjectRef = useRef<string | null>(null)
  const mode: GenerationMode = generationMode

  const applyReferenceFromUrl = useCallback(
    async (url: string, name?: string) => {
      setLoadingReference(true)
      try {
        const response = await fetch(url)
        if (!response.ok) throw new Error(`HTTP ${response.status}`)
        const blob = await response.blob()
        if (!blob.type.startsWith('image/')) throw new Error('不是有效的图片文件')
        const dataUrl = await blobToDataUrl(blob)
        setReference({ preview: dataUrl, base64: dataUrl.split(',')[1] || '', name })
      } catch (error) {
        toast.error(error instanceof Error ? `参考图加载失败：${error.message}` : '参考图加载失败')
      } finally {
        setLoadingReference(false)
      }
    },
    [toast]
  )

  const resetEditor = useCallback(() => {
    loadedProjectRef.current = null
    setProjectId(null)
    setProjectName(DEFAULT_NAME)
    setPrompt('')
    setXml(null)
    setSvg(null)
    setQuality(null)
    setQualityOpen(false)
    setImageUrl(null)
    setReference(null)
    setSteps([])
    setProgressMessage('')
    setGenerationError(null)
    setProjectError(null)
    setSaveState('idle')
    setSavedAt(null)
    setLoadingProject(false)
  }, [])

  const loadProject = useCallback(async (id: string) => {
    setLoadingProject(true)
    setProjectError(null)
    try {
      const response = await projectsApi.get(id)
      if (!response.success || !response.project) throw new Error('项目不存在或已被删除')
      const project = response.project
      const data: ProjectDiagramData =
        project.diagram_data && typeof project.diagram_data === 'object' ? project.diagram_data : {}
      const savedXml =
        typeof data.xml === 'string' && data.xml.trim().startsWith('<') ? data.xml : null
      const savedImage = typeof data.image_url === 'string' ? data.image_url : ''
      const savedMode = data.mode as GenerationMode | undefined
      loadedProjectRef.current = project.id
      setProjectId(project.id)
      setProjectName(project.name || DEFAULT_NAME)
      setPrompt(project.description || data.prompt || '')
      setXml(savedXml)
      setSvg(typeof data.svg === 'string' ? data.svg : null)
      setQuality((data.quality_report as FigureQuality | undefined) || null)
      setQualityOpen(false)
      setImageUrl(savedImage || null)
      setReference(null)
      setSteps([])
      setProgressMessage('')
      setGenerationError(null)
      if (savedMode && MODE_LABELS[savedMode]) setGenerationMode(savedMode)
      setSaveState('saved')
      setSavedAt(formatServerTime(project.updated_at))
    } catch (error) {
      loadedProjectRef.current = null
      setProjectId(null)
      setProjectError(error instanceof Error ? error.message : '项目加载失败')
    } finally {
      setLoadingProject(false)
    }
  }, [setGenerationMode])

  useEffect(() => {
    if (routeProjectId) {
      if (loadedProjectRef.current !== routeProjectId) void loadProject(routeProjectId)
    } else if (loadedProjectRef.current) {
      resetEditor()
    }
  }, [routeProjectId, loadProject, resetEditor])

  useEffect(() => {
    const state = location.state as EditorLocationState | null
    if (!state) return
    if (typeof state.initialPrompt === 'string' && state.initialPrompt.trim()) {
      setPrompt(state.initialPrompt)
    }
    if (state.initialMode && MODE_LABELS[state.initialMode]) {
      setGenerationMode(state.initialMode)
    }
    if (typeof state.selectedReferenceImage === 'string' && state.selectedReferenceImage) {
      void applyReferenceFromUrl(state.selectedReferenceImage, state.referenceImageName)
    }
    navigate(location.pathname, { replace: true, state: null })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location.key])

  const handleFileUpload = (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    if (!file.type.startsWith('image/')) {
      toast.error('请选择图片文件（PNG、JPG、WebP 等）')
      return
    }
    if (file.size > MAX_REFERENCE_BYTES) {
      toast.error('参考图不能超过 8 MB')
      return
    }
    const reader = new FileReader()
    reader.onload = () => {
      const dataUrl = String(reader.result)
      setReference({ preview: dataUrl, base64: dataUrl.split(',')[1] || '', name: file.name })
    }
    reader.onerror = () => toast.error('图片读取失败，请重试')
    reader.readAsDataURL(file)
  }

  async function persistProject(overrides?: { xml: string | null; image: string | null; svg?: string | null; quality?: FigureQuality | null; silent?: boolean }): Promise<boolean> {
    const silent = overrides?.silent ?? false
    let targetXml = overrides ? overrides.xml : xml
    const targetImage = overrides ? overrides.image : imageUrl
    const targetSvg = overrides && 'svg' in overrides ? overrides.svg || null : svg
    const targetQuality = overrides && 'quality' in overrides ? overrides.quality || null : quality

    if (!overrides && editorRef.current?.isReady()) {
      try {
        const liveXml = await editorRef.current.getXml()
        if (liveXml && liveXml.trim()) targetXml = liveXml
      } catch {
        /* fall back to the last known XML */
      }
    }

    if (!targetXml && !targetImage && !prompt.trim()) {
      if (!silent) toast.info('还没有可保存的内容，先写一段描述或生成图表吧')
      return false
    }

    const trimmedName = projectName.trim()
    const name = !trimmedName || trimmedName === DEFAULT_NAME ? deriveProjectName(prompt) : trimmedName
    if (name !== projectName) setProjectName(name)

    setSaveState('saving')
    try {
      const description = prompt.trim()
      const diagramData: Record<string, unknown> = {
        mode,
        prompt: description,
        xml: targetXml || '',
        image_url: targetImage || '',
        svg: targetSvg || '',
        quality_report: targetQuality || undefined,
      }
      let id = projectId
      if (id) {
        await projectsApi.update(id, { name, description, diagram_data: diagramData })
      } else {
        const created = await projectsApi.create({ name, description })
        id = created.project?.id || null
        if (!id) throw new Error('服务器未返回项目 ID')
        await projectsApi.update(id, { name, description, diagram_data: diagramData })
        loadedProjectRef.current = id
        setProjectId(id)
        navigate(`/editor/${id}`, { replace: true })
      }
      setSaveState('saved')
      setSavedAt(formatClock(new Date()))
      if (!silent) toast.success('项目已保存')
      return true
    } catch (error) {
      setSaveState('error')
      const message = error instanceof Error ? error.message : '保存失败，请稍后重试'
      toast.error(`保存失败：${message}`)
      return false
    }
  }

  const handleGenerate = async () => {
    if (!prompt.trim() || isGenerating) {
      if (!prompt.trim()) promptRef.current?.focus()
      return
    }
    setGenerationError(null)
    setExportOpen(false)
    setXml(null)
    setSvg(null)
    setQuality(null)
    setQualityOpen(false)
    setImageUrl(null)
    setSteps([{ key: 'start', id: 'analyzing', label: '正在提交生成任务…', status: 'running' }])
    setProgressMessage('正在提交生成任务…')
    setIsGenerating(true)

    const controller = new AbortController()
    abortRef.current = controller
    const idempotencyKey =
      typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
        ? `run-${crypto.randomUUID()}`
        : `run-${Date.now()}-${Math.random().toString(36).slice(2)}`

    let runId: string | null = null
    let finalData: any = null
    let streamError: string | null = null

    try {
      const created = await generateApi.createRun(
        {
          prompt: prompt.trim(),
          mode,
          reference_image: reference?.base64 || undefined,
          language: 'zh',
        },
        idempotencyKey
      )
      runId = created.run?.id || null
      if (!runId) throw new Error('服务器未返回任务 ID，请重试')
      runIdRef.current = runId

      let cursor = 0
      let terminalRun: Run | null = null
      let reconnectAttempt = 0

      while (!controller.signal.aborted) {
        try {
          const response = await generateApi.runEvents(runId, cursor, controller.signal)
          if (!response.ok || !response.body) {
            let detail = `任务事件流连接失败（HTTP ${response.status}）`
            try {
              const payload = await response.json()
              if (typeof payload?.detail === 'string') detail = payload.detail
            } catch {
              /* keep default */
            }
            throw new Error(detail)
          }
          await readSseStream(response, (data, eventId) => {
            if (eventId) {
              const seq = Number(eventId)
              if (Number.isFinite(seq)) cursor = Math.max(cursor, seq)
            }
            const message = typeof data?.message === 'string' ? data.message.trim() : ''
            if (message) setProgressMessage(message)
            setSteps((prev) => applyLiveEvent(prev, data))
            if (data?.step === 'complete' || data?.step === 'finished') finalData = data
            if (data?.step === 'error' || data?.status === 'error') streamError = message || '生成失败'
          })
        } catch (streamFailure) {
          if (
            controller.signal.aborted ||
            (streamFailure instanceof DOMException && streamFailure.name === 'AbortError')
          ) {
            throw streamFailure
          }
          if (reconnectAttempt >= 2) throw streamFailure
          reconnectAttempt += 1
          setProgressMessage('事件流中断，正在重连…')
          await sleep(400 * reconnectAttempt)
          continue
        }

        if (controller.signal.aborted) throw new DOMException('Aborted', 'AbortError')

        let statusChecked = false
        for (let statusTry = 0; statusTry < 3; statusTry += 1) {
          try {
            const statusResponse = await generateApi.getRun(runId)
            terminalRun = statusResponse.run
            statusChecked = true
            break
          } catch (statusFailure) {
            if (statusTry === 2) throw statusFailure
            await sleep(300 * (statusTry + 1))
          }
        }
        if (!statusChecked || !terminalRun) throw new Error('无法确认生成任务状态，请稍后重试')

        if (TERMINAL_RUN_STATUSES.has(terminalRun.status)) break
        reconnectAttempt += 1
        if (reconnectAttempt > 5) throw new Error('任务长时间未完成，请稍后在最近项目中查看状态')
        await sleep(400 * reconnectAttempt)
      }

      if (controller.signal.aborted) throw new DOMException('Aborted', 'AbortError')
      if (!terminalRun) throw new Error('生成任务未返回最终状态')
      if (terminalRun.status === 'canceled') throw new DOMException('Aborted', 'AbortError')
      if (terminalRun.status === 'interrupted') {
        throw new Error(terminalRun.error_message || '服务重启导致任务中断，请重试')
      }
      if (terminalRun.status === 'failed') {
        throw new Error(streamError || terminalRun.error_message || '生成失败，请稍后重试')
      }

      const resultData = finalData || terminalRun.result || null
      if (!resultData) throw new Error('生成已结束，但未返回图表内容，请重试')
      const nested = resultData?.data && typeof resultData.data === 'object' ? resultData.data : {}
      const nextXml = resultData?.xml ?? nested?.xml ?? null
      const nextImage = resultData?.image_url ?? nested?.image_url ?? null
      if (!nextXml && !nextImage) throw new Error('生成已结束，但未返回图表内容，请重试')

      const xmlText = typeof nextXml === 'string' && nextXml.trim() ? nextXml : null
      const imageText = typeof nextImage === 'string' && nextImage.trim() ? nextImage : null
      if (xmlText) setXml(xmlText)
      const nextSvg = typeof resultData?.svg === 'string' ? resultData.svg : null
      if (nextSvg) setSvg(nextSvg)
      const report = resultData?.quality_report as FigureQuality | undefined
      setQuality(report || null)
      if (imageText) setImageUrl(imageText)
      setSteps((prev) => finishRunning(prev))
      setProgressMessage('生成完成')
      toast.success('图表已生成，可直接编辑或导出')
      await persistProject({ xml: xmlText, image: imageText, svg: nextSvg, quality: report || null, silent: true })
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') {
        setSteps((prev) => prev.map((step) => (step.status === 'running' ? { ...step, status: 'error', label: '已停止生成' } : step)))
        setProgressMessage('已停止生成')
        toast.info('已停止生成')
      } else {
        const message = error instanceof Error ? error.message : '生成失败，请稍后重试'
        setGenerationError(message)
        setProgressMessage('生成失败')
        setSteps((prev) => [
          ...finishRunning(prev),
          { key: `error-${prev.length}`, id: 'error', label: message, status: 'error' },
        ])
        toast.error(message)
      }
    } finally {
      runIdRef.current = null
      abortRef.current = null
      setIsGenerating(false)
    }
  }

  const handleStop = () => {
    const activeRunId = runIdRef.current
    abortRef.current?.abort()
    if (activeRunId) {
      void generateApi.cancelRun(activeRunId).catch(() => {
        /* local abort already stops the UI; server cancellation is best-effort */
      })
    }
  }

  const handleRoundtripRefine = async () => {
    let targetXml = xml
    if (editorRef.current?.isReady()) {
      try {
        const liveXml = await editorRef.current.getXml()
        if (liveXml && liveXml.trim()) targetXml = liveXml
      } catch {
        // Fall back to the last persisted XML.
      }
    }
    if (!targetXml) {
      toast.info('还没有可校验的图表，先生成一张图吧')
      return
    }
    setRefining(true)
    try {
      const parsed = await figuresApi.parse(targetXml)
      const optimized = await figuresApi.optimize(parsed.spec)
      setXml(optimized.drawio_xml)
      setSvg(optimized.svg)
      setQuality(optimized.quality)
      setQualityOpen(true)
      editorRef.current?.loadXml(optimized.drawio_xml)
      await persistProject({
        xml: optimized.drawio_xml,
        image: null,
        svg: optimized.svg,
        quality: optimized.quality,
        silent: true,
      })
      const saved = optimized.metrics.crossings_before - optimized.metrics.crossings_after
      toast.success(
        `已回导 ${optimized.quality.node_count} 节点并重排：交叉 ${optimized.metrics.crossings_before} → ${optimized.metrics.crossings_after}` +
        (saved > 0 ? `（减少 ${saved}）` : '') +
        `，质量 ${optimized.quality.score}`
      )
    } catch (error) {
      toast.error(error instanceof Error ? error.message : '回导校验失败')
    } finally {
      setRefining(false)
    }
  }

  const handleExport = async (format: 'png' | 'svg' | 'xml' | 'pptx') => {
    setExportOpen(false)
    const fileName = sanitizeFileName(projectName === DEFAULT_NAME ? deriveProjectName(prompt) : projectName)
    try {
      const canUseDrawio = Boolean(xml) && editorRef.current?.isReady()

      if (format === 'xml') {
        let targetXml = xml
        if (canUseDrawio) {
          const liveXml = await editorRef.current!.getXml()
          if (liveXml && liveXml.trim()) targetXml = liveXml
        }
        if (!targetXml) {
          toast.info('还没有可导出的图表，先生成一张图吧')
          return
        }
        downloadBlob(new Blob([targetXml], { type: 'application/xml;charset=utf-8' }), `${fileName}.drawio`)
        toast.success('已导出 .drawio 文件')
        return
      }

      if (format === 'pptx') {
        let targetXml = xml
        if (canUseDrawio) {
          const liveXml = await editorRef.current!.getXml()
          if (liveXml && liveXml.trim()) targetXml = liveXml
        }
        if (!targetXml) {
          toast.info('PPTX 导出需要可编辑流程图（草稿 / 组装模式），图像模式暂不支持')
          return
        }
        const blob = await figuresApi.pptx(targetXml)
        downloadBlob(blob, `${fileName}.pptx`)
        toast.success('已导出 PPTX 演示文稿')
        return
      }

      if (canUseDrawio) {
        try {
          const dataUrl = await editorRef.current!.exportAs(format)
          triggerDownload(dataUrl, `${fileName}.${format}`)
          toast.success(`已导出 ${format.toUpperCase()} 文件`)
          return
        } catch {
          // Fall through to the deterministic SVG renderer.
        }
      }

      if (svg) {
        if (format === 'svg') {
          downloadBlob(new Blob([svg], { type: 'image/svg+xml;charset=utf-8' }), `${fileName}.svg`)
          toast.success('已导出 SVG 矢量图')
          return
        }
        const pngBlob = await svgToPngBlob(svg)
        downloadBlob(pngBlob, `${fileName}.png`)
        toast.success('已导出 PNG 图片')
        return
      }

      if (!xml && imageUrl) {
        if (format === 'svg') {
          toast.info('图像模式仅支持导出 PNG')
          return
        }
        await downloadImageSource(imageUrl, `${fileName}.png`)
        toast.success('已导出 PNG 图片')
        return
      }

      toast.info(xml ? '画布编辑器与 SVG 产物均尚未就绪，请稍候再试' : '还没有可导出的内容，先生成一张图吧')
    } catch (error) {
      toast.error(error instanceof Error ? error.message : '导出失败，请稍后重试')
    }
  }

  const handleSave = () => {
    void persistProject()
  }

  const statusLabel = (() => {
    if (saveState === 'saving') return '保存中…'
    if (saveState === 'error') return '保存失败'
    if (saveState === 'saved') return savedAt ? `已保存 ${savedAt}` : '已保存'
    return '未保存'
  })()

  return (
    <div className="flex min-h-full flex-col bg-paper lg:h-full lg:min-h-0">
      <header className="relative z-30 flex h-14 shrink-0 items-center gap-2.5 border-b border-line bg-paper/95 px-3 backdrop-blur md:h-[60px] md:gap-3 md:px-5">
        <Link to="/" className="icon-btn" aria-label="返回工作台">
          <ArrowLeft className="h-[18px] w-[18px]" />
        </Link>
        <div className="flex min-w-0 flex-1 items-center gap-2.5">
          <input
            value={projectName}
            onChange={(event) => {
              setProjectName(event.target.value)
              if (saveState === 'saved') setSaveState('idle')
            }}
            maxLength={80}
            placeholder={DEFAULT_NAME}
            aria-label="项目名称"
            className="min-w-0 max-w-[160px] truncate rounded-lg border border-transparent bg-transparent px-1.5 py-1 text-[14px] font-bold text-ink transition hover:border-line focus:border-accent focus:bg-white focus:outline-none md:max-w-[300px] md:text-[15px]"
          />
          <span
            className={`hidden shrink-0 items-center gap-1.5 text-[11px] font-medium sm:inline-flex ${
              saveState === 'error'
                ? 'text-red-600'
                : saveState === 'saved'
                  ? 'text-emerald-600'
                  : 'text-ink-muted'
            }`}
          >
            {saveState === 'saving' && <Loader2 className="h-3 w-3 animate-spin" />}
            {saveState === 'error' && <AlertCircle className="h-3 w-3" />}
            {saveState === 'saved' && <CheckCircle2 className="h-3 w-3" />}
            {statusLabel}
          </span>
        </div>

        <div className="flex shrink-0 items-center gap-1.5">
          <div className="relative">
            <button
              type="button"
              onClick={() => setExportOpen((value) => !value)}
              className="btn-secondary h-9 px-3 text-xs"
              aria-haspopup="menu"
              aria-expanded={exportOpen}
              aria-label="导出图表"
            >
              <Download className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">导出</span>
              <ChevronDown className={`h-3 w-3 transition ${exportOpen ? 'rotate-180' : ''}`} />
            </button>
            {exportOpen && (
              <>
                <button
                  type="button"
                  aria-label="关闭导出菜单"
                  tabIndex={-1}
                  className="fixed inset-0 z-30 cursor-default"
                  onClick={() => setExportOpen(false)}
                />
                <div
                  role="menu"
                  className="absolute right-0 top-full z-40 mt-2 w-56 animate-fade-up rounded-xl border border-line bg-white p-1.5 shadow-lift"
                >
                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => void handleExport('png')}
                    className="flex w-full items-start gap-2.5 rounded-lg px-2.5 py-2 text-left transition hover:bg-paper"
                  >
                    <ImageIcon className="mt-0.5 h-4 w-4 text-ink-soft" />
                    <span>
                      <span className="block text-xs font-bold text-ink">PNG 图片</span>
                      <span className="mt-0.5 block text-[10.5px] leading-4 text-ink-muted">适合论文与演示文稿</span>
                    </span>
                  </button>
                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => void handleExport('svg')}
                    className="flex w-full items-start gap-2.5 rounded-lg px-2.5 py-2 text-left transition hover:bg-paper"
                  >
                    <svg viewBox="0 0 24 24" className="mt-0.5 h-4 w-4 text-ink-soft" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                      <path d="M4 20 12 4l8 16H4Z" />
                    </svg>
                    <span>
                      <span className="block text-xs font-bold text-ink">SVG 矢量图</span>
                      <span className="mt-0.5 block text-[10.5px] leading-4 text-ink-muted">可无损缩放、二次编辑</span>
                    </span>
                  </button>
                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => void handleExport('xml')}
                    className="flex w-full items-start gap-2.5 rounded-lg px-2.5 py-2 text-left transition hover:bg-paper"
                  >
                    <FileCode className="mt-0.5 h-4 w-4 text-ink-soft" />
                    <span>
                      <span className="block text-xs font-bold text-ink">draw.io XML</span>
                      <span className="mt-0.5 block text-[10.5px] leading-4 text-ink-muted">保留全部可编辑结构</span>
                    </span>
                  </button>
                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => void handleExport('pptx')}
                    className="flex w-full items-start gap-2.5 rounded-lg px-2.5 py-2 text-left transition hover:bg-paper"
                  >
                    <Presentation className="mt-0.5 h-4 w-4 text-ink-soft" />
                    <span>
                      <span className="block text-xs font-bold text-ink">PPTX 演示文稿</span>
                      <span className="mt-0.5 block text-[10.5px] leading-4 text-ink-muted">16:9 可编辑形状，组会即用</span>
                    </span>
                  </button>
                </div>
              </>
            )}
          </div>
          <button
            type="button"
            onClick={() => void handleRoundtripRefine()}
            disabled={refining || !xml}
            title="回导当前 draw.io 编辑 → FigureSpec → 质量校验 → 交叉最小化重排"
            aria-label="回导校验与布局优化"
            className="btn-secondary h-9 px-3 text-xs"
          >
            {refining ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Wand2 className="h-3.5 w-3.5" />}
            <span className="hidden xl:inline">校验重排</span>
          </button>
          <button
            type="button"
            onClick={handleSave}
            disabled={saveState === 'saving'}
            className="btn-primary h-9 px-3 text-xs"
            aria-label="保存项目"
          >
            {saveState === 'saving' ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
            <span className="hidden sm:inline">保存</span>
          </button>
        </div>
      </header>

      <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
        <aside className="flex w-full shrink-0 flex-col border-b border-line bg-white lg:h-full lg:w-[364px] lg:border-b-0 lg:border-r">
          <div className="px-5 py-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto">
            <p className="eyebrow">01 / Mode</p>
            <div className="mt-2 flex items-baseline justify-between gap-2">
              <h2 className="text-[15px] font-extrabold tracking-[-0.01em] text-ink">生成方式</h2>
              <span className="text-[11px] text-ink-muted">选择最适合的表现形式</span>
            </div>
            <div className="mt-3 grid grid-cols-2 gap-2">
              {MODE_OPTIONS.map((option) => {
                const Icon = option.icon
                const active = mode === option.id
                return (
                  <button
                    key={option.id}
                    type="button"
                    onClick={() => setGenerationMode(option.id)}
                    className={`flex flex-col items-start gap-1.5 rounded-xl border px-3 py-2.5 text-left transition ${
                      active
                        ? 'border-accent bg-accent-wash ring-2 ring-accent/10'
                        : 'border-line bg-white hover:border-ink/20 hover:bg-paper/70'
                    }`}
                    aria-pressed={active}
                  >
                    <span className="flex w-full items-center justify-between">
                      <Icon className={`h-4 w-4 ${active ? 'text-accent' : 'text-ink-soft'}`} />
                      {active && <Check className="h-3.5 w-3.5 text-accent" />}
                    </span>
                    <span className="text-[13px] font-bold text-ink">{option.label}</span>
                    <span className="text-[10.5px] leading-4 text-ink-muted">{option.sub}</span>
                  </button>
                )
              })}
            </div>

            <p className="eyebrow mt-7">02 / Prompt</p>
            <div className="mt-2 flex items-baseline justify-between gap-2">
              <h2 className="text-[15px] font-extrabold tracking-[-0.01em] text-ink">描述你的图表</h2>
              <span className="font-mono text-[10px] text-ink-muted">{prompt.length} / 8000</span>
            </div>
            <textarea
              ref={promptRef}
              value={prompt}
              onChange={(event) => {
                setPrompt(event.target.value)
                if (saveState === 'saved') setSaveState('idle')
              }}
              rows={6}
              maxLength={8000}
              placeholder="例如：生成一个机器学习训练流程图，包含数据预处理、模型训练、评估和部署四个阶段，横向布局，简洁学术风格……"
              className="field mt-3 resize-none py-3 leading-6"
            />
            <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
              <span className="mr-0.5 text-[11px] text-ink-muted">试试：</span>
              {QUICK_PROMPTS.map((item) => (
                <button
                  key={item.label}
                  type="button"
                  onClick={() => {
                    setPrompt(item.text)
                    if (saveState === 'saved') setSaveState('idle')
                  }}
                  className="rounded-full border border-line bg-white px-2.5 py-1 text-[11px] font-semibold text-ink-soft transition hover:border-ink/20 hover:text-ink"
                >
                  {item.label}
                </button>
              ))}
            </div>

            <p className="eyebrow mt-7">
              03 / Reference <span className="ml-1 font-sans text-[10px] normal-case tracking-normal text-ink-muted">可选</span>
            </p>
            <h2 className="mt-2 text-[15px] font-extrabold tracking-[-0.01em] text-ink">参考图</h2>
            <input
              ref={fileInputRef}
              type="file"
              accept="image/*"
              className="hidden"
              onChange={handleFileUpload}
            />
            {loadingReference ? (
              <div className="mt-3 flex h-[88px] items-center justify-center gap-2 rounded-xl border border-line bg-paper/60 text-xs text-ink-soft">
                <Loader2 className="h-4 w-4 animate-spin text-accent" />
                正在载入参考图…
              </div>
            ) : reference ? (
              <div className="mt-3 overflow-hidden rounded-xl border border-line bg-paper">
                <div className="relative aspect-[16/9] bg-canvas">
                  <img src={reference.preview} alt="参考图预览" className="h-full w-full object-contain" />
                  <button
                    type="button"
                    onClick={() => setReference(null)}
                    className="absolute right-2 top-2 inline-flex h-7 w-7 items-center justify-center rounded-lg border border-line bg-white/95 text-ink-soft shadow-sm transition hover:bg-red-50 hover:text-red-600"
                    aria-label="移除参考图"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
                <div className="flex items-center justify-between gap-2 px-3 py-2">
                  <span className="truncate text-xs font-semibold text-ink-soft">{reference.name || '参考图'}</span>
                  <button
                    type="button"
                    onClick={() => setGalleryOpen(true)}
                    className="shrink-0 text-[11px] font-bold text-accent hover:underline"
                  >
                    更换
                  </button>
                </div>
              </div>
            ) : (
              <div className="mt-3 grid grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  className="flex h-[74px] flex-col items-center justify-center gap-1.5 rounded-xl border border-dashed border-ink/20 bg-paper/60 text-xs font-semibold text-ink-soft transition hover:border-accent hover:bg-accent-wash hover:text-accent"
                >
                  <Upload className="h-4 w-4" />
                  上传图片
                </button>
                <button
                  type="button"
                  onClick={() => setGalleryOpen(true)}
                  className="flex h-[74px] flex-col items-center justify-center gap-1.5 rounded-xl border border-line bg-white text-xs font-semibold text-ink-soft transition hover:border-accent hover:bg-accent-wash hover:text-accent"
                >
                  <Library className="h-4 w-4" />
                  从素材库选择
                </button>
              </div>
            )}
            <p className="mt-2.5 text-[11px] leading-4 text-ink-muted">
              支持 PNG / JPG / WebP，最大 8 MB。参考图会帮助模型对齐构图与风格。
            </p>

            {settingsLoaded && !apiKeyConfigured && (
              <div className="mt-5 flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50/70 p-3 text-[12px] leading-5 text-amber-800">
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                <div>
                  还没有配置 API Key。草稿模式仍可使用基础模板出图；配置后可使用 AI 规划与图像生成，{' '}
                  <Link to="/settings" className="font-bold underline underline-offset-2">
                    前往设置
                  </Link>
                  。
                </div>
              </div>
            )}
          </div>

          <div className="border-t border-line bg-white px-5 pb-4 pt-3.5">
            {generationError && !isGenerating && (
              <div className="mb-3 flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2.5 text-xs leading-5 text-red-700">
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                <div className="min-w-0 flex-1">
                  <p className="font-bold">生成失败</p>
                  <p className="mt-0.5 break-words text-red-700/90">{generationError}</p>
                  {/key|密钥|unauthorized|401/i.test(generationError) && (
                    <Link to="/settings" className="mt-1 inline-flex items-center gap-1 font-bold underline underline-offset-2">
                      前往设置检查 API Key <ArrowUpRight className="h-3 w-3" />
                    </Link>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => setGenerationError(null)}
                  className="shrink-0 rounded p-0.5 text-red-500 transition hover:bg-red-100"
                  aria-label="关闭错误提示"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            )}

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => void handleGenerate()}
                disabled={isGenerating || !prompt.trim()}
                className="btn-primary h-11 flex-1"
              >
                {isGenerating ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
                {isGenerating ? '正在生成…' : '生成图表'}
              </button>
              {isGenerating && (
                <button
                  type="button"
                  onClick={handleStop}
                  className="btn-secondary h-11 shrink-0 border-red-200 px-3.5 text-xs text-red-600 hover:border-red-300 hover:bg-red-50"
                >
                  <Square className="h-3.5 w-3.5 fill-current" />
                  停止
                </button>
              )}
            </div>

            {isGenerating && (
              <div className="mt-3">
                <p className="truncate text-xs font-semibold text-ink">{progressMessage || '正在处理…'}</p>
                <div className="mt-2 max-h-40 space-y-2 overflow-y-auto rounded-xl border border-line bg-paper/60 p-3">
                  {steps.map((step) => (
                    <div key={step.key} className="flex items-start gap-2 text-[11.5px] leading-5">
                      {step.status === 'complete' ? (
                        <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                      ) : step.status === 'error' ? (
                        <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-red-500" />
                      ) : (
                        <Loader2 className="mt-0.5 h-3.5 w-3.5 shrink-0 animate-spin text-accent" />
                      )}
                      <span
                        className={
                          step.status === 'error'
                            ? 'text-red-600'
                            : step.status === 'running'
                              ? 'font-semibold text-ink'
                              : 'text-ink-soft'
                        }
                      >
                        {step.label}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </aside>

        <section className="relative flex min-h-[480px] flex-1 flex-col bg-canvas lg:min-h-0">
          <div className="flex h-11 shrink-0 items-center justify-between border-b border-line/70 px-4 md:px-5">
            <div className="flex items-center gap-2 text-xs text-ink-soft">
              <span className="font-mono text-[9px] font-medium uppercase tracking-[0.16em] text-ink-muted">Canvas</span>
              <span className="text-line">/</span>
              <span className="font-semibold">{MODE_LABELS[mode]}模式</span>
            </div>
            <div className="flex items-center gap-2">
              {quality && (
                <div className="relative">
                  <button
                    type="button"
                    onClick={() => setQualityOpen((value) => !value)}
                    className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[10.5px] font-bold transition ${
                      quality.passed
                        ? 'border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-100'
                        : 'border-amber-200 bg-amber-50 text-amber-700 hover:bg-amber-100'
                    }`}
                    title={quality.issues?.join('；') || '质量检查通过'}
                  >
                    {quality.passed ? <CheckCircle2 className="h-3 w-3" /> : <AlertCircle className="h-3 w-3" />}
                    质量 {quality.score} · {quality.overlaps} 重叠
                  </button>
                  {qualityOpen && (
                    <>
                      <button
                        type="button"
                        aria-label="关闭质量报告"
                        tabIndex={-1}
                        className="fixed inset-0 z-30 cursor-default"
                        onClick={() => setQualityOpen(false)}
                      />
                      <div className="absolute right-0 top-full z-40 mt-2 w-72 animate-fade-up rounded-xl border border-line bg-white p-3 shadow-lift">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-extrabold text-ink">确定性质量报告</span>
                          <span className="font-mono text-[10px] text-ink-muted">{quality.node_count} 节点 · {quality.edge_count} 连接</span>
                        </div>
                        <ul className="mt-2.5 space-y-2">
                          {quality.checks.map((check) => (
                            <li key={check.id} className="flex items-start gap-2 text-[11.5px] leading-4">
                              {check.status === 'pass' ? (
                                <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                              ) : (
                                <AlertCircle className={`mt-0.5 h-3.5 w-3.5 shrink-0 ${check.status === 'fail' ? 'text-red-500' : 'text-amber-500'}`} />
                              )}
                              <span className="min-w-0">
                                <span className="block font-semibold text-ink">{check.label}</span>
                                {check.detail && <span className="block text-ink-muted">{check.detail}</span>}
                              </span>
                            </li>
                          ))}
                        </ul>
                        {quality.issues && quality.issues.length > 0 && (
                          <div className="mt-2.5 border-t border-line pt-2 text-[10.5px] leading-4 text-ink-soft">
                            {quality.issues.map((issue, idx) => <p key={idx}>· {issue}</p>)}
                          </div>
                        )}
                      </div>
                    </>
                  )}
                </div>
              )}
              <div className="flex items-center gap-1.5 text-[11px] font-medium text-ink-muted">
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    xml ? 'bg-emerald-500' : svg ? 'bg-accent' : imageUrl ? 'bg-accent' : 'bg-ink-muted/40'
                  }`}
                />
                {xml ? '可编辑流程图' : svg ? '确定性 SVG' : imageUrl ? '高保真图像' : '等待生成'}
              </div>
            </div>
          </div>

          <div className="relative min-h-0 flex-1 p-3 md:p-4">
            <div className="relative h-full min-h-[400px] w-full overflow-hidden rounded-2xl border border-line bg-white shadow-card">
              <DrawIOEditor
                ref={editorRef}
                xml={xml}
                svg={svg}
                quality={quality}
                imageUrl={imageUrl}
                isGenerating={isGenerating}
                generatingLabel={progressMessage}
                onFocusPrompt={() => promptRef.current?.focus()}
              />
            </div>

            {loadingProject && (
              <div className="absolute inset-3 z-20 flex items-center justify-center rounded-2xl bg-white/75 backdrop-blur-sm md:inset-4">
                <div className="flex items-center gap-2 rounded-full border border-line bg-white px-4 py-2 text-xs font-semibold text-ink-soft shadow-card">
                  <Loader2 className="h-4 w-4 animate-spin text-accent" />
                  正在加载项目…
                </div>
              </div>
            )}

            {projectError && !loadingProject && (
              <div className="absolute inset-x-3 top-3 z-30 flex items-start justify-between gap-3 rounded-xl border border-amber-200 bg-amber-50/95 px-3.5 py-2.5 text-xs leading-5 text-amber-800 shadow-sm md:inset-x-4 md:top-4">
                <span>无法加载该项目：{projectError}。当前显示的是空白画布，你可以继续创作。</span>
                <button
                  type="button"
                  onClick={() => setProjectError(null)}
                  className="shrink-0 rounded p-0.5 text-amber-700 transition hover:bg-amber-100"
                  aria-label="关闭提示"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            )}
          </div>
        </section>
      </div>

      <ReferenceGallery
        isOpen={galleryOpen}
        onClose={() => setGalleryOpen(false)}
        onSelect={(url, name) => {
          setGalleryOpen(false)
          void applyReferenceFromUrl(url, name)
        }}
      />
    </div>
  )
}
