"""把 KEYPO 查詢結果整理成 data/buzz.json，給網頁的輿情區使用。

用法：python scripts/build_buzz.py <原始結果.json>

原始結果格式（每檔一筆，直接放 KEYPO 工具回傳的 results 物件）：
{
  "2330": {
    "kw": "台積電|TSMC",
    "volume": {"date": [...], "series": [{"key": "volume", "g": [...]}]},
    "sentiment": {"series": [{"key": "positive", "t": 0}, {"key": "neutral", "t": 0}, {"key": "negative", "t": 0}]}
  }
}
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def series(obj, key):
    for s in (obj or {}).get("series", []):
        if s.get("key") == key:
            return s
    return {}


def main(src):
    with open(src, encoding="utf-8") as f:
        raw = json.load(f)
    items, dates = {}, []
    for sid, r in raw.items():
        vol = r.get("volume") or {}
        g = [int(x) for x in series(vol, "volume").get("g", [])]
        if not g:
            print(f"  ! {sid} 沒有聲量資料，略過", file=sys.stderr)
            continue
        dates = vol.get("date") or dates
        sen = r.get("sentiment") or {}
        pos, neu, neg = (int(series(sen, k).get("t", 0)) for k in ("positive", "neutral", "negative"))
        items[str(sid)] = {"kw": r.get("kw", ""), "v": g[-7:], "pos": pos, "neu": neu, "neg": neg}
    if not items:
        print("沒有任何輿情資料，不寫檔。", file=sys.stderr)
        sys.exit(1)
    out = {
        "updated": dates[-1] if dates else "",
        "range": [dates[-7] if len(dates) >= 7 else (dates[0] if dates else ""), dates[-1] if dates else ""],
        "source": "KEYPO（新聞、社群、論壇）",
        "items": items,
    }
    with open(os.path.join(ROOT, "data", "buzz.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(f"完成：{len(items)} 檔，資料期間 {out['range'][0]}～{out['range'][1]}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
