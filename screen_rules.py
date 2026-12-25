"""Codable approximations of the locked VCP, Qullamaggie, and High Tight Flag rules.

These are screen rules, not a promise that a discretionary chart review would agree.

Distance to the 52-week high is the near-high gate. All-time high is not.
High Tight Flag means a pole plus a short flag, not a higher-time-frame filter.
There is no 6-month performance ceiling.
"""

from __future__ import annotations

import datetime
import math
from zoneinfo import ZoneInfo

import pandas as pd


class ScanError(RuntimeError):
    """The scan cannot support a board that should be published."""


ADR_MIN_PCT = 4.0
MIN_PRICE = 5.0
ADV_MIN_DOLLARS = 3_000_000
# Options book: no small or penny names. Missing market cap fails closed.
MIN_MARKET_CAP = 5_000_000_000
MIN_LIQUID_UNIVERSE = 200
MIN_BOARD_SIZE = 10
EM_DASH = '—'
EARNINGS_HOLD_DAYS = 28
EXTENSION_STRETCH_PCT = 40.0
EMA_NEAR_PCT = 1.5
TRADABLE_MIN_VOLUME = 1_000
TRADABLE_MIN_OI = 5_000
TRADABLE_MAX_SPREAD_PCT = 8.0
NY_TZ = ZoneInfo('America/New_York')

# Regular NYSE holidays. Session-age checks skip weekends and these dates.
US_MARKET_HOLIDAYS = {
    datetime.date(2025, 1, 1), datetime.date(2025, 1, 9), datetime.date(2025, 1, 20),
    datetime.date(2025, 2, 17), datetime.date(2025, 4, 18), datetime.date(2025, 5, 26),
    datetime.date(2025, 6, 19), datetime.date(2025, 7, 4), datetime.date(2025, 9, 1),
    datetime.date(2025, 11, 27), datetime.date(2025, 12, 25),
    datetime.date(2026, 1, 1), datetime.date(2026, 1, 19), datetime.date(2026, 2, 16),
    datetime.date(2026, 4, 3), datetime.date(2026, 5, 25), datetime.date(2026, 6, 19),
    datetime.date(2026, 7, 3), datetime.date(2026, 9, 7), datetime.date(2026, 11, 26),
    datetime.date(2026, 12, 25),
    datetime.date(2027, 1, 1), datetime.date(2027, 1, 18), datetime.date(2027, 2, 15),
    datetime.date(2027, 3, 26), datetime.date(2027, 5, 31), datetime.date(2027, 6, 18),
    datetime.date(2027, 7, 5), datetime.date(2027, 9, 6), datetime.date(2027, 11, 25),
    datetime.date(2027, 12, 24),
}

# VCP is the Minervini trend template plus contraction / volume dry-up.
# Earnings, EPS, and institutional sponsorship (the rest of SEPA) are out of v1.
VCP_MAX_DIST_52W = 25.0
VCP_MIN_ABOVE_LOW_PCT = 30.0
VCP_MIN_RS_PERCENTILE = 70.0
VCP_DRYUP_RATIO = 0.80
VCP_RANGE_TIGHTEN = 0.85
SMA200_SLOPE_SESSIONS = 21

# Qullamaggie leadership is a universe percentile, not a fixed percent return.
QL_MAX_DIST_52W = 15.0
QL_TOP_PERCENT = 5.0
QL_PERCENTILE_MIN = 100.0 - QL_TOP_PERCENT
QL_NEAR_MA_PCT = 0.05
QL_MAX_RANGE_15D = 15.0
QL_RANGE_WIDEN = 1.15

# High Tight Flag geometry. The pole floor is 80%, softer than the classical double.
HTF_POLE_MIN_PCT = 80.0
HTF_POLE_MIN_DAYS = 20
HTF_POLE_MAX_DAYS = 40
HTF_FLAG_MIN_DAYS = 10
HTF_FLAG_MAX_DAYS = 30
HTF_MAX_DRAWDOWN_PCT = 25.0
HTF_MAX_DIST_52W = 30.0
HTF_MAX_FLAG_VOL_RATIO = 0.85
HTF_NEAR_MA_PCT = 0.08
# Loose retrieval floors so history is not downloaded for the whole market.
# They are not the pattern definition and they have no upper bound.
HTF_COARSE_MIN_PERF_1M = 15.0
HTF_COARSE_MIN_PERF_3M = 25.0
HTF_COARSE_MIN_PERF_6M = 40.0

NEAR_52W_MAX_DIST = 0.1

# IBD-style weights approximated with the horizons TradingView actually returns.
# 9-month performance is not a scanner field, so 12-month stands in for the two oldest quarters.
RS_WEIGHTS = (0.20, 0.40, 0.20, 0.20)  # 1M, 3M, 6M, 12M
QL_WEIGHTS = (0.45, 0.35, 0.20)  # 1M, 3M, 6M


def num(value, default=None):
    try:
        if value is None:
            return default
        out = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(out):
        return default
    return out


def adv_dollars(close, average_share_volume):
    price = num(close)
    shares = num(average_share_volume)
    if price is None or shares is None or price <= 0 or shares <= 0:
        return None
    return price * shares


def passes_market_cap(market_cap):
    cap = num(market_cap)
    return cap is not None and cap >= MIN_MARKET_CAP


def passes_liquidity(close, average_share_volume, market_cap):
    price = num(close)
    dollar = adv_dollars(close, average_share_volume)
    return (
        price is not None
        and price >= MIN_PRICE
        and dollar is not None
        and dollar >= ADV_MIN_DOLLARS
        and passes_market_cap(market_cap)
    )


def market_cap_ok(df):
    """True only where market_cap_basic is present and at least the hard floor."""
    if df is None or 'market_cap_basic' not in getattr(df, 'columns', []):
        return pd.Series(False, index=getattr(df, 'index', None))
    cap = pd.to_numeric(df['market_cap_basic'], errors='coerce')
    return cap.ge(MIN_MARKET_CAP).fillna(False)


def dist_from_high_pct(close, high):
    price = num(close)
    peak = num(high)
    if price is None or peak is None or price <= 0 or peak <= 0:
        return None
    return (peak - price) / peak * 100.0


def is_near_52w_high(close, high_52w, max_dist=NEAR_52W_MAX_DIST):
    dist = dist_from_high_pct(close, high_52w)
    return dist is not None and dist <= max_dist


def _mean(values):
    values = [v for v in values if v is not None]
    if not values:
        return None
    return sum(values) / len(values)


def _range_pct(bars):
    if not bars:
        return None
    close = num(bars[-1].get('close'))
    if close is None or close <= 0:
        return None
    highs = [num(bar.get('high')) for bar in bars]
    lows = [num(bar.get('low')) for bar in bars]
    if any(v is None for v in highs + lows):
        return None
    return (max(highs) - min(lows)) / close * 100.0


def sma200_is_rising(bars, lookback=SMA200_SLOPE_SESSIONS):
    """True when the 200-session average is higher than it was `lookback` sessions ago."""
    closes = [num(bar.get('close')) for bar in bars or []]
    if any(v is None for v in closes):
        closes = [v for v in closes if v is not None]
    if len(closes) < 200 + lookback:
        return None
    now = sum(closes[-200:]) / 200.0
    prev = sum(closes[-(200 + lookback):-lookback]) / 200.0
    return now > prev


def contraction_stats(bars):
    """Last three 10-session blocks. Passes only when range contracts and volume dries up."""
    empty = {
        'passes': False,
        'score': 0,
        'range_1': None,
        'range_2': None,
        'range_3': None,
        'dryup_ratio': None,
        'note': 'not enough daily bars for contraction',
    }
    if not bars or len(bars) < 30:
        return empty
    block_1 = bars[-30:-20]
    block_2 = bars[-20:-10]
    block_3 = bars[-10:]
    range_1 = _range_pct(block_1)
    range_2 = _range_pct(block_2)
    range_3 = _range_pct(block_3)
    recent_vol = _mean([num(bar.get('volume'), 0.0) for bar in block_3])
    prior_vol = _mean([num(bar.get('volume'), 0.0) for bar in bars[-30:-10]])
    dryup_ratio = (recent_vol / prior_vol) if prior_vol else None
    tighter = (
        range_1 is not None
        and range_3 is not None
        and range_1 > 0
        and range_3 <= (VCP_RANGE_TIGHTEN * range_1) + 1e-9
    )
    dry = dryup_ratio is not None and dryup_ratio <= VCP_DRYUP_RATIO
    score = 0
    if None not in (range_1, range_2, range_3) and range_1 > range_2 > range_3:
        score += 40
    elif tighter:
        score += 25
    if dry:
        score += 35
    high = max(num(bar.get('high'), 0.0) for bar in block_3)
    low = min(num(bar.get('low'), 0.0) for bar in block_3)
    last = num(block_3[-1].get('close'), 0.0)
    if high > low and last >= low + 0.5 * (high - low):
        score += 10
    passes = bool(tighter and dry)
    note = (
        f"10-session ranges {range_1:.1f}% / {range_2:.1f}% / {range_3:.1f}% (older to newer); "
        f"10d volume / prior 20d = {dryup_ratio:.2f}"
        if None not in (range_1, range_2, range_3, dryup_ratio)
        else 'contraction inputs missing'
    )
    return {
        'passes': passes,
        'score': score,
        'range_1': range_1,
        'range_2': range_2,
        'range_3': range_3,
        'dryup_ratio': dryup_ratio,
        'note': note,
    }


def _row_num(row, key):
    try:
        return num(row.get(key))
    except Exception:
        return None


def _flag(row, key):
    try:
        value = row.get(key)
    except Exception:
        return False
    if value is None:
        return False
    try:
        if pd.isna(value):
            return False
    except Exception:
        pass
    return bool(value)


def trend_template_checks(row):
    close = _row_num(row, 'close')
    sma50 = _row_num(row, 'SMA50')
    sma150 = _row_num(row, 'SMA150')
    sma200 = _row_num(row, 'SMA200')
    high_52 = _row_num(row, 'price_52_week_high')
    low_52 = _row_num(row, 'price_52_week_low')
    dist = _row_num(row, 'dist_52w')
    if dist is None:
        dist = dist_from_high_pct(close, high_52)
    rs_pct = _row_num(row, 'rs_pct')
    checks = {
        'sma_stack': None not in (close, sma50, sma150, sma200) and sma200 > 0 and close > sma50 > sma150 > sma200,
        'above_sma150': None not in (close, sma150) and close > sma150,
        'above_sma200': None not in (close, sma200) and close > sma200,
        'above_52w_low_30': (
            None not in (close, low_52) and low_52 > 0 and close >= low_52 * (1 + VCP_MIN_ABOVE_LOW_PCT / 100.0)
        ),
        'within_25_of_52w_high': dist is not None and dist <= VCP_MAX_DIST_52W,
        'rs_proxy_70': rs_pct is not None and rs_pct >= VCP_MIN_RS_PERCENTILE,
    }
    return checks


def evaluate_vcp(row, bars):
    checks = trend_template_checks(row)
    slope = sma200_is_rising(bars or [])
    checks['sma200_rising'] = slope is True
    checks['market_cap'] = passes_market_cap(_row_num(row, 'market_cap_basic'))
    contraction = contraction_stats(bars or [])
    passes = all(checks.values()) and contraction['passes']
    failed = [name for name, ok in checks.items() if not ok]
    if not contraction['passes']:
        failed.append('contraction_dryup')
    rs_pct = _row_num(row, 'rs_pct')
    dist = _row_num(row, 'dist_52w')
    note = (
        "VCP = trend template + contraction/dry-up, not SEPA earnings. "
        f"RS proxy {rs_pct:.0f}. Dist 52W {dist:.1f}%. {contraction['note']}. "
        "SMA200 slope uses daily bars."
        if rs_pct is not None and dist is not None
        else "VCP = trend template + contraction/dry-up, not SEPA earnings."
    )
    if not passes:
        note += " Failed: " + ", ".join(failed) + "."
    return {'passes': passes, 'note': note, 'checks': checks, 'score': contraction['score']}


def _sma(closes, end, window):
    if end < window:
        return None
    chunk = closes[end - window:end]
    if len(chunk) < window or any(v is None for v in chunk):
        return None
    return sum(chunk) / float(window)


def evaluate_ql(row, bars):
    dist = _row_num(row, 'dist_52w')
    ql_pct = _row_num(row, 'ql_pct')
    adr_ok = _flag(row, 'adr_ok')
    liquid = _flag(row, 'liquid')
    reasons = []
    if not liquid:
        reasons.append('liquidity')
    if not passes_market_cap(_row_num(row, 'market_cap_basic')):
        reasons.append('market_cap')
    if not adr_ok:
        reasons.append('adr')
    if ql_pct is None or ql_pct < QL_PERCENTILE_MIN:
        reasons.append('leadership_percentile')
    if dist is None or dist > QL_MAX_DIST_52W:
        reasons.append('dist_52w')

    range_15 = None
    if not bars or len(bars) < 30:
        reasons.append('price_structure')
    else:
        closes = [num(bar.get('close')) for bar in bars]
        if any(v is None or v <= 0 for v in closes):
            reasons.append('price_structure')
        else:
            end = len(closes)
            sma10 = _sma(closes, end, 10)
            sma20 = _sma(closes, end, 20)
            sma10_then = _sma(closes, end - 10, 10)
            sma20_then = _sma(closes, end - 10, 20)
            last = closes[-1]
            near = False
            rising = False
            if None not in (sma10, sma20, sma10_then, sma20_then):
                near_10 = abs(last - sma10) / last <= QL_NEAR_MA_PCT
                near_20 = abs(last - sma20) / last <= QL_NEAR_MA_PCT
                above = last >= sma20 * 0.98 and last >= sma10 * 0.97
                near = (near_10 or near_20) and above
                rising = sma20 > sma20_then and sma10 >= sma10_then * 0.998
            last_15 = bars[-15:]
            prior_15 = bars[-30:-15]
            range_15 = _range_pct(last_15)
            prior_range = _range_pct(prior_15)
            tight = (
                range_15 is not None
                and prior_range is not None
                and range_15 <= QL_MAX_RANGE_15D
                and range_15 <= prior_range * QL_RANGE_WIDEN
            )
            if not (near and rising and tight):
                reasons.append('price_structure')

    passes = not reasons
    ql_text = f"{ql_pct:.0f}" if ql_pct is not None else "n/a"
    dist_text = f"{dist:.1f}%" if dist is not None else "n/a"
    range_text = f"{range_15:.1f}%" if range_15 is not None else "n/a"
    note = (
        f"Qullamaggie leadership percentile {ql_text} of the liquid universe "
        f"(market cap >= ${MIN_MARKET_CAP:,.0f}; top {QL_TOP_PERCENT:.0f}% = {QL_PERCENTILE_MIN:.0f}+). "
        f"Dist 52W {dist_text}. 15-session range {range_text}. "
        "Gate is the percentile blend of 1M/3M/6M, not a fixed 6-month return."
    )
    if reasons:
        note += " Failed: " + ", ".join(reasons) + "."
    return {'passes': passes, 'note': note, 'range_15': range_15}


def find_htf(bars):
    """Search the most recent bars for one pole (20–40 sessions) and a following flag (10–30)."""
    if not bars or len(bars) < HTF_POLE_MIN_DAYS + HTF_FLAG_MIN_DAYS:
        return None
    best = None
    last_index = len(bars)
    for flag_len in range(HTF_FLAG_MIN_DAYS, HTF_FLAG_MAX_DAYS + 1):
        flag_start = last_index - flag_len
        if flag_start < HTF_POLE_MIN_DAYS:
            continue
        flag = bars[flag_start:last_index]
        for pole_len in range(HTF_POLE_MIN_DAYS, HTF_POLE_MAX_DAYS + 1):
            pole_start = flag_start - pole_len
            if pole_start < 0:
                continue
            pole = bars[pole_start:flag_start]
            base_closes = [num(bar.get('close')) for bar in pole[:5]]
            pole_highs = [num(bar.get('high')) for bar in pole]
            flag_highs = [num(bar.get('high')) for bar in flag]
            flag_lows = [num(bar.get('low')) for bar in flag]
            if any(v is None or v <= 0 for v in base_closes + pole_highs + flag_highs + flag_lows):
                continue
            base = min(base_closes)
            pole_high = max(pole_highs)
            pole_pct = (pole_high / base - 1.0) * 100.0
            if pole_pct < HTF_POLE_MIN_PCT:
                continue
            pole_close = num(pole[-1].get('close'))
            if pole_close is None or pole_close < pole_high * 0.90:
                continue
            flag_high = max(flag_highs)
            flag_low = min(flag_lows)
            if flag_high > pole_high * 1.05:
                continue
            drawdown = (pole_high - flag_low) / pole_high * 100.0
            if drawdown > HTF_MAX_DRAWDOWN_PCT:
                continue
            pole_vol = _mean([num(bar.get('volume'), 0.0) for bar in pole]) or 0.0
            flag_vol = _mean([num(bar.get('volume'), 0.0) for bar in flag]) or 0.0
            if pole_vol <= 0 or flag_vol <= 0:
                continue
            vol_ratio = flag_vol / pole_vol
            if vol_ratio > HTF_MAX_FLAG_VOL_RATIO:
                continue
            closes = [num(bar.get('close')) for bar in bars[:last_index]]
            if any(v is None or v <= 0 for v in closes):
                continue
            sma10 = _sma(closes, last_index, 10)
            sma20 = _sma(closes, last_index, 20)
            last = closes[-1]
            if sma10 is None or sma20 is None:
                continue
            near = (
                (abs(last - sma10) / last <= HTF_NEAR_MA_PCT or abs(last - sma20) / last <= HTF_NEAR_MA_PCT)
                and last >= sma20 * 0.95
            )
            if not near:
                continue
            quality = (pole_pct - drawdown, -vol_ratio, -flag_len)
            candidate = {
                'pole_pct': pole_pct,
                'pole_days': pole_len,
                'flag_days': flag_len,
                'drawdown_pct': drawdown,
                'vol_ratio': vol_ratio,
                'quality': quality,
            }
            if best is None or quality > best['quality']:
                best = candidate
    return best


def evaluate_htf(row, bars):
    """High Tight Flag. Performance figures are not a ceiling; Perf.6M is ignored except for the note."""
    dist = _row_num(row, 'dist_52w')
    perf_6m = _row_num(row, 'Perf.6M')
    reasons = []
    if not _flag(row, 'liquid'):
        reasons.append('liquidity')
    if not passes_market_cap(_row_num(row, 'market_cap_basic')):
        reasons.append('market_cap')
    if not _flag(row, 'adr_ok'):
        reasons.append('adr')
    if dist is None or dist > HTF_MAX_DIST_52W:
        reasons.append('dist_52w')
    setup = None if reasons else find_htf(bars or [])
    if setup is None:
        reasons.append('pole_flag')
    passes = bool(setup) and not any(name in ('liquidity', 'market_cap', 'adr', 'dist_52w') for name in reasons)
    perf_text = f"{perf_6m:.0f}%" if perf_6m is not None else "n/a"
    if setup:
        note = (
            f"High Tight Flag (not a higher timeframe). Pole {setup['pole_pct']:.0f}% over {setup['pole_days']} sessions, "
            f"flag {setup['flag_days']}d, drawdown {setup['drawdown_pct']:.1f}%, "
            f"flag/pole volume {setup['vol_ratio']:.2f}. Dist 52W {dist:.1f}%. "
            f"6M performance {perf_text} is not capped."
        )
    else:
        note = (
            "High Tight Flag (not a higher timeframe): pole >= "
            f"{HTF_POLE_MIN_PCT:.0f}% over {HTF_POLE_MIN_DAYS}-{HTF_POLE_MAX_DAYS} sessions, "
            f"flag {HTF_FLAG_MIN_DAYS}-{HTF_FLAG_MAX_DAYS} sessions, drawdown <= {HTF_MAX_DRAWDOWN_PCT:.0f}%, "
            "volume dry-up, near the 10/20-day average, within "
            f"{HTF_MAX_DIST_52W:.0f}% of the 52-week high. 6M performance {perf_text} is not capped."
        )
        if reasons:
            note += " Failed: " + ", ".join(dict.fromkeys(reasons)) + "."
    return {'passes': passes, 'note': note, 'setup': setup}


def _both(series_a, series_b):
    return series_a.notna() & series_b.notna() & (series_a > series_b)


def vcp_coarse_mask(df):
    dist = df['dist_52w']
    rs_pct = df['rs_pct']
    low = df['price_52_week_low']
    close = df['close']
    stack = (
        _both(close, df['SMA50'])
        & _both(df['SMA50'], df['SMA150'])
        & _both(df['SMA150'], df['SMA200'])
        & df['SMA200'].notna()
        & (df['SMA200'] > 0)
    )
    above_low = low.notna() & (low > 0) & close.notna() & (close >= low * (1 + VCP_MIN_ABOVE_LOW_PCT / 100.0))
    near_high = dist.notna() & (dist <= VCP_MAX_DIST_52W)
    rs_ok = rs_pct.notna() & (rs_pct >= VCP_MIN_RS_PERCENTILE)
    return (
        df['liquid'].fillna(False)
        & market_cap_ok(df)
        & df['adr_ok'].fillna(False)
        & stack
        & above_low
        & near_high
        & rs_ok
    )


def ql_coarse_mask(df):
    dist = df['dist_52w']
    ql_pct = df['ql_pct']
    return (
        df['liquid'].fillna(False)
        & market_cap_ok(df)
        & df['adr_ok'].fillna(False)
        & ql_pct.notna()
        & (ql_pct >= QL_PERCENTILE_MIN)
        & dist.notna()
        & (dist <= QL_MAX_DIST_52W)
    )


def htf_coarse_mask(df):
    """Retrieval only. No 6-month ceiling. The geometric test is evaluate_htf."""
    dist = df['dist_52w']
    perf_hit = (
        (df['Perf.1M'].fillna(-1e9) >= HTF_COARSE_MIN_PERF_1M)
        | (df['Perf.3M'].fillna(-1e9) >= HTF_COARSE_MIN_PERF_3M)
        | (df['Perf.6M'].fillna(-1e9) >= HTF_COARSE_MIN_PERF_6M)
    )
    return (
        df['liquid'].fillna(False)
        & market_cap_ok(df)
        & df['adr_ok'].fillna(False)
        & dist.notna()
        & (dist <= HTF_MAX_DIST_52W)
        & perf_hit
    )


def add_leadership_scores(df):
    """Percentile ranks inside the frame that is passed in. Pass the liquid universe, not a prefiltered subset."""
    out = df.copy()
    perf_1m = pd.to_numeric(out['Perf.1M'], errors='coerce')
    perf_3m = pd.to_numeric(out['Perf.3M'], errors='coerce')
    perf_6m = pd.to_numeric(out['Perf.6M'], errors='coerce')
    perf_y = pd.to_numeric(out['Perf.Y'], errors='coerce')
    w1, w3, w6, wy = RS_WEIGHTS
    out['rs_raw'] = w1 * perf_1m + w3 * perf_3m + w6 * perf_6m + wy * perf_y
    q1, q3, q6 = QL_WEIGHTS
    out['ql_raw'] = q1 * perf_1m + q3 * perf_3m + q6 * perf_6m
    out['rs_pct'] = pd.Series(pd.NA, index=out.index, dtype='Float64')
    out['ql_pct'] = pd.Series(pd.NA, index=out.index, dtype='Float64')
    rs_ok = out['rs_raw'].notna()
    ql_ok = out['ql_raw'].notna()
    if rs_ok.any():
        out.loc[rs_ok, 'rs_pct'] = out.loc[rs_ok, 'rs_raw'].rank(pct=True, method='average') * 100.0
    if ql_ok.any():
        out.loc[ql_ok, 'ql_pct'] = out.loc[ql_ok, 'ql_raw'].rank(pct=True, method='average') * 100.0

    def _rating(value):
        if pd.isna(value):
            return pd.NA
        return int(max(1, min(99, round(float(value)))))

    out['rs_rating'] = out['rs_pct'].apply(_rating).astype('Int64')
    return out


def classify_board(liquid, high52, load_bars):
    """Confirm coarse hits with daily bars. `load_bars(ticker)` returns chronological OHLC bars or None."""
    liquid = liquid.copy()
    vcp_ids = set(liquid.loc[vcp_coarse_mask(liquid), 'ticker'].astype(str))
    ql_ids = set(liquid.loc[ql_coarse_mask(liquid), 'ticker'].astype(str))
    htf_ids = set(liquid.loc[htf_coarse_mask(liquid), 'ticker'].astype(str))
    ordered = list(dict.fromkeys([*sorted(vcp_ids), *sorted(ql_ids), *sorted(htf_ids)]))
    print(
        f"Pattern candidates before daily-bar check: VCP {len(vcp_ids)}, "
        f"Qullamaggie {len(ql_ids)}, High Tight Flag {len(htf_ids)}, unique {len(ordered)}"
    )

    bars_by_ticker = {}
    misses = 0
    for index, ticker in enumerate(ordered, start=1):
        try:
            bars = load_bars(ticker)
        except Exception as exc:
            print(f"WARNING: history fetch failed for {ticker}: {exc}")
            bars = None
        if bars:
            bars_by_ticker[ticker] = bars
        else:
            misses += 1
        if index % 25 == 0 or index == len(ordered):
            print(f"  Pattern history {index}/{len(ordered)} (usable {len(bars_by_ticker)}, missed {misses})")
    if ordered and not bars_by_ticker:
        raise ScanError(
            "Price history failed for every VCP / Qullamaggie / High Tight Flag candidate. "
            "Refusing to publish a board that cannot verify those badges."
        )

    rows = liquid.to_dict('records')
    by_ticker = {str(row['ticker']): row for row in rows}
    vcp_pass = set()
    ql_pass = set()
    htf_pass = set()
    notes = {}
    for ticker in ordered:
        row = by_ticker.get(ticker)
        bars = bars_by_ticker.get(ticker)
        if row is None or not bars:
            continue
        if ticker in vcp_ids:
            result = evaluate_vcp(row, bars)
            notes.setdefault(ticker, {})['vcp_note'] = result['note']
            if result['passes']:
                vcp_pass.add(ticker)
        if ticker in ql_ids:
            result = evaluate_ql(row, bars)
            notes.setdefault(ticker, {})['ql_note'] = result['note']
            if result['passes']:
                ql_pass.add(ticker)
        if ticker in htf_ids:
            result = evaluate_htf(row, bars)
            notes.setdefault(ticker, {})['htf_note'] = result['note']
            if result['passes']:
                htf_pass.add(ticker)

    high52 = high52.copy() if high52 is not None else pd.DataFrame()
    if high52.empty or 'ticker' not in high52.columns:
        high_ids = set()
    else:
        near = high52['dist_52w'].notna() & (high52['dist_52w'] <= NEAR_52W_MAX_DIST)
        liquid_flag = high52['liquid'].fillna(False) if 'liquid' in high52.columns else False
        high_ids = set(high52.loc[near & liquid_flag & market_cap_ok(high52), 'ticker'].astype(str))

    extra = pd.DataFrame()
    if high_ids:
        known = set(liquid['ticker'].astype(str))
        missing = high_ids - known
        if missing and not high52.empty:
            extra = high52.loc[high52['ticker'].astype(str).isin(missing)].copy()

    board = pd.concat([liquid, extra], ignore_index=True, sort=False)
    board['ticker'] = board['ticker'].astype(str)
    board = board.drop_duplicates('ticker', keep='first')
    board['is_vcp'] = board['ticker'].isin(vcp_pass)
    board['is_ql'] = board['ticker'].isin(ql_pass)
    board['is_htf'] = board['ticker'].isin(htf_pass)
    board['is_52w_high'] = board['ticker'].isin(high_ids)
    board['vcp_note'] = board['ticker'].map(lambda ticker: notes.get(ticker, {}).get('vcp_note', ''))
    board['ql_note'] = board['ticker'].map(lambda ticker: notes.get(ticker, {}).get('ql_note', ''))
    board['htf_note'] = board['ticker'].map(lambda ticker: notes.get(ticker, {}).get('htf_note', ''))
    board = board.loc[board['is_vcp'] | board['is_ql'] | board['is_htf'] | board['is_52w_high']].copy()

    board['symbol'] = board['ticker'].str.split(':').str[-1]
    if 'company' not in board.columns:
        board['company'] = ''
    company = board['company'].fillna('').astype(str).str.strip()
    company = company.mask(company.str.lower().isin(['', 'nan', 'none', '-']), '')
    board['company'] = company
    board['name'] = company.where(company != '', board['symbol'])
    if 'sector' not in board.columns:
        board['sector'] = '-'
    if 'industry' not in board.columns:
        board['industry'] = '-'
    board['dist_52w'] = pd.to_numeric(board['dist_52w'], errors='coerce')
    board['dist_high'] = board['dist_52w']
    for column in (
        'close', 'Perf.6M', 'ADR', 'volume', 'price_52_week_high', 'High.All', 'dist_52w', 'dist_high',
        'SMA9', 'SMA10', 'SMA20', 'SMA50', 'SMA200', 'EMA9', 'EMA21', 'EMA50',
        'Perf.1M', 'Perf.3M', 'ATRP',
        'earnings_release_next_date',
    ):
        if column not in board.columns:
            board[column] = pd.NA
        board[column] = pd.to_numeric(board[column], errors='coerce')
    if 'RS' not in board.columns:
        board['RS'] = board['rs_rating'] if 'rs_rating' in board.columns else pd.NA

    stats = {
        'vcp_coarse': len(vcp_ids),
        'ql_coarse': len(ql_ids),
        'htf_coarse': len(htf_ids),
        'history_ok': len(bars_by_ticker),
        'history_miss': misses,
        'vcp': int(board['is_vcp'].sum()) if len(board) else 0,
        'ql': int(board['is_ql'].sum()) if len(board) else 0,
        'htf': int(board['is_htf'].sum()) if len(board) else 0,
        'high52': int(board['is_52w_high'].sum()) if len(board) else 0,
        'board': len(board),
    }
    print(
        "Confirmed badges: "
        f"VCP {stats['vcp']}/{stats['vcp_coarse']}, "
        f"Qullamaggie {stats['ql']}/{stats['ql_coarse']}, "
        f"High Tight Flag {stats['htf']}/{stats['htf_coarse']}, "
        f"52W high {stats['high52']}, board {stats['board']}"
    )
    return board, stats


def assert_publishable(*, universe_total, fetched, liquid_count, scored_rs, board_count=None):
    if universe_total < MIN_LIQUID_UNIVERSE:
        raise ScanError(
            f"Universe scanner total {universe_total} is below {MIN_LIQUID_UNIVERSE}. "
            "Refusing to publish."
        )
    if fetched < universe_total:
        raise ScanError(
            f"Universe fetch truncated at {fetched} of {universe_total}. Refusing to publish a partial board."
        )
    if liquid_count < MIN_LIQUID_UNIVERSE:
        raise ScanError(
            f"Only {liquid_count} names passed ADV$ >= ${ADV_MIN_DOLLARS:,.0f} "
            f"and market cap >= ${MIN_MARKET_CAP:,.0f}. Refusing to publish."
        )
    if scored_rs < MIN_LIQUID_UNIVERSE:
        raise ScanError(
            f"RS / leadership percentiles scored {scored_rs} names, below {MIN_LIQUID_UNIVERSE}. "
            "Refusing to publish."
        )
    # A selective tape can print fewer than MIN_BOARD_SIZE names after the data checks pass.
    # Thin boards are published with a visible note. Missing or partial data still fails above.
    if board_count is not None and board_count < 0:
        raise ScanError("Board count is invalid. Refusing to publish.")


def sector_strength(sectors):
    counts = {}
    for value in sectors:
        label = str(value or '').strip()
        if not label or label.lower() in ('nan', 'none', '-'):
            continue
        counts[label] = counts.get(label, 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))


def clip_text(text, limit=280):
    cleaned = ' '.join(str(text or '').split())
    if len(cleaned) <= limit:
        return cleaned
    cut = cleaned[:limit].rsplit(' ', 1)[0]
    return (cut or cleaned[:limit]).rstrip() + '…'


def is_missing(value):
    if value is None:
        return True
    try:
        if pd.isna(value):
            return True
    except Exception:
        pass
    if isinstance(value, float) and not math.isfinite(value):
        return True
    return False


def format_optional_number(value, digits=1, suffix=''):
    number = num(value)
    if number is None:
        return EM_DASH
    return f'{number:.{digits}f}{suffix}'


def thin_market_note(board_count):
    try:
        count = int(board_count)
    except (TypeError, ValueError):
        return None
    if count < MIN_BOARD_SIZE:
        noun = 'name' if count == 1 else 'names'
        return f'thin market: {count} {noun}'
    return None


def ema_from_closes(closes, span):
    """Last EMA of `closes`. Seeded with the SMA of the first `span` closes."""
    try:
        span = int(span)
    except (TypeError, ValueError):
        return None
    if span <= 0:
        return None
    values = [num(v) for v in (closes or [])]
    if len(values) < span or any(v is None or v <= 0 for v in values):
        return None
    ema = sum(values[:span]) / float(span)
    multiplier = 2.0 / (span + 1.0)
    for price in values[span:]:
        ema = price * multiplier + ema * (1.0 - multiplier)
    return ema


def ema_stack_alignment(ema9, ema21, ema50):
    values = [num(ema9), num(ema21), num(ema50)]
    empty = {
        'state': 'unknown',
        'ema9_gt_ema21': None,
        'ema21_gt_ema50': None,
        'passed': None,
        'label': EM_DASH,
        'detail': 'EMA9, EMA21, or EMA50 is missing',
    }
    if any(v is None or v <= 0 for v in values):
        return empty
    ema9, ema21, ema50 = values
    c1 = ema9 > ema21
    c2 = ema21 > ema50
    passed = int(c1) + int(c2)
    near_9_21 = abs(ema9 - ema21) / ema21 * 100.0 <= EMA_NEAR_PCT
    if c1 and c2:
        state = 'aligned'
        label = 'EMA stack'
    elif (not c1) and c2 and near_9_21:
        state = 'near'
        label = 'EMA near'
    elif passed:
        state = 'partial'
        label = f'EMA {passed}/2'
    else:
        state = 'none'
        label = 'EMA 0/2'
    detail = (
        f"EMA9 {'>' if c1 else '≤'} EMA21; "
        f"EMA21 {'>' if c2 else '≤'} EMA50"
    )
    return {
        'state': state,
        'ema9_gt_ema21': c1,
        'ema21_gt_ema50': c2,
        'passed': passed,
        'label': label,
        'detail': detail,
    }


def relative_strength_vs_benchmarks(perf_1m, perf_3m, atr_pct, benchmarks):
    stock_1m = num(perf_1m)
    stock_3m = num(perf_3m)
    atr = num(atr_pct)
    out = {
        'rs_1m_spy': None,
        'rs_3m_spy': None,
        'rs_1m_qqq': None,
        'rs_3m_qqq': None,
        'rs_1m_spy_atr': None,
        'rs_3m_spy_atr': None,
        'rs_1m_qqq_atr': None,
        'rs_3m_qqq_atr': None,
    }
    benches = benchmarks or {}
    for symbol, key in (('SPY', 'spy'), ('QQQ', 'qqq')):
        bench = benches.get(symbol) or {}
        b1 = num(bench.get('Perf.1M'))
        b3 = num(bench.get('Perf.3M'))
        if stock_1m is not None and b1 is not None:
            out[f'rs_1m_{key}'] = stock_1m - b1
            if atr is not None and atr > 0:
                out[f'rs_1m_{key}_atr'] = (stock_1m - b1) / atr
        if stock_3m is not None and b3 is not None:
            out[f'rs_3m_{key}'] = stock_3m - b3
            if atr is not None and atr > 0:
                out[f'rs_3m_{key}_atr'] = (stock_3m - b3) / atr
    return out


def extension_metrics(close, sma10, sma20, sma50, adr, base_low=None):
    price = num(close)
    averages = {'sma10': num(sma10), 'sma20': num(sma20), 'sma50': num(sma50)}
    adr_pct = num(adr)
    base = num(base_low)
    result = {
        'sma10_adr': None,
        'sma20_adr': None,
        'sma50_adr': None,
        'pct_above_sma10': None,
        'pct_above_sma20': None,
        'pct_above_sma50': None,
        'pct_above_base': None,
        'extended': None,
    }
    if price is None or price <= 0:
        return result
    stretch_hits = []
    known = False
    for name, level in averages.items():
        if level is None or level <= 0:
            continue
        known = True
        pct = (price / level - 1.0) * 100.0
        result[f'pct_above_{name}'] = pct
        if adr_pct is not None and adr_pct > 0:
            result[f'{name}_adr'] = pct / adr_pct
        stretch_hits.append(pct + 1e-9 >= EXTENSION_STRETCH_PCT)
    if base is not None and base > 0:
        known = True
        pct_base = (price / base - 1.0) * 100.0
        result['pct_above_base'] = pct_base
        stretch_hits.append(pct_base + 1e-9 >= EXTENSION_STRETCH_PCT)
    if known:
        result['extended'] = any(stretch_hits)
    return result


def parse_earnings_date(value):
    if is_missing(value) or value == '':
        return None
    if isinstance(value, datetime.datetime):
        stamp = value if value.tzinfo else value.replace(tzinfo=datetime.timezone.utc)
        return stamp.astimezone(NY_TZ).date()
    if isinstance(value, datetime.date):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text or text.lower() in ('nan', 'none', '-', 'nat'):
            return None
        try:
            if text.isdigit():
                value = int(text)
            else:
                parsed = datetime.datetime.fromisoformat(text.replace('Z', '+00:00'))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=datetime.timezone.utc)
                return parsed.astimezone(NY_TZ).date()
        except Exception:
            return None
    number = num(value)
    if number is None or number <= 0:
        return None
    # TradingView timestamps are seconds; millisecond values are also accepted.
    if number > 10_000_000_000:
        number = number / 1000.0
    try:
        stamp = datetime.datetime.fromtimestamp(number, datetime.timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    return stamp.astimezone(NY_TZ).date()


def earnings_context(value, as_of):
    as_of_date = parse_earnings_date(as_of) or (as_of if isinstance(as_of, datetime.date) else None)
    earnings_date = parse_earnings_date(value)
    unknown = {
        'status': 'unknown',
        'date': None,
        'days': None,
        'in_hold_window': False,
        'label': 'earnings unknown',
    }
    if earnings_date is None or as_of_date is None:
        return unknown
    days = (earnings_date - as_of_date).days
    if days < 0:
        return unknown
    if days == 0:
        label = 'earnings today'
    elif days == 1:
        label = 'earnings in 1 day'
    else:
        label = f'earnings in {days} days'
    in_window = days <= EARNINGS_HOLD_DAYS
    return {
        'status': 'soon' if in_window else 'scheduled',
        'date': earnings_date.isoformat(),
        'days': days,
        'in_hold_window': in_window,
        'label': label,
    }


def tradability_from_chain(stats):
    unknown = {
        'status': 'unknown',
        'total_volume': None,
        'total_oi': None,
        'atm_spread_pct': None,
        'label': 'options unknown',
    }
    if not stats:
        return unknown
    volume = num(stats.get('total_volume'))
    oi = num(stats.get('total_oi'))
    spread = num(stats.get('atm_spread_pct'))
    if volume is None and oi is None and spread is None:
        return unknown
    vol_text = f'{int(volume):,} vol' if volume is not None else f'{EM_DASH} vol'
    oi_text = f'{int(oi):,} OI' if oi is not None else f'{EM_DASH} OI'
    spread_text = f'{spread:.1f}% ATM' if spread is not None else f'{EM_DASH} ATM'
    tradable = (
        volume is not None and volume >= TRADABLE_MIN_VOLUME
        and oi is not None and oi >= TRADABLE_MIN_OI
        and spread is not None and spread <= TRADABLE_MAX_SPREAD_PCT
    )
    status = 'tradable' if tradable else 'thin'
    return {
        'status': status,
        'total_volume': volume,
        'total_oi': oi,
        'atm_spread_pct': spread,
        'label': f'{vol_text} / {oi_text} / {spread_text}',
    }


def realized_vol_pct(closes, lookback=20):
    values = [num(v) for v in (closes or [])]
    values = [v for v in values if v is not None and v > 0]
    if len(values) < lookback + 1:
        return None
    window = values[-(lookback + 1):]
    rets = []
    for prev, cur in zip(window, window[1:]):
        if prev <= 0 or cur <= 0:
            return None
        rets.append(math.log(cur / prev))
    if len(rets) < lookback:
        return None
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    if var < 0:
        return None
    return math.sqrt(var) * math.sqrt(252.0) * 100.0


def is_us_trading_day(day):
    return day.weekday() < 5 and day not in US_MARKET_HOLIDAYS


def last_completed_us_session(now=None):
    stamp = now or datetime.datetime.now(datetime.timezone.utc)
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=datetime.timezone.utc)
    local = stamp.astimezone(NY_TZ)
    day = local.date()
    if is_us_trading_day(day) and local.time() >= datetime.time(16, 0):
        return day
    day = day - datetime.timedelta(days=1)
    while not is_us_trading_day(day):
        day -= datetime.timedelta(days=1)
    return day


def sessions_between(start, end):
    if start is None or end is None or end <= start:
        return 0
    count = 0
    day = start + datetime.timedelta(days=1)
    while day <= end:
        if is_us_trading_day(day):
            count += 1
        day += datetime.timedelta(days=1)
    return count


def board_session_status(session_date, now=None):
    expected = last_completed_us_session(now)
    parsed = parse_earnings_date(session_date) if not isinstance(session_date, datetime.date) else session_date
    if isinstance(session_date, datetime.datetime):
        parsed = session_date.date()
    if parsed is None:
        return {
            'session_date': None,
            'expected_session': expected.isoformat(),
            'sessions_behind': None,
            'stale': True,
            'label': 'session unknown',
        }
    behind = sessions_between(parsed, expected)
    stale = behind > 1
    return {
        'session_date': parsed.isoformat(),
        'expected_session': expected.isoformat(),
        'sessions_behind': behind,
        'stale': stale,
        'label': f'session close {parsed.isoformat()}',
    }


def regime_snapshot(symbol, close, sma10, sma20, as_of=None):
    price = num(close)
    ma10 = num(sma10)
    ma20 = num(sma20)
    below_both = (
        price is not None and ma10 is not None and ma20 is not None
        and price < ma10 and price < ma20
    )
    return {
        'symbol': symbol,
        'close': price,
        'sma10': ma10,
        'sma20': ma20,
        'as_of': as_of,
        'below_both': below_both if None not in (price, ma10, ma20) else None,
        'above_sma10': None if price is None or ma10 is None else price >= ma10,
        'above_sma20': None if price is None or ma20 is None else price >= ma20,
    }


def annotate_board_metrics(board, benchmarks=None, as_of=None, bars_by_ticker=None):
    if board is None or board.empty:
        return board
    out = board.copy()
    bars_by_ticker = bars_by_ticker or {}
    stack_states = []
    stack_passed = []
    stack_labels = []
    earn_labels = []
    earn_days = []
    earn_flags = []
    ext_flags = []
    rs_rows = []
    for _, row in out.iterrows():
        stack = ema_stack_alignment(row.get('EMA9'), row.get('EMA21'), row.get('EMA50'))
        stack_states.append(stack['state'])
        stack_passed.append(stack['passed'] if stack['passed'] is not None else pd.NA)
        stack_labels.append(stack['label'])
        earn = earnings_context(row.get('earnings_release_next_date'), as_of=as_of)
        earn_labels.append(earn['label'])
        earn_days.append(earn['days'] if earn['days'] is not None else pd.NA)
        earn_flags.append(bool(earn['in_hold_window']))
        ticker = str(row.get('ticker'))
        bars = bars_by_ticker.get(ticker) or []
        base_low = None
        if bars:
            lows = [num(bar.get('low')) for bar in bars[-20:]]
            lows = [v for v in lows if v is not None]
            if lows:
                base_low = min(lows)
        ext = extension_metrics(
            row.get('close'), row.get('SMA10'), row.get('SMA20'), row.get('SMA50'), row.get('ADR'), base_low
        )
        ext_flags.append(ext['extended'])
        rs_rows.append(
            relative_strength_vs_benchmarks(row.get('Perf.1M'), row.get('Perf.3M'), row.get('ATRP') or row.get('ADR'), benchmarks)
        )
    out['ema_stack_state'] = stack_states
    out['ema_stack_passed'] = stack_passed
    out['ema_stack_label'] = stack_labels
    out['earnings_label'] = earn_labels
    out['earnings_days'] = earn_days
    out['earnings_soon'] = earn_flags
    out['extended'] = ext_flags
    rs_frame = pd.DataFrame(rs_rows, index=out.index)
    for column in rs_frame.columns:
        out[column] = rs_frame[column]
    return out
