import { useEffect, useState } from 'react'
import {
  AlertCircle,
  ArrowUpRight,
  CheckCircle2,
  ChevronDown,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  RefreshCw,
  Save,
  ShieldCheck,
  Activity,
  Network,
  Sparkles,
  Trash2,
} from 'lucide-react'
import { evalApi, modelsApi, settingsApi } from '../services/api'
import { useApp } from '../contexts/AppContext'
import { useToast } from '../components/Toast'
import ConfirmDialog from '../components/ConfirmDialog'
import type { BudgetStatus, EvalHistoryRow, EvalReport, GatewayProviders, ModelHealth, Settings } from '../types'

interface TestResult {
  ok: boolean
  message: string
}

function SecretInput({
  id,
  value,
  onChange,
  visible,
  onToggle,
  placeholder,
  disabled,
}: {
  id: string
  value: string
  onChange: (value: string) => void
  visible: boolean
  onToggle: () => void
  placeholder: string
  disabled?: boolean
}) {
  return (
    <div className="relative">
      <input
        id={id}
        type={visible ? 'text' : 'password'}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder={placeholder}
        disabled={disabled}
        autoComplete="off"
        spellCheck={false}
        className="field pr-11 font-mono text-[12.5px]"
      />
      <button
        type="button"
        onClick={onToggle}
        className="absolute right-1.5 top-1/2 inline-flex h-8 w-8 -translate-y-1/2 items-center justify-center rounded-lg text-ink-muted transition hover:bg-paper hover:text-ink"
        aria-label={visible ? '隐藏密钥' : '显示密钥'}
      >
        {visible ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
      </button>
    </div>
  )
}

export default function SettingsPage() {
  const toast = useToast()
  const { settings, apiKeyConfigured, imageKeyConfigured, settingsLoaded, refreshSettings } = useApp()
  const [keyInput, setKeyInput] = useState('')
  const [showKey, setShowKey] = useState(false)
  const [imageKeyInput, setImageKeyInput] = useState('')
  const [showImageKey, setShowImageKey] = useState(false)
  const [visionKeyInput, setVisionKeyInput] = useState('')
  const [showVisionKey, setShowVisionKey] = useState(false)
  const [saving, setSaving] = useState(false)
  const [testing, setTesting] = useState(false)
  const [testResult, setTestResult] = useState<TestResult | null>(null)
  const [clearOpen, setClearOpen] = useState(false)
  const [clearing, setClearing] = useState(false)
  const [benchmark, setBenchmark] = useState<EvalReport | null>(null)
  const [benchmarkLoading, setBenchmarkLoading] = useState(true)
  const [runningBenchmark, setRunningBenchmark] = useState(false)
  const [benchmarkMode, setBenchmarkMode] = useState<'compiler' | 'planner'>('compiler')
  const [evalHistory, setEvalHistory] = useState<EvalHistoryRow[]>([])
  const [caseDetailOpen, setCaseDetailOpen] = useState(false)
  const [gateway, setGateway] = useState<ModelHealth | null>(null)
  const [providers, setProviders] = useState<GatewayProviders | null>(null)
  const [budgets, setBudgets] = useState<Record<string, BudgetStatus>>({})
  const [budgetDraft, setBudgetDraft] = useState<Record<string, { calls: string; tokens: string }>>({})
  const [savingBudget, setSavingBudget] = useState<string | null>(null)

  useEffect(() => {
    void refreshSettings()
    void loadBenchmark()
    void loadGateway()
    void loadProviders()
  }, [refreshSettings])

  const loadGateway = async () => {
    try {
      setGateway(await modelsApi.health())
    } catch {
      /* keep empty state */
    }
  }

  const loadProviders = async () => {
    try {
      const data = await modelsApi.getProviders()
      setProviders(data)
      setBudgets(data.budgets || {})
      setBudgetDraft(Object.fromEntries(
        Object.entries(data.budgets || {}).map(([id, item]) => [id, {
          calls: item.daily_call_limit === null ? '' : String(item.daily_call_limit),
          tokens: item.daily_token_limit === null ? '' : String(item.daily_token_limit),
        }])
      ))
    } catch {
      /* keep empty state */
    }
  }

  const saveBudget = async (provider: string) => {
    const draft = budgetDraft[provider] || { calls: '', tokens: '' }
    const parse = (raw: string): number | null => (raw.trim() === '' ? null : Number(raw.trim()))
    const calls = parse(draft.calls)
    const tokens = parse(draft.tokens)
    if ([calls, tokens].some((value) => value !== null && (!Number.isFinite(value) || value < 0 || !Number.isInteger(value)))) {
      toast.error('配额需为非负整数，留空表示不限制')
      return
    }
    setSavingBudget(provider)
    try {
      await modelsApi.updateBudget(provider, { daily_call_limit: calls, daily_token_limit: tokens })
      toast.success(`${provider} 每日配额已保存`)
      await loadProviders()
      await loadGateway()
    } catch (error) {
      toast.error(error instanceof Error ? error.message : '保存配额失败')
    } finally {
      setSavingBudget(null)
    }
  }

  const loadBenchmark = async () => {
    setBenchmarkLoading(true)
    try {
      const [latest, history] = await Promise.all([
        evalApi.latest(),
        evalApi.list(12).catch(() => ({ reports: [] as EvalHistoryRow[] })),
      ])
      setBenchmark(latest.report || null)
      setEvalHistory(history.reports || [])
    } catch {
      /* keep empty state */
    } finally {
      setBenchmarkLoading(false)
    }
  }

  const openHistoryReport = async (id: string) => {
    try {
      const report = await evalApi.get(id)
      setBenchmark(report)
      setCaseDetailOpen(false)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : '读取评估报告失败')
    }
  }

  const runBenchmark = async () => {
    setRunningBenchmark(true)
    try {
      const report = await evalApi.run(benchmarkMode)
      setBenchmark(report)
      setCaseDetailOpen(false)
      toast.success(
        report.gate.passed
          ? `${benchmarkMode === 'compiler' ? '编译器' : '规划器'}基准通过（${report.summary.passed}/${report.summary.cases}）`
          : '基准未通过，请检查门禁报告'
      )
      await loadBenchmark()
    } catch (error) {
      toast.error(error instanceof Error ? `基准运行失败：${error.message}` : '基准运行失败')
    } finally {
      setRunningBenchmark(false)
    }
  }

  const savedHint = settings?.llm_api_key && apiKeyConfigured ? `已保存：${settings.llm_api_key}` : '粘贴你的智谱 AI API Key'
  const hasAnySavedKey = apiKeyConfigured || imageKeyConfigured

  const handleSave = async () => {
    const payload: Partial<Settings> = {}
    if (keyInput.trim()) payload.llm_api_key = keyInput.trim()
    if (imageKeyInput.trim()) payload.image_api_key = imageKeyInput.trim()
    if (visionKeyInput.trim()) payload.vision_api_key = visionKeyInput.trim()
    if (Object.keys(payload).length === 0) {
      toast.info('请输入新的 API Key 再保存')
      return
    }
    setSaving(true)
    setTestResult(null)
    try {
      const response = await settingsApi.update(payload)
      if (!response.success) throw new Error('保存失败')
      await refreshSettings()
      setKeyInput('')
      setImageKeyInput('')
      setVisionKeyInput('')
      toast.success('API Key 已保存')
    } catch (error) {
      toast.error(error instanceof Error ? `保存失败：${error.message}` : '保存失败，请稍后重试')
    } finally {
      setSaving(false)
    }
  }

  const handleTest = async () => {
    setTesting(true)
    setTestResult(null)
    try {
      const response = await settingsApi.test(keyInput.trim() || undefined)
      const result = { ok: response.success, message: response.message }
      setTestResult(result)
      if (response.success) {
        toast.success(response.latency_ms ? `连接成功（${response.latency_ms} ms）` : '连接成功，模型可用')
      } else {
        toast.error(response.message)
      }
    } catch (error) {
      const message = error instanceof Error ? error.message : '连接测试失败，请稍后重试'
      setTestResult({ ok: false, message })
      toast.error(message)
    } finally {
      setTesting(false)
    }
  }

  const handleClearAll = async () => {
    setClearing(true)
    try {
      await settingsApi.update({ llm_api_key: '', image_api_key: '', vision_api_key: '' })
      await refreshSettings()
      setKeyInput('')
      setImageKeyInput('')
      setVisionKeyInput('')
      setTestResult(null)
      setClearOpen(false)
      toast.success('API Key 已清除')
    } catch (error) {
      toast.error(error instanceof Error ? error.message : '清除失败，请稍后重试')
    } finally {
      setClearing(false)
    }
  }

  return (
    <div className="mx-auto max-w-[1140px] px-5 pb-16 pt-7 md:px-8 md:pt-10">
      <header>
        <p className="eyebrow">Settings</p>
        <h1 className="mt-2.5 text-[30px] font-extrabold tracking-[-0.025em] text-ink md:text-[36px]">
          设置<span className="font-serif font-normal italic text-accent">.</span>
        </h1>
        <p className="mt-2 max-w-xl text-[14px] leading-6 text-ink-soft">
          连接智谱 AI 免费模型，管理你的 API Key。密钥只保存在你部署的 LabCanvas 服务端。
        </p>
      </header>

      <div className="mt-8 grid gap-5 lg:grid-cols-[minmax(0,1fr)_292px]">
        <div className="min-w-0 space-y-5">
          <section className="card p-5 md:p-6" aria-labelledby="api-key-title">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="flex items-start gap-3">
                <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-accent-soft text-accent">
                  <KeyRound className="h-[18px] w-[18px]" />
                </span>
                <div>
                  <h2 id="api-key-title" className="text-[15px] font-extrabold text-ink">智谱 AI API Key</h2>
                  <p className="mt-1 text-[12.5px] leading-5 text-ink-soft">
                    用于 GLM-4-Flash 文本规划与 CogView-3-Flash 图像生成。
                  </p>
                </div>
              </div>
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-bold ${
                  !settingsLoaded
                    ? 'border-line bg-paper text-ink-soft'
                    : apiKeyConfigured
                      ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                      : 'border-amber-200 bg-amber-50 text-amber-700'
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    !settingsLoaded ? 'bg-ink-muted/50 animate-soft-pulse' : apiKeyConfigured ? 'bg-emerald-500' : 'bg-amber-500'
                  }`}
                />
                {!settingsLoaded ? '正在检查…' : apiKeyConfigured ? '已配置' : '未配置'}
              </span>
            </div>

            <div className="mt-6">
              <div className="flex items-center justify-between gap-2">
                <label htmlFor="llm-key" className="text-xs font-bold text-ink">API Key</label>
                <a
                  href="https://bigmodel.cn"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-[11px] font-bold text-accent hover:underline underline-offset-2"
                >
                  在 bigmodel.cn 获取 Key
                  <ArrowUpRight className="h-3 w-3" />
                </a>
              </div>
              <div className="mt-2">
                <SecretInput
                  id="llm-key"
                  value={keyInput}
                  onChange={(value) => {
                    setKeyInput(value)
                    setTestResult(null)
                  }}
                  visible={showKey}
                  onToggle={() => setShowKey((value) => !value)}
                  placeholder={savedHint}
                />
              </div>
              <p className="mt-2 text-[11.5px] leading-5 text-ink-muted">
                输入新的 Key 会覆盖旧的密钥；留空并点击保存不会修改已保存的 Key。出于安全考虑，页面不会回显完整密钥。
              </p>
            </div>

            <details className="group mt-5 rounded-xl border border-line bg-paper/50">
              <summary className="flex cursor-pointer list-none items-center justify-between gap-2 px-3.5 py-3 text-xs font-bold text-ink-soft transition hover:text-ink [&::-webkit-details-marker]:hidden">
                <span>高级选项 · 为图像 / 视觉任务使用独立 Key（可选）</span>
                <ChevronDown className="h-4 w-4 shrink-0 transition group-open:rotate-180" />
              </summary>
              <div className="grid gap-4 border-t border-line px-3.5 pb-4 pt-3.5 sm:grid-cols-2">
                <div>
                  <label htmlFor="image-key" className="text-[11.5px] font-bold text-ink-soft">
                    图像生成 Key
                    {imageKeyConfigured && <span className="ml-1.5 text-[10px] font-semibold text-emerald-600">已配置</span>}
                  </label>
                  <div className="mt-1.5">
                    <SecretInput
                      id="image-key"
                      value={imageKeyInput}
                      onChange={setImageKeyInput}
                      visible={showImageKey}
                      onToggle={() => setShowImageKey((value) => !value)}
                      placeholder={imageKeyConfigured && settings?.image_api_key ? `已保存：${settings.image_api_key}` : '默认复用主 API Key'}
                    />
                  </div>
                </div>
                <div>
                  <label htmlFor="vision-key" className="text-[11.5px] font-bold text-ink-soft">视觉分析 Key</label>
                  <div className="mt-1.5">
                    <SecretInput
                      id="vision-key"
                      value={visionKeyInput}
                      onChange={setVisionKeyInput}
                      visible={showVisionKey}
                      onToggle={() => setShowVisionKey((value) => !value)}
                      placeholder="默认复用主 API Key"
                    />
                  </div>
                </div>
                <p className="text-[11px] leading-4 text-ink-muted sm:col-span-2">
                  仅当图像或视觉调用需要独立的额度 / 限流时才需要填写；不填写时自动复用主 API Key。
                </p>
              </div>
            </details>

            {testResult && (
              <div
                className={`mt-4 flex items-start gap-2 rounded-xl border px-3.5 py-3 text-xs leading-5 ${
                  testResult.ok
                    ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                    : 'border-red-200 bg-red-50 text-red-700'
                }`}
                role={testResult.ok ? 'status' : 'alert'}
              >
                {testResult.ok ? (
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
                ) : (
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                )}
                <span>{testResult.message}</span>
              </div>
            )}

            <div className="mt-5 flex flex-wrap items-center gap-2 border-t border-line pt-4">
              <button
                type="button"
                onClick={() => void handleSave()}
                disabled={saving || !keyInput.trim() && !imageKeyInput.trim() && !visionKeyInput.trim()}
                className="btn-primary"
              >
                {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
                {saving ? '保存中…' : '保存密钥'}
              </button>
              <button
                type="button"
                onClick={() => void handleTest()}
                disabled={testing || (!keyInput.trim() && !apiKeyConfigured)}
                className="btn-secondary"
              >
                {testing ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
                {testing ? '正在测试…' : '测试连接'}
              </button>
              {hasAnySavedKey && (
                <button
                  type="button"
                  onClick={() => setClearOpen(true)}
                  className="btn-ghost ml-auto px-3 text-xs text-red-600 hover:bg-red-50 hover:text-red-700"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  清除全部密钥
                </button>
              )}
            </div>
          </section>

          <section className="card p-5 md:p-6" aria-labelledby="models-title">
            <div className="flex items-center gap-3">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-paper text-ink-soft">
                <Sparkles className="h-[18px] w-[18px]" />
              </span>
              <div>
                <h2 id="models-title" className="text-[15px] font-extrabold text-ink">模型配置</h2>
                <p className="mt-1 text-[12.5px] text-ink-soft">仅使用智谱 AI 免费模型，不会产生付费调用。</p>
              </div>
            </div>
            <div className="mt-5 grid gap-3 sm:grid-cols-2">
              <div className="rounded-xl border border-line bg-paper/40 p-3.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[12px] font-bold text-ink">GLM-4-Flash</span>
                  <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-bold text-emerald-700">免费</span>
                </div>
                <p className="mt-1.5 text-[11.5px] leading-5 text-ink-soft">文本理解、结构规划、Prompt 优化与 draw.io XML 生成。</p>
              </div>
              <div className="rounded-xl border border-line bg-paper/40 p-3.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[12px] font-bold text-ink">CogView-3-Flash</span>
                  <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-bold text-emerald-700">免费</span>
                </div>
                <p className="mt-1.5 text-[11.5px] leading-5 text-ink-soft">高保真学术插图、信息图与概念图生成，支持多候选择优。</p>
              </div>
            </div>
            <p className="mt-3.5 text-[11.5px] leading-5 text-ink-muted">
              如需更换模型，可在服务端环境变量中调整；默认配置已锁定为以上免费模型，避免误用付费额度。
            </p>
          </section>
        </div>

        <aside className="space-y-5">
          <section className="card p-5">
            <div className="flex items-start justify-between gap-2">
              <div>
                <p className="eyebrow">Golden-set eval</p>
                <h2 className="mt-1.5 text-[13px] font-extrabold text-ink">评估回归看板</h2>
              </div>
              <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-bold ${benchmark?.gate.passed ? 'border-emerald-200 bg-emerald-50 text-emerald-700' : 'border-line bg-paper text-ink-soft'}`}>
                <Activity className="h-3 w-3" />
                {benchmark ? (benchmark.gate.passed ? '门禁通过' : '门禁未通过') : '未运行'}
              </span>
            </div>

            <div className="mt-3 grid grid-cols-2 gap-1.5">
              {([
                ['compiler', '编译器', '确定性 · 零 API 成本'],
                ['planner', '规划器', '走网关 · 真实回归'],
              ] as const).map(([value, label, hint]) => (
                <button
                  key={value}
                  type="button"
                  onClick={() => setBenchmarkMode(value)}
                  className={`rounded-xl border px-2.5 py-1.5 text-left transition ${
                    benchmarkMode === value ? 'border-accent bg-accent/5' : 'border-line bg-paper/40 hover:border-ink-muted/40'
                  }`}
                >
                  <span className="block text-[11px] font-bold text-ink">{label}</span>
                  <span className="mt-0.5 block text-[9px] leading-3 text-ink-muted">{hint}</span>
                </button>
              ))}
            </div>

            {benchmarkLoading ? (
              <div className="mt-4 flex items-center gap-2 text-xs text-ink-soft">
                <Loader2 className="h-3.5 w-3.5 animate-spin text-accent" />
                正在读取评估报告…
              </div>
            ) : benchmark ? (
              <>
                <p className="mt-3 font-mono text-[10px] leading-4 text-ink-muted">
                  {benchmark.dataset} · {benchmark.mode} · {benchmark.prompt_version}
                </p>
                <div className="mt-2.5 grid grid-cols-2 gap-2">
                  {[
                    ['通过率', `${Math.round(benchmark.summary.pass_rate * 100)}%`],
                    ['平均质量', `${benchmark.summary.avg_quality}`],
                    ['节点召回', `${Math.round(benchmark.summary.node_recall * 100)}%`],
                    ['连接召回', `${Math.round(benchmark.summary.edge_recall * 100)}%`],
                  ].map(([label, value]) => (
                    <div key={label} className="rounded-xl border border-line bg-paper/50 px-3 py-2">
                      <div className="font-mono text-[9px] uppercase tracking-[0.1em] text-ink-muted">{label}</div>
                      <div className="mt-0.5 text-sm font-extrabold text-ink">{value}</div>
                    </div>
                  ))}
                </div>
                <p className="mt-2.5 text-[10.5px] leading-4 text-ink-muted">
                  {benchmark.summary.passed}/{benchmark.summary.cases} 例通过 · {benchmark.summary.total_overlaps} 处重叠 · {new Date(benchmark.created_at).toLocaleString('zh-CN', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false })}
                  {benchmark.mode === 'planner' && (
                    <> · 网关回归 {benchmark.summary.llm_cases ?? 0} 例 / 回退 {benchmark.summary.fallback_cases ?? 0} 例</>
                  )}
                </p>
                {benchmark.gate.failures.length > 0 && (
                  <ul className="mt-2 space-y-1">
                    {benchmark.gate.failures.map((failure) => (
                      <li key={failure} className="text-[10px] leading-4 text-amber-700">· {failure}</li>
                    ))}
                  </ul>
                )}

                {evalHistory.length > 1 && (
                  <div className="mt-3.5 rounded-xl border border-line bg-paper/40 px-3 pt-2.5 pb-1.5">
                    <div className="font-mono text-[9px] uppercase tracking-[0.1em] text-ink-muted">
                      近 {evalHistory.length} 次平均质量分
                    </div>
                    <svg viewBox="0 0 240 44" className="mt-1 h-11 w-full" role="img" aria-label="质量分趋势">
                      {(() => {
                        const points = [...evalHistory].reverse()
                        const values = points.map((row) => row.summary.avg_quality)
                        const min = Math.min(...values, 85)
                        const max = Math.max(...values, 100)
                        const step = values.length > 1 ? 220 / (values.length - 1) : 0
                        const coords = values.map((value, index) => [
                          10 + index * step,
                          38 - ((value - min) / Math.max(1, max - min)) * 30,
                        ])
                        return (
                          <>
                            <polyline
                              points={coords.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' ')}
                              fill="none" stroke="#2D48F5" strokeWidth="1.8" strokeLinecap="round"
                            />
                            {coords.map(([x, y], index) => (
                              <circle key={index} cx={x} cy={y} r="2.1" fill={points[index].gate_passed ? '#2D48F5' : '#D9822B'} />
                            ))}
                          </>
                        )
                      })()}
                    </svg>
                  </div>
                )}

                <button
                  type="button"
                  onClick={() => setCaseDetailOpen((open) => !open)}
                  className="btn-ghost mt-3 w-full justify-between px-2 py-1.5 text-[11px] text-ink-soft"
                >
                  <span>用例明细（{benchmark.summary.cases}）</span>
                  <ChevronDown className={`h-3.5 w-3.5 transition ${caseDetailOpen ? 'rotate-180' : ''}`} />
                </button>
                {caseDetailOpen && benchmark.cases && (
                  <div className="mt-1.5 space-y-1">
                    {benchmark.cases.map((item) => (
                      <div key={item.id} className="rounded-lg border border-line/70 bg-paper/40 px-2.5 py-1.5">
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate text-[10.5px] font-bold text-ink" title={item.title}>{item.title}</span>
                          <span className={`shrink-0 rounded-full px-1.5 py-0.5 text-[9px] font-bold ${item.passed ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-700'}`}>
                            {item.passed ? '通过' : '未过'}
                          </span>
                        </div>
                        <div className="mt-0.5 font-mono text-[9px] text-ink-muted">
                          质量 {item.quality_score} · 节点 {Math.round(item.node_recall * 100)}% · 连接 {Math.round(item.edge_recall * 100)}%
                        </div>
                        {item.issues.length > 0 && (
                          <p className="mt-0.5 truncate text-[9.5px] text-amber-700" title={item.issues.join('；')}>
                            {item.issues[0]}
                          </p>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </>
            ) : (
              <p className="mt-3 text-[12px] leading-5 text-ink-soft">
                尚无评估报告。运行 12 例学术图表 Golden Set，验证 XML、布局、节点/连接召回与质量门禁。
              </p>
            )}

            {evalHistory.length > 0 && (
              <div className="mt-3 border-t border-line/70 pt-2.5">
                <div className="font-mono text-[9px] uppercase tracking-[0.1em] text-ink-muted">历史报告</div>
                <div className="mt-1.5 space-y-1">
                  {evalHistory.slice(0, 4).map((row) => (
                    <button
                      key={row.id}
                      type="button"
                      onClick={() => void openHistoryReport(row.id)}
                      className="flex w-full items-center justify-between gap-2 rounded-lg px-2 py-1 text-left transition hover:bg-paper"
                    >
                      <span className="truncate text-[10px] text-ink-soft">
                        {new Date(row.created_at).toLocaleString('zh-CN', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false })}
                        {' · '}{row.mode === 'compiler' ? '编译器' : '规划器'} · {row.prompt_version}
                      </span>
                      <span className={`flex shrink-0 items-center gap-1 font-mono text-[10px] font-bold ${row.gate_passed ? 'text-emerald-700' : 'text-amber-700'}`}>
                        {Math.round(row.summary.pass_rate * 100)}%
                        <span className={`h-1.5 w-1.5 rounded-full ${row.gate_passed ? 'bg-emerald-500' : 'bg-amber-500'}`} />
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            )}

            <button
              type="button"
              onClick={() => void runBenchmark()}
              disabled={runningBenchmark}
              className="btn-secondary mt-3.5 w-full text-xs"
            >
              {runningBenchmark ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Activity className="h-3.5 w-3.5" />}
              {runningBenchmark ? '正在运行基准…' : `运行${benchmarkMode === 'compiler' ? '编译器' : '规划器'}基准`}
            </button>
            {benchmarkMode === 'planner' && (
              <p className="mt-1.5 text-[9.5px] leading-3.5 text-ink-muted">
                规划器模式经 Model Gateway 调用免费 GLM-4-Flash；未配置 Key 时自动回退模板计划并计入回退。
              </p>
            )}
          </section>

          <section className="card p-5">
            <div className="flex items-start justify-between gap-2">
              <div>
                <p className="eyebrow">Model gateway</p>
                <h2 className="mt-1.5 text-[13px] font-extrabold text-ink">模型网关状态</h2>
              </div>
              <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-bold ${
                gateway?.circuit_breaker.state === 'open'
                  ? 'border-red-200 bg-red-50 text-red-700'
                  : gateway?.circuit_breaker.state === 'closed'
                    ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                    : 'border-amber-200 bg-amber-50 text-amber-700'
              }`}>
                <Activity className="h-3 w-3" />
                {!gateway ? '未知' : gateway.circuit_breaker.state === 'closed' ? '正常' : gateway.circuit_breaker.state === 'open' ? '熔断中' : '恢复探测'}
              </span>
            </div>

            {gateway ? (
              <>
                <p className="mt-2 text-[10.5px] leading-4 text-ink-muted">
                  {gateway.provider} · {gateway.models.text} / {gateway.models.image}
                </p>
                <div className="mt-3.5 grid grid-cols-2 gap-2">
                  {[
                    ['24h 调用', `${gateway.usage_24h.total_calls}`],
                    ['失败 / 重试', `${gateway.usage_24h.failed_calls} / ${gateway.usage_24h.retry_calls}`],
                    ['24h Tokens', `${gateway.usage_24h.total_tokens}`],
                    ['平均延迟', `${Math.round(gateway.usage_24h.avg_latency_ms)} ms`],
                  ].map(([label, value]) => (
                    <div key={label} className="rounded-xl border border-line bg-paper/50 px-3 py-2">
                      <div className="font-mono text-[9px] uppercase tracking-[0.1em] text-ink-muted">{label}</div>
                      <div className="mt-0.5 text-sm font-extrabold text-ink">{value}</div>
                    </div>
                  ))}
                </div>
                <p className="mt-3 text-[10.5px] leading-4 text-ink-muted">
                  并发 text {gateway.concurrency.text} · image {gateway.concurrency.image} · 熔断阈值 {gateway.circuit_breaker.threshold} 次失败
                </p>
                {gateway.circuit_breaker.last_error && (
                  <p className="mt-1.5 truncate text-[10px] text-amber-700" title={gateway.circuit_breaker.last_error}>
                    最近错误：{gateway.circuit_breaker.last_error}
                  </p>
                )}
              </>
            ) : (
              <p className="mt-3 text-[12px] leading-5 text-ink-soft">尚未获取网关状态。</p>
            )}
            <button
              type="button"
              onClick={() => void loadGateway()}
              className="btn-secondary mt-4 w-full text-xs"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              刷新网关状态
            </button>
          </section>

          <section className="card p-5">
            <div className="flex items-start justify-between gap-2">
              <div>
                <p className="eyebrow">Provider chain</p>
                <h2 className="mt-1.5 text-[13px] font-extrabold text-ink">Provider 链与持久化配额</h2>
              </div>
              <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-bold ${
                providers?.failover_enabled
                  ? 'border-indigo-200 bg-indigo-50 text-indigo-700'
                  : 'border-line bg-paper text-ink-muted'
              }`}>
                <Network className="h-3 w-3" />
                {providers?.failover_enabled ? '故障转移开启' : '单 Provider'}
              </span>
            </div>

            {providers ? (
              <>
                <div className="mt-3 flex flex-wrap items-center gap-1.5">
                  {providers.chain.map((id, index) => (
                    <span key={id} className="inline-flex items-center gap-1">
                      {index > 0 && <span className="text-[10px] text-ink-muted">→</span>}
                      <span className="rounded-md border border-line bg-paper px-2 py-0.5 font-mono text-[10px] font-bold text-ink">
                        {id}
                      </span>
                    </span>
                  ))}
                </div>
                <div className="mt-3 space-y-1.5">
                  {providers.providers.map((item) => (
                    <div key={item.id} className="flex items-center justify-between gap-2 rounded-lg border border-line/70 bg-paper/40 px-2.5 py-1.5">
                      <div className="min-w-0">
                        <div className="truncate text-[11px] font-bold text-ink">{item.name}</div>
                        <div className="truncate font-mono text-[9px] text-ink-muted">{item.text_model}</div>
                      </div>
                      <span className={`shrink-0 rounded-full px-1.5 py-0.5 text-[9px] font-bold ${
                        !item.in_chain
                          ? 'bg-paper text-ink-muted'
                          : item.ready
                            ? 'bg-emerald-50 text-emerald-700'
                            : 'bg-amber-50 text-amber-700'
                      }`}>
                        {!item.in_chain ? '未启用' : item.ready ? '就绪' : '待配置'}
                      </span>
                    </div>
                  ))}
                </div>

                <p className="mt-4 text-[10px] font-bold uppercase tracking-[0.1em] text-ink-muted">
                  每日预算（按 Provider 持久化）
                </p>
                <div className="mt-2 space-y-2.5">
                  {providers.chain.map((id) => {
                    const budget = budgets[id]
                    const draft = budgetDraft[id] || { calls: '', tokens: '' }
                    if (!budget) return null
                    const pct = budget.daily_call_limit
                      ? Math.min(100, Math.round((budget.usage_today.calls / budget.daily_call_limit) * 100))
                      : 0
                    return (
                      <div key={id} className="rounded-xl border border-line bg-paper/50 p-2.5">
                        <div className="flex items-center justify-between text-[10.5px]">
                          <span className="font-bold text-ink">{id}</span>
                          <span className={budget.exceeded ? 'font-bold text-red-600' : 'text-ink-muted'}>
                            今日 {budget.usage_today.calls} 次 / {budget.usage_today.tokens} tok
                          </span>
                        </div>
                        <div className="mt-1.5 h-1 w-full overflow-hidden rounded-full bg-line/60">
                          <div
                            className={`h-full rounded-full ${budget.exceeded ? 'bg-red-500' : 'bg-accent'}`}
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                        <div className="mt-2 grid grid-cols-2 gap-1.5">
                          <label className="block">
                            <span className="text-[9px] text-ink-muted">调用上限（空=不限）</span>
                            <input
                              type="number"
                              min={0}
                              value={draft.calls}
                              onChange={(event) => setBudgetDraft((prev) => ({
                                ...prev, [id]: { ...draft, calls: event.target.value },
                              }))}
                              className="field mt-0.5 px-2 py-1 font-mono text-[11px]"
                            />
                          </label>
                          <label className="block">
                            <span className="text-[9px] text-ink-muted">Token 上限</span>
                            <input
                              type="number"
                              min={0}
                              value={draft.tokens}
                              onChange={(event) => setBudgetDraft((prev) => ({
                                ...prev, [id]: { ...draft, tokens: event.target.value },
                              }))}
                              className="field mt-0.5 px-2 py-1 font-mono text-[11px]"
                            />
                          </label>
                        </div>
                        <button
                          type="button"
                          onClick={() => void saveBudget(id)}
                          disabled={savingBudget === id}
                          className="btn-secondary mt-2 w-full py-1.5 text-[10.5px]"
                        >
                          {savingBudget === id ? <Loader2 className="h-3 w-3 animate-spin" /> : <Save className="h-3 w-3" />}
                          保存 {id} 配额
                        </button>
                      </div>
                    )
                  })}
                </div>
                <p className="mt-2.5 text-[10px] leading-4 text-ink-muted">
                  通过 <code className="font-mono">LABCANVAS_PROVIDER_CHAIN</code> 配置故障转移顺序；配额与熔断按 Provider 独立生效。
                </p>
              </>
            ) : (
              <p className="mt-3 text-[12px] leading-5 text-ink-soft">尚未获取 Provider 链状态。</p>
            )}
            <button
              type="button"
              onClick={() => void loadProviders()}
              className="btn-secondary mt-3 w-full text-xs"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              刷新 Provider 状态
            </button>
          </section>

          <section className="card p-5">
            <div className="flex items-center gap-2.5">
              <ShieldCheck className="h-4 w-4 text-emerald-600" />
              <h2 className="text-[13px] font-extrabold text-ink">密钥安全</h2>
            </div>
            <ul className="mt-3.5 space-y-3 text-[12px] leading-5 text-ink-soft">
              <li className="flex gap-2.5">
                <span className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-accent" />
                <span>API Key 保存在 LabCanvas 服务端的设置文件中，不会写入浏览器缓存。</span>
              </li>
              <li className="flex gap-2.5">
                <span className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-accent" />
                <span>接口返回与页面展示始终使用掩码，不显示完整 Key。</span>
              </li>
              <li className="flex gap-2.5">
                <span className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-accent" />
                <span>请勿在公共设备或公开演示环境中保存自己的 Key；用完后可随时清除。</span>
              </li>
            </ul>
          </section>

          <section className="card p-5">
            <p className="eyebrow">Getting started</p>
            <h2 className="mt-2 text-[13px] font-extrabold text-ink">三步开始生成</h2>
            <ol className="mt-3.5 space-y-3">
              {[
                '在 bigmodel.cn 注册并登录智谱开放平台',
                '创建一个 API Key 并复制到上方输入框',
                '保存后点击「测试连接」，状态变绿即可使用',
              ].map((text, index) => (
                <li key={text} className="flex items-start gap-2.5 text-[12px] leading-5 text-ink-soft">
                  <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-paper font-mono text-[10px] font-bold text-ink">
                    {index + 1}
                  </span>
                  <span>{text}</span>
                </li>
              ))}
            </ol>
          </section>
        </aside>
      </div>

      <ConfirmDialog
        open={clearOpen}
        title="清除所有 API 密钥？"
        description="清除后你将无法生成图表，直到重新配置 API Key。此操作不会删除你的项目与素材。"
        confirmLabel="确认清除"
        loading={clearing}
        onConfirm={() => void handleClearAll()}
        onClose={() => { if (!clearing) setClearOpen(false) }}
      />
    </div>
  )
}
