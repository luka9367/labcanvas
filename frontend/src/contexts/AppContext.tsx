import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { settingsApi } from '../services/api'
import type { GenerationMode, Settings } from '../types'

const MODE_KEY = 'labcanvas_generation_mode'

interface AppContextType {
  settings: Settings | null
  apiKeyConfigured: boolean
  imageKeyConfigured: boolean
  settingsLoaded: boolean
  refreshSettings: () => Promise<void>
  generationMode: GenerationMode
  setGenerationMode: (mode: GenerationMode) => void
}

const AppContext = createContext<AppContextType | undefined>(undefined)

function readStoredMode(): GenerationMode {
  try {
    const value = localStorage.getItem(MODE_KEY)
    if (value === 'auto' || value === 'draft' || value === 'generate' || value === 'assembly') return value
  } catch {
    /* storage may be unavailable */
  }
  return 'auto'
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [settings, setSettings] = useState<Settings | null>(null)
  const [apiKeyConfigured, setApiKeyConfigured] = useState(false)
  const [imageKeyConfigured, setImageKeyConfigured] = useState(false)
  const [settingsLoaded, setSettingsLoaded] = useState(false)
  const [generationMode, setGenerationModeState] = useState<GenerationMode>(readStoredMode)

  const refreshSettings = useCallback(async () => {
    try {
      const response = await settingsApi.get()
      if (response.success) {
        setSettings(response.settings)
        setApiKeyConfigured(Boolean(response.api_key_configured ?? response.settings.llm_api_key))
        setImageKeyConfigured(Boolean(response.image_key_configured ?? response.settings.image_api_key))
      }
    } catch {
      // Keep the last known state; pages surface connectivity issues where relevant.
    } finally {
      setSettingsLoaded(true)
    }
  }, [])

  useEffect(() => {
    void refreshSettings()
  }, [refreshSettings])

  const setGenerationMode = useCallback((mode: GenerationMode) => {
    setGenerationModeState(mode)
    try {
      localStorage.setItem(MODE_KEY, mode)
    } catch {
      /* ignore */
    }
  }, [])

  const value = useMemo<AppContextType>(() => ({
    settings,
    apiKeyConfigured,
    imageKeyConfigured,
    settingsLoaded,
    refreshSettings,
    generationMode,
    setGenerationMode,
  }), [settings, apiKeyConfigured, imageKeyConfigured, settingsLoaded, refreshSettings, generationMode, setGenerationMode])

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>
}

export function useApp(): AppContextType {
  const context = useContext(AppContext)
  if (!context) throw new Error('useApp must be used within AppProvider')
  return context
}
