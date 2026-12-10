#!/usr/bin/env python3
"""Scrape Geely Starray EM-i Inspire Extended Range demo cars live from all
Geely Victorian dealer websites and build car.html.

Usage:
    python3 build_from_dealers.py                 # scrape all dealers -> car.html
    python3 build_from_dealers.py --out x.html    # custom output file
    python3 build_from_dealers.py --only Geelong,Burwood   # subset of dealers

Supported dealer platforms (auto-detected per dealer config below):
    ds       Dealer Studio   (geely*.com.au/search/demo-cars)
    dd       Digital Dealer  (geely*.com.au/demo-cars/, paginated)
    imotor   iMotor          (stock pages with embedded JSON records)
    mattaki  Mattaki         (geelyessendon.com.au/demo-car/list/)

For each dealer the script:
    1. fetches the demo-car listing page,
    2. keeps only Starray EM-i "Inspire Extended Range" cars that are not
       marked as sold,
    3. fetches each car's detail page for interior colour / "was" price /
       (where needed) trim confirmation,
    4. renders car.html sorted by price (cheapest first, no-price last).

Only the Python standard library is used.
"""

import argparse
import concurrent.futures as cf
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
MODEL = "Starray EM-i Inspire Extended Range"
MELBOURNE = ZoneInfo("Australia/Melbourne")


def mel_stamp(fmt):
    """Timestamp in the audience's timezone, not the build machine's clock.

    GitHub Actions runners run in UTC, so time.strftime() would stamp a
    6 AM Melbourne build with yesterday's date.
    """
    return datetime.now(MELBOURNE).strftime(fmt)
TITLE = "Geely Starray EM-i Extended Range — Demo Cars (VIC)"
TIMEOUT = 30
RETRIES = 2
SLEEP_BETWEEN_LISTINGS = 0.3

# --------------------------------------------------------------------------
# Dealer configurations: (display name, platform, demo listing URL)
# --------------------------------------------------------------------------
DEALERS = [
    ("Ferntree Gully", "ds",      "https://www.geelyferntreegully.com.au/search/demo-cars"),
    ("Ringwood",       "imotor",  "https://www.geelyringwood.com.au/stock/demo-geely-for-sale-ringwood/"),
    ("Berwick",        "ds",      "https://www.geelyberwick.com.au/search/demo-cars"),
    ("Brighton",       "ds",      "https://www.geelybrighton.com.au/search/demo-cars"),
    ("South Yarra",    "dd",      "https://geelysouthyarra.com.au/demo-cars/"),
    ("Sunbury",        "ds",      "https://www.geelysunbury.com.au/search/demo-cars"),
    ("Chadstone",      "ds",      "https://www.geelychadstone.com.au/search/demo-cars"),
    ("Cranbourne",     "ds",      "https://www.geelycranbourne.com.au/search/demo-cars"),
    ("Doncaster",      "ds",      "https://www.geelydoncaster.com.au/search/demo-cars"),
    ("Footscray",      "dd",      "https://geelyfootscray.com.au/demo-cars/"),
    ("Werribee",       "ds",      "https://www.geelywerribee.com.au/search/demo-cars"),
    ("Geelong",        "ds",      "https://www.geelygeelong.com.au/search/demo-cars"),
    ("Epping",         "ds",      "https://www.geelyepping.com.au/search/demo-cars"),
    ("Burwood",        "ds",      "https://www.geelyburwood.com.au/search/demo-cars"),
    ("Lilydale",       "ds",      "https://www.geelylilydale.com.au/search/demo-cars"),
    ("Frankston",      "ds",      "https://geelyfrankston.com.au/search/demo-cars"),
    ("Essendon",       "mattaki", "https://www.geelyessendon.com.au/demo-car/list/"),
    ("Preston",        "imotor",  "https://www.ralphdsilvageely.com.au/stock/demo-geely-for-sale-preston/"),
    ("Deer Park",      "imotor",  "https://www.geelydeerpark.com.au/stock/demo-geely-for-sale-deer-park/"),
]

NO_PHOTO = (
    "data:image/svg+xml;charset=utf-8,%3Csvg xmlns='http://www.w3.org/2000/svg' "
    "width='280' height='180'%3E%3Crect width='280' height='180' fill='%23eef1f4'/%3E"
    "%3Ctext x='140' y='96' font-family='sans-serif' font-size='15' fill='%2398a2ae' "
    "text-anchor='middle'%3ENo photo%3C/text%3E%3C/svg%3E"
)

CSS = """\
  :root {
    --bg: #f6f7f9;
    --card: #ffffff;
    --ink: #1c2430;
    --muted: #66707d;
    --line: #e4e8ee;
    --accent: #0b5cab;
    --price: #0a7a3c;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    background: var(--bg);
    color: var(--ink);
  }
  header {
    background: var(--card);
    border-bottom: 1px solid var(--line);
    padding: 20px 24px;
  }
  header h1 { margin: 0 0 4px; font-size: 22px; }
  header p { margin: 0; color: var(--muted); font-size: 14px; }
  .wrap { padding: 20px 24px 48px; }
  table {
    width: 100%;
    border-collapse: collapse;
    background: var(--card);
    border: 1px solid var(--line);
    border-radius: 10px;
    overflow: hidden;
  }
  thead th {
    text-align: left;
    font-size: 12px;
    text-transform: uppercase;
    letter-spacing: .04em;
    color: var(--muted);
    padding: 10px 12px;
    border-bottom: 2px solid var(--line);
    background: #fafbfc;
    position: sticky;
    top: 0;
  }
  tbody td {
    padding: 10px 12px;
    border-bottom: 1px solid var(--line);
    font-size: 14px;
    vertical-align: middle;
  }
  tbody tr:last-child td { border-bottom: none; }
  tbody tr:hover { background: #f2f7fd; }
  td.img { width: 150px; }
  td.img a { display: block; }
  td.img img {
    width: 140px;
    height: 90px;
    object-fit: cover;
    border-radius: 8px;
    border: 1px solid var(--line);
    display: block;
    background: #eef1f4;
  }
  a.stock { color: var(--accent); font-weight: 600; text-decoration: none; }
  a.stock:hover { text-decoration: underline; }
  td.price { font-weight: 700; color: var(--price); white-space: nowrap; }
  td.price.na { color: var(--muted); font-weight: 500; }
  .was { display: block; font-size: 11px; color: var(--muted); font-weight: 400; text-decoration: line-through; }
  .note { color: var(--muted); font-size: 13px; margin-top: 14px; }
  @media (max-width: 720px) {
    td.img { width: 96px; }
    td.img img { width: 88px; height: 58px; }
    tbody td, thead th { padding: 8px; font-size: 12px; }
  }
"""


# --------------------------------------------------------------------------
# HTTP helpers
# --------------------------------------------------------------------------
_CTX = None  # cached working SSL context


def _iter_ssl_contexts():
    import ssl
    try:
        yield ssl.create_default_context()
    except Exception:  # noqa: BLE001
        pass
    try:
        import certifi  # type: ignore
        yield ssl.create_default_context(cafile=certifi.where())
    except Exception:  # noqa: BLE001
        pass
    yield ssl._create_unverified_context()  # last resort


def fetch(url, timeout=TIMEOUT):
    """GET a URL, return decoded HTML. Raises on failure after retries.

    When AU_HTTP_PROXY is set (see README), a 403 — the WAF block that hits
    GitHub's runners on some dealer sites — is retried once through the proxy
    before giving up to the cache fallback.
    """
    try:
        return _fetch_direct(url, timeout)
    except RuntimeError as e:
        proxy = os.environ.get("AU_HTTP_PROXY", "").strip()
        if proxy and "HTTP 403" in str(e):
            return _fetch_via_proxy(url, timeout, proxy)
        raise


def _fetch_via_proxy(url, timeout, proxy):
    """One curl attempt through the proxy. curl handles the proxy's basic
    auth and the system trust store; --fail turns HTTP errors into a non-zero
    exit. The proxy URL carries credentials — never log it."""
    p = subprocess.run(
        ["curl", "-sSf", "-x", proxy, "--max-time", str(timeout),
         "-A", UA,
         "-H", "Accept: text/html,application/xhtml+xml",
         "-H", "Accept-Language: en-AU,en;q=0.9",
         url],
        capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"proxy fetch failed for {url} (curl exit {p.returncode})")
    print(f"[proxy] {url} fetched via proxy")
    return p.stdout


def _fetch_direct(url, timeout=TIMEOUT):
    """GET a URL directly, return decoded HTML. Raises on failure after retries."""
    global _CTX
    contexts = [_CTX] if _CTX is not None else list(_iter_ssl_contexts())
    last_err = None
    for ctx in contexts:
        for attempt in range(RETRIES + 1):
            try:
                req = urllib.request.Request(url, headers={
                    "User-Agent": UA,
                    "Accept": "text/html,application/xhtml+xml",
                    "Accept-Language": "en-AU,en;q=0.9",
                })
                with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
                    body = r.read().decode("utf-8", errors="ignore")
                    _CTX = ctx  # remember what works for the rest of the run
                    return body
            except urllib.error.HTTPError as e:
                last_err = e
                if e.code in (403, 429, 500, 502, 503, 504) and attempt < RETRIES:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise RuntimeError(f"HTTP {e.code} for {url}")
            except Exception as e:  # noqa: BLE001 - network/SSL errors are expected
                last_err = e
                if attempt < RETRIES:
                    time.sleep(1.0 * (attempt + 1))
                    continue
                break  # this context is not working -> try the next one
    raise RuntimeError(f"fetch failed for {url}: {last_err}")


# --------------------------------------------------------------------------
# Normalisation helpers
# --------------------------------------------------------------------------
def norm_interior(raw):
    """Map dealer-published interior strings to the official trim names."""
    if not raw:
        return None
    low = raw.strip().lower()
    if "ebony" in low or low in ("black",):
        return "Ebony Black"
    if "ivory" in low or low in ("white",):
        return "Ivory White"
    return raw.strip().title()


def money(n):
    return "$" + format(int(n), ",")


def is_er(trim):
    return bool(trim) and "extended range" in trim.lower()


# --------------------------------------------------------------------------
# Platform: Dealer Studio
# --------------------------------------------------------------------------
def scrape_ds(name, url):
    """Returns list of dicts with keys: stock, ext, km, price, url, img.

    Handles the three card templates seen on DS sites (h4.h6 trim, h6 trim,
    and plain-text cards without headings).
    """
    import urllib.parse
    html = fetch(url)
    if "carSearchCard" not in html:
        raise RuntimeError(f"listing page has no car cards (blocked/challenged?): {url}")
    cars = []
    host = re.match(r"(https?://[^/]+)", url).group(1)
    for card_raw in html.split("carSearchCard")[1:]:
        m = re.search(r'href="(/cars/demo-[^"]*starray-em-i[^"]*)"', card_raw)
        if not m:
            continue
        slug = m.group(1)
        card = re.sub(r"<script.*?</script>", " ", card_raw, flags=re.S)
        # plain text of the card for template-agnostic field detection
        text = re.sub(r"<!--\s*-->|<[^>]+>", " ", card)
        text = re.sub(r"\s+", " ", text)
        if re.search(r"\bjust sold\b|\bsold\b", text, re.I):
            continue  # sold
        if "extended range" not in text.lower():
            continue  # not an ER trim (Complete / Inspire / AWD)
        km_m = (re.search(r'data-testid="([\d,]+)km"', card)
                or re.search(r"([\d,]+)\s*km", text))
        stock_m = re.search(r"Stock No:\s*([A-Z0-9]+)", text)
        stock = stock_m.group(1) if stock_m else slug.rsplit("-", 1)[-1].upper()
        price_m = re.search(r'custom-price-colour">(\$[\d,]+)', card)
        img_m = re.search(r'src="(https://edge\.dealerstudio\.com\.au/photo/[^"]+)"', card)
        if not img_m:
            # Next.js template uses srcSet="/_next/image?url=<encoded>&w=..."
            ss = re.search(r'/_next/image\?url=(https%3A%2F%2Fedge\.dealerstudio\.com\.au%2Fphoto%2F[^&"]+)', card)
            if ss:
                img = urllib.parse.unquote(ss.group(1))
            else:
                img = None
        else:
            img = img_m.group(1)
        cars.append({
            "dealer": name,
            "stock": stock,
            "ext": None,          # filled from detail page
            "int": None,          # filled from detail page
            "km": km_m.group(1) if km_m else None,
            "price": price_m.group(1) if price_m else None,
            "was": None,
            "price_txt": "Enquire",
            "url": host + slug,
            "img": img,
        })
    return cars


def enrich_ds(car):
    """Detail page: interior colour, exterior colour, was-price, better image."""
    try:
        h = fetch(car["url"])
    except RuntimeError:
        return car
    m = re.search(r'"vehicleInteriorColor"\s*:\s*"([^"]+)"', h)
    if not m:
        m = re.search(r'interior_colour\\?"\s*:\s*\\?"([^"\\]+)', h)
    if m:
        car["int"] = norm_interior(m.group(1))
    m = re.search(r'"color"\s*:\s*"([^"]+)"', h)
    if m:
        car["ext"] = m.group(1).strip().title()
    m = re.search(r'was-price[^>]*>Was\s*<span[^>]*>(\$[\d,]+)', h)
    if m:
        car["was"] = m.group(1)
    m = re.search(r'<meta property="og:image" content="([^"]+)"', h)
    if m:
        car["img"] = m.group(1)
    # confirm price on detail page if listing had none
    if not car["price"]:
        m = re.search(r'custom-price-colour">(\$[\d,]+)', h)
        if m:
            car["price"] = m.group(1)
    return car


# --------------------------------------------------------------------------
# Platform: Digital Dealer
# --------------------------------------------------------------------------
def scrape_dd(name, url):
    cars = []
    seen_stocks = set()
    page_url = url
    pages_fetched = 0
    for _ in range(10):  # pagination guard
        try:
            html = fetch(page_url)
        except RuntimeError as e:
            print(f"  ! {name}: {e}", file=sys.stderr)
            if pages_fetched == 0:
                raise  # never got a single page -> let main() fall back to cache
            break  # later pages failed; keep what we have
        if "stock-item stockListItem" not in html and "ddDataLayer" not in html:
            err = RuntimeError(f"listing page has no stock markup (blocked/challenged?): {page_url}")
            print(f"  ! {name}: {err}", file=sys.stderr)
            if pages_fetched == 0:
                raise
            break
        pages_fetched += 1
        for card in html.split('<div class="stock-item stockListItem')[1:]:
            model_m = re.search(r'data-stockmodel="([^"]+)"', card)
            if not model_m or "starray" not in model_m.group(1).lower():
                continue
            # skip sold
            label = re.search(r'stockList_type label">\s*([^<]+?)\s*<!--', card)
            if label and "sold" in label.group(1).lower():
                continue
            badge_m = re.search(r'title-badge">([^<]+)', card)
            badge = badge_m.group(1).strip() if badge_m else ""
            if not is_er(badge):
                continue
            stock_m = re.search(r'data-stocknumber="([^"]+)"', card)
            stock = stock_m.group(1) if stock_m else "?"
            if stock in seen_stocks:
                continue
            seen_stocks.add(stock)
            price_m = re.search(r'data-stockprice="([^"]*)"', card)
            price_raw = (price_m.group(1) if price_m else "").strip()
            price = money(int(price_raw)) if price_raw.isdigit() and int(price_raw) > 0 else None
            km_m = re.search(r"([\d,]+)\s*km", card)
            href_m = re.search(r'href="([^"]+)"', card)
            img_m = re.search(r'src="(https://resource\.digitaldealer\.com\.au/[^"]+)"', card)
            base = re.match(r"(https?://[^/]+)", url).group(1)
            href = href_m.group(1) if href_m else ""
            cars.append({
                "dealer": name,
                "stock": stock,
                "ext": None,
                "int": None,
                "km": km_m.group(1) if km_m else None,
                "price": price,
                "was": None,
                "price_txt": "Call for price" if not price else None,
                "url": base + "/" + href.lstrip("/") if href else None,
                "img": img_m.group(1) if img_m else None,
            })
        # follow pagination
        nxt = re.search(r'<a href="([^"]*\?start=\d+)">Next</a>', html)
        if not nxt:
            break
        base = re.match(r"(https?://[^/]+)", url).group(1)
        path = nxt.group(1)
        page_url = base + path if path.startswith("/") else base + "/" + path
    return cars


def enrich_dd(car):
    """Detail page: exterior + interior colours, better image."""
    if not car["url"]:
        return car
    try:
        h = fetch(car["url"])
    except RuntimeError:
        return car

    def val(cls):
        m = re.search(r'<span class="val ' + cls + r'\s*">\s*(.*?)\s*</span>', h, re.S)
        return re.sub(r"\s+", " ", m.group(1)).strip() if m else None

    ext = val("Colour")
    if ext:
        car["ext"] = ext.title()
    trim = val("Trim")
    if trim:
        car["int"] = norm_interior(trim)
    m = re.search(r'<meta property="og:image" content="([^"]+)"', h)
    if m:
        car["img"] = m.group(1)
    return car


# --------------------------------------------------------------------------
# Platform: iMotor
# --------------------------------------------------------------------------
def scrape_imotor(name, url):
    html = fetch(url)
    if '"stockNumber"' not in html:
        raise RuntimeError(f"listing page has no vehicle records (blocked/challenged?): {url}")
    dec = json.JSONDecoder()
    cars = []
    seen = set()
    for m in re.finditer(r'\{"id":(\d+),', html):
        try:
            rec, _ = dec.raw_decode(html[m.start():])
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        if rec.get("make") != "Geely" or rec.get("model") != "Starray EM-i":
            continue
        if rec.get("vehType") != "Demo":
            continue
        sub = rec.get("stockSubname") or ""
        if isinstance(sub, dict):
            sub = sub.get("value", "")
        if not is_er(sub):
            continue
        vid = str(rec.get("id", ""))
        stock = str(rec.get("stockNumber", ""))
        key = stock or vid
        if key in seen:
            continue
        seen.add(key)
        price = rec.get("price") or 0
        qual = rec.get("priceQualifier") or ""
        was = rec.get("wasPrice") or 0
        odo = rec.get("odometer")
        colour = rec.get("colour")
        # detail URL + image from rendered cards
        det_m = re.search(r'href="(/demo-cars/for-sale/geely/starray-em-i/[^"]*/' + vid + r'/)"', html)
        img_m = re.search(r'(https://cdn\.images\.stock\.i-motor\.net\.au/vehicles/[a-z]+/' + vid + r'[^"\s]*\.(?:jpg|jpeg|png|webp))', html)
        base = re.match(r"(https?://[^/]+)", url).group(1)
        cars.append({
            "dealer": name,
            "stock": stock,
            "ext": (colour or "").strip().title() if colour else None,
            "int": None,          # from detail page
            "km": format(int(odo), ",") if isinstance(odo, (int, float)) else None,
            "price": money(price) if price and "enquire" not in qual.lower() and "call" not in qual.lower() else None,
            "was": money(was) if was and was > 0 else None,
            "price_txt": "Enquire",
            "url": base + det_m.group(1) if det_m else None,
            "img": img_m.group(1) if img_m else None,
        })
    return cars


def enrich_imotor(car):
    if not car["url"]:
        return car
    try:
        h = fetch(car["url"])
    except RuntimeError:
        return car
    m = re.search(r'"interior"\s*:\s*"([^"]+)"', h)
    if m:
        car["int"] = norm_interior(m.group(1))
    return car


# --------------------------------------------------------------------------
# Platform: Mattaki (Essendon)
# --------------------------------------------------------------------------
def scrape_mattaki(name, url):
    html = fetch(url)
    if "/demo-car/" not in html:
        raise RuntimeError(f"listing page has no vehicle links (blocked/challenged?): {url}")
    base = re.match(r"(https?://[^/]+)", url).group(1)
    cars = []
    for m in set(re.findall(r'href="(/demo-car/geely/starray-em-i/[^"/]+)/?"', html)):
        stock = m.rstrip("/").rsplit("/", 1)[-1]
        cars.append({
            "dealer": name,
            "stock": stock.upper(),
            "ext": None,
            "int": None,
            "km": None,
            "price": None,
            "was": None,
            "price_txt": "Enquire",
            "url": base + m + "/",
            "img": None,
            "_detail": base + m + "/",
        })
    # trim (badge) is only on the detail page -> filter there
    return cars


def enrich_mattaki(car):
    try:
        h = fetch(car["url"])
    except RuntimeError:
        return None  # cannot confirm trim -> drop
    badge_m = re.search(r"Mattaki\.Vehicle\.Badge\s*=\s*'([^']*)'", h)
    badge = badge_m.group(1) if badge_m else ""
    if not is_er(badge) or "awd" in badge.lower():
        return None
    m = re.search(r"Mattaki\.Vehicle\.Odometer\s*=\s*(\d+)", h)
    if not m:
        m = re.search(r"<dt>Kilometres</dt>\s*<dd>\s*([\d,]+)", h)
    if m:
        car["km"] = format(int(m.group(1).replace(",", "")), ",")
    m = re.search(r"<dt>Price</dt>\s*<dd>\s*\$([\d,]+)", h)
    if not m:
        m = re.search(r'actualPrice">\s*<p>\s*\$([\d,]+)', h)
    if m:
        car["price"] = "$" + m.group(1)
    m = re.search(r"<dt>Colour</dt>\s*<dd>\s*([A-Za-z][A-Za-z ]+?)\s*<", h)
    if m:
        car["ext"] = m.group(1).strip().title()
    # Mattaki sites publish no interior colour or photos
    car.pop("_detail", None)
    return car


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------
def price_value(car):
    p = car.get("price")
    if not p:
        return None
    try:
        return int(str(p).replace("$", "").replace(",", "").split(".")[0])
    except ValueError:
        return None


def render_row(car):
    url = escape(car.get("url") or "", quote=True)
    img = escape(car.get("img") or NO_PHOTO, quote=True)
    dealer = escape(car["dealer"])
    stock = escape(car["stock"])
    ext = escape(car["ext"]) if car.get("ext") else "&mdash;"
    intra = escape(car["int"]) if car.get("int") else "&mdash;"
    km = escape(car["km"]) if car.get("km") else "&mdash;"
    if price_value(car) is None:
        price_cell = f'<td class="price na">{escape(car.get("price_txt") or "Enquire")}</td>'
    else:
        was_html = f'<span class="was">was {escape(car["was"])}</span>' if car.get("was") else ""
        price_cell = f'<td class="price">{escape(car["price"])}{was_html}</td>'
    return (
        "    <tr>\n"
        f'      <td class="img"><a href="{url}" target="_blank" rel="noopener">'
        f'<img src="{img}" alt="{dealer} {stock}" loading="lazy"></a></td>\n'
        f"      <td>{dealer}</td>\n"
        f'      <td><a class="stock" href="{url}" target="_blank" rel="noopener">{stock}</a></td>\n'
        f"      <td>{MODEL}</td>\n"
        f"      <td>{ext}</td>\n"
        f"      <td>{intra}</td>\n"
        f"      <td>{km}</td>\n"
        f"      {price_cell}\n"
        "    </tr>"
    )


def build_notes(empty_dealers, stale, carsales=None):
    """Footer notes, shared by the JSON data and the legacy HTML render."""
    notes = [
        "Prices are drive-away as advertised; confirm with dealer.",
        "“—” = not published on the listing.",
        "Vehicles marked sold on dealer sites are excluded.",
    ]
    if stale:
        parts = [f"{n} (last scraped {d})" for n, d in stale.items()]
        notes.append("Live listing fetch failed for " + ", ".join(parts)
                     + " — dealer site unreachable/blocked from the build server; "
                       "showing the last successfully scraped data for those dealers.")
    if empty_dealers:
        notes.append("No Extended Range Starray EM-i demos found at: "
                     + ", ".join(empty_dealers) + ".")
    if carsales:
        bit = (f"carsales.com.au contributes {carsales['added']} listing(s) from sellers "
               f"not tracked above (a carsales car already listed by a dealer is skipped — "
               f"matched on stock number or price + km). Carsales blocks automated access, "
               f"so that source is only as fresh as its cache refresh "
               f"({carsales.get('scraped_at') or 'unknown'}).")
        if carsales.get("partial"):
            bit += " Last refresh was incomplete (blocked part-way); more listings may appear next refresh."
        notes.append(bit)
    return notes


def _num(s):
    """'$40,750' / '40750' / '2,022' -> int, else None."""
    if not s:
        return None
    try:
        return int(str(s).replace("$", "").replace(",", "").strip())
    except ValueError:
        return None


def merge_carsales(all_cars, path):
    """Turn carsales_cache.json listings into table rows.

    A carsales listing is skipped when the same vehicle is already tracked from
    a dealer site — matched on dealer stock number (exact) or price + km
    (fallback, since carsales hides the stock number on some listings).
    Returns (rows, info|None).
    """
    if not path or not os.path.exists(path):
        return [], None
    try:
        with open(path, encoding="utf-8") as f:
            cache = json.load(f)
    except Exception:  # noqa: BLE001 - corrupt cache is not fatal
        return [], None
    listings = cache.get("listings") or []

    dealer_stocks = {str(c.get("stock") or "").strip().upper()
                     for c in all_cars if c.get("stock")}
    dealer_pks = set()
    for c in all_cars:
        p, k = _num(c.get("price")), _num(c.get("km"))
        if p is not None and k is not None:
            dealer_pks.add((p, k))

    rows, dupes = [], 0
    for r in listings:
        stock = (r.get("stock") or "").strip().upper()
        p, k = _num(r.get("price")), _num(r.get("km"))
        if (stock and stock in dealer_stocks) or \
           (p is not None and k is not None and (p, k) in dealer_pks):
            dupes += 1
            continue
        if p is not None and p <= 0:
            p = None  # carsales hides the price on some listings ("price on request")
        rows.append({
            "dealer": "Carsales",
            "cond": r.get("cond") or None,
            "stock": r.get("stock") or "—",
            "ext": r.get("ext") or None,
            "int": r.get("int") or None,
            "km": f"{k:,}" if k is not None else None,
            "price": f"${p:,}" if p is not None else None,
            "was": None,
            "price_txt": None if p is not None else "Enquire",
            "url": r.get("url"),
            "img": r.get("img"),
        })
    info = {
        "added": len(rows),
        "dupes": dupes,
        "total": len(listings),
        "scraped_at": cache.get("scraped_at"),
        "partial": bool(cache.get("partial")),
    }
    return rows, info


def build_html(cars, notes):
    n_dealers = len({c["dealer"] for c in cars})
    rows = "\n".join(render_row(c) for c in cars)
    note = escape(" ".join(notes))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{TITLE}</title>
<style>
{CSS}</style>
</head>
<body>
<header>
  <h1>Geely Starray EM-i Inspire Extended Range P145 — Demo Cars (VIC)</h1>
  <p>{len(cars)} available across {n_dealers} dealers &middot; ordered by price (cheapest first)
  &middot; scraped {mel_stamp("%d %b %Y")} &middot; tap an image or stock number to open the car page</p>
</header>
<div class="wrap">
<table>
  <thead>
    <tr>
      <th></th>
      <th>Dealer</th>
      <th>Stock #</th>
      <th>Model</th>
      <th>Exterior</th>
      <th>Interior</th>
      <th>KM</th>
      <th>Price (drive away)</th>
    </tr>
  </thead>
  <tbody>
{rows}
  </tbody>
</table>
<p class="note">{note}</p>
</div>
</body>
</html>
"""


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def scrape_dealer(name, platform, url):
    if platform == "ds":
        return scrape_ds(name, url), enrich_ds
    if platform == "dd":
        return scrape_dd(name, url), enrich_dd
    if platform == "imotor":
        return scrape_imotor(name, url), enrich_imotor
    if platform == "mattaki":
        return scrape_mattaki(name, url), enrich_mattaki
    raise ValueError(f"unknown platform {platform}")


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description="Scrape Geely dealer sites and build the car table")
    ap.add_argument("--out", default=None,
                    help="optional standalone HTML output (legacy render, no filter)")
    ap.add_argument("--json", default=None,
                    help="optional data JSON output, consumed by site/index.html")
    ap.add_argument("--cache", default=os.path.join(here, "car_cache.json"),
                    help="JSON cache of last successful scrape per dealer "
                         "(fallback when a dealer site blocks the build server)")
    ap.add_argument("--no-cache", action="store_true", help="disable cache fallback")
    ap.add_argument("--carsales", default=os.path.join(here, "carsales_cache.json"),
                    help="carsales.com.au cache (see refresh_carsales.py); "
                     "carsales blocks the build server, so it is always cache-fed")
    ap.add_argument("--no-carsales", action="store_true",
                    help="skip the carsales.com.au source entirely")
    ap.add_argument("--only", default=None, help="comma-separated dealer names to scrape")
    ap.add_argument("--workers", type=int, default=8, help="parallel detail-page fetches")
    args = ap.parse_args()

    only = {s.strip().lower() for s in args.only.split(",")} if args.only else None
    all_cars = []
    empty_dealers = []
    stale = {}          # dealer -> date string of cached data used
    cache = {"dealers": {}}
    if not args.no_cache and os.path.exists(args.cache):
        try:
            with open(args.cache, encoding="utf-8") as f:
                cache = json.load(f)
        except Exception:  # noqa: BLE001 - corrupt cache is not fatal
            cache = {"dealers": {}}

    for name, platform, url in DEALERS:
        if only and name.lower() not in only:
            continue
        try:
            cars, enrich = scrape_dealer(name, platform, url)
        except Exception as e:  # noqa: BLE001 - listing fetch failed
            print(f"[{name}] LISTING FAILED: {e}", file=sys.stderr)
            cached = cache.get("dealers", {}).get(name)
            if not args.no_cache and cached and cached.get("cars"):
                cars = json.loads(json.dumps(cached["cars"]))  # deep copy
                stale[name] = cached.get("scraped_at", "unknown date")
                print(f"[{name}] using cached data from {stale[name]} ({len(cars)} cars)")
            else:
                empty_dealers.append(name)
                continue
        print(f"[{name}] {len(cars)} ER car(s) on listing")
        if name not in stale:
            time.sleep(SLEEP_BETWEEN_LISTINGS)

            # enrich detail pages in parallel
            if platform == "mattaki":
                with cf.ThreadPoolExecutor(max_workers=args.workers) as ex:
                    results = list(ex.map(enrich, cars))
                cars = [c for c in results if c is not None]
            else:
                with cf.ThreadPoolExecutor(max_workers=args.workers) as ex:
                    cars = list(ex.map(enrich, cars))
            print(f"[{name}] {len(cars)} ER car(s) after detail check")

            # update cache for dealers scraped live this run
            if not args.no_cache:
                cache.setdefault("dealers", {})[name] = {
                    "scraped_at": mel_stamp("%Y-%m-%d %H:%M"),
                    "cars": cars,
                }
        else:
            print(f"[{name}] {len(cars)} ER car(s) from cache")

        if not cars:
            empty_dealers.append(name)
        all_cars.extend(cars)

    # carsales.com.au: cache-fed source (the site blocks the build server),
    # deduped against everything the dealer sites contributed
    cs_rows, cs_info = [], None
    if not args.no_carsales:
        cs_rows, cs_info = merge_carsales(all_cars, args.carsales)
        if cs_info:
            print(f"[carsales] {cs_info['added']} listing(s) added, "
                  f"{cs_info['dupes']} deduped against dealer sites "
                  f"(cache refreshed {cs_info['scraped_at']})")
    all_cars.extend(cs_rows)

    # cheapest first; no-price last (stable)
    all_cars.sort(key=lambda c: (price_value(c) is None, price_value(c) or 0))

    n_dealers = len({c["dealer"] for c in all_cars})
    if args.json:
        data = {
            "title": TITLE,
            "subtitle": "Geely Starray EM-i Inspire Extended Range P145 — Demo Cars (VIC)",
            "scraped_date": mel_stamp("%d %b %Y"),
            "generated_at": mel_stamp("%Y-%m-%d %H:%M"),
            "cars": all_cars,
            "notes": build_notes(empty_dealers, stale, cs_info),
        }
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        print(f"\nWrote {args.json}: {len(all_cars)} cars, {n_dealers} dealers with stock")

    if args.out:
        html = build_html(all_cars, build_notes(empty_dealers, stale, cs_info))
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(html)
        print(f"Wrote {args.out}: {len(all_cars)} cars, {n_dealers} dealers with stock")

    if not args.json and not args.out:
        print(f"\nNothing written (pass --json and/or --out): "
              f"{len(all_cars)} cars, {n_dealers} dealers with stock")
    if stale:
        print("Served from cache (listing fetch failed): "
              + ", ".join(f"{n} ({d})" for n, d in stale.items()))
    if empty_dealers:
        print("Dealers with no ER stock: " + ", ".join(empty_dealers))

    if not args.no_cache:
        with open(args.cache, "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=1, ensure_ascii=False)
        print(f"Updated cache: {args.cache}")


if __name__ == "__main__":
    main()
