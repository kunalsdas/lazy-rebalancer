"""The Lazy Rebalancer — Lambda backend.

Three jobs, one function:
  1. action "search"  — live ticker search (Yahoo Finance public search endpoint, server-side so no
                        CORS or API keys): {"action":"search","q":"vang"} -> real symbols + names.
  2. action "quote"   — live prices: {"action":"quote","symbols":["VTI","BTC-USD"]} -> price+currency.
  3. action "analyze" (default) — the optimal-laziness optimizer (Garleanu-Pedersen partial
                        adjustment under linear + quadratic costs) + Amazon Bedrock plain-English plan.

Pure standard library. Not investment advice: arithmetic on the user's own inputs; prices are
informational quotes fetched at the user's request.
"""
import json
import math
import urllib.request
import urllib.parse

UA = {"User-Agent": "Mozilla/5.0 (compatible; LazyRebalancer/1.0)"}


def _get_json(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read().decode())


def search_symbols(q):
    url = ("https://query2.finance.yahoo.com/v1/finance/search?q="
           + urllib.parse.quote(q) + "&quotesCount=6&newsCount=0")
    data = _get_json(url)
    out = []
    for it in data.get("quotes", [])[:6]:
        if not it.get("symbol"):
            continue
        out.append({"symbol": it.get("symbol"),
                    "name": it.get("shortname") or it.get("longname") or "",
                    "exch": it.get("exchDisp") or it.get("exchange") or "",
                    "type": it.get("quoteType") or ""})
    return out


def get_quotes(symbols):
    out = {}
    for s in symbols[:25]:
        try:
            d = _get_json("https://query1.finance.yahoo.com/v8/finance/chart/"
                          + urllib.parse.quote(s) + "?range=1d&interval=1d")
            meta = d["chart"]["result"][0]["meta"]
            price = meta.get("regularMarketPrice")
            prev = meta.get("chartPreviousClose") or meta.get("previousClose")
            out[s] = {"price": price,
                      "currency": meta.get("currency"),
                      "name": meta.get("shortName") or s,
                      "change_pct": round((price / prev - 1) * 100, 2) if price and prev else None}
        except Exception:
            out[s] = {"price": None, "currency": None, "name": s, "error": "not found"}
    return out


# ---------------- the optimizer (unchanged mathematics) ----------------
def analyze(positions, targets, cost_bps=10.0, drag_pct_per10=1.0, horizon_months=12,
            impact_pct=3.0):
    total = sum(p["value"] for p in positions)
    if total <= 0:
        raise ValueError("total portfolio value must be positive")
    tsum = sum(targets.values())
    if not (50.0 <= tsum <= 200.0):
        raise ValueError("target percents should sum to ~100")
    targets = {k: v / tsum for k, v in targets.items()}
    cur = {p["name"]: p["value"] / total for p in positions}
    names = sorted(set(cur) | set(targets))
    drift = {n: cur.get(n, 0.0) - targets.get(n, 0.0) for n in names}
    drift_l1 = sum(abs(d) for d in drift.values())
    cost_rate = cost_bps / 1e4
    impact_rate = impact_pct / 100.0
    drag_rate_mo = (drag_pct_per10 / 100.0) / 0.10 / 12.0

    def plan_cost(theta, months):
        gap = drift_l1
        tc = dc = 0.0
        for _ in range(months):
            traded = theta * gap * total
            frac = traded / total
            tc += cost_rate * traded + impact_rate * frac * frac * total
            gap *= (1.0 - theta)
            dc += drag_rate_mo * gap * total
        dc += drag_rate_mo * gap * total * 3
        return tc, dc

    n_tc, n_dc = plan_cost(1.0, horizon_months)
    best = None
    for i in range(1, 101):
        th = i / 100.0
        tc, dc = plan_cost(th, horizon_months)
        if best is None or tc + dc < best["total_cost"]:
            best = {"theta": th, "trade_cost": tc, "drag_cost": dc, "total_cost": tc + dc}
    return {
        "drift_pct": round(100 * drift_l1 / 2, 2),
        "naive_cost": round(n_tc + n_dc, 2),
        "lazy_theta": best["theta"],
        "lazy_cost": round(best["total_cost"], 2),
        "savings": round(n_tc + n_dc - best["total_cost"], 2),
        "note": "Educational calculator applying your own targets and assumptions. Not investment advice.",
    }


def bedrock_summary(result, currency="$"):
    try:
        import boto3
        rt = boto3.client("bedrock-runtime")
        prompt = ("In 3 short, friendly sentences, explain this rebalancing plan to a regular "
                  f"investor (currency symbol {currency}). Mention the optimal monthly fraction, the "
                  "money saved vs a full immediate rebalance, and end by reminding them this is math "
                  "on their own targets, not advice. Data: " + json.dumps(result))
        r = rt.converse(modelId="amazon.nova-lite-v1:0",
                        messages=[{"role": "user", "content": [{"text": prompt}]}],
                        inferenceConfig={"maxTokens": 180, "temperature": 0.3})
        return r["output"]["message"]["content"][0]["text"].strip()
    except Exception:
        return None


def handler(event, context):
    try:
        body = event.get("body") or "{}"
        if event.get("isBase64Encoded"):
            import base64
            body = base64.b64decode(body).decode()
        if isinstance(body, str):
            body = json.loads(body)
        action = body.get("action", "analyze")
        if action == "search":
            q = str(body.get("q", ""))[:40]
            if len(q) < 1:
                return _resp(400, {"error": "empty query"})
            return _resp(200, {"results": search_symbols(q)})
        if action == "quote":
            syms = [str(s)[:20] for s in body.get("symbols", [])][:25]
            return _resp(200, {"quotes": get_quotes(syms)})
        positions = [{"name": str(p["name"])[:60], "value": float(p["value"])}
                     for p in body.get("positions", [])][:60]
        targets = {str(k)[:60]: float(v) for k, v in body.get("targets", {}).items()}
        if not positions and not targets:
            return _resp(200, {
                "service": "The Lazy Rebalancer API — you found the engine, not the app",
                "app": "http://lazyrebalancer-web-677424233.s3-website-us-east-1.amazonaws.com",
                "usage": {"search": {"action": "search", "q": "vanguard"},
                          "quote": {"action": "quote", "symbols": ["VTI"]},
                          "analyze": "POST positions + targets (see repo README)"}})
        if len(positions) < 2 or len(targets) < 2:
            return _resp(400, {"error": "need at least 2 positions and 2 targets"})
        res = analyze(positions, targets,
                      cost_bps=float(body.get("cost_bps", 10)),
                      drag_pct_per10=float(body.get("drag_pct_per10", 1.0)),
                      horizon_months=int(body.get("horizon_months", 12)),
                      impact_pct=float(body.get("impact_pct", 3.0)))
        ai = bedrock_summary(res, str(body.get("currency", "$"))[:4])
        if ai:
            res["ai_summary"] = ai
        return _resp(200, res)
    except Exception as e:
        return _resp(400, {"error": f"bad input: {e}"})


def _resp(code, obj):
    return {"statusCode": code,
            "headers": {"Content-Type": "application/json",
                        "Access-Control-Allow-Origin": "*"},
            "body": json.dumps(obj)}


if __name__ == "__main__":
    print("search 'vanguard total':")
    print(json.dumps(search_symbols("vanguard total")[:3], indent=2))
    print("quotes VTI, BTC-USD:")
    print(json.dumps(get_quotes(["VTI", "BTC-USD"]), indent=2))
