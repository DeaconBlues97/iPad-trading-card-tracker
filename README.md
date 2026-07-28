# Trading Card Tracker

A personal, fully local collection manager for **Magic: The Gathering** and
**Pokémon TCG** cards. Photograph cards with your phone, let Claude identify
the exact printing, track market values over time, and watch for underpriced
listings — all from a single `./run.sh` on your own machine. No cloud, no
accounts, no auth.

## Quick start

```bash
./run.sh
```

First run creates a Python venv, installs dependencies, builds the frontend,
generates a self-signed HTTPS certificate, and starts the server. Then:

1. Copy your API keys into `.env` (created from `.env.example` on first run —
   see [API keys](#api-keys)) and restart.
2. Build the local card database (one-time, refresh when new sets release):

   ```bash
   .venv/bin/python backend/cli.py ingest-mtg       # Scryfall bulk data, ~10 min
   .venv/bin/python backend/cli.py ingest-pokemon   # pokemontcg.io, ~5 min
   ```

3. Open `https://<your-LAN-IP>:8443` on your phone (the script prints the
   exact URL) or `https://localhost:8443` on this machine.

### Phone camera & the HTTPS certificate

Mobile Safari only allows the live camera preview on HTTPS pages, so
`run.sh` serves the app with a self-signed certificate. The first time you
open it on your phone, Safari warns about the certificate — tap **Show
Details → visit this website** and everything works from then on.

To remove the warning permanently (optional): AirDrop or email
`certs/cardtracker.crt` to your phone, install the profile
(Settings → General → VPN & Device Management), then enable it under
Settings → General → About → Certificate Trust Settings. Note the certificate
embeds your computer's LAN IP; if your IP changes, `run.sh` regenerates it.

If you'd rather skip HTTPS entirely: `./run.sh --http` — capture then uses
the native camera app (no live alignment overlay) which works fine over HTTP.

## Install it as an app on your phone

The tracker is a PWA: once the server is running, open
`https://<your-LAN-IP>:8443` in Safari on your iPhone/iPad, tap the **Share**
button, then **Add to Home Screen**. You get a home-screen icon that launches
full-screen — no Safari chrome — straight into the capture page. The app shell
is cached by a service worker, so it opens instantly; it still needs your
computer's server reachable on the network to identify cards and load data
(everything lives on your machine by design).

Tip: accept the certificate warning in Safari *before* adding to Home Screen.
For a no-warning experience, trust the certificate first (see below).

## Using it

- **Capture** — point the camera at a card inside the guide and tap. The
  shutter re-arms instantly so you can work through a stack. Each photo is
  cropped/deskewed with OpenCV, downscaled, and sent to Claude
  (`claude-sonnet-4-6`), which reads the printing info (bottom-left set
  code/number on Magic cards, the `4/102`-style number bottom-right on
  Pokémon cards). The result is matched against the **local** card database —
  no per-photo calls to Scryfall or pokemontcg.io. You confirm from the top-3
  candidates (keys `1/2/3`, `Enter` for the top match, `S` to skip); above
  the auto-confirm threshold (Settings, default 95%) cards are added without
  asking. Re-processing the same photo is free (cached by image hash).
  Drag-and-drop a folder of photos onto the page for batch runs. Condition
  defaults to NM; foil is a manual toggle since glare makes it unreliable to
  detect. If you photograph a card you already own, it offers to increment
  quantity instead of duplicating. Originals are kept in `photos/`.
- **Collection** — grid and table views, filter by game/set/rarity/condition,
  sort by value, tap a card to edit or delete. CSV export/import as a backup
  path.
- **Value** — "Refresh prices" fetches current market prices for the whole
  collection in one batched run (Scryfall for Magic; TCGplayer prices via
  pokemontcg.io for Pokémon, Cardmarket € as fallback). Prices are only ever
  *appended* to history, so the dashboard can chart total value over time and
  show gainers/losers since the previous refresh, plus cost basis vs current
  value where you've entered what you paid. If a source is down you keep the
  last known prices with their timestamp — never blanks or zeros.
- **Deals** — keep a watchlist with a target price and minimum acceptable
  condition per card. "Find deals" searches active eBay fixed-price listings
  via the official Browse API and flags anything meaningfully below the
  current market value for that exact printing, with shipping included,
  seller rating shown, and a link out. Sortable by % below market. No
  scraping, no auto-buying.

## API keys

All keys go in `.env` (gitignored; `.env.example` is the template).

| Key | Needed for | Where to get it |
|---|---|---|
| `ANTHROPIC_API_KEY` | Photo identification | [platform.claude.com](https://platform.claude.com) → API keys. Each photo costs a fraction of a cent with `claude-sonnet-4-6`. |
| `POKEMONTCG_API_KEY` | Pokémon catalog + prices | Free at [dev.pokemontcg.io](https://dev.pokemontcg.io/). Works without it but shares a small anonymous rate limit. |
| `EBAY_CLIENT_ID` / `EBAY_CLIENT_SECRET` | Deal finder | Free developer account at [developer.ebay.com](https://developer.ebay.com) → create an application → **production** keyset (App ID / Cert ID). Production approval can take a few days; everything else works without these. |

Scryfall needs no key.

## Backups

Your entire collection — cards, price history, watchlist, settings — lives in
**`collection.db`** in the project root. Copy that one file and you're backed
up (CSV export exists as a human-readable second copy). `catalog.db` (the
cached card databases) and `photos/` are regenerable/nice-to-have.

## Architecture

```
backend/            FastAPI (Python 3.11+)
  app/carddb/       Scryfall bulk ingest, pokemontcg.io ingest, matcher
  app/identify/     OpenCV crop/deskew -> Claude vision -> local match
  app/pricing.py    batched price refresh, append-only history, dashboard
  app/deals.py      eBay Browse client + market comparison
  cli.py            ingest / match / search / identify from the terminal
frontend/           React + Vite, served by FastAPI in production
collection.db       your data (single file, back this up)
catalog.db          cached card databases (regenerable)
photos/             original card photos
```

CLI test harness (useful before trusting the UI):

```bash
.venv/bin/python backend/cli.py match --game mtg --set-code lea --number 232
.venv/bin/python backend/cli.py search --game pokemon charizard
.venv/bin/python backend/cli.py identify path/to/photo1.jpg photo2.jpg
```

Tests: `cd backend && ../.venv/bin/python -m pytest`

## Notes & caveats

- API integrations (Scryfall, pokemontcg.io, eBay Browse) were written
  against each provider's current documented behavior, but this project was
  built in an environment that couldn't reach those APIs live — the clients
  are covered by fixture-based tests instead. If a provider has drifted,
  errors will surface clearly in the UI/CLI rather than corrupting data.
- Rate limits are respected by design: Scryfall calls are spaced and batched
  (75 cards/request), pokemontcg.io is paced under its 30 req/min throttle.
- Prices are point-in-time market aggregates, not appraisals; condition is
  not factored into market value.
