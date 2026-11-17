"""Cross-industry validation scenarios. ALL DOCUMENTS HERE ARE SYNTHETIC: fictional companies, figures and publishers,
written to exercise specific situations (sources that disagree, a revised figure, different definitions, a module with
too little evidence, a supplier among competitors, a multi-company table). Each scenario carries an answer key used by
eval/validation.py to score what Meridian Intelligence kept, flagged and rejected.

They test Meridian Intelligence's pipeline (retrieval, output contracts, citation verification, comparability rules, corrections,
recovery, budget), driven by a scripted stand-in for the model. They do not measure the quality of real AI output.
"""
from __future__ import annotations

SCENARIOS: dict[str, dict] = {
    # ── Automotive: European electric vans ────────────────────────────────────
    "automotive": {
        "name": "European electric vans (synthetic)",
        "question": "How is the European electric van market evolving in 2025-2026, and what demand, pricing, regulation and competitor developments should a van manufacturer consider?",
        "scope": ["Europe"],
        "metrics": ["Van registrations | units | higher", "Market share | % | higher"],
        "metric_rules": {"Van registrations": (r"registered", "units"), "Market share": (r"share of", "%")},
        "docs": {
            "acea-h1-2026.md": ("European Van Association", "Europe", """# Electric van registrations, first half 2026 (synthetic)

## Market
Registrations of electric vans in Europe rose 18% in the first half of 2026 to 61,200 units, the association reported.
Electric models accounted for 9.1% of new European van registrations in 2025, counting battery-electric vans only.

## Brands
Table 1 columns: Brand | H1 2026 units | H1 2025 units | Change. Row: Voltara | 21,400 | 15,100 | 41.7%. Row: Kestrel Motors | 14,900 | 16,200 | -8.0%. Row: Ardent Mobility | 9,800 | 10,400 | -5.8%. Row: Total | 61,200 | 51,900 | 17.9%.

## Note
Figures are preliminary and may be revised in the full-year report.
"""),
            "acea-fy-2026-revision.md": ("European Van Association", "Europe", """# Full-year review (synthetic)

## Revision
The association revised first-half 2026 electric van registrations to 60,450 units after late data from two member states.
"""),
            "fleet-survey-2026.md": ("Fleet Insight Partners", "Europe", """# Fleet manager survey 2026 (synthetic)

## Survey
In a survey of 1,150 fleet managers, 41% said payload loss was their main reason not to choose an electric van.
Two thirds of small-business van buyers said they would wait for cheaper models before switching.

## Charging
Depot charging cost and grid connection delays were cited by 37% of respondents as barriers to adoption.
"""),
            "price-tracker-2026.md": ("Van Price Monitor", "Europe", """# Electric van prices (synthetic)

## Prices
The average list price of a mid-size electric van fell to EUR 44,900 in 2026, 11% below the 2024 level.
Leasing rates for electric vans were EUR 120 per month higher than for diesel equivalents in the second quarter.

## Outlook
Analysts expect electric van prices to fall a further 6% in 2027 as battery costs decline.
"""),
            "policy-brief-2026.md": ("Urban Mobility Policy Lab", "Europe", """# Regulation brief (synthetic)

## Low-emission zones
From January 2027 the low-emission zone rules will bar Euro 5 diesel vans from 34 city centres.

## Subsidies
The purchase subsidy for electric light commercial vehicles was reduced from EUR 6,000 to EUR 3,000 in March 2026.
"""),
            "competitor-news-2026.md": ("Commercial Vehicle Weekly", "Europe", """# Competitor news (synthetic)

## Launches
Kestrel Motors launched a long-range electric van and cut prices on its existing range to defend share.
Voltara held a 35% share of European electric van registrations in the first half of 2026.
Kestrel Motors held a 24% share of European electric van registrations in the first half of 2026.

## Suppliers
CellForge, a battery supplier to Voltara and Kestrel Motors, expanded its Polish cell plant in 2026.
"""),
            "registrations-alt-2026.md": ("Mobility Data Office", "Europe", """# Alternative registration count (synthetic)

## Count
Including plug-in hybrid vans, electrified van registrations in Europe reached 74,000 units in the first half of 2026.
"""),
        },
        "key": {
            "facts": ["61,200", "41%", "44,900", "EUR 3,000", "34 city centres", "18%"],
            "competitors": ["Voltara", "Kestrel Motors"],
            "suppliers": ["CellForge"],
            "revision": ("61,200", "60,450"),
            "definition_difference": ("61,200", "74,000"),
            "insufficient_modules": [],
        },
    },
    # ── Consumer goods: UK clean-beauty skincare ──────────────────────────────
    "cosmetics": {
        "name": "UK clean-beauty skincare (synthetic)",
        "question": "How is the UK clean-beauty skincare market developing, and what consumer, price, regulatory and competitive factors matter for a challenger brand?",
        "scope": ["United Kingdom"],
        "metrics": ["Retail sales | GBP million | higher", "Market share | % | higher"],
        "metric_rules": {"Retail sales": (r"retail sales of", "GBP million"), "Market share": (r"share of", "%")},
        "docs": {
            "beauty-panel-2025.md": ("Beauty Retail Panel", "United Kingdom", """# Clean-beauty skincare 2025 (synthetic)

## Market
UK retail sales of clean-beauty skincare reached GBP 612 million in 2025, growing 14% year on year.
Online channels made up 46% of clean-beauty skincare sales in the UK in 2025.

## Brands
Lumea recorded retail sales of GBP 96 million in 2025 in the UK.
Botanix Labs recorded retail sales of GBP 71 million in 2025 in the UK.
Fernwood recorded retail sales of GBP 38 million in 2025 in the UK.
"""),
            "consumer-poll-2026.md": ("Shopper Pulse", "United Kingdom", """# Consumer poll (synthetic)

## Attitudes
Among 2,000 UK adults surveyed, 37% said ingredient transparency mattered more than brand name when buying a serum.
Shoppers aged 18 to 24 were twice as likely as older buyers to try a refillable skincare product.
"""),
            "shelf-prices-2026.md": ("Price Watch UK", "United Kingdom", """# Shelf prices (synthetic)

## Serums
The average shelf price of a 30 ml clean-beauty serum rose to GBP 28.40 in 2026, up 6% on the prior year.
Promotional discounts on premium serums averaged 22% during the autumn sales period.
"""),
            "market-estimate-2025.md": ("Insight Collective", "United Kingdom", """# Market estimate (synthetic)

## Size
UK retail sales of clean-beauty skincare were GBP 540 million in 2025, according to this estimate.
"""),
            "trade-news-2026.md": ("Cosmetics Trade Journal", "United Kingdom", """# Trade news (synthetic)

## Competition
Botanix Labs entered supermarkets with a lower-priced serum line to compete with Lumea.
Fernwood lost listings at two pharmacy chains after a reformulation delay.
PureSource, an ingredient supplier to Lumea and Fernwood, raised prices for botanical extracts.
"""),
        },
        "key": {
            "facts": ["612 million", "37%", "28.40", "22%"],
            "competitors": ["Lumea", "Botanix Labs", "Fernwood"],
            "suppliers": ["PureSource"],
            "contradiction": ("612 million", "540 million"),
            "insufficient_modules": ["regulation"],
        },
    },
    # ── B2B software / energy: building energy management in Germany ─────────
    "b2b_energy_software": {
        "name": "German building energy-management software (synthetic)",
        "question": "How is the market for energy-management software for commercial buildings in Germany evolving, and what customer, pricing, regulatory and competitor trends should a vendor consider?",
        "scope": ["Germany"],
        "metrics": ["Annual recurring revenue | EUR million | higher", "Customers | sites | higher"],
        "metric_rules": {"Annual recurring revenue": (r"annual recurring revenue", "EUR million"), "Customers": (r"\bsites\b", "sites")},
        "docs": {
            "market-study-2025.md": ("Gebäudetechnik Research", "Germany", """# Market study 2025 (synthetic)

## Market
Spending on building energy-management software in Germany reached EUR 410 million in 2025, up 12%.
Cloud deployments represented 58% of new energy-management contracts signed in 2025.

## Vendors
Gridwise reported annual recurring revenue of EUR 64 million in 2025 in Germany.
Kalor Systems reported annual recurring revenue of EUR 41 million in 2025 in Germany.
Enerlytics reported annual recurring revenue of EUR 29 million in 2025 in Germany.
"""),
            "buyer-interviews-2026.md": ("Facility Management Forum", "Germany", """# Buyer interviews (synthetic)

## Criteria
Of 600 facility managers interviewed, 44% said integration with existing building controls was their top purchase criterion.
Procurement cycles for mid-size buildings lengthened to nine months on average in 2026.
"""),
            "pricing-benchmark-2026.md": ("SaaS Price Index", "Germany", """# Pricing benchmark (synthetic)

## Subscriptions
Average subscription prices for energy-management platforms were EUR 1.10 per square metre per year in 2026.
Vendors offered multi-year discounts of up to 15% to win public-sector tenders.
"""),
            "regulation-note-2025.md": ("Energy Law Review", "Germany", """# Regulation note (synthetic)

## Building Energy Act
The Building Energy Act amendment requires automated energy monitoring in non-residential buildings above 290 kW from 2025.
Energy audits became mandatory every four years for companies consuming more than 2.77 GWh.
"""),
            "vendor-news-2026.md": ("Proptech Daily", "Germany", """# Vendor news (synthetic)

## Moves
Kalor Systems acquired a sensor start-up to bundle hardware with its software.
Enerlytics cut its list prices after losing two large retail chains to Gridwise.
Gridwise expects annual recurring revenue to reach EUR 90 million by 2027, according to its plan.
"""),
        },
        "key": {
            "facts": ["410 million", "44%", "1.10", "290 kW"],
            "competitors": ["Gridwise", "Kalor Systems", "Enerlytics"],
            "suppliers": [],
            "forecast": "90 million",
            "insufficient_modules": [],
        },
    },
}


# Context paragraphs (synthetic, no figures): real reports surround each key fact with discussion. Each paragraph is long
# enough to be stored as its own passage, so the planner sees realistic evidence volume per topic. No answer-key fact here.
_CONTEXT = {
    "market": "Market context: analysts describe sales volumes, market share and growth in the segment as uneven across countries, with demand "
              "shifting between quarters as buyers react to supply, product availability and the wider economic outlook for the market. The trend in "
              "registrations and sales is discussed by several market observers, who caution that growth rates depend on the base period chosen.",
    "consumers": "Customer context: surveys of buyers and customers describe purchase intent, preferences and barriers in detail, and respondents "
                 "repeatedly mention cost, convenience and trust in the product when they consider a purchase. Consumer interest varies by age and "
                 "household, and buying behaviour depends on awareness of the options available to them in the market.",
    "pricing": "Pricing context: average prices, discounts and incentives shape affordability and the value position of products; buyers compare "
               "the price of competing offers and lease or subscription costs, and promotions change the effective price paid in the market. "
               "Price pressure and margin expectations are discussed by sellers and analysts throughout the period.",
    "regulation": "Policy context: regulation, government rules, standards and tax incentives influence the market; the regulator and lawmakers "
                  "discuss compliance requirements, mandatory reporting, subsidies and their timing, and companies prepare for rules that apply "
                  "from the coming years. Legislation and policy changes are a recurring theme for companies in this market.",
    "competitors": "Competitive context: competing brands and companies launch new products, defend market share and respond to rivals' moves; "
                   "the market leader faces challengers entering with lower-priced lines, partnerships and acquisitions, and companies gained "
                   "or lost listings and customers during the period as competition intensified.",
}
_TOPIC_OF_DOC = {
    "automotive": {"acea-h1-2026.md": ("market", "competitors"), "fleet-survey-2026.md": ("consumers",), "price-tracker-2026.md": ("pricing",),
                   "policy-brief-2026.md": ("regulation",), "competitor-news-2026.md": ("competitors",)},
    "cosmetics": {"beauty-panel-2025.md": ("market", "competitors"), "consumer-poll-2026.md": ("consumers",), "shelf-prices-2026.md": ("pricing",),
                  "trade-news-2026.md": ("competitors",)},
    "b2b_energy_software": {"market-study-2025.md": ("market", "competitors"), "buyer-interviews-2026.md": ("consumers",),
                            "pricing-benchmark-2026.md": ("pricing",), "regulation-note-2025.md": ("regulation",), "vendor-news-2026.md": ("competitors",)},
}
for _k, _sc in SCENARIOS.items():
    for _name, _topics in _TOPIC_OF_DOC[_k].items():
        pub, region, text = _sc["docs"][_name]
        extra = "\n\n".join(f"## Context {i + 1}\n{_CONTEXT[t]}" for t in _topics for i in range(3))
        _sc["docs"][_name] = (pub, region, text.rstrip() + "\n\n" + extra + "\n")
