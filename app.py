"""EV Copywriting Assistant — Streamlit UI.

    streamlit run app.py

The draft appears as soon as it is written (~2 s); rule and fact checks attach when they finish,
and a version with problems is rewritten once.
"""

import base64
import csv
import html
import io
import json
from pathlib import Path

import streamlit as st

from check import PLACEMENTS, check_rules, judge, unsupported
from pipeline import MAX_ATTEMPTS, _copy_text, passed, run
from retrieval import (BRANDS, COPY_FIELDS, DATA, MODEL_BRAND, _encode, _kb, delete_copy, list_copies,
                       save_copy, set_copy_status)

COPY_NAME = {"Ioniq 5": "IONIQ 5", "Ioniq 6": "IONIQ 6"}
CHANNELS = {"social": "Social ad", "search": "Search ad", "email": "Email"}

# Photos for the ad previews. Each entry: file in assets/ad_images/, and the point to keep in frame
# (CSS object-position) when the photo is cropped to the Meta or TikTok shape.
IMAGES = Path(__file__).parent / "assets" / "ad_images"
BRAND_IMAGE = {"Tesla": ("tesla.jpg", "50% 70%"),
               "Hyundai": ("hyundai.jpg", "40% 65%"),
               "Chevrolet": ("chevrolet.jpg", "75% 60%")}
# fast_charging.jpg first: Version 2 shows a plug close-up, not a car that could read as another brand
CHARGING_IMAGES = [("fast_charging.jpg", "65% 50%"), ("charging.jpg", "60% 55%")]
CUSTOM_IMAGE = None  # the marketer's own image as a data URI; set by the uploader in the sidebar
SAMPLE_TAG = '<span class="sample-tag">Sample image</span>'

st.set_page_config(page_title="EV Copy Assistant", layout="wide")

st.markdown("""<style>
.badge{display:inline-block;padding:3px 12px;border-radius:999px;font-size:0.8rem;font-weight:600;margin-bottom:8px}
.badge.green{background:#e7f6ec;color:#1a7f37}.badge.amber{background:#fff4d6;color:#8a5a00}.badge.blue{background:#e8f0fe;color:#1f4fb5}
.meter{margin:2px 0 10px}
.meter-top{display:flex;justify-content:space-between;gap:8px;font-size:0.78rem;color:#57606a;margin-bottom:3px}
.meter-top .green{color:#1a7f37}.meter-top .amber{color:#8a5a00}.meter-top .red{color:#b42318}
.meter-bar{height:6px;background:#eaeef2;border-radius:3px;overflow:hidden}
.meter-fill{height:100%}.meter-fill.green{background:#2da44e}.meter-fill.amber{background:#d4a72c}.meter-fill.red{background:#cf222e}
.chips{margin:6px 0 10px}
.chip{display:inline-block;margin:0 6px 6px 0;padding:3px 10px;border-radius:999px;background:#f1f3f5;color:#1c1e21;font-size:0.8rem}
.ad{border:1px solid #dadde1;border-radius:10px;background:#fff;color:#1c1e21;font-family:-apple-system,Helvetica,Arial,sans-serif;font-size:0.92rem;margin:4px 0 12px;overflow:hidden;max-width:480px}
.ad-top{display:flex;gap:8px;align-items:center;padding:10px 12px 4px;line-height:1.2}
.ad-top small{color:#65676b}
.avatar{width:34px;height:34px;border-radius:50%;background:#1c1e21;color:#fff;display:flex;align-items:center;justify-content:center;font-weight:700}
.ad-text{padding:6px 12px 10px;line-height:1.4}
.more{color:#65676b;font-weight:600}
.ad-media{height:150px;background:linear-gradient(135deg,#dfe7ef,#b9c7d6);display:flex;align-items:center;justify-content:center;color:#4a5a6a;font-weight:600}
img.ad-media{display:block;width:100%;height:250px;object-fit:cover}
.media-wrap{position:relative}
.sample-tag{position:absolute;top:8px;right:8px;z-index:1;background:rgba(0,0,0,.6);color:#fff;font-size:0.7rem;font-weight:600;padding:2px 9px;border-radius:999px;text-shadow:none}
.ad-foot{display:flex;justify-content:space-between;align-items:center;gap:8px;padding:10px 12px;background:#f0f2f5}
.ad-head{font-weight:600}
.cta{background:#e4e6eb;border-radius:6px;padding:6px 12px;font-weight:600;font-size:0.85rem;white-space:nowrap}
.ad.tiktok{background:#000;color:#fff;border:none}
.ad.tiktok{max-width:280px}
.tt-media{position:relative;height:440px;display:flex;flex-direction:column;justify-content:flex-end;padding:14px;background:linear-gradient(180deg,#3a3a3a,#000);line-height:1.4;background-size:cover;text-shadow:0 1px 3px rgba(0,0,0,.6)}
.tt-media .cta{background:#fe2c55;color:#fff;align-self:flex-start;margin-top:10px}
.ad.google{padding:12px 14px;max-width:600px}
.g-url{font-size:0.8rem;color:#202124}
.g-head{color:#1a0dab;font-size:1.15rem;margin:3px 0}
.g-desc{color:#4d5156;line-height:1.4}
</style>""", unsafe_allow_html=True)


@st.cache_resource
def warm_up():
    """Load the embedding model and knowledge base once per server, not per click."""
    _encode(["warm up"])
    _kb()
    return {c["card_id"]: c for c in json.loads((DATA / "feature_cards.json").read_text())["cards"]}


CARDS = warm_up()


# --- placements and length meters ---------------------------------------------------------------

def esc(text):
    return html.escape(text or "")


def cut(text, n):
    """What the platform shows when it truncates `text` at n characters."""
    return text if len(text) <= n else text[:n].rstrip() + "…"


def char_meter(value, spec):
    """One field's length against its placement limit: green fits, amber gets cut off, red is rejected."""
    n = len(value or "")
    limit = spec.get("max") or spec["rec"]
    if spec.get("max") and n > spec["max"]:
        color, msg = "red", f"{n - spec['max']} over the limit, the platform rejects it"
    elif spec.get("rec") and n > spec["rec"]:
        color, msg = "amber", f"last {n - spec['rec']} hidden until the viewer taps “more”"
    else:
        color, msg = "green", "fits"
    pct = min(100, round(100 * n / limit))
    st.markdown(f'<div class="meter"><div class="meter-top"><span>{esc(spec["name"])}</span>'
                f'<span class="{color}">{n} / {limit} · {msg}</span></div>'
                f'<div class="meter-bar"><div class="meter-fill {color}" style="width:{pct}%"></div></div></div>',
                unsafe_allow_html=True)


@st.cache_data
def image_uri(filename):
    """A photo as a data URI, so it can sit inside the preview HTML (st.markdown cannot load local files)."""
    path = IMAGES / filename
    if not path.exists():
        return None
    return "data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode()


def ad_image(brand, slot=0):
    """Photo for the preview in position `slot` (0 = Version 1, 1 = Version 2).
    Version 1 gets the brand's photo; Version 2 gets a charging photo, so the two previews side by side
    never repeat a picture. With no brand photo, both use charging photos (one each)."""
    if brand in BRAND_IMAGE:
        return BRAND_IMAGE[brand] if slot == 0 else CHARGING_IMAGES[(slot - 1) % len(CHARGING_IMAGES)]
    return CHARGING_IMAGES[slot % len(CHARGING_IMAGES)]


@st.cache_data(max_entries=5)
def upload_uri(data):
    """An uploaded image as a JPEG data URI, at most 1200 px on its longest side (phone photos can be
    several MB, and the page re-sends the previews on every rerun). Turned upright using its EXIF data."""
    from PIL import Image, ImageOps  # Pillow is installed with Streamlit
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    im.thumbnail((1200, 1200))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def ad_media(brand, slot):
    """(data URI or None, focus point, is_sample) for one preview.
    An uploaded image is used for both versions, so the marketer compares the two copies over the same creative."""
    if CUSTOM_IMAGE:
        return CUSTOM_IMAGE, "50% 50%", False
    filename, focus = ad_image(brand, slot)
    return image_uri(filename), focus, True


def preview_html(variant, spec, brand, model, slot=0):
    """A simple mock-up of how the ad looks on the chosen platform, cut where the platform cuts it."""
    fields = spec["fields"]
    uri, focus, sample = ad_media(brand, slot)
    tag = SAMPLE_TAG if uri and sample else ""
    if spec["preview"] == "meta":
        text, rec = variant.get("text", ""), fields["text"]["rec"]
        shown = esc(text[:rec].rstrip()) + ('… <span class="more">See more</span>' if len(text) > rec else "")
        head = esc(cut(variant.get("headline", ""), fields["headline"]["rec"]))
        media = (f'<div class="media-wrap"><img class="ad-media" src="{uri}" alt="{esc(model or brand)}" '
                 f'style="object-position:{focus}">{tag}</div>'
                 if uri else f'<div class="ad-media">{esc(model or brand)}</div>')
        return (f'<div class="ad"><div class="ad-top"><div class="avatar">{esc(brand[:1])}</div>'
                f'<div><b>{esc(brand)}</b><br><small>Sponsored</small></div></div>'
                f'<div class="ad-text">{shown}</div>{media}'
                f'<div class="ad-foot"><div class="ad-head">{head}</div><span class="cta">Learn more</span></div></div>')
    if spec["preview"] == "tiktok":
        text = cut(variant.get("text", ""), fields["text"]["rec"])
        # Photo behind the text, darkened toward the bottom so the white caption stays readable
        bg = (f' style="background-image:linear-gradient(180deg,rgba(0,0,0,.05) 35%,rgba(0,0,0,.8)),url({uri});'
              f'background-position:{focus}"' if uri else "")
        return (f'<div class="ad tiktok"><div class="tt-media"{bg}>{tag}<div><b>@{esc(brand.lower())}</b> · Sponsored</div>'
                f'<div>{esc(text)}</div><span class="cta">Learn more</span></div></div>')
    # google: show the full text; the meters flag anything over the hard limit
    domain = brand.lower().replace(" ", "") + ".com"
    return (f'<div class="ad google"><small><b>Sponsored</b></small><div class="g-url">{esc(domain)}</div>'
            f'<div class="g-head">{esc(variant.get("headline", ""))}</div>'
            f'<div class="g-desc">{esc(variant.get("description", ""))}</div></div>')


def placement_spec(result_channel, stored_placement):
    """The placement to measure a result against. If the result is from the channel picked in the sidebar,
    follow the sidebar, so the marketer can switch placements without writing new copy.
    The returned spec carries its PLACEMENTS key, so an edit is re-checked against the same placement."""
    key = placement if result_channel == channel else stored_placement
    spec = PLACEMENTS.get(result_channel, {}).get(key)
    return dict(spec, key=key) if spec else None


# --- rendering ----------------------------------------------------------------------------------

def show_copy(variant, channel, spec=None, brand="", model="", slot=0):
    if spec:
        st.markdown(preview_html(variant, spec, brand, model, slot), unsafe_allow_html=True)
    elif channel == "social":
        st.markdown(f"**{variant['headline']}**")
        st.write(variant["text"])
    elif channel == "search":
        st.markdown(f":blue[**{variant['headline']}**]")
        st.write(variant["description"])
    else:
        st.markdown(f"**Subject:** {variant['subject']}")
        st.caption(f"Preheader: {variant['preheader']}")
        st.write(variant["body"])
    if variant.get("disclaimer"):
        st.caption(variant["disclaimer"])
    if variant.get("edited"):
        st.caption("✏️ Edited by you")
    sources = [CARDS[c]["title"] for c in variant.get("sources", []) if c in CARDS]
    if sources:
        st.caption("Grounded in: " + " · ".join(sources))


def show_meters(variant, spec):
    if not spec:
        return
    for field, field_spec in spec["fields"].items():
        char_meter(variant.get(field, ""), field_spec)
    if spec.get("note"):
        st.caption(spec["note"])


def placement_problems(variant, spec):
    """Fields over a placement's hard limit: the platform would reject the ad."""
    if not spec:
        return []
    return [f"{fs['name']} is {len(variant.get(f) or '') - fs['max']} characters over the {fs['max']}-character "
            f"limit for {spec['label']}"
            for f, fs in spec["fields"].items() if fs.get("max") and len(variant.get(f) or "") > fs["max"]]


def problems_of(review, variant=None, spec=None):
    rules = review["rules"]
    if spec:
        # The placement check below measures these fields against the placement shown now (which can differ
        # from the one the copy was written for), so drop check.py's length line for the same fields.
        rules = [p for p in rules if not any(p.startswith(f"length: {f} ") for f in spec["fields"])]
    return (rules + [f"Unsupported claim: {c}" for c in review["unsupported"]]
            + placement_problems(variant or {}, spec))


def status_badge(review, variant=None, spec=None):
    problems = problems_of(review, variant, spec)
    if problems:
        label, color = f"Needs fixes · {len(problems)} issue(s)", "amber"
    else:
        label, color = "Ready to publish", "green"
    st.markdown(f'<span class="badge {color}">{label}</span>', unsafe_allow_html=True)


def show_review(review, variant=None, spec=None):
    problems = problems_of(review, variant, spec)
    if problems:
        st.markdown("\n".join(f"- {p}" for p in problems))
    else:
        st.caption("Passed rule and fact checks.")
    if review.get("tone"):
        chips = "".join(f'<span class="chip">{esc(trait)} <b>{score}/5</b></span>'
                        for trait, score in review["tone"].items())
        st.markdown(f'<div class="chips">{chips}</div>', unsafe_allow_html=True)


def copy_ready(variant, channel):
    """Plain text per field with Streamlit's built-in copy icon, for pasting into Ads Manager."""
    with st.expander("Copy text"):
        for f in COPY_FIELDS[channel] + ["disclaimer"]:
            if variant.get(f):
                st.caption(f.capitalize())
                st.code(variant[f], language=None, wrap_lines=True)


def draw_variants(area, state, status, spec=None):
    """Draw both variants into `area`. status: 'checking' while the judge runs, else reviews are shown."""
    channel = state["channel"]
    model = COPY_NAME.get(state["draft"].get("model"), state["draft"].get("model")) or ""
    with area.container():
        cols = st.columns(len(state["draft"]["variants"]))
        for i, (col, variant) in enumerate(zip(cols, state["draft"]["variants"])):
            with col, st.container(border=True):
                st.markdown(f"#### Version {i + 1}")
                if status == "final" and st.session_state.get(f"editing{i}"):
                    edit_form(state, i, variant, spec)
                    continue
                if status == "checking":
                    st.markdown('<span class="badge blue">Checking rules and facts…</span>', unsafe_allow_html=True)
                elif state.get("reviews"):
                    status_badge(state["reviews"][i], variant, spec)
                show_copy(variant, channel, spec, state["brand"], model, slot=i)
                show_meters(variant, spec)
                if status != "checking" and state.get("reviews"):
                    show_review(state["reviews"][i], variant, spec)
                if status == "final":
                    copy_ready(variant, channel)
                    final_buttons(state, i, variant)


def final_buttons(state, i, variant):
    review = state["reviews"][i]
    b1, b2, b3 = st.columns(3)
    if b1.button("Edit", key=f"edit{i}", use_container_width=True):
        st.session_state[f"editing{i}"] = True
        st.rerun()
    if b2.button("Save", key=f"save{i}", use_container_width=True):
        save_copy(state["brand"], state["draft"]["model"], state["channel"], state["brief"], variant, review, "saved")
        st.toast("Saved")
    if b3.button("Approve", key=f"approve{i}", type="primary", use_container_width=True):
        save_copy(state["brand"], state["draft"]["model"], state["channel"], state["brief"], variant, review, "approved")
        st.toast("Approved — future copy for this brand and channel will use it as an example")


def edit_form(state, i, variant, spec=None):
    """Let the marketer rewrite a version, then run the same rule and fact checks on it."""
    channel = state["channel"]
    edited = {}
    for f in COPY_FIELDS[channel] + ["disclaimer"]:
        if f == "body":
            edited[f] = st.text_area("Body", variant.get(f, ""), key=f"field{i}_{f}", height=220)
        else:
            edited[f] = st.text_input(f.capitalize(), variant.get(f, ""), key=f"field{i}_{f}")
        if spec and f in spec["fields"]:
            char_meter(edited[f], spec["fields"][f])  # updates when you press Enter or click away
    c1, c2 = st.columns(2)
    if c1.button("Apply & re-check", key=f"apply{i}", type="primary", use_container_width=True):
        new = dict(variant, **edited, edited=True)
        draft = state["draft"]
        with st.spinner("Checking your edit…"):
            rules_found = check_rules(new, state["brand"], channel, draft["model"], draft["cards"],
                                      placement=spec["key"] if spec else None)
            j = judge([_copy_text(new, channel)], state["brand"], draft["basket"]["cards"],
                      draft["basket"]["specs"], tone=True)[0]
        draft["variants"][i] = new
        state["reviews"][i] = {"rules": rules_found, "unsupported": unsupported(j), "tone": j["tone"],
                               "claims": j["claims"]}
        st.session_state[f"editing{i}"] = False
        st.rerun()
    if c2.button("Cancel", key=f"cancel{i}", use_container_width=True):
        st.session_state[f"editing{i}"] = False
        st.rerun()


def show_evidence(state):
    draft = state["draft"]
    with st.expander("Evidence: what the copy was allowed to use"):
        st.markdown("**Feature cards** (summaries of the owner's manual)")
        for card_id in draft["cards"]:
            c = CARDS[card_id]
            st.markdown(f"- **{c['title']}** — {c['summary']}  \n"
                        f"  <small>Caution: {c['caution'] or 'none'} · Source: {c['source']} p. "
                        f"{', '.join(map(str, c['pages']))}</small>", unsafe_allow_html=True)
        st.markdown("**Spec numbers** (synthetic class dataset)")
        st.code(draft["basket"]["specs"], language=None)
    if state.get("history"):
        with st.expander(f"Earlier version (rewritten to fix {sum(len(r['rules']) + len(r['unsupported']) for r in state['history'][-1]['reviews'])} issue(s))"):
            old = state["history"][-1]
            for i, (v, r) in enumerate(zip(old["draft"]["variants"], old["reviews"]), 1):
                st.markdown(f"**Version {i} before**")
                show_copy(v, state["channel"])
                show_review(r)


EXPORT_FIELDS = ["headline", "text", "description", "subject", "preheader", "body", "disclaimer"]


def export_csv(rows):
    """Saved copy as a CSV: one row per copy, one column per text field."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["status", "brand", "model", "channel", "brief", *EXPORT_FIELDS, "created_at_utc"])
    for row in rows:
        v = row["variant"]
        writer.writerow([row["status"], row["brand"], row["model"] or "", row["channel"], row["brief"],
                         *(v.get(f, "") for f in EXPORT_FIELDS), row["created_at"]])
    return buf.getvalue()


# --- page ---------------------------------------------------------------------------------------

st.title("⚡ EV Copywriting Assistant")
st.caption("Ad copy grounded in owner's-manual facts and brand voice. Brand guides, specs and past ads are "
           "synthetic class data; feature cards summarize real owner's manuals.")

with st.sidebar:
    brand = st.selectbox("Brand", BRANDS)
    models = [m for m, b in MODEL_BRAND.items() if b == brand]
    model = st.selectbox("Model", ["(any)"] + models, format_func=lambda m: COPY_NAME.get(m, m))
    channel = st.radio("Channel", list(CHANNELS), format_func=CHANNELS.get)
    options = PLACEMENTS.get(channel, {})
    placement = (st.selectbox("Where will it run?", list(options), format_func=lambda k: options[k]["label"],
                              help="Sets the character limits and the preview. You can switch it after the "
                                   "copy is written to see how the same copy fits elsewhere.")
                 if options else None)
    if placement and options[placement]["preview"] in ("meta", "tiktok"):
        upload = st.file_uploader("Your ad image (optional)", type=["jpg", "jpeg", "png", "webp"],
                                  key="ad_image_upload",
                                  help="Preview the copy over your own creative. Without one, the previews use "
                                       "sample photos. The image is only used in this session; it is not saved.")
        if upload:
            try:
                CUSTOM_IMAGE = upload_uri(upload.getvalue())
            except Exception:
                st.error("Couldn't read that image. Try a JPG or PNG.")
    brief = st.text_area("Brief", placeholder="e.g. Road trip: the car plans the charging stops for you", height=120)
    go = st.button("Write copy", type="primary", use_container_width=True, disabled=not brief.strip())

create, saved = st.tabs(["Create", "Saved & approved"])

with create:
    if go:
        box = st.status("Finding facts and writing two versions…", expanded=True)
        area = st.empty()
        spec_now = placement_spec(channel, placement)
        steps = []  # kept with the result, so the finished steps still show after the page redraws

        def step(text):
            steps.append(text)
            box.markdown(text)

        def on_update(node, state, seconds):
            if node == "write":
                n_cards = len(state["draft"].get("cards", []))
                step(f"✓ Found {n_cards} feature cards and wrote 2 versions · {seconds}s")
                box.update(label="Checking rules and facts…")
                draw_variants(area, state, "checking", spec_now)
            elif node == "rewrite":
                step(f"✓ Rewrote both versions to fix the issues · {seconds}s")
                box.update(label="Checking the rewrite…")
                draw_variants(area, state, "checking", spec_now)
            elif node == "review":
                reviews = state.get("reviews", [])
                n_rules = sum(len(r["rules"]) for r in reviews)
                n_claims = sum(len(r["unsupported"]) for r in reviews)
                step(f"{'✓' if n_rules == 0 else '⚠'} Rule check: {n_rules} issue(s) "
                     f"(length, banned words, competitor names, numbers, disclaimers)")
                step(f"{'✓' if n_claims == 0 else '⚠'} Fact check: {n_claims} claim(s) not found in the evidence "
                     f"· {seconds}s")
                if not passed(state) and state["attempts"] < MAX_ATTEMPTS:
                    box.update(label="Issues found · rewriting once…")
                draw_variants(area, state, "reviewed", spec_now)

        try:
            result = run(brief.strip(), brand, channel, None if model == "(any)" else model, on_update=on_update,
                         placement=placement)
        except Exception as e:  # e.g. Groq rate limit (free tier: ~3 requests per minute per model)
            box.update(label="Something went wrong", state="error", expanded=True)
            st.error(f"{e}\n\nIf this is a rate limit, wait a minute and click Write copy again.")
            st.stop()
        result["placement"] = placement
        result["steps"] = steps
        st.session_state["result"] = result
        for k in [k for k in st.session_state if k.startswith(("editing", "field"))]:
            del st.session_state[k]
        st.rerun()  # redraw from session state so the Save / Approve buttons work

    if "result" in st.session_state:
        r = st.session_state["result"]
        spec = placement_spec(r["channel"], r.get("placement"))
        where = f" · {spec['label']}" if spec else ""
        st.caption(f"{r['brand']} · {COPY_NAME.get(r['draft']['model'], r['draft']['model']) or 'any model'} · "
                   f"{CHANNELS[r['channel']]}{where} · “{r['brief']}” · {r['seconds']}s total · "
                   f"{'passed' if r['passed'] else 'issues remain'} after {r['attempts']} attempt(s)")
        if r.get("steps"):
            done = "All checks passed" if r["passed"] else "Done · some issues left for you to review"
            with st.status(f"{done} · {r['seconds']}s · {r['attempts']} attempt(s)", state="complete",
                           expanded=False):
                for s in r["steps"]:
                    st.markdown(s)
        draw_variants(st.empty(), r, "final", spec)
        show_evidence(r)

with saved:
    rows = list_copies(None)
    if not rows:
        st.info("Nothing saved yet. Use Save or Approve on a version.")
    else:
        f1, f2 = st.columns([3, 1])
        show = f1.radio("Show", ["All", "Approved", "Saved"], horizontal=True, label_visibility="collapsed")
        if show != "All":
            rows = [row for row in rows if row["status"] == show.lower()]
        f2.download_button("Download CSV", export_csv(rows), "ev_copy_export.csv", "text/csv",
                           use_container_width=True, disabled=not rows)
    for row in rows:
        with st.container(border=True):
            color = "green" if row["status"] == "approved" else "blue"
            st.markdown(f'<span class="badge {color}">{row["status"].capitalize()}</span>', unsafe_allow_html=True)
            st.markdown(f"{row['brand']} · {COPY_NAME.get(row['model'], row['model'] or 'any')} · "
                        f"{CHANNELS[row['channel']]} · {row['created_at']} UTC  \nBrief: {row['brief']}")
            show_copy(row["variant"], row["channel"])
            c1, c2, _ = st.columns([1, 1, 3])
            if row["status"] == "approved":
                if c1.button("Unapprove", key=f"unapprove{row['id']}", use_container_width=True):
                    set_copy_status(row["id"], "saved")
                    st.rerun()
            elif c1.button("Approve", key=f"reapprove{row['id']}", use_container_width=True):
                set_copy_status(row["id"], "approved")
                st.rerun()
            confirm_key = f"confirm_delete{row['id']}"
            if not st.session_state.get(confirm_key):
                if c2.button("Delete", key=f"delete{row['id']}", use_container_width=True):
                    st.session_state[confirm_key] = True
                    st.rerun()
            else:
                st.warning("Delete this copy permanently? This cannot be undone.")
                d1, d2, _ = st.columns([1, 1, 3])
                if d1.button("Confirm delete", key=f"yes{row['id']}", type="primary", use_container_width=True):
                    delete_copy(row["id"])
                    del st.session_state[confirm_key]
                    st.rerun()
                if d2.button("Cancel", key=f"no{row['id']}", use_container_width=True):
                    del st.session_state[confirm_key]
                    st.rerun()