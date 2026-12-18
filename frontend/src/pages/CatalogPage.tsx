import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Search, SlidersHorizontal, Youtube, Sparkles, ChevronLeft, ChevronRight, Gamepad2 } from 'lucide-react'
import { fetchGames, fetchPlatforms, GameListItem, PlatformOption } from '../api'
import { ScoreBadge } from '../components/ScoreBadge'

export function CatalogPage() {
  const [games, setGames] = useState<GameListItem[]>([])
  const [platforms, setPlatforms] = useState<PlatformOption[]>([])
  const [total, setTotal] = useState(0)
  const [totalPages, setTotalPages] = useState(1)
  const [loading, setLoading] = useState(true)

  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')
  const [platform, setPlatform] = useState('')
  const [sortBy, setSortBy] = useState<'metascore' | 'userscore' | 'release_date' | 'updated_at'>('metascore')
  const [page, setPage] = useState(1)

  useEffect(() => {
    fetchPlatforms().then(setPlatforms).catch(console.error)
  }, [])

  useEffect(() => {
    const t = setTimeout(() => {
      setSearch(searchInput.trim())
      setPage(1)
    }, 300)
    return () => clearTimeout(t)
  }, [searchInput])

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    fetchGames({
      search: search || undefined,
      platform: platform || undefined,
      sort_by: sortBy,
      order: 'desc',
      page,
      page_size: 20,
    })
      .then((res) => {
        if (cancelled) return
        setGames(res.items)
        setTotal(res.total)
        setTotalPages(res.total_pages)
      })
      .catch(console.error)
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [search, platform, sortBy, page])

  return (
    <div className="space-y-6">
      {/* Filter bar */}
      <div className="bg-surface-800/90 border border-slate-800 rounded-2xl p-4 flex flex-col lg:flex-row gap-3 items-stretch lg:items-center justify-between">
        <div className="relative flex-1 max-w-md">
          <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Поиск по названию игры..."
            className="w-full pl-10 pr-4 py-2.5 rounded-xl bg-surface-900 border border-slate-700/80 text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-emerald-500/60"
          />
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-2">
            <SlidersHorizontal className="w-4 h-4 text-slate-400" />
            <select
              value={platform}
              onChange={(e) => {
                setPlatform(e.target.value)
                setPage(1)
              }}
              className="bg-surface-900 border border-slate-700/80 rounded-xl px-3 py-2 text-sm text-slate-200 focus:outline-none focus:border-emerald-500/60"
            >
              <option value="">Все платформы</option>
              {platforms.map((p) => (
                <option key={p.slug} value={p.slug}>
                  {p.name} ({p.games_count})
                </option>
              ))}
            </select>
          </div>

          <select
            value={sortBy}
            onChange={(e) => {
              setSortBy(e.target.value as typeof sortBy)
              setPage(1)
            }}
            className="bg-surface-900 border border-slate-700/80 rounded-xl px-3 py-2 text-sm text-slate-200 focus:outline-none focus:border-emerald-500/60"
          >
            <option value="metascore">Сортировка: Metascore ↓</option>
            <option value="userscore">Сортировка: Userscore ↓</option>
            <option value="release_date">Сортировка: Дата релиза ↓</option>
            <option value="updated_at">Сортировка: Недавно обновлённые</option>
          </select>

          <span className="text-xs text-slate-400 px-2">Всего: {total}</span>
        </div>
      </div>

      {/* Grid */}
      {loading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
          {Array.from({ length: 8 }).map((_, i) => (
            <div key={i} className="bg-surface-800 border border-slate-800 rounded-2xl h-80 animate-pulse" />
          ))}
        </div>
      ) : games.length === 0 ? (
        <div className="bg-surface-800/60 border border-slate-800 rounded-2xl p-12 text-center space-y-3">
          <Gamepad2 className="w-10 h-10 text-slate-600 mx-auto" />
          <p className="text-slate-300 font-medium">Игры не найдены</p>
          <p className="text-sm text-slate-500">
            Попробуйте изменить фильтр или запустите сбор игр во вкладке «Live Мониторинг».
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
          {games.map((g) => {
            const activePlat = platform ? g.platforms.find((p) => p.slug === platform) : null
            const meta = activePlat ? activePlat.metascore : g.best_metascore
            const user = activePlat ? activePlat.userscore : g.best_userscore

            return (
              <Link
                key={g.id}
                to={`/game/${g.slug}`}
                className="group bg-surface-800 border border-slate-800/90 hover:border-emerald-500/50 rounded-2xl overflow-hidden flex flex-col transition-all hover:-translate-y-0.5 hover:shadow-xl hover:shadow-emerald-950/20"
              >
                <div className="relative aspect-[16/10] bg-surface-900 overflow-hidden">
                  {g.cover_url ? (
                    <img
                      src={g.cover_url}
                      alt={g.title}
                      loading="lazy"
                      className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
                    />
                  ) : (
                    <div className="w-full h-full flex items-center justify-center text-slate-700">
                      <Gamepad2 className="w-12 h-12" />
                    </div>
                  )}
                  <div className="absolute top-2.5 right-2.5 flex items-center gap-1.5 bg-surface-900/85 backdrop-blur-sm p-1 rounded-xl border border-slate-700/60">
                    <ScoreBadge score={meta} type="meta" size="sm" />
                    <ScoreBadge score={user} type="user" size="sm" />
                  </div>
                  <div className="absolute bottom-2 left-2 flex gap-1.5">
                    {g.has_youtube && (
                      <span className="inline-flex items-center gap-1 text-[10px] font-medium px-2 py-0.5 rounded-md bg-red-600/90 text-white">
                        <Youtube className="w-3 h-3" /> Let&apos;s Play
                      </span>
                    )}
                    {(g.has_critic_summary || g.has_user_summary) && (
                      <span className="inline-flex items-center gap-1 text-[10px] font-medium px-2 py-0.5 rounded-md bg-violet-600/90 text-white">
                        <Sparkles className="w-3 h-3" /> AI
                      </span>
                    )}
                  </div>
                </div>

                <div className="p-4 flex-1 flex flex-col justify-between gap-3">
                  <div>
                    <h3 className="font-semibold text-slate-100 group-hover:text-emerald-300 transition-colors line-clamp-2">
                      {g.title}
                    </h3>
                    <p className="text-xs text-slate-400 mt-1 truncate">
                      {g.developer || 'Неизвестный разработчик'}
                      {g.release_date ? ` • ${g.release_date.slice(0, 4)}` : ''}
                    </p>
                  </div>

                  <div className="flex flex-wrap gap-1">
                    {g.platforms.slice(0, 4).map((p) => (
                      <span
                        key={p.slug}
                        className="text-[11px] px-2 py-0.5 rounded-md bg-surface-700/80 text-slate-300 border border-slate-700/60"
                      >
                        {p.name}
                      </span>
                    ))}
                    {g.platforms.length > 4 && (
                      <span className="text-[11px] px-2 py-0.5 rounded-md bg-surface-700/50 text-slate-400">
                        +{g.platforms.length - 4}
                      </span>
                    )}
                  </div>
                </div>
              </Link>
            )
          })}
        </div>
      )}

      {/* Pagination */}
      {totalPages > 1 && (
        <div className="flex items-center justify-center gap-3 pt-2">
          <button
            disabled={page <= 1}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            className="inline-flex items-center gap-1 px-3.5 py-2 rounded-xl bg-surface-800 border border-slate-700 text-sm text-slate-200 disabled:opacity-40 hover:border-slate-500"
          >
            <ChevronLeft className="w-4 h-4" /> Назад
          </button>
          <span className="text-sm text-slate-400">
            Страница {page} из {totalPages}
          </span>
          <button
            disabled={page >= totalPages}
            onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            className="inline-flex items-center gap-1 px-3.5 py-2 rounded-xl bg-surface-800 border border-slate-700 text-sm text-slate-200 disabled:opacity-40 hover:border-slate-500"
          >
            Вперёд <ChevronRight className="w-4 h-4" />
          </button>
        </div>
      )}
    </div>
  )
}
