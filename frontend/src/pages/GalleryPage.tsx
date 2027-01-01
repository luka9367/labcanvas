import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  ArrowUpRight,
  BookOpen,
  ExternalLink,
  Image as ImageIcon,
  Loader2,
  RefreshCw,
  Search,
  Trash2,
  Upload,
  X,
} from 'lucide-react'
import { galleryApi, referencesApi } from '../services/api'
import { useToast } from '../components/Toast'
import ConfirmDialog from '../components/ConfirmDialog'
import type { GalleryImage, ReferenceImage } from '../types'

type Tab = 'official' | 'uploads'
const MAX_UPLOAD_BYTES = 10 * 1024 * 1024

function officialImage(item: GalleryImage): string {
  return item.thumbnail_url || item.image_url || ''
}

function officialFull(item: GalleryImage): string {
  return item.image_url || item.thumbnail_url || ''
}

export default function GalleryPage() {
  const navigate = useNavigate()
  const toast = useToast()
  const [tab, setTab] = useState<Tab>('official')
  const [official, setOfficial] = useState<GalleryImage[]>([])
  const [uploads, setUploads] = useState<ReferenceImage[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [category, setCategory] = useState('all')
  const [preview, setPreview] = useState<GalleryImage | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<ReferenceImage | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [uploading, setUploading] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)
  const initialTabApplied = useRef(false)

  const loadData = useCallback(async () => {
    setLoading(true)
    setError(null)
    const [officialResult, uploadsResult] = await Promise.allSettled([
      galleryApi.list(),
      referencesApi.list(),
    ])
    const errors: string[] = []
    let officialItems: GalleryImage[] = []
    let referenceItems: ReferenceImage[] = []
    if (officialResult.status === 'fulfilled') {
      officialItems = Array.isArray(officialResult.value) ? officialResult.value : []
      setOfficial(officialItems)
    } else {
      errors.push(officialResult.reason instanceof Error ? officialResult.reason.message : '官方图库加载失败')
    }
    if (uploadsResult.status === 'fulfilled') {
      referenceItems = uploadsResult.value?.images || []
      setUploads(referenceItems)
    } else {
      errors.push(uploadsResult.reason instanceof Error ? uploadsResult.reason.message : '参考图加载失败')
    }
    if (!initialTabApplied.current) {
      initialTabApplied.current = true
      if (officialItems.length === 0 && referenceItems.length > 0) setTab('uploads')
    }
    setError(errors.length > 0 ? errors.join('；') : null)
    setLoading(false)
  }, [])

  useEffect(() => {
    void loadData()
  }, [loadData])

  useEffect(() => {
    setCategory('all')
  }, [tab])

  useEffect(() => {
    if (!preview) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setPreview(null)
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [preview])

  const categories = useMemo(() => {
    const source = tab === 'official' ? official.map((item) => item.category) : uploads.map((item) => item.category)
    return Array.from(new Set(source.filter(Boolean) as string[])).sort()
  }, [tab, official, uploads])

  const filteredOfficial = useMemo(() => {
    const query = search.trim().toLowerCase()
    return official.filter((item) => {
      if (category !== 'all' && item.category !== category) return false
      if (!query) return true
      const haystack = [item.title, item.name, item.year, item.conference, item.category, ...(item.tags || [])]
        .filter(Boolean)
        .join(' ')
        .toLowerCase()
      return haystack.includes(query)
    })
  }, [official, category, search])

  const filteredUploads = useMemo(() => {
    const query = search.trim().toLowerCase()
    return uploads.filter((item) => {
      if (category !== 'all' && item.category !== category) return false
      if (!query) return true
      return `${item.name} ${item.category}`.toLowerCase().includes(query)
    })
  }, [uploads, category, search])

  const total = tab === 'official' ? official.length : uploads.length
  const visibleCount = tab === 'official' ? filteredOfficial.length : filteredUploads.length
  const hasLoadedItems = total > 0

  const useAsReference = (url: string, name?: string) => {
    navigate('/editor', { state: { selectedReferenceImage: url, referenceImageName: name } })
  }

  const handleUpload = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    if (!file.type.startsWith('image/')) {
      toast.error('请选择图片文件（PNG、JPG、WebP 等）')
      return
    }
    if (file.size > MAX_UPLOAD_BYTES) {
      toast.error('图片不能超过 10 MB')
      return
    }
    setUploading(true)
    try {
      const name = file.name.replace(/\.[^.]+$/, '')
      const response = await referencesApi.upload(file, name, 'custom')
      if (response?.success === false) throw new Error(response.message || '上传失败')
      toast.success('参考图已上传')
      setTab('uploads')
      const refreshed = await referencesApi.list()
      setUploads(refreshed?.images || [])
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '上传失败，请稍后重试')
    } finally {
      setUploading(false)
    }
  }

  const confirmDelete = async () => {
    if (!deleteTarget) return
    setDeleting(true)
    try {
      await referencesApi.delete(deleteTarget.id)
      setUploads((prev) => prev.filter((item) => item.id !== deleteTarget.id))
      setDeleteTarget(null)
      toast.success('参考图已删除')
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '删除失败，请稍后重试')
    } finally {
      setDeleting(false)
    }
  }

  return (
    <div className="mx-auto max-w-[1240px] px-5 pb-16 pt-7 md:px-8 md:pt-10">
      <header className="flex flex-wrap items-end justify-between gap-5">
        <div>
          <p className="eyebrow">Reference library</p>
          <h1 className="mt-2.5 text-[30px] font-extrabold tracking-[-0.025em] text-ink md:text-[36px]">
            素材库<span className="font-serif font-normal italic text-accent">.</span>
          </h1>
          <p className="mt-2 max-w-xl text-[14px] leading-6 text-ink-soft">
            从真实论文插图中寻找构图灵感，或上传你自己的参考图。选中的图片可直接带入编辑器作为风格参考。
          </p>
        </div>
        <div className="flex items-center gap-2">
          <input
            ref={fileRef}
            type="file"
            accept="image/*"
            className="hidden"
            onChange={(event) => void handleUpload(event)}
          />
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            disabled={uploading}
            className="btn-secondary"
          >
            {uploading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />}
            {uploading ? '上传中…' : '上传参考图'}
          </button>
        </div>
      </header>

      <div className="mt-7 flex flex-col gap-4 rounded-2xl border border-line bg-white/70 p-2.5 md:flex-row md:items-center md:justify-between">
        <div className="inline-flex w-fit rounded-xl border border-line bg-paper p-1">
          <button
            type="button"
            onClick={() => setTab('official')}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-bold transition ${
              tab === 'official' ? 'bg-white text-ink shadow-sm' : 'text-ink-soft hover:text-ink'
            }`}
          >
            <BookOpen className="h-3.5 w-3.5" />
            官方图库
            <span className="ml-0.5 font-mono text-[10px] font-medium text-ink-muted">{official.length}</span>
          </button>
          <button
            type="button"
            onClick={() => setTab('uploads')}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-bold transition ${
              tab === 'uploads' ? 'bg-white text-ink shadow-sm' : 'text-ink-soft hover:text-ink'
            }`}
          >
            <ImageIcon className="h-3.5 w-3.5" />
            参考图
            <span className="ml-0.5 font-mono text-[10px] font-medium text-ink-muted">{uploads.length}</span>
          </button>
        </div>

        <div className="flex flex-1 flex-col gap-2 sm:flex-row sm:items-center md:justify-end">
          <div className="relative min-w-0 flex-1 sm:max-w-[280px]">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-muted" />
            <input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder={tab === 'official' ? '搜索标题、会议、标签…' : '搜索参考图…'}
              className="field h-10 py-0 pl-8 text-xs"
            />
          </div>
          <select
            value={category}
            onChange={(event) => setCategory(event.target.value)}
            className="field h-10 w-auto py-0 text-xs"
            aria-label="按分类筛选"
          >
            <option value="all">全部分类</option>
            {categories.map((item) => (
              <option key={item} value={item}>{item}</option>
            ))}
          </select>
          <button type="button" onClick={() => void loadData()} className="icon-btn h-10 w-10 border border-line bg-white" aria-label="刷新素材库">
            <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {error && (
        <div className="mt-4 flex items-center justify-between gap-3 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-800">
          <span>{error}</span>
          <button type="button" onClick={() => void loadData()} className="shrink-0 font-bold underline underline-offset-2">重试</button>
        </div>
      )}

      <section className="mt-6">
        {loading ? (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {[0, 1, 2, 3, 4, 5, 6, 7].map((item) => (
              <div key={item} className="card overflow-hidden">
                <div className="aspect-[4/3] animate-soft-pulse bg-paper" />
                <div className="space-y-2 p-3.5">
                  <div className="h-3 w-4/5 animate-soft-pulse rounded-full bg-paper" />
                  <div className="h-2.5 w-2/5 animate-soft-pulse rounded-full bg-paper" />
                </div>
              </div>
            ))}
          </div>
        ) : visibleCount === 0 ? (
          <div className="card flex flex-col items-center px-6 py-16 text-center">
            <span className="flex h-14 w-14 items-center justify-center rounded-2xl border border-line bg-paper text-ink-muted">
              {search ? <Search className="h-5 w-5" /> : <ImageIcon className="h-5 w-5" />}
            </span>
            <h2 className="mt-4 text-[15px] font-extrabold text-ink">
              {search
                ? '没有找到匹配的素材'
                : tab === 'official'
                  ? hasLoadedItems
                    ? '这个分类下暂无素材'
                    : '官方图库暂时为空'
                  : '还没有参考图'}
            </h2>
            <p className="mt-1.5 max-w-md text-[13px] leading-6 text-ink-soft">
              {search
                ? '试试更短的关键词，或切换分类重新查看。'
                : tab === 'official'
                  ? '当前部署尚未加载官方参考图库。你仍然可以上传自己的参考图片，生成时同样会使用它们。'
                  : '上传一张论文插图或风格参考，生成时 LabCanvas 会自动参考它的构图与色彩。'}
            </p>
            <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
              {search && (
                <button type="button" onClick={() => { setSearch(''); setCategory('all') }} className="btn-secondary">
                  清除筛选
                </button>
              )}
              {tab === 'uploads' && !search && (
                <button type="button" onClick={() => fileRef.current?.click()} className="btn-primary">
                  <Upload className="h-4 w-4" />
                  上传参考图
                </button>
              )}
              {tab === 'official' && !search && !hasLoadedItems && (
                <button type="button" onClick={() => setTab('uploads')} className="btn-primary">
                  <ImageIcon className="h-4 w-4" />
                  查看参考图
                </button>
              )}
            </div>
          </div>
        ) : tab === 'official' ? (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {filteredOfficial.map((item) => (
              <article key={item.id} className="group card overflow-hidden transition duration-300 hover:-translate-y-0.5 hover:shadow-lift">
                <button
                  type="button"
                  onClick={() => setPreview(item)}
                  className="relative block aspect-[4/3] w-full overflow-hidden bg-paper text-left"
                  aria-label={`预览 ${item.title || item.name}`}
                >
                  <img
                    src={officialImage(item)}
                    alt={item.title || item.name || '参考图'}
                    loading="lazy"
                    className="h-full w-full object-cover transition duration-500 group-hover:scale-[1.03]"
                  />
                  <span className="absolute inset-0 bg-gradient-to-t from-ink/45 via-transparent to-transparent opacity-0 transition group-hover:opacity-100" />
                  <span className="absolute left-3 top-3 rounded-full border border-white/40 bg-ink/55 px-2 py-1 font-mono text-[9px] uppercase tracking-[0.1em] text-white backdrop-blur">
                    {item.category || 'reference'}
                  </span>
                </button>
                <div className="flex items-start justify-between gap-2.5 p-3.5">
                  <div className="min-w-0">
                    <h2 className="line-clamp-2 text-[12.5px] font-bold leading-[1.45] text-ink">
                      {item.title || item.name}
                    </h2>
                    <p className="mt-1.5 truncate text-[11px] text-ink-muted">
                      {[item.year, item.conference].filter(Boolean).join(' · ') || 'Reference figure'}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => useAsReference(officialFull(item), item.title || item.name)}
                    className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-line text-ink-soft transition hover:border-accent hover:bg-accent hover:text-white"
                    aria-label="用作参考"
                    title="用作参考"
                  >
                    <ArrowUpRight className="h-4 w-4" />
                  </button>
                </div>
              </article>
            ))}
          </div>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {filteredUploads.map((item) => (
              <article key={item.id} className="group card overflow-hidden transition duration-300 hover:-translate-y-0.5 hover:shadow-lift">
                <button
                  type="button"
                  onClick={() => useAsReference(item.full_url, item.name)}
                  className="relative block aspect-[4/3] w-full overflow-hidden bg-paper text-left"
                  aria-label={`使用参考图 ${item.name}`}
                >
                  <img
                    src={item.thumbnail_url || item.full_url}
                    alt={item.name}
                    loading="lazy"
                    className="h-full w-full object-cover transition duration-500 group-hover:scale-[1.03]"
                  />
                  <span className="absolute inset-0 flex items-center justify-center bg-ink/35 opacity-0 transition group-hover:opacity-100">
                    <span className="rounded-full bg-white px-3 py-1.5 text-[11px] font-bold text-ink shadow-sm">用作参考</span>
                  </span>
                </button>
                <div className="flex items-start justify-between gap-2.5 p-3.5">
                  <div className="min-w-0">
                    <h2 className="truncate text-[12.5px] font-bold text-ink">{item.name}</h2>
                    <p className="mt-1.5 truncate text-[11px] text-ink-muted">{item.is_default ? '内置参考' : '我的上传'} · {item.category || 'custom'}</p>
                  </div>
                  {!item.is_default && (
                    <button
                      type="button"
                      onClick={() => setDeleteTarget(item)}
                      className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-ink-muted transition hover:bg-red-50 hover:text-red-600"
                      aria-label={`删除 ${item.name}`}
                      title="删除"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              </article>
            ))}
          </div>
        )}
      </section>

      <footer className="mt-10 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-5 text-[11px] text-ink-muted">
        <span>当前分类共 {visibleCount} 张素材</span>
        <span className="font-mono text-[9.5px] uppercase tracking-[0.12em]">Official gallery + your own references</span>
      </footer>

      {preview && (
        <div
          className="fixed inset-0 z-[120] flex items-end justify-center bg-ink/55 p-0 backdrop-blur-[2px] sm:items-center sm:p-4"
          onClick={() => setPreview(null)}
          role="presentation"
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label={preview.title || preview.name || '素材预览'}
            className="flex max-h-[92dvh] w-full max-w-4xl animate-fade-up flex-col overflow-hidden rounded-t-2xl border border-line bg-white shadow-lift sm:rounded-2xl"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-3.5 sm:px-5">
              <div className="min-w-0">
                <h2 className="truncate text-sm font-extrabold text-ink">{preview.title || preview.name}</h2>
                <p className="mt-0.5 truncate text-[11px] text-ink-muted">
                  {[preview.year, preview.conference, preview.category].filter(Boolean).join(' · ')}
                </p>
              </div>
              <button type="button" onClick={() => setPreview(null)} className="icon-btn" aria-label="关闭预览">
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="flex min-h-0 flex-1 flex-col md:flex-row">
              <div className="flex min-h-[240px] flex-1 items-center justify-center overflow-auto bg-canvas p-4 md:min-h-[420px]">
                <img
                  src={officialFull(preview)}
                  alt={preview.title || preview.name || '参考图'}
                  className="max-h-[62dvh] max-w-full rounded-lg border border-line bg-white object-contain shadow-card"
                />
              </div>
              <div className="flex w-full shrink-0 flex-col border-t border-line p-4 md:w-[280px] md:border-l md:border-t-0 md:p-5">
                {preview.authors && preview.authors.length > 0 && (
                  <p className="text-[12px] leading-5 text-ink-soft">{preview.authors.join(', ')}</p>
                )}
                {preview.abstract && (
                  <p className="mt-3 line-clamp-6 text-[12px] leading-5 text-ink-soft/90">{preview.abstract}</p>
                )}
                {preview.tags && preview.tags.length > 0 && (
                  <div className="mt-3.5 flex flex-wrap gap-1.5">
                    {preview.tags.slice(0, 5).map((tag) => (
                      <span key={tag} className="rounded-full border border-line bg-paper px-2 py-0.5 text-[10px] font-semibold text-ink-soft">
                        {tag}
                      </span>
                    ))}
                  </div>
                )}
                <div className="mt-auto pt-5">
                  <button
                    type="button"
                    onClick={() => useAsReference(officialFull(preview), preview.title || preview.name)}
                    className="btn-primary w-full"
                  >
                    <ArrowUpRight className="h-4 w-4" />
                    用作参考
                  </button>
                  <div className="mt-2 flex flex-wrap gap-3 text-[11px] font-semibold text-ink-soft">
                    {preview.paper_url && (
                      <a href={preview.paper_url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 hover:text-accent">
                        <ExternalLink className="h-3 w-3" /> 论文
                      </a>
                    )}
                    {preview.code_url && (
                      <a href={preview.code_url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 hover:text-accent">
                        <ExternalLink className="h-3 w-3" /> 代码
                      </a>
                    )}
                    {preview.project_url && (
                      <a href={preview.project_url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 hover:text-accent">
                        <ExternalLink className="h-3 w-3" /> 项目页
                      </a>
                    )}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title="删除这张参考图？"
        description={deleteTarget ? `「${deleteTarget.name}」将从你的上传素材中移除，此操作无法撤销。` : undefined}
        confirmLabel="删除"
        loading={deleting}
        onConfirm={() => void confirmDelete()}
        onClose={() => { if (!deleting) setDeleteTarget(null) }}
      />
    </div>
  )
}
