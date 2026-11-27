"""每日盤後抓資料，輸出 data/data.json 給網頁讀取。

資料來源：
- FinMind（https://finmindtrade.com）：股價、三大法人、月營收、除權息
- 臺灣證券交易所基本市況報導網站：ETF 預估淨值與折溢價、發行單位數

只用 Python 標準函式庫，不需要另外安裝套件。
環境變數 FINMIND_TOKEN（選填）：FinMind 會員 token，可提高每小時呼叫上限。
"""
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINMIND = "https://api.finmindtrade.com/api/v4/data"
ETF_NAV = "https://mis.twse.com.tw/stock/data/all_etf.txt"
UA = {"User-Agent": "Mozilla/5.0 (stock-weather-station)"}
TOKEN = os.environ.get("FINMIND_TOKEN", "").strip()
TODAY = dt.date.today()


def path(*p):
    return os.path.join(ROOT, *p)


def read_json(p, default):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def http_json(url, headers=None):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8-sig"))


def finmind(dataset, data_id=None, days=30):
    """呼叫 FinMind；失敗回傳 None（和「成功但沒資料」的 [] 分開）。"""
    q = {"dataset": dataset}
    if days is not None:
        q["start_date"] = (TODAY - dt.timedelta(days=days)).isoformat()
    if data_id:
        q["data_id"] = data_id
    headers = {"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}
    url = FINMIND + "?" + urllib.parse.urlencode(q)
    for attempt in range(2):
        try:
            j = http_json(url, headers)
            time.sleep(0.4)
            if j.get("status") == 200:
                return j.get("data", [])
            print(f"  ! {dataset} {data_id}: {j.get('msg')}", file=sys.stderr)
        except Exception as e:  # noqa: BLE001
            print(f"  ! {dataset} {data_id}: {e}", file=sys.stderr)
        time.sleep(3)
    return None


GROUP = {
    "Foreign_Investor": "f", "Foreign_Dealer_Self": "f",
    "Investment_Trust": "t",
    "Dealer_self": "d", "Dealer_Hedging": "d",
}


def net_by_group(rows, scale):
    """把三大法人明細依日期加總成 外資 f／投信 t／自營商 d 的淨買賣。"""
    by = {}
    for r in rows or []:
        g = GROUP.get(r.get("name"))
        if not g:
            continue
        day = by.setdefault(r["date"], {"f": 0.0, "t": 0.0, "d": 0.0})
        day[g] += (float(r.get("buy") or 0) - float(r.get("sell") or 0)) / scale
    dates = sorted(by)
    return dates, {k: [by[d][k] for d in dates] for k in "ftd"}


def prices(sid):
    rows = finmind("TaiwanStockPrice", sid, days=260)
    if not rows:
        return None
    rows = [r for r in rows if float(r.get("close") or 0) > 0]
    rows.sort(key=lambda r: r["date"])
    rows = rows[-120:]
    money = [float(r.get("Trading_money") or 0) for r in rows[-20:]]
    return {
        "dates": [r["date"] for r in rows],
        "close": [round(float(r["close"]), 2) for r in rows],
        "tv": round(sum(money) / len(money) / 1e8, 1) if money else None,
    }


def institutional(sid):
    rows = finmind("TaiwanStockInstitutionalInvestorsBuySell", sid, days=45)
    if rows is None:
        return None
    _, g = net_by_group(rows, 1000)  # 股 → 張
    return {k: [round(v) for v in g[k][-20:]] for k in "ftd"}


def revenue_yoy(sid):
    rows = finmind("TaiwanStockMonthRevenue", sid, days=500)
    if not rows:
        return None
    rev = {(int(r["revenue_year"]), int(r["revenue_month"])): float(r["revenue"]) for r in rows}
    y, m = max(rev)
    base = rev.get((y - 1, m))
    if not base:
        return None
    return round((rev[(y, m)] / base - 1) * 100, 1)


def dividend_yield(sid, last_close):
    rows = finmind("TaiwanStockDividendResult", sid, days=365)
    if rows is None or not last_close:
        return None
    cash = sum(float(r.get("stock_and_cache_dividend") or 0) for r in rows)
    return round(cash / last_close * 100, 2)


def market_totals():
    rows = finmind("TaiwanStockTotalInstitutionalInvestors", days=30)
    if not rows:
        return None
    dates, g = net_by_group(rows, 1e8)  # 元 → 億元
    return {"dates": dates[-10:], **{k: [round(v, 1) for v in g[k][-10:]] for k in "ftd"}}


def etf_nav():
    """回傳 {代號: {"prem": 折溢價%, "units": 發行單位, "diff": 與前日差異}}。"""
    out = {}
    try:
        j = http_json(ETF_NAV, {"Referer": "https://mis.twse.com.tw/"})
    except Exception as e:  # noqa: BLE001
        print(f"  ! ETF 淨值: {e}", file=sys.stderr)
        return out

    def num(v):
        try:
            return float(str(v).replace(",", ""))
        except ValueError:
            return None

    def walk(o):
        if isinstance(o, dict):
            if "a" in o and "g" in o:
                out[str(o["a"]).strip()] = {"prem": num(o.get("g")), "units": num(o.get("c")), "diff": num(o.get("d"))}
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(j)
    return out


def guess_etf_type(sid, name):
    """依代號結尾和名稱推測 ETF 類型；推錯可在 config/universe.json 手動指定。"""
    if sid.endswith("L"):
        return "槓桿型"
    if sid.endswith("R"):
        return "反向型"
    if sid.endswith("B") or "債" in name:
        return "債券型"
    if sid.endswith("U"):
        return "商品型"
    if sid.endswith("A"):
        return "主動收益" if re.search("收益|高息|股息", name) else "主動式"
    if re.search("美|FANG|日本|日經|中國|滬深|香港|恒生|全球|那斯達克|NASDAQ|S&P|標普|歐洲|印度|越南|韓國", name):
        return "海外型"
    if re.search("高息|高股息|股息|優息|收益", name):
        return "高股息"
    if re.search("台灣50|台50|臺灣50|TOP50|加權|市值|大型|中型100", name):
        return "市值型"
    return "主題型"


def directory(uni):
    """全市場上市櫃股票與 ETF 名錄，給網頁搜尋用。失敗回傳 None。"""
    rows = finmind("TaiwanStockInfo", days=None)
    if not rows:
        return None
    out = {}
    for r in rows:
        sid, name = str(r.get("stock_id", "")).strip(), str(r.get("stock_name", "")).strip()
        cat = str(r.get("industry_category", "")).strip()
        if sid in out or not sid or not name or r.get("type") not in ("twse", "tpex"):
            continue
        if "ETF" in cat or re.fullmatch(r"00\d{2,4}[A-Z]?", sid):
            out[sid] = {"id": sid, "name": name, "k": "e", "t": guess_etf_type(sid, name)}
        elif re.fullmatch(r"\d{4}", sid) and cat not in ("Index", "大盤", "所有證券"):
            out[sid] = {"id": sid, "name": name, "k": "s", "t": cat.replace("業", "") if cat.endswith("業") else cat}
    for kind, k in (("etf", "e"), ("stock", "s")):
        for m in uni.get(kind, []):
            out[m["id"]] = {"id": m["id"], "name": m["name"], "k": k, "t": m.get("type") or m.get("ind", "")}
    return sorted(out.values(), key=lambda x: x["id"])


def tracked(uni, watch, dirmap):
    """要抓資料的清單＝universe.json 全部＋watchlist.json 裡的標的。"""
    seen, out = set(), []
    for kind in ("etf", "stock"):
        for m in uni.get(kind, []):
            if m["id"] not in seen:
                seen.add(m["id"])
                out.append((kind, m))
    for sid in watch.get("etf", []) + watch.get("stock", []):
        sid = str(sid)
        if sid in seen:
            continue
        d = dirmap.get(sid)
        if not d:
            print(f"  ! 自選清單的 {sid} 不在上市櫃名錄裡，略過", file=sys.stderr)
            continue
        seen.add(sid)
        if d["k"] == "e":
            out.append(("etf", {"id": sid, "name": d["name"], "type": d["t"]}))
        else:
            out.append(("stock", {"id": sid, "name": d["name"], "ind": d["t"] or "其他"}))
    return out


def main():
    uni = read_json(path("config", "universe.json"), {"etf": [], "stock": []})
    watch = read_json(path("config", "watchlist.json"), {"etf": [], "stock": [], "pin": []})
    hist = read_json(path("data", "history.json"), {"etf": {}})
    old = read_json(path("data", "data.json"), None)

    dirlist = directory(uni)
    if dirlist is None:
        dirlist = read_json(path("data", "directory.json"), [])
        print("  ! 名錄抓取失敗，沿用舊名錄", file=sys.stderr)
    dirmap = {d["id"]: d for d in dirlist}

    nav = etf_nav()
    stamp = TODAY.isoformat()
    items, ok = [], 0
    targets = tracked(uni, watch, dirmap)
    for kind, meta in targets:
        sid = meta["id"]
        print(f"- {sid} {meta['name']}")
        p = prices(sid)
        if not p:
            continue
        ok += 1
        it = {**meta, "kind": kind, "close": p["close"], "last_date": p["dates"][-1], "tv": p["tv"]}
        inst = institutional(sid)
        if inst:
            it.update(inst)
        it["yld"] = dividend_yield(sid, p["close"][-1])
        if kind == "stock":
            it["yoy"] = revenue_yoy(sid)
        else:
            n = nav.get(sid, {})
            h = hist["etf"].setdefault(sid, [])
            if n:
                h[:] = [x for x in h if x[0] != stamp] + [[stamp, n.get("prem"), n.get("diff")]]
                del h[:-30]
            prem = [x[1] for x in h if x[1] is not None]
            diffs = [x[2] for x in h[-5:] if x[2] is not None]
            it["prem"] = prem[-1] if prem and h and h[-1][0] == stamp else None
            it["dp"] = round(prem[-1] - prem[-2], 2) if len(prem) >= 2 and it["prem"] is not None else 0
            it["u5"] = round(sum(diffs) / 1000) if diffs else None  # 受益權單位 → 張
        items.append(it)

    total = len(targets)
    if ok < max(1, total // 2):
        print(f"只成功抓到 {ok}/{total} 檔股價，保留舊資料不覆蓋。", file=sys.stderr)
        sys.exit(1)

    data = {
        "updated": max(i["last_date"] for i in items),
        "source": "FinMind、臺灣證券交易所",
        "default": watch,
        "market": market_totals() or (old or {}).get("market"),
        "items": items,
    }
    os.makedirs(path("data"), exist_ok=True)
    with open(path("data", "data.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    with open(path("data", "directory.json"), "w", encoding="utf-8") as f:
        json.dump(dirlist, f, ensure_ascii=False, separators=(",", ":"))
    with open(path("data", "history.json"), "w", encoding="utf-8") as f:
        json.dump(hist, f, ensure_ascii=False, indent=0)
    print(f"完成：{ok}/{total} 檔，資料日期 {data['updated']}")


if __name__ == "__main__":
    main()
