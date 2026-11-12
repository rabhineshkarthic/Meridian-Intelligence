import type { TooltipProps } from 'recharts'

export function ChartTooltip({ active, payload, label, unit }: TooltipProps<number, string> & { unit?: string }) {
  if (!active || !payload?.length) return null
  return (
    <div className="min-w-[150px] rounded-md border border-line bg-white px-3 py-2 shadow-pop">
      <div className="mb-1.5 text-2xs font-semibold uppercase tracking-wide text-ink-500">{label}</div>
      <div className="space-y-1">
        {payload.map((p) => (
          <div key={p.dataKey as string} className="flex items-center gap-2 text-xs">
            <span className="size-2 rounded-sm" style={{ background: p.color }} />
            <span className="flex-1 text-ink-600">{p.name}</span>
            <span className="tnum font-semibold text-ink-900">
              {p.value}
              {unit}
            </span>
          </div>
        ))}
      </div>
    </div>
  )
}
