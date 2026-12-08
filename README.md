# Geely Starray EM-i Extended Range — Demo Cars (VIC)

Live table of all **Geely Starray EM-i Inspire Extended Range P145** demo cars across 19 Geely dealers in Victoria, scraped directly from dealer websites and ordered by price (cheapest first).

**🔗 View the table:** https://tuannam.github.io/geely/

## How it works

- `build_from_dealers.py` — stdlib-only scraper. Fetches each dealer's demo listing, keeps only Extended Range cars that aren't sold, enriches with detail pages (interior, was-price, best photo), and writes the data contract `data.json` (`--json`).
- `site/index.html` — the deployed page: static HTML that fetches `data.json` and renders the table client-side, with **exterior & interior colour filters** (all colours ticked by default; untick to hide them — colours are grouped into families, so "Shadow Black" hides with "Black").
- `.github/workflows/build-table.yml` — cron ticks hourly; the gate builds at most once per day, from 6:00 AM Melbourne (catch-up retries if a tick is skipped or a build fails), then deploys `site/index.html` + `data.json` to GitHub Pages. Manual runs: **Actions → Build car table → Run workflow**.
- `car_cache.json` — last-good data for South Yarra & Footscray, whose sites block GitHub's server IPs (403 WAF). When those sites are unreachable from the runner, the cached data is served instead and noted on the page. Run the scraper locally after their stock changes to refresh the cache.
- `carsales_cache.json` — carsales.com.au listings for the same model/state (see below). Committed; the CI build merges it in and dedupes against the dealer-site cars.
- `refresh_carsales.py` — refreshes the carsales cache (residential machine + browser cookies; see below).

## carsales.com.au source

The search page ([Geely Starray EM-i · Inspire Extended Range badge · VIC](https://www.carsales.com.au/cars/geely/starray-em-i/inspire-extended-range-badge/victoria-state/)) adds listings from Geely dealers we don't track, plus dealer-new/used and MY27 order cars. carsales sits behind PerimeterX bot protection: **GitHub's runners get a permanent 403**, and plain curl from a residential IP trips the captcha after a few rapid hits. Only a real browser session gets through, so carsales is a **cache-fed source**:

1. `carsales_cookies.txt` (gitignored — personal session credentials, never commit) holds the cookie header copied from a browser request (DevTools → Copy as cURL). PX cookies rotate and expire within days; refresh the file when requests start returning 403.
2. Search pages: pagination is a JS postback (URL params like `?page=2` don't work), so pages 2–3 must be dumped from a real browser (open the search URL, click **Next**, dump HTML — e.g. via the `bsk` browser skill). Page 1 can be fetched with `--fetch-p1`.
3. `refresh_carsales.py` parses the JSON-LD from the three page dumps (id/name/price/km/image/URL + condition label), then fetches every listing's detail page with the cookies (3 s spacing, incremental saves, resume-safe) to get the **dealer stock ID, exterior/interior colour and seller type**, and writes `carsales_cache.json`.
4. `build_from_dealers.py` merges the cache: a carsales listing is **skipped when the same car is already on a dealer site** (matched on dealer stock number, or price + km as fallback). The rest are added with dealer "Carsales" and a condition tag (Dealer demo / Dealer new / Dealer used / Order) — carsales doesn't publish seller names.

Refresh flow (on the Mac, with fresh cookies):

```bash
python3 refresh_carsales.py --page1 p1.html --page2 p2.html --page3 p3.html
git add carsales_cache.json && git commit -m "refresh carsales cache" && git push
```

Run locally:

```bash
python3 build_from_dealers.py --json site/data.json   # scrape -> site/data.json (gitignored)
(cd site && python3 -m http.server 8000)              # view at http://localhost:8000
python3 build_from_dealers.py --only Geelong,Burwood --json site/data.json
python3 build_from_dealers.py --out car.html          # legacy standalone HTML (no filter)
```

## Dealer sources (19)

| Dealer | Demo cars page |
|--------|----------------|
| Ferntree Gully | https://www.geelyferntreegully.com.au/search/demo-cars |
| Ringwood | https://www.geelyringwood.com.au/stock/demo-geely-for-sale-ringwood/ |
| Berwick | https://www.geelyberwick.com.au/search/demo-cars |
| Brighton (Gardenvale) | https://www.geelybrighton.com.au/search/demo-cars |
| South Yarra | https://geelysouthyarra.com.au/demo-cars/ |
| Sunbury | https://www.geelysunbury.com.au/search/demo-cars |
| Chadstone (Oakleigh) | https://www.geelychadstone.com.au/search/demo-cars |
| Cranbourne | https://www.geelycranbourne.com.au/search/demo-cars |
| Doncaster | https://www.geelydoncaster.com.au/search/demo-cars |
| Footscray | https://geelyfootscray.com.au/demo-cars/ |
| Werribee (Hoppers Crossing) | https://www.geelywerribee.com.au/search/demo-cars |
| Geelong | https://www.geelygeelong.com.au/search/demo-cars |
| Epping | https://www.geelyepping.com.au/search/demo-cars |
| Burwood | https://www.geelyburwood.com.au/search/demo-cars |
| Lilydale | https://www.geelylilydale.com.au/search/demo-cars |
| Frankston | https://geelyfrankston.com.au/search/demo-cars |
| Essendon | https://www.geelyessendon.com.au/demo-car/list/ |
| Preston (Ralph D'Silva) | https://www.ralphdsilvageely.com.au/stock/demo-geely-for-sale-preston/ |
| Deer Park | https://www.geelydeerpark.com.au/stock/demo-geely-for-sale-deer-park/ |

## Notes

- Prices are drive-away as advertised; confirm with the dealer.
- Sold cars are excluded; Ringwood, Berwick, Brighton and Werribee currently have no Extended Range stock.
- Essendon excludes the AWD grade; its listings publish no photos or interior colours.
