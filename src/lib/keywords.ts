// Preliminary source keywords: two-word terms counted in the documents' extracted text, in the browser.
// Plain word frequency, shown while an analysis runs. They are not findings and nothing is sent anywhere.

const STOP = new Set(
  `a about above after again against all almost also although am among an and another any are around as at be became because been
  before being below between both but by can cannot could did do does doing done down due during each either else etc even ever every
  few for from further had has have having he her here hers herself him himself his how however i if in into is it its itself just
  least less like made make makes many may me might more most much must my neither no nor not now of off often on once one only onto
  or other others otherwise our ours out over own per perhaps rather same several shall she should since so some such than that the
  their theirs them themselves then there therefore these they this those though through thus to together too toward towards under
  until up upon us use used using very via was we well were what whatever when where whether which while who whom whose why will with
  within without would yet you your yours
  page pages figure figures fig table tables chart source sources note notes report reports section chapter annex appendix see
  et al ibid www http https com org pdf copyright rights reserved author authors edition vol volume pp isbn doi
  january february march april may june july august september october november december
  per cent percent year years new first second third last next`.split(/\s+/),
)
const WORD = /^\p{L}[\p{L}'’-]*\p{L}$/u
const EDGE = /^[^\p{L}]+|[^\p{L}]+$/gu

export interface Keyword {
  term: string
  /** Documents whose text contains the term. */
  documents: string[]
  occurrences: number
}

/** Counts adjacent pairs of content words in one document's passages. */
export function documentTerms(texts: string[]): Map<string, number> {
  const out = new Map<string, number>()
  for (const text of texts) {
    let prev: string | null = null
    // Pairs are two consecutive words with only a space between them: punctuation, symbols, numbers or a stopword break them.
    for (const raw of text.toLowerCase().split(/\s+/)) {
      const core = raw.replace(EDGE, '')
      const w = core.replace(/['’]s$/, '')
      const lead = !raw.startsWith(core)
      const trail = !raw.endsWith(core)
      if (lead) prev = null
      if (!WORD.test(w) || w.length < 3 || STOP.has(w)) {
        prev = null
        continue
      }
      if (prev && prev !== w) out.set(`${prev} ${w}`, (out.get(`${prev} ${w}`) ?? 0) + 1)
      prev = trail ? null : w
    }
  }
  return out
}

/** Terms found in the most documents first, then the most frequent. With several documents, only shared terms qualify. */
export function rankTerms(perDoc: Map<string, Map<string, number>>, limit = 8): Keyword[] {
  const all = new Map<string, Keyword>()
  for (const [doc, terms] of perDoc)
    for (const [term, n] of terms) {
      const k = all.get(term) ?? { term, documents: [], occurrences: 0 }
      k.documents.push(doc)
      k.occurrences += n
      all.set(term, k)
    }
  const minDocs = perDoc.size >= 2 ? 2 : 1
  const ranked = [...all.values()]
    .filter((k) => k.documents.length >= minDocs && k.occurrences >= 3)
    .sort((a, b) => b.documents.length - a.documents.length || b.occurrences - a.occurrences || a.term.localeCompare(b.term))
  // Skip singular and plural variants of a better-ranked term ("cocoa price", "cocoa prices").
  const out: Keyword[] = []
  for (const k of ranked) {
    const stem = (w: string) => w.replace(/(ies|es|s)$/, '')
    const key = k.term.split(' ').map(stem).join(' ')
    if (out.some((o) => o.term.split(' ').map(stem).join(' ') === key)) continue
    out.push(k)
    if (out.length === limit) break
  }
  return out
}
