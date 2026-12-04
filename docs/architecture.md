# Profile README architecture

## Layout

| Path | Role |
|---|---|
| `README.md` | Hand-written. Picks the dark or light SVG with `<picture>`. |
| `scripts/generate.py` | Fetches metrics and renders every SVG. Python 3.9+ standard library only. |
| `data/snapshot.json` | Last good metrics. |
| `assets/*.svg` | Generated. Do not edit by hand. |
| `.github/workflows/refresh-profile.yml` | Daily refresh, test and commit. |

## Usage

```bash
GITHUB_TOKEN="$(gh auth token)" python3 scripts/generate.py
python3 scripts/generate.py --from-snapshot
python3 -m unittest discover -s tests
```

The first command fetches live data. The second renders offline from the snapshot and leaves the snapshot untouched.

## Data

| Metric | Source |
|---|---|
| Policai record counts | `data/policies.json`, `data/court-requirements.json`, `data/developments.json` in `l0cka/policai` |
| Jurisdictions | Distinct `jurisdiction` values across policies and developments. Court requirements carry none. |
| Policai date | Later of `lastCollectedAt` and `lastReviewedAt` in `public/data/meta.json`, else the repository push date |
| Skills | Length of `sources` in `skills.json` in `l0cka/legal-skills` |
| Practice areas | Length of `areas` in `plugins/legal-skills/catalog.json`, which includes the getting-started and router entries |
| Legal Skills date | Latest commit on `main` |
| Contributions | GraphQL `contributionCalendar`, last 364 days in 52 buckets of 7 days |

All dates are Sydney dates. `GITHUB_TOKEN` is sent only to `api.github.com`.

The contribution calendar includes anonymised private contributions when the profile setting that shows them is on, and cannot be split by day. The label therefore says `contributions`, not `public contributions`. The total is the sum of the bars, so it can differ slightly from the figure on the profile page, which covers a longer window.

## Failure behaviour

Each metric is fetched on its own. A failed, malformed, empty or zero result logs a warning and keeps the snapshot value. A metric with no snapshot value fails the run.

`refreshed_at` moves only when a metric changes. A fallback run in which nothing else changes therefore keeps the old timestamp. The rolling contribution window changes most days, so expect about one commit a day.

## Rendering

GitHub shows each SVG through `<img>`, so it can use no scripts, web fonts or external resources. Fonts are system stacks whose widths differ between platforms: right-edge items are end-anchored, and taglines are wrapped by hand in `CARDS`. The resting style of every element is its final state. Animations only start from a hidden state, and `prefers-reduced-motion` removes them.

Bar heights use a square-root scale so that quiet weeks stay visible beside busy ones.

## Constraints

The workflow pushes straight to `main`. A branch rule that requires pull requests would block it.
