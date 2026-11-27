# 我的投資天氣站

給股市新手看的 ETF／股票儀表板。每檔標的用天氣（晴、多雲、小雨、雷雨）表示狀態，專有名詞都有白話解釋。

- 公開網址：https://ronniehuang-bd.github.io/stock-weather-station/
- 每個交易日台灣時間 18:30 自動抓資料、更新網頁
- 燈號由固定規則計算，是觀察工具，不是投資建議

## 第一次設定（只要做一次）

1. **開啟 GitHub Pages**
   Settings → Pages → Build and deployment → Source 選 **GitHub Actions**。
2. **（選填）加入 FinMind token**，提高每小時可抓的資料量
   - 到 https://finmindtrade.com 註冊並驗證信箱，在會員頁複製 API token
   - Settings → Secrets and variables → Actions → New repository secret
   - Name 填 `FINMIND_TOKEN`，Secret 貼上 token
3. **手動跑第一次**
   Actions → 左側「每日更新資料並發布」→ Run workflow。約 3–5 分鐘後打開公開網址。

## 日常操作

| 想做的事 | 怎麼做 |
|---|---|
| 加入新的 ETF 或股票 | 網頁「自選管理」搜尋全市場 → 加入 → 複製設定 → 貼到 `config/watchlist.json` 存檔。下次更新（交易日 18:30）後就有資料；想立刻看到就手動 Run workflow |
| 改預設自選清單、同步到其他裝置 | 同上：複製設定 → 貼到 `config/watchlist.json` |
| 修正 ETF 類型、讓某檔一直出現在探索頁 | 在 `config/universe.json` 加一行（ETF 填 type，股票填 ind） |
| 立刻更新資料 | Actions → 每日更新資料並發布 → Run workflow |
| 看更新有沒有成功 | Actions 頁面，綠色勾勾＝成功，紅色叉叉＝失敗（點進去看原因） |

程式會追蹤 `universe.json` 加上 `watchlist.json` 裡的所有標的。

ETF 類型可填：`市值型`、`高股息`、`主動式`、`主動收益`、`槓桿型`、`反向型`、`債券型`、`商品型`、`海外型`、`主題型`。沒填的 ETF 會依代號和名稱自動判斷（代號結尾 A＝主動式、L＝槓桿型、R＝反向型、B＝債券型、U＝商品型），判斷錯了就到 `universe.json` 指定。

## 資料來源

| 資料 | 來源 |
|---|---|
| 全市場名錄（搜尋用） | FinMind `TaiwanStockInfo` |
| 股價、成交值 | FinMind `TaiwanStockPrice` |
| 三大法人（個股、大盤） | FinMind `TaiwanStockInstitutionalInvestorsBuySell`、`TaiwanStockTotalInstitutionalInvestors` |
| 月營收 | FinMind `TaiwanStockMonthRevenue` |
| 配息（殖利率） | FinMind `TaiwanStockDividendResult`，以近一年配息推算 |
| ETF 折溢價、發行單位 | 臺灣證券交易所基本市況報導網站（收盤後的預估值） |

ETF 折溢價和資金流向從開始執行那天起累積，前幾天資料會比較少。

## 輿情（KEYPO）

- 由 Claude 的排程任務執行：每個交易日早上先詢問要不要更新，回覆「更新」才會查詢，用來控制使用額度。
- 查詢自選清單（`config/watchlist.json`）裡每一檔近 7 天的聲量與正負面，寫入 `data/buzz.json`。
- 關鍵字規則在 `config/keywords.json`：ETF 預設用「代號|名稱」，股票預設只用「名稱」；要調整某一檔就加在 `override`。
- 「話題升溫」：最新一天的聲量超過前 6 天平均 2 倍。
- 股票的「網路風向」分數：正負比（正面 ÷ 負面）≥ 1.3 為 +1，≤ 0.7 為 −1。

## 檔案說明

```
index.html                     網頁本體
config/universe.json           固定追蹤的 ETF 與股票（探索頁的範圍），可指定 ETF 類型
config/watchlist.json          預設自選清單（裡面的標的也會自動追蹤）
scripts/fetch_data.py          抓資料程式（只用 Python 標準函式庫）
data/data.json                 每天產生的資料，網頁讀這個檔
data/directory.json            全市場上市櫃股票與 ETF 名錄
data/history.json              ETF 折溢價與發行單位的歷史紀錄
data/buzz.json                 輿情資料（KEYPO）
config/keywords.json           輿情查詢關鍵字
scripts/build_buzz.py          把 KEYPO 查詢結果整理成 buzz.json
.github/workflows/update.yml   排程：抓資料 → 存檔 → 發布網頁
```

## 天氣規則

**ETF**（看價格合不合理，不預測漲跌）
- 雷雨：槓桿型、反向型商品，固定標高風險
- 小雨：溢價超過 1%
- 多雲：價格在近半年區間的前 15%
- 晴：以上都不符合

**股票**（四個面向各給 +1／0／−1）
- 走勢：收盤價在 20 日均線上方 +1，下方 −1
- 大戶動向：外資＋投信近 5 日淨買賣，明顯買超 +1、明顯賣超 −1
- 公司賺錢：月營收年增率 > 10% 為 +1，< 0% 為 −1
- 網路風向：近 7 天正負比 ≥ 1.3 為 +1，≤ 0.7 為 −1
- 加總 ≥ 2 為晴（偏多），≤ −2 為小雨（偏空），其餘多雲（中性）
