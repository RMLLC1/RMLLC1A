# Paper portfolio (SIMULATED — not real money)

**Updated:** 2026-12-15T16:01:14Z  
**Base currency:** USD  
**Starting cash:** 200,000.00  
**Cash:** 0.00  
**Dividend cash (SATA collected):** 698.4444  
**Dividends earned total (running):** 1,097.6448  
**Mode:** PAPER only — **auto-execute** open buy/sell orders on each poll  
**Price feed:** Yahoo Finance v8 1m chart (near-live poll; premarket + regular; may lag)  
**Notify:** Gmail + Telegram on buy/sell fills (with balances) — never on mark/price updates  

### Standing fill rule (Rodney)

- **Buys:** best (lowest) available valid quote.
- **Sells:** best (highest) available valid quote.
- **Trading exits:** default hard **−2%** / arm **+1%** / trail **0.5%** market / scale **⅓@+2%** + **⅓@+5%**. **UXRP:** hard **−3%** / arm **+2%** / trail **0.5%**. **GDXU:** hard **−4.5%** / arm **+3%** / trail **0.5%** / scale **⅓@+3%** + **⅓@+7%**.
- **Income SATA (~dividends sleeve):** no stops / no scale-outs / no sells unless Rodney overrides.
- Open paper orders auto-fill when conditions hit (no manual confirm).
- **Profits → SATA:** realized **trading** profit buys **SATA** at best; **dividend_cash** reinvests daily into SATA (any balance ≥ $1; fractional OK).
- **Hold for daily dividends — do not sell** income SATA unless Rodney overrides.

**Marks:**
- BTC-USD: **$44803.3008** (yahoo_v8_chart_1m)
- GDXU: **$52.8000** (yahoo_v8_chart_1m)
- MRVL: **$151.3850** (yahoo_v8_chart_1m)
- NVDA: **$120.7650** (yahoo_v8_chart_1m)
- SATA: **$68.2500** (yahoo_v8_chart_1m)
- SOL-USD: **$55.1300** (yahoo_v8_chart_1m)
- UXRP: **$3.7700** (yahoo_v8_chart_1m)
- XRP-USD: **$0.7413** (yahoo_v8_chart_1m)

## Positions

| Symbol | Side | Qty | Avg cost | Cost basis | Mark | UPL |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| SATA | LONG | 1824.3572 | 82.8442 | 151,137.49 | 68.2500 | -26,625.11 |

## Open orders (PAPER)

| ID | Symbol | Type | Status | Params |
| --- | --- | --- | --- | --- |
| PB-SATA-3 | SATA | BUY_BEST | **UNWOUND** | Buy $8664.03 SATA (trading profit + any dividend cash). HOLD for daily dividends — do not sell. UNWOUND 2026-11-04T10:30:59Z per Rodney (paper rewind profit→SATA after HS). UNWOUND 2026-11-04T10:31:45Z paper rewind (do not re-fire). |
| PB-SATA-4 | SATA | BUY_BEST | **UNWOUND** | Buy $8621.96 SATA (trading profit + any dividend cash). HOLD for daily dividends — do not sell. UNWOUND 2026-11-04T10:31:45Z paper rewind (do not re-fire). |
| PB-SATA-10 | SATA | BUY_BEST | **UNWOUND** | Reinvest $24.76 SATA dividend cash (daily). HOLD for daily dividends — do not sell. UNWOUND 2026-11-10T00:06:10Z — reverse duplicate/early dividend reinvest (Nov9 already credited; UTC/NY date bug). |
| PB-SATA-11 | SATA | BUY_BEST | **UNWOUND** | Reinvest $24.77 SATA dividend cash (daily). HOLD for daily dividends — do not sell. UNWOUND 2026-11-10T00:06:10Z — reverse duplicate/early dividend reinvest (Nov9 already credited; UTC/NY date bug). |

## Trade log (buys/sells)

- 2026-11-23T16:36:15Z **SELL** SATA qty=522.6383557701675 @ $90.4000015258789 → cash $97246.51
- 2026-11-23T16:36:23Z **BUY** GDXU qty=1993.9821424487884 @ $48.77000045776367 → cash $0.0
- 2026-11-27T17:00:56Z **SELL_MARKET** GDXU qty=1993.9821424487884 @ $57.72999954223633 → cash $115112.59
- 2026-11-27T17:00:56Z **BUY** SATA qty=707.8224971417761 @ $91.98999786376953 → cash $50000.0
- 2026-11-27T19:45:24Z **BUY** SATA qty=543.1830526887561 @ $92.05 → cash $0.0
- 2026-11-30T09:00:39Z **SELL** SATA qty=532.7082889409759 @ $93.86 → cash $50000.0
- 2026-11-30T09:00:39Z **BUY** GDXU qty=832.23478341922 @ $60.0792 → cash $0.0
- 2026-12-01T11:50:12Z **SELL_MARKET** GDXU qty=832.23478341922 @ $62.16 → cash $51731.71
- 2026-12-01T11:50:12Z **BUY** SATA qty=19.185796587635718 @ $90.26 → cash $50000.0
- 2026-12-04T11:55:24Z **BUY** SATA qty=598.8023952095808 @ $83.5 → cash $0.0
- 2026-12-15T16:00:58Z **SELL** BTC-USD qty=0.7419339418338163 @ $44897.39 → cash $None
- 2026-12-15T16:01:14Z **BUY** SATA qty=488.0717948717949 @ $68.25 → cash $0.0

## Recent events

- 2026-12-07T09:03:02Z SATA DIVIDEND paper $68.9523 (1336.2855 × $0.0516) → dividend_cash (earned_total $683.9310)
- 2026-12-08T09:00:12Z SATA DIVIDEND paper $68.9523 (1336.2855 × $0.0516) → dividend_cash (earned_total $752.8833)
- 2026-12-09T16:00:36Z SATA DIVIDEND paper $68.9523 (1336.2855 × $0.0516) → dividend_cash (earned_total $821.8356)
- 2026-12-10T16:00:19Z SATA DIVIDEND paper $68.9523 (1336.2855 × $0.0516) → dividend_cash (earned_total $890.7879)
- 2026-12-11T16:00:16Z SATA DIVIDEND paper $68.9523 (1336.2855 × $0.0516) → dividend_cash (earned_total $959.7402)
- 2026-12-14T16:00:26Z SATA DIVIDEND paper $68.9523 (1336.2855 × $0.0516) → dividend_cash (earned_total $1028.6925)
- 2026-12-15T16:00:31Z SATA DIVIDEND paper $68.9523 (1336.2855 × $0.0516) → dividend_cash (earned_total $1097.6448)
- {'time': '2026-12-15T16:00:58Z', 'kind': 'BTC_SLEEVE_LIQUIDATE_TO_MAIN', 'btc_qty_sold': 0.7419339418338163, 'btc_fill': 44897.39, 'proceeds': 33310.8975, 'realized_pnl': -16689.1025, 'detail': 'Rodney: sell all BTC at best; transfer sleeve cash to MAIN for SATA buy at best'}
- 2026-12-15T16:01:04Z TEXT queued BB-SATA-4 BUY_BEST SATA $33310.9
- 2026-12-15T16:01:07Z SATA mark=68.2500 {'id': 'BB-SATA-4', 'symbol': 'SATA', 'event': 'BUY_BLOCKED_CASH'}
- 2026-12-15T16:01:07Z SATA mark=68.2500 {'id': 'BB-SATA-4', 'symbol': 'SATA', 'event': 'BUY_BLOCKED_CASH'}
- 2026-12-15T16:01:14Z SATA mark=68.2500 {'id': 'BB-SATA-4', 'symbol': 'SATA', 'event': 'FILLED_BUY', 'side': 'BUY', 'qty': 488.0717948717949, 'price': 68.25, 'cost': 33310.9}

## Rules

- Simulated only. Not advice.
- Poll ≈ every **5 minutes** during **NYSE extended hours only** (Mon–Fri 4:00 AM–8:00 PM ET).
- **Do not email** on price/mark updates — email only when a buy or sell fills.
