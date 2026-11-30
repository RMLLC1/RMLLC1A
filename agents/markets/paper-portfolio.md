# Paper portfolio (SIMULATED — not real money)

**Updated:** 2026-11-30T09:00:39Z  
**Base currency:** USD  
**Starting cash:** 200,000.00  
**Cash:** 0.00  
**Dividend cash (SATA collected):** 64.5519  
**Dividends earned total (running):** 463.7523  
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
- BTC-USD: **$59453.0898** (yahoo_v8_chart_1m)
- GDXU: **$60.0792** (yahoo_v8_chart_1m)
- MRVL: **$145.5400** (yahoo_v8_chart_1m)
- NVDA: **$150.4713** (yahoo_v8_chart_1m)
- SATA: **$93.8600** (yahoo_v8_chart_1m)
- SOL-USD: **$71.4700** (yahoo_v8_chart_1m)
- UXRP: **$6.3500** (yahoo_v8_chart_1m)
- XRP-USD: **$0.9388** (yahoo_v8_chart_1m)

## Positions

| Symbol | Side | Qty | Avg cost | Cost basis | Mark | UPL |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| GDXU | LONG | 832.2348 | 60.0792 | 50,000.00 | 60.0792 | 0.00 |
| SATA | LONG | 718.2973 | 92.0161 | 66,094.88 | 93.8600 | 1,324.50 |

## Open orders (PAPER)

| ID | Symbol | Type | Status | Params |
| --- | --- | --- | --- | --- |
| PB-SATA-3 | SATA | BUY_BEST | **UNWOUND** | Buy $8664.03 SATA (trading profit + any dividend cash). HOLD for daily dividends — do not sell. UNWOUND 2026-11-04T10:30:59Z per Rodney (paper rewind profit→SATA after HS). UNWOUND 2026-11-04T10:31:45Z paper rewind (do not re-fire). |
| PB-SATA-4 | SATA | BUY_BEST | **UNWOUND** | Buy $8621.96 SATA (trading profit + any dividend cash). HOLD for daily dividends — do not sell. UNWOUND 2026-11-04T10:31:45Z paper rewind (do not re-fire). |
| PB-SATA-10 | SATA | BUY_BEST | **UNWOUND** | Reinvest $24.76 SATA dividend cash (daily). HOLD for daily dividends — do not sell. UNWOUND 2026-11-10T00:06:10Z — reverse duplicate/early dividend reinvest (Nov9 already credited; UTC/NY date bug). |
| PB-SATA-11 | SATA | BUY_BEST | **UNWOUND** | Reinvest $24.77 SATA dividend cash (daily). HOLD for daily dividends — do not sell. UNWOUND 2026-11-10T00:06:10Z — reverse duplicate/early dividend reinvest (Nov9 already credited; UTC/NY date bug). |
| TS-GDXU-9 | GDXU | TRAILING_STOP_LIMIT_SELL | **PENDING_ARM** | Arm +3% → $61.8816. Trail 0.5% → market sell on reverse. (group BB-GDXU-5) |

## Trade log (buys/sells)

- 2026-11-17T15:00:26Z **SELL_MARKET** GDXU qty=373.5646411492827 @ $67.25 → cash $25122.22
- 2026-11-17T15:00:26Z **BUY** SATA qty=13.488643749548233 @ $95.0999984741211 → cash $23930.55
- 2026-11-17T15:00:59Z **BUY** SATA qty=251.6356507251896 @ $95.0999984741211 → cash $0.0
- 2026-11-23T14:10:20Z **SELL_MARKET** SOL qty=667.3785534170665 @ $75.47000122070312 → cash $50367.06
- 2026-11-23T14:10:20Z **BUY** SATA qty=5.294893284165829 @ $89.49 → cash $50000.0
- 2026-11-23T16:36:15Z **SELL** SATA qty=522.6383557701675 @ $90.4000015258789 → cash $97246.51
- 2026-11-23T16:36:23Z **BUY** GDXU qty=1993.9821424487884 @ $48.77000045776367 → cash $0.0
- 2026-11-27T17:00:56Z **SELL_MARKET** GDXU qty=1993.9821424487884 @ $57.72999954223633 → cash $115112.59
- 2026-11-27T17:00:56Z **BUY** SATA qty=707.8224971417761 @ $91.98999786376953 → cash $50000.0
- 2026-11-27T19:45:24Z **BUY** SATA qty=543.1830526887561 @ $92.05 → cash $0.0
- 2026-11-30T09:00:39Z **SELL** SATA qty=532.7082889409759 @ $93.86 → cash $50000.0
- 2026-11-30T09:00:39Z **BUY** GDXU qty=832.23478341922 @ $60.0792 → cash $0.0

## Recent events

- 2026-11-27T19:45:24Z SATA mark=92.0500 {'id': 'BB-SATA-2', 'symbol': 'SATA', 'event': 'FILLED_BUY', 'side': 'BUY', 'qty': 543.1830526887561, 'price': 92.05, 'cost': 50000.0}
- 2026-11-30T09:00:39Z conditional CO-20261130-GDXU62 TRIGGERED: GDXU 60.0792 <= 62.0
- 2026-11-30T09:00:39Z TEXT queued SB-SATA-3 SELL_BEST SATA
- 2026-11-30T09:00:39Z conditional CO-20261130-GDXU62 step 1: queued SB-SATA-3
- 2026-11-30T09:00:39Z TEXT queued BB-GDXU-5 BUY_BEST GDXU $50000.0
- 2026-11-30T09:00:39Z conditional CO-20261130-GDXU62 step 2: queued BB-GDXU-5
- 2026-11-30T09:00:39Z SATA DIVIDEND paper $64.5519 (1251.0055 × $0.0516) → dividend_cash (earned_total $463.7523)
- 2026-11-30T09:00:39Z SATA mark=93.8600 {'id': 'SB-SATA-3', 'symbol': 'SATA', 'event': 'FILLED_SELL', 'side': 'SELL', 'qty': 532.7082889409759, 'price': 93.86, 'proceeds': 50000.0, 'basis_released': 49017.71}
- 2026-11-30T09:00:39Z GDXU mark=60.0792 {'id': 'BB-GDXU-5', 'symbol': 'GDXU', 'event': 'FILLED_BUY', 'side': 'BUY', 'qty': 832.23478341922, 'price': 60.0792, 'cost': 50000.0}
- 2026-11-30T09:00:39Z GDXU attached TS-GDXU-9 PENDING_ARM arm=61.8816
- 2026-11-30T09:00:39Z GDXU no hard stop (Rodney DCA / no_hard_stop) group=BB-GDXU-5
- 2026-11-30T09:00:39Z GDXU mark=60.0792 {'id': 'TS-GDXU-9', 'symbol': 'GDXU', 'event': 'PENDING_ARM'}

## Rules

- Simulated only. Not advice.
- Poll ≈ every **5 minutes** during **NYSE extended hours only** (Mon–Fri 4:00 AM–8:00 PM ET).
- **Do not email** on price/mark updates — email only when a buy or sell fills.
