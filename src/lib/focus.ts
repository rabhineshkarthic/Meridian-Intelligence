// The seven focus areas of Meridian Intelligence. The selection decides which analysis tasks the backend plans and runs;
// the keys match the backend (app/workflow/plan.py FOCUS_AREAS).
import { Gauge, Lightbulb, ShieldAlert, ShoppingBag, Swords, Tag, TrendingUp, type LucideIcon } from 'lucide-react'

export interface FocusArea {
  id: string
  label: string
  hint: string
  icon: LucideIcon
}

export const FOCUS_AREAS: FocusArea[] = [
  { id: 'competitors', label: 'Competitors', hint: 'Positioning, comparison, strengths, weaknesses and strategic moves', icon: Swords },
  { id: 'trends', label: 'Market trends', hint: 'Market size, growth, demand patterns and structural trends', icon: TrendingUp },
  { id: 'risks', label: 'Risks', hint: 'Regulatory, financial, operational and market risks; conflicting evidence', icon: ShieldAlert },
  { id: 'strategy', label: 'Strategy', hint: 'Opportunities, implications and evidence-based recommendations', icon: Lightbulb },
  { id: 'consumer', label: 'Consumer perspective', hint: 'Preferences, motivations, satisfaction, segments and expectations', icon: ShoppingBag },
  { id: 'product', label: 'Product & customer experience', hint: 'Quality, portfolio, innovation, service and promise versus feedback', icon: Gauge },
  { id: 'pricing', label: 'Pricing & positioning', hint: 'Price strategy, perceived value, premium versus value, promotion and loyalty', icon: Tag },
]

export const ALL_FOCUS = FOCUS_AREAS.map((f) => f.id)

/** Keeps the canonical order, so the same selection always produces the same plan. */
export const orderFocus = (ids: string[]) => ALL_FOCUS.filter((id) => ids.includes(id))
