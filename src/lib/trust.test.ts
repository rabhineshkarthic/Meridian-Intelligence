// Run: node --experimental-strip-types --test src/lib/*.test.ts
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { annotate, correctionsFor, costLabel, findingTrust, rankText } from './trust.ts'

const f = (over: Record<string, unknown> = {}) => ({
  id: 'F1', title: 't', statement: 's', category: 'Market', confidence: 'Medium', impact: 'High', companies: [], rationale: '', initialStatus: 'pending',
  evidence: [{ excerptId: 'D1-E1', stance: 'supports' }], evidenceStatus: 'validated', citationCheck: { total: 1, exact: 1, supporting: 1 },
  independence: { documents: 1, independent: 1, groups: [{ label: 'Cox', sourceIds: ['D1'] }] }, ...over,
}) as never

test('citation match is never presented as verification or approval', () => {
  const labels = findingTrust(f(), 'pending')
  assert.equal(labels.find((l) => l.key === 'citation')!.label, 'Citation matched · 1 quotation')
  assert.ok(!labels.some((l) => /verified|approved/i.test(l.label)))
  assert.equal(labels.find((l) => l.key === 'review')!.label, 'Not analyst-reviewed')
  assert.equal(labels.find((l) => l.key === 'corroboration')!.label, 'Single independent source')
})

test('analyst approval and corroboration are separate labels', () => {
  const labels = findingTrust(f({ independence: { documents: 3, independent: 2, groups: [{ label: 'A', sourceIds: [] }, { label: 'B', sourceIds: [] }] } }), 'verified')
  assert.equal(labels.find((l) => l.key === 'review')!.label, 'Analyst approved')
  assert.match(labels.find((l) => l.key === 'corroboration')!.label, /^Independently corroborated · 2/)
})

test('no supporting quotation and failed checks are shown as such', () => {
  const labels = findingTrust(f({ evidenceStatus: 'insufficient', checks: [{ kind: 'unsupported_figure', text: '12% not found' }] }), 'pending')
  assert.equal(labels[0].label, 'No matched supporting quotation')
  assert.equal(labels.at(-1)!.key, 'uncertain')
})

test('a correction is placed beside the exact sentence it corrects, text unchanged', () => {
  const text = 'Market data is strong. The executive synthesis was flagged as out of date. Pricing is limited.'
  const c = { id: 'SC-1', kind: 'system', target: 'aiLimitations', status: 'active', statement: 'The executive synthesis was flagged as out of date.', text: 'Inaccurate', author: 'x', at: null } as const
  const parts = annotate(text, [c])
  assert.equal(parts.map((p) => p.text).join(''), text)
  assert.equal(parts.find((p) => p.corrections.length)!.text, c.statement)
  assert.deepEqual(annotate(text, [{ ...c, status: 'resolved' }]).length, 1)
  assert.equal(correctionsFor([c], 'aiLimitations').length, 1)
  assert.equal(correctionsFor([c], 'executiveSummary').length, 0)
})

test('neutral rank wording and cumulative cost wording', () => {
  assert.equal(rankText({ rankLabel: 'Highest of 4', vsMarket: 'above', smallBase: true }, 'Total (Estimates)'), 'Highest of 4 · above total (estimates) · small base')
  assert.ok(!/advantage|gap/i.test(rankText({ rankLabel: '2nd of 4' })))
  assert.equal(costLabel(0.006823, 2), '$0.00682 total across 2 requests')
  assert.equal(costLabel(0.0029, 1), '$0.00290')
})
