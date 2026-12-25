import io
import unittest
import urllib.error
from pathlib import Path

from screen_rules import MIN_MARKET_CAP, MIN_PRICE


ROOT = Path(__file__).resolve().parent


class AlignmentLabelTests(unittest.TestCase):
    def test_board_labels_the_optional_filter_as_ema_not_sma(self):
        text = (ROOT / 'generate_html.py').read_text()
        self.assertIn('ema_stack_alignment', text)
        self.assertIn('EMA stack: all', text)
        self.assertIn('EMA stack aligned', text)
        self.assertIn('EMA aligned or near', text)
        self.assertIn('EMA9', text)
        self.assertIn('EMA21', text)
        self.assertIn('EMA50', text)
        self.assertNotIn('SMA stack: all', text)
        self.assertNotIn('sma_stack_alignment', text)
        self.assertIn('id="smaFilter"', text)
        self.assertIn('data-sma=', text)


class DeletedPackageTests(unittest.TestCase):
    def test_requirements_do_not_pin_tradingview_screener(self):
        text = (ROOT / 'requirements.txt').read_text()
        self.assertNotIn('tradingview-screener', text)
        self.assertNotIn('tradingview_screener', text)

    def test_market_scan_does_not_import_tradingview_screener(self):
        text = (ROOT / 'market_scan.py').read_text()
        self.assertNotIn('tradingview_screener', text)
        self.assertNotIn('tradingview-screener', text)


class ScannerPayloadTests(unittest.TestCase):
    def test_payload_matches_the_3_2_2_query_body(self):
        from market_scan import SCAN_COLUMNS, scanner_payload

        payload = scanner_payload(0, 1000, near_52w=False)
        self.assertEqual(payload['markets'], ['america'])
        self.assertEqual(payload['symbols'], {})
        self.assertEqual(payload['options'], {'lang': 'en'})
        self.assertEqual(payload['columns'], list(SCAN_COLUMNS))
        self.assertIn('SMA9', SCAN_COLUMNS)
        self.assertIn('EMA9', SCAN_COLUMNS)
        self.assertIn('EMA21', SCAN_COLUMNS)
        self.assertIn('EMA50', SCAN_COLUMNS)
        self.assertIn('earnings_release_next_date', SCAN_COLUMNS)
        self.assertEqual(payload['range'], [0, 1000])
        self.assertEqual(
            payload['sort'],
            {'sortBy': 'market_cap_basic', 'sortOrder': 'desc', 'nullsFirst': False},
        )
        self.assertIs(payload['ignore_unknown_fields'], False)
        self.assertEqual(
            payload['filter'],
            [
                {'left': 'is_primary', 'operation': 'equal', 'right': True},
                {'left': 'close', 'operation': 'egreater', 'right': MIN_PRICE},
                {'left': 'exchange', 'operation': 'in_range', 'right': ['NASDAQ', 'NYSE', 'AMEX']},
                {'left': 'type', 'operation': 'equal', 'right': 'stock'},
                {'left': 'typespecs', 'operation': 'has', 'right': ['common']},
                {'left': 'typespecs', 'operation': 'has_none_of', 'right': ['etf', 'etn']},
                {'left': 'average_volume_30d_calc', 'operation': 'egreater', 'right': 100},
                {'left': 'market_cap_basic', 'operation': 'egreater', 'right': MIN_MARKET_CAP},
            ],
        )
        # Query.where() replaces `filter` and leaves the client's default filter2 in place.
        self.assertEqual(
            payload['filter2']['operands'][-1],
            {'expression': {'left': 'typespecs', 'operation': 'has_none_of', 'right': ['pre-ipo']}},
        )
        type_branches = payload['filter2']['operands'][0]['operation']['operands']
        self.assertEqual(len(type_branches), 4)

    def test_near_52w_page_uses_above_pct_and_half_open_range(self):
        from market_scan import scanner_payload

        first = scanner_payload(0, 1000, near_52w=False)
        payload = scanner_payload(1000, 1000, near_52w=True)
        self.assertEqual(payload['range'], [1000, 2000])
        self.assertEqual(first['range'], [0, 1000])
        self.assertEqual(
            payload['filter'][-1],
            {'left': 'close', 'operation': 'above%', 'right': ['price_52_week_high', 0.999]},
        )
        self.assertEqual(len(payload['filter']), len(first['filter']) + 1)

    def test_response_frame_uses_ticker_plus_requested_columns(self):
        from market_scan import frame_from_scanner

        payload = {'columns': ['name', 'close']}
        total, frame = frame_from_scanner(
            payload,
            {
                'totalCount': 1,
                'data': [{'s': 'NYSE:DIS', 'd': ['DIS', 128.59]}],
            },
        )
        self.assertEqual(total, 1)
        self.assertEqual(list(frame.columns), ['ticker', 'name', 'close'])
        self.assertEqual(frame.iloc[0]['ticker'], 'NYSE:DIS')
        self.assertEqual(frame.iloc[0]['name'], 'DIS')
        self.assertEqual(frame.iloc[0]['close'], 128.59)

        empty_total, empty = frame_from_scanner(payload, {'totalCount': 0, 'data': []})
        self.assertEqual(empty_total, 0)
        self.assertTrue(empty.empty)
        self.assertEqual(list(empty.columns), ['ticker', 'name', 'close'])

    def test_fetch_posts_the_payload_and_returns_the_frame(self):
        from market_scan import SCAN_COLUMNS, fetch_scanner_page

        seen = {}

        def fake_post(payload, timeout):
            seen['payload'] = payload
            seen['timeout'] = timeout
            values = list(range(len(payload['columns'])))
            return {'totalCount': 4, 'data': [{'s': 'NASDAQ:AAPL', 'd': values}]}

        total, frame = fetch_scanner_page(0, 50, near_52w=False, post=fake_post)
        self.assertEqual(seen['timeout'], 60)
        self.assertEqual(seen['payload']['range'], [0, 50])
        self.assertNotIn(
            {'left': 'close', 'operation': 'above%', 'right': ['price_52_week_high', 0.999]},
            seen['payload']['filter'],
        )
        self.assertEqual(total, 4)
        self.assertEqual(list(frame.columns), ['ticker', *SCAN_COLUMNS])
        self.assertEqual(frame.iloc[0]['ticker'], 'NASDAQ:AAPL')
        self.assertEqual(frame.iloc[0]['close'], SCAN_COLUMNS.index('close'))

    def test_post_scanner_sends_the_library_headers_and_raises_on_http_error(self):
        from market_scan import SCANNER_URL, post_scanner

        captured = {}

        class Response:
            def read(self):
                return b'{"totalCount":0,"data":[]}'

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def opener(request, timeout):
            captured['url'] = request.full_url
            captured['timeout'] = timeout
            captured['content_type'] = request.get_header('Content-type')
            captured['user_agent'] = request.get_header('User-agent')
            captured['origin'] = request.get_header('Origin')
            captured['body'] = request.data
            return Response()

        body = post_scanner({'columns': ['close'], 'range': [0, 1]}, timeout=15, opener=opener)
        self.assertEqual(body['totalCount'], 0)
        self.assertEqual(captured['url'], SCANNER_URL)
        self.assertEqual(captured['timeout'], 15)
        self.assertEqual(captured['content_type'], 'application/x-www-form-urlencoded; charset=UTF-8')
        self.assertIn('Chrome/98.0.4758.102', captured['user_agent'])
        self.assertEqual(captured['origin'], 'https://www.tradingview.com')
        self.assertIn(b'"columns"', captured['body'])

        def denied(request, timeout):
            raise urllib.error.HTTPError(
                request.full_url,
                403,
                'forbidden',
                hdrs=None,
                fp=io.BytesIO(b'scanner denied'),
            )

        with self.assertRaises(RuntimeError) as caught:
            post_scanner({'columns': []}, timeout=5, opener=denied)
        self.assertIn('403', str(caught.exception))
        self.assertIn('scanner denied', str(caught.exception))


if __name__ == '__main__':
    unittest.main()
