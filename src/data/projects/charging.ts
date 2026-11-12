// SYNTHETIC DEMONSTRATION DATA — fictional companies, publishers and figures.
import type { Project } from '../types'

export const charging: Project = {
  id: 'p-charging',
  code: 'CHG-26',
  name: 'Charging Infrastructure Monetisation',
  shortName: 'Charging Monetisation',
  client: 'Synthetic client · Energy utility',
  objective:
    'Identify viable revenue models for public and semi-public EV charging in urban Europe, and benchmark charge-point operator strategies.',
  status: 'Draft',
  updated: '21 Oct 2026, 09:17',
  owner: 'S. Rossi',
  team: ['S. Rossi', 'J. Weber'],
  scope: ['Urban AC & DC', 'Charge-point operators', 'DE · FR · IT · NL', '2026–2030'],
  dueDate: '28 Nov 2026',
  synthesisRun: { id: 'RUN-0131', completed: '21 Oct 2026, 09:02', duration: '1m 37s', model: 'Synthesis engine (mock)', coverage: 74 },
  researchQuestions: [
    { id: 'RQ1', question: 'Which urban charging formats achieve sustainable utilisation?', owner: 'S. Rossi', status: 'In synthesis', findingIds: ['F1', 'F2'] },
    { id: 'RQ2', question: 'Do ancillary revenues (retail, advertising) materially change site economics?', owner: 'J. Weber', status: 'Open', findingIds: ['F3'] },
  ],
  sources: [
    { id: 'S1', title: 'Urban charging hub benchmark', publisher: 'GridMotion Research (synthetic)', type: 'Analyst report', date: '04 Oct 2026', added: '19 Oct 2026', reliability: 'High', region: 'DE · NL', pages: 38, status: 'Processed', entities: ['Ampera Networks', 'VoltPath'], summary: 'Benchmark of utilisation and margins at urban hubs.',
      excerpts: [
        { id: 'S1-1', sourceId: 'S1', location: 'p. 17', text: 'Urban DC hubs with six or more bays reached break-even utilisation of 18% within 22 months on average.', highlight: 'break-even utilisation of 18% within 22 months' },
        { id: 'S1-2', sourceId: 'S1', location: 'p. 24', text: 'Kerbside AC posts rarely exceed 10% utilisation outside dense residential cores.', highlight: 'rarely exceed 10% utilisation' },
      ] },
    { id: 'S2', title: 'Ampera Networks strategy briefing', publisher: 'Ampera Networks (synthetic)', type: 'Investor deck', date: '26 Sep 2026', added: '19 Oct 2026', reliability: 'High', region: 'Germany', pages: 25, status: 'Processed', entities: ['Ampera Networks'], summary: 'Hub-first strategy and retail partnerships.',
      excerpts: [{ id: 'S2-1', sourceId: 'S2', location: 'Slide 9', text: 'Retail partnerships contribute 11% of site gross margin at our flagship hubs.', highlight: '11% of site gross margin' }] },
    { id: 'S3', title: 'Charging price transparency rules', publisher: 'Brussels Policy Digest', type: 'Regulatory', date: '30 Sep 2026', added: '20 Oct 2026', reliability: 'High', region: 'EU-27', pages: 11, status: 'Processed', entities: [], summary: 'Ad-hoc payment and pricing display requirements.',
      excerpts: [{ id: 'S3-1', sourceId: 'S3', location: '§ 3', text: 'New public chargers above a power threshold must accept ad-hoc card payment and display price per kWh before session start.', highlight: 'accept ad-hoc card payment' }] },
    { id: 'S4', title: 'VoltPath kerbside rollout news', publisher: 'CityTech Journal', type: 'News', date: '15 Oct 2026', added: '20 Oct 2026', reliability: 'Medium', region: 'France', pages: 2, status: 'Processed', entities: ['VoltPath'], summary: 'Kerbside AC expansion in Paris suburbs.',
      excerpts: [{ id: 'S4-1', sourceId: 'S4', location: '¶ 3', text: 'VoltPath says its lamppost-integrated AC points are profitable at 7% utilisation due to low installation cost.', highlight: 'profitable at 7% utilisation' }] },
    { id: 'S5', title: 'Retail-site charging interviews', publisher: 'Field interviews (synthetic)', type: 'Interview', date: '18 Oct 2026', added: '21 Oct 2026', reliability: 'Low', region: 'IT', pages: 6, status: 'Processing', entities: ['Northline Charge'], summary: 'Extraction in progress.', excerpts: [] },
  ],
  findings: [
    { id: 'F1', title: 'Large urban DC hubs reach break-even within two years', category: 'Business model', confidence: 'Medium', confidenceScore: 70, impact: 'High', statement: 'Hubs with six or more bays reach break-even utilisation in under two years on average.', companies: ['Ampera Networks'], evidence: [{ excerptId: 'S1-1', stance: 'supports' }, { excerptId: 'S2-1', stance: 'context' }], rationale: 'Single benchmark with company context.', initialStatus: 'pending', isNew: true },
    { id: 'F2', title: 'Kerbside AC economics depend on installation cost, not utilisation', category: 'Business model', confidence: 'Low', confidenceScore: 46, impact: 'Medium', statement: 'Low-cost integrated AC points claim profitability at very low utilisation; independent benchmarks are more cautious.', companies: ['VoltPath'], evidence: [{ excerptId: 'S4-1', stance: 'supports' }, { excerptId: 'S1-2', stance: 'context' }], rationale: 'Claim originates from operator; needs independent verification.', initialStatus: 'flagged' },
    { id: 'F3', title: 'Ancillary revenue is meaningful but secondary', category: 'Business model', confidence: 'Medium', confidenceScore: 60, impact: 'Low', statement: 'Retail partnerships add roughly a tenth of site margin at flagship hubs.', companies: ['Ampera Networks'], evidence: [{ excerptId: 'S2-1', stance: 'supports' }], rationale: 'Company-reported figure for flagship sites only.', initialStatus: 'pending' },
  ],
  trends: [
    { id: 'T1', title: 'Hub-first urban strategies', direction: 'Accelerating', sourceIds: ['S1', 'S2'], horizon: '0–24 months', description: 'Operators concentrating capital in high-throughput hubs.' },
    { id: 'T2', title: 'Payment standardisation', direction: 'Stabilising', sourceIds: ['S3'], horizon: '0–12 months', description: 'Ad-hoc payment becoming mandatory.' },
  ],
  connections: [
    { id: 'K1', title: 'Price transparency → hub competition', from: { label: 'Ad-hoc payment rules', sourceId: 'S3' }, to: { label: 'Hub benchmark', sourceId: 'S1' }, relation: 'intensifies', strength: 'Low', description: 'Inferred: easier price comparison may pressure hub margins.' },
  ],
  contradictions: [
    { id: 'C1', title: 'Kerbside AC profitability threshold', severity: 'Medium', resolution: 'Unresolved', claimA: { text: 'Profitable at 7% utilisation.', excerptId: 'S4-1' }, claimB: { text: 'Kerbside AC rarely exceeds 10% outside dense cores.', excerptId: 'S1-2' }, assessment: 'Not strictly contradictory — depends on cost basis. Requires unit-economics data.' },
  ],
  implications: [
    { id: 'I1', title: 'Prioritise hub sites in dense corridors', horizon: 'Near term', label: 'Network strategy', findingIds: ['F1'], description: 'Hub economics are the best-evidenced model.' },
  ],
  openQuestions: [
    { id: 'Q1', question: 'What is VoltPath’s installed cost per point?', why: 'Tests F2.', suggestedSources: 'Tender documents; municipal contracts', priority: 'High' },
  ],
  competitors: [
    { id: 'ampera', name: 'Ampera Networks', hq: 'Germany', segment: 'Hub operator', momentum: 'up', x: 70, y: 72, summary: 'Hub-first with retail partnerships.' },
    { id: 'voltpath', name: 'VoltPath', hq: 'France', segment: 'Kerbside AC', momentum: 'up', x: 25, y: 50, summary: 'Low-cost lamppost integration.' },
    { id: 'northline', name: 'Northline Charge', hq: 'Italy', segment: 'Retail-site DC', momentum: 'flat', x: 50, y: 45, summary: 'Supermarket partnerships.' },
  ],
  themes: ['Site strategy', 'Pricing', 'Partnerships', 'Technology'],
  axes: { x: 'Capex per site (low → high)', y: 'Network maturity' },
  matrix: {
    ampera: { 'Site strategy': { score: 5, label: 'Hubs', signal: 'Six-plus bay hubs.', sourceIds: ['S2'], trend: 'up' }, Pricing: { score: 3, label: 'Premium', signal: 'Above-average kWh price.', sourceIds: ['S1'], trend: 'flat' }, Partnerships: { score: 4, label: 'Retail', signal: '11% of site margin.', sourceIds: ['S2'], trend: 'up' }, Technology: { score: 4, label: 'HPC', signal: 'High-power chargers.', sourceIds: ['S1'], trend: 'flat' } },
    voltpath: { 'Site strategy': { score: 3, label: 'Kerbside', signal: 'Lamppost-integrated AC.', sourceIds: ['S4'], trend: 'up' }, Pricing: { score: 4, label: 'Low', signal: 'Low tariffs.', sourceIds: ['S4'], trend: 'flat' }, Partnerships: { score: 3, label: 'Municipal', signal: 'City concessions.', sourceIds: ['S4'], trend: 'up' }, Technology: { score: 2, label: 'AC only', signal: 'Low-power.', sourceIds: ['S4'], trend: 'flat' } },
    northline: { 'Site strategy': { score: 3, label: 'Retail', signal: 'Supermarket car parks.', sourceIds: ['S5'], trend: 'flat' }, Pricing: { score: 3, label: 'Mid', signal: 'Loyalty discounts.', sourceIds: [], trend: 'flat' }, Partnerships: { score: 4, label: 'Grocers', signal: 'Two grocery chains.', sourceIds: ['S5'], trend: 'flat' }, Technology: { score: 3, label: 'Mid-power DC', signal: '50–150 kW.', sourceIds: [], trend: 'flat' } },
  },
  takeaway: 'Urban DC hubs are the best-evidenced charging model; kerbside economics remain unproven.',
  landscapeInsights: ['Hub operators show the best-evidenced economics', 'Kerbside AC competes on installation cost', 'Partnerships, not hardware, differentiate operators'],
  executiveSummary:
    'Early evidence suggests large urban DC hubs are the best-supported charging business model, reaching break-even within roughly two years. Kerbside AC economics hinge on installation cost and remain contested. Ancillary retail revenue is meaningful but secondary. Source coverage is still limited; findings should be treated as preliminary.',
  recommendations: [
    'Collect installed-cost data for kerbside AC to test operator profitability claims (C1).',
    'Expand the source base with utilisation data from at least two additional markets.',
  ],
}
