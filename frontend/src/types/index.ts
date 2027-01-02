export type GenerationMode = 'auto' | 'draft' | 'generate' | 'assembly'

export interface ProjectDiagramData {
  xml?: string
  image_url?: string
  mode?: GenerationMode
  prompt?: string
  [key: string]: unknown
}

export interface Project {
  id: string
  name: string
  description?: string | null
  created_at: string
  updated_at: string
  thumbnail?: string | null
  diagram_data?: ProjectDiagramData | null
}

export interface Settings {
  llm_api_key: string
  llm_base_url: string
  llm_model: string
  llm_image_model: string
  llm_component_model: string
  image_api_key: string
  vision_api_key: string
  image_base_url: string
  vision_base_url: string
  api_format: string
  nanasoul_prompt: string
  mineru_token: string
  theme: string
  language: string
}

export interface SettingsPayload {
  success: boolean
  settings: Settings
  api_key_configured?: boolean
  image_key_configured?: boolean
}

export interface GenerateRequest {
  prompt: string
  mode: GenerationMode
  reference_image?: string
  style_reference?: string
  language: string
}

export interface GalleryImage {
  id: string
  name: string
  title?: string
  authors?: string[]
  year?: string
  conference?: string
  category?: string
  thumbnail_url?: string
  image_url?: string
  url?: string
  tags?: string[]
  paper_url?: string
  code_url?: string
  project_url?: string
  abstract?: string
  style_description?: string
}

export interface ReferenceImage {
  id: string
  name: string
  category: string
  thumbnail_url: string
  full_url: string
  created_at?: string
  is_default?: boolean
}

export interface BioIcon {
  id: string
  name: string
  category: string
  url: string
  svg?: string
}

export interface ChatMessage {
  role: 'user' | 'assistant' | 'system'
  content: string
}

export interface GenerationStep {
  id: string
  label: string
  status: 'pending' | 'running' | 'complete' | 'error'
  message?: string
}

export interface ProjectListResponse {
  success: boolean
  projects: Project[]
  total: number
}

export interface ProjectDetailResponse {
  success: boolean
  project?: Project
  message?: string
}

export interface TestConnectionResponse {
  success: boolean
  message: string
  latency_ms?: number
}

export type RunStatus = 'queued' | 'running' | 'succeeded' | 'failed' | 'canceled' | 'interrupted'

export interface Run {
  id: string
  status: RunStatus
  prompt: string
  mode: GenerationMode
  result?: { xml?: string; image_url?: string; [key: string]: unknown } | null
  error_code?: string | null
  error_message?: string | null
  retry_of?: string | null
  created_at?: string
  started_at?: string | null
  ended_at?: string | null
  updated_at?: string
  events_max_seq?: number
}

export interface FigureCheck {
  id: string
  label: string
  status: 'pass' | 'warn' | 'fail'
  detail?: string
}

export interface FigureQuality {
  score: number
  passed: boolean
  xml_valid: boolean
  node_count: number
  edge_count: number
  overlaps: number
  dangling_edges: number
  label_coverage: number
  repairs?: string[]
  issues?: string[]
  checks: FigureCheck[]
  layout?: { width: number; height: number; direction: string }
}

export interface EvalSummary {
  cases: number
  passed: number
  pass_rate: number
  avg_quality: number
  node_recall: number
  edge_recall: number
  xml_valid_rate: number
  total_overlaps: number
  llm_cases?: number
  fallback_cases?: number
}

export interface EvalCaseResult {
  id: string
  title: string
  category: string
  passed: boolean
  quality_score: number
  node_recall: number
  edge_recall: number
  layout_ok: boolean
  issues: string[]
  llm_used?: boolean
  gateway_status?: string
  repair_attempts?: number
}

export interface EvalReport {
  id: string
  created_at: string
  dataset: string
  mode: 'compiler' | 'planner'
  prompt_version: string
  prompt_hash: string
  summary: EvalSummary
  gate: { passed: boolean; thresholds: Record<string, number>; failures: string[] }
  cases?: EvalCaseResult[]
}

export interface EvalHistoryRow {
  id: string
  created_at: string
  dataset: string
  mode: 'compiler' | 'planner'
  prompt_version: string
  prompt_hash: string
  summary: EvalSummary
  gate_passed: boolean
}

export interface ModelHealth {
  success: boolean
  provider: string
  models: { text: string; image: string }
  circuit_breaker: {
    state: 'closed' | 'open' | 'half-open' | 'degraded'
    consecutive_failures: number
    cooldown_remaining_s: number
    threshold: number
    last_error?: string | null
  }
  concurrency: { text: number; image: number }
  base_retry_delay_s: number
  usage_24h: {
    total_calls: number
    success_calls: number
    failed_calls: number
    total_tokens: number
    avg_latency_ms: number
    retry_calls: number
    by_model: Record<string, number>
    by_provider?: Record<string, number>
  }
  chain: string[]
  failover_enabled: boolean
  providers: ProviderStatus[]
  budgets: Record<string, BudgetStatus>
}

export interface ProviderStatus {
  id: string
  name: string
  base_url: string
  text_model: string
  image_model: string | null
  requires_key: boolean
  key_configured: boolean
  supports_image: boolean
  is_local: boolean
  ready: boolean
  in_chain: boolean
  chain_order: number | null
  circuit_breaker: ModelHealth['circuit_breaker'] | null
}

export interface BudgetStatus {
  provider: string
  daily_call_limit: number | null
  daily_token_limit: number | null
  custom: boolean
  updated_at: string | null
  usage_today: { calls: number; success_calls: number; failed_calls: number; tokens: number }
  remaining_calls: number | null
  remaining_tokens: number | null
  exceeded: boolean
}

export interface FigureParseResponse {
  success: boolean
  spec: Record<string, unknown>
  repairs: string[]
  fidelity: { exact: boolean; node_count: number; edge_count: number }
  quality: FigureQuality
  drawio_xml: string
  svg: string
}

export interface FigureOptimizeResponse {
  success: boolean
  spec: Record<string, unknown>
  metrics: { crossings_before: number; crossings_after: number; improved: boolean; order_changed: boolean }
  repairs: string[]
  drawio_xml: string
  svg: string
  quality: FigureQuality
}

export interface GatewayProviders {
  success: boolean
  chain: string[]
  failover_enabled: boolean
  providers: ProviderStatus[]
  budgets: Record<string, BudgetStatus>
}
