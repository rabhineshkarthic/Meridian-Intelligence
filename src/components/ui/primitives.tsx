import * as TooltipPrimitive from '@radix-ui/react-tooltip'
import { cva, type VariantProps } from 'class-variance-authority'
import { forwardRef, type ButtonHTMLAttributes, type HTMLAttributes, type InputHTMLAttributes, type ReactNode } from 'react'
import { cn } from '@/lib/utils'

/* ------------------------------------------------------------------ Button */

const buttonVariants = cva(
  'inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-md font-medium transition-colors disabled:pointer-events-none disabled:opacity-50 [&_svg]:size-3.5 [&_svg]:shrink-0',
  {
    variants: {
      variant: {
        primary: 'bg-navy-900 text-white hover:bg-navy-800 shadow-sm',
        accent: 'bg-accent-500 text-white hover:bg-accent-600 shadow-sm',
        secondary: 'bg-white text-ink-800 border border-line-strong hover:bg-ink-300/10 hover:border-ink-300 shadow-[0_1px_1px_rgba(16,24,40,0.04)]',
        ghost: 'text-ink-600 hover:bg-ink-900/[0.05] hover:text-ink-900',
        subtle: 'bg-ink-900/[0.04] text-ink-700 hover:bg-ink-900/[0.07]',
      },
      size: {
        xs: 'h-6 px-2 text-xs',
        sm: 'h-7 px-2.5 text-sm',
        md: 'h-8 px-3 text-sm',
        icon: 'h-7 w-7',
      },
    },
    defaultVariants: { variant: 'secondary', size: 'sm' },
  },
)

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof buttonVariants> {}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(({ className, variant, size, ...props }, ref) => (
  <button ref={ref} className={cn(buttonVariants({ variant, size }), className)} {...props} />
))
Button.displayName = 'Button'

/* ------------------------------------------------------------------- Badge */

const badgeVariants = cva('inline-flex items-center gap-1 rounded px-1.5 h-[18px] text-2xs font-medium whitespace-nowrap [&_svg]:size-3', {
  variants: {
    tone: {
      neutral: 'bg-ink-900/[0.05] text-ink-600',
      outline: 'border border-line-strong text-ink-600 bg-white',
      accent: 'bg-accent-50 text-accent-700 ring-1 ring-inset ring-accent-200/70',
      indigo: 'bg-[#EEF0FC] text-[#3B46B0] ring-1 ring-inset ring-[#D6DAF7]',
      amber: 'bg-[#FBF3E3] text-[#8A5D0A] ring-1 ring-inset ring-[#F0DDB4]',
      rose: 'bg-[#FBEEF3] text-[#9C3A5E] ring-1 ring-inset ring-[#F2D3DF]',
      navy: 'bg-navy-900 text-white',
    },
  },
  defaultVariants: { tone: 'neutral' },
})

export function Badge({ className, tone, ...props }: HTMLAttributes<HTMLSpanElement> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ tone }), className)} {...props} />
}

/* ------------------------------------------------------------------- Panel */

export function Panel({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn('rounded-lg border border-line bg-white shadow-panel', className)} {...props} />
}

export function PanelHeader({
  title,
  subtitle,
  icon,
  actions,
  className,
}: {
  title: ReactNode
  subtitle?: ReactNode
  icon?: ReactNode
  actions?: ReactNode
  className?: string
}) {
  return (
    <div className={cn('flex items-center gap-2 border-b border-line-soft px-4 h-11', className)}>
      {icon && <span className="text-ink-400 [&_svg]:size-3.5">{icon}</span>}
      <div className="min-w-0 flex-1 flex items-baseline gap-2">
        <h3 className="text-sm font-semibold text-ink-900 truncate">{title}</h3>
        {subtitle && <span className="text-xs text-ink-500 truncate">{subtitle}</span>}
      </div>
      {actions && <div className="flex items-center gap-1">{actions}</div>}
    </div>
  )
}

/* ------------------------------------------------------------------- Input */

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement> & { icon?: ReactNode }>(
  ({ className, icon, ...props }, ref) => (
    <div className={cn('relative flex items-center', className)}>
      {icon && <span className="pointer-events-none absolute left-2.5 text-ink-400 [&_svg]:size-3.5">{icon}</span>}
      <input
        ref={ref}
        className={cn(
          'h-7 w-full rounded-md border border-line-strong bg-white text-sm text-ink-900 placeholder:text-ink-400 transition-colors focus:border-accent-400 focus:outline-none focus:ring-2 focus:ring-accent-400/20',
          icon ? 'pl-8 pr-2.5' : 'px-2.5',
        )}
        {...props}
      />
    </div>
  ),
)
Input.displayName = 'Input'

/* --------------------------------------------------------------- Segmented */

export function Segmented<T extends string>({
  value,
  onChange,
  options,
  className,
  size = 'sm',
}: {
  value: T
  onChange: (v: T) => void
  options: { value: T; label: ReactNode; count?: number }[]
  className?: string
  size?: 'xs' | 'sm'
}) {
  return (
    <div className={cn('inline-flex items-center rounded-md bg-ink-900/[0.05] p-0.5', className)}>
      {options.map((o) => (
        <button
          key={o.value}
          onClick={() => onChange(o.value)}
          className={cn(
            'inline-flex items-center gap-1.5 rounded-[5px] font-medium transition-all [&_svg]:size-3.5',
            size === 'xs' ? 'h-6 px-2 text-xs' : 'h-6 px-2.5 text-sm',
            value === o.value ? 'bg-white text-ink-900 shadow-[0_1px_2px_rgba(16,24,40,0.10)]' : 'text-ink-500 hover:text-ink-800',
          )}
        >
          {o.label}
          {o.count !== undefined && <span className={cn('tnum text-2xs', value === o.value ? 'text-ink-500' : 'text-ink-400')}>{o.count}</span>}
        </button>
      ))}
    </div>
  )
}

/* -------------------------------------------------------------------- Tabs */

export function Tabs<T extends string>({
  value,
  onChange,
  tabs,
  className,
}: {
  value: T
  onChange: (v: T) => void
  tabs: { value: T; label: string; count?: number; icon?: ReactNode }[]
  className?: string
}) {
  return (
    <div className={cn('flex items-center gap-5 border-b border-line', className)} role="tablist">
      {tabs.map((t) => {
        const active = t.value === value
        return (
          <button
            key={t.value}
            role="tab"
            aria-selected={active}
            onClick={() => onChange(t.value)}
            className={cn(
              'relative -mb-px flex h-9 items-center gap-1.5 border-b-2 text-sm font-medium transition-colors [&_svg]:size-3.5',
              active ? 'border-navy-900 text-ink-900' : 'border-transparent text-ink-500 hover:text-ink-800',
            )}
          >
            {t.icon}
            {t.label}
            {t.count !== undefined && (
              <span className={cn('tnum rounded px-1 text-2xs', active ? 'bg-navy-900 text-white' : 'bg-ink-900/[0.06] text-ink-500')}>{t.count}</span>
            )}
          </button>
        )
      })}
    </div>
  )
}

/* ----------------------------------------------------------------- Tooltip */

export function Tip({ content, children, side = 'top' }: { content: ReactNode; children: ReactNode; side?: 'top' | 'bottom' | 'left' | 'right' }) {
  return (
    <TooltipPrimitive.Root>
      <TooltipPrimitive.Trigger asChild>{children}</TooltipPrimitive.Trigger>
      <TooltipPrimitive.Portal>
        <TooltipPrimitive.Content
          side={side}
          sideOffset={6}
          className="z-50 max-w-xs rounded-md bg-navy-900 px-2.5 py-1.5 text-xs text-white shadow-pop animate-fade-in"
        >
          {content}
        </TooltipPrimitive.Content>
      </TooltipPrimitive.Portal>
    </TooltipPrimitive.Root>
  )
}

export const TooltipProvider = TooltipPrimitive.Provider

/* --------------------------------------------------------------------- Kbd */

export function Kbd({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <kbd className={cn('inline-flex h-[18px] min-w-[18px] items-center justify-center rounded border border-line-strong bg-white px-1 font-mono text-[10px] text-ink-500', className)}>
      {children}
    </kbd>
  )
}

/* --------------------------------------------------------------- Separator */

export function Divider({ vertical, className }: { vertical?: boolean; className?: string }) {
  return <div className={cn(vertical ? 'w-px self-stretch bg-line' : 'h-px w-full bg-line', className)} />
}
