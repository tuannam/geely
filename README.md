# Geely Starray EM-i Extended Range — Demo Cars (VIC)

Live table of all **Geely Starray EM-i Inspire Extended Range P145** demo cars across 19 Geely dealers in Victoria, scraped directly from dealer websites and ordered by price (cheapest first).

**🔗 View the table:** https://tuannam.github.io/geely/

## How it works

- `build_from_dealers.py` — stdlib-only scraper. Fetches each dealer's demo listing, keeps only Extended Range cars that aren't sold, enriches with detail pages (interior, was-price, best photo), and writes the data contract `data.json` (`--json`).
- `site/index.html` — the deployed page: static HTML that fetches `data.json` and renders the table client-side, with **exterior & interior colour filters** (all colours ticked by default; untick to hide them — colours are grouped into families, so "Shadow Black" hides with "Black").
- `.github/workflows/build-table.yml` — cron ticks hourly; the gate builds at most once per day, from 6:00 AM Melbourne (catch-up retries if a tick is skipped or a build fails), then deploys `site/index.html` + `data.json` to GitHub Pages. Manual runs: **Actions → Build car table → Run workflow**.
- `car_cache.json` — last-good data for South Yarra & Footscray, whose sites block GitHub's server IPs (403 WAF). When those sites are unreachable from the runner, the cached data is served instead and noted on the page. Run the scraper locally after their stock changes to refresh the cache.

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
