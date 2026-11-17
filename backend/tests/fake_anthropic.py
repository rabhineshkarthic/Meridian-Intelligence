"""Offline stand-in for api.anthropic.com used by the friends-mode integration tests (no external traffic).

It answers the token-counting endpoint and streams a simulated structured analysis that quotes the passages Meridian
sent, so citation checking runs on real data. It counts every request, can delay responses (to keep requests in
flight for concurrency tests) and can fail on purpose (400 = not billed, 500 = maybe billed).
"""
import json
import re
import threading
import time
import html
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PASSAGE = re.compile(r'<passage id="(D\d+-\d+)" location="[^"]*">(.*?)</passage>', re.S)
CAP = re.compile(r"\b([A-Z][a-z]{3,}(?: [A-Z][a-z]{3,})?)\b")
STOP = {"French", "France", "Belgium", "Retail", "Average", "Among", "Taste", "Private", "Management", "Prepared", "Fictional",
        "Performance", "Competition", "Call", "Panel", "Consumer", "Market", "Review", "Results", "Analyst", "Notes", "Plant", "Sales"}

def sentences(t):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", t) if len(s.strip()) > 40]

def q(s, n=24):
    return " ".join(s.split()[:n])

def build(xml, question):
    ps = [(pid, html.unescape(t)) for pid, t in PASSAGE.findall(xml)]
    sents = [(pid, pid.split("-")[0], s) for pid, t in ps for s in sentences(t)]
    docs = sorted({d for _, d, _ in sents})
    names = Counter()
    for _, d, s in {(p, d, s) for p, d, s in sents}:
        for m in CAP.findall(s):
            if m.split()[0] not in STOP:
                names[m] += 1
    companies = [n for n, c in names.most_common(6) if c >= 2 and not any(n != o and n in o for o, _ in names.most_common(6))][:3]
    num = [x for x in sents if re.search(r"\d", x[2])]
    picked, used = [], set()
    while len(picked) < 6 and len(used) < len(num):
        for d in docs:
            for x in num:
                if x[1] == d and x not in used:
                    used.add(x); picked.append(x); break
            if len(picked) >= 6: break
        else:
            continue
    recs = []
    R = lambda **kw: {"key": "", "detail": "", "extra": "", "tags": [], "links": [], "cites": [], **kw}
    for i, (pid, d, s) in enumerate(picked, 1):
        comp = [c for c in companies if c in s]
        cites = [f"{pid} | supports | {q(s)}"]
        other = next((x for x in sents if x[1] != d and comp and any(c in x[2] for c in comp)), None)
        if other: cites.append(f"{other[0]} | supports | {q(other[2])}")
        cat = "Pricing" if re.search(r"price|euro|cost", s, re.I) else "Consumer" if re.search(r"buy|consumer|awareness|adults", s, re.I) else "Market"
        recs.append(R(kind="finding", key=f"F{i}", title=q(s, 9).rstrip(",.") , text=s, detail="Simulated interpretation for offline testing.",
                      tags=[f"category={cat}", "impact=High" if i <= 3 else "impact=Medium"], links=comp, cites=cites))
    keys = [r["key"] for r in recs]
    trend_src = [x for x in sents if re.search(r"\bgrew\b|\bup from\b|\bfell\b", x[2])][:2]
    for i, (pid, d, s) in enumerate(trend_src, 1):
        recs.append(R(kind="trend", key=f"T{i}", title=q(s, 7), text=s, tags=["direction=Accelerating" if "fell" not in s else "direction=Fading", "horizon=Not stated"],
                      links=keys[:1], cites=[f"{pid} | supports | {q(s)}"]))
    # Connections: same company mentioned in two documents.
    k = 0
    for c in companies:
        a = next((x for x in sents if c in x[2]), None)
        b = next((x for x in sents if c in x[2] and a and x[1] != a[1]), None)
        if a and b:
            k += 1
            recs.append(R(kind="connection", key=f"K{k}", title=f"{c} appears across sources", text=f"Both documents discuss {c}.",
                          tags=["type=complements", "strength=Medium"], cites=[f"{a[0]} | {q(a[2])}", f"{b[0]} | {q(b[2])}"]))
    # Contradiction: two documents giving a share figure for the same company -> comparability unclear.
    for c in companies:
        shares = [x for x in sents if c in x[2] and re.search(r"\d+%", x[2]) and re.search(r"share|sales by value", x[2])]
        pair = next(((a, b) for a in shares for b in shares if a[1] != b[1]), None)
        if pair:
            a, b = pair
            recs.append(R(kind="contradiction", key="X1", title=f"{c} market share differs between sources", text=a[2], detail=b[2],
                          extra="One figure comes from retail panel data, the other from the company's own shipment data; the bases may differ, so comparability cannot be confirmed.",
                          tags=["comparable=unclear", "severity=Medium", "assessment=Check whether both figures measure the same channel and period."],
                          cites=[f"{a[0]} | {q(a[2])}", f"{b[0]} | {q(b[2])}"]))
            break
    # Scope trap: a France figure vs a Belgium figure -> established different scope (must be excluded).
    fr = next((x for x in sents if "adults" in x[2] and "%" in x[2]), None)
    be = next((x for x in sents if "Belgium" in x[2]), None)
    if fr and be:
        recs.append(R(kind="contradiction", key="X2", title="Monthly purchase rates differ", text=fr[2], detail=be[2],
                      extra="Claim A covers France; claim B covers Belgium. Different countries.", tags=["comparable=no", "severity=Low", "assessment=Different markets."],
                      cites=[f"{fr[0]} | {q(fr[2])}", f"{be[0]} | {q(be[2])}"]))
    for c in companies:
        s = next(x for x in sents if c in x[2])
        recs.append(R(kind="competitor", key=c, title=c, text=s[2], tags=["segment=Not stated", "hq=Not stated"], cites=[f"{s[0]} | supports | {q(s[2])}"]))
        recs.append(R(kind="comparison", key="Market position", title=c, text=s[2], tags=["position=advantage" if c == companies[0] else "position=gap", f"label={'Leader' if c == companies[0] else 'Challenger'}"],
                      cites=[f"{s[0]} | supports | {q(s[2])}"]))
    recs.append(R(kind="implication", key="I1", title="Monitor the leading competitors", text="Simulated implication for offline testing.", tags=["area=Strategy", "horizon=Near term"], links=keys[:2]))
    recs.append(R(kind="implication", key="I2", title="Validate figures with independent data", text="Simulated implication.", tags=["area=Risk", "horizon=Mid term"], links=keys[2:4]))
    recs.append(R(kind="open_question", key="Q1", title="Which share figure reflects the whole market?", text="Sources use different bases.", detail="Independent retail panel data", tags=["priority=High"]))
    recs.append(R(kind="open_question", key="Q2", title="How durable is the growth?", text="Single-year figures only.", detail="Multi-year series", tags=["priority=Medium"]))
    return {"takeaway": f"Simulated synthesis of {len(docs)} uploaded documents for offline testing.",
            "executive_summary": "SIMULATED (offline test server, not a model). " + " ".join(s for _, _, s in picked[:3]),
            "recommendations": ["Verify each finding against the quoted passage.", "Reconcile the differing market-share figures."],
            "landscape_insights": [f"{companies[0]} is described as the leader in the uploaded sources."] if companies else [],
            "dimensions": ["Market position"] if len(companies) >= 2 else [], "records": recs}


def workflow_build(system, xml, task):
    """Modular-workflow tasks (staging only): an answer in the shape each task's contract asks for, quoting the passages sent."""
    ps = [(pid, html.unescape(t)) for pid, t in PASSAGE.findall(xml)]
    sents = [(pid, pid.split("-")[0], s) for pid, t in ps for s in sentences(t)]
    R = lambda **kw: {"key": "", "title": "", "text": "", "detail": "", "extra": "", "tags": [], "links": [], "cites": [], **kw}  # noqa: E731
    plain = html.unescape(xml)
    fids = re.findall(r"- (F\d+) \[([^;\]]+);", plain)
    cells = re.findall(r"- (M\d+\.\d+):", plain)
    names = [c.strip() for c in (re.search(r"Companies: (.*?)\.\n", task) or re.search(r"Companies: (.*?)\.", task) or re.match("()", "")).group(1).split(";") if c.strip()]
    if "## Your task: findings for one analytical focus" in system:
        recs = [R(kind="finding", key=f"F{i}", title=q(s, 9).rstrip(",."), text=s, detail="Simulated interpretation for offline testing.",
                  tags=["impact=High" if i == 1 else "impact=Medium", "period=Not stated", "scope=Not stated", "metric=none"], cites=[f"{pid} | supports | {q(s)}"])
                for i, (pid, d, s) in enumerate([x for x in sents if re.search(r"\d", x[2])][:3] or sents[:3], 1)]
        if "at most 2 trends" in task and recs:
            recs.append(R(kind="trend", key="T1", title="Simulated trend", text="A pattern the passages report.", tags=["direction=Emerging", "horizon=Not stated"],
                          links=["F1"], cites=[recs[0]["cites"][0]]))
        return {"status": "ok" if recs else "no_evidence", "evidence_gaps": ["Simulated gap"], "records": recs}
    if "## Your task: companies and metrics" in system:
        counts = Counter(m for _, _, s in sents for m in CAP.findall(s) if m.split()[0] not in STOP)
        comps = [n for n, c in counts.most_common(4) if c >= 1][:3]
        recs = []
        for c in comps:
            hit = next((x for x in sents if c in x[2]), None)
            if hit:
                recs.append(R(kind="competitor", key=c, title=c, text=hit[2], tags=["type=competitor", "segment=Not stated", "hq=Not stated"], cites=[f"{hit[0]} | supports | {q(hit[2])}"]))
        return {"metrics": ["Revenue | EUR million | higher", "Market share | % | higher"], "records": recs}
    if "## Your task: benchmark facts" in system:
        recs, missing = [], []
        for c in names:
            hit = next((x for x in sents if c in x[2] and re.search(r"\d", x[2])), None)
            num = re.findall(r"\d[\d,]*(?:\.\d+)?", hit[2]) if hit else []
            if not hit or not num:
                missing.append(f"{c} | Revenue")
                continue
            recs.append(R(kind="fact", key="Revenue", title=c, text=hit[2], tags=[f"value={num[0].replace(',', '')}", "unit=EUR million", "period=Not stated",
                                                                                  "geography=Global", "basis=as stated", "level=company"], cites=[f"{hit[0]} | supports | {q(hit[2])}"]))
        return {"missing": missing, "records": recs}
    if "## Your task: competitor profiles" in system:
        recs = []
        for c in names:
            hit = next((x for x in sents if c in x[2]), None)
            if hit:
                recs.append(R(kind="profile", key=c, title="Strategy and moves", text=hit[2], cites=[f"{hit[0]} | supports | {q(hit[2])}"]))
        return {"records": recs}
    if "## Your task: competitive landscape insights" in system:
        return {"records": [R(kind="insight", key="N1", title="Simulated comparison", text="One company is ahead on the compared metric.", links=cells[:2])] if len(cells) >= 2 else []}
    if "## Your task: agreements, contradictions" in system:
        a = sents[0] if sents else None
        b = next((x for x in sents if a and x[1] != a[1]), None)
        recs = [R(kind="connection", key="K1", title="Sources complement each other", text="Two documents address the same subject.", tags=["type=complements", "strength=Medium"],
                  cites=[f"{a[0]} | {q(a[2])}", f"{b[0]} | {q(b[2])}"])] if a and b else []
        return {"evidence_gaps": ["Simulated evidence gap"], "records": recs}
    if "## Your task: connections across perspectives" in system:
        by = {}
        for fid, mod in fids:
            by.setdefault(mod, fid)
        ids = list(by.values())
        return {"records": [R(kind="theme", key="S1", title="Simulated cross-perspective connection", text="How two perspectives relate (simulated).",
                              detail="Why it matters (simulated).", tags=["type=reinforcing", "strength=Medium"], links=ids[:2])] if len(ids) >= 2 else []}
    if "## Your task: strategic implications" in system:
        ids = [f for f, _ in fids] or cells
        return {"recommendations": [R(key="R1", title="Act on the strongest verified finding", text="Simulated rationale.", tags=["priority=High", "horizon=Near term"], links=ids[:2]),
                                    R(key="R2", title="Validate the evidence with a second source", text="Simulated rationale.", tags=["priority=Medium", "horizon=Mid term"], links=ids[1:3] or ids[:1])],
                "implications": [R(key="I1", title="Simulated opportunity", text="Simulated meaning.", tags=["type=opportunity", "area=Product strategy", "horizon=Mid term"], links=ids[:2]),
                                 R(key="I2", title="Simulated threat", text="Simulated meaning.", tags=["type=threat", "area=Pricing", "horizon=Near term"], links=ids[1:3] or ids[:1])],
                "open_questions": [R(key="Q1", title="How durable is the evidence?", text="Simulated.", detail="More data.", tags=["priority=High", "type=uncertainty"])]}
    if "## Your task: executive synthesis" in system:
        return {"takeaway": "Simulated takeaway for offline testing.", "executive_summary": "Simulated executive summary for offline testing [F1].", "limitations": "None."}
    return None


class FakeAnthropic:
    def __init__(self):
        self.lock = threading.Lock()
        self.counts = {"count_tokens": 0, "messages": 0}
        self.delay = 0.0
        self.fail_messages: int | None = None  # HTTP status to return for /v1/messages
        self.fail_count: int | None = None
        self.stop_reason = "end_turn"  # e.g. "max_tokens": the response is cut off but usage is reported
        self.seen_keys: set[str] = set()
        self.retry_counts: list[str | None] = []  # the SDK's own retry counter per /v1/messages request
        fake = self

        class H(BaseHTTPRequestHandler):
            def _json(self, status, body):
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                req = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
                fake.seen_keys.add(self.headers.get("x-api-key") or self.headers.get("authorization", "").removeprefix("Bearer "))
                content = req["messages"][0]["content"]
                xml, task = content[0]["text"], content[1]["text"]
                n = (len(req.get("system", "")) + len(xml) + len(task)) // 3 + 1200
                if self.path.startswith("/v1/messages/count_tokens"):
                    with fake.lock:
                        fake.counts["count_tokens"] += 1
                    if fake.fail_count:
                        return self._json(fake.fail_count, {"type": "error", "error": {"type": "api_error", "message": "simulated"}})
                    return self._json(200, {"input_tokens": n})
                with fake.lock:
                    fake.counts["messages"] += 1
                    fake.retry_counts.append(self.headers.get("x-stainless-retry-count"))
                time.sleep(fake.delay)
                if fake.fail_messages:
                    kind = "invalid_request_error" if fake.fail_messages == 400 else "api_error"
                    return self._json(fake.fail_messages, {"type": "error", "error": {"type": kind, "message": "simulated failure"}})
                wf = workflow_build(req.get("system", "") if isinstance(req.get("system"), str) else json.dumps(req.get("system")), xml, task)
                text = json.dumps(wf if wf is not None else build(xml, task))
                ev = lambda t, d: f"event: {t}\ndata: {json.dumps(d)}\n\n".encode()  # noqa: E731
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.end_headers()
                self.wfile.write(ev("message_start", {"type": "message_start", "message": {"id": "msg_sim", "type": "message", "role": "assistant", "model": req.get("model"), "content": [], "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": n, "output_tokens": 1}}}))
                self.wfile.write(ev("content_block_start", {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}))
                for i in range(0, len(text), 500):
                    self.wfile.write(ev("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text[i:i + 500]}}))
                self.wfile.write(ev("content_block_stop", {"type": "content_block_stop", "index": 0}))
                self.wfile.write(ev("message_delta", {"type": "message_delta", "delta": {"stop_reason": fake.stop_reason, "stop_sequence": None}, "usage": {"output_tokens": 4000}}))
                self.wfile.write(ev("message_stop", {"type": "message_stop"}))

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
