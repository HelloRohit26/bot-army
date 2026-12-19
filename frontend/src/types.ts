export type Kind = 'explore' | 'load' | 'chat_eval' | 'hybrid'
export type Provider = 'claude' | 'gemini' | 'monkey'
export type Json = Record<string, any>

export interface Run {
  id: string; kind: Kind; name: string; status: 'queued' | 'running' | 'completed' | 'failed' | 'cancelled'
  config: Json | null; summary: Json | null; error: string | null; target: string | null
  created_at: number; started_at: number | null; finished_at: number | null
}
export interface RunEvent { run_id: string; seq: number; ts?: number; type: string; data: Json }
export interface Persona {
  id: string; name: string; age: number; occupation: string; country: string; language: string; locale: string; timezone: string
  device: string; network: string; tech_skill: number; patience: number; reading: 'skims' | 'normal' | 'careful'; chaos: number
  goals: string; behavior: string; frustrations: string; accessibility: string; tags: string[]; builtin: boolean
}
export interface Meta {
  version: string
  providers: { id: Provider; label: string; uses_ai: boolean; key_configured: boolean; default_model: string; known_models: string[] }[]
  devices: Record<string, string>; networks: Record<string, string>; load_patterns: string[]; check_types: string[]
  threshold_metrics: string[]; limits: Record<string, number>; template_variables: string[]
}
export interface Plan { id: string; name: string; kind: Kind; config: Json; description: string }
export interface Schedule { id: string; plan_id: string; every_minutes: number; enabled: boolean; next_run_at: number | null; last_run_id: string | null; last_error?: string | null }
export interface Target { id: string; url: string; name: string; verified: boolean; token: string; instructions?: string | null }
export interface Webhook { id: string; url: string; format: 'generic' | 'slack' | 'discord'; events: string[]; enabled: boolean; last_status?: number | null; last_error?: string | null }
export interface Demo { running: boolean; url: string | null }
