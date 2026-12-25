"""TradingView scans for the liquid universe and the near-52-week-high set.

The near-high test is a scanner filter (`close` at least 99.9% of `price_52_week_high`),
then every match is paged in. Distance is sorted locally because the scanner can only
sort by a field, not by an expression.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

import pandas as pd

from screen_rules import (
    ADR_MIN_PCT,
    ADV_MIN_DOLLARS,
    MIN_MARKET_CAP,
    MIN_PRICE,
    NEAR_52W_MAX_DIST,
    ScanError,
    add_leadership_scores,
)

SCAN_COLUMNS = (
    'name',
    'description',
    'close',
    'volume',
    'average_volume_30d_calc',
    'ADR',
    'Perf.1M',
    'Perf.3M',
    'Perf.6M',
    'Perf.Y',
    'SMA9',
    'SMA10',
    'SMA20',
    'SMA50',
    'SMA150',
    'SMA200',
    'EMA9',
    'EMA21',
    'EMA50',
    'price_52_week_high',
    'price_52_week_low',
    'High.All',
    'sector',
    'industry',
    'exchange',
    'market_cap_basic',
    'earnings_release_next_date',
    'ATR',
    'ATRP',
)

NUMERIC_COLUMNS = (
    'close',
    'volume',
    'average_volume_30d_calc',
    'ADR',
    'Perf.1M',
    'Perf.3M',
    'Perf.6M',
    'Perf.Y',
    'SMA9',
    'SMA10',
    'SMA20',
    'SMA50',
    'SMA150',
    'SMA200',
    'EMA9',
    'EMA21',
    'EMA50',
    'price_52_week_high',
    'price_52_week_low',
    'High.All',
    'market_cap_basic',
    'earnings_release_next_date',
    'ATR',
    'ATRP',
)


# Direct POST to the public America scanner. The previous client started from the stock
# screener preset, and where() replaced `filter` without clearing this `filter2`.
SCANNER_URL = 'https://scanner.tradingview.com/america/scan'
SCANNER_HEADERS = {
    'authority': 'scanner.tradingview.com',
    'sec-ch-ua': '" Not A;Brand";v="99", "Chromium";v="98", "Google Chrome";v="98"',
    'accept': 'text/plain, */*; q=0.01',
    'content-type': 'application/x-www-form-urlencoded; charset=UTF-8',
    'sec-ch-ua-mobile': '?0',
    'user-agent': (
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko)'
        'Chrome/98.0.4758.102 Safari/537.36'
    ),
    'sec-ch-ua-platform': '"Windows"',
    'origin': 'https://www.tradingview.com',
    'sec-fetch-site': 'same-site',
    'sec-fetch-mode': 'cors',
    'sec-fetch-dest': 'empty',
    'referer': 'https://www.tradingview.com/',
    'accept-language': 'en-US,en;q=0.9,it;q=0.8',
}
STOCK_FILTER2 = {
    'operator': 'and',
    'operands': [
        {
            'operation': {
                'operator': 'or',
                'operands': [
                    {
                        'operation': {
                            'operator': 'and',
                            'operands': [
                                {'expression': {'left': 'type', 'operation': 'equal', 'right': 'stock'}},
                                {'expression': {'left': 'typespecs', 'operation': 'has', 'right': ['common']}},
                            ],
                        }
                    },
                    {
                        'operation': {
                            'operator': 'and',
                            'operands': [
                                {'expression': {'left': 'type', 'operation': 'equal', 'right': 'stock'}},
                                {'expression': {'left': 'typespecs', 'operation': 'has', 'right': ['preferred']}},
                            ],
                        }
                    },
                    {
                        'operation': {
                            'operator': 'and',
                            'operands': [
                                {'expression': {'left': 'type', 'operation': 'equal', 'right': 'dr'}},
                            ],
                        }
                    },
                    {
                        'operation': {
                            'operator': 'and',
                            'operands': [
                                {'expression': {'left': 'type', 'operation': 'equal', 'right': 'fund'}},
                                {
                                    'expression': {
                                        'left': 'typespecs',
                                        'operation': 'has_none_of',
                                        'right': ['etf', 'mutual', 'closedend'],
                                    }
                                },
                            ],
                        }
                    },
                ],
            }
        },
        {'expression': {'left': 'typespecs', 'operation': 'has_none_of', 'right': ['pre-ipo']}},
    ],
}


def base_filters(near_52w=False):
    filters = [
        {'left': 'is_primary', 'operation': 'equal', 'right': True},
        {'left': 'close', 'operation': 'egreater', 'right': MIN_PRICE},
        {'left': 'exchange', 'operation': 'in_range', 'right': ['NASDAQ', 'NYSE', 'AMEX']},
        {'left': 'type', 'operation': 'equal', 'right': 'stock'},
        {'left': 'typespecs', 'operation': 'has', 'right': ['common']},
        {'left': 'typespecs', 'operation': 'has_none_of', 'right': ['etf', 'etn']},
        {'left': 'average_volume_30d_calc', 'operation': 'egreater', 'right': 100},
        {'left': 'market_cap_basic', 'operation': 'egreater', 'right': MIN_MARKET_CAP},
    ]
    if near_52w:
        # 0.999 means the close is at least 99.9% of the 52-week high (within 0.1%).
        filters.append({'left': 'close', 'operation': 'above%', 'right': ['price_52_week_high', 0.999]})
    return filters


def scanner_payload(offset, limit, near_52w=False):
    # TradingView range is [start, end). limit() wrote the end index, not a page length.
    return {
        'markets': ['america'],
        'symbols': {},
        'options': {'lang': 'en'},
        'columns': list(SCAN_COLUMNS),
        'filter': base_filters(near_52w=near_52w),
        'filter2': json.loads(json.dumps(STOCK_FILTER2)),
        'sort': {'sortBy': 'market_cap_basic', 'sortOrder': 'desc', 'nullsFirst': False},
        'range': [offset, offset + limit],
        'ignore_unknown_fields': False,
    }


def frame_from_scanner(payload, body):
    rows = body.get('data') or []
    columns = ['ticker', *payload.get('columns', ())]
    frame = pd.DataFrame(([row['s'], *row['d']] for row in rows), columns=columns)
    return body.get('totalCount'), frame


def post_scanner(payload, timeout=60, opener=None):
    request = urllib.request.Request(
        SCANNER_URL,
        data=json.dumps(payload).encode('utf-8'),
        headers=dict(SCANNER_HEADERS),
        method='POST',
    )
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(request, timeout=timeout) as response:
            return json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode('utf-8', errors='replace')
        raise RuntimeError(f'scanner HTTP {exc.code}: {detail}') from exc


def fetch_scanner_page(offset, limit, near_52w=False, *, post=None):
    payload = scanner_payload(offset, limit, near_52w=near_52w)
    body = (post or post_scanner)(payload, timeout=60)
    return frame_from_scanner(payload, body)


def paginate_scan(fetch_page, *, page_size=1000, max_rows=20000, label='scan'):
    offset = 0
    frames = []
    total = None
    while offset <= max_rows:
        try:
            page_total, frame = fetch_page(offset, page_size)
        except ScanError:
            raise
        except Exception as exc:
            raise ScanError(f'{label} scan failed at offset {offset}: {exc}') from exc
        if page_total is None:
            raise ScanError(f'{label} scan returned no total at offset {offset}')
        page_total = int(page_total)
        if total is None or page_total > total:
            total = page_total
        if frame is None or len(frame) == 0:
            if offset == 0:
                print(f'{label}: scanner_total={total} fetched=0')
                empty = frame if isinstance(frame, pd.DataFrame) else pd.DataFrame()
                return empty, total
            if offset < total:
                raise ScanError(f'{label} scan stopped early at offset {offset} of scanner total {total}')
            break
        frames.append(frame)
        fetched = offset + len(frame)
        print(f'{label}: offset={offset} page_rows={len(frame)} cumulative={fetched} scanner_total={total}')
        if fetched >= total:
            break
        if fetched <= offset:
            raise ScanError(f'{label} scan made no progress at offset {offset}')
        offset = fetched
    else:
        raise ScanError(f'{label} scan exceeded {max_rows} rows (scanner total {total}); refusing to truncate')

    if not frames:
        return pd.DataFrame(), int(total or 0)
    raw_count = sum(len(frame) for frame in frames)
    out = pd.concat(frames, ignore_index=True)
    if 'ticker' in out.columns:
        out = out.drop_duplicates(subset='ticker', keep='first')
    if total and raw_count < total:
        raise ScanError(f'{label} incomplete: fetched {raw_count} of scanner total {total}')
    if total and len(out) < total * 0.5 and raw_count >= min(total, max_rows):
        raise ScanError(f'{label} pagination looks stuck: {len(out)} unique tickers vs scanner total {total}')
    print(f'{label}: complete unique={len(out)} raw={raw_count} scanner_total={total}')
    return out, int(total)


def prepare_quotes(df):
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return pd.DataFrame(columns=['ticker', 'company', 'symbol', 'liquid', 'adr_ok', 'dist_52w', 'adv_dollar'])
    out = df.copy()
    if 'description' in out.columns:
        out = out.rename(columns={'description': 'company'})
    if 'name' in out.columns:
        out = out.rename(columns={'name': 'symbol'})
    if 'ticker' not in out.columns:
        raise ScanError('Scanner frame has no ticker column')
    out['ticker'] = out['ticker'].astype(str)
    for column in NUMERIC_COLUMNS:
        if column not in out.columns:
            out[column] = pd.NA
        out[column] = pd.to_numeric(out[column], errors='coerce')
    otc = out['ticker'].str.startswith('OTC:')
    if 'exchange' in out.columns:
        otc = otc | out['exchange'].astype(str).str.upper().eq('OTC')
    out = out.loc[~otc].copy()
    out = out.drop_duplicates('ticker', keep='first')
    out['adv_dollar'] = out['close'] * out['average_volume_30d_calc']
    out['dist_52w'] = (out['price_52_week_high'] - out['close']) / out['price_52_week_high'] * 100.0
    out.loc[~(out['price_52_week_high'] > 0), 'dist_52w'] = pd.NA
    out['liquid'] = (
        out['close'].ge(MIN_PRICE).fillna(False)
        & out['adv_dollar'].ge(ADV_MIN_DOLLARS).fillna(False)
        & out['market_cap_basic'].ge(MIN_MARKET_CAP).fillna(False)
    )
    out['adr_ok'] = out['ADR'].ge(ADR_MIN_PCT).fillna(False)
    if 'company' not in out.columns:
        out['company'] = ''
    return out


def scan_liquid_universe():
    raw, total = paginate_scan(
        lambda offset, limit: fetch_scanner_page(offset, limit, near_52w=False),
        label='Universe',
    )
    prepared = prepare_quotes(raw)
    liquid = prepared.loc[prepared['liquid']].copy() if 'liquid' in prepared.columns else prepared
    print(
        f"Universe: scanner_total={total} fetched={0 if raw is None else len(raw)} "
        f"after_otc={len(prepared)} ADV$>=${ADV_MIN_DOLLARS:,.0f} close>=${MIN_PRICE:.0f} "
        f"market_cap>=${MIN_MARKET_CAP:,.0f}: {len(liquid)}"
    )
    if liquid.empty:
        return liquid, {
            'scanner_total': total,
            'fetched': 0 if raw is None else len(raw),
            'prepared': len(prepared),
            'liquid': 0,
            'scored_rs': 0,
        }
    liquid = add_leadership_scores(liquid)
    scored = int(liquid['rs_pct'].notna().sum())
    ql_scored = int(liquid['ql_pct'].notna().sum())
    print(f"Universe: RS proxy scored {scored} names; Qullamaggie blend scored {ql_scored}")
    return liquid, {
        'scanner_total': total,
        'fetched': len(raw),
        'prepared': len(prepared),
        'liquid': len(liquid),
        'scored_rs': scored,
    }


def scan_near_52w():
    raw, total = paginate_scan(
        lambda offset, limit: fetch_scanner_page(offset, limit, near_52w=True),
        label='52W',
    )
    prepared = prepare_quotes(raw)
    if prepared.empty or 'dist_52w' not in prepared.columns:
        near = prepared
        liquid_near = prepared
    else:
        near = prepared.loc[prepared['dist_52w'].notna() & (prepared['dist_52w'] <= NEAR_52W_MAX_DIST)].copy()
        liquid_near = near.loc[near['liquid']].sort_values(['dist_52w', 'adv_dollar'], ascending=[True, False])
    print(
        f"52W: scanner_total={total} fetched={0 if raw is None else len(raw)} "
        f"after_local_dist<={NEAR_52W_MAX_DIST}% {len(near)} "
        f"after_ADV$_and_market_cap>=${MIN_MARKET_CAP:,.0f}={len(liquid_near)} "
        "sorted_by=Dist_52W. Query requires close >= 99.9% of price_52_week_high and pages through every match. "
        "Distance sort is local; the scanner cannot sort by an expression."
    )
    return liquid_near, {
        'scanner_total': total,
        'fetched': 0 if raw is None else len(raw),
        'near': len(near),
        'liquid_near': len(liquid_near),
    }


BENCHMARK_TICKERS = {
    'SPY': 'AMEX:SPY',
    'QQQ': 'NASDAQ:QQQ',
}
BENCHMARK_COLUMNS = ('name', 'close', 'SMA10', 'SMA20', 'Perf.1M', 'Perf.3M', 'Perf.6M', 'ATRP')


def scan_benchmarks(*, post=None):
    """SPY and QQQ closes, short averages, and 1M/3M/6M performance from the same scanner."""
    payload = {
        'symbols': {'tickers': list(BENCHMARK_TICKERS.values())},
        'columns': list(BENCHMARK_COLUMNS),
    }
    body = (post or post_scanner)(payload, timeout=60)
    rows = body.get('data') or []
    by_ticker = {}
    for row in rows:
        ticker = str(row.get('s') or '')
        values = row.get('d') or []
        item = {'ticker': ticker}
        for index, column in enumerate(BENCHMARK_COLUMNS):
            item[column] = values[index] if index < len(values) else None
        by_ticker[ticker] = item
    out = {}
    for symbol, ticker in BENCHMARK_TICKERS.items():
        item = by_ticker.get(ticker) or {}
        out[symbol] = {
            'ticker': ticker,
            'close': item.get('close'),
            'SMA10': item.get('SMA10'),
            'SMA20': item.get('SMA20'),
            'Perf.1M': item.get('Perf.1M'),
            'Perf.3M': item.get('Perf.3M'),
            'Perf.6M': item.get('Perf.6M'),
            'ATRP': item.get('ATRP'),
        }
    return out
