import { useEffect, useRef, useState } from 'react'
import { Link, Outlet, useLocation } from 'react-router-dom'
import { ArrowUpRight, Image as ImageIcon, LayoutDashboard, Menu, Plus, Settings as SettingsIcon, X } from 'lucide-react'
import { useApp } from '../contexts/AppContext'
import Logo from './Logo'

const NAV_ITEMS = [
  { path: '/', label: '工作台', hint: 'Workspace', icon: LayoutDashboard },
  { path: '/gallery', label: '素材库', hint: 'References', icon: ImageIcon },
  { path: '/settings', label: '设置', hint: 'Settings', icon: SettingsIcon },
]

export default function Layout() {
  const location = useLocation()
  const { apiKeyConfigured, settingsLoaded } = useApp()
  const [drawerOpen, setDrawerOpen] = useState(false)
  const scrollRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    setDrawerOpen(false)
  }, [location.pathname])

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: 0 })
  }, [location.pathname])

  useEffect(() => {
    if (!drawerOpen) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setDrawerOpen(false)
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [drawerOpen])

  const isActive = (path: string) => {
    if (path === '/') return location.pathname === '/'
    return location.pathname === path || location.pathname.startsWith(`${path}/`)
  }

  const statusDot = !settingsLoaded
    ? 'bg-ink-muted/50 animate-soft-pulse'
    : apiKeyConfigured
      ? 'bg-emerald-500'
      : 'bg-amber-500'

  return (
    <div className="flex h-dvh overflow-hidden bg-paper text-ink">
      {drawerOpen && (
        <button
          type="button"
          aria-label="关闭侧边栏"
          className="fixed inset-0 z-40 bg-ink/40 backdrop-blur-[2px] lg:hidden"
          onClick={() => setDrawerOpen(false)}
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-50 flex w-[252px] shrink-0 flex-col border-r border-line bg-[#F1EEE7] px-4 pb-5 pt-5 transition-transform duration-300 ease-out lg:static lg:translate-x-0 ${
          drawerOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex items-start justify-between">
          <Link to="/" className="rounded-xl px-1 py-0.5" aria-label="LabCanvas 首页">
            <Logo />
          </Link>
          <button
            type="button"
            onClick={() => setDrawerOpen(false)}
            className="icon-btn -mr-1 -mt-1 lg:hidden"
            aria-label="关闭菜单"
          >
            <X className="h-5 w-5" />
          </button>
        </div>
        <p className="mt-2.5 px-1 text-[11px] font-medium leading-4 tracking-[0.02em] text-ink-soft/80">
          AI figure studio for researchers
        </p>

        <Link to="/editor" className="btn-primary mt-6 w-full justify-between px-4 py-3">
          <span className="inline-flex items-center gap-2">
            <Plus className="h-4 w-4" />
            新建图表
          </span>
          <span className="font-mono text-[10px] font-medium tracking-wider text-white/65">NEW</span>
        </Link>

        <p className="eyebrow mt-7 px-2">Workspace</p>
        <nav className="mt-2 space-y-1" aria-label="主导航">
          {NAV_ITEMS.map(({ path, label, hint, icon: Icon }) => {
            const active = isActive(path)
            return (
              <Link
                key={path}
                to={path}
                className={`group flex items-center gap-3 rounded-xl px-3 py-2.5 text-[13.5px] font-bold transition ${
                  active
                    ? 'border border-line bg-white text-ink shadow-[0_2px_8px_-4px_rgba(20,22,26,.2)]'
                    : 'border border-transparent text-ink-soft hover:bg-white/50 hover:text-ink'
                }`}
              >
                <Icon className={`h-[18px] w-[18px] shrink-0 ${active ? 'text-accent' : 'text-ink-muted group-hover:text-ink-soft'}`} />
                <span>{label}</span>
                <span className="ml-auto font-mono text-[9px] font-medium uppercase tracking-[0.12em] text-ink-muted/70">{hint}</span>
              </Link>
            )
          })}
        </nav>

        <div className="mt-auto">
          <Link
            to="/settings"
            className="block rounded-2xl border border-line bg-white/70 p-3.5 transition hover:border-ink/20 hover:bg-white"
          >
            <div className="flex items-center gap-2">
              <span className={`h-2 w-2 rounded-full ${statusDot}`} />
              <span className="text-xs font-bold text-ink">
                {!settingsLoaded ? '正在检查模型服务…' : apiKeyConfigured ? '免费模型已就绪' : 'API Key 未配置'}
              </span>
              <ArrowUpRight className="ml-auto h-3.5 w-3.5 text-ink-muted" />
            </div>
            <p className="mt-1.5 text-[11px] leading-[1.55] text-ink-soft/85">
              {apiKeyConfigured
                ? 'GLM-4-Flash · CogView-3-Flash，仅使用免费模型。'
                : '配置智谱 AI Key 后即可开始生成。'}
            </p>
          </Link>
          <div className="mt-3.5 flex items-center justify-between px-1 font-mono text-[9.5px] uppercase tracking-[0.12em] text-ink-muted/75">
            <span>LabCanvas v0.27.0</span>
            <span>Local data</span>
          </div>
        </div>
      </aside>

      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        <header className="flex h-14 shrink-0 items-center justify-between border-b border-line/80 bg-paper/95 px-3 backdrop-blur lg:hidden">
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setDrawerOpen(true)}
              className="icon-btn"
              aria-label="打开菜单"
            >
              <Menu className="h-5 w-5" />
            </button>
            <Link to="/" className="rounded-lg px-1 py-1" aria-label="LabCanvas 首页">
              <Logo />
            </Link>
          </div>
          <Link to="/settings" className="inline-flex items-center gap-2 rounded-full border border-line bg-white px-3 py-1.5 text-[11px] font-bold text-ink-soft">
            <span className={`h-1.5 w-1.5 rounded-full ${statusDot}`} />
            {!settingsLoaded ? '检查中' : apiKeyConfigured ? '模型已就绪' : '需配置 Key'}
          </Link>
        </header>

        <div ref={scrollRef} className="min-h-0 flex-1 overflow-y-auto">
          <Outlet />
        </div>
      </div>
    </div>
  )
}
