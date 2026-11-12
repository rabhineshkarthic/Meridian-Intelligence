import { cn } from '@/lib/utils'

/** Renders an excerpt with the engine's anchor span highlighted. */
export function ExcerptText({ text, highlight, contra, className }: { text: string; highlight?: string; contra?: boolean; className?: string }) {
  const i = highlight ? text.indexOf(highlight) : -1
  if (!highlight || i < 0) return <span className={className}>{text}</span>
  return (
    <span className={className}>
      {text.slice(0, i)}
      <mark className={cn(contra ? 'mark-hl-contra' : 'mark-hl')}>{highlight}</mark>
      {text.slice(i + highlight.length)}
    </span>
  )
}
