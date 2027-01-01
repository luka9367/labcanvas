import { forwardRef, useCallback, useEffect, useImperativeHandle, useRef, useState } from 'react'
import { AlertCircle, ExternalLink, Loader2, RefreshCw, Sparkles } from 'lucide-react'
import type { FigureQuality } from '../types'

export interface DrawIOEditorHandle {
  getXml: () => Promise<string>
  exportAs: (format: 'png' | 'svg') => Promise<string>
  isReady: () => boolean
  loadXml: (xml: string) => void
}

interface DrawIOEditorProps {
  xml?: string | null
  svg?: string | null
  quality?: FigureQuality | null
  imageUrl?: string | null
  isGenerating?: boolean
  generatingLabel?: string
  onFocusPrompt?: () => void
}

const DRAWIO_URL =
  (import.meta.env.VITE_DRAWIO_URL as string | undefined) ||
  'https://embed.diagrams.net/?embed=1&proto=json&spin=1&libraries=1&ui=min'
const INIT_TIMEOUT = 12000

const DrawIOEditor = forwardRef<DrawIOEditorHandle, DrawIOEditorProps>(
  ({ xml, svg, imageUrl, isGenerating = false, generatingLabel = '', onFocusPrompt }, ref) => {
    const iframeRef = useRef<HTMLIFrameElement>(null)
    const latestXmlRef = useRef<string>(xml || '')
    const readyRef = useRef(false)
    const [status, setStatus] = useState<'loading' | 'ready' | 'error'>('loading')
    const [error, setError] = useState<string | null>(null)
    const [reloadKey, setReloadKey] = useState(0)
    const [imageError, setImageError] = useState(false)
    const [viewMode, setViewMode] = useState<'editor' | 'svg'>('editor')

    const postToFrame = useCallback((payload: Record<string, unknown>) => {
      const frame = iframeRef.current?.contentWindow
      if (!frame) return false
      try {
        frame.postMessage(JSON.stringify(payload), '*')
        return true
      } catch {
        return false
      }
    }, [])

    const loadXml = useCallback((xmlData: string) => {
      if (!xmlData) return
      if (!readyRef.current) {
        latestXmlRef.current = xmlData
        return
      }
      const ok = postToFrame({ action: 'load', xml: xmlData, autosave: 1 })
      if (!ok) setError('无法连接到画布编辑器，请重试')
    }, [postToFrame])

    // Initialise / retry timer for the embedded editor
    useEffect(() => {
      readyRef.current = false
      setStatus('loading')
      setError(null)
      const timer = window.setTimeout(() => {
        if (!readyRef.current) {
          setStatus('error')
          setError('画布编辑器加载超时。请检查网络连接，或确认当前网络可以访问 embed.diagrams.net。')
        }
      }, INIT_TIMEOUT)
      return () => window.clearTimeout(timer)
    }, [reloadKey])

    // Export request helper (draw.io JSON protocol)
    const requestExport = useCallback(
      (format: 'xml' | 'png' | 'svg', timeoutMs = 12000): Promise<string> =>
        new Promise((resolve, reject) => {
          if (!iframeRef.current?.contentWindow || !readyRef.current) {
            reject(new Error('画布编辑器尚未就绪'))
            return
          }
          let settled = false
          const cleanup = () => {
            window.removeEventListener('message', onMessage)
            window.clearTimeout(timer)
          }
          const onMessage = (event: MessageEvent) => {
            if (event.source !== iframeRef.current?.contentWindow) return
            if (typeof event.data !== 'string') return
            let msg: any
            try {
              msg = JSON.parse(event.data)
            } catch {
              return
            }
            if (msg.event === 'export') {
              settled = true
              cleanup()
              if (typeof msg.data === 'string' && msg.data.length > 0) resolve(msg.data)
              else reject(new Error('导出内容为空'))
            } else if (msg.event === 'error') {
              settled = true
              cleanup()
              reject(new Error(msg.message || '导出失败'))
            }
          }
          const timer = window.setTimeout(() => {
            if (settled) return
            cleanup()
            reject(new Error('导出超时，请稍后重试'))
          }, timeoutMs)
          window.addEventListener('message', onMessage)
          const sent = postToFrame({
            action: 'export',
            format,
            border: 10,
            crop: true,
            shadow: false,
          })
          if (!sent) {
            settled = true
            cleanup()
            reject(new Error('画布编辑器尚未就绪'))
          }
        }),
      [postToFrame]
    )

    // Incoming messages from draw.io
    useEffect(() => {
      const onMessage = (event: MessageEvent) => {
        if (event.source !== iframeRef.current?.contentWindow) return
        if (typeof event.data !== 'string') return
        let msg: any
        try {
          msg = JSON.parse(event.data)
        } catch {
          return
        }
        switch (msg.event) {
          case 'init':
            readyRef.current = true
            setStatus('ready')
            setError(null)
            if (latestXmlRef.current) loadXml(latestXmlRef.current)
            break
          case 'autosave':
          case 'save':
            if (typeof msg.xml === 'string') latestXmlRef.current = msg.xml
            break
          case 'export':
            if (msg.format === 'xml' && typeof msg.data === 'string' && msg.data.trim().startsWith('<')) {
              latestXmlRef.current = msg.data
            }
            break
          case 'error':
            setStatus('error')
            setError(msg.message || '画布编辑器返回错误')
            break
          default:
            break
        }
      }
      window.addEventListener('message', onMessage)
      return () => window.removeEventListener('message', onMessage)
    }, [loadXml])

    useEffect(() => {
      latestXmlRef.current = xml || ''
      if (xml && readyRef.current) loadXml(xml)
    }, [xml, loadXml])

    useEffect(() => {
      setImageError(false)
    }, [imageUrl])

    useEffect(() => {
      if (svg && status === 'error') setViewMode('svg')
    }, [svg, status])

    useEffect(() => {
      if (!svg) setViewMode('editor')
    }, [svg])

    useImperativeHandle(
      ref,
      () => ({
        isReady: () => readyRef.current,
        loadXml,
        getXml: async () => {
          if (!readyRef.current || !iframeRef.current?.contentWindow) return latestXmlRef.current
          try {
            const data = await requestExport('xml', 2500)
            if (typeof data === 'string' && data.trim().startsWith('<')) latestXmlRef.current = data
          } catch {
            /* fall back to the last known XML */
          }
          return latestXmlRef.current
        },
        exportAs: async (format: 'png' | 'svg') => {
          if (!readyRef.current) throw new Error('画布编辑器尚未就绪，请稍候再试')
          return requestExport(format, 15000)
        },
      }),
      [loadXml, requestExport]
    )

    const retry = () => {
      setImageError(false)
      setReloadKey((value) => value + 1)
    }

    const showImage = Boolean(imageUrl) && !xml && !svg && !imageError
    const showSvg = Boolean(svg) && viewMode === 'svg' && !isGenerating
    let overlay: 'generating' | 'svg' | 'image' | 'image-error' | 'loading' | 'error' | 'empty' | 'none' = 'none'
    if (isGenerating) overlay = 'generating'
    else if (showSvg) overlay = 'svg'
    else if (showImage) overlay = 'image'
    else if (imageError && !xml && !svg) overlay = 'image-error'
    else if (status === 'loading') overlay = 'loading'
    else if (status === 'error' && !svg) overlay = 'error'
    else if (!xml && !svg) overlay = 'empty'

    const iframeVisible = Boolean(xml) && status === 'ready' && viewMode === 'editor' && !isGenerating

    return (
      <div className="relative h-full w-full overflow-hidden bg-canvas">
        {overlay === 'generating' && (
          <div className="absolute inset-0 z-20 flex flex-col items-center justify-center bg-white/92 px-6 text-center backdrop-blur-sm">
            <div className="relative flex h-16 w-16 items-center justify-center">
              <span className="absolute inset-0 rounded-2xl border border-accent/20 bg-accent-soft" />
              <span className="absolute inset-0 animate-ping rounded-2xl border border-accent/20" />
              <Loader2 className="relative h-6 w-6 animate-spin text-accent" />
            </div>
            <p className="mt-5 text-sm font-bold text-ink">正在生成图表…</p>
            <p className="mt-1.5 max-w-xs text-[12.5px] leading-5 text-ink-soft">
              {generatingLabel || 'AI 正在分析你的描述并规划图表结构，请稍候。'}
            </p>
            <p className="mt-4 font-mono text-[10px] uppercase tracking-[0.14em] text-ink-muted">可以随时停止生成</p>
          </div>
        )}

        {overlay === 'svg' && svg && (
          <div className="absolute inset-0 z-10 flex flex-col bg-canvas">
            {status === 'error' && (
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-amber-200 bg-amber-50 px-4 py-2 text-[11.5px] leading-5 text-amber-800">
                <span>draw.io 编辑器暂不可用，已切换到确定性 SVG 预览。仍可导出 SVG / PNG 或下载 .drawio 文件。</span>
                <button type="button" onClick={retry} className="inline-flex items-center gap-1 font-bold underline underline-offset-2">
                  <RefreshCw className="h-3 w-3" />
                  重试编辑器
                </button>
              </div>
            )}
            <div className="flex flex-1 items-start justify-center overflow-auto p-4 md:p-6">
              <img
                src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`}
                alt="生成的学术图表 SVG 预览"
                className="max-w-full rounded-xl border border-line bg-white shadow-card"
              />
            </div>
          </div>
        )}

        {overlay === 'image' && imageUrl && (
          <div className="absolute inset-0 z-10 flex items-center justify-center overflow-auto bg-canvas p-4 md:p-6">
            <img
              src={imageUrl}
              alt="生成的图表"
              className="max-h-full max-w-full rounded-xl border border-line bg-white object-contain shadow-card"
              onError={() => setImageError(true)}
            />
          </div>
        )}

        {overlay === 'loading' && (
          <div className="absolute inset-0 z-10 flex flex-col items-center justify-center bg-canvas px-6 text-center">
            <Loader2 className="h-6 w-6 animate-spin text-accent" />
            <p className="mt-3 text-[13px] font-semibold text-ink">正在准备画布编辑器…</p>
            <p className="mt-1 text-xs text-ink-soft">首次加载需要几秒，取决于当前网络。</p>
          </div>
        )}

        {overlay === 'image-error' && (
          <div className="absolute inset-0 z-10 flex flex-col items-center justify-center bg-canvas px-6 text-center">
            <span className="flex h-11 w-11 items-center justify-center rounded-full bg-red-50 text-red-600">
              <AlertCircle className="h-5 w-5" />
            </span>
            <p className="mt-4 text-sm font-bold text-ink">图片加载失败</p>
            <p className="mt-1.5 max-w-xs text-[12.5px] leading-5 text-ink-soft">
              可能是图片链接已过期或网络不可用。你可以重新生成一次。
            </p>
            <button type="button" onClick={retry} className="btn-secondary mt-4">
              <RefreshCw className="h-4 w-4" />
              重试
            </button>
          </div>
        )}

        {overlay === 'error' && (
          <div className="absolute inset-0 z-10 flex flex-col items-center justify-center bg-canvas px-6 text-center">
            <span className="flex h-11 w-11 items-center justify-center rounded-full bg-amber-50 text-amber-600">
              <AlertCircle className="h-5 w-5" />
            </span>
            <p className="mt-4 text-sm font-bold text-ink">画布编辑器加载失败</p>
            <p className="mt-1.5 max-w-sm text-[12.5px] leading-5 text-ink-soft">
              {error || '无法连接到 draw.io 编辑器。'}
            </p>
            <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
              <button type="button" onClick={retry} className="btn-primary h-9 px-4 text-xs">
                <RefreshCw className="h-3.5 w-3.5" />
                重试
              </button>
              <a
                href="https://app.diagrams.net/"
                target="_blank"
                rel="noopener noreferrer"
                className="btn-secondary h-9 px-4 text-xs"
              >
                <ExternalLink className="h-3.5 w-3.5" />
                打开 diagrams.net
              </a>
            </div>
            <p className="mt-3 max-w-sm text-[11px] leading-5 text-ink-muted">
              你仍可通过右上角「导出」下载 .drawio 文件，或使用「图像」模式生成高保真插图。
            </p>
          </div>
        )}

        {overlay === 'empty' && (
          <div className="absolute inset-0 z-10 flex flex-col items-center justify-center bg-canvas px-6 text-center">
            <div className="paper-lines flex h-16 w-20 items-center justify-center rounded-2xl border border-line bg-white shadow-card">
              <svg viewBox="0 0 90 56" className="h-10 w-auto" aria-hidden="true">
                <rect x="6" y="18" width="24" height="16" rx="4" fill="#fff" stroke="#CFC8BC" />
                <rect x="56" y="9" width="26" height="16" rx="4" fill="#14161A" />
                <rect x="56" y="32" width="26" height="16" rx="4" fill="#fff" stroke="#CFC8BC" />
                <path d="M30 26 C42 26 44 17 56 17 M30 28 C42 28 44 40 56 40" fill="none" stroke="#B8B2A7" strokeWidth="1.4" />
              </svg>
            </div>
            <h3 className="mt-4 text-[15px] font-extrabold text-ink">画布已就绪</h3>
            <p className="mt-1.5 max-w-xs text-[12.5px] leading-5 text-ink-soft">
              在左侧描述你的图表并点击「生成」，结果会出现在这里，可直接编辑并导出。
            </p>
            {onFocusPrompt && (
              <button type="button" onClick={onFocusPrompt} className="btn-secondary mt-4 h-9 px-4 text-xs">
                <Sparkles className="h-3.5 w-3.5" />
                去写描述
              </button>
            )}
          </div>
        )}

        {svg && !isGenerating && (xml || status === 'error') && (
          <div className="absolute right-3 top-3 z-30 flex items-center gap-1 rounded-xl border border-line bg-white/95 p-1 shadow-sm backdrop-blur">
            <button
              type="button"
              onClick={() => setViewMode('svg')}
              className={`rounded-lg px-2.5 py-1 text-[11px] font-bold transition ${
                viewMode === 'svg' ? 'bg-ink text-white' : 'text-ink-soft hover:bg-paper hover:text-ink'
              }`}
            >
              SVG 预览
            </button>
            <button
              type="button"
              onClick={() => setViewMode('editor')}
              disabled={status !== 'ready'}
              className={`rounded-lg px-2.5 py-1 text-[11px] font-bold transition disabled:opacity-40 ${
                viewMode === 'editor' ? 'bg-ink text-white' : 'text-ink-soft hover:bg-paper hover:text-ink'
              }`}
            >
              draw.io 编辑
            </button>
          </div>
        )}

        <iframe
          key={reloadKey}
          ref={iframeRef}
          src={DRAWIO_URL}
          title="LabCanvas 图表编辑器"
          className={`absolute inset-0 h-full w-full border-0 transition-opacity duration-300 ${
            iframeVisible ? 'z-0 opacity-100' : 'pointer-events-none z-0 opacity-0'
          }`}
          sandbox="allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox allow-forms allow-downloads"
          onError={() => {
            setStatus('error')
            setError('无法加载画布编辑器，请检查网络连接后重试。')
          }}
        />
      </div>
    )
  }
)

DrawIOEditor.displayName = 'DrawIOEditor'

export default DrawIOEditor
