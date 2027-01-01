import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { BookOpen, Image as ImageIcon, Loader2, RefreshCw, Search, Trash2, Upload, X } from 'lucide-react'
import { galleryApi, referencesApi } from '../services/api'
import { useToast } from './Toast'
import ConfirmDialog from './ConfirmDialog'

interface PickerItem {
  id: string
  name: string
  subtitle: string
  thumb: string
  full: string
  category: string
  official: boolean
  isDefault: boolean
}

interface ReferenceGalleryProps {
  isOpen: boolean
  onClose: () => void
  onSelect: (imageUrl: string, name?: string) => void
}

const MAX_UPLOAD_BYTES = 10 * 1024 * 1024

export default function ReferenceGallery({ isOpen, onClose, onSelect }: ReferenceGalleryProps) {
  const toast = useToast()
  const [tab, setTab] = useState<'official' | 'uploads'>('official')
  const [official, setOfficial] = useState<PickerItem[]>([])
  const [uploads, setUploads] = useState<PickerItem[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [category, setCategory] = useState('all')
  const [uploading, setUploading] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState<PickerItem | null>(null)
  const [deleting, setDeleting] = useState(false)
  const searchRef = useRef<HTMLInputElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const autoSwitched = useRef(false)

  const loadOfficial = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const response = await galleryApi.list()
      const items = Array.isArray(response) ? response : []
      if (items.length === 0 && !autoSwitched.current) {
        autoSwitched.current = true
        setTab('uploads')
        return
      }
      setOfficial(
        items.map((item: any) => ({
          id: item.id,
          name: item.title || item.name || '参考图',
          subtitle: [item.year, item.conference].filter(Boolean).join(' · ') || item.category || 'Reference',
          thumb: item.thumbnail_url || item.image_url || '',
          full: item.image_url || item.thumbnail_url || '',
          category: item.category || 'general',
          official: true,
          isDefault: false,
        }))
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : '图库加载失败')
    } finally {
      setLoading(false)
    }
  }, [])

  const loadUploads = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const response = await referencesApi.list()
      const images = response?.images || []
      setUploads(
        images.map((item: any) => ({
          id: item.id,
          name: item.name || '我的参考图',
          subtitle: `${item.is_default ? '内置参考' : '我的上传'} · ${item.category || 'custom'}`,
          thumb: item.thumbnail_url || item.full_url || '',
          full: item.full_url || item.thumbnail_url || '',
          category: item.category || 'custom',
          official: false,
          isDefault: Boolean(item.is_default),
        }))
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : '参考图加载失败')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    if (!isOpen) return
    setSearch('')
    setCategory('all')
    if (tab === 'official') void loadOfficial()
    else void loadUploads()
  }, [isOpen, tab, loadOfficial, loadUploads])

  useEffect(() => {
    if (!isOpen) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [isOpen, onClose])

  const source = tab === 'official' ? official : uploads
  const categories = useMemo(
    () => Array.from(new Set(source.map((item) => item.category).filter(Boolean))).sort(),
    [source]
  )

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return source.filter((item) => {
      const matchesCategory = category === 'all' || item.category === category
      const matchesSearch = !q || `${item.name} ${item.subtitle} ${item.category}`.toLowerCase().includes(q)
      return matchesCategory && matchesSearch
    })
  }, [source, search, category])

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
      await loadUploads()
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
      toast.error(err instanceof Error ? err.message : '删除失败')
    } finally {
      setDeleting(false)
    }
  }

  if (!isOpen) return null

  return (
    <div
      className="fixed inset-0 z-[130] flex items-end justify-center bg-ink/50 p-0 backdrop-blur-[2px] sm:items-center sm:p-4"
      onClick={onClose}
      role="presentation"
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="reference-picker-title"
        className="flex max-h-[92dvh] w-full max-w-5xl animate-fade-up flex-col overflow-hidden rounded-t-2xl border border-line bg-white shadow-lift sm:max-h-[86vh] sm:rounded-2xl"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-3 border-b border-line px-5 py-4 sm:px-6">
          <div>
            <p className="eyebrow">Reference picker</p>
            <h2 id="reference-picker-title" className="mt-1 text-lg font-extrabold tracking-[-0.01em] text-ink">
              选择参考图
            </h2>
          </div>
          <button type="button" onClick={onClose} className="icon-btn" aria-label="关闭素材库">
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex flex-col gap-3 border-b border-line px-5 py-3.5 sm:flex-row sm:items-center sm:justify-between sm:px-6">
          <div className="inline-flex w-fit rounded-xl border border-line bg-paper p-1">
            <button
              type="button"
              onClick={() => setTab('official')}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-bold transition ${
                tab === 'official' ? 'bg-white text-ink shadow-sm' : 'text-ink-soft hover:text-ink'
              }`}
            >
              <BookOpen className="h-3.5 w-3.5" />
              官方图库
            </button>
            <button
              type="button"
              onClick={() => setTab('uploads')}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-bold transition ${
                tab === 'uploads' ? 'bg-white text-ink shadow-sm' : 'text-ink-soft hover:text-ink'
              }`}
            >
              <ImageIcon className="h-3.5 w-3.5" />
              参考图
            </button>
          </div>

          <div className="flex flex-1 flex-col gap-2 sm:flex-row sm:items-center sm:justify-end">
            <div className="relative min-w-0 flex-1 sm:max-w-[230px]">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-muted" />
              <input
                ref={searchRef}
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="搜索标题、会议或标签"
                className="field h-9 py-0 pl-8 text-xs"
              />
            </div>
            <select
              value={category}
              onChange={(event) => setCategory(event.target.value)}
              className="field h-9 w-auto py-0 text-xs"
              aria-label="按分类筛选"
            >
              <option value="all">全部分类</option>
              {categories.map((item) => (
                <option key={item} value={item}>{item}</option>
              ))}
            </select>
            {tab === 'uploads' && (
              <>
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
                  className="btn-secondary h-9 px-3 text-xs"
                >
                  {uploading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />}
                  {uploading ? '上传中…' : '上传图片'}
                </button>
              </>
            )}
          </div>
        </div>

        <div className="min-h-[280px] flex-1 overflow-y-auto p-5 sm:p-6">
          {loading ? (
            <div className="flex flex-col items-center justify-center py-16 text-ink-soft">
              <Loader2 className="h-6 w-6 animate-spin text-accent" />
              <p className="mt-3 text-[13px]">正在加载素材…</p>
            </div>
          ) : error ? (
            <div className="flex flex-col items-center justify-center py-14 text-center">
              <p className="text-sm font-bold text-ink">加载失败</p>
              <p className="mt-1.5 max-w-sm text-[12.5px] text-ink-soft">{error}</p>
              <button
                type="button"
                onClick={() => (tab === 'official' ? void loadOfficial() : void loadUploads())}
                className="btn-secondary mt-4"
              >
                <RefreshCw className="h-4 w-4" />
                重试
              </button>
            </div>
          ) : filtered.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-14 text-center">
              <span className="flex h-12 w-12 items-center justify-center rounded-2xl border border-line bg-paper text-ink-muted">
                <ImageIcon className="h-5 w-5" />
              </span>
              <p className="mt-4 text-sm font-bold text-ink">
                {search ? '没有匹配的参考图' : tab === 'official' ? '官方图库暂时为空' : '还没有参考图'}
              </p>
              <p className="mt-1.5 max-w-sm text-[12.5px] leading-5 text-ink-soft">
                {search
                  ? '试试更短的关键词，或切换分类查看全部素材。'
                  : tab === 'official'
                    ? '当前部署未加载官方图库，你可以在「参考图」中添加自己的参考图片。'
                    : '上传一张论文插图或风格参考，后续生成时会自动参考它的构图与风格。'}
              </p>
              {tab === 'uploads' && (
                <button type="button" onClick={() => fileRef.current?.click()} className="btn-primary mt-4">
                  <Upload className="h-4 w-4" />
                  上传图片
                </button>
              )}
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4">
              {filtered.map((item) => (
                <div key={item.id} className="group relative overflow-hidden rounded-xl border border-line bg-white transition hover:border-accent/50 hover:shadow-card">
                  <button
                    type="button"
                    onClick={() => onSelect(item.full, item.name)}
                    className="block w-full text-left"
                    aria-label={`使用参考图 ${item.name}`}
                  >
                    <div className="aspect-[4/3] overflow-hidden bg-paper">
                      {item.thumb ? (
                        <img
                          src={item.thumb}
                          alt={item.name}
                          loading="lazy"
                          className="h-full w-full object-cover transition duration-500 group-hover:scale-[1.03]"
                        />
                      ) : (
                        <div className="flex h-full w-full items-center justify-center text-ink-muted">
                          <ImageIcon className="h-6 w-6" />
                        </div>
                      )}
                    </div>
                    <div className="p-2.5">
                      <p className="line-clamp-2 text-[11.5px] font-bold leading-4 text-ink">{item.name}</p>
                      <p className="mt-1 truncate text-[10px] text-ink-muted">{item.subtitle}</p>
                    </div>
                  </button>
                  <div className="pointer-events-none absolute inset-x-2.5 bottom-[52px] flex justify-end opacity-0 transition group-hover:opacity-100">
                    <span className="pointer-events-auto rounded-lg bg-ink px-2 py-1 text-[10px] font-bold text-white">选择</span>
                  </div>
                  {!item.official && !item.isDefault && (
                    <button
                      type="button"
                      onClick={() => setDeleteTarget(item)}
                      className="absolute right-2 top-2 inline-flex h-7 w-7 items-center justify-center rounded-lg border border-line bg-white/95 text-ink-soft opacity-0 shadow-sm transition hover:bg-red-50 hover:text-red-600 focus-visible:opacity-100 group-hover:opacity-100"
                      aria-label={`删除 ${item.name}`}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="flex items-center justify-between border-t border-line bg-paper/60 px-5 py-3 text-[11px] text-ink-muted sm:px-6">
          <span>共 {filtered.length} 张参考图</span>
          <span className="hidden sm:inline">选择后将作为生成参考图</span>
        </div>
      </div>

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title="删除这张参考图？"
        description={deleteTarget ? `「${deleteTarget.name}」将从你的上传素材中移除。` : undefined}
        confirmLabel="删除"
        loading={deleting}
        onConfirm={() => void confirmDelete()}
        onClose={() => { if (!deleting) setDeleteTarget(null) }}
      />
    </div>
  )
}
