// SYNTHETIC DEMONSTRATION DATA — fictional companies, publishers and figures.
import type { Project } from '../types'

export const batterySupply: Project = {
  id: 'p-battery',
  code: 'BSC-26',
  name: 'Battery Supply Chain Resilience',
  shortName: 'Battery Supply Chain',
  client: 'Synthetic client · Tier-1 supplier',
  objective:
    'Evaluate European cell-manufacturing capacity, chemistry mix and raw-material exposure to identify supply risks for 2027–2029 sourcing contracts.',
  status: 'In review',
  updated: '23 Oct 2026, 11:05',
  owner: 'L. Moreau',
  team: ['L. Moreau', 'A. Karthic', 'P. Nowak'],
  scope: ['European gigafactories', 'LFP · NMC · Na-ion', 'Cathode & lithium inputs', '2027–2029'],
  dueDate: '06 Nov 2026',
  synthesisRun: { id: 'RUN-0139', completed: '23 Oct 2026, 10:51', duration: '2m 04s', model: 'Synthesis engine (mock)', coverage: 88 },
  researchQuestions: [
    { id: 'RQ1', question: 'Will announced European cell capacity materialise on schedule?', owner: 'L. Moreau', status: 'In synthesis', findingIds: ['F1', 'F2'] },
    { id: 'RQ2', question: 'How exposed is European LFP production to imported cathode material?', owner: 'P. Nowak', status: 'Answered', findingIds: ['F3'] },
    { id: 'RQ3', question: 'Is sodium-ion a credible hedge for entry-segment applications?', owner: 'A. Karthic', status: 'Open', findingIds: ['F4'] },
  ],
  sources: [
    { id: 'S1', title: 'European gigafactory tracker — October', publisher: 'Cellwatch Analytics (synthetic)', type: 'Dataset', date: '08 Oct 2026', added: '15 Oct 2026', reliability: 'High', region: 'Europe', pages: 30, status: 'Processed', entities: ['Arktis Cells', 'Ventora Energy', 'Lumacell'], summary: 'Status of announced cell plants, capacity and ramp progress.',
      excerpts: [
        { id: 'S1-1', sourceId: 'S1', location: 'Table 2', text: 'Of 41 GWh of capacity scheduled to start in 2026, only 17 GWh is currently producing at commercial yields.', highlight: 'only 17 GWh is currently producing' },
        { id: 'S1-2', sourceId: 'S1', location: 'p. 9', text: 'Three projects totalling 38 GWh have been formally paused or re-scoped since June.', highlight: 'formally paused or re-scoped' },
      ] },
    { id: 'S2', title: 'Arktis Cells restructuring update', publisher: 'Nordic Industry Wire', type: 'News', date: '14 Oct 2026', added: '16 Oct 2026', reliability: 'Medium', region: 'Sweden', pages: 2, status: 'Processed', entities: ['Arktis Cells'], summary: 'Arktis narrows focus to existing customer programmes.',
      excerpts: [{ id: 'S2-1', sourceId: 'S2', location: '¶ 2', text: 'Arktis will concentrate production on two existing customer programmes and defer its second-line expansion indefinitely.', highlight: 'defer its second-line expansion indefinitely' }] },
    { id: 'S3', title: 'Cathode precursor trade flows', publisher: 'Materials Policy Review', type: 'Analyst report', date: '01 Oct 2026', added: '15 Oct 2026', reliability: 'High', region: 'Global', pages: 26, status: 'Processed', entities: ['Hanseong Battery', 'Ventora Energy'], summary: 'Analysis of LFP cathode and precursor import dependence.',
      excerpts: [{ id: 'S3-1', sourceId: 'S3', location: 'p. 14', text: 'An estimated 85–90% of LFP cathode material used in European cell production is imported from a single region.', highlight: '85–90% of LFP cathode material' }] },
    { id: 'S4', title: 'Ventora Energy H1 investor presentation', publisher: 'Ventora Energy (synthetic)', type: 'Investor deck', date: '19 Sep 2026', added: '15 Oct 2026', reliability: 'High', region: 'Poland', pages: 34, status: 'Processed', entities: ['Ventora Energy'], summary: 'Capacity ramp and LFP line plans.',
      excerpts: [
        { id: 'S4-1', sourceId: 'S4', location: 'Slide 11', text: 'Our LFP line will reach nameplate capacity of 16 GWh by Q4 2026.', highlight: 'nameplate capacity of 16 GWh by Q4 2026' },
        { id: 'S4-2', sourceId: 'S4', location: 'Slide 15', text: 'We are qualifying a European cathode partner for 30% of volume from 2028.', highlight: '30% of volume from 2028' },
      ] },
    { id: 'S5', title: 'Sodium-ion readiness assessment', publisher: 'Electrochem Futures Lab (synthetic)', type: 'Analyst report', date: '27 Sep 2026', added: '17 Oct 2026', reliability: 'Medium', region: 'Global', pages: 40, status: 'Processed', entities: ['Lumacell', 'Hanseong Battery'], summary: 'Cost and performance outlook for sodium-ion cells.',
      excerpts: [{ id: 'S5-1', sourceId: 'S5', location: 'p. 22', text: 'Sodium-ion cells could reach cost parity with LFP by 2028 for stationary and low-range mobility applications, but energy density remains 20–30% lower.', highlight: 'cost parity with LFP by 2028' }] },
    { id: 'S6', title: 'Plant ramp-up commentary — Ventora', publisher: 'Industrial Europe Weekly', type: 'News', date: '20 Oct 2026', added: '22 Oct 2026', reliability: 'Medium', region: 'Poland', pages: 2, status: 'Processed', entities: ['Ventora Energy'], summary: 'Local reporting on yield challenges.',
      excerpts: [{ id: 'S6-1', sourceId: 'S6', location: '¶ 4', text: 'Workers describe yield rates on the new LFP line as “well below target”, with full output unlikely before mid-2027.', highlight: 'full output unlikely before mid-2027' }] },
    { id: 'S7', title: 'Lithium price outlook Q4', publisher: 'Commodity Lens (synthetic)', type: 'Analyst report', date: '22 Oct 2026', added: '23 Oct 2026', reliability: 'Medium', region: 'Global', pages: 12, status: 'Queued', entities: [], summary: 'Queued for extraction.', excerpts: [] },
  ],
  findings: [
    { id: 'F1', title: 'European cell capacity is ramping well behind announcements', category: 'Supply chain', confidence: 'High', confidenceScore: 84, impact: 'High', statement: 'Less than half of capacity scheduled for 2026 is producing at commercial yields, and several projects have been paused.', companies: ['Arktis Cells', 'Lumacell'], evidence: [{ excerptId: 'S1-1', stance: 'supports' }, { excerptId: 'S1-2', stance: 'supports' }, { excerptId: 'S2-1', stance: 'supports' }], rationale: 'Tracker data and a company announcement align.', initialStatus: 'verified' },
    { id: 'F2', title: 'Ventora’s LFP ramp timeline is disputed', category: 'Supply chain', confidence: 'Medium', confidenceScore: 58, impact: 'Medium', statement: 'Management guides to nameplate by Q4 2026; local reporting suggests mid-2027.', companies: ['Ventora Energy'], evidence: [{ excerptId: 'S6-1', stance: 'supports' }, { excerptId: 'S4-1', stance: 'contradicts' }], rationale: 'Conflicting company and press sources.', initialStatus: 'pending', isNew: true },
    { id: 'F3', title: 'LFP cathode supply is highly concentrated', category: 'Supply chain', confidence: 'High', confidenceScore: 80, impact: 'High', statement: 'Most LFP cathode material for European production is imported from one region; diversification begins only from 2028.', companies: ['Ventora Energy', 'Hanseong Battery'], evidence: [{ excerptId: 'S3-1', stance: 'supports' }, { excerptId: 'S4-2', stance: 'context' }], rationale: 'Independent trade analysis; partial mitigation disclosed by one producer.', initialStatus: 'pending' },
    { id: 'F4', title: 'Sodium-ion is a credible hedge only for low-range use cases', category: 'Technology', confidence: 'Medium', confidenceScore: 62, impact: 'Medium', statement: 'Cost parity with LFP may arrive by 2028 but density gap limits mobility applications.', companies: ['Lumacell'], evidence: [{ excerptId: 'S5-1', stance: 'supports' }], rationale: 'Single analytical source.', initialStatus: 'pending' },
  ],
  trends: [
    { id: 'T1', title: 'Gigafactory project attrition', direction: 'Accelerating', sourceIds: ['S1', 'S2'], horizon: '0–12 months', description: 'Announced projects are being paused or re-scoped.' },
    { id: 'T2', title: 'Cathode localisation efforts', direction: 'Emerging', sourceIds: ['S3', 'S4'], horizon: '12–36 months', description: 'Producers qualifying regional cathode partners.' },
    { id: 'T3', title: 'Sodium-ion pilot interest', direction: 'Emerging', sourceIds: ['S5'], horizon: '24–48 months', description: 'Growing pilot activity for entry and stationary use.' },
  ],
  connections: [
    { id: 'K1', title: 'Yield problems → capacity shortfall', from: { label: 'Ventora yield issues', sourceId: 'S6' }, to: { label: 'Tracker: 17 of 41 GWh producing', sourceId: 'S1' }, relation: 'explains', strength: 'Medium', description: 'Local yield reports are consistent with aggregate shortfall.' },
    { id: 'K2', title: 'Cathode concentration → partner qualification', from: { label: '85–90% import dependence', sourceId: 'S3' }, to: { label: 'Ventora EU cathode partner', sourceId: 'S4' }, relation: 'motivates', strength: 'High', description: 'Diversification plan responds to concentration risk.' },
  ],
  contradictions: [
    { id: 'C1', title: 'Ventora nameplate timing', severity: 'High', resolution: 'Unresolved', claimA: { text: 'Nameplate 16 GWh by Q4 2026.', excerptId: 'S4-1' }, claimB: { text: 'Full output unlikely before mid-2027.', excerptId: 'S6-1' }, assessment: 'Management guidance vs. anecdotal local reporting. Request customer-side delivery data.' },
  ],
  implications: [
    { id: 'I1', title: 'Dual-source cells for 2027 programmes', horizon: 'Near term', label: 'Sourcing strategy', findingIds: ['F1', 'F2'], description: 'Capacity slippage makes single-source contracts risky.' },
    { id: 'I2', title: 'Build cathode-origin clauses into contracts', horizon: 'Mid term', label: 'Contract risk', findingIds: ['F3'], description: 'Concentration exposes LFP supply to trade disruption.' },
  ],
  openQuestions: [
    { id: 'Q1', question: 'What are current delivered volumes from Ventora to its anchor customers?', why: 'Resolves C1.', suggestedSources: 'Customer interviews; customs data', priority: 'High' },
    { id: 'Q2', question: 'Which sodium-ion pilots target automotive rather than stationary use?', why: 'Tests the hedge thesis in F4.', suggestedSources: 'Patent filings; pilot announcements', priority: 'Medium' },
  ],
  competitors: [
    { id: 'arktis', name: 'Arktis Cells', hq: 'Sweden', segment: 'European start-up', momentum: 'down', x: 70, y: 40, summary: 'Restructuring; deferred expansion.' },
    { id: 'ventora', name: 'Ventora Energy', hq: 'Poland', segment: 'Regional producer', momentum: 'up', x: 35, y: 58, summary: 'LFP ramp under way; yield issues reported.' },
    { id: 'hanseong', name: 'Hanseong Battery', hq: 'South Korea', segment: 'Global incumbent', momentum: 'flat', x: 55, y: 80, summary: 'Established NMC supplier pivoting to LFP.' },
    { id: 'lumacell', name: 'Lumacell', hq: 'Germany', segment: 'Next-gen chemistry', momentum: 'flat', x: 80, y: 62, summary: 'Sodium-ion pilot line.' },
  ],
  themes: ['Capacity', 'Chemistry', 'Cost position', 'Localisation'],
  axes: { x: 'Cost position (low → high)', y: 'Execution maturity' },
  matrix: {
    arktis: { Capacity: { score: 1, label: 'Contracting', signal: 'Second line deferred.', sourceIds: ['S2'], trend: 'down' }, Chemistry: { score: 3, label: 'NMC', signal: 'High-nickel focus.', sourceIds: ['S1'], trend: 'flat' }, 'Cost position': { score: 2, label: 'High cost', signal: 'Sub-scale operations.', sourceIds: ['S1'], trend: 'down' }, Localisation: { score: 4, label: 'Local', signal: 'Nordic supply chain.', sourceIds: ['S1'], trend: 'flat' } },
    ventora: { Capacity: { score: 3, label: 'Ramping', signal: '16 GWh target; yields lagging.', sourceIds: ['S4', 'S6'], trend: 'up' }, Chemistry: { score: 4, label: 'LFP', signal: 'Dedicated LFP line.', sourceIds: ['S4'], trend: 'up' }, 'Cost position': { score: 4, label: 'Competitive', signal: 'Lower labour and energy cost.', sourceIds: ['S4'], trend: 'flat' }, Localisation: { score: 3, label: 'Partial', signal: 'EU cathode partner from 2028.', sourceIds: ['S4'], trend: 'up' } },
    hanseong: { Capacity: { score: 5, label: 'Scaled', signal: 'Large existing EU footprint.', sourceIds: ['S1'], trend: 'flat' }, Chemistry: { score: 4, label: 'Pivoting', signal: 'Adding LFP lines.', sourceIds: ['S3'], trend: 'up' }, 'Cost position': { score: 4, label: 'Scale benefits', signal: 'Procurement leverage.', sourceIds: ['S3'], trend: 'flat' }, Localisation: { score: 2, label: 'Import-reliant', signal: 'Imported cathode.', sourceIds: ['S3'], trend: 'flat' } },
    lumacell: { Capacity: { score: 1, label: 'Pilot', signal: 'Pilot-scale only.', sourceIds: ['S5'], trend: 'flat' }, Chemistry: { score: 5, label: 'Na-ion', signal: 'Sodium-ion specialist.', sourceIds: ['S5'], trend: 'up' }, 'Cost position': { score: 3, label: 'Uncertain', signal: 'Parity with LFP possible by 2028.', sourceIds: ['S5'], trend: 'up' }, Localisation: { score: 5, label: 'Material-light', signal: 'No lithium dependency.', sourceIds: ['S5'], trend: 'flat' } },
  },
  takeaway: 'European cell supply will lag announcements — dual-source 2027 programmes and hedge cathode exposure.',
  landscapeInsights: ['Only one producer has scaled European capacity', 'Cathode localisation is the common weak point', 'Sodium-ion is a material-light hedge, still at pilot scale'],
  executiveSummary:
    'European cell manufacturing capacity is materialising significantly more slowly than announced, with project attrition accelerating. LFP production remains highly dependent on imported cathode material, and diversification efforts only begin to take effect from 2028. Sodium-ion is emerging as a potential hedge for low-range applications but is not yet a substitute for mainstream automotive use.',
  recommendations: [
    'Obtain delivered-volume data from Ventora’s anchor customers to resolve the ramp-timing contradiction (C1).',
    'Model supply exposure under a cathode trade-disruption scenario for 2027 contracts (F3).',
    'Track automotive-grade sodium-ion pilot announcements quarterly (F4).',
  ],
}
