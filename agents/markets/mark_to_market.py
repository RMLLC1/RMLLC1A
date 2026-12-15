#!/usr/bin/env python3
"""Near-live Yahoo Finance marks + auto paper order execution (poll; not tick stream)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.request
from datetime import datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
STATE_PATH = ROOT / "paper-state.json"
MARKS_PATH = ROOT / "last_marks.json"
PORTFOLIO_MD = ROOT / "paper-portfolio.md"
WATCHLIST_PATH = ROOT / "watchlist.json"
UA = {"User-Agent": "Mozilla/5.0 (compatible; JohnMarkBot/1.0)"}
NY_TZ = ZoneInfo("America/New_York")

# NYSE extended session (Yahoo/broker typical): premarket 4:00 AM – after-hours 8:00 PM ET, weekdays.
SESSION_OPEN = time(4, 0)
SESSION_CLOSE = time(20, 0)  # inclusive through 8:00 PM ET

SYMBOLS = ["UXRP", "GDXU", "SATA", "BTC-USD", "XRP-USD", "SOL-USD", "MRVL", "NVDA"]
# Paper symbols that Yahoo lists under a different ticker.
YAHOO_ALIASES = {
    "SOL": "SOL-USD",
    "BTC": "BTC-USD",
    "XRP": "XRP-USD",
}

# Email / chat notify ONLY on these fill events — never on marks or price updates.
FILL_EVENTS = {
    "FILLED_LIMIT",
    "FILLED_BUY",
    "FILLED_SELL",
    "FILLED_MARKET",
    "FILLED_SHORT",
    "FILLED_COVER",
}

# Paper daily dividend for SATA (Strive preferred; board-declared; approx).
SATA_DAILY_DIV = 0.0516  # USD per share per U.S. business day (declared rate context)

# Standing cash floor (Rodney): when cash is below this, sell SATA to top up.
CASH_FLOOR_USD = 100_000.0


def fetch_yahoo(symbol: str) -> dict:
    yahoo_sym = YAHOO_ALIASES.get(symbol.upper(), symbol)
    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{yahoo_sym}"
        "?interval=1m&range=1d&includePrePost=true"
    )
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.load(resp)
    result = payload["chart"]["result"][0]
    meta = result["meta"]
    timestamps = result.get("timestamp") or []
    closes = (result.get("indicators", {}).get("quote") or [{}])[0].get("close") or []
    last_1m = None
    last_ts = None
    if timestamps and closes:
        for ts, cl in zip(reversed(timestamps), reversed(closes)):
            if cl is not None:
                last_ts = int(ts)
                last_1m = float(cl)
                break
    regular = meta.get("regularMarketPrice")
    fullday = meta.get("fulldayPrice")
    previous = meta.get("previousClose") or meta.get("chartPreviousClose")
    regular_ts = meta.get("regularMarketTime")
    now_ts = int(datetime.now(timezone.utc).timestamp())

    # Prefer the most live print available:
    # 1) latest 1m bar (pre/post included), 2) fulldayPrice (extended-hours composite),
    # 3) regularMarketPrice last. Avoid latching overnight regular close when
    # premarket has already printed a newer fullday/1m level.
    mark = None
    mark_source = None
    rtime = None
    if last_1m is not None and last_ts is not None:
        age_1m = now_ts - int(last_ts)
        if age_1m <= 15 * 60 or fullday is None:
            mark = float(last_1m)
            mark_source = "last_1m"
            rtime = int(last_ts)
        else:
            # Stale 1m gap in sparse pre/post — prefer fullday over yesterday's regular.
            mark = float(fullday)
            mark_source = "fulldayPrice"
            rtime = int(last_ts)  # best available clock; still stale-aware below
    elif fullday is not None:
        mark = float(fullday)
        mark_source = "fulldayPrice"
        rtime = int(last_ts) if last_ts is not None else regular_ts
    elif regular is not None:
        mark = float(regular)
        mark_source = "regularMarketPrice"
        rtime = regular_ts

    age_sec = None
    fresh = True
    if rtime is not None:
        age_sec = int(now_ts - int(rtime))
        # Allow up to ~15 min staleness for 1m polling; crypto usually fresher.
        fresh = age_sec <= 15 * 60
    # fulldayPrice with no bar clock: treat as fresh during extended hours when Yahoo says so.
    if mark_source == "fulldayPrice" and last_ts is None and meta.get("hasPrePostMarketData"):
        fresh = True
        age_sec = 0
    return {
        "symbol": symbol,
        "yahoo_symbol": yahoo_sym,
        "mark": float(mark) if mark is not None else None,
        "regularMarketPrice": regular,
        "fulldayPrice": fullday,
        "previousClose": previous,
        "last_1m": last_1m,
        "regularMarketTime": regular_ts,
        "bar_time": last_ts,
        "quote_age_sec": age_sec,
        "fresh": fresh,
        "mark_source": mark_source,
        "instrumentType": meta.get("instrumentType"),
        "exchangeTimezoneName": meta.get("exchangeTimezoneName"),
        "source": "yahoo_v8_chart_1m",
    }


def load_state() -> dict:
    if STATE_PATH.exists():
        return json.loads(STATE_PATH.read_text())
    raise SystemExit(f"missing {STATE_PATH}")


def ensure_position(pos_by_sym: dict, state: dict, symbol: str) -> dict:
    if symbol in pos_by_sym:
        return pos_by_sym[symbol]
    pos = {"symbol": symbol, "qty": 0.0, "avg_cost": 0.0, "cost_basis": 0.0}
    state["positions"].append(pos)
    pos_by_sym[symbol] = pos
    return pos


def position_side(pos: dict) -> str:
    """LONG (default) or SHORT."""
    return str(pos.get("side") or "LONG")


def clear_position(pos: dict) -> None:
    """Zero qty/basis/avg and remove side when flat."""
    pos["qty"] = 0.0
    pos["cost_basis"] = 0.0
    pos["avg_cost"] = 0.0
    pos.pop("side", None)


def assert_side_ok(pos: dict, wanted: str) -> bool:
    """True if position is flat or already on wanted side; False if opposite side has qty."""
    qty = float(pos.get("qty") or 0)
    if qty <= 0:
        return True
    return position_side(pos) == wanted


def is_us_business_day(dt: datetime) -> bool:
    return dt.weekday() < 5  # Mon–Fri; ignores market holidays (paper approx)


def credit_sata_dividends(state: dict, now: str, events: list) -> None:
    """Credit paper daily dividends into dividend_cash; never sells SATA."""
    # Use America/New_York calendar date so UTC midnight doesn't advance the dividend day early.
    now_et = datetime.now(NY_TZ)
    if not is_us_business_day(now_et):
        return
    day = now_et.strftime("%Y-%m-%d")
    if state.get("last_sata_dividend_day") == day:
        return
    pos = next((p for p in state["positions"] if p["symbol"] == "SATA"), None)
    qty = float(pos["qty"]) if pos else 0.0
    if qty <= 0:
        state["last_sata_dividend_day"] = day
        return
    amount = round(qty * SATA_DAILY_DIV, 4)
    state["dividend_cash"] = round(float(state.get("dividend_cash") or 0) + amount, 4)
    # Lifetime running total (survives dividend_log trim); never reset on reinvest/sweep.
    state["dividends_earned_total"] = round(
        float(state.get("dividends_earned_total") or 0) + amount, 4
    )
    state["last_sata_dividend_day"] = day
    state.setdefault("dividend_log", []).append(
        {
            "date": day,
            "symbol": "SATA",
            "qty": qty,
            "per_share": SATA_DAILY_DIV,
            "amount": amount,
            "earned_total_after": state["dividends_earned_total"],
        }
    )
    state["dividend_log"] = state["dividend_log"][-90:]
    events.append(
        f"{now} SATA DIVIDEND paper ${amount} ({qty:.4f} × ${SATA_DAILY_DIV}) → dividend_cash "
        f"(earned_total ${state['dividends_earned_total']:.4f})"
    )


def _queue_sata_buy(
    state: dict,
    notional: float,
    purpose: str,
    params_text: str,
    events: list,
    now: str,
) -> None:
    """Queue SATA BUY_BEST (no stops). Merges into an open order with the same purpose."""
    notional = round(float(notional), 2)
    if notional < 1.0:
        return
    for o in state["orders"]:
        if (
            o.get("symbol") == "SATA"
            and o.get("type") == "BUY_BEST"
            and o.get("status") in {"OPEN", "WORKING"}
            and o.get("purpose") == purpose
        ):
            o["notional"] = round(float(o.get("notional") or 0) + notional, 2)
            o["params_text"] = params_text.replace("${NOTIONAL}", f"${o['notional']:.2f}")
            events.append(f"{now} SATA {purpose} notional → ${o['notional']:.2f}")
            return
    # Use max existing numeric suffix + 1 (count breaks after UNWOUND/reuse and duplicate ids).
    max_n = 0
    for o in state["orders"]:
        oid0 = str(o.get("id", ""))
        if oid0.startswith("PB-SATA-"):
            tail = oid0.split("-")[-1]
            if tail.isdigit():
                max_n = max(max_n, int(tail))
    oid = f"PB-SATA-{max_n + 1}"
    state["orders"].append(
        {
            "id": oid,
            "symbol": "SATA",
            "type": "BUY_BEST",
            "status": "OPEN",
            "notional": notional,
            "attach_trailing_stop": False,
            "purpose": purpose,
            "params_text": params_text.replace("${NOTIONAL}", f"${notional:.2f}"),
        }
    )
    events.append(f"{now} queued {oid} ${notional:.2f} ({purpose})")


def queue_sata_profit_buy(state: dict, profit: float, events: list, now: str) -> float:
    """Trading profit → SATA; sweep any sub-share dividend_cash into the same buy."""
    profit = round(float(profit), 2)
    div = round(float(state.get("dividend_cash") or 0), 4)
    div_sweep = 0.0
    if div > 0:
        state["dividend_cash"] = 0
        div_sweep = div
        events.append(
            f"{now} merged ${div:.4f} dividend_cash into profit→SATA buy (below 1-share reinvest threshold alone)"
        )
    notional = round(profit + div_sweep, 2)
    if notional < 1.0:
        if div_sweep > 0:
            state["dividend_cash"] = div_sweep
        return 0.0
    _queue_sata_buy(
        state,
        notional,
        "PROFIT_TO_SATA",
        "Buy ${NOTIONAL} SATA (trading profit + any dividend cash). HOLD for daily dividends — do not sell.",
        events,
        now,
    )
    return div_sweep


def evaluate_conditional_orders(
    state: dict, marks: dict, now_et: datetime, events: list, now: str
) -> None:
    """One-shot price-conditional order bundles stored in state['conditional_orders'].

    Each bundle waits for eval_date_et at/after eval_after_et (HH:MM ET). On the first poll in
    that window it checks trigger.symbol mark <= trigger.max_price; if true, it queues the
    listed text-order docs (in order) via apply_text_orders.apply_one; otherwise it is closed.
    """
    from apply_text_orders import apply_one

    for co in state.get("conditional_orders") or []:
        if co.get("status") != "PENDING":
            continue
        eval_date = str(co.get("eval_date_et", ""))
        today = now_et.strftime("%Y-%m-%d")
        if today > eval_date:
            co["status"] = "EXPIRED"
            events.append(f"{now} conditional {co.get('id')} EXPIRED (window {eval_date} passed)")
            continue
        if today < eval_date:
            continue
        hh, mm = str(co.get("eval_after_et", "04:00")).split(":")
        if now_et.time() < time(int(hh), int(mm)):
            continue
        trig = co.get("trigger") or {}
        sym = str(trig.get("symbol", "")).upper()
        mark = (marks.get(sym) or {}).get("mark")
        if mark is None:
            continue
        co["evaluated_at"] = now
        co["evaluated_mark"] = float(mark)
        if float(mark) > float(trig.get("max_price", 0)) + 1e-9:
            co["status"] = "NOT_TRIGGERED"
            events.append(
                f"{now} conditional {co.get('id')} NOT_TRIGGERED: {sym} {float(mark):.4f} > {trig.get('max_price')}"
            )
            continue
        co["status"] = "TRIGGERED"
        events.append(
            f"{now} conditional {co.get('id')} TRIGGERED: {sym} {float(mark):.4f} <= {trig.get('max_price')}"
        )
        for i, doc in enumerate(co.get("then") or []):
            d = dict(doc)
            d.setdefault("id", f"{co.get('id')}-{i + 1}")
            res = apply_one(state, d, events, now)
            events.append(f"{now} conditional {co.get('id')} step {i + 1}: {res.get('detail')}")


def try_exit_redeploy(
    state: dict, sym: str, pos: dict, cash: float, events: list, now: str
) -> bool:
    """On a full exit of the configured symbol, keep a cash floor and buy SATA with the rest.

    Standing rule (Rodney 2026-11-27): once GDXU closes, keep $50k cash for trading and put
    the remainder of the proceeds into SATA. Returns True if it queued a SATA buy (the caller
    then skips the default profit->SATA logic so the same cash is not spent twice).
    """
    rule = (state.get("standing_rules") or {}).get("exit_redeploy") or {}
    if not rule.get("enabled", False):
        return False
    if sym != str(rule.get("symbol", "")).upper():
        return False
    if float(pos.get("qty") or 0) > 1e-9:
        return False
    keep_cash = float(rule.get("keep_cash", 0))
    remainder = round(float(cash) - keep_cash, 2)
    if remainder < 1.0:
        events.append(
            f"{now} {sym} exit_redeploy: cash ${float(cash):.2f} <= keep ${keep_cash:.2f}; no SATA buy"
        )
        return True
    _queue_sata_buy(
        state,
        remainder,
        "EXIT_REMAINDER_TO_SATA",
        "Buy ${NOTIONAL} SATA with the exit proceeds above the cash floor "
        f"(keep ${keep_cash:,.0f} cash). HOLD for daily dividends — do not sell.",
        events,
        now,
    )
    events.append(
        f"{now} {sym} exit_redeploy: keep ${keep_cash:,.2f} cash, ${remainder:,.2f} -> SATA"
    )
    return True


def _mark_price(marks: dict, symbol: str) -> float | None:
    """Marks may be a float or a quote dict with mark/price."""
    raw = marks.get(symbol)
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    if isinstance(raw, dict):
        for key in ("mark", "price", "regularMarketPrice"):
            if raw.get(key) is not None:
                return float(raw[key])
    return None


def try_reinvest_dividend_cash(
    state: dict, sata_mark: float | None, events: list, now: str
) -> float:
    """Reinvest dividend_cash into SATA at best once ≥ 1 share. Returns cash to add."""
    rules = state.get("standing_rules") or {}
    # Default ON per Rodney 2026-11-09; set standing_rules.daily_dividend_reinvest=false to pause.
    if rules.get("daily_dividend_reinvest", True) is False:
        return 0.0
    if sata_mark is None or sata_mark <= 0:
        return 0.0
    div = round(float(state.get("dividend_cash") or 0), 4)
    # Rodney 2026-12-15: buy at market with dividend cash once enough for ≥ 1 share.
    min_share = float(rules.get("dividend_reinvest_min_shares", 1.0) or 1.0)
    if div + 1e-9 < float(sata_mark) * min_share:
        return 0.0
    state["dividend_cash"] = 0
    _queue_sata_buy(
        state,
        div,
        "DIVIDEND_REINVEST",
        "Reinvest ${NOTIONAL} SATA dividend cash (≥1 share). HOLD for daily dividends — do not sell.",
        events,
        now,
    )
    events.append(
        f"{now} dividend_cash ${div:.4f} → SATA reinvest ≥1sh (~{div / float(sata_mark):.4f} sh @ ~${sata_mark:.2f})"
    )
    return div


def _trading_loss_total(fills: list) -> float:
    """Sum of realized losses on non-SATA sells/covers this poll (positive dollars lost)."""
    lost = 0.0
    for ev in fills or []:
        if ev.get("symbol") == "SATA":
            continue
        evt = ev.get("event")
        side = ev.get("side")
        is_exit = (
            evt in {"FILLED_SELL", "FILLED_COVER"}
            or (evt == "FILLED_LIMIT" and side in {None, "SELL", "COVER"})
            or (evt == "FILLED_MARKET" and side in {"SELL", "COVER"})
        )
        if not is_exit:
            continue
        realized = ev.get("realized")
        if realized is None:
            continue
        realized = float(realized)
        if realized < 0:
            lost += -realized
    return round(lost, 2)


def maybe_queue_loss_topoff_sata_sell(
    state: dict,
    sata_mark: float | None,
    events: list,
    now: str,
    *,
    fills: list | None = None,
) -> None:
    """If trades close at a loss, sell SATA to restore that original cost to cash.

    Example: $50k UXRP exits for $48k → sell $2k SATA so the $50k cost is back in cash.
    Does **not** run on wins/breakeven or while cash is merely deployed into open buys.
    """
    rules = state.get("standing_rules") or {}
    if rules.get("cash_floor_from_sata") is False:
        return
    loss_total = _trading_loss_total(fills or [])
    if loss_total < 1.0:
        return

    if sata_mark is None or sata_mark <= 0:
        events.append(f"{now} loss top-off: need ${loss_total:.2f} but no SATA mark")
        return
    pos = next((p for p in state["positions"] if p["symbol"] == "SATA"), None)
    qty = float(pos["qty"]) if pos else 0.0
    if qty <= 0:
        events.append(f"{now} loss top-off: need ${loss_total:.2f} but no SATA shares to sell")
        return
    max_proceeds = round(qty * float(sata_mark), 2)
    notional = min(loss_total, max_proceeds)
    if notional < 1.0:
        return
    params = (
        "Trade loss top-off: sell ${NOTIONAL} SATA at best to restore original cost to cash "
        "(Rodney override; skip profit→SATA)."
    )
    for o in state["orders"]:
        if (
            o.get("symbol") == "SATA"
            and o.get("type") == "SELL_BEST"
            and o.get("status") in {"OPEN", "WORKING"}
            and o.get("purpose") == "CASH_FLOOR"
        ):
            o["notional"] = notional
            o["allow_sata_sell"] = True
            o["rodney_override_sata_sell"] = True
            o["skip_profit_to_sata"] = True
            o["params_text"] = params.replace("${NOTIONAL}", f"${notional:.2f}")
            events.append(
                f"{now} loss top-off SATA sell notional → ${notional:.2f} (restore trade cost)"
            )
            return
    n = sum(1 for o in state["orders"] if str(o.get("id", "")).startswith("SB-SATA-")) + 1
    oid = f"SB-SATA-{n}"
    state["orders"].append(
        {
            "id": oid,
            "symbol": "SATA",
            "type": "SELL_BEST",
            "status": "OPEN",
            "notional": notional,
            "purpose": "CASH_FLOOR",
            "allow_sata_sell": True,
            "rodney_override_sata_sell": True,
            "skip_profit_to_sata": True,
            "source": "loss_topoff",
            "params_text": params.replace("${NOTIONAL}", f"${notional:.2f}"),
        }
    )
    note = (
        f"{now} queued {oid} SELL_BEST SATA ${notional:.2f} "
        f"(restore ${loss_total:.2f} trade cost after loss"
    )
    if notional + 1e-9 < loss_total:
        note += f"; short ${loss_total - notional:.2f} — insufficient SATA"
    note += ")"
    events.append(note)


def cancel_entry_group(
    state: dict, entry_group: str, events: list, now: str, *, except_ids: set[str] | None = None
) -> None:
    """Cancel open protective orders sharing an entry_group (hard stop / trail / scale-out)."""
    if not entry_group:
        return
    except_ids = except_ids or set()
    for o in state["orders"]:
        if o.get("id") in except_ids:
            continue
        if o.get("entry_group") != entry_group:
            continue
        if o.get("status") in {"FILLED", "CANCELLED"}:
            continue
        o["status"] = "CANCELLED"
        events.append(f"{now} cancelled {o['id']} (entry_group={entry_group})")


def cancel_symbol_exits(
    state: dict, symbol: str, events: list, now: str, *, except_ids: set[str] | None = None
) -> None:
    """Cancel open protective exits for a symbol (all entry groups). Used when position goes flat."""
    except_ids = except_ids or set()
    protective = {
        "TRAILING_STOP_LIMIT_SELL",
        "HARD_STOP_LIMIT_SELL",
        "TRAILING_STOP_LIMIT_COVER",
        "HARD_STOP_LIMIT_COVER",
    }
    for o in state["orders"]:
        if o.get("id") in except_ids:
            continue
        if o.get("symbol") != symbol:
            continue
        if o.get("status") in {"FILLED", "CANCELLED"}:
            continue
        otype = o.get("type")
        is_scale = o.get("purpose") == "SCALE_OUT"
        has_group = bool(o.get("entry_group"))
        if otype not in protective and not (
            otype in {"LIMIT_SELL", "LIMIT_COVER"} and (is_scale or has_group)
        ):
            continue
        o["status"] = "CANCELLED"
        o["params_text"] = (o.get("params_text") or "") + " | Cancelled — position flat"
        events.append(f"{now} cancelled {o['id']} (symbol flat {symbol})")


def apply_hard_stop_limit(order: dict, mark: float, position: dict) -> dict:
    """Fixed stop-limit sell (hard invalidation). Triggers when mark <= stop; LIMIT at stop."""
    if order.get("status") in {"FILLED", "CANCELLED", "UNWOUND", "SUSPENDED"}:
        return {}
    stop = float(order["stop_price"])
    limit = float(order.get("limit_price") or stop)
    event = {"id": order["id"], "symbol": order["symbol"]}
    status = order.get("status", "OPEN")

    def _fill_hard_stop(fill_px: float) -> dict:
        qty = float(position["qty"])
        if qty <= 0:
            order["status"] = "CANCELLED"
            event["event"] = "CANCELLED_NO_QTY"
            return event
        proceeds = round(qty * fill_px, 2)
        order["status"] = "FILLED"
        order["fill_price"] = fill_px
        order["fill_qty"] = qty
        avg = float(position.get("avg_cost") or 0)
        position["qty"] = 0.0
        position["cost_basis"] = 0.0
        position["avg_cost"] = 0.0
        event.update(
            {
                "event": "FILLED_LIMIT",
                "side": "SELL",
                "limit": limit,
                "qty": qty,
                "price": fill_px,
                "proceeds": proceeds,
                "basis_released": round(avg * qty, 2),
            }
        )
        return event

    if status == "WORKING_LIMIT":
        limit = float(order["limit_price"])
        # Fill at limit if printable; if price gapped through the stop-limit, fill at mark.
        if mark + 1e-9 >= limit:
            return _fill_hard_stop(limit)
        if mark <= stop + 1e-9:
            return _fill_hard_stop(mark)
        event["event"] = "WORKING_LIMIT"
        event["limit"] = limit
        return event

    if mark <= stop + 1e-9:
        if mark + 1e-9 >= limit:
            return _fill_hard_stop(limit)
        # Gap through: do not leave a sell limit stranded above the market.
        return _fill_hard_stop(mark)

    event["event"] = "HARD_STOP_HOLD"
    event["stop"] = stop
    return event


# Per-symbol exit defaults (Rodney 2026-11-04 — no scale-outs; hard + trail only).
# Prior ladder (⅓ scale-outs / trail after 2nd scale) retired per Rodney "do not scale out".
SYMBOL_EXIT_DEFAULTS: dict[str, dict] = {
    "UXRP": {
        "arm_pct": 0.02,
        "trail_pct": 0.005,
        "no_hard_stop": True,
        "no_scale_outs": True,
        "scale_out_levels": [],
    },
    "GDXU": {
        "arm_pct": 0.03,
        "trail_pct": 0.005,
        "no_hard_stop": True,
        "no_scale_outs": True,
        "scale_out_levels": [],
    },
    # Semis / mega-cap AI — trail-only like GDXU/UXRP; arm a bit wider than global default.
    "MRVL": {
        "arm_pct": 0.02,
        "trail_pct": 0.005,
        "no_hard_stop": True,
        "no_scale_outs": True,
        "scale_out_levels": [],
    },
    "NVDA": {
        "arm_pct": 0.02,
        "trail_pct": 0.005,
        "no_hard_stop": True,
        "no_scale_outs": True,
        "scale_out_levels": [],
    },
}


def _default_scale_out_levels(order: dict, rules: dict, sym_rules: dict | None = None) -> list[dict]:
    """Scale-out ladder. Empty when no_scale_outs (Rodney 2026-11-04)."""
    sym_rules = sym_rules or {}
    if (
        order.get("no_scale_outs")
        or sym_rules.get("no_scale_outs")
        or rules.get("no_scale_outs")
    ):
        return []
    # Explicit empty list from order / standing rules means no scale-outs.
    if "scale_out_levels" in order:
        levels = order.get("scale_out_levels") or []
        return [
            {"pct": float(x["pct"]), "fraction": float(x["fraction"])}
            for x in levels
        ]
    if "scale_out_levels" in sym_rules:
        levels = sym_rules.get("scale_out_levels") or []
        return [
            {"pct": float(x["pct"]), "fraction": float(x["fraction"])}
            for x in levels
        ]
    if "scale_out_levels" in rules:
        levels = rules.get("scale_out_levels") or []
        return [
            {"pct": float(x["pct"]), "fraction": float(x["fraction"])}
            for x in levels
        ]
    # Legacy single-level override still supported.
    if any(k in order or k in sym_rules or k in rules for k in ("scale_out_pct",)):
        return [
            {
                "pct": float(
                    order.get(
                        "scale_out_pct",
                        sym_rules.get("scale_out_pct", rules.get("scale_out_pct", 0.02)),
                    )
                ),
                "fraction": float(
                    order.get(
                        "scale_out_fraction",
                        sym_rules.get(
                            "scale_out_fraction", rules.get("scale_out_fraction", 1.0 / 3.0)
                        ),
                    )
                ),
            }
        ]
    # Legacy default ladder only when nothing opted out.
    return [
        {"pct": 0.02, "fraction": 1.0 / 3.0},
        {"pct": 0.05, "fraction": 1.0 / 3.0},
    ]


def _exit_rule_for(state: dict, order: dict, sym: str) -> tuple[float, float, float, list[dict], int | None]:
    """Resolve arm/trail/hard/scale/arm_after for a symbol."""
    rules = state.get("standing_rules") or {}
    sym_rules = dict(SYMBOL_EXIT_DEFAULTS.get(sym) or {})
    standing_sym = (rules.get("symbol_exits") or {}).get(sym) or {}
    sym_rules.update(standing_sym)

    arm_pct = float(
        order.get("arm_pct", sym_rules.get("arm_pct", rules.get("arm_pct", 0.01)))
    )
    trail_pct = float(
        order.get(
            "trail_pct",
            sym_rules.get("trail_pct", rules.get("trail_pct_after_arm", 0.005)),
        )
    )
    hard_pct = float(
        order.get(
            "hard_stop_pct",
            sym_rules.get("hard_stop_pct", rules.get("hard_stop_pct", 0.02)),
        )
    )
    scale_levels = _default_scale_out_levels(order, rules, sym_rules)
    # No arm-after-scale when scale-outs are off.
    if not scale_levels or order.get("no_scale_outs") or sym_rules.get("no_scale_outs") or rules.get("no_scale_outs"):
        arm_after_i = None
    else:
        arm_after = order.get("arm_after_scale_level", sym_rules.get("arm_after_scale_level"))
        arm_after_i = int(arm_after) if arm_after is not None else None
    return arm_pct, trail_pct, hard_pct, scale_levels, arm_after_i


def attach_trading_exits(
    state: dict, order: dict, sym: str, fill_px: float, fill_qty: float, events: list, now: str
) -> None:
    """Attach hard stop, trail (market on reverse), and dual scale-outs. Not for SATA.

    Global default: hard −2%, arm +1%, trail 0.5% market, ⅓@+2% + ⅓@+5%.
    UXRP override: hard −3%, arm +2%, trail 0.5% market after 2nd scale-out (same scale-outs).
    GDXU override: hard −4.5%, arm +3%, trail 0.5% market after 2nd scale-out, ⅓@+3% + ⅓@+7%.
    """
    arm_pct, trail_pct, hard_pct, scale_levels, arm_after = _exit_rule_for(state, order, sym)
    entry_group = order["id"]
    rules = state.get("standing_rules") or {}
    sym_rules = dict(SYMBOL_EXIT_DEFAULTS.get(sym) or {})
    sym_rules.update((rules.get("symbol_exits") or {}).get(sym) or {})

    arm = round(fill_px * (1 + arm_pct), 4)
    hard = round(fill_px * (1 - hard_pct), 4)
    skip_hard = bool(
        order.get("no_hard_stop")
        or sym_rules.get("no_hard_stop")
        or rules.get("no_hard_stop")
    )

    n_ts = sum(1 for o in state["orders"] if o.get("symbol") == sym and o.get("type") == "TRAILING_STOP_LIMIT_SELL") + 1
    n_hs = sum(1 for o in state["orders"] if o.get("symbol") == sym and o.get("type") == "HARD_STOP_LIMIT_SELL") + 1
    n_so = sum(1 for o in state["orders"] if o.get("symbol") == sym and o.get("purpose") == "SCALE_OUT") + 1

    scale_blurb = "; ".join(
        f"⅓ at +{lvl['pct']*100:.1f}%".replace(".0%", "%")
        if abs(lvl["fraction"] - 1.0 / 3.0) < 1e-9
        else f"{lvl['fraction']*100:.0f}% at +{lvl['pct']*100:.1f}%"
        for lvl in scale_levels
    )
    # Prefer clean fractions in params text for the standard ladder.
    if len(scale_levels) == 2 and all(
        abs(lvl["fraction"] - 1.0 / 3.0) < 1e-9 for lvl in scale_levels
    ):
        scale_blurb = (
            f"⅓ at +{scale_levels[0]['pct']*100:.0f}%, "
            f"⅓ at +{scale_levels[1]['pct']*100:.0f}%"
        )

    trail_note = (
        f"Trail 0.5% market arms only after scale-out #{arm_after} fills."
        if arm_after
        else f"Arm +{arm_pct*100:.0f}% → ${arm}. Trail {trail_pct*100:.1f}% → market sell on reverse."
    )
    ts = {
        "id": f"TS-{sym}-{n_ts}",
        "symbol": sym,
        "type": "TRAILING_STOP_LIMIT_SELL",
        "status": "PENDING_ARM",
        "arm_price": arm,
        "trail_pct": trail_pct,
        "fill_at_market": True,
        "entry_group": entry_group,
        "entry_price": fill_px,
        "params_text": f"{trail_note} (group {entry_group})",
    }
    if arm_after is not None:
        ts["arm_after_scale_level"] = arm_after
        ts["status"] = "WAITING_SCALE"  # not armed until 2nd ⅓ sells
    attached = [ts]
    events.append(
        f"{now} {sym} attached {ts['id']} "
        f"{'WAITING_SCALE#'+str(arm_after) if arm_after else 'PENDING_ARM arm='+str(arm)}"
    )
    if skip_hard:
        events.append(f"{now} {sym} no hard stop (Rodney DCA / no_hard_stop) group={entry_group}")
    else:
        hs = {
            "id": f"HS-{sym}-{n_hs}",
            "symbol": sym,
            "type": "HARD_STOP_LIMIT_SELL",
            "status": "OPEN",
            "stop_price": hard,
            "limit_price": hard,
            "entry_group": entry_group,
            "entry_price": fill_px,
            "cancel_when_trail_armed": True,
            "params_text": (
                f"Hard invalidation −{hard_pct*100:.0f}% → ${hard} LIMIT until trail arms. "
                f"(group {entry_group})"
            ),
        }
        attached.append(hs)
        events.append(f"{now} {sym} attached {hs['id']} HARD_STOP stop={hard}")

    for i, lvl in enumerate(scale_levels):
        scale_px = round(fill_px * (1 + float(lvl["pct"])), 4)
        scale_qty = fill_qty * float(lvl["fraction"])
        so = {
            "id": f"SO-{sym}-{n_so + i}",
            "symbol": sym,
            "type": "LIMIT_SELL",
            "status": "OPEN",
            "limit_price": scale_px,
            "qty": scale_qty,
            "purpose": "SCALE_OUT",
            "scale_level": i + 1,
            "entry_group": entry_group,
            "entry_price": fill_px,
            "params_text": (
                f"Scale-out {float(lvl['fraction'])*100:.0f}% at +{float(lvl['pct'])*100:.0f}% "
                f"→ ${scale_px} LIMIT. (group {entry_group}; {scale_blurb})"
            ),
        }
        attached.append(so)
        events.append(
            f"{now} {sym} attached {so['id']} SCALE_OUT qty={scale_qty:.4f} @ {scale_px}"
        )

    state["orders"].extend(attached)


def attach_trading_exits_short(
    state: dict, order: dict, sym: str, fill_px: float, fill_qty: float, events: list, now: str
) -> None:
    """Attach trail (and optional hard cover / scale-outs) for shorts."""
    arm_pct, trail_pct, hard_pct, scale_levels, arm_after = _exit_rule_for(state, order, sym)
    entry_group = order["id"]
    rules = state.get("standing_rules") or {}
    sym_rules = dict(SYMBOL_EXIT_DEFAULTS.get(sym) or {})
    sym_rules.update((rules.get("symbol_exits") or {}).get(sym) or {})
    skip_hard = bool(
        order.get("no_hard_stop")
        or sym_rules.get("no_hard_stop")
        or rules.get("no_hard_stop")
    )

    arm = round(fill_px * (1 - arm_pct), 4)
    hard = round(fill_px * (1 + hard_pct), 4)

    n_ts = sum(
        1 for o in state["orders"] if o.get("symbol") == sym and o.get("type") == "TRAILING_STOP_LIMIT_COVER"
    ) + 1
    n_hs = sum(
        1 for o in state["orders"] if o.get("symbol") == sym and o.get("type") == "HARD_STOP_LIMIT_COVER"
    ) + 1
    n_so = sum(1 for o in state["orders"] if o.get("symbol") == sym and o.get("purpose") == "SCALE_OUT") + 1

    scale_blurb = "; ".join(
        f"⅓ at −{lvl['pct']*100:.1f}%".replace(".0%", "%")
        if abs(lvl["fraction"] - 1.0 / 3.0) < 1e-9
        else f"{lvl['fraction']*100:.0f}% at −{lvl['pct']*100:.1f}%"
        for lvl in scale_levels
    )
    if len(scale_levels) == 2 and all(
        abs(lvl["fraction"] - 1.0 / 3.0) < 1e-9 for lvl in scale_levels
    ):
        scale_blurb = (
            f"⅓ at −{scale_levels[0]['pct']*100:.0f}%, "
            f"⅓ at −{scale_levels[1]['pct']*100:.0f}%"
        )

    trail_note = (
        f"Trail 0.5% market arms only after scale-out #{arm_after} fills."
        if arm_after
        else f"Arm −{arm_pct*100:.0f}% → ${arm}. Trail {trail_pct*100:.1f}% → market cover on reverse up."
    )
    ts = {
        "id": f"TSC-{sym}-{n_ts}",
        "symbol": sym,
        "type": "TRAILING_STOP_LIMIT_COVER",
        "status": "PENDING_ARM",
        "arm_price": arm,
        "trail_pct": trail_pct,
        "fill_at_market": True,
        "entry_group": entry_group,
        "entry_price": fill_px,
        "params_text": f"{trail_note} (group {entry_group})",
    }
    if arm_after is not None:
        ts["arm_after_scale_level"] = arm_after
        ts["status"] = "WAITING_SCALE"
    attached = [ts]
    events.append(
        f"{now} {sym} attached {ts['id']} "
        f"{'WAITING_SCALE#'+str(arm_after) if arm_after else 'PENDING_ARM arm='+str(arm)}"
    )
    if skip_hard:
        events.append(f"{now} {sym} no hard cover (no_hard_stop) group={entry_group}")
    else:
        hs = {
            "id": f"HSC-{sym}-{n_hs}",
            "symbol": sym,
            "type": "HARD_STOP_LIMIT_COVER",
            "status": "OPEN",
            "stop_price": hard,
            "limit_price": hard,
            "entry_group": entry_group,
            "entry_price": fill_px,
            "cancel_when_trail_armed": True,
            "params_text": (
                f"Hard invalidation +{hard_pct*100:.0f}% → ${hard} LIMIT until trail arms. "
                f"(group {entry_group})"
            ),
        }
        attached.append(hs)
        events.append(f"{now} {sym} attached {hs['id']} HARD_STOP_COVER stop={hard}")

    for i, lvl in enumerate(scale_levels):
        scale_px = round(fill_px * (1 - float(lvl["pct"])), 4)
        scale_qty = fill_qty * float(lvl["fraction"])
        so = {
            "id": f"SC-{sym}-{n_so + i}",
            "symbol": sym,
            "type": "LIMIT_COVER",
            "status": "OPEN",
            "limit_price": scale_px,
            "qty": scale_qty,
            "purpose": "SCALE_OUT",
            "scale_level": i + 1,
            "entry_group": entry_group,
            "entry_price": fill_px,
            "params_text": (
                f"Scale-out {float(lvl['fraction'])*100:.0f}% at −{float(lvl['pct'])*100:.0f}% "
                f"→ ${scale_px} LIMIT. (group {entry_group}; {scale_blurb})"
            ),
        }
        attached.append(so)
        events.append(
            f"{now} {sym} attached {so['id']} SCALE_OUT qty={scale_qty:.4f} @ {scale_px}"
        )

    state["orders"].extend(attached)


def scale_out_filled(state: dict, entry_group: str, level: int) -> bool:
    """True if SCALE_OUT at the given level for this entry group is FILLED."""
    for o in state.get("orders") or []:
        if (
            o.get("entry_group") == entry_group
            and o.get("purpose") == "SCALE_OUT"
            and int(o.get("scale_level") or 0) == int(level)
            and o.get("status") == "FILLED"
        ):
            return True
    return False


def raise_hard_stop_after_scale(
    state: dict, entry_group: str, scale_level: int, events: list, now: str
) -> None:
    """Raise hard stop after a scale-out fills (breakeven or raise_hard_stop_to).

    Default: after scale level 1 (Rodney 2026-10-02).
    Per-order override: raise_after_scale_level (Rodney 2026-11-04 GDXU: wait for SO #2
    before raising HS to raise_hard_stop_to, e.g. $82).
    """
    entry_px = None
    for o in state.get("orders") or []:
        if o.get("entry_group") == entry_group and o.get("entry_price") is not None:
            entry_px = float(o["entry_price"])
            break
    if entry_px is None or entry_px <= 0:
        return
    for o in state.get("orders") or []:
        if (
            o.get("entry_group") == entry_group
            and o.get("type") == "HARD_STOP_LIMIT_SELL"
            and o.get("status") not in {"FILLED", "CANCELLED"}
        ):
            need_lvl = int(o.get("raise_after_scale_level") or 1)
            if int(scale_level) != need_lvl:
                continue
            target = float(o.get("raise_hard_stop_to") or entry_px)
            old = o.get("stop_price")
            # Only raise (never loosen) the stop.
            if old is not None and float(old) >= target - 1e-9:
                continue
            o["stop_price"] = round(target, 4)
            o["limit_price"] = round(target, 4)
            o["breakeven_after_scale1"] = True
            label = (
                f"raised to ${target:.4f}"
                if abs(target - entry_px) > 1e-6
                else f"breakeven ${target:.4f}"
            )
            o["params_text"] = (
                f"Hard stop {label} after scale-out #{need_lvl}. "
                f"(was {old}; group {entry_group})"
            )
            events.append(
                f"{now} {o.get('symbol')} {o['id']} hard stop → {label} "
                f"(after scale #{need_lvl}; was {old})"
            )
    for o in state.get("orders") or []:
        if (
            o.get("entry_group") == entry_group
            and o.get("type") == "HARD_STOP_LIMIT_COVER"
            and o.get("status") not in {"FILLED", "CANCELLED"}
        ):
            old = o.get("stop_price")
            # Only tighten (move stop down toward entry for shorts).
            if old is not None and float(old) <= entry_px + 1e-9:
                continue
            o["stop_price"] = round(entry_px, 4)
            o["limit_price"] = round(entry_px, 4)
            o["breakeven_after_scale1"] = True
            o["params_text"] = (
                f"Hard cover stop lowered to breakeven ${entry_px:.4f} after 1st scale-out. "
                f"(was {old}; group {entry_group})"
            )
            events.append(
                f"{now} {o.get('symbol')} {o['id']} hard cover stop → breakeven ${entry_px:.4f} "
                f"(after scale #1; was {old})"
            )


def arm_trail_after_scale(
    state: dict, entry_group: str, mark: float, events: list, now: str
) -> None:
    """Arm waiting trails once required scale-out has filled; cancel hard stops."""
    for order in state.get("orders") or []:
        if order.get("entry_group") != entry_group:
            continue
        if order.get("type") == "TRAILING_STOP_LIMIT_SELL":
            if order.get("status") not in {"WAITING_SCALE", "PENDING_ARM"}:
                continue
            need = order.get("arm_after_scale_level")
            if need is not None and not scale_out_filled(state, entry_group, int(need)):
                continue
            trail = float(order.get("trail_pct", 0.005))
            order["status"] = "ARMED"
            order["high_water"] = mark
            order["stop"] = round(mark * (1 - trail), 4)
            order["armed_at_mark"] = mark
            events.append(
                f"{now} {order['symbol']} {order['id']} ARMED after scale-out "
                f"hw={mark:.4f} stop={order['stop']:.4f}"
            )
            for o in state["orders"]:
                if (
                    o.get("entry_group") == entry_group
                    and o.get("type") == "HARD_STOP_LIMIT_SELL"
                    and o.get("cancel_when_trail_armed")
                    and o.get("status") not in {"FILLED", "CANCELLED"}
                ):
                    o["status"] = "CANCELLED"
                    events.append(f"{now} cancelled {o['id']} — trail {order['id']} ARMED")
        elif order.get("type") == "TRAILING_STOP_LIMIT_COVER":
            if order.get("status") not in {"WAITING_SCALE", "PENDING_ARM"}:
                continue
            need = order.get("arm_after_scale_level")
            if need is not None and not scale_out_filled(state, entry_group, int(need)):
                continue
            trail = float(order.get("trail_pct", 0.005))
            order["status"] = "ARMED"
            order["low_water"] = mark
            order["stop"] = round(mark * (1 + trail), 4)
            order["armed_at_mark"] = mark
            events.append(
                f"{now} {order['symbol']} {order['id']} ARMED after scale-out "
                f"lw={mark:.4f} stop={order['stop']:.4f}"
            )
            for o in state["orders"]:
                if (
                    o.get("entry_group") == entry_group
                    and o.get("type") == "HARD_STOP_LIMIT_COVER"
                    and o.get("cancel_when_trail_armed")
                    and o.get("status") not in {"FILLED", "CANCELLED"}
                ):
                    o["status"] = "CANCELLED"
                    events.append(f"{now} cancelled {o['id']} — trail {order['id']} ARMED")


def apply_hard_stop_limit_cover(order: dict, mark: float, position: dict) -> dict:
    """Fixed stop-limit cover (hard invalidation for shorts). Triggers when mark >= stop."""
    if order.get("status") in {"FILLED", "CANCELLED"}:
        return {}
    stop = float(order["stop_price"])
    limit = float(order.get("limit_price") or stop)
    event = {"id": order["id"], "symbol": order["symbol"]}
    status = order.get("status", "OPEN")

    def _fill_hard_cover(fill_px: float) -> dict:
        qty = float(position["qty"])
        if qty <= 0 or position_side(position) != "SHORT":
            order["status"] = "CANCELLED"
            event["event"] = "CANCELLED_NO_QTY"
            return event
        cost = round(qty * fill_px, 2)
        avg = float(position.get("avg_cost") or 0)
        order["status"] = "FILLED"
        order["fill_price"] = fill_px
        order["fill_qty"] = qty
        realized = round((avg - fill_px) * qty, 2)
        clear_position(position)
        event.update(
            {
                "event": "FILLED_LIMIT",
                "side": "COVER",
                "limit": limit,
                "qty": qty,
                "price": fill_px,
                "cost": cost,
                "basis_released": round(avg * qty, 2),
                "realized": realized,
            }
        )
        return event

    if status == "WORKING_LIMIT":
        limit = float(order["limit_price"])
        if mark <= limit + 1e-9:
            return _fill_hard_cover(limit)
        if mark >= stop - 1e-9:
            return _fill_hard_cover(mark)
        event["event"] = "WORKING_LIMIT"
        event["limit"] = limit
        return event

    if mark >= stop - 1e-9:
        if mark <= limit + 1e-9:
            return _fill_hard_cover(limit)
        return _fill_hard_cover(mark)

    event["event"] = "HARD_STOP_HOLD"
    event["stop"] = stop
    return event


def block_sata_short_covers(order: dict) -> bool:
    """True if this short/cover must be skipped on SATA."""
    if order.get("symbol") != "SATA":
        return False
    return order.get("type", "") in {
        "SHORT_BEST",
        "LIMIT_SHORT",
        "COVER_BEST",
        "LIMIT_COVER",
        "TRAILING_STOP_LIMIT_COVER",
        "HARD_STOP_LIMIT_COVER",
    }


def block_sata_sells(order: dict, pos: dict) -> bool:
    """True if this sell must be skipped (SATA hold-for-dividends). Buys still allowed."""
    if order.get("symbol") != "SATA":
        return False
    otype = order.get("type", "")
    if otype not in {
        "SELL_BEST",
        "MARKET_SELL",
        "LIMIT_SELL",
        "TRAILING_STOP_LIMIT_SELL",
    }:
        return False
    # Explicit Rodney override (e.g. exit overnight SATA redeploy).
    if order.get("allow_sata_sell") or order.get("rodney_override_sata_sell"):
        return False
    if pos.get("no_sell") or pos.get("hold_for_dividends"):
        return True
    return True  # default: never sell SATA under standing policy


def apply_trailing_stop(order: dict, mark: float, position: dict) -> dict:
    """Mutate order/position; return event dict or empty.

    Default fill_at_market=True: when price reverses through the trail stop, sell
    remaining qty at the current mark (Rodney: market on >0.5% reverse).
    """
    if order.get("status") in {"FILLED", "CANCELLED"}:
        return {}
    if order.get("status") == "WAITING_SCALE":
        return {
            "id": order["id"],
            "symbol": order["symbol"],
            "event": "WAITING_SCALE",
            "need_scale_level": order.get("arm_after_scale_level"),
        }
    arm = float(order["arm_price"])
    trail = float(order.get("trail_pct", 0.005))
    fill_at_market = bool(order.get("fill_at_market", True))
    event = {"id": order["id"], "symbol": order["symbol"]}

    def _fill_trail(fill_px: float, *, limit: float | None = None) -> dict:
        qty = float(position["qty"])
        if qty <= 0:
            order["status"] = "CANCELLED"
            event["event"] = "CANCELLED_NO_QTY"
            return event
        proceeds = round(qty * fill_px, 2)
        order["status"] = "FILLED"
        order["fill_price"] = fill_px
        order["fill_qty"] = qty
        event.update(
            {
                "event": "FILLED_LIMIT" if not fill_at_market else "FILLED_MARKET",
                "side": "SELL",
                "limit": limit if limit is not None else fill_px,
                "price": fill_px,
                "qty": qty,
                "proceeds": proceeds,
            }
        )
        position["qty"] = 0.0
        position["cost_basis"] = 0.0
        return event

    if order["status"] == "PENDING_ARM":
        if mark >= arm:
            order["status"] = "ARMED"
            order["high_water"] = mark
            order["stop"] = round(mark * (1 - trail), 4)
            event["event"] = "ARMED"
            event["high_water"] = order["high_water"]
            event["stop"] = order["stop"]
            return event
        event["event"] = "PENDING_ARM"
        return event

    if order["status"] == "ARMED":
        hw = float(order.get("high_water") or mark)
        if mark > hw:
            order["high_water"] = mark
            order["stop"] = round(mark * (1 - trail), 4)
            event["event"] = "TRAILED"
            event["high_water"] = order["high_water"]
            event["stop"] = order["stop"]
            return event
        stop = float(order["stop"])
        if mark <= stop:
            if fill_at_market:
                return _fill_trail(mark, limit=stop)
            # Legacy limit-at-stop path.
            if mark + 1e-9 >= stop:
                return _fill_trail(stop, limit=stop)
            order["status"] = "WORKING_LIMIT"
            order["limit_price"] = stop
            event["event"] = "WORKING_LIMIT"
            event["limit"] = stop
            event["mark"] = mark
            return event
        event["event"] = "ARMED_HOLD"
        event["stop"] = stop
        return event

    if order["status"] == "WORKING_LIMIT":
        limit = float(order["limit_price"])
        if fill_at_market and mark <= float(order.get("stop") or limit) + 1e-9:
            return _fill_trail(mark, limit=limit)
        if mark + 1e-9 >= limit:
            return _fill_trail(limit, limit=limit)
        event["event"] = "WORKING_LIMIT"
        event["limit"] = limit
        return event

    return {}


def apply_trailing_stop_cover(order: dict, mark: float, position: dict) -> dict:
    """Mutate order/position for short trail; cover at market when price reverses up through stop."""
    if order.get("status") in {"FILLED", "CANCELLED"}:
        return {}
    if order.get("status") == "WAITING_SCALE":
        return {
            "id": order["id"],
            "symbol": order["symbol"],
            "event": "WAITING_SCALE",
            "need_scale_level": order.get("arm_after_scale_level"),
        }
    arm = float(order["arm_price"])
    trail = float(order.get("trail_pct", 0.005))
    fill_at_market = bool(order.get("fill_at_market", True))
    event = {"id": order["id"], "symbol": order["symbol"]}

    def _fill_trail_cover(fill_px: float, *, limit: float | None = None) -> dict:
        qty = float(position["qty"])
        if qty <= 0 or position_side(position) != "SHORT":
            order["status"] = "CANCELLED"
            event["event"] = "CANCELLED_NO_QTY"
            return event
        cost = round(qty * fill_px, 2)
        avg = float(position.get("avg_cost") or 0)
        order["status"] = "FILLED"
        order["fill_price"] = fill_px
        order["fill_qty"] = qty
        realized = round((avg - fill_px) * qty, 2)
        clear_position(position)
        event.update(
            {
                "event": "FILLED_LIMIT" if not fill_at_market else "FILLED_MARKET",
                "side": "COVER",
                "limit": limit if limit is not None else fill_px,
                "price": fill_px,
                "qty": qty,
                "cost": cost,
                "realized": realized,
            }
        )
        return event

    if order["status"] == "PENDING_ARM":
        if mark <= arm + 1e-9:
            order["status"] = "ARMED"
            order["low_water"] = mark
            order["stop"] = round(mark * (1 + trail), 4)
            event["event"] = "ARMED"
            event["low_water"] = order["low_water"]
            event["stop"] = order["stop"]
            return event
        event["event"] = "PENDING_ARM"
        return event

    if order["status"] == "ARMED":
        lw = float(order.get("low_water") or mark)
        if mark < lw:
            order["low_water"] = mark
            order["stop"] = round(mark * (1 + trail), 4)
            event["event"] = "TRAILED"
            event["low_water"] = order["low_water"]
            event["stop"] = order["stop"]
            return event
        stop = float(order["stop"])
        if mark >= stop - 1e-9:
            if fill_at_market:
                return _fill_trail_cover(mark, limit=stop)
            if mark <= stop + 1e-9:
                return _fill_trail_cover(stop, limit=stop)
            order["status"] = "WORKING_LIMIT"
            order["limit_price"] = stop
            event["event"] = "WORKING_LIMIT"
            event["limit"] = stop
            event["mark"] = mark
            return event
        event["event"] = "ARMED_HOLD"
        event["stop"] = stop
        return event

    if order["status"] == "WORKING_LIMIT":
        limit = float(order["limit_price"])
        if fill_at_market and mark >= float(order.get("stop") or limit) - 1e-9:
            return _fill_trail_cover(mark, limit=limit)
        if mark <= limit + 1e-9:
            return _fill_trail_cover(limit, limit=limit)
        event["event"] = "WORKING_LIMIT"
        event["limit"] = limit
        return event

    return {}


def apply_buy_sell_order(order: dict, mark: float, position: dict, cash: float) -> tuple[dict, float]:
    """Auto-execute standing paper BUY/SELL orders at best available mark. Returns (event, new_cash)."""
    if order.get("status") in {"FILLED", "CANCELLED"}:
        return {}, cash

    otype = order.get("type", "")
    status = order.get("status", "OPEN")
    event = {"id": order["id"], "symbol": order["symbol"]}

    # Immediate best-price buy (uses current fresh mark as best available print).
    if otype in {"BUY_BEST", "MARKET_BUY"} and status in {"OPEN", "WORKING"}:
        if not assert_side_ok(position, "LONG"):
            event["event"] = "BUY_BLOCKED_SHORT"
            return event, cash
        notional = order.get("notional")
        qty = order.get("qty")
        if notional is not None:
            qty = float(notional) / mark
        else:
            qty = float(qty or 0)
        cost = round(qty * mark, 2)
        if qty <= 0 or cost > cash + 1e-9:
            event["event"] = "BUY_BLOCKED_CASH"
            return event, cash
        # Best buy = lowest valid quote → fill at mark (proxy for best available on this poll).
        prev_qty = float(position["qty"])
        prev_basis = float(position["cost_basis"])
        new_qty = prev_qty + qty
        new_basis = prev_basis + cost
        position["qty"] = new_qty
        position["cost_basis"] = round(new_basis, 2)
        position["avg_cost"] = round(new_basis / new_qty, 6) if new_qty else 0.0
        position.pop("side", None)
        cash = round(cash - cost, 2)
        order["status"] = "FILLED"
        order["fill_price"] = mark
        order["fill_qty"] = qty
        event.update({"event": "FILLED_BUY", "side": "BUY", "qty": qty, "price": mark, "cost": cost})
        return event, cash

    # Limit buy: fill when mark <= limit (best price at or below limit).
    if otype == "LIMIT_BUY" and status in {"OPEN", "WORKING"}:
        if not assert_side_ok(position, "LONG"):
            event["event"] = "BUY_BLOCKED_SHORT"
            return event, cash
        limit = float(order["limit_price"])
        if mark <= limit + 1e-9:
            fill_px = mark  # best (lowest) available at or under limit
            notional = order.get("notional")
            qty = order.get("qty")
            if notional is not None:
                qty = float(notional) / fill_px
            else:
                qty = float(qty or 0)
            cost = round(qty * fill_px, 2)
            if qty <= 0 or cost > cash + 1e-9:
                event["event"] = "BUY_BLOCKED_CASH"
                return event, cash
            prev_qty = float(position["qty"])
            prev_basis = float(position["cost_basis"])
            new_qty = prev_qty + qty
            new_basis = prev_basis + cost
            position["qty"] = new_qty
            position["cost_basis"] = round(new_basis, 2)
            position["avg_cost"] = round(new_basis / new_qty, 6) if new_qty else 0.0
            position.pop("side", None)
            cash = round(cash - cost, 2)
            order["status"] = "FILLED"
            order["fill_price"] = fill_px
            order["fill_qty"] = qty
            event.update(
                {"event": "FILLED_BUY", "side": "BUY", "qty": qty, "price": fill_px, "cost": cost, "limit": limit}
            )
            return event, cash
        event["event"] = "WORKING_BUY"
        event["limit"] = limit
        return event, cash

    # Immediate best-price short.
    if otype in {"SHORT_BEST", "MARKET_SHORT"} and status in {"OPEN", "WORKING"}:
        if not assert_side_ok(position, "SHORT"):
            event["event"] = "SHORT_BLOCKED_LONG"
            return event, cash
        notional = order.get("notional")
        qty = order.get("qty")
        if notional is not None:
            qty = float(notional) / mark
        else:
            qty = float(qty or 0)
        if qty <= 0:
            event["event"] = "SHORT_BLOCKED_QTY"
            return event, cash
        fill_px = mark
        proceeds = round(qty * fill_px, 2)
        prev_qty = float(position["qty"]) if position_side(position) == "SHORT" else 0.0
        prev_basis = float(position["cost_basis"]) if prev_qty > 0 else 0.0
        new_qty = prev_qty + qty
        new_basis = prev_basis + proceeds
        position["qty"] = new_qty
        position["cost_basis"] = round(new_basis, 2)
        position["avg_cost"] = round(new_basis / new_qty, 6) if new_qty else 0.0
        position["side"] = "SHORT"
        cash = round(cash + proceeds, 2)
        order["status"] = "FILLED"
        order["fill_price"] = fill_px
        order["fill_qty"] = qty
        event.update(
            {"event": "FILLED_SHORT", "side": "SHORT", "qty": qty, "price": fill_px, "proceeds": proceeds}
        )
        return event, cash

    # Limit short: fill when mark >= limit (at or above, like sell).
    if otype == "LIMIT_SHORT" and status in {"OPEN", "WORKING"}:
        if not assert_side_ok(position, "SHORT"):
            event["event"] = "SHORT_BLOCKED_LONG"
            return event, cash
        limit = float(order["limit_price"])
        if mark + 1e-9 >= limit:
            fill_px = mark
            notional = order.get("notional")
            qty = order.get("qty")
            if notional is not None:
                qty = float(notional) / fill_px
            else:
                qty = float(qty or 0)
            if qty <= 0:
                event["event"] = "SHORT_BLOCKED_QTY"
                return event, cash
            proceeds = round(qty * fill_px, 2)
            prev_qty = float(position["qty"]) if position_side(position) == "SHORT" else 0.0
            prev_basis = float(position["cost_basis"]) if prev_qty > 0 else 0.0
            new_qty = prev_qty + qty
            new_basis = prev_basis + proceeds
            position["qty"] = new_qty
            position["cost_basis"] = round(new_basis, 2)
            position["avg_cost"] = round(new_basis / new_qty, 6) if new_qty else 0.0
            position["side"] = "SHORT"
            cash = round(cash + proceeds, 2)
            order["status"] = "FILLED"
            order["fill_price"] = fill_px
            order["fill_qty"] = qty
            event.update(
                {
                    "event": "FILLED_SHORT",
                    "side": "SHORT",
                    "qty": qty,
                    "price": fill_px,
                    "proceeds": proceeds,
                    "limit": limit,
                }
            )
            return event, cash
        event["event"] = "WORKING_SHORT"
        event["limit"] = limit
        return event, cash

    # Immediate best-price cover.
    if otype in {"COVER_BEST", "MARKET_COVER"} and status in {"OPEN", "WORKING"}:
        if position_side(position) != "SHORT" or float(position["qty"]) <= 0:
            event["event"] = "COVER_BLOCKED_NOT_SHORT"
            return event, cash
        avail = float(position["qty"])
        if order.get("qty_all"):
            qty = avail
        elif order.get("notional") is not None and order.get("qty") is None:
            qty = float(order["notional"]) / mark
        else:
            qty = float(order.get("qty") or avail)
        if qty <= 0 or qty > avail + 1e-9:
            event["event"] = "COVER_BLOCKED_QTY"
            return event, cash
        fill_px = mark
        cost = round(qty * fill_px, 2)
        if cost > cash + 1e-9:
            event["event"] = "COVER_BLOCKED_CASH"
            return event, cash
        avg = float(position["avg_cost"])
        rem = avail - qty
        position["qty"] = rem
        position["cost_basis"] = round(avg * rem, 2) if rem > 0 else 0.0
        if rem <= 0:
            clear_position(position)
        else:
            position["side"] = "SHORT"
        cash = round(cash - cost, 2)
        order["status"] = "FILLED"
        order["fill_price"] = fill_px
        order["fill_qty"] = qty
        realized = round((avg - fill_px) * qty, 2)
        event.update(
            {
                "event": "FILLED_COVER",
                "side": "COVER",
                "qty": qty,
                "price": fill_px,
                "cost": cost,
                "realized": realized,
            }
        )
        return event, cash

    # Limit cover: fill when mark <= limit (like buy).
    if otype == "LIMIT_COVER" and status in {"OPEN", "WORKING"}:
        if position_side(position) != "SHORT" or float(position["qty"]) <= 0:
            event["event"] = "COVER_BLOCKED_NOT_SHORT"
            return event, cash
        limit = float(order["limit_price"])
        if mark <= limit + 1e-9:
            fill_px = mark
            avail = float(position["qty"])
            if order.get("qty_all"):
                qty = avail
            else:
                qty = float(order.get("qty") or avail)
            if qty <= 0 or qty > avail + 1e-9:
                event["event"] = "COVER_BLOCKED_QTY"
                return event, cash
            cost = round(qty * fill_px, 2)
            if cost > cash + 1e-9:
                event["event"] = "COVER_BLOCKED_CASH"
                return event, cash
            avg = float(position["avg_cost"])
            rem = avail - qty
            position["qty"] = rem
            position["cost_basis"] = round(avg * rem, 2) if rem > 0 else 0.0
            if rem <= 0:
                clear_position(position)
            else:
                position["side"] = "SHORT"
            cash = round(cash - cost, 2)
            order["status"] = "FILLED"
            order["fill_price"] = fill_px
            order["fill_qty"] = qty
            realized = round((avg - fill_px) * qty, 2)
            event.update(
                {
                    "event": "FILLED_COVER",
                    "side": "COVER",
                    "qty": qty,
                    "price": fill_px,
                    "cost": cost,
                    "limit": limit,
                    "realized": realized,
                }
            )
            return event, cash
        event["event"] = "WORKING_COVER"
        event["limit"] = limit
        return event, cash

    # Immediate best-price sell.
    if otype in {"SELL_BEST", "MARKET_SELL"} and status in {"OPEN", "WORKING"}:
        if position_side(position) == "SHORT":
            event["event"] = "SELL_BLOCKED_SHORT"
            return event, cash
        avail = float(position["qty"])
        if order.get("notional") is not None and order.get("qty") is None:
            qty = float(order["notional"]) / mark
        else:
            qty = float(order.get("qty") or avail)
        if qty <= 0 or qty > avail + 1e-9:
            event["event"] = "SELL_BLOCKED_QTY"
            return event, cash
        # Best sell = highest valid quote → fill at mark.
        proceeds = round(qty * mark, 2)
        basis = float(position["cost_basis"])
        avg = float(position["avg_cost"])
        rem = avail - qty
        position["qty"] = rem
        position["cost_basis"] = round(avg * rem, 2) if rem > 0 else 0.0
        if rem <= 0:
            clear_position(position)
        cash = round(cash + proceeds, 2)
        order["status"] = "FILLED"
        order["fill_price"] = mark
        order["fill_qty"] = qty
        event.update(
            {
                "event": "FILLED_SELL",
                "side": "SELL",
                "qty": qty,
                "price": mark,
                "proceeds": proceeds,
                "basis_released": round(basis - float(position["cost_basis"]), 2),
            }
        )
        return event, cash

    # Limit sell: fill when mark >= limit (best price at or above limit).
    if otype == "LIMIT_SELL" and status in {"OPEN", "WORKING"}:
        if position_side(position) == "SHORT":
            event["event"] = "SELL_BLOCKED_SHORT"
            return event, cash
        limit = float(order["limit_price"])
        if mark + 1e-9 >= limit:
            fill_px = mark  # best (highest) available at or over limit
            qty = float(order.get("qty") or position["qty"])
            avail = float(position["qty"])
            if qty <= 0 or qty > avail + 1e-9:
                event["event"] = "SELL_BLOCKED_QTY"
                return event, cash
            proceeds = round(qty * fill_px, 2)
            avg = float(position["avg_cost"])
            rem = avail - qty
            position["qty"] = rem
            position["cost_basis"] = round(avg * rem, 2) if rem > 0 else 0.0
            if rem <= 0:
                clear_position(position)
            cash = round(cash + proceeds, 2)
            order["status"] = "FILLED"
            order["fill_price"] = fill_px
            order["fill_qty"] = qty
            event.update(
                {
                    "event": "FILLED_SELL",
                    "side": "SELL",
                    "qty": qty,
                    "price": fill_px,
                    "proceeds": proceeds,
                    "limit": limit,
                }
            )
            return event, cash
        event["event"] = "WORKING_SELL"
        event["limit"] = limit
        return event, cash

    return {}, cash


def format_fill_email(state: dict, marks: dict, fills: list, now: str) -> str:
    """Plain-text Gmail body: each fill + book balances after. Only call when fills non-empty."""
    lines = [f"John Cloud — PAPER fill(s) {now}", ""]
    for ev in fills:
        side = ev.get("side") or (
            "BUY"
            if ev.get("event") == "FILLED_BUY"
            else "SHORT"
            if ev.get("event") == "FILLED_SHORT"
            else "COVER"
            if ev.get("event") == "FILLED_COVER"
            else "SELL"
        )
        sym = ev.get("symbol", "?")
        qty = float(ev.get("qty") or 0)
        px = float(ev.get("price") or ev.get("limit") or 0)
        oid = ev.get("id", "")
        lines.append(f"{side} {sym} ({oid})")
        lines.append(f"  qty {qty:.4f} @ ${px:.4f}")
        if ev.get("cost") is not None:
            lines.append(f"  cost ${float(ev['cost']):,.2f}")
        if ev.get("proceeds") is not None:
            lines.append(f"  proceeds ${float(ev['proceeds']):,.2f}")
        if ev.get("realized") is not None:
            lines.append(f"  realized ${float(ev['realized']):,.2f}")
        lines.append("")
    cash = float(state.get("cash") or 0)
    div = float(state.get("dividend_cash") or 0)
    lines.append("Balances after:")
    lines.append(f"  Cash ${cash:,.2f}")
    lines.append(f"  Dividend cash ${div:,.4f}")
    equity = cash + div
    for p in state.get("positions") or []:
        qty = float(p.get("qty") or 0)
        if qty <= 0:
            continue
        sym = p["symbol"]
        side = position_side(p)
        avg = float(p.get("avg_cost") or 0)
        basis = float(p.get("cost_basis") or 0)
        mk = marks.get(sym, {}).get("mark")
        if mk is not None:
            if side == "SHORT":
                mv = -qty * float(mk)
                upl = (avg - float(mk)) * qty
                equity += mv
                lines.append(
                    f"  {sym} SHORT: {qty:.4f} sh @ avg ${avg:.4f} | mkt ${mv:,.2f} "
                    f"(mark ${float(mk):.4f}, UPL ${upl:,.2f})"
                )
            else:
                mv = qty * float(mk)
                equity += mv
                lines.append(
                    f"  {sym}: {qty:.4f} sh @ avg ${avg:.4f} | mkt ${mv:,.2f} (mark ${float(mk):.4f})"
                )
        else:
            label = f"{sym} SHORT" if side == "SHORT" else sym
            lines.append(f"  {label}: {qty:.4f} sh @ avg ${avg:.4f} | basis ${basis:,.2f}")
    lines.append(f"  Approx equity ${equity:,.2f}")
    return "\n".join(lines)


def notify_telegram_fill(body: str) -> dict:
    """Send fill + balances to Rodney on Telegram (in addition to Gmail). Never raises."""
    if not (os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip():
        return {"ok": False, "skipped": "no TELEGRAM_BOT_TOKEN"}
    bridge = ROOT / "telegram_bridge.py"
    if not bridge.exists():
        return {"ok": False, "skipped": "no telegram_bridge.py"}
    text = "John Cloud PAPER fill\n\n" + body
    try:
        proc = subprocess.run(
            [sys.executable, str(bridge), "send", text[:3900]],
            cwd=str(ROOT.parent.parent),
            capture_output=True,
            text=True,
            timeout=60,
        )
        return {
            "ok": proc.returncode == 0,
            "exit_code": proc.returncode,
            "stdout": (proc.stdout or "")[:500],
            "stderr": (proc.stderr or "")[:300],
        }
    except Exception as exc:  # noqa: BLE001 — fill path must not abort marks
        return {"ok": False, "error": str(exc)}


def render_md(state: dict, marks: dict) -> str:
    now = state["updated"]
    cash = state["cash"]
    lines = [
        "# Paper portfolio (SIMULATED — not real money)",
        "",
        f"**Updated:** {now}  ",
        "**Base currency:** USD  ",
        f"**Starting cash:** {state['starting_cash']:,.2f}  ",
        f"**Cash:** {cash:,.2f}  ",
        f"**Dividend cash (SATA collected):** {float(state.get('dividend_cash') or 0):,.4f}  ",
        f"**Dividends earned total (running):** {float(state.get('dividends_earned_total') or 0):,.4f}  ",
        "**Mode:** PAPER only — **auto-execute** open buy/sell orders on each poll  ",
        "**Price feed:** Yahoo Finance v8 1m chart (near-live poll; premarket + regular; may lag)  ",
        "**Notify:** Gmail + Telegram on buy/sell fills (with balances) — never on mark/price updates  ",
        "",
        "### Standing fill rule (Rodney)",
        "",
        "- **Buys:** best (lowest) available valid quote.",
        "- **Sells:** best (highest) available valid quote.",
        "- **Trading exits:** default hard **−2%** / arm **+1%** / trail **0.5%** market / scale **⅓@+2%** + **⅓@+5%**. **UXRP:** hard **−3%** / arm **+2%** / trail **0.5%**. **GDXU:** hard **−4.5%** / arm **+3%** / trail **0.5%** / scale **⅓@+3%** + **⅓@+7%**.",
        "- **Income SATA (~dividends sleeve):** no stops / no scale-outs / no sells unless Rodney overrides.",
        "- Open paper orders auto-fill when conditions hit (no manual confirm).",
        "- **Profits → SATA:** realized **trading** profit buys **SATA** at best; **dividend_cash** reinvests daily into SATA (any balance ≥ $1; fractional OK).",
        "- **Hold for daily dividends — do not sell** income SATA unless Rodney overrides.",
        "",
        "**Marks:**",
    ]
    for sym, m in marks.items():
        if m.get("mark") is not None:
            lines.append(f"- {sym}: **${m['mark']:.4f}** ({m.get('source')})")
    lines += [
        "",
        "## Positions",
        "",
        "| Symbol | Side | Qty | Avg cost | Cost basis | Mark | UPL |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for p in state["positions"]:
        sym = p["symbol"]
        qty = float(p["qty"])
        if qty <= 0:
            continue
        side = position_side(p)
        avg = float(p["avg_cost"])
        basis = float(p["cost_basis"])
        mark = float(marks.get(sym, {}).get("mark") or avg)
        if side == "SHORT":
            upl = round((avg - mark) * qty, 2)
        else:
            upl = round(qty * mark - basis, 2)
        lines.append(
            f"| {sym} | {side} | {qty:.4f} | {avg:.4f} | {basis:,.2f} | {mark:.4f} | {upl:,.2f} |"
        )

    lines += ["", "## Open orders (PAPER)", "", "| ID | Symbol | Type | Status | Params |", "| --- | --- | --- | --- | --- |"]
    for o in state["orders"]:
        if o.get("status") in {"FILLED", "CANCELLED"}:
            continue
        params = o.get("params_text") or json.dumps(
            {
                k: o.get(k)
                for k in ("arm_price", "trail_pct", "stop", "high_water", "limit_price", "qty", "notional")
                if o.get(k) is not None
            }
        )
        lines.append(f"| {o['id']} | {o['symbol']} | {o['type']} | **{o['status']}** | {params} |")

    lines += ["", "## Trade log (buys/sells)", ""]
    for t in state.get("trade_log", [])[-12:]:
        lines.append(
            f"- {t.get('time')} **{t.get('side')}** {t.get('symbol')} qty={t.get('qty')} @ ${t.get('price')} → cash ${t.get('cash_after')}"
        )
    if not state.get("trade_log"):
        lines.append("- (none yet)")

    lines += ["", "## Recent events", ""]
    for e in state.get("events", [])[-12:]:
        lines.append(f"- {e}")
    lines += [
        "",
        "## Rules",
        "",
        "- Simulated only. Not advice.",
        "- Poll ≈ every **5 minutes** during **NYSE extended hours only** (Mon–Fri 4:00 AM–8:00 PM ET).",
        "- **Do not email** on price/mark updates — email only when a buy or sell fills.",
        "",
    ]
    return "\n".join(lines)


def in_nyse_extended_hours(now_et: datetime | None = None) -> bool:
    """True Mon–Fri from 4:00 AM through 8:00 PM America/New_York."""
    now_et = now_et or datetime.now(NY_TZ)
    if now_et.weekday() >= 5:  # Sat/Sun
        return False
    t = now_et.time()
    return SESSION_OPEN <= t <= SESSION_CLOSE


def _is_crypto_symbol(symbol: str) -> bool:
    s = str(symbol or "").upper()
    if s in YAHOO_ALIASES or s in YAHOO_ALIASES.values():
        return True
    return s.endswith("-USD") and s not in {"UXRP"}  # UXRP is the 2x XRP ETF, not spot crypto


def open_crypto_symbols(state: dict) -> set[str]:
    """Paper symbols that should keep trading 24/7 (open crypto orders/positions)."""
    out: set[str] = set()
    for o in state.get("orders") or []:
        if o.get("status") in {"OPEN", "WORKING", "ARMED", "WAITING", "PENDING_ARM"} and _is_crypto_symbol(
            o.get("symbol") or ""
        ):
            out.add(str(o["symbol"]).upper())
    for p in state.get("positions") or []:
        if float(p.get("qty") or 0) != 0 and _is_crypto_symbol(p.get("symbol") or ""):
            out.add(str(p["symbol"]).upper())
    return out


def main() -> None:
    force = "--force" in sys.argv
    now_et = datetime.now(NY_TZ)
    crypto_only: set[str] | None = None

    # iMessage text-orders: pull pending from git and apply into local paper-state even off-hours.
    from apply_text_orders import process_pending  # local module beside this file

    text_summary = process_pending()

    if not force and not in_nyse_extended_hours(now_et):
        state_peek = json.loads(STATE_PATH.read_text()) if STATE_PATH.exists() else {}
        crypto_only = open_crypto_symbols(state_peek)
        if not crypto_only:
            summary = {
                "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "skipped": True,
                "reason": "outside_nyse_extended_hours",
                "local_et": now_et.strftime("%Y-%m-%d %H:%M:%S %Z"),
                "window": "Mon–Fri 04:00–20:00 America/New_York (premarket through after-hours)",
                "big_items": [],
                "text_orders": text_summary,
                "note": "No Yahoo poll outside NYSE extended hours; use --force to override. Open crypto orders still poll 24/7.",
            }
            print(json.dumps(summary, indent=2))
            return

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # Fetch core symbols + watchlist always-include + live position/order tickers.
    state_early = json.loads(STATE_PATH.read_text())
    always = ["GDXU", "UXRP", "SATA"]
    pos_syms: list[str] = []
    if crypto_only is not None:
        # Weekend / off-hours: only poll crypto so SOL/BTC limits can fill 24/7.
        live_syms = set(crypto_only)
        for p in state_early.get("positions") or []:
            if float(p.get("qty") or 0) != 0 and _is_crypto_symbol(p.get("symbol") or ""):
                live_syms.add(str(p["symbol"]).upper())
        for o in state_early.get("orders") or []:
            if o.get("status") in {"OPEN", "WORKING", "ARMED", "WAITING", "PENDING_ARM"} and _is_crypto_symbol(
                o.get("symbol") or ""
            ):
                live_syms.add(str(o["symbol"]).upper())
    else:
        live_syms = set(SYMBOLS)
        # Rodney watchlist: always GDXU/UXRP/SATA + any open positions (refreshed each poll).
        for p in state_early.get("positions") or []:
            if float(p.get("qty") or 0) != 0 and p.get("symbol"):
                sym = str(p["symbol"]).upper()
                live_syms.add(sym)
                pos_syms.append(sym)
        for o in state_early.get("orders") or []:
            if o.get("status") in {"OPEN", "WORKING", "ARMED", "WAITING", "PENDING_ARM"} and o.get(
                "symbol"
            ):
                live_syms.add(str(o["symbol"]).upper())
        live_syms.update(always)
        if WATCHLIST_PATH.exists():
            try:
                wl = json.loads(WATCHLIST_PATH.read_text())
                always = [str(s).upper() for s in (wl.get("always_include") or always)]
                live_syms.update(always)
                live_syms.update(str(s).upper() for s in (wl.get("symbols") or []))
            except Exception:
                pass
        # Keep watchlist.json in sync with open positions each poll.
        watch_syms = list(dict.fromkeys(always + sorted(set(pos_syms))))
        WATCHLIST_PATH.write_text(
            json.dumps(
                {
                    "updated": now,
                    "always_include": always,
                    "symbols": watch_syms,
                    "open_position_symbols": sorted(set(pos_syms)),
                    "monitor": {
                        "interval_seconds": 300,
                        "session": "NYSE extended hours Mon–Fri 04:00–20:00 America/New_York; crypto orders 24/7",
                        "via": "telegram-keepalive-300s + mark_to_market.py",
                    },
                },
                indent=2,
            )
            + "\n"
        )
    marks = {s: fetch_yahoo(s) for s in sorted(live_syms)}
    MARKS_PATH.write_text(json.dumps({"updated": now, "marks": marks}, indent=2) + "\n")

    # Re-load after text apply so newly queued OPEN orders are visible this poll.
    state = load_state()
    state["updated"] = now
    state["auto_execute"] = True
    events = []
    fills = []  # only buy/sell fills — email-worthy

    evaluate_conditional_orders(state, marks, now_et, events, now)

    pos_by_sym = {p["symbol"]: p for p in state["positions"]}
    cash = float(state["cash"])

    credit_sata_dividends(state, now, events)
    sata_mark_early = _mark_price(marks, "SATA")
    rules_early = state.get("standing_rules") or {}
    # Rodney 2026-12-15: dividend→SATA (≥1 share) is not blocked by the trading-cash floor.
    cash = round(cash + try_reinvest_dividend_cash(state, sata_mark_early, events, now), 2)

    for order in state["orders"]:
        if order.get("status") in {"FILLED", "CANCELLED"}:
            continue
        sym = order["symbol"]
        quote = marks.get(sym, {})
        mark = quote.get("mark")
        if mark is None:
            continue

        otype = order.get("type", "")

        # Stops stay blocked on stale quotes. Directed best-price buys/sells may use latest mark.
        allow_on_stale = {
            "BUY_BEST",
            "MARKET_BUY",
            "LIMIT_BUY",
            "SELL_BEST",
            "MARKET_SELL",
            "LIMIT_SELL",
            "SHORT_BEST",
            "MARKET_SHORT",
            "LIMIT_SHORT",
            "COVER_BEST",
            "MARKET_COVER",
            "LIMIT_COVER",
        }
        if not quote.get("fresh", True) and otype not in allow_on_stale:
            events.append(
                f"{now} {sym} STALE_QUOTE age={quote.get('quote_age_sec')}s mark={mark} — order logic skipped"
            )
            continue

        if otype == "HARD_STOP_LIMIT_SELL":
            pos = ensure_position(pos_by_sym, state, sym)
            if float(pos["qty"]) <= 0:
                order["status"] = "CANCELLED"
                continue
            if block_sata_sells(order, pos):
                events.append(f"{now} {sym} SELL blocked — hold for dividends")
                order["status"] = "CANCELLED"
                continue
            qty_before = float(pos.get("qty") or 0)
            basis_before = float(pos.get("cost_basis") or 0)
            ev = apply_hard_stop_limit(order, float(mark), pos)
            if not ev:
                continue
            msg = f"{now} {sym} mark={mark:.4f} {ev}"
            events.append(msg)
            if ev.get("event") in FILL_EVENTS:
                fills.append(ev)
                cash = round(cash + float(ev["proceeds"]), 2)
                state.setdefault("trade_log", []).append(
                    {
                        "time": now,
                        "side": "SELL_LIMIT",
                        "symbol": sym,
                        "qty": ev["qty"],
                        "price": ev["limit"],
                        "cash_after": cash,
                        "rationale": f"Hard stop-limit {order['id']} auto-filled",
                    }
                )
                avg_before = basis_before / qty_before if qty_before else 0
                realized = round(float(ev["proceeds"]) - avg_before * float(ev["qty"]), 2)
                ev["realized"] = realized
                if try_exit_redeploy(state, sym, pos, cash, events, now):
                    pass
                elif realized > 0:
                    cash = round(cash + queue_sata_profit_buy(state, realized, events, now), 2)
                cancel_entry_group(
                    state, order.get("entry_group", ""), events, now, except_ids={order["id"]}
                )
            continue

        if otype == "TRAILING_STOP_LIMIT_SELL":
            pos = ensure_position(pos_by_sym, state, sym)
            if float(pos["qty"]) <= 0:
                continue
            if block_sata_sells(order, pos):
                events.append(f"{now} {sym} SELL blocked — hold for dividends")
                order["status"] = "CANCELLED"
                continue
            # UXRP/GDXU: trail waits until 2nd scale-out fills, then arms at mark.
            if order.get("status") == "WAITING_SCALE":
                need = order.get("arm_after_scale_level")
                if need is not None and scale_out_filled(
                    state, order.get("entry_group", ""), int(need)
                ):
                    arm_trail_after_scale(
                        state, order.get("entry_group", ""), float(mark), events, now
                    )
                else:
                    continue
            qty_before = float(pos.get("qty") or 0)
            basis_before = float(pos.get("cost_basis") or 0)
            ev = apply_trailing_stop(order, float(mark), pos)
            if not ev:
                continue
            if ev.get("event") == "WAITING_SCALE":
                continue
            msg = f"{now} {sym} mark={mark:.4f} {ev}"
            events.append(msg)
            if ev.get("event") == "ARMED":
                # Drop hard invalidation once trail is live.
                for o in state["orders"]:
                    if (
                        o.get("entry_group") == order.get("entry_group")
                        and o.get("type") == "HARD_STOP_LIMIT_SELL"
                        and o.get("cancel_when_trail_armed")
                        and o.get("status") not in {"FILLED", "CANCELLED"}
                    ):
                        o["status"] = "CANCELLED"
                        events.append(
                            f"{now} cancelled {o['id']} — trail {order['id']} ARMED"
                        )
            if ev.get("event") in FILL_EVENTS:
                fills.append(ev)
                cash = round(cash + float(ev["proceeds"]), 2)
                state.setdefault("trade_log", []).append(
                    {
                        "time": now,
                        "side": "SELL_LIMIT" if ev.get("event") == "FILLED_LIMIT" else "SELL_MARKET",
                        "symbol": sym,
                        "qty": ev["qty"],
                        "price": float(ev.get("price") or ev.get("limit")),
                        "cash_after": cash,
                        "rationale": f"Trailing stop {order['id']} auto-filled",
                    }
                )
                avg_before = basis_before / qty_before if qty_before else 0
                realized = round(float(ev["proceeds"]) - avg_before * float(ev["qty"]), 2)
                ev["realized"] = realized
                if try_exit_redeploy(state, sym, pos, cash, events, now):
                    pass
                elif realized > 0:
                    cash = round(cash + queue_sata_profit_buy(state, realized, events, now), 2)
                cancel_entry_group(
                    state, order.get("entry_group", ""), events, now, except_ids={order["id"]}
                )
            continue

        if otype == "HARD_STOP_LIMIT_COVER":
            pos = ensure_position(pos_by_sym, state, sym)
            if float(pos["qty"]) <= 0 or position_side(pos) != "SHORT":
                order["status"] = "CANCELLED"
                continue
            if block_sata_short_covers(order):
                events.append(f"{now} {sym} COVER blocked — hold for dividends")
                order["status"] = "CANCELLED"
                continue
            qty_before = float(pos.get("qty") or 0)
            avg_before = float(pos.get("avg_cost") or 0)
            ev = apply_hard_stop_limit_cover(order, float(mark), pos)
            if not ev:
                continue
            msg = f"{now} {sym} mark={mark:.4f} {ev}"
            events.append(msg)
            if ev.get("event") in FILL_EVENTS:
                fills.append(ev)
                cash = round(cash - float(ev["cost"]), 2)
                state.setdefault("trade_log", []).append(
                    {
                        "time": now,
                        "side": "COVER_LIMIT",
                        "symbol": sym,
                        "qty": ev["qty"],
                        "price": ev["limit"],
                        "cash_after": cash,
                        "rationale": f"Hard stop-limit cover {order['id']} auto-filled",
                    }
                )
                realized = float(ev.get("realized") or round((avg_before - float(ev["price"])) * float(ev["qty"]), 2))
                ev["realized"] = realized
                if realized > 0:
                    cash = round(cash + queue_sata_profit_buy(state, realized, events, now), 2)
                cancel_entry_group(
                    state, order.get("entry_group", ""), events, now, except_ids={order["id"]}
                )
            continue

        if otype == "TRAILING_STOP_LIMIT_COVER":
            pos = ensure_position(pos_by_sym, state, sym)
            if float(pos["qty"]) <= 0 or position_side(pos) != "SHORT":
                continue
            if block_sata_short_covers(order):
                events.append(f"{now} {sym} COVER blocked — hold for dividends")
                order["status"] = "CANCELLED"
                continue
            if order.get("status") == "WAITING_SCALE":
                need = order.get("arm_after_scale_level")
                if need is not None and scale_out_filled(
                    state, order.get("entry_group", ""), int(need)
                ):
                    arm_trail_after_scale(
                        state, order.get("entry_group", ""), float(mark), events, now
                    )
                else:
                    continue
            qty_before = float(pos.get("qty") or 0)
            avg_before = float(pos.get("avg_cost") or 0)
            ev = apply_trailing_stop_cover(order, float(mark), pos)
            if not ev:
                continue
            if ev.get("event") == "WAITING_SCALE":
                continue
            msg = f"{now} {sym} mark={mark:.4f} {ev}"
            events.append(msg)
            if ev.get("event") == "ARMED":
                for o in state["orders"]:
                    if (
                        o.get("entry_group") == order.get("entry_group")
                        and o.get("type") == "HARD_STOP_LIMIT_COVER"
                        and o.get("cancel_when_trail_armed")
                        and o.get("status") not in {"FILLED", "CANCELLED"}
                    ):
                        o["status"] = "CANCELLED"
                        events.append(
                            f"{now} cancelled {o['id']} — trail {order['id']} ARMED"
                        )
            if ev.get("event") in FILL_EVENTS:
                fills.append(ev)
                cash = round(cash - float(ev["cost"]), 2)
                state.setdefault("trade_log", []).append(
                    {
                        "time": now,
                        "side": "COVER_LIMIT" if ev.get("event") == "FILLED_LIMIT" else "COVER_MARKET",
                        "symbol": sym,
                        "qty": ev["qty"],
                        "price": float(ev.get("price") or ev.get("limit")),
                        "cash_after": cash,
                        "rationale": f"Trailing stop cover {order['id']} auto-filled",
                    }
                )
                realized = float(ev.get("realized") or round((avg_before - float(ev["price"])) * float(ev["qty"]), 2))
                ev["realized"] = realized
                if realized > 0:
                    cash = round(cash + queue_sata_profit_buy(state, realized, events, now), 2)
                cancel_entry_group(
                    state, order.get("entry_group", ""), events, now, except_ids={order["id"]}
                )
            continue

        if otype in {
            "BUY_BEST",
            "MARKET_BUY",
            "LIMIT_BUY",
            "SELL_BEST",
            "MARKET_SELL",
            "LIMIT_SELL",
            "SHORT_BEST",
            "MARKET_SHORT",
            "LIMIT_SHORT",
            "COVER_BEST",
            "MARKET_COVER",
            "LIMIT_COVER",
        }:
            pos = ensure_position(pos_by_sym, state, sym)
            if block_sata_short_covers(order):
                events.append(f"{now} {sym} SHORT/COVER blocked — hold for dividends")
                order["status"] = "CANCELLED"
                continue
            if block_sata_sells(order, pos):
                events.append(f"{now} {sym} SELL blocked — hold for dividends")
                order["status"] = "CANCELLED"
                continue
            basis_before = float(pos.get("cost_basis") or 0)
            qty_before = float(pos.get("qty") or 0)
            ev, cash = apply_buy_sell_order(order, float(mark), pos, cash)
            if not ev:
                continue
            msg = f"{now} {sym} mark={mark:.4f} {ev}"
            events.append(msg)
            if ev.get("event") in FILL_EVENTS:
                fills.append(ev)
                if ev["event"] == "FILLED_BUY":
                    side = "BUY"
                elif ev["event"] == "FILLED_SHORT":
                    side = "SHORT"
                elif ev["event"] == "FILLED_COVER":
                    side = "COVER"
                else:
                    side = "SELL"
                fill_px = float(ev.get("price") or ev.get("limit"))
                state.setdefault("trade_log", []).append(
                    {
                        "time": now,
                        "side": side,
                        "symbol": sym,
                        "qty": ev["qty"],
                        "price": fill_px,
                        "cash_after": cash,
                        "rationale": f"{otype} {order['id']} auto-filled at best available",
                    }
                )
                if ev.get("event") == "FILLED_BUY" and sym == "SATA":
                    pos["hold_for_dividends"] = True
                    pos["no_sell"] = True
                    purpose = order.get("purpose", "")
                    if purpose == "DIVIDEND_REINVEST":
                        rationale = f"Dividend reinvest→SATA {order['id']} auto-filled; hold for dividends"
                    elif purpose == "PROFIT_TO_SATA":
                        rationale = f"Profit→SATA {order['id']} auto-filled; hold for dividends"
                    else:
                        rationale = f"{otype} {order['id']} auto-filled at best available; hold for dividends"
                    state["trade_log"][-1]["rationale"] = rationale
                if ev.get("event") == "FILLED_SELL":
                    # Approx realized on partial/full: use avg cost × qty sold
                    avg_before = basis_before / qty_before if qty_before else 0
                    realized = round(float(ev["proceeds"]) - avg_before * float(ev["qty"]), 2)
                    ev["realized"] = realized
                    # Skip profit→SATA on explicit redeploy exits (cash needed for other buys).
                    if (
                        not order.get("skip_profit_to_sata")
                        and order.get("purpose") != "OVERNIGHT_REDEPLOY"
                        and try_exit_redeploy(state, sym, pos, cash, events, now)
                    ):
                        pass
                    elif (
                        realized > 0
                        and not order.get("skip_profit_to_sata")
                        and order.get("purpose") != "OVERNIGHT_REDEPLOY"
                    ):
                        cash = round(cash + queue_sata_profit_buy(state, realized, events, now), 2)
                if ev.get("event") == "FILLED_COVER":
                    realized = float(ev.get("realized") or 0)
                    if (
                        realized > 0
                        and not order.get("skip_profit_to_sata")
                        and order.get("purpose") != "OVERNIGHT_REDEPLOY"
                    ):
                        cash = round(cash + queue_sata_profit_buy(state, realized, events, now), 2)
                # Trading exits: hard −2% until arm; +1% arm / 0.5% trail market; ⅓@+2% + ⅓@+5%.
                if (
                    ev.get("event") == "FILLED_BUY"
                    and order.get("attach_trailing_stop", False)
                    and sym != "SATA"
                ):
                    attach_trading_exits(
                        state, order, sym, fill_px, float(ev["qty"]), events, now
                    )
                if (
                    ev.get("event") == "FILLED_SHORT"
                    and order.get("attach_trailing_stop", False)
                    and sym != "SATA"
                ):
                    attach_trading_exits_short(
                        state, order, sym, fill_px, float(ev["qty"]), events, now
                    )
                # Scale-out partial: leave trail/hard on remaining qty (hard cancels when trail arms).
                if ev.get("event") == "FILLED_SELL" and order.get("purpose") == "SCALE_OUT":
                    lvl = int(order.get("scale_level") or 0)
                    # After 1st scale: raise hard stop to entry (breakeven).
                    raise_hard_stop_after_scale(
                        state, order.get("entry_group", ""), lvl, events, now
                    )
                    # After 2nd scale-out, arm remainder trail at current mark (0.5% HWM).
                    arm_trail_after_scale(
                        state, order.get("entry_group", ""), float(mark), events, now
                    )
                    if float(pos.get("qty") or 0) <= 0:
                        cancel_entry_group(
                            state,
                            order.get("entry_group", ""),
                            events,
                            now,
                            except_ids={order["id"]},
                        )
                if ev.get("event") == "FILLED_COVER" and order.get("purpose") == "SCALE_OUT":
                    lvl = int(order.get("scale_level") or 0)
                    raise_hard_stop_after_scale(
                        state, order.get("entry_group", ""), lvl, events, now
                    )
                    arm_trail_after_scale(
                        state, order.get("entry_group", ""), float(mark), events, now
                    )
                    if float(pos.get("qty") or 0) <= 0:
                        cancel_entry_group(
                            state,
                            order.get("entry_group", ""),
                            events,
                            now,
                            except_ids={order["id"]},
                        )
                # Discretionary full/partial sell/cover that flats the symbol: drop orphan exits.
                elif ev.get("event") in {"FILLED_SELL", "FILLED_COVER"} and float(pos.get("qty") or 0) <= 0:
                    cancel_symbol_exits(
                        state, sym, events, now, except_ids={order["id"]}
                    )

    # If profit buys were queued mid-loop, process SATA BUY_BEST once more this poll.
    for order in state["orders"]:
        if order.get("status") in {"FILLED", "CANCELLED"}:
            continue
        if not (order.get("symbol") == "SATA" and order.get("type") == "BUY_BEST"):
            continue
        quote = marks.get("SATA", {})
        mark = quote.get("mark")
        if mark is None or not quote.get("fresh", True):
            continue
        pos = ensure_position(pos_by_sym, state, "SATA")
        ev, cash = apply_buy_sell_order(order, float(mark), pos, cash)
        if not ev:
            continue
        events.append(f"{now} SATA mark={mark:.4f} {ev}")
        if ev.get("event") in FILL_EVENTS:
            fills.append(ev)
            pos["hold_for_dividends"] = True
            pos["no_sell"] = True
            fill_px = float(ev.get("price") or mark)
            purpose = order.get("purpose", "")
            if purpose == "DIVIDEND_REINVEST":
                rationale = f"Dividend reinvest→SATA {order['id']} auto-filled; hold for dividends"
            elif purpose == "PROFIT_TO_SATA":
                rationale = f"Profit→SATA {order['id']} auto-filled; hold for dividends"
            else:
                rationale = f"SATA {order['id']} auto-filled at best available; hold for dividends"
            state.setdefault("trade_log", []).append(
                {
                    "time": now,
                    "side": "BUY",
                    "symbol": "SATA",
                    "qty": ev["qty"],
                    "price": fill_px,
                    "cash_after": cash,
                    "rationale": rationale,
                }
            )

    # After a trading loss, sell SATA so the original trade cost returns to cash.
    sata_mark_floor = _mark_price(marks, "SATA")
    maybe_queue_loss_topoff_sata_sell(state, sata_mark_floor, events, now, fills=fills)
    for order in state["orders"]:
        if order.get("status") in {"FILLED", "CANCELLED"}:
            continue
        if not (
            order.get("symbol") == "SATA"
            and order.get("type") == "SELL_BEST"
            and order.get("purpose") == "CASH_FLOOR"
        ):
            continue
        mark = _mark_price(marks, "SATA")
        if mark is None:
            continue
        pos = ensure_position(pos_by_sym, state, "SATA")
        if block_sata_sells(order, pos):
            events.append(f"{now} SATA cash-floor SELL blocked — hold for dividends")
            order["status"] = "CANCELLED"
            continue
        basis_before = float(pos.get("cost_basis") or 0)
        qty_before = float(pos.get("qty") or 0)
        ev, cash = apply_buy_sell_order(order, float(mark), pos, cash)
        if not ev:
            continue
        events.append(f"{now} SATA mark={mark:.4f} {ev}")
        if ev.get("event") in FILL_EVENTS:
            fills.append(ev)
            fill_px = float(ev.get("price") or mark)
            state.setdefault("trade_log", []).append(
                {
                    "time": now,
                    "side": "SELL",
                    "symbol": "SATA",
                    "qty": ev["qty"],
                    "price": fill_px,
                    "cash_after": cash,
                    "rationale": f"Cash floor→SATA sell {order['id']} auto-filled",
                }
            )
            # skip_profit_to_sata is set on CASH_FLOOR orders; keep explicit.
            _ = basis_before, qty_before

    state["cash"] = cash

    for p in state["positions"]:
        qty = float(p["qty"])
        if qty <= 0:
            continue
        mark = marks.get(p["symbol"], {}).get("mark")
        if mark is None:
            continue
        basis = float(p["cost_basis"])
        if position_side(p) == "SHORT":
            upl_pct = ((float(p.get("avg_cost") or 0) - mark) * qty) / basis * 100 if basis else 0
        else:
            upl_pct = (qty * mark - basis) / basis * 100 if basis else 0
        p["last_upl_pct"] = round(upl_pct, 2)
        # Marks / UPL are never email-worthy.

    state.setdefault("events", [])
    state["events"].extend(events[-20:])
    state["events"] = state["events"][-50:]
    STATE_PATH.write_text(json.dumps(state, indent=2) + "\n")
    PORTFOLIO_MD.write_text(render_md(state, marks))

    summary = {
        "updated": now,
        "marks": {k: v.get("mark") for k, v in marks.items()},
        "cash": state["cash"],
        "dividend_cash": state.get("dividend_cash", 0),
        "dividends_earned_total": state.get("dividends_earned_total", 0),
        "big_items": fills,  # buy/sell fills only; empty ⇒ no email
        "text_orders": text_summary,
        "events_tail": events[-5:],
        "note": "Never email on mark updates; email only if big_items non-empty",
    }
    if fills:
        summary["fill_email_to"] = "regiaemanagementllc@gmail.com"
        summary["fill_email_subject"] = "PAPER fill — balances after trade"
        body = format_fill_email(state, marks, fills, now)
        summary["fill_email_body"] = body
        # Rodney 2026-10-02: also Telegram on fills (keep Gmail).
        summary["telegram_fill"] = notify_telegram_fill(body)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
