# Paper portfolio (SIMULATED — not real money)

**Updated:** 2026-12-02T09:00:15Z  
**Base currency:** USD  
**Starting cash:** 200,000.00  
**Cash:** 50,000.00  
**Dividend cash (SATA collected):** 139.6701  
**Dividends earned total (running):** 538.8705  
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
- BTC-USD: **$60008.1797** (yahoo_v8_chart_1m)
- GDXU: **$58.7900** (yahoo_v8_chart_1m)
- MRVL: **$142.1476** (yahoo_v8_chart_1m)
- NVDA: **$153.3800** (yahoo_v8_chart_1m)
- SATA: **$90.5400** (yahoo_v8_chart_1m)
- SOL-USD: **$72.8300** (yahoo_v8_chart_1m)
- UXRP: **$6.4800** (yahoo_v8_chart_1m)
- XRP-USD: **$0.9463** (yahoo_v8_chart_1m)

## Positions

| Symbol | Side | Qty | Avg cost | Cost basis | Mark | UPL |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| SATA | LONG | 737.4831 | 91.9704 | 67,826.59 | 90.5400 | -1,054.87 |

## Open orders (PAPER)

| ID | Symbol | Type | Status | Params |
| --- | --- | --- | --- | --- |
| PB-SATA-3 | SATA | BUY_BEST | **UNWOUND** | Buy $8664.03 SATA (trading profit + any dividend cash). HOLD for daily dividends — do not sell. UNWOUND 2026-11-04T10:30:59Z per Rodney (paper rewind profit→SATA after HS). UNWOUND 2026-11-04T10:31:45Z paper rewind (do not re-fire). |
| PB-SATA-4 | SATA | BUY_BEST | **UNWOUND** | Buy $8621.96 SATA (trading profit + any dividend cash). HOLD for daily dividends — do not sell. UNWOUND 2026-11-04T10:31:45Z paper rewind (do not re-fire). |
| PB-SATA-10 | SATA | BUY_BEST | **UNWOUND** | Reinvest $24.76 SATA dividend cash (daily). HOLD for daily dividends — do not sell. UNWOUND 2026-11-10T00:06:10Z — reverse duplicate/early dividend reinvest (Nov9 already credited; UTC/NY date bug). |
| PB-SATA-11 | SATA | BUY_BEST | **UNWOUND** | Reinvest $24.77 SATA dividend cash (daily). HOLD for daily dividends — do not sell. UNWOUND 2026-11-10T00:06:10Z — reverse duplicate/early dividend reinvest (Nov9 already credited; UTC/NY date bug). |

## Trade log (buys/sells)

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
- 2026-12-01T11:50:12Z **SELL_MARKET** GDXU qty=832.23478341922 @ $62.16 → cash $51731.71
- 2026-12-01T11:50:12Z **BUY** SATA qty=19.185796587635718 @ $90.26 → cash $50000.0

## Recent events

- 2026-12-01T11:15:13Z GDXU mark=61.9000 {'id': 'TS-GDXU-9', 'symbol': 'GDXU', 'event': 'ARMED', 'high_water': 61.9, 'stop': 61.5905}
- 2026-12-01T11:20:16Z GDXU mark=62.2000 {'id': 'TS-GDXU-9', 'symbol': 'GDXU', 'event': 'TRAILED', 'high_water': 62.2, 'stop': 61.889}
- 2026-12-01T11:25:19Z GDXU mark=62.0893 {'id': 'TS-GDXU-9', 'symbol': 'GDXU', 'event': 'ARMED_HOLD', 'stop': 61.889}
- 2026-12-01T11:30:19Z GDXU mark=62.0960 {'id': 'TS-GDXU-9', 'symbol': 'GDXU', 'event': 'ARMED_HOLD', 'stop': 61.889}
- 2026-12-01T11:35:14Z GDXU mark=62.1877 {'id': 'TS-GDXU-9', 'symbol': 'GDXU', 'event': 'ARMED_HOLD', 'stop': 61.889}
- 2026-12-01T11:40:09Z GDXU mark=62.2400 {'id': 'TS-GDXU-9', 'symbol': 'GDXU', 'event': 'TRAILED', 'high_water': 62.24, 'stop': 61.9288}
- 2026-12-01T11:45:12Z GDXU mark=62.5000 {'id': 'TS-GDXU-9', 'symbol': 'GDXU', 'event': 'TRAILED', 'high_water': 62.5, 'stop': 62.1875}
- 2026-12-01T11:50:12Z GDXU mark=62.1600 {'id': 'TS-GDXU-9', 'symbol': 'GDXU', 'event': 'FILLED_MARKET', 'side': 'SELL', 'limit': 62.1875, 'price': 62.16, 'qty': 832.23478341922, 'proceeds': 51731.71}
- 2026-12-01T11:50:12Z queued PB-SATA-19 $1731.71 (EXIT_REMAINDER_TO_SATA)
- 2026-12-01T11:50:12Z GDXU exit_redeploy: keep $50,000.00 cash, $1,731.71 -> SATA
- 2026-12-01T11:50:12Z SATA mark=90.2600 {'id': 'PB-SATA-19', 'symbol': 'SATA', 'event': 'FILLED_BUY', 'side': 'BUY', 'qty': 19.185796587635718, 'price': 90.26, 'cost': 1731.71}
- 2026-12-02T09:00:15Z SATA DIVIDEND paper $38.0541 (737.4831 × $0.0516) → dividend_cash (earned_total $538.8705)

## Rules

- Simulated only. Not advice.
- Poll ≈ every **5 minutes** during **NYSE extended hours only** (Mon–Fri 4:00 AM–8:00 PM ET).
- **Do not email** on price/mark updates — email only when a buy or sell fills.
