import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  ArrowRight,
  ArrowUpRight,
  Check,
  FileCode,
  Image as ImageIcon,
  Puzzle,
  RefreshCw,
  Sparkles,
  Trash2,
  Wand2,
} from 'lucide-react'
import { projectsApi } from '../services/api'
import { useApp } from '../contexts/AppContext'
import { useToast } from '../components/Toast'
import ConfirmDialog from '../components/ConfirmDialog'
import type { GenerationMode, Project } from '../types'

const MODES: { id: GenerationMode; label: string; icon: typeof Wand2; desc: string }[] = [
  { id: 'auto', label: '自动', icon: Wand2, desc: 'AI 会自动判断最适合这张图的表现方式。' },
  { id: 'draft', label: '草稿', icon: FileCode, desc: '生成可编辑的 draw.io 流程图，适合方法框架与流程图。' },
  { id: 'generate', label: '图像', icon: ImageIcon, desc: '调用 CogView 生成高保真插图，适合概念图与信息图。' },
  { id: 'assembly', label: '组装', icon: Puzzle, desc: '拆解模块并组装为结构化高质量图表，适合正式发表。' },
]

const STARTERS: { label: string; mode: GenerationMode; prompt: string }[] = [
  {
    label: 'RAG 方法流程',
    mode: 'draft',
    prompt:
      '生成一张 Retrieval-Augmented Generation (RAG) 方法流程图，从左到右包含：文档切分与向量化、向量检索、上下文构建、大模型生成、引用校验五个模块，简洁学术风格。',
  },
  {
    label: 'Transformer 架构',
    mode: 'draft',
    prompt:
      '生成一张 Transformer 模型架构图，包含输入嵌入、位置编码、多头自注意力、前馈网络、残差连接与层归一化，适合论文 Method 章节的清晰学术风格。',
  },
  {
    label: '消融实验对比',
    mode: 'generate',
    prompt:
      'Create a clean, publication-ready grouped bar chart for an ablation study comparing four model variants across three benchmarks. Use a restrained color palette, clear axis labels, legend, and value annotations.',
  },
  {
    label: '研究路线图',
    mode: 'generate',
    prompt:
      'Create a minimal academic timeline roadmap for a three-year research project with four milestones: problem formulation, method design, experimentation, and deployment. Clean editorial style, muted colors.',
  },
]

const MODE_META: Record<string, { label: string; icon: typeof Wand2 }> = {
  auto: { label: '自动', icon: Wand2 },
  draft: { label: '草稿', icon: FileCode },
  generate: { label: '图像', icon: ImageIcon },
  assembly: { label: '组装', icon: Puzzle },
}

function formatDate(value?: string): string {
  if (!value) return '刚刚'
  const normalized = /Z$|[+-]\d{2}:?\d{2}$/.test(value) ? value : `${value}Z`
  const date = new Date(normalized)
  if (Number.isNaN(date.getTime())) return value.slice(0, 10)
  return new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: 'short', day: 'numeric' }).format(date)
}

function HeroCanvas() {
  return (
    <div className="relative hidden min-h-[350px] flex-col overflow-hidden rounded-2xl border border-line bg-[#EDEAE2] p-5 shadow-card lg:flex">
      <div className="dot-grid pointer-events-none absolute inset-0 opacity-80" />
      <div className="relative flex items-center justify-between">
        <span className="eyebrow">Live canvas</span>
        <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-white/85 px-2.5 py-1 font-mono text-[9px] font-medium uppercase tracking-[0.12em] text-ink-soft">
          <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
          Editable XML
        </span>
      </div>

      <div className="relative mt-5 flex-1 overflow-hidden rounded-xl border border-line bg-white shadow-lift">
        <div className="flex items-center justify-between border-b border-line px-3.5 py-2.5">
          <span className="font-mono text-[9.5px] tracking-[0.04em] text-ink-muted">method_overview.drawio</span>
          <span className="flex items-center gap-1.5">
            <span className="h-1.5 w-1.5 rounded-full bg-line" />
            <span className="h-1.5 w-1.5 rounded-full bg-line" />
            <span className="h-1.5 w-1.5 rounded-full bg-accent/70" />
          </span>
        </div>
        <svg viewBox="0 0 440 266" className="block w-full" role="img" aria-label="流程图预览：从论文方法描述到可编辑图表">
          <defs>
            <marker id="lc-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
              <path d="M 0 1 L 9 5 L 0 9 z" fill="#A8A198" />
            </marker>
          </defs>
          <text x="24" y="34" fontSize="11" fontWeight="700" fill="#14161A">Retrieval-Augmented Generation</text>
          <text x="24" y="49" fontSize="8.5" fill="#858B96">Method overview · generated draft</text>
          <rect x="24" y="62" width="392" height="1" fill="#ECE9E2" />

          <g stroke="#A8A198" strokeWidth="1.4" fill="none" markerEnd="url(#lc-arrow)">
            <path d="M 134 124 C 150 124 150 86 166 86" />
            <path d="M 134 140 C 150 140 150 178 166 178" />
            <path d="M 274 86 C 292 86 292 120 308 124" />
            <path d="M 274 178 C 292 178 292 144 308 140" />
          </g>

          <g>
            <rect x="24" y="102" width="110" height="58" rx="10" fill="#FFFFFF" stroke="#DAD5CB" />
            <text x="38" y="122" fontSize="7.5" fontWeight="600" letterSpacing="1" fill="#2D48F5">INPUT</text>
            <text x="38" y="137" fontSize="10.5" fontWeight="700" fill="#14161A">Paper method</text>
            <text x="38" y="150" fontSize="8" fill="#858B96">text description</text>
          </g>
          <g>
            <rect x="166" y="60" width="108" height="54" rx="10" fill="#FFFFFF" stroke="#DAD5CB" />
            <text x="180" y="79" fontSize="7.5" fontWeight="600" letterSpacing="1" fill="#2D48F5">STEP 01</text>
            <text x="180" y="93" fontSize="10.5" fontWeight="700" fill="#14161A">Retrieve</text>
            <text x="180" y="105" fontSize="8" fill="#858B96">rules &amp; context</text>
          </g>
          <g>
            <rect x="166" y="152" width="108" height="54" rx="10" fill="#FFFFFF" stroke="#DAD5CB" />
            <text x="180" y="171" fontSize="7.5" fontWeight="600" letterSpacing="1" fill="#2D48F5">STEP 02</text>
            <text x="180" y="185" fontSize="10.5" fontWeight="700" fill="#14161A">Generate</text>
            <text x="180" y="197" fontSize="8" fill="#858B96">structured draft</text>
          </g>
          <g>
            <rect x="308" y="102" width="108" height="58" rx="10" fill="#14161A" />
            <text x="322" y="122" fontSize="7.5" fontWeight="600" letterSpacing="1" fill="#9DB0FF">OUTPUT</text>
            <text x="322" y="137" fontSize="10.5" fontWeight="700" fill="#FFFFFF">Editable figure</text>
            <text x="322" y="150" fontSize="8" fill="#B8BCC5">PNG · SVG · XML</text>
          </g>

          <text x="24" y="242" fontSize="8" fill="#A39D93">Generated in seconds · refine anything in the canvas</text>
        </svg>
      </div>

      <div className="relative mt-4 flex items-center justify-between text-[11px] font-medium text-ink-soft">
        <span>From method text to a structured figure</span>
        <span className="font-mono text-[9px] uppercase tracking-[0.12em] text-ink-muted">LabCanvas preview</span>
      </div>
    </div>
  )
}

function ProjectPreview({ project }: { project: Project }) {
  const [imageFailed, setImageFailed] = useState(false)
  const mode = project.diagram_data?.mode || 'auto'
  const meta = MODE_META[mode] || MODE_META.auto
  const image = project.thumbnail || project.diagram_data?.image_url
  const showImage = typeof image === 'string' && image.length > 0 && image.length < 2000 && !imageFailed

  if (showImage) {
    return (
      <img
        src={image}
        alt={project.name}
        className="absolute inset-0 h-full w-full object-cover"
        loading="lazy"
        onError={() => setImageFailed(true)}
      />
    )
  }

  const Icon = meta.icon
  return (
    <div className="paper-lines absolute inset-0 flex items-center justify-center bg-[#F0EEE8]">
      <div className="absolute left-4 top-4 flex items-center gap-1.5 text-[10px] font-semibold text-ink-muted">
        <Icon className="h-3 w-3" />
        {meta.label}模式
      </div>
      <svg viewBox="0 0 240 130" className="h-[72%] w-auto opacity-80" aria-hidden="true">
        <g fill="none" stroke="#B8B2A7" strokeWidth="1.4" strokeLinecap="round">
          <path d="M68 42 C86 42 86 34 102 34" />
          <path d="M68 46 C86 46 86 92 102 92" />
          <path d="M150 34 C168 34 168 62 184 64" />
          <path d="M150 92 C168 92 168 70 184 68" />
        </g>
        <rect x="16" y="28" width="52" height="32" rx="8" fill="#FFFFFF" stroke="#D5CFC4" />
        <rect x="102" y="18" width="48" height="32" rx="8" fill="#FFFFFF" stroke="#D5CFC4" />
        <rect x="102" y="76" width="48" height="32" rx="8" fill="#FFFFFF" stroke="#D5CFC4" />
        <rect x="184" y="49" width="44" height="32" rx="8" fill="#14161A" />
        <circle cx="30" cy="38" r="2.5" fill="#2D48F5" />
        <line x1="25" y1="47" x2="55" y2="47" stroke="#D5CFC4" strokeWidth="2" strokeLinecap="round" />
        <line x1="110" y1="32" x2="140" y2="32" stroke="#D5CFC4" strokeWidth="2" strokeLinecap="round" />
        <line x1="110" y1="90" x2="136" y2="90" stroke="#D5CFC4" strokeWidth="2" strokeLinecap="round" />
        <line x1="193" y1="62" x2="219" y2="62" stroke="#8FA4FF" strokeWidth="2" strokeLinecap="round" />
      </svg>
    </div>
  )
}

export default function HomePage() {
  const navigate = useNavigate()
  const { generationMode, setGenerationMode } = useApp()
  const toast = useToast()
  const [prompt, setPrompt] = useState('')
  const [projects, setProjects] = useState<Project[]>([])
  const [projectsLoading, setProjectsLoading] = useState(true)
  const [projectsError, setProjectsError] = useState<string | null>(null)
  const [deletingId, setDeletingId] = useState<string | null>(null)
  const [deleteLoading, setDeleteLoading] = useState(false)
  const promptRef = useRef<HTMLTextAreaElement>(null)
  const mode = generationMode

  const loadProjects = useCallback(async () => {
    setProjectsLoading(true)
    setProjectsError(null)
    try {
      const response = await projectsApi.list()
      setProjects(response.projects || [])
    } catch (error) {
      setProjectsError(error instanceof Error ? error.message : '无法加载项目列表')
    } finally {
      setProjectsLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadProjects()
  }, [loadProjects])

  const start = (text: string, selectedMode: GenerationMode) => {
    if (!text.trim()) {
      promptRef.current?.focus()
      return
    }
    setGenerationMode(selectedMode)
    navigate('/editor', { state: { initialPrompt: text.trim(), initialMode: selectedMode } })
  }

  const useStarter = (starter: (typeof STARTERS)[number]) => {
    setPrompt(starter.prompt)
    setGenerationMode(starter.mode)
    window.setTimeout(() => promptRef.current?.focus(), 0)
  }

  const confirmDelete = async () => {
    if (!deletingId) return
    setDeleteLoading(true)
    try {
      await projectsApi.delete(deletingId)
      setProjects((prev) => prev.filter((item) => item.id !== deletingId))
      toast.success('项目已删除')
      setDeletingId(null)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : '删除失败，请稍后重试')
    } finally {
      setDeleteLoading(false)
    }
  }

  const deletingProject = projects.find((item) => item.id === deletingId)
  const activeMode = MODES.find((item) => item.id === mode) || MODES[0]

  return (
    <div className="mx-auto max-w-[1240px] px-5 pb-16 pt-7 md:px-8 md:pt-10">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="eyebrow">LabCanvas / Workspace</p>
          <h1 className="mt-3 max-w-3xl text-[30px] font-extrabold leading-[1.2] tracking-[-0.025em] text-ink md:text-[42px]">
            从方法描述到{' '}
            <span className="whitespace-nowrap font-serif text-[1.18em] font-normal italic tracking-[-0.01em] text-accent">publication-ready</span>{' '}
            的图表。
          </h1>
          <p className="mt-3 max-w-xl text-[14px] leading-6 text-ink-soft">
            输入论文里的方法描述，LabCanvas 把它变成可编辑的流程图、架构图与高保真插图。
          </p>
        </div>
        <div className="hidden items-center gap-2 rounded-full border border-line bg-white px-3.5 py-2 text-xs font-semibold text-ink-soft md:inline-flex">
          <Sparkles className="h-3.5 w-3.5 text-accent" />
          免费模型驱动 · 无需付费
        </div>
      </header>

      <section className="mt-8 grid items-stretch gap-6 lg:grid-cols-[1.18fr_.82fr]">
        <div className="card flex flex-col p-2.5 md:p-3">
          <div className="rounded-[14px] bg-paper/75 p-1">
            <textarea
              ref={promptRef}
              value={prompt}
              onChange={(event) => setPrompt(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && (event.metaKey || event.ctrlKey)) {
                  event.preventDefault()
                  start(prompt, mode)
                }
              }}
              rows={5}
              maxLength={8000}
              placeholder="描述你想画的图，例如：生成一张 RAG 方法流程图，包含文档切分、向量检索、上下文构建、答案生成与引用校验五个模块，横向排布，简洁学术风格……"
              className="w-full resize-none border-0 bg-transparent px-4 py-3.5 text-[15px] leading-7 text-ink placeholder:text-ink-muted/75 focus:outline-none focus:ring-0"
              aria-label="描述你想生成的图表"
            />
          </div>

          <div className="flex flex-col gap-3 px-1.5 pb-1 pt-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="生成模式">
              {MODES.map(({ id, label, icon: Icon }) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => setGenerationMode(id)}
                  className={`chip ${mode === id ? 'chip-active' : ''}`}
                  aria-pressed={mode === id}
                  title={MODES.find((item) => item.id === id)?.desc}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {label}
                </button>
              ))}
            </div>
            <button
              type="button"
              onClick={() => start(prompt, mode)}
              disabled={!prompt.trim()}
              className="btn-primary h-11 px-5"
            >
              开始创作
              <ArrowRight className="h-4 w-4" />
            </button>
          </div>
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-line/80 px-1.5 pt-3 text-[11.5px] leading-5 text-ink-muted">
            <span>{activeMode.desc}</span>
            <span className="hidden font-mono text-[10px] sm:inline">⌘ / Ctrl + Enter</span>
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1.5 border-t border-line/80 px-1.5 pt-3 text-[11px] font-medium text-ink-soft">
            {['可编辑 draw.io 文件', 'PNG / SVG 导出', '支持参考图对齐'].map((item) => (
              <span key={item} className="inline-flex items-center gap-1.5">
                <Check className="h-3 w-3 text-accent" />
                {item}
              </span>
            ))}
          </div>
        </div>

        <HeroCanvas />
      </section>

      <section className="mt-5 flex flex-wrap items-center gap-2">
        <span className="mr-1 text-xs font-semibold text-ink-muted">没有灵感？试试</span>
        {STARTERS.map((starter) => (
          <button key={starter.label} type="button" onClick={() => useStarter(starter)} className="chip">
            {starter.label}
            <ArrowUpRight className="h-3 w-3 opacity-60" />
          </button>
        ))}
      </section>

      <section className="mt-12" aria-labelledby="recent-title">
        <div className="flex items-end justify-between gap-4">
          <div>
            <p className="eyebrow">Recent projects</p>
            <h2 id="recent-title" className="mt-1.5 text-[22px] font-extrabold tracking-[-0.01em] text-ink">
              最近项目
              {!projectsLoading && !projectsError && projects.length > 0 && (
                <span className="ml-2 font-mono text-[11px] font-medium tracking-normal text-ink-muted">{projects.length}</span>
              )}
            </h2>
          </div>
          <button type="button" onClick={() => void loadProjects()} className="btn-ghost px-3 py-2 text-xs">
            <RefreshCw className={`h-3.5 w-3.5 ${projectsLoading ? 'animate-spin' : ''}`} />
            刷新
          </button>
        </div>

        {projectsLoading ? (
          <div className="mt-5 grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {[0, 1, 2].map((item) => (
              <div key={item} className="card overflow-hidden">
                <div className="aspect-[16/10] animate-soft-pulse bg-paper" />
                <div className="space-y-2.5 p-4">
                  <div className="h-3.5 w-2/3 animate-soft-pulse rounded-full bg-paper" />
                  <div className="h-3 w-1/3 animate-soft-pulse rounded-full bg-paper" />
                </div>
              </div>
            ))}
          </div>
        ) : projectsError ? (
          <div className="card mt-5 flex flex-col items-start gap-3 p-6 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <p className="text-sm font-bold text-ink">项目列表加载失败</p>
              <p className="mt-1 text-[13px] text-ink-soft">{projectsError}</p>
            </div>
            <button type="button" onClick={() => void loadProjects()} className="btn-secondary">
              <RefreshCw className="h-4 w-4" />
              重试
            </button>
          </div>
        ) : projects.length === 0 ? (
          <div className="card mt-5 flex flex-col items-center px-6 py-12 text-center">
            <div className="paper-lines flex h-20 w-28 items-center justify-center rounded-xl border border-line bg-paper">
              <svg viewBox="0 0 90 56" className="h-10 w-auto" aria-hidden="true">
                <rect x="6" y="18" width="24" height="16" rx="4" fill="#fff" stroke="#CFC8BC" />
                <rect x="56" y="9" width="26" height="16" rx="4" fill="#14161A" />
                <rect x="56" y="32" width="26" height="16" rx="4" fill="#fff" stroke="#CFC8BC" />
                <path d="M30 26 C42 26 44 17 56 17 M30 28 C42 28 44 40 56 40" fill="none" stroke="#B8B2A7" strokeWidth="1.4" />
              </svg>
            </div>
            <h3 className="mt-5 text-base font-extrabold text-ink">还没有项目</h3>
            <p className="mt-1.5 max-w-sm text-[13px] leading-6 text-ink-soft">
              从上方输入一段方法描述，或选择一个示例提示词，生成你的第一张可编辑图表。
            </p>
            <button type="button" onClick={() => promptRef.current?.focus()} className="btn-primary mt-5">
              <Sparkles className="h-4 w-4" />
              写第一段描述
            </button>
          </div>
        ) : (
          <div className="mt-5 grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {projects.slice(0, 6).map((project) => {
              const meta = MODE_META[project.diagram_data?.mode || 'auto'] || MODE_META.auto
              return (
                <div key={project.id} className="group card relative overflow-hidden transition duration-300 hover:-translate-y-0.5 hover:shadow-lift">
                  <Link to={`/editor/${project.id}`} className="block focus-visible:ring-offset-0">
                    <div className="relative aspect-[16/10] overflow-hidden border-b border-line bg-paper">
                      <ProjectPreview project={project} />
                    </div>
                    <div className="flex items-start justify-between gap-3 p-4">
                      <div className="min-w-0">
                        <h3 className="truncate text-[14px] font-bold text-ink group-hover:text-accent">{project.name || '未命名图表'}</h3>
                        <p className="mt-1.5 truncate text-xs text-ink-soft/85">
                          {project.description || '暂无描述'}
                        </p>
                        <div className="mt-3 flex items-center gap-2 text-[11px] font-medium text-ink-muted">
                          <meta.icon className="h-3.5 w-3.5" />
                          <span>{meta.label}模式</span>
                          <span className="text-line">/</span>
                          <span>{formatDate(project.updated_at)}</span>
                        </div>
                      </div>
                      <span className="mt-0.5 inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-line bg-white text-ink-soft opacity-0 transition group-hover:opacity-100">
                        <ArrowUpRight className="h-4 w-4" />
                      </span>
                    </div>
                  </Link>
                  <button
                    type="button"
                    onClick={() => setDeletingId(project.id)}
                    className="absolute right-3 top-3 inline-flex h-8 w-8 items-center justify-center rounded-lg border border-line bg-white/90 text-ink-soft opacity-0 shadow-sm backdrop-blur transition hover:border-red-200 hover:bg-red-50 hover:text-red-600 focus-visible:opacity-100 group-hover:opacity-100"
                    aria-label={`删除项目 ${project.name}`}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              )
            })}
          </div>
        )}
      </section>

      <footer className="mt-14 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-5 text-[11px] text-ink-muted">
        <span>LabCanvas · 为科研工作者打造的 AI 图表工作台</span>
        <span className="font-mono text-[9.5px] uppercase tracking-[0.12em]">Free models only · Your data stays local</span>
      </footer>

      <ConfirmDialog
        open={Boolean(deletingId)}
        title="删除这个项目？"
        description={deletingProject ? `「${deletingProject.name}」及其画布内容将被永久删除，此操作无法撤销。` : '此操作无法撤销。'}
        confirmLabel="删除项目"
        loading={deleteLoading}
        onConfirm={() => void confirmDelete()}
        onClose={() => { if (!deleteLoading) setDeletingId(null) }}
      />
    </div>
  )
}
