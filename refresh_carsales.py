#!/usr/bin/env python3
"""Refresh the carsales.com.au cache for Geely Starray EM-i Inspire Extended Range (VIC).

Why this script exists
----------------------
carsales.com.au sits behind PerimeterX: GitHub's runners get a permanent 403,
and plain curl from a residential IP trips the captcha after a few rapid hits.
A real browser session (cookies) passes. This script therefore expects:

  * search pages  — page 1 can be fetched with ``--fetch-p1``; pages 2-3 cannot
    be reached by URL (pagination is a JS postback), so they must come from a
    real browser: open the search URL, click "Next", dump the HTML
    (e.g. ``bsk get-html``), and pass the three files via --page1/--page2/--page3.
  * session cookies — kept in ``carsales_cookies.txt`` (gitignored, never
    commit). Copy a fresh request from DevTools ("Copy as cURL") when PX starts
    rejecting; the PX cookies rotate and expire within days.

Detail pages (dealer stock ID, exterior/interior colour, seller id) are fetched
automatically with the cookies, spaced out politely, with resume support:
listings that already have details in the cache are skipped unless --redetails.

Output: ``carsales_cache.json`` (committed) — consumed by build_from_dealers.py.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

SEARCH_URL = ("https://www.carsales.com.au/cars/geely/starray-em-i/"
              "inspire-extended-range-badge/victoria-state/")
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36")
MELBOURNE = ZoneInfo("Australia/Melbourne")

ID_RE = re.compile(r'([A-Z]+-AD-\d+)')
COND_RE = re.compile(r'>(Dealer demo|Dealer new|Dealer used|Private)\s*(?:•|&bull;)?')
BLOCK_MARKERS = ('px-captcha', 'Access to this page has been denied')


def mel_stamp(fmt):
    return datetime.now(MELBOURNE).strftime(fmt)


def curl_get(url, cookie_file, referer=None, timeout=45):
    """GET via curl. Cookies travel through a stdin config so they never
    appear in the process arguments. Returns (status_code, body)."""
    with open(cookie_file, encoding="utf-8") as f:
        cookies = f.read().strip()
    conf = [
        f'url = "{url}"',
        f'header = Cookie: {cookies}',
        f'header = "User-Agent: {UA}"',
        'header = "Accept: text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"',
        'header = "Accept-Language: en-AU,en-GB;q=0.9,en-US;q=0.8,en;q=0.7"',
    ]
    if referer:
        conf.append(f'header = "Referer: {referer}"')
    p = subprocess.run(
        ["curl", "-sSL", "-K", "-", "-w", "\n%{http_code}", "--max-time", str(timeout)],
        input="\n".join(conf), capture_output=True, text=True)
    body, _, code = p.stdout.rpartition("\n")
    try:
        return int(code), body
    except ValueError:
        return 0, body


def blocked(doc):
    return any(m in doc for m in BLOCK_MARKERS)


def parse_search_page(doc):
    """JSON-LD gives id/name/price/km/image/url per listing; the card markup
    next to each listing's image gives the condition label."""
    m = re.search(r'<script[^>]*ld\+json[^>]*>(.*?)</script>', doc, re.S)
    if not m:
        return []
    data = json.loads(m.group(1))
    graph = data.get('@graph', [data])[0]
    items = graph.get('mainEntity', {}).get('itemListElement', [])
    rows = []
    for it in items:
        v = it.get('item', {})
        url = v.get('url', '')
        mid = ID_RE.search(url)
        if not mid:
            continue
        imgs = v.get('image') or [{}]
        img = (imgs[0].get('url') or '').split('?')[0]
        rows.append({
            'id': mid.group(1),
            'name': v.get('name'),
            'km': (v.get('mileageFromOdometer') or {}).get('value') or None,
            'price': (v.get('offers') or {}).get('price') or None,
            'url': 'https://www.carsales.com.au' + url.split('?')[0],
            'img': img or None,
            'cond': None,
        })
    # attach condition: nearest label after the listing's image, then after its id
    for row in rows:
        if row['img']:
            i = doc.find(row['img'].split('/')[-1])
            if i >= 0:
                cm = COND_RE.search(doc[i:i + 20000])
                if cm:
                    row['cond'] = cm.group(1)
        if not row['cond'] and not row['id'].startswith('SHRM'):
            i = doc.find(row['id'])
            if i >= 0:
                cm = COND_RE.search(doc[i:i + 30000])
                if cm:
                    row['cond'] = cm.group(1)
        if not row['cond'] and row['id'].startswith('SHRM'):
            row['cond'] = 'Order'  # MY27 order-placeholder listings
    return rows


def parse_detail(doc):
    """Detail page: dealer stock ID, exterior/interior colour, seller id."""
    def span_after(label, limit=400):
        m = re.search(re.escape(label) + r'</span>.{0,' + str(limit) +
                      r'}?<span[^>]*>([^<]{1,60})</span>', doc, re.S)
        return m.group(1).strip() if m else None

    seller = re.search(r'"sellerId":"(AGC-SELLER-\d+)"', doc)
    return {
        'stock': span_after('Dealer stock ID'),
        'ext': span_after('Exterior colour'),
        'int': span_after('Interior colour'),
        'seller_id': seller.group(1) if seller else None,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--page1', help='HTML file: search results page 1')
    ap.add_argument('--page2', help='HTML file: search results page 2 (browser postback dump)')
    ap.add_argument('--page3', help='HTML file: search results page 3 (browser postback dump)')
    ap.add_argument('--fetch-p1', action='store_true',
                    help='fetch search page 1 with cookies instead of --page1')
    ap.add_argument('--cookies', default='carsales_cookies.txt')
    ap.add_argument('--out', default='carsales_cache.json')
    ap.add_argument('--delay', type=float, default=3.0, help='seconds between detail fetches')
    ap.add_argument('--no-details', action='store_true', help='skip detail-page enrichment')
    ap.add_argument('--redetails', action='store_true',
                    help='re-fetch details even for listings already cached')
    args = ap.parse_args()

    if not os.path.exists(args.cookies):
        sys.exit(f"cookie file not found: {args.cookies} — copy a carsales request "
                 f"from DevTools and save its cookie header there (gitignored).")

    # ---- search pages ----------------------------------------------------
    listings = {}
    pages = []
    if args.fetch_p1:
        code, doc = curl_get(SEARCH_URL, args.cookies)
        print(f"[search] page 1 via curl: HTTP {code}, {len(doc)} bytes")
        if code != 200 or blocked(doc):
            sys.exit("search page 1 blocked — cookies expired or IP flagged; "
                     "refresh carsales_cookies.txt from your browser.")
        pages.append(doc)
    for label, path in (('page1', args.page1), ('page2', args.page2), ('page3', args.page3)):
        if path:
            with open(path, encoding='utf-8') as f:
                doc = f.read()
            rows = parse_search_page(doc)
            print(f"[search] {label}: {len(rows)} listings from {path}")
            pages.append(doc)
            for r in rows:
                listings.setdefault(r['id'], r)
    if not listings:
        sys.exit("no listings parsed — pass --page1/--page2/--page3 or --fetch-p1")

    # merge with existing cache (keep details we already have)
    old = {}
    if os.path.exists(args.out):
        try:
            with open(args.out, encoding='utf-8') as f:
                old = {r['id']: r for r in json.load(f).get('listings', [])}
        except Exception:
            old = {}
    for lid, row in listings.items():
        prev = old.get(lid, {})
        for k in ('stock', 'ext', 'int', 'seller_id'):
            if not row.get(k) and prev.get(k):
                row[k] = prev[k]
        if not row.get('cond') and prev.get('cond'):
            row['cond'] = prev['cond']

    # ---- detail pages ----------------------------------------------------
    stop = False
    if not args.no_details:
        todo = [r for r in listings.values()
                if args.redetails or not (r.get('stock') or r.get('ext') or r.get('int'))]
        print(f"[details] fetching {len(todo)} detail pages ({args.delay}s apart)")
        stop = False
        for n, row in enumerate(todo, 1):
            code, doc = curl_get(row['url'], args.cookies, referer=SEARCH_URL)
            if code != 200 or blocked(doc):
                print(f"[details] BLOCKED/failed at {row['id']} (HTTP {code}) — "
                      f"stopping; cached details kept. Rerun later to finish.", file=sys.stderr)
                stop = True
                break
            d = parse_detail(doc)
            row.update({k: v for k, v in d.items() if v})
            print(f"  [{n}/{len(todo)}] {row['id']}: stock={d['stock']} "
                  f"ext={d['ext']} int={d['int']}")
            # incremental save so a block never loses progress
            write_cache(args.out, SEARCH_URL, listings, stop=stop)
            if n < len(todo):
                time.sleep(args.delay)
        if stop:
            print("NOTE: partial details — rerun when cookies/IP are healthy again.",
                  file=sys.stderr)

    write_cache(args.out, SEARCH_URL, listings, stop=stop)
    from collections import Counter
    conds = Counter(r.get('cond') for r in listings.values())
    print(f"\nwrote {args.out}: {len(listings)} listings | conditions: {dict(conds)}")


def write_cache(out, search_url, listings, stop=False):
    cache = {
        'source': 'carsales.com.au',
        'search_url': search_url,
        'scraped_at': mel_stamp('%Y-%m-%d %H:%M'),
        'partial': stop,
        'listings': sorted(listings.values(), key=lambda r: r['id']),
    }
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(cache, f, ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
