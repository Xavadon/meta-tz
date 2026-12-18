export interface PlatformOption {
  slug: string
  name: string
  games_count: number
}

export interface GamePlatformScore {
  slug: string
  name: string
  is_lead: boolean
  release_date: string | null
  metascore: number | null
  metascore_count: number
  userscore: number | null
  userscore_count: number
}

export interface YouTubeLetsPlay {
  video_id: string | null
  title: string | null
  channel_name: string | null
  view_count: number | null
  duration_seconds: number | null
  video_url: string | null
  thumbnail_url: string | null
  transcript_source: string | null
  ai_conclusion: string | null
  status: string
  error_message: string | null
  updated_at: string | null
}

export interface GameListItem {
  id: number
  slug: string
  title: string
  cover_url: string | null
  developer: string | null
  release_date: string | null
  genres: string[]
  best_metascore: number | null
  best_userscore: number | null
  platforms: GamePlatformScore[]
  has_youtube: boolean
  has_critic_summary: boolean
  has_user_summary: boolean
  last_scraped_at: string | null
}

export interface GameListResponse {
  items: GameListItem[]
  total: number
  page: number
  page_size: number
  total_pages: number
}

export interface SimilarGame {
  slug: string
  title: string
  cover_url: string | null
  best_metascore: number | null
  best_userscore: number | null
  genres: string[]
  similarity: number | null
}

export interface GameDetail {
  id: number
  slug: string
  title: string
  metacritic_url: string
  cover_url: string | null
  developer: string | null
  publisher: string | null
  description: string | null
  release_date: string | null
  genres: string[]
  trailer_url: string | null
  trailer_title: string | null
  best_metascore: number | null
  best_userscore: number | null
  platforms: GamePlatformScore[]
  critic_summary_pros: string[]
  critic_summary_cons: string[]
  critic_summary_text: string | null
  critic_reviews_count: number
  user_summary_pros: string[]
  user_summary_cons: string[]
  user_summary_text: string | null
  user_reviews_count: number
  llm_provider_used: string | null
  youtube_letsplay: YouTubeLetsPlay | null
  similar_games: SimilarGame[]
  last_scraped_at: string | null
}

export interface WorkerState {
  worker_id: string
  status: string
  run_id: number | null
  current_game: string | null
  stage: string | null
  progress_current: number
  progress_total: number
  updated_at: string
}

export interface MonitorEvent {
  ts: string
  level: 'info' | 'warning' | 'error'
  worker_id: string
  run_id: number | null
  game_slug: string | null
  stage: string | null
  message: string
}

export interface CrawlRun {
  id: number
  crawl_date: string
  trigger_type: string
  status: string
  target_count: number
  processed_count: number
  failed_count: number
  started_at: string
  finished_at: string | null
  error_message: string | null
}

export interface MonitorStatus {
  total_games: number
  total_youtube_ok: number
  daily_state: {
    crawl_date: string
    new_releases_done: boolean
    browse_offset: number
    games_processed_today: number
  }
  crawl_running: boolean
  workers: WorkerState[]
  events: MonitorEvent[]
  recent_runs: CrawlRun[]
}

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init)
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}: ${await res.text()}`)
  }
  return res.json() as Promise<T>
}

export function fetchPlatforms(): Promise<PlatformOption[]> {
  return fetchJson<PlatformOption[]>('/api/platforms')
}

export function fetchGames(params: {
  search?: string
  platform?: string
  sort_by?: string
  order?: string
  page?: number
  page_size?: number
}): Promise<GameListResponse> {
  const qs = new URLSearchParams()
  if (params.search) qs.set('search', params.search)
  if (params.platform) qs.set('platform', params.platform)
  if (params.sort_by) qs.set('sort_by', params.sort_by)
  if (params.order) qs.set('order', params.order)
  if (params.page) qs.set('page', String(params.page))
  if (params.page_size) qs.set('page_size', String(params.page_size))
  return fetchJson<GameListResponse>(`/api/games?${qs.toString()}`)
}

export function fetchGameDetail(slug: string): Promise<GameDetail> {
  return fetchJson<GameDetail>(`/api/games/${encodeURIComponent(slug)}`)
}

export function fetchMonitorStatus(): Promise<MonitorStatus> {
  return fetchJson<MonitorStatus>('/api/monitor/status')
}

export function triggerManualCrawl(batchSize = 20): Promise<{ status: string; task_id?: string; message?: string }> {
  return fetchJson('/api/monitor/trigger', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ batch_size: batchSize }),
  })
}
