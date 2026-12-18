import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  ArrowLeft,
  ExternalLink,
  Youtube,
  ThumbsUp,
  ThumbsDown,
  Sparkles,
  Film,
  Gamepad2,
  Calendar,
  Building2,
} from 'lucide-react'
import { fetchGameDetail, GameDetail } from '../api'
import { ScoreBadge } from '../components/ScoreBadge'

function formatViews(n: number | null): string {
  if (!n) return ''
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M просмотров`
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K просмотров`
  return `${n} просмотров`
}

export function GameDetailPage() {
  const { slug } = useParams<{ slug: string }>()
  const [game, setGame] = useState<GameDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!slug) return
    let cancelled = false
    setLoading(true)
    setError(null)
    fetchGameDetail(slug)
      .then((data) => {
        if (!cancelled) setGame(data)
      })
      .catch((err) => {
        if (!cancelled) setError(String(err))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    window.scrollTo({ top: 0, behavior: 'smooth' })
    return () => {
      cancelled = true
    }
  }, [slug])

  if (loading) {
    return <div className="h-96 bg-surface-800 rounded-2xl animate-pulse border border-slate-800" />
  }

  if (error || !game) {
    return (
      <div className="bg-surface-800 border border-slate-800 rounded-2xl p-8 text-center space-y-4">
        <p className="text-rose-400">Не удалось загрузить игру: {error || 'Не найдена'}</p>
        <Link to="/" className="inline-flex items-center gap-2 text-emerald-400 hover:underline">
          <ArrowLeft className="w-4 h-4" /> Вернуться в каталог
        </Link>
      </div>
    )
  }

  return (
    <div className="space-y-8">
      <Link
        to="/"
        className="inline-flex items-center gap-2 text-sm text-slate-400 hover:text-emerald-400 transition-colors"
      >
        <ArrowLeft className="w-4 h-4" /> Назад в каталог
      </Link>

      {/* Hero */}
      <section className="bg-surface-800 border border-slate-800 rounded-2xl p-6 flex flex-col md:flex-row gap-6">
        <div className="w-full md:w-56 shrink-0">
          <div className="aspect-[3/4] rounded-xl overflow-hidden bg-surface-900 border border-slate-700/60">
            {game.cover_url ? (
              <img src={game.cover_url} alt={game.title} className="w-full h-full object-cover" />
            ) : (
              <div className="w-full h-full flex items-center justify-center text-slate-700">
                <Gamepad2 className="w-12 h-12" />
              </div>
            )}
          </div>
        </div>

        <div className="flex-1 space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <h1 className="text-2xl md:text-3xl font-bold text-white">{game.title}</h1>
              <div className="flex flex-wrap items-center gap-4 text-sm text-slate-400 mt-2">
                {game.developer && (
                  <span className="inline-flex items-center gap-1.5">
                    <Building2 className="w-4 h-4 text-slate-500" /> {game.developer}
                  </span>
                )}
                {game.release_date && (
                  <span className="inline-flex items-center gap-1.5">
                    <Calendar className="w-4 h-4 text-slate-500" /> {game.release_date}
                  </span>
                )}
                <a
                  href={game.metacritic_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-emerald-400 hover:underline"
                >
                  Metacritic <ExternalLink className="w-3.5 h-3.5" />
                </a>
              </div>
            </div>

            <div className="flex items-center gap-3">
              <div className="text-center">
                <ScoreBadge score={game.best_metascore} type="meta" size="lg" />
                <span className="block text-[11px] text-slate-400 mt-1">Metascore</span>
              </div>
              <div className="text-center">
                <ScoreBadge score={game.best_userscore} type="user" size="lg" />
                <span className="block text-[11px] text-slate-400 mt-1">Userscore</span>
              </div>
            </div>
          </div>

          {game.genres.length > 0 && (
            <div className="flex flex-wrap gap-2">
              {game.genres.map((genre) => (
                <span
                  key={genre}
                  className="text-xs px-2.5 py-1 rounded-lg bg-emerald-500/10 text-emerald-300 border border-emerald-500/20"
                >
                  {genre}
                </span>
              ))}
            </div>
          )}

          {game.description && (
            <p className="text-sm text-slate-300 leading-relaxed whitespace-pre-line">{game.description}</p>
          )}
        </div>
      </section>

      {/* Scores by Platform */}
      <section className="bg-surface-800 border border-slate-800 rounded-2xl p-6 space-y-4">
        <h2 className="text-lg font-semibold text-white">Оценки по платформам</h2>
        {game.platforms.length === 0 ? (
          <p className="text-sm text-slate-500">Нет данных по платформам.</p>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {game.platforms.map((p) => (
              <div
                key={p.slug}
                className="bg-surface-900/90 border border-slate-800 rounded-xl p-4 flex items-center justify-between gap-3"
              >
                <div>
                  <div className="font-medium text-slate-100">{p.name}</div>
                  <div className="text-xs text-slate-500 mt-0.5">
                    Критиков: {p.metascore_count} • Игроков: {p.userscore_count}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <ScoreBadge score={p.metascore} type="meta" size="sm" />
                  <ScoreBadge score={p.userscore} type="user" size="sm" />
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* AI Review Summaries: Critics vs Users */}
      <section className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <SummaryCard
          title="Резюме отзывов критиков"
          count={game.critic_reviews_count}
          summary={game.critic_summary_text}
          pros={game.critic_summary_pros}
          cons={game.critic_summary_cons}
          accent="emerald"
        />
        <SummaryCard
          title="Резюме отзывов игроков"
          count={game.user_reviews_count}
          summary={game.user_summary_text}
          pros={game.user_summary_pros}
          cons={game.user_summary_cons}
          accent="violet"
        />
      </section>

      {/* Trailer / Video */}
      {game.trailer_url && (
        <section className="bg-surface-800 border border-slate-800 rounded-2xl p-6 space-y-4">
          <div className="flex items-center justify-between gap-3">
            <h2 className="text-lg font-semibold text-white inline-flex items-center gap-2">
              <Film className="w-5 h-5 text-emerald-400" /> Видео с Metacritic
            </h2>
            <a
              href={game.trailer_url}
              target="_blank"
              rel="noreferrer"
              className="text-sm text-emerald-400 hover:underline inline-flex items-center gap-1"
            >
              Открыть видео <ExternalLink className="w-3.5 h-3.5" />
            </a>
          </div>
          {game.trailer_title && <p className="text-sm text-slate-400">{game.trailer_title}</p>}
          {game.trailer_url.endsWith('.html') && (
            <div className="aspect-video w-full max-w-3xl rounded-xl overflow-hidden bg-black border border-slate-800">
              <iframe
                src={game.trailer_url}
                title={game.trailer_title || game.title}
                className="w-full h-full"
                allowFullScreen
              />
            </div>
          )}
        </section>
      )}

      {/* YouTube Let's Play */}
      {game.youtube_letsplay && (
        <section className="bg-surface-800 border border-slate-800 rounded-2xl p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-semibold text-white inline-flex items-center gap-2">
              <Youtube className="w-5 h-5 text-red-500" /> Разбор популярного летсплея на YouTube
            </h2>
            {game.youtube_letsplay.transcript_source && game.youtube_letsplay.transcript_source !== 'none' && (
              <span className="text-xs px-2.5 py-1 rounded-lg bg-surface-700 text-slate-300 border border-slate-700">
                Источник: {game.youtube_letsplay.transcript_source === 'captions' ? 'Субтитры YouTube' : 'Groq Whisper STT'}
              </span>
            )}
          </div>

          {game.youtube_letsplay.video_url ? (
            <div className="flex flex-col md:flex-row gap-5">
              {game.youtube_letsplay.thumbnail_url && (
                <a
                  href={game.youtube_letsplay.video_url}
                  target="_blank"
                  rel="noreferrer"
                  className="md:w-64 shrink-0 rounded-xl overflow-hidden border border-slate-700/70 hover:border-red-500/60 transition-colors"
                >
                  <img
                    src={game.youtube_letsplay.thumbnail_url}
                    alt={game.youtube_letsplay.title || 'YouTube'}
                    className="w-full h-full object-cover aspect-video"
                  />
                </a>
              )}
              <div className="flex-1 space-y-3">
                <div>
                  <a
                    href={game.youtube_letsplay.video_url}
                    target="_blank"
                    rel="noreferrer"
                    className="font-semibold text-slate-100 hover:text-red-400 transition-colors inline-flex items-center gap-1.5"
                  >
                    {game.youtube_letsplay.title} <ExternalLink className="w-4 h-4 shrink-0" />
                  </a>
                  <p className="text-xs text-slate-400 mt-1">
                    {game.youtube_letsplay.channel_name}
                    {game.youtube_letsplay.view_count ? ` • ${formatViews(game.youtube_letsplay.view_count)}` : ''}
                  </p>
                </div>

                {game.youtube_letsplay.ai_conclusion ? (
                  <p className="text-sm text-slate-200 leading-relaxed bg-surface-900/80 border border-slate-800 rounded-xl p-4">
                    {game.youtube_letsplay.ai_conclusion}
                  </p>
                ) : (
                  <p className="text-sm text-slate-500">
                    AI-заключение пока недоступно ({game.youtube_letsplay.status}).
                  </p>
                )}
              </div>
            </div>
          ) : (
            <p className="text-sm text-slate-500">
              Летсплей не найден ({game.youtube_letsplay.error_message || game.youtube_letsplay.status}).
            </p>
          )}
        </section>
      )}

      {/* Similar Games */}
      {game.similar_games.length > 0 && (
        <section className="space-y-4">
          <h2 className="text-lg font-semibold text-white">Похожие игры в базе</h2>
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-4">
            {game.similar_games.map((sg) => (
              <Link
                key={sg.slug}
                to={`/game/${sg.slug}`}
                className="group bg-surface-800 border border-slate-800 hover:border-emerald-500/50 rounded-xl overflow-hidden flex flex-col transition-all"
              >
                <div className="aspect-[3/4] bg-surface-900 relative overflow-hidden">
                  {sg.cover_url ? (
                    <img
                      src={sg.cover_url}
                      alt={sg.title}
                      loading="lazy"
                      className="w-full h-full object-cover group-hover:scale-105 transition-transform"
                    />
                  ) : (
                    <div className="w-full h-full flex items-center justify-center text-slate-700">
                      <Gamepad2 className="w-8 h-8" />
                    </div>
                  )}
                  <div className="absolute top-2 right-2">
                    <ScoreBadge score={sg.best_metascore} type="meta" size="sm" />
                  </div>
                </div>
                <div className="p-2.5">
                  <div className="text-xs font-medium text-slate-100 group-hover:text-emerald-300 line-clamp-2">
                    {sg.title}
                  </div>
                </div>
              </Link>
            ))}
          </div>
        </section>
      )}
    </div>
  )
}

function SummaryCard({
  title,
  count,
  summary,
  pros,
  cons,
  accent,
}: {
  title: string
  count: number
  summary: string | null
  pros: string[]
  cons: string[]
  accent: 'emerald' | 'violet'
}) {
  const iconColor = accent === 'emerald' ? 'text-emerald-400' : 'text-violet-400'

  return (
    <div className="bg-surface-800 border border-slate-800 rounded-2xl p-6 space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold text-white inline-flex items-center gap-2">
          <Sparkles className={`w-5 h-5 ${iconColor}`} /> {title}
        </h2>
        <span className="text-xs text-slate-400">Отзывов: {count}</span>
      </div>

      {!summary && pros.length === 0 && cons.length === 0 ? (
        <p className="text-sm text-slate-500">Пока недостаточно отзывов для формирования резюме.</p>
      ) : (
        <div className="space-y-4">
          {summary && <p className="text-sm text-slate-200 leading-relaxed">{summary}</p>}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="bg-emerald-950/25 border border-emerald-500/20 rounded-xl p-3.5 space-y-2">
              <div className="text-xs font-semibold text-emerald-400 inline-flex items-center gap-1.5">
                <ThumbsUp className="w-3.5 h-3.5" /> Что нравится
              </div>
              {pros.length > 0 ? (
                <ul className="space-y-1.5 text-xs text-slate-200">
                  {pros.map((item, i) => (
                    <li key={i} className="flex gap-2">
                      <span className="text-emerald-400">+</span>
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-xs text-slate-500">—</p>
              )}
            </div>

            <div className="bg-rose-950/25 border border-rose-500/20 rounded-xl p-3.5 space-y-2">
              <div className="text-xs font-semibold text-rose-400 inline-flex items-center gap-1.5">
                <ThumbsDown className="w-3.5 h-3.5" /> Что не нравится
              </div>
              {cons.length > 0 ? (
                <ul className="space-y-1.5 text-xs text-slate-200">
                  {cons.map((item, i) => (
                    <li key={i} className="flex gap-2">
                      <span className="text-rose-400">−</span>
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-xs text-slate-500">—</p>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
