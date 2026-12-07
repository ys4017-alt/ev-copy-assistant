# Streamlit UI update — branch `streamlit-ui-update`

Owner: Kelly (ad-preview photos and their first version of the code: teammate). For group review before
merging into `main`.

## Summary

Marketers choose **where the ad will run** (Meta feed, Meta carousel, TikTok, Google search). The writer aims
for that platform's character limits, the rule check measures against them, and each version shows a preview
of the ad on that platform (with a sample photo, or the marketer's own image), a character meter for each
field and one status badge. A progress box shows the write → check → rewrite loop as it runs. Two checker
problems found while testing are fixed. Saved copy can be filtered and downloaded as a CSV.

## Files changed

| File | Change | Why |
|---|---|---|
| `app.py` | Edited | UI (Part 1), placement passed to the pipeline (Part 2), photos and image upload (Part 4) |
| `.streamlit/config.toml` | **New** | Blue theme instead of Streamlit's default red |
| `check.py` | Edited | Placement limits table, placement-aware length check, writer targets, banned-word fix |
| `generate.py` | Edited | Prompt uses the placement's limits and word budgets; range-disclaimer wording |
| `pipeline.py` | Edited | Carries the placement through the graph; rewrite feedback says how much to cut |
| `assets/ad_images/` | **New** | Five sample photos for the previews |
| `README.md` | Edited | Describes the new UI features, placements, photos and files |
| `CHANGES.md` | **New** | This log |

Not changed: `api.py`, `retrieval.py`, `ev.db`. `run()` keeps working without a placement, so `api.py`'s
`/copy` and `/generate` behave exactly as before.

---

## Part 1 — UI (`app.py`, `.streamlit/config.toml`)

| # | What changed | Why |
|---|---|---|
| 1 | Sidebar: **"Where will it run?"** dropdown (social and search only; email has none) | The old app used one 125-character limit for every social ad |
| 2 | Switching the placement after writing re-measures the same copy without a new LLM call | See how one ad fits on several platforms; saves Groq requests (free tier ~3/min) |
| 3 | Ad **preview** mock-up (Meta post, TikTok phone card, Google result), cut where the platform cuts the text, sized like the real thing | Marketers see the "… See more" point instead of counting characters |
| 4 | **Character meters** per field: green fits, amber gets cut off (soft limit), red is rejected (hard limit) | Meta's limits are soft (longer text still runs, hidden behind "See more"); Google's and TikTok's 100 are hard |
| 5 | Meters also appear in the **Edit** form | The marketer sees the count while fixing a version |
| 6 | One **status badge** per version ("Ready to publish" / "Needs fixes · N issues"), counting hard-limit overruns too | Faster to scan two versions; a version over TikTok's limit must not say "Ready" |
| 7 | Tone scores as small chips instead of three large numbers | The numbers took up most of the card |
| 8 | **"Copy text"** expander with a copy button per field | Paste straight into Ads Manager / Google Ads |
| 9 | Saved tab: filter All / Approved / Saved and **Download CSV** | Hand approved copy to whoever builds the campaign |
| 10 | Ad text inserted into HTML is escaped (`html.escape`) | LLM output can contain `<` or `&`, which would break the preview |
| 11 | **Pipeline progress box** (`st.status`) replaces the "Writing…" spinner: feature cards + draft, rule check, fact check, rewrite, re-check, with timings | Makes the write → check → rewrite loop visible in the demo |
| 12 | After the run the steps stay in a collapsed "All checks passed · 6.2s · 2 attempt(s)" box | The live box disappears when the page redraws |
| 13 | A failed run (e.g. Groq rate limit) shows a short message instead of a traceback | Rate limits happen during demos |

Note on #11: the rule check and fact check finish in the same graph step, so their lines appear together.

---

## Part 2 — writer and checker use the placement's limits

| # | File | What changed | Why |
|---|---|---|---|
| 14 | `check.py` | `PLACEMENTS` table moved here from `app.py`; new `limits_for(channel, placement)` | One source of truth: the writer, the rule check and the UI read the same numbers |
| 15 | `check.py` | `check_rules(..., placement=None)` measures length with `limits_for` | It flagged "max 125" even for TikTok (100) or a Meta carousel (80) |
| 16 | `generate.py` | `build_messages` / `generate(..., placement=None)`: the prompt's HARD LIMITS line uses the placement's limits and names the placement (`PLACEMENT: TikTok in-feed`) | The writer aimed for 125 characters whatever the platform, so TikTok copy was always over 100 |
| 17 | `pipeline.py` | `run(..., placement=None)`; the placement is stored in the graph state and passed to `write`, `rules` and `rewrite` | The rewrite must aim for the same limits as the first draft |
| 18 | `app.py` | Passes the sidebar placement to `run()`; Edit → "Apply & re-check" uses the same placement; imports `PLACEMENTS` from `check.py` | Connects the UI to the pipeline |
| 19 | `app.py` | When a placement is shown, `check.py`'s length line for the same field is dropped from the issue list (the placement meter reports it) | Otherwise one length problem was counted twice |

Limit used by `check_rules`: the placement's **max** if it has one, otherwise its **rec**. Fields a placement
does not list keep the channel default (e.g. TikTok's unused headline stays ≤ 40).

### Two checker problems found while testing

| # | File | Problem | Fix |
|---|---|---|---|
| 20 | `check.py` | Tesla's own feature name **"Full Self-Driving (Supervised)"** triggered the banned term "self-driving", so any FSD copy failed and the rewrite could not fix it | "Full Self-Driving" is removed from the text before the banned-term check. Plain "self-driving" is still banned, and "Full Self-Driving" without "(Supervised)" is still flagged by its own rule |
| 21 | `generate.py` | Copy that stated a range got "range stated without 'Actual range varies…' disclaimer" because the writer wrote "Estimated range varies…". The rule is right (the guide asks for that wording); the prompt never told the writer | One sentence added to the system prompt: if the copy states a range, the disclaimer must contain the exact words "Actual range varies" |

---

## Part 3 — TikTok copy still came back over 100 characters

LLMs count characters poorly and tend to land on or just over a stated limit, and the rewrite feedback only
said "text is 115 chars (max 100)".

| # | File | What changed | Why |
|---|---|---|---|
| 22 | `check.py` | New `targets_for(channel, placement)`: the writer's target is the placement's rec when it is below the hard limit (TikTok: aim 80, max 100); new `words_for(chars)` (~6 characters per word) | Aiming below the hard limit leaves room for miscounting |
| 23 | `generate.py` | Prompt limits now read e.g. `text: aim for 80 characters, never more than 100 (about 13 words)`, plus "count the characters of each field before answering; when in doubt, cut a word" | Models keep to word budgets better than character counts |
| 24 | `pipeline.py` | Rewrite feedback for a length problem says how much to cut: `… - cut at least 25 characters (about 4 words)` (overrun + 10) | "Too long" alone often came back still too long |

The check itself is unchanged: TikTok text is still flagged only above 100.

---

## Part 4 — photos in the ad previews

Photos and the first version of rows 25–28 from a teammate.

| # | File | What changed | Why |
|---|---|---|---|
| 25 | `assets/ad_images/` | **New**: `tesla.jpg`, `hyundai.jpg`, `chevrolet.jpg`, `charging.jpg`, `fast_charging.jpg` (~1200 px, 60–240 KB each, ~670 KB in total) | Photos instead of a grey or black placeholder |
| 26 | `app.py` | `BRAND_IMAGE` / `CHARGING_IMAGES` and `ad_image(brand, slot)`: Version 1 shows the selected brand's photo, Version 2 a charging photo, so the two previews side by side never repeat | Matches the brand in the sidebar; variety across the two versions |
| 27 | `app.py` | Meta feed / carousel previews show the photo (250 px tall, `object-fit: cover`); TikTok uses it as the full-height background with a dark fade under the caption | Closer to how the real placements look |
| 28 | `app.py` | `image_uri()` embeds each photo as a cached base64 data URI | `st.markdown` HTML cannot load local files; caching avoids re-encoding on every rerun |
| 29 | `app.py` | Version 2 uses `fast_charging.jpg` (plug close-up) first; `charging.jpg` is the fallback for brands without a photo | With the original order, `fast_charging.jpg` was never shown for the three brands, and `charging.jpg` shows a car of another make next to the selected brand's copy |
| 30 | `app.py` | A small **"Sample image"** tag in the top-right corner of every stock photo in the Meta and TikTok previews | Makes clear the photos are placeholders, so nobody judges the copy, or the brand match, by them |
| 31 | `app.py` | Sidebar **"Your ad image (optional)"** uploader (JPG, PNG, WEBP), shown for Meta and TikTok placements. The uploaded image replaces the sample photos in **both** versions and has no "Sample image" tag. It is resized to ≤ 1200 px (`upload_uri()`, cached), turned upright from its EXIF data, and kept only for the session, not saved | A brand can preview the copy over its real creative; both versions on the same image keeps the comparison about the copy. Resizing keeps large phone photos from slowing every rerun |

Google search previews stay text-only (real responsive search ads have no image). The Saved tab is unchanged.
Each photo has a focus point (CSS `object-position`) in `BRAND_IMAGE`; adjust it there if a photo is swapped.
Missing image files fall back to the old placeholder.

**Photo sources:** from the Tesla, Hyundai and Chevrolet websites, © the respective companies. Used only as
placeholders in the previews of this non-commercial class project (credited in the README's Data table).

---

## Still open (for the group)

- **Photos that may not match the brand:** `hyundai.jpg` may show a different make (please check the badge),
  and `chevrolet.jpg` looks like a gas Silverado rather than an EV. Swapping in a Hyundai EV and a Chevrolet
  EV (e.g. Equinox EV or Silverado EV), or using brand-neutral scenes, would be safer for an EV ad tool.
- **Email copy for Model 3 mentioned "Model Y"** (seen in a demo run). `check_rules` only flags other brands'
  models, so a wrong model of the same brand passes. A rule "copy names a model other than the selected one"
  would catch it.
- **Saved copy does not record the placement.** Would need a `placement` column in `saved_copies`
  (`retrieval.py`: `save_copy`, `list_copies`).
- **`api.py` could accept a placement** in the `/copy` request body and pass it to `run(..., placement=...)`.
- TikTok has no headline, but the writer still produces one (the social JSON shape requires it); the UI hides it.

## Character limits used (and sources)

| Placement | Field | rec (shown before cut) | max (rejected above) | Writer aims for | Check flags above |
|---|---|---|---|---|---|
| Meta feed | Primary text / headline | 125 / 40 (≈27 on mobile) | — | 125 / 40 | 125 / 40 |
| Meta carousel | Primary text / card headline | 80 / 45 | — | 80 / 45 | 80 / 45 |
| TikTok in-feed | Ad text | 80 | 100 | 80 | 100 |
| Google RSA | Headline / description | — | 30 / 90 | 30 / 90 | 30 / 90 |

Sources: Meta feed — vaizle.com "Anatomy of a Facebook ad" and predis.ai "Meta ad sizes 2026"; Meta carousel —
buffer.com "Facebook ad specs 2026"; TikTok and Google RSA — fraudblocker.com "Google Ads character limits" and a
published platform-specs reference. Platforms change these; re-check before the final presentation.

## How to test

1. `python check.py` → must still print **off-brand ads caught: 8/8; approved ads passing: 32/32** and no `WRONG` lines
2. `streamlit run app.py`
3. Tesla · Model Y · Social ad · **TikTok in-feed** · "road trip" → ad text ≤ 100 (green or amber meter)
4. Same brief with **Meta carousel** → primary text ≤ 80
5. A brief about Full Self-Driving → no "banned: 'self-driving'" for "Full Self-Driving (Supervised)"
6. A brief that mentions range → disclaimer contains "Actual range varies"
7. Search ad · Google responsive search ad → headlines ≤ 30, no photo
8. Switch the placement after writing → meters and preview change, no new request
9. Edit a version → Apply & re-check uses the shown placement's limits
10. Meta / TikTok previews → brand photo in Version 1, plug photo in Version 2, both tagged "Sample image"
11. Upload a photo in "Your ad image" → both previews use it, no tag; remove it (×) → sample photos return
12. Before committing: `git checkout ev.db` if you don't want test saves in the shared database