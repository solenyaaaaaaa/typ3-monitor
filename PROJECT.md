# typ3-monitor (multi-site drop monitor)

Polls a configured list of cannabis storefronts every minute and emails on drops, restocks, and new variant options.

## Architecture (as of 2026-08-31)

**Trigger:** none. The workflow triggers itself. `.github/workflows/poll.yml` runs a single job that polls in a loop (`.github/scripts/poll_loop.sh`, 5h30m at 60s intervals) and dispatches its own successor as it exits (`.github/scripts/handoff.sh`). `workflow_dispatch` is a documented exception to GitHub's rule that `GITHUB_TOKEN` cannot trigger workflows, so the handoff needs no PAT and there is no credential to expire. Requires `permissions: actions: write`.
**Watchdog:** GitHub Actions native `schedule: */5` restarts the chain if a run dies without handing off. It is NOT the primary trigger and must never be relied on as one - measured 2026-08-28..31, GitHub fired it 17 times in 3 days with gaps of 2h to 7.6h. It earns its place because it needs no token, so it cannot fail for the same reason the handoff would.
**Concurrency:** group `drop-monitor-loop`, `cancel-in-progress: false`. Exactly one loop alive; a watchdog firing mid-loop queues instead of killing it, and GitHub starts the queued run the moment the loop exits, which doubles as a second handoff path. Do NOT set `cancel-in-progress: true` - that is the config that caused "No jobs were run" failure emails in May.

**Why no external scheduler:** the every-minute trigger died twice, both times because a free third party went away silently. cron-job.org auto-disabled itself 2026-05-26. Google Cloud Scheduler (`drop-monitor-trigger`, project `drop-monitor-497817`) stopped 2026-08-28 17:49 UTC when the GCP free trial expired, and went unnoticed for 3 days at 0.40% coverage. Its logs showed dispatches returning 204 right up to the end, so nothing was misconfigured - the service was simply switched off underneath it. Adding a better third-party scheduler would not fix the class of failure; removing the dependency does.
**Runner:** GitHub Actions (public repo `solenyaaaaaaa/typ3-monitor`, unlimited free minutes) runs `monitor.py`.
**Failure detection:** healthchecks.io dead-man's-switch. `monitor.py` pings `HEALTHCHECK_URL` (repo secret) every run; if pings stop ~15 min, healthchecks.io emails shlomotess@gmail.com from its own infra. This is what was missing when cron-job.org died silently.
**Cost:** $0. (A GCP VM was rejected because the required external IP costs ~$3/mo.)

Nothing outside GitHub needs managing. To pause polling, disable the workflow; to resume, re-enable it and dispatch it once to restart the chain (the watchdog would also restart it, just slower). The old Cloud Scheduler job and its GCP project are no longer used.

## Status — 2026-05-06

- **Multi-site, 10 sites configured, 9 enabled** (High Alpine disabled; config in `config.json`):
  1. **TYP3 Cannabis** (`typ3cannabis.com/store`) — alerts on new product drops and restocks; ignores known merch.
  2. **Hemp Barn — Living Soil** (`thehempbarn.com/product/livingsoil/`) — alerts only on **new strains** whose section of the product short-description contains `special`, `all time`, or `10/10` (case-insensitive). Other new strains are silently logged.
  3. **Hemp Barn — Organic Soil** (`thehempbarn.com/product/organicsoil/`) — same rule as Living Soil: only new strains with `special`, `all time`, or `10/10` in the description.
  4. **Caregiver Pharms** (`caregiverpharms.com/collections/all`) — **narrowed 2026-09-10 to two alerts only**: `SMALLS_BACK` when an ounce of smalls/micros becomes available on any product, and `NEW_VARIANT` when a size option appears that the shop has NEVER offered on any product. Ordinary restocks of existing sizes are silent, and a brand-new STRAIN is silent too — only a never-before-seen SIZE counts as new here. The known-size vocabulary lives in `state.sites.caregiverpharms.known_variant_titles` and is normalised (lowercased, abbreviation periods dropped, decimals kept) because the shop writes the same size both "1 oz (28g) Smalls and Micros" and "1 Oz. (28g) Smalls and Micros"; without that a re-spelling would read as a new size.
  5. **Flow Gardens** (`flowgardens.com/products.json`, every page). **New Type 2 listings added 2026-11-29**, see "Flow Gardens new Type 2 listings" below. The smalls watch, **rewritten 2026-09-09**: The shop split its single `smalls` handle into one product per type on 2026-08-12, so the type now lives in the PRODUCT title, not the strain name, and a watched type may have no product at all. Scans the whole catalog for smalls/smallz products ("Small Batch" and "Assorted Small Buds" excluded) and alerts both when a smalls product of a watched type is listed and when a new strain is added to one. Configurable via `flowgardens_smalls.allowed_types` (currently `[2]`; there is no Type 2 Smallz product as of 2026-09-09).
  6. **Five Leaf Wellness** (`fiveleafwellness.com`) — polls the WooCommerce **Store API** (`/wp-json/wc/store/v1/products`) and alerts when a product whose authoritative `categories` include a target tier (default `top-shelf`; `mid-tier` excluded) newly appears. Tier membership is re-checked every run, so a product categorised Top Shelf *after* it first drops still alerts once. Configurable via `fiveleafwellness.target_categories`.
  7. **Beleafer — Indoor Hemp Flower** (`beleafer.com/product-category/hemp-flower/indoor/`) — alerts only when a new product appears AND its **product summary block** contains a "Type 2" designation. Type detection uses `\btype\s*N\b` regex; the scan is scoped to the WooCommerce `product-summary` block so the site's `blfr.type3` Instagram link in the footer does not false-match. The product page is re-checked every run until it matches or an 8h window lapses (see "Site-wide audit" below), so a Type 2 designation added after the product is first listed is not missed. Configurable via `beleafer_indoor.allowed_types`. Every request goes out with a current browser fingerprint (`impersonate: true`); the host 403s anything else, which kept this site dark 2026-09-14 to 2026-10-13 (see "Beleafer's 29-day outage" below). Since 2026-12-03 the listing and each product's summary text come from the WooCommerce Store API (`products_api_url`, `api_category: indoor`), with the category page and product pages as the fallback; see "Beleafer runner bot check (2026-12-03)" below.
  8. **High Alpine Genetics** (`highalpinegenetics.com`) — **DISABLED 2026-09-09**: the shop migrated Weebly to Shopify and now sells seeds only, and this adapter suppresses seeds, so it could never alert. Re-enable only if the shop carries flower again; see `disabled_reason` in `config.json`. Historical behaviour: Weebly shop mixing seeds and flower in one search listing; alerts when a new **non-seed** product whose name or description contains a `Type N` matching `allowed_types` (default `[1, 2]`) appears. Seeds are detected by name (`seed`/`fem`/`feminized`) and description cues, then suppressed. Re-checks each not-yet-matched product every run (same helper as Beleafer), so a type designation added after listing is caught.
  9. **Antheia Farms** (`antheiafarms.myshopify.com`) — Shopify collection (`/collections/all/products.json`); alerts when a product becomes purchasable: an existing product going sold-out → available (restock/drop), or a brand-new product appearing already in stock. All products are sold out ahead of the scheduled ~Aug 22 drop, so the first run seeds and an availability transition fires later. A new sold-out product is recorded silently and alerts when it flips available. Added 2026-06-22.
  10. **VERITAS** (`veritasthca.com/veritas-drop-menu/` + its WooCommerce Store API) — **added 2026-10-13, two alerts only**: `ROSIN_5G` when rosin or hash can be bought in 5 g or less, and `EXOTIC_OZ` when an ounce (zip) of flower the vendor labels "Exotic" is on offer. Everything else is silent by design. Polled every 3 minutes. See "VERITAS (2026-10-13)" below before touching it.
- Cloud workflow runs every 5 min on a fresh Ubuntu runner; commits updated `state.json` back to `main`. Verified green after the multi-site upgrade.
- Local Windows scheduled task: **disabled** (still registered) so cloud is the only sender.
- Email: aggregated, one per run, sectioned by site. Subject prefix `[Drop Monitor]`.

## How it works

`monitor.py` runs through each enabled site once per invocation:

1. **Fetch** site-specific snapshot (HTML scrape for TYP3 + Hemp Barn; Shopify `/products.json` for Caregiver Pharms, Flow Gardens, and Antheia Farms; WooCommerce Store API for Five Leaf Wellness and VERITAS, the latter plus its drop-menu page).
2. **Diff** against the previous snapshot stored under `state.sites.{site_name}` in `state.json`.
3. Each adapter emits zero or more typed alerts:
   - `DROP` — TYP3 new in-stock product
   - `RESTOCK` — TYP3 previously unavailable → available (Caregiver no longer emits this; see site 4)
   - `NEW_PRODUCT` — Five Leaf / Beleafer / Flow Gardens new qualifying product (Caregiver no longer emits this)
   - `NEW_STRAIN` — Hemp Barn / Flow Gardens new strain option
   - `SMALLS_BACK` — Caregiver ounce of smalls/micros becoming available
   - `NEW_VARIANT` — Caregiver size option never offered on any product before
   - `ROSIN_5G` — VERITAS rosin/hash buyable in 5 g or less
   - `EXOTIC_OZ` — VERITAS ounce of flower labelled Exotic
   - `NEW_LISTING` — Flow Gardens product tagged/titled Type 2 newly published or re-published
   - `IN_STOCK` — Flow Gardens Type 2 listing that went up sold out, first time it is buyable
4. After all sites run, alerts are aggregated into **one email** with a section per site. On Windows it also fires a toast + beep + browser tab per alert.
5. State is saved atomically. First run for any site only seeds — never alerts.
6. One site's failure (network blip, parse error) is logged but does not stop other sites from running. Three consecutive real fetch/diff failures for the same enabled site mark the run unhealthy and send Healthchecks a `/fail` ping with a concise diagnostic in the run log. A successful fetch and diff clears that site's counter; intentional `min_interval` skips do neither. SMTP delivery failure is immediately unhealthy. Healthcheck responses are HTTP-status checked.

**Hemp Barn keyword re-check (added 2026-06-17):** the two Hemp Barn sites match each not-yet-alerted strain's description against the keywords (`special`, `all time`, `all-time`, `10/10`) on *every* run, not just the run the strain first appears. A match fires one alert and records the strain in that site's `alerted` set in `state.json`; an unmatched strain keeps being re-checked on later runs. Rationale: the vendor often adds a strain to the dropdown minutes before its description is written, which previously dropped the match silently (e.g. "Diesel Burger" hit the dropdown 2026-06-16 19:47 UTC, its "special" description landed 19:51 UTC, so the first-appearance-only check never saw it). The re-check shipped in "start clean" mode: every strain already on the page when it deployed was seeded as `alerted`, so it did not retro-fire on the existing catalog (Diesel Burger included).

**Five Leaf Wellness rewrite (added 2026-06-19):** switched from scraping product detail pages for the literal words "top shelf" to reading the WooCommerce Store API (`/wp-json/wc/store/v1/products`) and matching each product's authoritative `categories` against `target_categories` (default `top-shelf`). The old scan missed real top-shelf drops because a product's tier renders only as a category link in the site nav (deliberately excluded to avoid false matches), so it was invisible unless those words also happened to appear in the description text; it also never re-checked a product after first sighting, so a product moved into Top Shelf after it first appeared was lost. The new adapter re-checks category membership every run (late-categorised drops still alert), tracks a per-site `alerted` set, and deployed start-clean (current top-shelf members seeded as `alerted`, old keyword-matched products carried forward). Note: this site has no `top-tier` category, so the old `top tier` keyword matched nothing. **Site-wide audit + shared re-check helper (added 2026-06-19):** every adapter was audited for the "evaluate once at first sighting, never re-check" bug. **Safe as-is:** TYP3 (re-evaluates stock each run; a new-but-sold-out product is caught by the RESTOCK path), Caregiver (new products always alert; stock/smalls are re-evaluated transitions), Flow Gardens (the Type-N discriminator is part of the strain-name identity key, so a relabel is a new entry that re-evaluates). **Fixed:** Beleafer and High Alpine both scanned a separately-fetched detail page once and never again. Both now use a shared `recheck_listing_diff()` helper in `monitor.py` that re-checks each not-yet-matched product every run until it matches (alert once; tracked via a per-URL `alerted` flag under a `v:2` state schema) or an 8h `recheck_window_hours` lapses, with a per-run fetch cap (`DEFAULT_MAX_RECHECKS_PER_RUN`, 25) as a load guard. Deployed start-clean (current listings seeded as handled). High Alpine is Weebly (no Store API), so unlike Five Leaf it cannot move to category membership and relies on the re-check instead.

**Email delivery hardening (added 2026-06-19):** `email_alerts()` now retries the SMTP send up to 3 times (`email_retry_attempts`, exponential backoff) before giving up, so a transient Gmail/network hiccup no longer drops a run's alerts. A live `test-email` workflow run on 2026-06-19 confirmed end-to-end delivery to `EMAIL_TO`. **Persistent-failure notification:** if all retries fail, the run pings the healthcheck's `/fail` endpoint (`ping_healthcheck(success=False)`), so healthchecks.io flags the check down and notifies the user from its own infrastructure - independent of the SMTP that just failed - within that run. The undelivered alert is not re-sent (state still advances), so the notification is the recovery signal to go check the logs/site; a later healthy run pings the base URL and clears the check. Needs `HEALTHCHECK_URL` set (it is). `email_alerts()` returns a delivered/failed bool that `main()` feeds to `ping_healthcheck`. Historical note: a product matched during local development and committed into the initial `state.json` (Five Leaf "Super Boof") was never emailed, because the live cloud monitor saw it already in the seed and never treated it as new.

**Generic health reporting (2026-09-09):** a site becomes unhealthy after three consecutive attempted fetch or diff failures; each persistent-failure run pings Healthchecks `/fail`, while a successful fetch and diff clears that site's counter and a healthy run uses the normal heartbeat. Intentional `min_interval` skips preserve the existing counter but do not increment or clear it. Disabled sites are removed from health accounting. SMTP delivery failures remain immediately unhealthy. Heartbeat HTTP status is validated and diagnostics never log the heartbeat URL.

## Files

- `monitor.py` — main script
- `config.json` — user-editable settings (URL, ignore list, alert toggles, email recipient)
- `state.json` — catalog snapshot (created on first run; do not edit by hand)
- `monitor.log` — append-only run log
- `run.bat` — manual runner (uses `python.exe` so console output is visible)
- `requirements.txt` — `requests`, `winotify`
- `%APPDATA%\typ3-monitor\secrets.json` — SMTP credentials (Gmail App Password). Outside the project folder so it does not get synced by OneDrive.

## Cloud schedule (active)

- Repo: `solenyaaaaaaa/typ3-monitor` (private)
- Workflow: `.github/workflows/poll.yml`
- Trigger: cron `*/5 * * * *` (every 5 min) plus `workflow_dispatch` for manual runs
- Runner: `ubuntu-latest`
- Secrets: `SMTP_USER`, `SMTP_PASSWORD` (encrypted, set via `gh secret set`)
- State persistence: each run commits `state.json` back to `main` with message `state: update [skip ci]`
- Free-tier usage: ~12 sec/run × 288 runs/day = ~58 min/day = well within the 2,000 free min/month for private repos

Manage from any shell with `gh` installed:
- Trigger poll now: `gh workflow run poll.yml`
- Send test email: `gh workflow run test-email.yml`
- List recent runs: `gh run list --workflow=poll.yml --limit 10`
- View a run's logs: `gh run view <id> --log`
- Pause cloud schedule: `gh workflow disable poll.yml`
- Resume: `gh workflow enable poll.yml`

GitHub Actions UI: https://github.com/solenyaaaaaaa/typ3-monitor/actions

## Local scheduled task (disabled, kept as fallback)

- Name: `TYP3 Drop Monitor`. Currently `State: Disabled` so it does not fire.
- If you ever want to fall back to local-only polling: disable the cloud workflow first (`gh workflow disable poll.yml`), then `Enable-ScheduledTask -TaskName "TYP3 Drop Monitor"`. Running both at once causes duplicate emails.
- Remove entirely: `Unregister-ScheduledTask -TaskName "TYP3 Drop Monitor" -Confirm:$false`.

## Tweaking behavior

Edit `config.json` in the repo (commit + push to take effect on cloud runs). Top-level keys:

- `email_enabled`, `email_to`, `email_subject_prefix` — email config
- `show_toast` / `play_sound` / `open_browser_on_alert` — Windows-only desktop alert channels (no-ops on the Linux runner)
- `user_agent`, `timeout_sec` — HTTP defaults applied to every site

Per-site config blocks (`typ3`, `hempbarn_livingsoil`, `caregiverpharms`, `flowgardens_smalls`) each have:

- `enabled: true|false` — toggle the site on/off
- Site-specific URLs / parsing parameters
- `typ3.ignore_handles` — slugs that never trigger alerts (all known merch + `test-payment`)
- `caregiverpharms.smalls_keywords` — substrings used to identify the "smalls/micros" variant (default: `["smalls", "micros"]`)

Adding a new site = a new adapter class in `monitor.py` + an entry in `SITE_CLASSES` + a config block. Each site implements `fetch()` and `diff()`. Also add the shop's domain to the troubleshooting routine's network allowlist (see "Auto-troubleshooting" below), or the routine cannot reach it when the site breaks.

Send a one-off test email anytime:
```
gh workflow run test-email.yml -R solenyaaaaaaa/typ3-monitor   # from cloud
"%LOCALAPPDATA%\Programs\Python\Python312\python.exe" monitor.py --test-email   # from this PC
```

If you ever rotate the Gmail App Password: update both `%APPDATA%\typ3-monitor\secrets.json` (local) and the GitHub repo secret (`gh secret set SMTP_PASSWORD --body <new>`).

## Design invariant: never aggregate availability across variants (2026-08-07)

A per-product "is anything in stock" boolean cannot detect a restock. If a
product keeps even one slow-moving variant permanently in stock, the aggregate
never goes False, so it can never transition back to True, so no RESTOCK ever
fires — no matter how many other sizes sell out and return.

This shipped as a real miss. On 2026-08-06 23:53 UTC, Caregiver Pharms dropped
Blueberry Chem #7 and #23 one second apart. #7 alerted; #23 did not. #7 had gone
fully sold out earlier that day, so its aggregate flag had a False to return
from. #23 had held its `1 Oz. (28g) Baller Ounce - All Top Colas` variant in
stock continuously since at least 08-01 (verified across 291 sampled `state.json`
commits), so its 3.5g / 14g / 28g restock was invisible. Four of the six products
in that feed carried an in-stock Baller Ounce and were equally blind.

`CaregiverPharmsSite` and `AntheiaFarmsSite` now store `variants: {title: bool}`
and alert when any individual variant goes sold-out to available, naming the
sizes. `any_available` is retained only for NEW_PRODUCT wording.

Rules for any future site class:
- Alert on the finest-grained availability signal the feed exposes. Never
  `any()` a list of variants into one boolean and diff that.
- When the shape of a stored state entry changes, seed the new field on first
  sight without alerting, or the deploy emits an alert for every currently
  available item. Both classes above do this by treating a missing `variants`
  key as "seed silently this run."
- Keep dedicated alert kinds (e.g. `SMALLS_BACK`) out of the generic per-variant
  path so one event does not emit two emails.

## Design invariant: chunk boundaries must not depend on the current catalog (2026-08-25)

Hemp Barn descriptions are one block of `<p><strong>Strain (genetics)</strong>text</p>`
paragraphs. The parser split that block by looking for the headings of strains
currently in the variations dropdown, and ran each chunk to the next such
heading. That is wrong whenever the page contains a heading the dropdown does
not: a strain that sells out leaves the dropdown while its heading stays on the
page, so it stops acting as a boundary and the strain above it swallows its
write-up.

That shipped a false positive. On 2026-08-25 "Snozzberries" alerted with
`matched keyword "10/10"`. The 10/10 belongs to G-Chem, which had sold out and
left the dropdown; Snozzberries' parsed description was 443 characters instead
of its real 200 and ended inside G-Chem's paragraph. G-Chem itself had alerted
correctly weeks earlier while still in the dropdown, which is why the corruption
only surfaced after it sold out.

Boundaries are now every paragraph-leading `<strong>`, independent of the
dropdown. A heading matching no current strain is a boundary that yields no
description. Bold used mid-sentence is not a boundary.

Rules for any future parser:
- Derive chunk boundaries from the document's own structure, never from a list
  of things you currently care about. The page will always contain more than
  your catalog.
- A value parsed this run is authoritative for anything currently on the page.
  Do not merge stale text over it, or a bug fixed in the parser lives on in
  `state.json` and keeps firing.
- If a parse yields nothing, skip evaluation for that run rather than falling
  back to stored values. A run that read nothing must not be able to alert.
- Test with a fixture that includes a heading absent from the catalog and bold
  text used mid-sentence. Both are in the real page and both broke this parser.

## Design invariant: a failure must never look like "no change" (2026-09-09)

A health check found THREE sites monitoring nothing. Two raised errors and were
found the moment per-site failure tracking was added. The third raised nothing
at all and had been dark for 82 days.

| Site | Dark for | Cause |
|---|---|---|
| Flow Gardens | 28 days | shop split its one `smalls` handle into per-type products 2026-08-12; pinned handle 404ed |
| Beleafer | 17 hours | Cloudflare began fingerprint-blocking every request, robots.txt included |
| High Alpine | **82 days** | shop moved Weebly to Shopify; listing URL 404ed and the pagination loop swallowed it |

High Alpine is the one that matters. Its pagination loop treated ANY 404 as
"no more pages", so page 1 failing returned an empty result set. That diffs to
"no change": no exception, no failure counter, `last_polled_at` refreshing every
minute, health green. All 241 stored products still carried
`first_seen: 2026-06-19`, which is the only reason it was detectable at all.

Rules for any adapter that fetches a listing:
- **A 404 on page 1 is a failure. Only page >= 2 ends pagination.** Reusing one
  sentinel for "done paginating" and "the URL is gone" is what created the
  82-day blind spot.
- **A listing that parses to zero products is a failure, not an empty shop.**
  Raise, so the health counter sees it. An empty parse otherwise diffs to
  "no change" forever.
- **Never swallow an exception into an empty return value.** The per-site
  failure counter only sees what raises; anything caught internally is
  invisible to every alerting path.
- **Do not pin a single product handle.** Watch the catalog and filter. A shop
  can restructure at any time, and the thing being waited for may not exist
  yet - there was no Type 2 Smallz product on the day this was rewritten.
- A WAF 403 is about the TLS/HTTP2 fingerprint, not the User-Agent. `http_get`
  retries with `curl_cffi` impersonation, trying each fingerprint in
  `BROWSER_IMPERSONATE`; do NOT forward our own UA on that retry or the mismatch
  keeps the 403. A fingerprint can age into a block on its own (Beleafer,
  2026-10-13), so the list holds unversioned aliases only.

Staleness is the check that found all three: compare each site's
`last_polled_at`/`first_seen` against now. That catches any reason a site stops
updating, including reasons that raise nothing. Worth running by hand when
anything seems off.

## Design invariant: bound every external call inside the long-lived loop (2026-09-10)

The loop runs 5h30m. Anything inside it that can block forever takes the whole
loop with it, and the job keeps reporting `in_progress` and healthy the entire
time. Run 157443 wedged on ONE iteration for 17 minutes and committed nothing;
an identical run takes ~21s locally, so nothing was merely slow. Cadence went
from a clean 60s to zero with no error anywhere.

- `python monitor.py` runs under `timeout --kill-after=15s 150`.
- `git push` / `git fetch` in `push_state` run under `timeout 90`.
- Timeouts are counted separately from ordinary non-zero exits and reported in
  the end-of-loop summary, so "wedged" and "failed" stay distinguishable.

**Do not force a code changeover by dispatching a run and cancelling the live
one.** That race is the likely source of this repo's permanently stuck runs
(84294, 90164, 143238, 143301 are all still queued/in_progress from earlier
months). If a changeover is genuinely urgent: cancel first, WAIT for the run to
reach a terminal state, then dispatch. Otherwise just let the handoff carry the
new code at the next loop boundary.

## Alerting policy: the check answers one question (2026-09-10)

The Healthchecks check means "the monitor is running and can tell me about a
drop". Nothing else may flip it. Previously any persistent site failure did, so
each time Beleafer's Cloudflare block came and went the user got a DOWN mail
and then an UP mail. Over one 26-hour window the runner never missed a beat -
1,544 polls at ~1/min - while the check flapped purely on Beleafer. That is how
you teach someone to ignore the one alert that matters.

- `unhealthy` (the `/fail` ping) is set ONLY by undelivered alert email. Absence
  of any ping still covers "the monitor is dead" - that is the dead-man's-switch
  doing its actual job.
- Site trouble is recorded in `state.health.site_failures` with
  `first_failed_at`, and a site is marked in `state.health.degraded_sites` only
  after `site_degraded_after_minutes` (default 120) of CONTINUOUS failure.
  `count` is capped at the threshold and cannot distinguish 3 minutes from 3
  days, so duration is the thing to reason about.
- `monitor.py` exits non-zero only for undelivered email. The poll loop reads
  that exit code, so a broken store must not fail the job.

**Who notices site breakage now:** since 2026-10-13, the monitor itself: after
6 hours down it opens a `site-down` issue that starts the Claude troubleshooting
routine (see "Auto-troubleshooting" below). The local `triage.py` /
`DropMonitorWatchdog` (every 30 min, see SYSTEM-MODS.md; the `drop-monitor-triage`
Claude task it replaced was deleted 2026-09-11) still restarts a dead loop and
catches sites that go stale without raising. Decoupling without a replacement
would recreate the silent-failure problem that hid High Alpine for 82 days. Do
not remove one without the other.

**Beleafer's 29-day outage was a stale fingerprint, not an IP block
(fixed 2026-10-13).** From 2026-09-14 06:50 UTC every request 403'd,
impersonated retry included, and it was written off as Cloudflare blocking
GitHub's runner IPs. It was not. The 403 page comes from the shop's host,
SiteGround (its `host-header` and `x-proxy-cache-info` response headers;
Cloudflare only proxies it), and the host refuses outdated Chrome
fingerprints. From one residential IP, curl_cffi's chrome124, chrome131,
chrome133a and chrome136 all got 403 while chrome142+, safari and firefox got
200, and real Chrome loaded the page. The monitor had pinned chrome124.

- `BROWSER_IMPERSONATE` is now the unversioned aliases `("chrome", "safari",
  "firefox")`, tried in turn. Each alias means curl_cffi's newest target, and
  the workflow installs the newest curl_cffi every run, so it cannot go stale
  the same way. Never pin a version again.
- Beleafer sets `impersonate: true`, so it never opens with a plain `requests`
  call the host already scores as a bot.
- Before concluding "the block keys on the address", repeat the request from a
  residential IP with a current browser fingerprint and in a real browser. That
  15-minute check would have saved 29 days.
- It also flapped on runner IPs before September; the 12h escalation window
  stays until it has held clean for a while.

## Auto-troubleshooting: site-down issue starts a Claude routine (2026-10-13)

The user wants a site that stays down fixed, not reported: no email, a troubleshooter that starts on its own. History says why. Beleafer sat dark for 29 days with its only signal a file on the PC, and an earlier local Claude scheduled task (2026-09-10) was deleted a day later because a session on the PC kept stopping for permission prompts.

- **Detection (monitor.py, cloud):** after `site_down_issue_after_hours` (6) of continuous failure, `file_site_down_issues` opens ONE GitHub issue per outage, labelled `site-down`, titled `Site down: <site> (<label>) failing N h`, with first/last failure, last error and URLs. The issue number rides on `health.site_failures.<site>.issue`, survives further failures, and an already-open issue for the site is adopted instead of duplicated. When the site next polls cleanly the monitor comments and closes it; a close that fails is retried from `health.pending_issue_closes`. Six hours sits above Hemp Barn's routine ~5.5 h gaps (one runner's lifetime) and far below Beleafer's 29 days; per-site override `site_down_issue_after_hours`, 0 = off. Needs `issues: write` and `GITHUB_TOKEN` in poll.yml. GitHub trouble is logged and never fails a poll.
- **Trigger:** a claude.ai webhook trigger fires on GitHub `issues.opened` in this repo (any issue: the trigger filter's schema is undocumented, and only the monitor opens issues here). It needs the Claude GitHub App installed on the repo.
- **Routine:** "Drop monitor: troubleshoot down site", `trig_01CAWb2DjAa6wBSo5u5TqHZL`, https://claude.ai/code/routines/trig_01CAWb2DjAa6wBSo5u5TqHZL. Runs in Anthropic's cloud on Opus with only this repo (all account connectors deliberately removed: it reads untrusted store pages, so it gets no Gmail/Drive/Calendar). Its prompt: check it can reach every enabled store, find the down site from `health.site_failures` and open `site-down` issues, reproduce without ever running `main()`, fix fetching/parsing only (never alert rules), verify live plus a diff against the saved state plus the tests, push to main, note the incident here, and report on the issue. If nothing is down 6+ hours it says so and stops.
- **Network:** its own cloud environment "Drop monitor stores" (`env_015wsUuRRaTStU3wEEL6kamx`), network access Custom: each store's domain and `*.` subdomains, GitHub, and the default package registries; setup script installs `requests` and `curl_cffi`. The stock "Default" environment allows only developer sites, so every store returned 403 `x-deny-reason: host_not_allowed` there. **A new store needs its domain added** at the routine's Edit form, environment, settings, Allowed domains. A host missing from the list shows up in the routine's reachability report as 403 with that header.
- **Cost:** nothing until an issue opens. The last 35 days would have produced about 7 runs, mostly Beleafer's now-fixed fingerprint problem.
- **To change it:** edit the prompt, triggers or environment, or pause it, at the link above (routines and their triggers cannot be deleted through the API, only in that UI; saving that form also resets the routine's work branch, harmless because the prompt pushes to main). A stray `bogus.event` trigger from setup was removed there on 2026-10-13.

## Flow Gardens new Type 2 listings (2026-11-29)

The user asked to hear about every new Type 2 on the site, in addition to the smalls watch. `FlowGardensSmallsSite._diff_new_listings`, config keys `new_listing_*` in the `flowgardens_smalls` block.

- **What counts as Type 2** is the shop's own label: a "Type 2" tag (the shop tags nearly every product Type 1/2/3/4), "Type 2" in the title, or a variant titled Type 2. Never the description, which compares types (the Emerald Cup pack names all of them).
- **A listing is a `published_at`.** products.json runs newest-published first, and the shop re-publishes old products when it brings them back (Runtz: created 2025-07-30, published 2026-11-28). A later `published_at` on a product already on record alerts again as "Relisted".
- **Re-checked every run** for `new_listing_recheck_hours` (48) after publishing, so a Type 2 tag added after listing still alerts once. A product published earlier, or before the watch began, is recorded silently: retagging an old product is not a new Type 2.
- **Listed sold out:** the alert says so, and one `IN_STOCK` follow-up fires the first time any size is buyable.
- **Excluded** (`new_listing_exclude`, matched on title, product type and tags): clones and seeds, held back pending the user's decision (6 of the 20 Type 2 listings in the year to 2026-11-29 were clones); carts, disposables, pens, vapes and 510, because he does not use them; prerolls, at his instruction ("It shouldn't cover prerolls", 2026-11-29). The shop tags every preroll "Pre-Rolls" (FlowRolls, chillums and pre-roll packs included); `preroll` and `flowroll` catch one listed without the tag.
- A brand-new Type 2 Smallz product fires only the smalls `NEW_PRODUCT`, not both.
- **Every page is fetched now** (393 products = 2 pages on 2026-11-29). Before this only page 1 was read, so smalls products would have fallen out of view as newer listings pushed them to page 2. A page-2 failure is logged and page 1 is used; a page-1 failure or an empty feed raises.
- Validated 2026-11-29 against the live catalog and the saved state: the deploy run seeds 23 Type 2 listings with 0 alerts. Over the prior year the rule would have fired 11 times (small-batch flower, flower, sugar leaf, dry sift) once prerolls were excluded. Tests: `tests/test_flowgardens.py`.
- **Incident 2026-12-05: shop password-locked (issue #13).** From 12:58 UTC every poll failed with `401 Client Error: Unauthorized for url: https://flowgardens.com/products.json?limit=250&page=1`. Not a monitor fault: the shop owner turned on Shopify's storefront password. `/`, `/collections/all` and every product page 302 to `/password` ("We'll be back soon. Our website is temporarily offline."), and `products.json` / `products/<handle>.json` answer 401 to curl, requests and all three curl_cffi fingerprints alike. No code or config changed: raising is the correct behaviour, and the site stays enabled because the page says it is temporary. The issue closes by itself when the shop reopens. **Recognise it next time:** a 401 (not 403/429) from `powered-by: Shopify` on products.json, with the home page redirecting to `/password`. Do not try to get past the password. **On reopening:** if the shop re-publishes products, each Type 2 product with a new `published_at` inside the 48 h window alerts once as "Relisted". That is the 2026-11-29 rule working, but it could arrive as a burst.

## GitHub notification emails turned off (2026-11-29)

The user does not want GitHub emails about site-down issues. They reached shlomotess@gmail.com because the troubleshooting routine comments on each issue as his account, which makes him a participant, so the monitor's "Recovered" comment and the close each emailed him (12 in 10 days). Fixed by setting his watch on this repo to Ignore (`PUT /repos/solenyaaaaaaa/typ3-monitor/subscription` with `ignored: true`). This does not touch the routine: its trigger is the Claude GitHub App's webhook, not his notifications. The routine's own push notifications still come through, and he is fine with those. To undo: `DELETE` the same subscription.

## Hemp Barn runner-IP blocks (November 2026)

Hemp Barn's host (SiteGround) intermittently refuses GitHub runner IPs on both the product page ("One moment, please..." bot check) and the Store API (403), for every browser fingerprint: 2026-11-19 (~6 h) and 2026-11-28 10:04-20:54 UTC (10.8 h, issues #8/#9). It lifts by itself, and from other networks the shop answers normally. Each time the troubleshooter verified that a diff against saved state gave 0 alerts, so nothing was missed. The 2026-11-23 to 11-25 outage (#7) was different: the shop took the Organic Soil product down for 49 h. Do not try to solve or route around the bot check.

## Beleafer runner bot check (2026-12-03)

Issue #11. From 16:32 UTC, 2.5 minutes after a new runner started (run 47151246376), every Beleafer poll failed with "no products parsed": the indoor category page came back under a 200 with no product links in it, for every fingerprint. From other networks the same code got the full page (33 products). Beleafer is on SiteGround like Hemp Barn, and this matches Hemp Barn's runner bot check ("One moment, please...") exactly. Dark about 6.5 h. A diff of the live listing against saved state gave 0 alerts, so nothing was missed.

- **Fix:** read the public WooCommerce Store API first, the way Hemp Barn has since 2026-11-19: `GET /wp-json/wc/store/v1/products?category=indoor&per_page=100`. Its `permalink`s were the identical 33 URLs. Each product's `short_description` is what the page's `product-summary` block shows: same Type numbers on all 33, checked one by one. So the Type 2 check reads it straight from the API, with no product-page fetches. An empty short description still falls back to the product page. If the API fails or returns zero products, the old category-page path runs; if both fail, the error names both. Alert rules are unchanged. Test: `tests/test_beleafer_store_api.py`.
- **It did not restore runner polling.** Once deployed, the runner's Store API request also got a non-JSON page under a success status (22:49 UTC). Unlike Hemp Barn in November, the bot check covers the API on this host too. So for now the fix only reduces requests and makes the error say what came back. The error now names the page (`Store API answered HTTP ... with non-JSON (... title '...')`). The site recovers on its own when the host lifts the check, as Hemp Barn's did. Signature, from the runner at 22:51 UTC: `HTTP 202 with non-JSON (251 bytes, title None)`, SiteGround's captcha redirect stub. Seeing that 202 in `last_error` means it is this bot check, not a fault in the monitor.
- **Recognise it next time:** a new runner starts and the site immediately fails with "no products parsed" (or, after this fix, `Store API: ...; category page: no products parsed`) while the shop loads fine from anywhere else. That is the host's runner-IP bot check, not a redesign. Do not try to solve or get past the challenge itself.
- **Beleafer (issue #20), 2026-12-18:** the same runner bot check, not a monitor fault. Last clean poll 06:18 UTC; from 06:23 every runner poll failed with `Store API answered HTTP 202 with non-JSON (250 bytes, title None); category page: no products parsed`, the signature above. Checked 12:30 UTC from the routine sandbox (datacenter IP): plain curl got the Store API and the category page with 200, and `fetch` returned 6 products, all of them already in saved state. The API and the category page list the same 6 URLs. A diff against saved state gave 0 alerts. No code or config change; 76 tests pass. **Worth knowing:** the indoor catalog is down to 6 products (all CBG/CBGV; the store's `indoor` category count is 6), from 33 on 2026-12-03. That is the shop selling through, not a parse fault: both sources agree.
- **Beleafer (issue #23), 2026-12-19:** the same runner bot check again, not a monitor fault. Failing since 15:25 UTC with the 12-03 signature (`Store API answered HTTP 202 with non-JSON (250 bytes, title None); category page: no products parsed`). Checked 21:30 UTC from the routine sandbox (datacenter IP): the Store API (`category=indoor`) answered 200 JSON with 6 products and the category page 200, and `fetch` returned the same 6 URLs, all already in saved state. A diff against saved state gave 0 alerts. No code or config change; 79 tests pass. Third occurrence in 16 days (12-03, 12-18, 12-19), each starting on the runner while the shop answers everyone else. It lifts by itself.
- **Beleafer (issue #28), 2027-01-01:** the same runner bot check, fourth time, not a monitor fault. Last clean poll 2026-12-31 19:51 UTC; from 19:57 every runner poll failed with `Store API answered HTTP 202 with non-JSON (251 bytes, title None); category page: no products parsed`, the 12-03 signature. Checked 02:00 UTC from the routine sandbox (datacenter IP): the Store API (`category=indoor`) answered 200 JSON to curl, python-requests and curl_cffi chrome/safari/firefox alike, and `fetch` returned 13 products, all already in saved state. A diff against saved state gave 0 alerts. No code or config change; 79 tests pass. The indoor catalog grew from 6 (12-19) to 13, so the shop is restocking; a Type 2 listed while the runner is blocked alerts on the first clean poll (the recheck window covers it), just late. If these runner blocks keep coming roughly weekly, the owner could decide to poll Beleafer from a non-runner network. That would change no alert rule.
- **Hemp Barn Organic Soil (issue #12), 2026-12-04:** not a monitor fault, same as Living Soil. Off the shop since about 15:00 UTC: `/product/organicsoil/` 404s, the Store API catalog shrank to 13 products with no Living or Organic Soil (searches for soil/organic/living return nothing; the only flower is `greenhouse`), and neither the product sitemap, /shop/ nor the home page mentions soil. Every other monitored store answered. No code change: the monitor raising is the correct behaviour, and both stay enabled since Organic Soil came back after its 49 h removal in November. With both soil products gone at once, the owner should check whether Hemp Barn has ended the indoor soil lines; if so, disable both with a `disabled_reason`. Recognise it: `Store API returned no product ... product page: 404` with the slug missing from `/wp-json/wc/store/v1/products?per_page=100` is a removed product, not a block (a block gives 403/202 or a "One moment, please..." page).
- **Hemp Barn Living Soil (issue #16), 2026-12-12:** not a monitor fault. Living Soil had come back (issue #14 closed 2026-12-10 21:39; last clean poll 2026-12-12 03:45 UTC) and left again at 03:46, Organic Soil at 03:58. This time the shop's whole flower category went with them: the Store API catalog is 6 products (CBD topicals, tincture, isolate, a cartridge and a `test` product), `/wp-json/wc/store/v1/products/categories` has no flower category, searches for soil/living/organic/flower return nothing, and the product sitemap lists no flower. `/product/livingsoil/` gives "Page not found" (404 to python-requests). Not moved, so per the playbook no code or config change; both sites stay enabled and recover by themselves. Fourth Living Soil removal since 2026-11-28, which looks like the shop unpublishing flower between batches; if the owner would rather not get an issue each time, raising `site_down_issue_after_hours` for the two Hemp Barn sites is his call (it changes no alert rule).
- **Hemp Barn Organic Soil (issue #17), 2026-12-12:** the same outage as #16, on the second soil line. Failing since 03:58 UTC with `Store API returned no product ...?slug=organicsoil; product page: 404`. Checked 10:00 UTC: the Store API catalog is still the same 6 non-flower products, categories are only concentrates/tinctures-edibles/topicals/uncategorized, searches for soil/organic/living/flower return `[]`, and the product sitemap lists no flower. The product did not move. The other seven stores answered 200 (Caregiver Pharms 401: still password-locked, #15), with no `x-deny-reason`. No code or config change; 73 tests pass. Both soil sites stay enabled and recover by themselves.
- **Hemp Barn Living Soil (issue #10), same day:** not a monitor fault. The product has been off the shop since 2026-11-30 20:37 UTC: `/product/livingsoil/` 404s, the Store API's 15-product catalog has no Living Soil, and no page on the site mentions it. It was left enabled, because Organic Soil came back after a 49 h removal in November. Disable it with a `disabled_reason` if the owner confirms it is retired.
- **Hemp Barn Living Soil (issue #19), 2026-12-18:** runner-IP block, not a monitor fault. Living Soil was back on the shop (last clean poll 06:18 UTC) and from 06:19 every runner poll got 403 on both the Store API and the product page; Organic Soil's `last_error` shows the same 403 (it was a 404 while the product was off the shop). Checked 12:25 UTC from the routine sandbox (datacenter IP): the Store API and `/product/livingsoil/` answered 200 to curl, python-requests and curl_cffi chrome/safari/firefox, and `fetch` returned 1 strain (GG4 IBL) with its description. A diff against saved state gave 0 alerts. Organic Soil is still off the shop (Store API `[]`, page 404). No code or config change; 76 tests pass. **Recognise it:** a 403 on both Store API and product page from the runner while the same requests succeed from elsewhere is the November runner-IP block; it lifts by itself.

- **Hemp Barn Living Soil (issue #27), 2026-12-30:** a new kind of block, not a monitor fault and not fixable from the monitor. Last clean poll 15:15 UTC; from 15:16 every runner poll got 403 on both the Store API and `/product/livingsoil/`. Unlike #19/#22/#24, the routine sandbox (datacenter IP) was blocked too, checked 21:17-21:20 UTC: the WHOLE site (`/`, `/robots.txt`, `/product-sitemap.xml`, the Store API, the product page) answered `403` with `server: cloudflare`, `cf-mitigated: challenge` and a "Just a moment..." page, to plain curl, python-requests and curl_cffi chrome/safari/firefox/safari_ios/edge alike, and it persisted on a retry. That is a Cloudflare managed (JS) challenge on the whole zone, not SiteGround's "One moment, please..." check and not a fingerprint block, so no fingerprint change helps and solving it is out of bounds. There is no ungated endpoint left to read. Organic Soil (#17) now gets the same 403, so whether that product is back cannot be told. No code or config change; 79 tests pass. Saved state (last poll 15:15, 7 alerted strains) is untouched, so a recovery diffs against known strains and will not re-alert on them. **Recognise it:** `cf-mitigated: challenge` with title "Just a moment..." on every path, robots.txt included, from every client and network you can reach. It lifts only if the shop turns down its Cloudflare security level. If it lasts for days, the owner should decide whether to ask Hemp Barn to allow the monitor, or to accept the gap.

## VERITAS (2026-10-13)

A wholesale THCa shop. The brief was narrow on purpose: alert ONLY when (1) rosin or hash can be bought in 5 g or less, or (2) an ounce of exotic flower is offered. Validated against the shop's whole catalog including sold-out history (286 products on 2026-10-13): exactly three would ever have fired, "Zina the MVP Tier 1 Exotic | Pheno Hunt 2g" (a 2 g rosin jar) and the "AAA Indoor Exotic" Cherry Runtz and Dr. Who Ounces. Nothing qualified on deploy day, so the seed run missed nothing.

**Sources.** The drop-menu page (Elementor price lists, production-update cards, free-text production notes) and the WooCommerce Store API. The API is the ground truth for what can be bought: the menu is partly stale (7 of its links were 404s and 4 pointed at sold-out products on deploy day), so a menu line linked to a product counts only while the API lists that product in stock. Unlinked menu lines and notes count while they are on the page.

**Rules that look wrong but are not:**
- **The cart minimum is not the MOQ.** 33 of the 54 in-stock rosin listings accept a quantity of 1 in the cart (the WooCommerce default) while the menu sells the same product "per gram | 10g MOQ", and checkout refuses anything under the 10 g minimum (confirmed by the user, 2026-10-13). Treating 1 as "sold by the gram" would have alerted on all of them on day one. A minimum of 1 is no evidence; a deliberate minimum of 2-5 is.
- **Lot size is not increment.** The menu writes "20g available - 10g MOQ", "40g Lot", "only 10g". Each size is read in context (MOQ / unit / lot / bare), and bare sizes in descriptions or notes never count.
- **"Exotic" is the vendor's own grade label**, matched in names, menu titles, tags and menu wording only, never in strain descriptions. The shop sells "AAA Indoor - Purple Pixie Dust Ounces" ($70) and "AAA Indoor Exotic - Cherry Runtz Ounces" ($80); only the second qualifies. The in-stock "A Grade Indoor Smalls - Black Ice (OZ)" is silent for the same reason. To widen, add words to `exotic_keywords`.
- **An ounce is exactly one ounce**: "28g", "1 oz", "Ounces", "(OZ)", "zip". QPs, "4 oz", "1/2 oz", "half zip" and 3.5 g jars are not.
- **Never counts**: vapes (rosin disposables included), carts, edibles (hash/rosin bon bons announced for 10/15), prerolls (hash-infused included), sugar and live resin (sold by the ounce in 28 g options, so they would otherwise read as zips). Exclusions match names and categories, never descriptions.
- **Uncategorised rosin** is recognised by the shop's "Tier 1/2/3" grade or, on menu lines, "per gram" pricing; on this site only rosin uses either.
- **A variable product's stock flag is ANY-variation**, so a qualifying 28 g variation sitting next to an in-stock pound is checked on its own via `/products/{variation_id}`, only for offers that already qualify.

**Rate limit.** WordPress.com's edge returned HTTP 429 after a burst of testing on 2026-10-13. Each poll is therefore two requests (menu + one API page), 1.5 s apart, every 3 minutes: `stock_status=instock,onbackorder` and `category_operator=not_in` on `exclude_category_ids` (sugar/resin, vape, edibles, prerolls) cut the API from three pages to one. A category the config does not list is still fetched. A 429 is an ordinary site failure: counted, retried next poll, escalated by triage only after hours.

**State** (`state.sites.veritas`): `available` = offers qualifying AND buyable at the last run (alerts fire on entry into this set), `alerted_at` (12 h `realert_after_hours` cooldown, so an order placed and cancelled is one event), `seen` (first time each offer qualified, for "new" vs "back in stock" wording), `counts` (parsed products / menu lines / cards / notes; a count that collapses is the first sign of a redesign). Offer keys: `p:<product id>`, `m:<menu title>`, `n:<note text>`.

Tests: `tests/test_veritas.py` (fixtures copied from the live page and catalog).

**Incident 2026-11-16: dark 6 h after a page rewrite (issue #3).** From 02:08 UTC every poll failed with `no price-list items parsed`. The vendor had rewritten the drop menu for a "Green Friday" sale: every Elementor price-list line was removed (one empty `<ul class="elementor-price-list">` left) and the same items moved into text blocks. The page itself returned 200 throughout, with 60 update cards and 77 notes that parsed fine. `fetch` insisted on at least one price-list line, and `http_get`'s `expect_pattern` was the price-list item class, so every poll also made a wasted impersonated retry. Fix: `fetch` raises only when the page yields no price-list lines, cards AND notes (the zero-parse invariant still holds), and `expect_pattern` is now the page's own Elementor document marker (`PAGE_DOC_RE`), which a 429 or challenge page lacks. No rule changed. Verified: a live fetch returned 67 products / 0 menu / 60 cards / 77 notes, and a diff against the saved state gave 0 alerts and an empty `available` set. **Recognise it next time:** `counts.menu` drops to 0 while `counts.cards`/`counts.notes` hold, or a parse error while the page returns 200. Plain `curl` and `requests` from a datacenter IP got HTTP 429 from the WordPress.com edge that day, while curl_cffi impersonation got 200. That is the existing fallback working, not the outage.

**Incident 2026-11-22 to 11-30: drop-menu cards silently at 0 (found 2026-11-30).** Between 14:50 and 16:50 UTC on 11/22 the vendor replaced the `vb-card` articles (83 that morning) with stock Elementor widgets: call-to-action tiles at the top of the page ("AAA Indoor Exotic - Z Pie ( Micro Batch ) | Zips", "$100. Zips - 3 available"), price-table boxes for rosin ("$30.00 Per Gram", "10g MOQ") and captioned product photos. `counts.cards` read 0 for eight days while products and notes held, so nothing failed and no issue opened. The store API still carried every buyable listing, and re-running the rules over the live page with the new parser gave the same two qualifying offers and 0 new alerts, so nothing on today's page was missed. Earlier days of the page were never saved, so a card-only offer from 11/22 to 11/30 cannot be ruled out. Fix: `_parse_widget_cards` reads those three widget kinds as ordinary cards (no section, like the old ones), alongside the old `vb-card` parser. No rule changed. Verified 69 cards parsed from the live page, 67 tests pass. **Recognise it next time:** any `counts` value that drops to 0 or by more than half while the others hold.

**Brief check 2026-11-30 ("there's zips available, why wasn't I notified").** Eleven flower listings sell an Oz/Zip option at $60-$70 (Mixed Light, Mixed Light "Indoor Passable", A Grade "Indoor Passable", Light Dep Lows). None carries the vendor's Exotic label, so the 10/13 brief keeps them silent. The one Exotic zip, Z Pie ($100, p:13875), alerted 11/20 18:22 UTC and has been on offer continuously since, so it correctly did not re-alert. Whether to widen EXOTIC_OZ to every zip is his call (`exotic_keywords` controls it).

**Incident 2026-12-15: drop menu page unpublished, site dark 6 h (issue #18).** From 03:04 UTC every poll failed with `404 Client Error: Not Found for url: https://veritasthca.com/veritas-drop-menu/`. The vendor took the page down at about 03:02 UTC (the page sitemap's home `lastmod`). It is not in the public pages list or page-sitemap.xml, and `/wp-json/wp/v2/pages/9189` (the drop menu's Elementor id) answers 401, not 404, so the page still exists as a draft or private page. The home page was blanked in the same edit, and the new nav links to pages that 404 (`/clearance-closeouts/`, `/bulk-materials/`), so this looks like a redesign in progress. Every client got the same 404 (plain curl, requests, curl_cffi chrome/safari/firefox), so this was not a block. The Store API answered normally with 88 in-stock products, the same count as the last clean poll. Fix: `VeritasSite.fetch` treats a 404 on the menu page (and only a 404) as "menu gone" and polls the Store API alone. `diff` records `menu_missing_since` / `menu_error` in `state.sites.veritas`. A 403/429/5xx on the menu, a 200 page that parses to nothing, or an empty catalog still raise. No rule changed. Verified: a live fetch gave 88 products, and a diff against the saved state gave 0 alerts and the same `available` set (Z Pie p:13875, Rainbow Inferno p:15693, both EXOTIC_OZ, both qualify from the Store API alone). Tests pass (`tests/test_veritas.py`, three new cases). **What is out of reach while the page is gone:** menu-only offers (`m:`/`n:` keys) and menu or card wording that adds evidence to a store product. **Recognise it next time:** `menu_missing_since` is present in `state.sites.veritas`, or `counts` reads menu/cards/notes all 0 while products hold. If the vendor republishes the menu at a new URL, update `menu_url` in config.json. Find the URL with `/wp-json/wp/v2/pages?per_page=100` or page-sitemap.xml.

**Incident 2026-12-18: drop menu password-protected, site dark 6 h (issue #21).** The menu came back after #18 (48 cards at the last clean poll, 21:54 UTC). At 21:54:45 UTC the vendor republished page 9189 as "VERITAS Live Inventory | Decemeber 2026" behind a WordPress page password: the URL answers 200, but the body is only the theme chrome, WordPress's `post-password-form` ("This content is password-protected") and the Elementor footer, and `/wp-json/wp/v2/pages` lists it with `content.protected: true`. No public copy exists (pages list and page-sitemap.xml checked). From 21:58 every poll raised `nothing parsed ... menu markup may have changed`, and each one also made wasted impersonated retries because the page lacked the Elementor document marker. The Store API answered normally with 88 in-stock products. Fix: `VeritasSite.fetch` treats a page that has the WordPress password form and no Elementor document exactly like the 404 case: Store API alone, `menu_missing_since`/`menu_error` recorded. The fetch's expect pattern (`MENU_PAGE_RE`) now accepts the password form too, so a protected page costs no retries; a 429 or challenge page still matches neither. A page that parses to nothing without the form, or an empty catalog, still raises. Nobody tries to get past the password. No rule changed. Verified: live fetch 88 products / 0 menu / 0 cards / 0 notes; a diff against the saved state gave 0 alerts and the same `available` set (Z Pie p:13875, Rainbow Inferno p:15693); 79 tests pass (`tests/test_veritas.py`, three new cases). **Recognise it next time:** `menu_error` in `state.sites.veritas` says "password-protected". While it holds, menu-only offers (`m:`/`n:`) are out of reach; if the owner has (or gets) wholesale access to the password, that is his call, not the monitor's.

**Incident 2026-12-28: whole site offline at its host, HTTP 480 (issue #26).** Last clean poll 21:16 UTC; from 21:20 every poll failed with `480 Client Error:  for url: https://veritasthca.com/veritas-drop-menu/`. Not a monitor fault and not a block on us: WordPress.com's edge (`server: nginx`, `x-ac: ... _atomic_dca`, `server-timing: a8c-cdn`) serves its own "480 Temporarily Unavailable / This site is currently unavailable. Website owner? ... contact support" page for every path on the domain: `/`, `/robots.txt`, the drop menu and the Store API. Checked 03:21-03:25 UTC 12-29 from the routine sandbox: plain curl, python-requests and curl_cffi chrome/firefox got 480, safari 403. That is the host taking the site offline (suspended or lapsed plan), the same for every client. No code or config change: raising is correct, and the 12-15 "menu gone, poll the API alone" path cannot help because the API is down too. Saved state (`available` empty, 61 products at the last poll) is untouched, so a recovery will not re-alert on known offers. 79 tests pass. The site stays enabled and the issue closes by itself when the host brings it back. **Recognise it next time:** a 480 with title "480 Temporarily Unavailable" on robots.txt as well as the shop pages. If it lasts for weeks, the owner should decide whether VERITAS has closed and disable it with a `disabled_reason`.

**Incident 2026-11-19: Hemp Barn dark 6 h behind a SiteGround bot check (issues #4, #5).** From 16:21 UTC both Hemp Barn sites failed every poll with `403 Error for url: .../product/<slug>/`. The product pages had gone behind SiteGround's "One moment, please... Please wait while your request is being verified" JS check (it tests `navigator.webdriver`, headless UAs, plugin arrays, then auto-submits a form). GitHub runners got a hard 403 to every client, all three impersonated fingerprints included. A datacenter sandbox got the challenge page under a 200 to requests, curl, chrome and firefox, and the real page only to curl_cffi `safari`. The WooCommerce Store API (`/wp-json/wc/store/v1/products?slug=<slug>`) was not gated, and it returned the same variations and the same `short_description` HTML. Fix: `HempBarnSite.fetch` reads the Store API first and falls back to the product page. If both fail it raises with both errors. No rule changed, and no attempt was made to solve the challenge. Verified: the live API fetch matched the page exactly (Living Soil 3 strains, Organic Soil 1), the diff against the saved state gave 0 alerts, and the tests passed. **Recognise it next time:** a 200 whose `<title>` is "One moment, please..." or a 403 from `server: cloudflare` on a SiteGround shop. If the Store API is gated as well, `last_error` starts `Store API: ...; product page: ...`.

**Incident 2026-11-23: Hemp Barn Organic Soil product taken down (issue #7).** From 19:13 UTC every `hempbarn_organicsoil` poll failed with `Store API: Store API returned no product for ...?slug=organicsoil; product page: 404`. The shop itself had removed the product. `?slug=organicsoil` returned `[]`, the full Store API listing (11 products, out-of-stock ones included) had no Organic Soil product under any slug, `product-sitemap.xml` no longer listed it, and plain curl on the page got WordPress's real "Page not found - The Hemp Barn". Living Soil on the same shop kept polling cleanly. No code or config changed: the monitor was correctly raising for a missing product. The owner says Hemp Barn sometimes takes a product page down for site maintenance, so the site stays enabled and the issue closes by itself when the page returns.

**Incident 2026-11-30: Hemp Barn Living Soil product taken down (issue #10).** From 20:37 UTC every `hempbarn_livingsoil` poll failed with `Store API: Store API returned no product for ...?slug=livingsoil; product page: 404`. Same pattern as #7, this time on Living Soil: `?slug=livingsoil` and `?search=living` returned `[]`, the full Store API listing (14 products) had no Living Soil product under any slug, `product-sitemap.xml` no longer listed it, and plain curl got the real WordPress "Page not found - The Hemp Barn" (not the bot check). The product had not moved. None of the flower products' strains (Greenhouse, Indoor hydroponic, Organic Soil) overlap the saved Living Soil strains. Organic Soil on the same shop kept polling cleanly, and the other eight sites all answered 200 from the sandbox. No code or config changed. The site stays enabled and the issue closes by itself when the page returns. If it stays gone for days, the owner should decide whether the line is discontinued.

**Incident 2026-12-09: Hemp Barn Living Soil gone again (issue #14).** Living Soil came back briefly (#10 auto-closed 2026-12-07 03:05 UTC) and failed again from 2026-12-09 17:49 UTC with the same `Store API returned no product ... ?slug=livingsoil; product page: 404`. Checked at 23:55 UTC: `/product/livingsoil/` and `/product/organicsoil/` return the real "Page not found - The Hemp Barn" (not the bot check); `?search=living|soil|organic` return `[]`; the 13-product Store API catalog and product-sitemap.xml have no soil product under any slug. The only flower is the hydroponic product (strains Petrol Fumes, Pink Pebbles, Burnout OG), none of them saved soil strains, so the product did not move. All nine monitored URLs answered 200 from the sandbox with no `x-deny-reason`. No code or config change; tests pass. Organic Soil (#12) has been gone since 2026-12-04. With both soil lines gone for days, the owner should decide whether to disable them.

**Playbook: a Hemp Barn (or any single-product) site 404s and its Store API slug returns `[]`.** It costs one request, so always check whether the product moved before writing it off: `GET https://www.thehempbarn.com/wp-json/wc/store/v1/products?per_page=100` and look for the same product under a new slug (same name or close to it, `flower` category, a Strain attribute whose strains overlap the saved `sites.<name>.strains`). If it moved, update `url` in config.json (or set `store_api_url`), verify with a live fetch and a diff against the saved state, and push. If it is simply absent, change nothing: it is most likely down for maintenance. Leave the site enabled and the issue open, and disable it only if the owner says the line is discontinued. A 200 "One moment, please..." page is the SiteGround bot check (see 2026-11-19), not evidence either way.

- **Hemp Barn Living Soil (issue #22), 2026-12-19:** runner-IP block again, the same as #19, not a monitor fault. Every runner poll since 15:22 UTC got 403 on both the Store API and `/product/livingsoil/`. Checked 21:25 UTC from the routine sandbox (datacenter IP): the product page answered 200 to plain curl, `fetch` returned 1 strain (GG4 IBL) with its description, and a diff against saved state gave 0 alerts. Beleafer was failing on the runner at the same time (since 15:25, the `HTTP 202 with non-JSON` bot-check signature). From here it fetched its 6 products, also with 0 alerts in the diff. Organic Soil is still off the shop (page 404; at one point plain curl got SiteGround's "One moment, please..." page). Caregiver Pharms is still password-locked (401). No code or config change; 79 tests pass. Both blocks lift by themselves.
- **Hemp Barn Living Soil (issue #24), 2026-12-27:** runner-IP block again, the same as #19 and #22, not a monitor fault. Every runner poll since 16:04 UTC got 403 on both the Store API and `/product/livingsoil/`. Checked 22:05 UTC from the routine sandbox (datacenter IP): `fetch` returned 1 strain (GG4 IBL) with its description, the product page answered 200 to plain curl, and the Store API catalog (14 products, through curl_cffi safari; plain curl got SiteGround's bot-check page at that moment) still lists `livingsoil`. A diff against saved state gave 0 alerts. Organic Soil is still off the shop (page 404, not in the catalog; #17 stays open). Caregiver Pharms is still password-locked (401, `/` 302s to `/password`; #15). Five Leaf Wellness timed out twice through the sandbox's egress proxy (`ws_closed_mid_exchange`) and is not failing on the runner, so that is the sandbox's problem, not the shop's. No code or config change; 79 tests pass. Fourth runner-IP block on Living Soil since 2026-11-19. Each one lifted by itself within about 11 h.
## Five Leaf Wellness domain expired (2026-12-28)

Issue #25. Last clean poll 2026-12-28 02:49 UTC; from 02:50 every poll failed with `404 Client Error: Not Found for url: https://fiveleafwellness.com/wp-json/wc/store/v1/products?per_page=100&page=1`. Not a monitor fault and not a block: **the shop's domain registration expired.** `fiveleafwellness.com` (and `www.`) now resolves to a Namecheap parking page ("Domain registration has expired. ... Renew this domain"), served by a bare nginx that answers 404 to every other path (`/shop/`, `/wp-json/`, `/products.json`). Plain curl, python-requests and curl_cffi chrome/safari/firefox all got the same 404, checked 08:52 UTC from the routine sandbox. No code or config change: raising is correct (a failure must not look like "no change"), and the site stays enabled because a registrar grace period usually lets the owner renew, after which the old WordPress site and its Store API come back unchanged. Saved state (8 alerted, 2 current top-shelf products) is untouched, so a recovery will not re-alert on known products. 79 tests pass. **The owner should decide:** if Five Leaf does not renew within a few weeks, or turns up on a new domain, either disable the site with a `disabled_reason` or point `products_api_url`/`shop_url` at the new domain (and add that domain to the routine's allowed domains). **Recognise it next time:** a whole-site 404 from a bare `nginx` with no WordPress/Shopify headers, and the home page is a registrar parking page. Check the home page before debugging the API.

## Caregiver Pharms storefront password-locked (2026-12-11)

Issue #15. Last clean poll 06:13 UTC; from 06:14 every poll failed with `401 Client Error: Unauthorized` on `/products.json`. Not a monitor fault and not a bot block: the shop switched on Shopify's storefront password ("Opening soon ... Enter store using password"). `/`, `/collections/all` and every other page 302 to `/password`, and `/products.json` (also the `/collections/all/products.json` form) returns 401 with an empty body for plain curl, python-requests and curl_cffi chrome/safari/firefox alike. No code change: the monitor raising is correct (a failure must not look like "no change"), and there is no public data to read while the lock is on. The site stays enabled. Shops often lock like this for a restock or relaunch, and the monitor recovers and closes the issue by itself when the lock comes off. Saved state (10 products, known size vocabulary) is untouched, so recovery will not re-alert on known sizes. **Recognise it next time:** a Shopify site's `last_error` is a 401 on `products.json` and the home page 302s to `/password`. That means the shop has locked its storefront. A WAF block gives 403/429 or a challenge page instead. Disable the site with a `disabled_reason` only if the owner learns the shop has closed.

## Known caveats

- **GitHub Actions cron timing is not exact.** Scheduled workflows can be delayed up to ~10–15 min during peak GitHub load. Average is much closer to 5 min. For drop monitoring this trades worst-case timing slippage for 24/7 coverage that does not depend on this PC.
- Toast / sound / browser pop alerts no longer fire — those were Windows-only and the cloud runner is Linux. Email is the sole notification channel now. If you want desktop alerts back when you are at the PC, re-enable the local scheduled task (and disable the cloud one to avoid duplicates).
- The site is a custom Next.js app, not stock Shopify. The HTML markers (`sold-out-card`, `data-testid="product-title"`) are stable for now but could change. If the workflow log ever shows `no products parsed; site format may have changed - keeping prior state`, the parser regex in `monitor.py` needs an update.
- The cloud commits `state.json` back to `main` every time the catalog changes. Your local `git pull` will fast-forward those commits in. The OneDrive copy of `state.json` will only get refreshed if you `git pull`.
- App Password security: the 16-char password is stored encrypted at rest in GitHub Secrets and only injected as an env var into the runner. It cannot be read back via `gh secret get`. To rotate, generate a new App Password at https://myaccount.google.com/apppasswords and re-run `gh secret set SMTP_PASSWORD --body <new>`.

## Resuming work in a new session

If a future session opens this project: cloud polling is the source of truth. Health check sequence:
1. `gh run list --workflow=poll.yml --limit 5` — last few runs should all be green ✓.
2. If any failed, `gh run view <id> --log-failed` to see the error.
3. If parse errors appear (`no products parsed`), the site HTML changed — update regexes in `monitor.py`, commit, push.
4. The local scheduled task is intentionally disabled; do not re-enable unless you also disable the cloud workflow first.
