import { useCallback, useEffect, useState } from 'react'
import { Activity, Play, RefreshCw, Database, Youtube, Clock, Terminal } from 'lucide-react'
import {
  fetchMonitorStatus,
  MonitorEvent,
  MonitorStatus,
  triggerManualCrawl,
  WorkerState,
} from '../api'

const STAGE_LABELS: Record<string, string> = {
  discovering: 'Поиск новых игр',
  scraping: 'Парсинг Metacritic',
  summarizing: 'AI-резюме отзывов',
  embedding: 'Векторизация',
  youtube: 'YouTube летсплей',
  done: 'Сохранено',
  idle: 'Ожидание',
}

export function MonitorPage() {
  const [status, setStatus] = useState<MonitorStatus | null>(null)
  const [workers, setWorkers] = useState<Record<string, WorkerState>>({})
  const [events, setEvents] = useState<MonitorEvent[]>([])
  const [sseConnected, setSseConnected] = useState(false)
  const [triggering, setTriggering] = useState(false)
  const [batchSize, setBatchSize] = useState(20)
  const [feedback, setFeedback] = useState<string | null>(null)

  const loadStatus = useCallback(async () => {
    try {
      const data = await fetchMonitorStatus()
      setStatus(data)
      const wMap: Record<string, WorkerState> = {}
      data.workers.forEach((w) => {
        wMap[w.worker_id] = w
      })
      setWorkers(wMap)
      setEvents(data.events)
    } catch (err) {
      console.error('Failed to fetch monitor status:', err)
    }
  }, [])

  useEffect(() => {
    loadStatus()
    const poll = setInterval(loadStatus, 10000)

    const es = new EventSource('/api/monitor/stream')
    es.onopen = () => setSseConnected(true)
    es.onerror = () => setSseConnected(false)
    es.onmessage = (msg) => {
      try {
        const parsed = JSON.parse(msg.data)
        if (parsed.type === 'worker_state' && parsed.data) {
          const w: WorkerState = parsed.data
          setWorkers((prev) => ({ ...prev, [w.worker_id]: w }))
        } else if (parsed.type === 'event' && parsed.data) {
          const ev: MonitorEvent = parsed.data
          setEvents((prev) => [ev, ...prev].slice(0, 100))
          if (ev.stage === 'done' || ev.stage === 'completed') {
            loadStatus()
          }
        }
      } catch {
        // ignore ping
      }
    }

    return () => {
      clearInterval(poll)
      es.close()
    }
  }, [loadStatus])

  async function handleTrigger() {
    setTriggering(true)
    setFeedback(null)
    try {
      const res = await triggerManualCrawl(batchSize)
      setFeedback(
        res.status === 'queued'
          ? `Задача поставлена в очередь (${batchSize} игр)`
          : res.message || res.status
      )
      setTimeout(loadStatus, 1000)
    } catch (err) {
      setFeedback(`Ошибка запуска: ${String(err)}`)
    } finally {
      setTriggering(false)
    }
  }

  const workerList = Object.values(workers)

  return (
    <div className="space-y-6">
      {/* Top Controls */}
      <div className="bg-surface-800 border border-slate-800 rounded-2xl p-5 flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2.5">
            <Activity className="w-5 h-5 text-emerald-400" />
            <h1 className="text-xl font-bold text-white">Live Мониторинг воркеров</h1>
            <span
              className={`text-xs px-2 py-0.5 rounded-full border ${
                sseConnected
                  ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                  : 'bg-amber-500/15 text-amber-300 border-amber-500/30'
              }`}
            >
              {sseConnected ? 'SSE Live' : 'Переподключение...'}
            </span>
          </div>
          <p className="text-xs text-slate-400">
            Автосбор запускается каждый час (20 новых игр за сегодня), сброс дневного цикла в 00:00 UTC.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <select
            value={batchSize}
            onChange={(e) => setBatchSize(Number(e.target.value))}
            className="bg-surface-900 border border-slate-700 rounded-xl px-3 py-2 text-sm text-slate-200"
          >
            <option value={5}>5 игр</option>
            <option value={10}>10 игр</option>
            <option value={20}>20 игр (стандарт)</option>
          </select>

          <button
            onClick={handleTrigger}
            disabled={triggering || status?.crawl_running}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-sm font-medium transition-colors"
          >
            <Play className="w-4 h-4" />
            {status?.crawl_running ? 'Сбор выполняется...' : 'Запустить сбор сейчас'}
          </button>

          <button
            onClick={loadStatus}
            className="p-2.5 rounded-xl bg-surface-900 border border-slate-700 text-slate-300 hover:text-white"
            title="Обновить"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>
      </div>

      {feedback && (
        <div className="bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-sm rounded-xl px-4 py-2.5">
          {feedback}
        </div>
      )}

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          icon={<Database className="w-5 h-5 text-emerald-400" />}
          label="Игр в базе"
          value={status ? String(status.total_games) : '—'}
        />
        <StatCard
          icon={<Clock className="w-5 h-5 text-sky-400" />}
          label="Обработано сегодня"
          value={status ? String(status.daily_state.games_processed_today) : '—'}
          sub={
            status
              ? `New Releases: ${status.daily_state.new_releases_done ? 'пройден' : 'в очереди'} • offset ${status.daily_state.browse_offset}`
              : undefined
          }
        />
        <StatCard
          icon={<Youtube className="w-5 h-5 text-red-400" />}
          label="YouTube-разборов"
          value={status ? String(status.total_youtube_ok) : '—'}
        />
        <StatCard
          icon={<Activity className="w-5 h-5 text-violet-400" />}
          label="Статус пайплайна"
          value={status?.crawl_running ? 'В работе' : 'Ожидание'}
        />
      </div>

      {/* Active Workers */}
      <section className="bg-surface-800 border border-slate-800 rounded-2xl p-5 space-y-4">
        <h2 className="text-base font-semibold text-white">Активные воркеры</h2>
        {workerList.length === 0 ? (
          <p className="text-sm text-slate-500">Пока нет активных воркеров. Нажмите «Запустить сбор сейчас».</p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {workerList.map((w) => {
              const pct = w.progress_total > 0 ? Math.round((w.progress_current / w.progress_total) * 100) : 0
              return (
                <div key={w.worker_id} className="bg-surface-900 border border-slate-800 rounded-xl p-4 space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs text-slate-300">{w.worker_id}</span>
                    <span
                      className={`text-xs px-2 py-0.5 rounded-full ${
                        w.status === 'running'
                          ? 'bg-emerald-500/20 text-emerald-300'
                          : 'bg-slate-700 text-slate-400'
                      }`}
                    >
                      {STAGE_LABELS[w.stage || 'idle'] || w.stage || w.status}
                    </span>
                  </div>
                  {w.current_game && (
                    <div className="text-sm text-slate-100 truncate">
                      Текущая игра: <span className="text-emerald-300">{w.current_game}</span>
                    </div>
                  )}
                  <div className="w-full h-2 bg-surface-700 rounded-full overflow-hidden">
                    <div
                      className="h-full bg-emerald-500 transition-all duration-300"
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                  <div className="flex justify-between text-xs text-slate-500">
                    <span>
                      Прогресс: {w.progress_current} / {w.progress_total}
                    </span>
                    <span>{new Date(w.updated_at).toLocaleTimeString()}</span>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </section>

      {/* Live Event Log */}
      <section className="bg-surface-800 border border-slate-800 rounded-2xl p-5 space-y-3">
        <h2 className="text-base font-semibold text-white inline-flex items-center gap-2">
          <Terminal className="w-4 h-4 text-emerald-400" /> Лента событий (Real-time)
        </h2>
        <div className="bg-surface-900 border border-slate-800 rounded-xl p-3 h-72 overflow-y-auto font-mono text-xs space-y-1.5">
          {events.length === 0 ? (
            <div className="text-slate-600 p-2">Событий пока нет...</div>
          ) : (
            events.map((ev, i) => {
              const color =
                ev.level === 'error'
                  ? 'text-rose-400'
                  : ev.level === 'warning'
                  ? 'text-amber-300'
                  : 'text-slate-200'
              return (
                <div key={`${ev.ts}-${i}`} className="flex gap-2.5 leading-relaxed">
                  <span className="text-slate-500 shrink-0">{new Date(ev.ts).toLocaleTimeString()}</span>
                  <span className="text-slate-600 shrink-0">[{ev.stage || 'log'}]</span>
                  <span className={color}>{ev.message}</span>
                </div>
              )
            })
          )}
        </div>
      </section>

      {/* Recent Runs */}
      {status && status.recent_runs.length > 0 && (
        <section className="bg-surface-800 border border-slate-800 rounded-2xl p-5 space-y-3">
          <h2 className="text-base font-semibold text-white">История запусков</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="text-xs text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="py-2 pr-4">ID</th>
                  <th className="py-2 pr-4">Тип</th>
                  <th className="py-2 pr-4">Статус</th>
                  <th className="py-2 pr-4">Обработано</th>
                  <th className="py-2 pr-4">Ошибок</th>
                  <th className="py-2">Старт</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {status.recent_runs.map((r) => (
                  <tr key={r.id} className="text-slate-300">
                    <td className="py-2.5 pr-4 font-mono text-xs">#{r.id}</td>
                    <td className="py-2.5 pr-4">{r.trigger_type === 'manual' ? 'Ручной' : 'По расписанию'}</td>
                    <td className="py-2.5 pr-4">
                      <span
                        className={`text-xs px-2 py-0.5 rounded-md ${
                          r.status === 'completed'
                            ? 'bg-emerald-500/15 text-emerald-300'
                            : r.status === 'running'
                            ? 'bg-sky-500/15 text-sky-300'
                            : 'bg-rose-500/15 text-rose-300'
                        }`}
                      >
                        {r.status}
                      </span>
                    </td>
                    <td className="py-2.5 pr-4">
                      {r.processed_count} / {r.target_count}
                    </td>
                    <td className="py-2.5 pr-4">{r.failed_count}</td>
                    <td className="py-2.5 text-xs text-slate-400">
                      {new Date(r.started_at).toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  )
}

function StatCard({
  icon,
  label,
  value,
  sub,
}: {
  icon: React.ReactNode
  label: string
  value: string
  sub?: string
}) {
  return (
    <div className="bg-surface-800 border border-slate-800 rounded-2xl p-4 space-y-1.5">
      <div className="flex items-center justify-between text-xs text-slate-400">
        <span>{label}</span>
        {icon}
      </div>
      <div className="text-2xl font-bold text-white">{value}</div>
      {sub && <div className="text-[11px] text-slate-500 truncate">{sub}</div>}
    </div>
  )
}
