const API_BASE = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/$/, '')

const DEFAULT_TIMEOUT = 30000
const MAX_RETRIES = 2
const RETRY_DELAY = 800

import type {
  ChatMessage,
  GalleryImage,
  GenerateRequest,
  ProjectDetailResponse,
  ProjectListResponse,
  Settings,
  SettingsPayload,
  TestConnectionResponse,
  Run,
  EvalHistoryRow,
  EvalReport,
  FigureOptimizeResponse,
  FigureParseResponse,
  BudgetStatus,
  GatewayProviders,
  ModelHealth,
} from '../types'

export class ApiError extends Error {
  status: number

  constructor(message: string, status = 0) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

async function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

async function readErrorMessage(response: Response): Promise<string> {
  try {
    const data = await response.json()
    const detail = data?.detail ?? data?.message ?? data?.error
    if (typeof detail === 'string' && detail.trim()) return detail
    if (Array.isArray(detail) && detail[0]?.msg) return String(detail[0].msg)
  } catch {
    /* response was not JSON */
  }
  if (response.status === 404) return '未找到请求的资源'
  if (response.status === 413) return '上传内容过大'
  if (response.status >= 500) return '服务暂时不可用，请稍后重试'
  return `请求失败（HTTP ${response.status}）`
}

async function fetchBlob(url: string, options?: RequestInit & { timeout?: number }): Promise<Blob> {
  const timeout = options?.timeout ?? DEFAULT_TIMEOUT
  const controller = new AbortController()
  const timeoutId = setTimeout(() => controller.abort(), timeout)
  try {
    const response = await fetch(`${API_BASE}${url}`, {
      ...options,
      signal: controller.signal,
      headers: {
        'Content-Type': 'application/json',
        ...options?.headers,
      },
    })
    if (!response.ok) throw new ApiError(await readErrorMessage(response), response.status)
    return await response.blob()
  } catch (error) {
    if (error instanceof ApiError) throw error
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw new ApiError('请求超时，请检查网络连接后重试')
    }
    throw new ApiError(error instanceof Error ? error.message : String(error))
  } finally {
    clearTimeout(timeoutId)
  }
}

async function fetchApi<T = any>(
  url: string,
  options?: RequestInit & { timeout?: number; retries?: number }
): Promise<T> {
  const isFormData = options?.body instanceof FormData
  const retries = options?.retries ?? MAX_RETRIES
  const timeout = options?.timeout ?? DEFAULT_TIMEOUT
  let lastError: Error | null = null

  for (let attempt = 0; attempt <= retries; attempt++) {
    const controller = new AbortController()
    const timeoutId = setTimeout(() => controller.abort(), timeout)
    try {
      const response = await fetch(`${API_BASE}${url}`, {
        ...options,
        signal: controller.signal,
        headers: isFormData
          ? options?.headers
          : {
              'Content-Type': 'application/json',
              ...options?.headers,
            },
      })

      if (!response.ok) {
        const message = await readErrorMessage(response)
        if (response.status >= 500 && attempt < retries) {
          lastError = new ApiError(message, response.status)
          await sleep(RETRY_DELAY * (attempt + 1))
          continue
        }
        throw new ApiError(message, response.status)
      }

      if (response.status === 204) return undefined as T
      return (await response.json()) as T
    } catch (error) {
      if (error instanceof ApiError) throw error
      if (error instanceof DOMException && error.name === 'AbortError') {
        lastError = new ApiError('请求超时，请检查网络连接后重试')
      } else if (error instanceof TypeError) {
        lastError = new ApiError('网络连接失败，请确认后端服务正在运行')
      } else {
        lastError = error instanceof Error ? error : new ApiError(String(error))
      }
      if (attempt < retries && lastError.message.includes('超时')) {
        await sleep(RETRY_DELAY * (attempt + 1))
        continue
      }
      throw lastError
    } finally {
      clearTimeout(timeoutId)
    }
  }

  throw lastError || new ApiError('请求失败')
}

export const settingsApi = {
  get: () => fetchApi<SettingsPayload>('/settings', { timeout: 10000 }),
  update: (data: Partial<Settings>) =>
    fetchApi<SettingsPayload>('/settings', {
      method: 'POST',
      body: JSON.stringify(data),
      timeout: 15000,
      retries: 0,
    }),
  test: (llmApiKey?: string) =>
    fetchApi<TestConnectionResponse>('/settings/test', {
      method: 'POST',
      body: JSON.stringify(llmApiKey ? { llm_api_key: llmApiKey } : {}),
      timeout: 30000,
      retries: 0,
    }),
  getModels: () => fetchApi('/settings/models', { timeout: 10000 }),
}

export const generateApi = {
  generate: (data: GenerateRequest) =>
    fetchApi('/generate', {
      method: 'POST',
      body: JSON.stringify(data),
      timeout: 300000,
      retries: 0,
    }),
  generateStream: (data: GenerateRequest, signal?: AbortSignal) =>
    fetch(`${API_BASE}/generate/stream`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
      signal,
    }),
  createRun: (data: GenerateRequest, idempotencyKey: string) =>
    fetchApi<{ success: boolean; created: boolean; run: Run }>('/runs', {
      method: 'POST',
      headers: { 'Idempotency-Key': idempotencyKey },
      body: JSON.stringify(data),
      timeout: 20000,
      retries: 0,
    }),
  getRun: (id: string) =>
    fetchApi<{ success: boolean; run: Run }>(`/runs/${id}`, { timeout: 10000, retries: 0 }),
  runEvents: (id: string, after: number, signal?: AbortSignal) =>
    fetch(`${API_BASE}/runs/${id}/events?after=${Math.max(0, after)}`, {
      headers: { Accept: 'text/event-stream' },
      signal,
    }),
  cancelRun: (id: string) =>
    fetchApi<{ success: boolean; run: Run }>(`/runs/${id}/cancel`, {
      method: 'POST',
      timeout: 10000,
      retries: 0,
    }),
  retryRun: (id: string) =>
    fetchApi<{ success: boolean; run: Run }>(`/runs/${id}/retry`, {
      method: 'POST',
      timeout: 10000,
      retries: 0,
    }),
}

export const projectsApi = {
  list: () => fetchApi<ProjectListResponse>('/projects', { timeout: 10000 }),
  get: (id: string) => fetchApi<ProjectDetailResponse>(`/projects/${id}`, { timeout: 10000, retries: 0 }),
  create: (data: { name: string; description?: string }) =>
    fetchApi<ProjectDetailResponse>('/projects', {
      method: 'POST',
      body: JSON.stringify(data),
      timeout: 15000,
    }),
  update: (id: string, data: Record<string, unknown>) =>
    fetchApi<ProjectDetailResponse>(`/projects/${id}`, {
      method: 'PUT',
      body: JSON.stringify(data),
      timeout: 15000,
    }),
  delete: (id: string) => fetchApi(`/projects/${id}`, { method: 'DELETE', timeout: 15000 }),
}

export const bioiconsApi = {
  list: (params?: { category?: string; search?: string }) => {
    const query = new URLSearchParams(params as Record<string, string>).toString()
    return fetchApi(`/bioicons?${query}`, { timeout: 10000 })
  },
  getCategories: () => fetchApi('/bioicons/categories', { timeout: 10000 }),
}

export const assistantApi = {
  chat: (messages: ChatMessage[], stream = false) =>
    fetchApi('/assistant/chat', {
      method: 'POST',
      body: JSON.stringify({ messages, stream }),
      timeout: 60000,
    }),
}

export const elementsApi = {
  generate: (data: { prompt: string; element_type: string; size?: string; style?: string }) =>
    fetchApi('/elements/generate', {
      method: 'POST',
      body: JSON.stringify(data),
      timeout: 120000,
    }),
}

export const modelsApi = {
  list: () => fetchApi('/models', { timeout: 10000 }),
  getProviders: () => fetchApi<GatewayProviders>('/models/providers', { timeout: 10000 }),
  health: () => fetchApi<ModelHealth>('/models/health', { timeout: 10000 }),
  usage: (hours = 24) => fetchApi(`/models/usage?hours=${hours}`, { timeout: 10000 }),
  getBudget: () => fetchApi<{ success: boolean; budgets: Record<string, BudgetStatus> }>('/models/budget', { timeout: 10000 }),
  updateBudget: (provider: string, payload: { daily_call_limit: number | null; daily_token_limit: number | null }) =>
    fetchApi<{ success: boolean; policy: BudgetStatus }>(`/models/budget/${encodeURIComponent(provider)}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
      timeout: 10000,
    }),
}

export const figuresApi = {
  parse: (xml: string) => fetchApi<FigureParseResponse>('/figures/parse', {
    method: 'POST',
    body: JSON.stringify({ xml }),
    timeout: 20000,
  }),
  optimize: (spec: Record<string, unknown>) => fetchApi<FigureOptimizeResponse>('/figures/optimize', {
    method: 'POST',
    body: JSON.stringify({ spec }),
    timeout: 20000,
  }),
  pptx: (xml: string) => fetchBlob('/figures/pptx', {
    method: 'POST',
    body: JSON.stringify({ xml }),
    timeout: 30000,
  }),
}

export const referencesApi = {
  list: (category?: string) => {
    const query = category ? `?category=${encodeURIComponent(category)}` : ''
    return fetchApi(`/references${query}`, { timeout: 10000 })
  },
  upload: (file: File, name: string, category: string) => {
    const formData = new FormData()
    formData.append('file', file)
    formData.append('name', name)
    formData.append('category', category)
    return fetchApi('/references/upload', {
      method: 'POST',
      body: formData,
      timeout: 60000,
      retries: 0,
    })
  },
  delete: (id: string) => fetchApi(`/references/${id}`, { method: 'DELETE', timeout: 15000, retries: 0 }),
}

export const evalApi = {
  latest: () => fetchApi<{ report: EvalReport | null }>('/evals/latest', { timeout: 10000 }),
  get: (id: string) => fetchApi<EvalReport>(`/evals/${encodeURIComponent(id)}`, { timeout: 10000 }),
  list: (limit = 12) => fetchApi<{ reports: EvalHistoryRow[] }>(`/evals?limit=${limit}`, { timeout: 10000 }),
  run: (mode: 'compiler' | 'planner' = 'compiler') =>
    fetchApi<EvalReport>('/evals', {
      method: 'POST',
      body: JSON.stringify({ mode }),
      timeout: 180000,
      retries: 0,
    }),
}

export const galleryApi = {
  list: (category?: string) => {
    const query = category ? `?category=${encodeURIComponent(category)}` : ''
    return fetchApi<GalleryImage[]>(`/gallery${query}`, { timeout: 15000 })
  },
  search: (q: string, topK = 20) =>
    fetchApi<GalleryImage[]>(`/gallery/search?q=${encodeURIComponent(q)}&top_k=${topK}`, { timeout: 10000 }),
  getCategories: () => fetchApi<string[]>('/gallery/categories', { timeout: 10000 }),
}
