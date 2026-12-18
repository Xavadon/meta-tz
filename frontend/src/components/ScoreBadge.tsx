interface ScoreBadgeProps {
  score: number | null
  type: 'meta' | 'user'
  size?: 'sm' | 'md' | 'lg'
}

export function ScoreBadge({ score, type, size = 'md' }: ScoreBadgeProps) {
  const sizeClass =
    size === 'lg'
      ? 'w-14 h-14 text-xl font-bold'
      : size === 'sm'
      ? 'w-8 h-8 text-xs font-bold'
      : 'w-10 h-10 text-sm font-bold'

  const shapeClass = type === 'user' ? 'rounded-full' : 'rounded-lg'

  if (score === null || score === undefined) {
    return (
      <div
        className={`${sizeClass} ${shapeClass} flex items-center justify-center bg-surface-700 text-slate-500 border border-slate-700/60 shrink-0`}
        title={type === 'meta' ? 'Metascore TBD' : 'Userscore TBD'}
      >
        —
      </div>
    )
  }

  const normalized = type === 'user' ? score * 10 : score
  let colorClass = 'bg-rose-500/20 text-rose-300 border-rose-500/40'
  if (normalized >= 75) {
    colorClass = 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
  } else if (normalized >= 50) {
    colorClass = 'bg-amber-500/20 text-amber-300 border-amber-500/40'
  }

  const display = type === 'user' ? score.toFixed(1) : String(Math.round(score))

  return (
    <div
      className={`${sizeClass} ${shapeClass} ${colorClass} border flex items-center justify-center shrink-0 tabular-nums`}
      title={type === 'meta' ? `Metascore: ${display}` : `Userscore: ${display}`}
    >
      {display}
    </div>
  )
}
