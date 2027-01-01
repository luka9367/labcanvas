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
