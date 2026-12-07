# Streamlit UI update — branch `streamlit-ui-update`

Owner: Kelly. For group review before merging into `main`.

## Summary

Marketers can now choose **where the ad will run** (Meta feed, Meta carousel, TikTok, Google search).
The writer aims for that platform's character limits, the rule check measures against them, and each
version shows a preview of the ad on that platform, a character meter for each field and one status badge.
Two checker problems found while testing are fixed. Saved copy can be filtered and downloaded as a CSV.

## Files changed

| File | Change | Why |
|---|---|---|
| `app.py` | Edited | UI changes (part 1) and passing the placement to the pipeline (part 2) |
| `.streamlit/config.toml` | **New** | Blue theme instead of Streamlit's default red |
| `check.py` | Edited | Placement limits table, placement-aware length check, banned-word fix (part 2) |
| `generate.py` | Edited | Prompt uses the placement's limits; range-disclaimer wording (part 2) |
| `pipeline.py` | Edited | Carries the placement from `run()` to the writer, the rule check and the rewrite (part 2) |
| `CHANGES.md` | **New** | This log |

Not changed: `api.py`, `retrieval.py`, `ev.db`. `run()` keeps working without a placement, so `api.py`'s
`/copy` and `/generate` behave exactly as before.

---

## Part 1 — UI (`app.py`, `.streamlit/config.toml`) — committed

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

Limit used by the writer and `check_rules`: the placement's **max** if it has one, otherwise its **rec**.
Fields a placement does not list keep the channel default (e.g. TikTok's unused headline stays ≤ 40).

## Part 2 — two checker problems found while testing

| # | File | Problem | Fix |
|---|---|---|---|
| 20 | `check.py` | Tesla's own feature name **"Full Self-Driving (Supervised)"** triggered the banned term "self-driving", so any FSD copy failed and the rewrite could not fix it (this was the "self-driving survived the rewrite" bug) | "Full Self-Driving" is removed from the text before the banned-term check. Plain "self-driving" is still banned, and "Full Self-Driving" without "(Supervised)" is still flagged by its own rule |
| 21 | `generate.py` | Copy that stated a range got "range stated without 'Actual range varies…' disclaimer" because the writer wrote "Estimated range varies…". The rule is right (the guide asks for that wording); the prompt never told the writer | One sentence added to the system prompt: if the copy states a range, the disclaimer must contain the exact words "Actual range varies" |

## Still open (for the group)

1. **Saved copy does not record the placement.** Would need a `placement` column in `saved_copies`
   (`retrieval.py`: `save_copy`, `list_copies`).
2. **`api.py` could accept a placement** in the `/copy` request body and pass it to `run(..., placement=...)`.
3. TikTok has no headline, but the writer still produces one (the social JSON shape requires it); the UI hides it.

## Character limits used (and sources)

| Placement | Field | rec (shown before cut) | max (rejected above) | Writer + check use |
|---|---|---|---|---|
| Meta feed | Primary text / headline | 125 / 40 (≈27 on mobile) | — | 125 / 40 |
| Meta carousel | Primary text / card headline | 80 / 45 | — | 80 / 45 |
| TikTok in-feed | Ad text | 80 | 100 | 100 |
| Google RSA | Headline / description | — | 30 / 90 | 30 / 90 |

Sources: Meta feed — vaizle.com "Anatomy of a Facebook ad" and predis.ai "Meta ad sizes 2026"; Meta carousel —
buffer.com "Facebook ad specs 2026"; TikTok and Google RSA — fraudblocker.com "Google Ads character limits" and a
published platform-specs reference. Platforms change these; re-check before the final presentation.

## How to test

1. `python check.py` → must still print **off-brand ads caught: 8/8; approved ads passing: 32/32** and no `WRONG` lines
2. `streamlit run app.py`
3. Tesla · Model Y · Social ad · **TikTok in-feed** · "road trip" → ad text should now be ≤ 100 (green or amber meter)
4. Same brief with **Meta carousel** → primary text ≤ 80
5. A brief about Full Self-Driving → no "banned: 'self-driving'" for "Full Self-Driving (Supervised)"
6. A brief that mentions range → disclaimer contains "Actual range varies"
7. Search ad · Google responsive search ad → headlines ≤ 30
8. Switch the placement after writing → meters and preview change, no new request
9. Edit a version → Apply & re-check uses the shown placement's limits
10. Before committing: `git checkout ev.db` if you don't want test saves in the shared database