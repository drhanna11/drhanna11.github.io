#!/usr/bin/env python3
"""Generate static HTML, sitemap.xml, and robots.txt from data/*.json."""
from __future__ import annotations

import json
import re
import shutil
from datetime import date
from html import escape
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
TODAY = date.today().isoformat()

site = json.loads((DATA / "site.json").read_text(encoding="utf-8"))
appliances = json.loads((DATA / "appliances.json").read_text(encoding="utf-8"))
cities = json.loads((DATA / "cities.json").read_text(encoding="utf-8"))
listings = json.loads((DATA / "listings.json").read_text(encoding="utf-8"))
affiliates_cfg = json.loads((DATA / "affiliates.json").read_text(encoding="utf-8"))
DO_NOT_LIST_PATH = DATA / "do-not-list.json"
do_not_list = json.loads(DO_NOT_LIST_PATH.read_text(encoding="utf-8")) if DO_NOT_LIST_PATH.exists() else []


def _norm_url(value: str | None) -> str:
    return (value or "").strip().rstrip("/").lower()


def _norm_phone(value: str | None) -> str:
    return "".join(ch for ch in (value or "") if ch.isdigit())


def listing_is_blocked(listing: dict) -> bool:
    """True if a shop is on data/do-not-list.json (id, slug, site, phone, email, or name)."""
    listing_id = (listing.get("id") or "").strip()
    slug = (listing.get("slug") or "").strip()
    website = _norm_url(listing.get("website"))
    phone = _norm_phone(listing.get("phone"))
    email = (listing.get("email") or "").strip().lower()
    name = (listing.get("name") or "").strip().lower()
    for entry in do_not_list:
        if listing_id and listing_id == (entry.get("id") or "").strip():
            return True
        if slug and slug == (entry.get("slug") or "").strip():
            return True
        if website and website == _norm_url(entry.get("website")):
            return True
        if phone and phone == _norm_phone(entry.get("phone")):
            return True
        if email and email == (entry.get("email") or "").strip().lower():
            return True
        if name and name == (entry.get("name") or "").strip().lower():
            return True
    return False


_skipped = [l for l in listings if listing_is_blocked(l)]
if _skipped:
    print("Skipping do-not-list shop(s): " + ", ".join(l.get("slug") or l.get("id") or "?" for l in _skipped))
listings = [l for l in listings if not listing_is_blocked(l)]
AFF_PROGRAMS = affiliates_cfg.get("programs", {})
AFF_PLACEMENTS = affiliates_cfg.get("placements", {})

APPLIANCE_BY_SLUG = {a["slug"]: a for a in appliances}
CITY_BY_SLUG = {c["slug"]: c for c in cities}
LISTINGS_BY_SLUG = {l["slug"]: l for l in listings}
LISTINGS = sorted(listings, key=lambda l: l["name"].lower())


# SITE RULE (owner standing rule, Dec 3, 2026): NO inline affiliate disclosure text, notices,
# banners, "may earn a commission" lines, "As an Amazon Associate..." sentences, or
# "affiliate disclosure" callouts on ANY generated page, including all new pages and DIY pages.
# The ONLY allowed disclosure surfaces are the footer link to /disclosure/ and the content of the
# disclosure page itself. Do not add disclosure text to templates. Keep rel="sponsored nofollow noopener" on affiliate links.


def href(page_file: str, target: str) -> str:
    """Relative URL from a generated file (e.g. phoenix/index.html) to a site path.

    Home links use the directory form (./ or ../), not index.html. GitHub Pages
    serves /index.html as a 200 with a canonical of /, which Search Console
    reports as an alternate page if anything links to the file URL.
    404.html is served for any missing path, so its links are root-relative.
    """
    raw = (target or "/").strip() or "/"
    if not raw.startswith("/"):
        raw = "/" + raw
    if Path(page_file).name == "404.html":
        return raw
    depth = Path(page_file).as_posix().count("/")
    prefix = "../" * depth
    if raw == "/":
        return prefix if prefix else "./"
    return prefix + raw.lstrip("/")


def tel_href(phone: str) -> str:
    return f"tel:+1{phone}"


def e(text) -> str:
    return escape("" if text is None else str(text), quote=True)


def social_description(text: str, limit: int = 200) -> str:
    """Trim a meta description to a social-card length without breaking a word."""
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rstrip()
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" ,.;:/-") + "…"


COST_DATA = json.loads((DATA / "repair-costs.json").read_text(encoding="utf-8"))

# Distinctive title focus drawn from Search Console queries (last 28 days, Nov 2026).
CITY_TITLE_FOCUS = {
    ("phoenix", "mesa"): "Appliance & Fridge",
    ("phoenix", "chandler"): "Oven & Appliance",
    ("phoenix", "scottsdale"): "Appliance",
    ("phoenix", "gilbert"): "Appliance",
    ("phoenix", "tempe"): "Appliance",
    ("phoenix", "glendale"): "Appliance",
    ("phoenix", "peoria"): "Appliance",
    ("riverside-county", "hemet"): "Appliance & Fridge",
    ("riverside-county", "temecula"): "Appliance & Fridge",
    ("riverside-county", "menifee"): "Appliance & Fridge",
    ("riverside-county", "lake-elsinore"): "Appliance",
    ("riverside-county", "cathedral-city"): "Appliance",
    ("riverside-county", "riverside"): "Appliance",
    ("riverside-county", "coachella-valley"): "Ice Maker & Appliance",
    ("riverside-county", "palm-springs"): "Appliance",
    ("riverside-county", "palm-desert"): "Appliance",
    ("riverside-county", "indio"): "Appliance",
}


def fit_seo(text: str, limit: int) -> str:
    """Trim a title or meta description to a character budget without breaking a word."""
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rstrip()
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" ,.;:/-") + "…"


def fees_path_for(metro: dict) -> str:
    if metro.get("slug") == "riverside-county":
        return "/riverside-county/service-call-fees/"
    return "/phoenix/service-call-fees/"


def typical_repair_costs_html(page_file: str, place: str, metro: dict) -> str:
    """National estimate table, clearly labeled, with sources. Not invented local prices."""
    sources = COST_DATA["sources"]
    src_links = " · ".join(
        f'<a href="{e(s["url"])}" rel="noopener noreferrer">{e(s["label"])}</a>'
        f' (updated {e(s["updated"])}, accessed {e(COST_DATA["accessed"])})'
        for s in sources
    )
    ha = COST_DATA["overall"]["homeadvisor"]
    fx = COST_DATA["overall"]["fixr"]
    rows = []
    for item in COST_DATA["byAppliance"]:
        ha_r = item.get("homeadvisor") or "—"
        fx_r = item.get("fixr") or "—"
        rows.append(f"<tr><th scope='row'>{e(item['name'])}</th><td>{e(ha_r)}</td><td>{e(fx_r)}</td></tr>")
    fees = href(page_file, fees_path_for(metro))
    replace = href(page_file, "/guides/repair-vs-replace/")
    return f"""
    <section class="section" id="typical-repair-costs">
      <h2>Typical repair costs</h2>
      <p class="cost-note">{e(COST_DATA["disclaimer"])} These figures are national estimates, not {e(place)}-specific quotes.</p>
      <p class="cost-note">HomeAdvisor’s overall typical range is {e(ha['range'])} (average {e(ha['average'])}). Fixr’s national average is {e(fx['average'])}, with a typical range of {e(fx['range'])}.</p>
      <div class="table-scroll">
        <table class="cost-table">
          <caption>Typical national appliance repair ranges</caption>
          <thead>
            <tr><th>Appliance</th><th>HomeAdvisor</th><th>Fixr</th></tr>
          </thead>
          <tbody>
            {''.join(rows)}
          </tbody>
        </table>
      </div>
      <p class="cost-note">Sources: {src_links}.</p>
      <p>For trip or diagnostic fees that shops in this directory have actually published, see <a href="{e(fees)}">service-call fees local shops publish</a>. For help deciding whether a quoted repair is worth it, see <a href="{e(replace)}">repair or replace an appliance</a>.</p>
    </section>"""


def brands_serviced_html(page_file: str, shops: list[dict], place: str) -> str:
    """Brands only when listings.json has a non-empty brands list (from the shop's own site or a recorded public source)."""
    named = [l for l in shops if l.get("brands")]
    unnamed = [l for l in shops if not l.get("brands")]
    intro = (
        f"We list a brand here only when the shop named it on its own website or another public source we recorded. "
        f"{len(named)} of {len(shops)} shop{'s' if len(shops) != 1 else ''} on this {e(place)} page published a brand list. "
        "If a shop is missing, that is not a claim it refuses your brand — many write only “all major brands.” Confirm your model when you call."
    )
    if not named:
        return f"""
    <section class="section" id="brands-serviced">
      <h2>Brands {e(place)} shops say they service</h2>
      <p>{intro} None of the shops on this page published a brand-by-brand list on the sources we opened.</p>
    </section>"""
    rows = []
    for l in named:
        brands = ", ".join(l.get("brands") or [])
        url = href(page_file, listing_url(l))
        rows.append(f'<tr><th scope="row"><a href="{e(url)}">{e(l["name"])}</a></th><td>{e(brands)}</td></tr>')
    unnamed_note = ""
    if unnamed:
        names = ", ".join(l["name"] for l in unnamed)
        unnamed_note = (
            f"<p class='cost-note'>Shops on this page that did not publish a brand-by-brand list: {e(names)}. "
            "Some of them say they work on major brands in general terms — confirm when you call.</p>"
        )
    return f"""
    <section class="section" id="brands-serviced">
      <h2>Brands {e(place)} shops say they service</h2>
      <p>{intro}</p>
      <div class="table-scroll">
        <table class="brand-table">
          <thead><tr><th>Shop</th><th>Brands named on a source we opened</th></tr></thead>
          <tbody>{''.join(rows)}</tbody>
        </table>
      </div>
      {unnamed_note}
    </section>"""


def faq_block(heading: str, items: list[tuple[str, str]]) -> tuple[str, str]:
    """Return (visible FAQ HTML, FAQPage JSON-LD)."""
    if not items:
        return "", ""
    html = '<section class="section faq"><h2>' + e(heading) + "</h2>" + "".join(
        f"<details><summary>{e(q)}</summary><p>{e(a)}</p></details>" for q, a in items
    ) + "</section>"
    ld = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}}
            for q, a in items
        ],
    })
    return html, ld


def appliance_count_phrase(shops: list[dict]) -> str:
    parts = []
    for app in appliances:
        n = len([l for l in shops if app["slug"] in (l.get("appliances") or [])])
        if n:
            parts.append(f"{n} list {app['name'].lower()} repair")
    if not parts:
        return "None of the shops on this page published a specific appliance list on the sources we opened."
    phrase = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + f", and {parts[-1]}"
    if phrase[0].isdigit():
        # "12 list refrigerator repair" -> keep as-is after an intro sentence.
        return f"{phrase} on a source we opened."
    return f"{phrase[0].upper() + phrase[1:]} on a source we opened."


def subcity_seo_title(name: str, state: str, n: int, focus: str) -> str:
    candidates = [
        f"{name} {state} Independent {focus} Repair — {n} Shops",
        f"{name} {state} Independent {focus} Repair",
        f"{name} {state} {focus} Repair — {n} Independent Shops",
        f"{name} {state} Independent Appliance Repair",
        f"Appliance repair in {name}, {state} — independent techs",
    ]
    for t in candidates:
        if len(t) <= 60:
            return t
    return fit_seo(candidates[-1], 60)


def subcity_seo_desc(name: str, region: str, n: int, based: list, split: bool, shops: list[dict], focus: str) -> str:
    base_count = f"{n} shops" if n != 1 else "1 shop"
    based_bit = f", including {len(based)} based in {name}" if split and based else ""
    highlight = ""
    if "Fridge" in focus:
        highlight = " Fridge repair included."
    elif "Ice Maker" in focus:
        highlight = " Ice-maker repair included."
    elif "Oven" in focus:
        highlight = " Oven and range repair included."
    candidates = [
        f"Independent appliance repair in {name}, {region}. {base_count} in this directory published this city{based_bit}.{highlight} Call directly — not a lead mill.",
        f"Independent appliance repair in {name}, {region}. {base_count} published this city{based_bit}.{highlight} Call directly.",
        f"Independent appliance repair in {name}, {region}. {base_count} published this city.{highlight} Call directly.",
        f"Independent appliance repair in {name}, {region}. {base_count} published this city. Call directly.",
    ]
    for desc in candidates:
        if len(desc) <= 155:
            return desc
    return fit_seo(candidates[-1], 155)


def subcity_local_faq(metro: dict, subcity: dict, shops: list[dict], based: list, others: list, split: bool) -> tuple[str, str]:
    name = subcity["name"]
    slug = subcity["slug"]
    n = len(shops)
    if split:
        how_many = (
            f"{n} shops in this directory publish {name} on a source we opened: "
            f"{len(based)} based in {name} and {len(others)} based elsewhere that list it in their service area. "
            "This is a researched starting set, not a complete census."
        )
    else:
        how_many = (
            f"{n} shop{'s' if n != 1 else ''} in this directory published {name} on a source we opened. "
            "This is a researched starting set, not a complete census. A nearby city page or the metro directory may list shops that will still drive to you — call and ask."
        )
    ha = COST_DATA["overall"]["homeadvisor"]
    costs = (
        f"We do not invent local prices for {name}. National estimates from HomeAdvisor (updated June 17, 2026) put a typical appliance repair between {ha['range']} (average {ha['average']}); "
        "a refrigerator is often listed at $200–$300. Fixr (updated January 30, 2025) lists a national average of $200. "
        "Your bill depends on the diagnosis, the part, and the shop. See the cost table on this page, and the service-call fees page for trip fees shops in this directory have published."
    )
    named = [l for l in shops if l.get("brands")]
    brands = (
        f"{len(named)} of {n} shops on this page published a brand-by-brand list on a source we opened; those names appear in the brands section. "
        "If your brand is not listed, call and ask — many shops say they work on major brands without naming them. A brand name on a website is the shop’s claim, not a rating from this directory."
    )
    apps = appliance_count_phrase(shops)
    what = (
        f"On this {name} page, {apps} Always confirm your model and ZIP when you call, because coverage can change."
    )
    if metro.get("slug") == "phoenix":
        license_q = f"Do Arizona appliance repair shops need a license to work in {name}?"
        license_a = (
            "Arizona contractors are licensed by the Registrar of Contractors (ROC). If a shop publishes an ROC number, we record that as the shop’s claim; you can confirm it in the ROC’s public contractor search before you book. "
            "Not every appliance job requires the same license type — ask the shop which credential covers your repair."
        )
    else:
        license_q = f"Do California appliance repair shops in {name} need a BHGS registration?"
        license_a = (
            "Yes. California requires businesses that repair major home appliances for a fee to register with the Bureau of Household Goods and Services (BHGS). "
            "Look the shop up in the DCA License Search, or follow the step-by-step BHGS guide on this site, before you book."
        )

    local_map = {
        "mesa": (
            f"Does a garage refrigerator in {name} change the repair?",
            "Often, yes. Garage fridges and freezers run hot in the East Valley summer. If a second refrigerator in a garage stops keeping temperature, tell the shop where it lives — it changes the diagnosis. Southeast Mesa, Gold Canyon, and Apache Junction also sit at the edge of some service areas; ask about any extra trip charge.",
        ),
        "chandler": (
            f"Does hard water in {name} affect dishwashers and ice makers?",
            "It can. The City of Chandler’s 2025 drinking water quality report lists total hardness of 10.1 to 16.8 grains per gallon. Scale is a common factor in dishwasher, ice maker, and refrigerator water-line problems, so mention white buildup or slow water flow when you call. Sun Lakes, Chandler Heights, and the San Tan Valley edge may also carry an extra trip charge.",
        ),
        "scottsdale": (
            f"Can I get luxury or built-in brand repair in {name}?",
            "Some shops on this page name brands such as Sub-Zero, Wolf, Thermador, or Viking on their own sites. Ask whether they work on your exact model before you book. Scottsdale water is also hard, which can affect ice makers and water lines. North Scottsdale, Rio Verde, Carefree, and Cave Creek sit at the far end of some service areas — ask about trip charges.",
        ),
        "gilbert": (
            f"Does hard water in {name} affect appliance repairs?",
            "It can. The Town of Gilbert’s 2025 Annual Drinking Water Quality Report lists total hardness averaging about 10.8 grains per gallon. Mention scale or slow water flow if you see it, especially on dishwashers, ice makers, and refrigerator water lines. South Gilbert near Queen Creek and San Tan Valley can sit at the edge of a service area.",
        ),
        "tempe": (
            f"If I rent in {name}, should I call a repair shop first?",
            "Call your landlord or property manager first if the appliance came with the rental. Arizona’s landlord-tenant law (A.R.S. 33-1324) says a landlord must keep appliances the landlord supplied in good and safe working order. If you are hiring a shop yourself, still ask about the service-call fee and whether your brand is covered. Tempe water is also hard, which can affect dishwashers and ice makers.",
        ),
        "glendale": (
            f"My washer or dishwasher fills slowly in {name} at certain times of day. Is it broken?",
            "Not always. The City of Glendale says pressure can drop during peak demand, about 6 to 8 a.m. and 6 to 9 p.m., and that permanent low pressure should be reported to the city for a pressure check. If a washer, dishwasher, or ice maker only acts up during those hours, try it at another time and tell the shop what you saw. If pressure is low all day, call the city first (623-930-2700).",
        ),
        "peoria": (
            f"Why are so few shops based in {name}?",
            f"Most shops that serve {name} on this page are based in central Phoenix or elsewhere in the Valley and list {name} in their service area. A shop's base city matters less than whether it covers your ZIP, so ask about your address and any trip charge when you call — far-north {name} near Vistancia and Lake Pleasant can sit at the edge of a route. The City of Peoria also publishes an interactive water hardness map if you suspect scale in a dishwasher or ice maker.",
        ),
        "hemet": (
            f"Do {name} shops charge extra for farther addresses?",
            "Some do. At least one Hemet shop publishes different service-call amounts by community, with higher tiers for places such as Idyllwild, Anza, and Aguanga. Ask what the service call costs for your address before you book, and have the brand and model ready. If you live in a mobile or manufactured home, say so when you call.",
        ),
        "san-jacinto": (
            f"Why are only a few shops listed for {name}?",
            f"Only {n} shops in this directory have published {name} by name on a source we opened. That does not mean no one will drive here. Check the nearby Hemet page and the Riverside County directory, then call and ask about your ZIP and any trip fee.",
        ),
        "riverside": (
            f"Are the shops on this {name} page the same as a national chain?",
            "No. This directory lists independent or locally based shops, not a national franchise lead form. If you were comparing a chain such as Mr. Appliance, use the shop’s own name, address, and California BHGS registration to see who would actually show up.",
        ),
        "coachella-valley": (
            f"Why does desert heat matter for a refrigerator in the {name}?",
            "Summer heat and garage or outdoor-adjacent installations put extra load on refrigerators and ice makers in the Coachella Valley. Tell the shop where the unit lives and how long it has been warm. This site also has a step-by-step guide for a refrigerator that stopped cooling in the Coachella Valley. A few shops on this page name Scotsman or other ice-machine brands — confirm your model when you call.",
        ),
        "palm-springs": (
            f"Why does desert heat matter for a refrigerator in {name}?",
            "Summer heat puts extra load on refrigerators and ice makers in the Coachella Valley. Tell the shop where the unit lives. See also this site’s Coachella Valley guide for a refrigerator that is not cooling, and confirm ice-maker or built-in brand coverage when you call.",
        ),
        "palm-desert": (
            f"Why does desert heat matter for a refrigerator in {name}?",
            "Summer heat puts extra load on refrigerators and ice makers in the Coachella Valley. Tell the shop where the unit lives. See also this site’s Coachella Valley guide for a refrigerator that is not cooling, and confirm your brand and ZIP when you call.",
        ),
        "indio": (
            f"Why does desert heat matter for a refrigerator in {name}?",
            "Summer heat puts extra load on refrigerators and ice makers in the Coachella Valley. Tell the shop where the unit lives. See also this site’s Coachella Valley guide for a refrigerator that is not cooling, and confirm your brand and ZIP when you call.",
        ),
        "cathedral-city": (
            f"Why does desert heat matter for a refrigerator in {name}?",
            "Summer heat puts extra load on refrigerators and ice makers in the Coachella Valley. Tell the shop where the unit lives. See also this site’s Coachella Valley guide for a refrigerator that is not cooling, and confirm your brand and ZIP when you call.",
        ),
        "temecula": (
            f"Do shops that list {name} also cover nearby southwest county cities?",
            "Many do — Murrieta, Menifee, Lake Elsinore, and other southwest Riverside County cities often appear on the same service-area lists — but we only show a city when the shop published it. Confirm your ZIP, any trip fee, and whether your refrigerator, freezer, or dishwasher is a brand they will work on.",
        ),
        "menifee": (
            f"Do shops that list {name} also cover nearby cities?",
            "Many southwest Riverside County shops cover more than one city, but we only list a city the shop published. Confirm your ZIP and the service-call fee for your address, especially if you are between Menifee, Perris, and Lake Elsinore.",
        ),
        "lake-elsinore": (
            f"Do shops that list {name} also cover nearby cities?",
            "Many southwest Riverside County shops cover more than one city, but we only list a city the shop published. Confirm your ZIP and any trip fee when you call, especially around Wildomar, Canyon Lake, and the west side of the lake.",
        ),
        "moreno-valley": (
            f"How do I tell an independent {name} shop from a lead form or chain?",
            "Use the shop’s published name, phone, and California BHGS registration, and be wary of sites that only collect a form and promise to send “a local tech.” This directory lists independent or locally based shops you can call directly. See also this site’s guide to spotting a lead-generation repair site.",
        ),
        "corona": (
            f"Should I check a BHGS registration before hiring a shop in {name}?",
            "Yes. California appliance repair dealers must register with BHGS. Look the shop up in the DCA License Search, or use the step-by-step guide on this site, and ask about the service-call fee for your address before you book.",
        ),
    }
    local = local_map.get(slug) or (
        f"What should I ask before a shop drives to {name}?",
        "Ask whether they still serve your ZIP, what the service-call or trip fee is for your address, whether your brand and model are covered, and when the next opening is. Coverage and fees can change after a website is written.",
    )

    items = [
        (f"How many independent appliance repair shops in this directory serve {name}?", how_many),
        (f"What do typical appliance repairs cost in {name}?", costs),
        (f"Which brands do {name} shops service?", brands),
        (f"Can I get refrigerator or washer repair in {name}?", what),
        (license_q, license_a),
        local,
    ]
    return faq_block(f"{name} appliance repair questions", items)


def metro_seo_title(metro: dict, n: int) -> str:
    if metro["slug"] == "phoenix":
        candidates = [
            f"Phoenix AZ Independent Appliance Repair — {n} Shops",
            "Phoenix AZ Independent Appliance Repair",
        ]
    else:
        candidates = [
            f"Riverside County Independent Appliance Repair — {n} Shops",
            "Riverside County CA Independent Appliance Repair",
        ]
    for t in candidates:
        if len(t) <= 60:
            return t
    return fit_seo(candidates[-1], 60)


def metro_seo_desc(metro: dict, n: int) -> str:
    if metro["slug"] == "phoenix":
        desc = (
            f"Independent appliance repair in Phoenix and the Valley, including Mesa, Scottsdale, "
            f"and West Valley cities such as Youngtown. {n} shops. Call directly."
        )
    else:
        desc = (
            f"Independent appliance repair in Riverside County and the Inland Empire. "
            f"{n} shops from Corona to Temecula, Hemet, and the Coachella Valley. Call directly."
        )
    return fit_seo(desc, 155)


def metro_faq_items(metro: dict, shops: list[dict], faq_coverage: str, faq_only: str) -> list[tuple[str, str]]:
    label = metro_nav_label(metro)
    n = len(shops)
    ha = COST_DATA["overall"]["homeadvisor"]
    named = [l for l in shops if l.get("brands")]
    costs = (
        f"We do not invent local prices. HomeAdvisor (updated June 17, 2026) puts a typical national appliance repair between {ha['range']} (average {ha['average']}). "
        "See the cost table on this page for by-appliance ranges, and the service-call fees page for trip or diagnostic fees that shops in this directory have published."
    )
    brands = (
        f"{len(named)} of {n} shops in this {label} directory published a brand-by-brand list on a source we opened. "
        "Those names appear in the brands section. A missing brand is not a refusal — confirm your model when you call."
    )
    if metro["slug"] == "phoenix":
        license_q = "Do Phoenix-area appliance repair shops need an Arizona license?"
        license_a = (
            "Arizona contractors are licensed by the Registrar of Contractors (ROC). If a shop publishes an ROC number, we record that as the shop’s claim; confirm it in the ROC public search before you book. "
            "Ask which credential covers your repair."
        )
        local_q = "Do these shops cover West Valley cities such as Youngtown or Sun City?"
        local_a = (
            "Some do, when they published that city on a source we opened. City pages are live for Mesa, Chandler, Scottsdale, Gilbert, Tempe, Glendale, and Peoria; other West Valley coverage is listed on each shop’s profile. "
            "If your city is not on a shop’s list, still call — coverage can be broader than the website copy, or it may have changed."
        )
    else:
        license_q = "Do Riverside County appliance repair shops need a BHGS registration?"
        license_a = (
            "Yes. California requires businesses that repair major home appliances for a fee to register with the Bureau of Household Goods and Services. "
            "Use the DCA License Search, or the step-by-step BHGS guide on this site, before you book."
        )
        local_q = "Does this directory cover both the Inland Empire and the Coachella Valley?"
        local_a = (
            "Yes. The county directory and the city pages include west-county cities such as Riverside, Corona, Temecula, and Hemet, and desert cities in the Coachella Valley. "
            "Open the city page for where you live, then confirm your ZIP with the shop."
        )
    return [
        ("Do these shops cover my city?", faq_coverage),
        (f"Are these the only independent techs in {label}?", faq_only),
        (f"What do typical appliance repairs cost in {label}?", costs),
        (f"Which brands do {label} shops service?", brands),
        (license_q, license_a),
        (local_q, local_a),
    ]


def appliance_seo_title(app: dict, label: str, n: int) -> str:
    name = app["name"]
    candidates = [
        f"{name} Repair in {label} — {n} Independent Shops",
        f"{name} Repair in {label} — Independent Techs",
        f"{name} repair in {label} — independent techs",
    ]
    for t in candidates:
        if len(t) <= 60:
            return t
    return fit_seo(candidates[-1], 60)


def appliance_seo_desc(app: dict, place: str, n: int, metro_slug: str) -> str:
    extra = ""
    slug = app["slug"]
    if metro_slug == "phoenix" and slug in {"dishwasher", "refrigerator"}:
        extra = " Ask a shop if they also handle installation."
    elif metro_slug == "riverside-county" and slug == "ice-maker":
        extra = " Some shops also mention ice machines."
    short_place = "Phoenix" if metro_slug == "phoenix" else "Riverside County, CA"
    noun = "shops" if n != 1 else "shop"
    candidates = [
        f"Independent {app['name'].lower()} repair in {short_place}. {n} {noun} in this directory mention this appliance on a source we opened.{extra} Call directly — not a lead mill.",
        f"Independent {app['name'].lower()} repair in {short_place}. {n} {noun} mention this appliance on a source we opened.{extra} Call directly.",
        f"Independent {app['name'].lower()} repair in {short_place}. {n} {noun} mention this appliance.{extra} Call directly.",
        f"Independent {app['name'].lower()} repair in {short_place}. {n} {noun} mention this appliance. Call directly.",
    ]
    for desc in candidates:
        if len(desc) <= 155:
            return desc
    return fit_seo(candidates[-1], 155)


def profile_seo_title(listing: dict, metro: dict) -> str:
    name = listing["name"]
    label = metro_nav_label(metro)
    candidates = [
        f"{name} — {label} appliance repair",
        f"{name} — {label} repair",
        f"{name} — independent appliance repair",
        name,
    ]
    for t in candidates:
        if len(t) <= 60:
            return t
    # Very long legal names: keep a recognizable start plus a short suffix.
    suffix = f" — {label} repair"
    keep = 60 - len(suffix) - 1
    cut = name[:keep].rsplit(" ", 1)[0] if " " in name[:keep] else name[:keep]
    return fit_seo(cut + suffix, 60)


def profile_seo_desc(listing: dict, metro: dict) -> str:
    areas = listing.get("serviceAreas") or []
    label = metro_nav_label(metro)
    phone = listing.get("phoneDisplay") or ""
    brands = listing.get("brands") or []
    if len(areas) <= 3:
        area_txt = ", ".join(areas) if areas else label
    else:
        area_txt = ", ".join(areas[:3]) + f", and more in {label}"
    name = listing["name"]
    brand_bit = f" Brands named: {', '.join(brands[:4])}." if brands else ""
    candidates = [
        f"{name} — independent appliance repair serving {area_txt}. Call {phone}.{brand_bit}",
        f"{name} — independent appliance repair serving {area_txt}. Call {phone}.",
        f"{name} — independent {label} appliance repair. Call {phone}.",
        f"{name} — independent appliance repair in {label}. Call {phone}.",
    ]
    for desc in candidates:
        if len(desc) <= 155:
            return desc
    return fit_seo(candidates[-1], 155)


def badge_img_url(kind: str = "svg") -> str:
    origin = (site.get("canonicalOrigin") or "https://indieappliancerepair.com").rstrip("/")
    ext = "svg" if kind == "svg" else "png"
    return f"{origin}/assets/badges/find-us.{ext}"


def shop_badge_html(listing: dict) -> str:
    listing_abs = absolute_url(listing_url(listing))
    img = badge_img_url("png")
    name = listing["name"]
    return (
        f'<a href="{listing_abs}">'
        f'<img src="{img}" alt="Find {name} on Indie Appliance Repair" width="240" height="64">'
        f"</a>"
    )


def page_for_shops() -> None:
    page = "for-shops/index.html"
    svg_url = badge_img_url("svg")
    png_url = badge_img_url("png")
    generic = (
        f'<a href="YOUR-LISTING-URL">\n'
        f'  <img src="{png_url}" alt="Find us on Indie Appliance Repair" width="240" height="64">\n'
        f"</a>"
    )
    groups = []
    for metro in live_metros():
        shops = listings_for_metro(metro["slug"])
        if not shops:
            continue
        items = []
        for i, l in enumerate(shops):
            snippet_id = f"badge-{metro['slug']}-{l['slug']}"
            snippet = shop_badge_html(l)
            listing_abs = absolute_url(listing_url(l))
            items.append(f"""
        <div class="shop-snippet snippet-block">
          <h3>{e(l["name"])}</h3>
          <p class="meta">Links to <a href="{e(href(page, listing_url(l)))}">{e(listing_abs)}</a></p>
          <div class="badge-preview"><img src="{e(href(page, '/assets/badges/find-us.svg'))}" alt="Find us on Indie Appliance Repair" width="240" height="64"></div>
          <pre id="{e(snippet_id)}">{e(snippet)}</pre>
          <button type="button" class="btn btn-ghost" data-copy-target="{e(snippet_id)}" data-label="Copy HTML">Copy HTML</button>
        </div>""")
        groups.append(
            f'<section class="section" id="{e(metro["slug"])}-badges">'
            f"<h2>{e(metro_nav_label(metro))} listings</h2>"
            + "".join(items)
            + "</section>"
        )
    get_listed = href(page, "/get-listed/")
    body = f"""
    <header class="hero">
      <p class="kicker">For technicians and shop owners</p>
      <h1>Find-us badge for your website</h1>
      <p class="lede">If you already have a listing in this directory, you can add a small “Find us on Indie Appliance Repair” badge that links to your page here. It is free. We do not require it, and adding it does not change your listing or create a paid placement.</p>
    </header>
    <section class="section prose">
      <h2>How to use the badge</h2>
      <ol>
        <li>Find your shop in the list below, or start from the generic snippet and replace the link with your listing URL.</li>
        <li>Copy the HTML and paste it on your own website — for example in the footer or on an about page.</li>
        <li>The image should stay at about 240×64 pixels. You may use the PNG (safer in more website builders) or the SVG.</li>
        <li>The link must go to your listing page on this site, not to the homepage or another shop.</li>
      </ol>
      <p>PNG: <a href="{e(href(page, '/assets/badges/find-us.png'))}">{e(png_url)}</a>. SVG: <a href="{e(href(page, '/assets/badges/find-us.svg'))}">{e(svg_url)}</a>.</p>
      <h2>Generic snippet</h2>
      <p>Replace <code>YOUR-LISTING-URL</code> with the address of your listing page (it looks like <code>https://indieappliancerepair.com/phoenix/techs/frost-appliance/</code>).</p>
      <div class="snippet-block">
        <div class="badge-preview"><img src="{e(href(page, '/assets/badges/find-us.svg'))}" alt="Find us on Indie Appliance Repair" width="240" height="64"></div>
        <pre id="badge-generic">{e(generic)}</pre>
        <button type="button" class="btn btn-ghost" data-copy-target="badge-generic" data-label="Copy HTML">Copy HTML</button>
      </div>
      <p>Not listed yet? Use the <a href="{e(get_listed)}">get listed</a> page. We verify independent and locally owned shops before publishing.</p>
    </section>
    {''.join(groups)}
    """
    desc = fit_seo(
        "Copy-paste a free “Find us on Indie Appliance Repair” badge that links to your shop’s listing page. For independent shops already in the directory.",
        155,
    )
    crumbs = [("/", "Home"), ("/for-shops/", "For shops")]
    write_page(page, layout(page, "Find-Us Badge for Shops — Indie Appliance Repair", desc, body, "get-listed", crumbs))


def og_type_for(page_file: str) -> str:
    path = str(page_file).replace("\\", "/")
    if (
        path.startswith("guides/")
        or path.startswith("compare/")
        or path.startswith("best/")
        or path.endswith("service-call-fees/index.html")
    ):
        return "article"
    return "website"


def flag_label(flag: str) -> str:
    return {
        "owner-operated": "Owner-operated",
        "family-owned": "Family-owned",
        "locally-owned": "Locally owned",
        "independent-specialist": "Independent specialist",
    }.get(flag, flag.replace("-", " ").title())


def flags_html(listing: dict) -> str:
    if not listing.get("flags"):
        return ""
    pills = "".join(f'<span class="pill">{e(flag_label(f))}</span>' for f in listing["flags"])
    return f'<div class="flags">{pills}</div>'


def appliances_for(listing: dict) -> list[dict]:
    return [APPLIANCE_BY_SLUG[s] for s in listing.get("appliances", []) if s in APPLIANCE_BY_SLUG]


def live_metros() -> list[dict]:
    return [c for c in cities if c.get("status") == "live"]


def listings_for_metro(slug: str) -> list[dict]:
    return [l for l in LISTINGS if l.get("citySlug") == slug]


def listings_for_appliance(slug: str, metro_slug: str | None = None) -> list[dict]:
    rows = [l for l in LISTINGS if slug in l.get("appliances", [])]
    if metro_slug:
        rows = [l for l in rows if l.get("citySlug") == metro_slug]
    return rows


def listing_serves(listing: dict, names: list[str]) -> bool:
    names_l = {n.lower() for n in names}
    areas = [s.lower() for s in (listing.get("serviceAreas") or [])]
    addr = ((listing.get("address") or {}).get("city") or "").lower()
    if addr and addr in names_l:
        return True
    return any(a in names_l for a in areas)


def listings_for_subcity(metro_slug: str, subcity: dict) -> list[dict]:
    names = subcity.get("match") or [subcity["name"]]
    return [l for l in listings_for_metro(metro_slug) if listing_serves(l, names)]


def metro_nav_label(metro: dict) -> str:
    if metro["slug"] == "riverside-county":
        return "Riverside County"
    return metro["name"]


def registration_html(page_file: str, metro: dict) -> str:
    note = metro.get("registrationNote")
    if not note:
        if metro.get("slug") == "phoenix":
            return (
                f'<p class="note"><strong>Before you book:</strong> see the '
                f'<a href="{e(href(page_file, "/phoenix/service-call-fees/"))}">service-call fees Phoenix-area shops publish</a> '
                f'and what “waived with repair” means, and '
                f'<a href="{e(href(page_file, "/guides/check-arizona-roc-license/"))}">how to check an Arizona ROC license</a> '
                f'(needed for gas hookups and larger jobs).</p>'
            )
        return ""
    search = metro.get("registrationSearchUrl") or "https://search.dca.ca.gov/"
    guide = metro.get("registrationGuideUrl") or "https://www.bhgs.dca.ca.gov/consumers/ear.html"
    return (
        f'<p class="note"><strong>California registration.</strong> {e(note)} '
        f'<a href="{e(search)}" rel="noopener noreferrer">Search BHGS registrations</a>. '
        f'<a href="{e(guide)}" rel="noopener noreferrer">BHGS consumer guide</a>. '
        f'<a href="{e(href(page_file, "/guides/check-california-bhgs-registration/"))}">How to check a registration, step by step</a>. '
        f'<a href="{e(href(page_file, "/riverside-county/service-call-fees/"))}">Service-call fees local shops publish</a>. '
        f'<a href="{e(href(page_file, "/best/sub-zero/riverside-county/"))}">Shops that list Sub-Zero and Wolf</a>.</p>'
    )


def ld_json(obj: dict) -> str:
    payload = json.dumps(obj, ensure_ascii=False, indent=None)
    payload = payload.replace("<", "\\u003c")
    return f'<script type="application/ld+json">{payload}</script>'


def logo_html(page_file: str) -> str:
    src = href(page_file, "/assets/brand/logo-header-light.png")
    return f'<img class="logo-img" src="{e(src)}" alt="Indie Appliance Repair" width="714" height="180" decoding="async">'


def nav_html(page_file: str, current: str) -> str:
    items = [("/", "Home", "home")]
    for metro in live_metros():
        items.append((f"/{metro['slug']}/", metro_nav_label(metro), metro["slug"]))
    items.extend([
        ("/guides/repair-vs-replace/", "Guides", "guides"),
        ("/diy/", "DIY fixes", "diy"),
        ("/compare/independent-vs-chains/", "Compare", "compare"),
        ("/get-listed/", "Get listed", "get-listed"),
    ])
    links = []
    for path, label, key in items:
        cur = ' aria-current="page"' if current == key else ""
        cls = ' class="nav-cta"' if key == "get-listed" else ""
        links.append(f'<li><a href="{e(href(page_file, path))}"{cls}{cur}>{e(label)}</a></li>')
    return f'<ul>{"".join(links)}</ul>'


def absolute_url(path: str) -> str:
    """Absolute https canonical URL for a site path."""
    origin = (site.get("canonicalOrigin") or "https://indieappliancerepair.com").rstrip("/")
    path = (path or "/").strip() or "/"
    if not path.startswith("/"):
        path = "/" + path
    if path != "/" and not path.endswith("/") and not path.rsplit("/", 1)[-1].count("."):
        path += "/"
    return origin + path


def crumbs_html(page_file: str, crumbs: list[tuple[str, str]]) -> str:
    parts = []
    items = []
    for i, (path, label) in enumerate(crumbs):
        last = i == len(crumbs) - 1
        if last:
            parts.append(f"<li aria-current='page'>{e(label)}</li>")
        else:
            parts.append(f'<li><a href="{e(href(page_file, path))}">{e(label)}</a></li>')
        items.append({
            "@type": "ListItem",
            "position": i + 1,
            "name": label,
            "item": absolute_url(path),
        })
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": items,
    })
    return f'<nav class="crumbs" aria-label="Breadcrumb"><ol>{"".join(parts)}</ol></nav>\n{schema}'


def footer_html(page_file: str) -> str:
    metro_links = "".join(
        '<li><a href="' + e(href(page_file, f"/{m['slug']}/")) + '">' + e(metro_nav_label(m)) + " directory</a></li>"
        for m in live_metros()
    )
    return f"""<footer class="site-footer">
  <div class="wrap footer-grid">
    <div>
      <h2>Indie Appliance Repair</h2>
      <p>A small directory of independent and locally owned appliance technicians. We publish only facts we can source, and we never invent ratings, reviews, or prices.</p>
    </div>
    <div>
      <h2>Explore</h2>
      <ul>
        {metro_links}
        <li><a href="{e(href(page_file, "/guides/repair-vs-replace/"))}">Repair vs. replace</a></li>
        <li><a href="{e(href(page_file, "/diy/"))}">DIY appliance fixes</a></li>
        <li><a href="{e(href(page_file, "/guides/check-california-bhgs-registration/"))}">Check a CA BHGS registration</a></li>
        <li><a href="{e(href(page_file, "/guides/check-arizona-roc-license/"))}">Check an Arizona ROC license</a></li>
        <li><a href="{e(href(page_file, "/phoenix/service-call-fees/"))}">Phoenix service-call fees</a></li>
        <li><a href="{e(href(page_file, "/riverside-county/service-call-fees/"))}">Riverside County service-call fees</a></li>
        <li><a href="{e(href(page_file, "/guides/spot-a-lead-mill-repair-site/"))}">Spot a lead-generation site</a></li>
        <li><a href="{e(href(page_file, "/guides/refrigerator-not-cooling-coachella-valley/"))}">Fridge not cooling? (Coachella Valley)</a></li>
        <li><a href="{e(href(page_file, "/riverside-county/hemet/refrigerator-repair/"))}">Refrigerator repair in Hemet</a></li>
        <li><a href="{e(href(page_file, "/riverside-county/temecula/refrigerator-repair/"))}">Refrigerator repair in Temecula</a></li>
        <li><a href="{e(href(page_file, "/riverside-county/corona/refrigerator-repair/"))}">Refrigerator repair in Corona</a></li>
        <li><a href="{e(href(page_file, "/riverside-county/riverside/refrigerator-repair/"))}">Refrigerator repair in Riverside</a></li>
        <li><a href="{e(href(page_file, "/riverside-county/murrieta/refrigerator-repair/"))}">Refrigerator repair in Murrieta</a></li>
        <li><a href="{e(href(page_file, "/riverside-county/menifee/refrigerator-repair/"))}">Refrigerator repair in Menifee</a></li>
        <li><a href="{e(href(page_file, "/riverside-county/riverside/washer-dryer-repair/"))}">Washer &amp; dryer repair in Riverside</a></li>
        <li><a href="{e(href(page_file, "/riverside-county/corona/washer-dryer-repair/"))}">Washer &amp; dryer repair in Corona</a></li>
        <li><a href="{e(href(page_file, "/riverside-county/temecula/washer-dryer-repair/"))}">Washer &amp; dryer repair in Temecula</a></li>
        <li><a href="{e(href(page_file, "/riverside-county/murrieta/washer-dryer-repair/"))}">Washer &amp; dryer repair in Murrieta</a></li>
        <li><a href="{e(href(page_file, "/riverside-county/menifee/washer-dryer-repair/"))}">Washer &amp; dryer repair in Menifee</a></li>
        <li><a href="{e(href(page_file, "/riverside-county/murrieta/oven-range-repair/"))}">Oven &amp; range repair in Murrieta</a></li>
        <li><a href="{e(href(page_file, "/riverside-county/temecula/oven-range-repair/"))}">Oven &amp; range repair in Temecula</a></li>
        <li><a href="{e(href(page_file, "/phoenix/mesa/refrigerator-repair/"))}">Refrigerator repair in Mesa, AZ</a></li>
        <li><a href="{e(href(page_file, "/phoenix/scottsdale/refrigerator-repair/"))}">Refrigerator repair in Scottsdale, AZ</a></li>
        <li><a href="{e(href(page_file, "/phoenix/scottsdale/washer-dryer-repair/"))}">Washer &amp; dryer repair in Scottsdale, AZ</a></li>
        <li><a href="{e(href(page_file, "/phoenix/mesa/washer-dryer-repair/"))}">Washer &amp; dryer repair in Mesa, AZ</a></li>
        <li><a href="{e(href(page_file, "/phoenix/chandler/refrigerator-repair/"))}">Refrigerator repair in Chandler, AZ</a></li>
        <li><a href="{e(href(page_file, "/phoenix/chandler/washer-dryer-repair/"))}">Washer &amp; dryer repair in Chandler, AZ</a></li>
        <li><a href="{e(href(page_file, "/phoenix/tempe/refrigerator-repair/"))}">Refrigerator repair in Tempe, AZ</a></li>
        <li><a href="{e(href(page_file, "/phoenix/gilbert/refrigerator-repair/"))}">Refrigerator repair in Gilbert, AZ</a></li>
        <li><a href="{e(href(page_file, "/phoenix/glendale/refrigerator-repair/"))}">Refrigerator repair in Glendale, AZ</a></li>
        <li><a href="{e(href(page_file, "/phoenix/peoria/refrigerator-repair/"))}">Refrigerator repair in Peoria, AZ</a></li>
        <li><a href="{e(href(page_file, "/compare/independent-vs-chains/"))}">Independent vs. chains</a></li>
        <li><a href="{e(href(page_file, "/best/sub-zero/"))}">Techs who list Sub-Zero (Phoenix)</a></li>
        <li><a href="{e(href(page_file, "/best/sub-zero/riverside-county/"))}">Sub-Zero &amp; Wolf (Riverside County)</a></li>
      </ul>
    </div>
    <div>
      <h2>This site</h2>
      <ul>
        <li><a href="{e(href(page_file, "/about/"))}">About &amp; method</a></li>
        <li><a href="{e(href(page_file, "/get-listed/"))}">Get listed / featured</a></li>
        <li><a href="{e(href(page_file, "/for-shops/"))}">Find-us badge for shops</a></li>
        <li><a href="{e(href(page_file, "/disclosure/"))}">Affiliate disclosure</a></li>
      </ul>
    </div>
  </div>
  <div class="wrap footer-legal">
    <p>{e(site["disclosureSummary"])}</p>
    <p>© {date.today().year} Indie Appliance Repair. Listings are provided for information only; always confirm details directly with the business. Not affiliated with Angi, Sears, Mr. Appliance, or any manufacturer unless a listing page says a shop made that claim itself.</p>
  </div>
</footer>"""



def page_url_path(page_file: str) -> str:
    """Canonical site path for a generated page file, e.g. phoenix/glendale/index.html -> /phoenix/glendale/."""
    if page_file == "index.html":
        return "/"
    if page_file.endswith("404.html"):
        return "/404.html"
    return "/" + str(Path(page_file).parent).replace("\\", "/") + "/"


def aff_is_live(program: dict) -> bool:
    """A program is active only when enabled is true and a tracking URL is set."""
    return bool(program.get("enabled") and str(program.get("trackingUrl") or "").strip())


def aff_allowed_on_page(program: dict, page_file: str) -> bool:
    """Honor optional allowedPaths (exact) and allowedPathPrefixes. Denied prefixes always win."""
    path = page_url_path(page_file)
    for prefix in program.get("deniedPathPrefixes") or []:
        if path.startswith(prefix):
            return False
    prefixes = program.get("allowedPathPrefixes") or []
    exact = program.get("allowedPaths") or []
    if not prefixes and not exact:
        return True
    if path in exact:
        return True
    return any(path.startswith(prefix) for prefix in prefixes)


def aff_href(page_file: str, program_id: str) -> tuple[str, bool]:
    """Return (href, is_live_on_this_page). Inactive or geo-blocked programs are not rendered."""
    program = AFF_PROGRAMS.get(program_id) or {}
    if aff_is_live(program) and aff_allowed_on_page(program, page_file):
        return str(program["trackingUrl"]).strip(), True
    return "", False


def aff_link(page_file: str, program_id: str, label: str | None = None) -> str:
    program = AFF_PROGRAMS.get(program_id)
    if not program:
        return ""
    url, live = aff_href(page_file, program_id)
    if not live or not url:
        return ""
    text_label = label or program.get("label") or program.get("name") or program_id
    return (
        f'<a class="aff-link" href="{e(url)}" data-aff="{e(program_id)}"'
        f' rel="sponsored nofollow noopener noreferrer" target="_blank">{e(text_label)}</a>'
    )


def aff_program_unit(page_file: str, program_id: str) -> str:
    """Labeled text-link + optional banner unit for one live, page-scoped program."""
    program = AFF_PROGRAMS.get(program_id)
    if not program:
        return ""
    url, live = aff_href(page_file, program_id)
    if not live or not url:
        return ""
    disclosure = href(page_file, "/disclosure/")
    name = program.get("name") or program_id
    anchor = program.get("anchor") or program.get("label") or name
    offer = program.get("offerCopy") or ""
    intro = (
        f"If you want a plan that may cover future home repairs, {name} offers a free quote form. "
        "A home warranty is a different product from hiring a local technician, and the company may dispatch its own network."
    )
    offer_html = f" {e(offer)}" if offer else ""
    pixel = str(program.get("impressionPixel") or "").strip()
    pixel_html = (
        f'<img src="{e(pixel)}" width="1" height="1" border="0" alt="">'
        if pixel else ""
    )
    link = (
        f'<a class="aff-link" href="{e(url)}" data-aff="{e(program_id)}"'
        f' rel="sponsored nofollow noopener noreferrer" target="_blank">{e(anchor)}</a>'
    )
    banner = program.get("banner") or {}
    banner_html = ""
    if banner.get("href") and banner.get("src"):
        width = int(banner.get("width") or 300)
        height = int(banner.get("height") or 250)
        alt = banner.get("alt") or name
        banner_html = (
            f'<p class="aff-banner"><a href="{e(banner["href"])}" target="_top" rel="sponsored nofollow">'
            f'<img src="{e(banner["src"])}" width="{width}" height="{height}" '
            f'alt="{e(alt)}" border="0" loading="lazy"></a></p>'
        )
    return (
        f'<aside class="aff-box" data-aff="{e(program_id)}" aria-label="Related offer">'
        f"<h2>{e(name)}</h2>"
        f"<p>{e(intro)}{offer_html}</p>"
        f'<p class="aff-cta">{link}{pixel_html}</p>'
        f"{banner_html}"
        "</aside>\n"
    )


def aff_box(page_file: str, placement_id: str, extra_intro: str | None = None) -> str:
    """Labeled affiliate slot. Renders only when at least one program in the placement is live on this page."""
    placement = AFF_PLACEMENTS.get(placement_id)
    if not placement:
        return ""
    links = []
    for pid in placement.get("programs") or []:
        program = AFF_PROGRAMS.get(pid)
        if not program or not aff_is_live(program) or not aff_allowed_on_page(program, page_file):
            continue
        link = aff_link(page_file, pid)
        if link:
            links.append(f"<li>{link}</li>")
    if not links:
        return ""
    intro = extra_intro or placement.get("intro") or ""
    disclosure = href(page_file, "/disclosure/")
    kicker = placement.get("kicker") or "Affiliate placement"
    title = e(placement.get("title") or "Related products")
    return (
        f'<aside class="aff-box" data-aff-placement="{e(placement_id)}" aria-label="Related offer">'
        f"<h2>{title}</h2>"
        f"<p>{e(intro)}</p>"
        f'<ul class="aff-actions">{"".join(links)}</ul>'
        "</aside>\n"
    )


def sponsorship_box(page_file: str, brand: str) -> str:
    """Direct-revenue slot for a labeled brand-specialist sponsorship. Not an affiliate unit."""
    listed = href(page_file, "/get-listed/")
    return (
        f'<aside class="sponsor-box" data-spot="brand-specialist" aria-label="Sponsorship placement">'
        f'<p class="aff-box-kicker">Sponsorship placement &middot; not sold yet</p>'
        f"<h2>Featured {e(brand)} specialist</h2>"
        f"<p>This reserved slot is for a clearly labeled, paid sponsorship by a shop that services {e(brand)} "
        "appliances. It will not be presented as a ranked &ldquo;best of,&rdquo; and it will not replace the unpaid "
        "list above. No sponsorships have been sold.</p>"
        f'<p class="aff-box-foot"><a href="{e(listed)}">Shops: ask about a featured or specialist listing</a></p>'
        "</aside>\n"
    )


def layout(
    page_file: str,
    title: str,
    description: str,
    body: str,
    current: str,
    crumbs: list[tuple[str, str]] | None = None,
    extra_head: str = "",
    extra_after: str = "",
) -> str:
    css = href(page_file, "/css/styles.css")
    js = href(page_file, "/js/main.js")
    home = href(page_file, "/")
    crumb_block = crumbs_html(page_file, crumbs) if crumbs else ""
    origin = (site.get("canonicalOrigin") or "").rstrip("/")
    path = "/" if page_file == "index.html" else "/" + str(Path(page_file).parent).replace("\\", "/") + "/"
    if page_file.endswith("404.html"):
        path = "/404.html"
    canonical = f'<link rel="canonical" href="{e(origin + path)}">' if origin else ""
    favicon = href(page_file, "/favicon.ico")
    favicon_32 = href(page_file, "/assets/brand/favicon-32.png")
    favicon_16 = href(page_file, "/assets/brand/favicon-16.png")
    apple_icon = href(page_file, "/assets/brand/apple-touch-icon.png")
    manifest = href(page_file, "/site.webmanifest")
    og_abs = f"{origin}/assets/brand/og-default.png" if origin else ""
    og_alt = "Indie Appliance Repair logo"
    card_desc = social_description(description, 200)
    social = (
        f'<meta property="og:type" content="{e(og_type_for(page_file))}">\n'
        f'  <meta property="og:title" content="{e(title)}">\n'
        f'  <meta property="og:description" content="{e(card_desc)}">\n'
        f'  <meta property="og:url" content="{e(origin + path)}">\n'
        f'  <meta property="og:site_name" content="Indie Appliance Repair">\n'
        f'  <meta property="og:image" content="{e(og_abs)}">\n'
        f'  <meta property="og:image:type" content="image/png">\n'
        f'  <meta property="og:image:width" content="1200">\n'
        f'  <meta property="og:image:height" content="630">\n'
        f'  <meta property="og:image:alt" content="{e(og_alt)}">\n'
        f'  <meta name="twitter:card" content="summary_large_image">\n'
        f'  <meta name="twitter:site" content="@indieapprep">\n'
        f'  <meta name="twitter:title" content="{e(title)}">\n'
        f'  <meta name="twitter:description" content="{e(card_desc)}">\n'
        f'  <meta name="twitter:image" content="{e(og_abs)}">\n'
        f'  <meta name="twitter:image:alt" content="{e(og_alt)}">'
        if origin and og_abs and "og:image" not in extra_head else ""
    )
    return f"""<!DOCTYPE html>
<html lang="en-US">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{e(title)}</title>
  <meta name="description" content="{e(description)}">
  <meta name="robots" content="index,follow">
  {canonical}
  <link rel="icon" href="{e(favicon)}" sizes="any">
  <link rel="icon" type="image/png" sizes="32x32" href="{e(favicon_32)}">
  <link rel="icon" type="image/png" sizes="16x16" href="{e(favicon_16)}">
  <link rel="apple-touch-icon" sizes="180x180" href="{e(apple_icon)}">
  <link rel="manifest" href="{e(manifest)}">
  <meta name="theme-color" content="#1C4536">
  {social}
  <link rel="stylesheet" href="{e(css)}">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,500;9..144,600;9..144,700&amp;family=Source+Sans+3:wght@400;550;650;700&amp;display=swap" rel="stylesheet">
  {extra_head}
</head>
<body>
  <a class="skip" href="#content">Skip to content</a>
  <header class="site-header">
    <div class="wrap">
      <div class="header-inner">
        <a class="logo" href="{e(home)}">{logo_html(page_file)}</a>
        <button class="nav-toggle" type="button" aria-expanded="false" aria-controls="site-nav">Menu</button>
      </div>
      <nav class="site-nav" id="site-nav" aria-label="Primary">{nav_html(page_file, current)}</nav>
    </div>
  </header>
  <main id="content">
    <div class="wrap">{crumb_block}{body}</div>
  </main>
  {footer_html(page_file)}
  {extra_after}
  <script src="{e(js)}" defer></script>
</body>
</html>
"""


def write_page(page_file: str, html: str) -> None:
    path = ROOT / page_file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")


def listing_url(listing: dict) -> str:
    metro = listing.get("citySlug") or "phoenix"
    return f"/{metro}/techs/{listing['slug']}/"


METRO_MEDIA = {
    "phoenix": ("/assets/media/phoenix-valley.webp", "Camelback Mountain and desert landscape in the Phoenix Valley, Arizona", False),
    "riverside-county": ("/assets/media/riverside-county.webp", "Temecula Valley and hills overlooking Riverside County, California", False),
}

APPLIANCE_MEDIA = {
    "refrigerator": ("/assets/media/refrigerator-unit.webp", "Stainless steel residential French-door refrigerator", True),
    "freezer": ("/assets/media/refrigerator-unit.webp", "Residential refrigerator and freezer unit", True),
    "ice-maker": ("/assets/media/refrigerator-unit.webp", "Residential refrigerator with built-in ice and water dispenser", True),
    "washer": ("/assets/media/laundry-washer-dryer.webp", "Residential clothes washer and dryer in a home laundry room", False),
    "dryer": ("/assets/media/laundry-washer-dryer.webp", "Residential clothes dryer and washing machine side by side", False),
    "oven-range": ("/assets/media/oven-range.webp", "Blue flame on a residential gas stove range burner", False),
    "dishwasher": ("/assets/media/dishwasher-kitchen.webp", "Homeowner loading a residential dishwasher in a bright kitchen", False),
    "microwave": ("/assets/media/kitchen-refrigerator.webp", "Built-in residential wall ovens and kitchen appliances", False),
}

DIY_MEDIA = {
    "dryer-not-heating": ("/assets/media/laundry-washer-dryer.webp", "Residential clothes dryer and washer in a laundry room", False),
    "dryer-drum-not-turning": ("/assets/media/laundry-washer-dryer.webp", "Open residential clothes dryer drum", False),
    "washer-not-draining": ("/assets/media/laundry-washer-dryer.webp", "Residential washer and dryer laundry setup", False),
    "dishwasher-not-draining": ("/assets/media/dishwasher-kitchen.webp", "Residential kitchen dishwasher", False),
    "refrigerator-not-cooling": ("/assets/media/refrigerator-unit.webp", "Residential stainless steel refrigerator", True),
    "ice-maker-not-working": ("/assets/media/refrigerator-unit.webp", "Residential refrigerator with door ice dispenser", True),
    "oven-bake-igniter-replacement": ("/assets/media/oven-range.webp", "Residential gas stove range burner flame", False),
    "electric-oven-not-heating": ("/assets/media/kitchen-refrigerator.webp", "Built-in residential kitchen wall ovens", False),
}


def media_figure_html(page_file: str, path: str, alt: str, eager: bool = False, contain: bool = False, cls: str = "dir-hero-media", caption: str = "") -> str:
    src_url = href(page_file, path)
    extra_cls = f" {cls}--contain" if contain else ""
    load_attr = 'fetchpriority="high"' if eager else 'loading="lazy"'
    cap = f"<figcaption>{e(caption)}</figcaption>" if caption else ""
    return f'<figure class="{cls}{extra_cls}"><img src="{e(src_url)}" alt="{e(alt)}" {load_attr} decoding="async">{cap}</figure>'


def extract_fee_badge(listing: dict) -> str:
    for fact in listing.get("facts") or []:
        m = re.search(r"\$\d{2,3}(?:\s*[–-]\s*\$?\d{2,3})?", fact)
        if m and any(w in fact.lower() for w in ("fee", "diagnostic", "service call", "trip", "visit", "estimate")):
            return m.group(0)
    return ""


def shop_toolbar_html(grid_id: str, count: int) -> str:
    if count < 3:
        return ""
    return f"""<div class="shop-toolbar" data-shop-toolbar="{e(grid_id)}">
      <div class="shop-toolbar-top">
        <input type="search" data-sf-search aria-label="Filter shops by name, city, or brand" placeholder="Search by shop name, city, or brand (e.g. Sub-Zero, Mesa, Murrieta)...">
        <select data-sf-sort aria-label="Sort shops">
          <option value="default">Sort: Directory order</option>
          <option value="az">Sort: A–Z</option>
          <option value="apps">Sort: Most appliances listed</option>
        </select>
      </div>
      <div class="shop-toolbar-bottom">
        <div class="chip-group" role="group" aria-label="Quick shop filters">
          <button type="button" class="filter-chip is-active" data-sf-chip="all" aria-pressed="true">All shops</button>
          <button type="button" class="filter-chip" data-sf-chip="owner" aria-pressed="false">Owner / Family-owned</button>
          <button type="button" class="filter-chip" data-sf-chip="fee" aria-pressed="false">Published fee</button>
          <button type="button" class="filter-chip" data-sf-chip="license" aria-pressed="false">License listed</button>
        </div>
        <span class="shop-count" data-sf-count>Showing {count} of {count} shops</span>
      </div>
    </div>"""


def listing_card(page_file: str, listing: dict) -> str:
    app_objs = appliances_for(listing)
    apps = ", ".join(a["name"] for a in app_objs) or "See profile"
    areas = ", ".join(listing.get("serviceAreas", [])[:6])
    if len(listing.get("serviceAreas", [])) > 6:
        areas += ", and more"
    more = href(page_file, listing_url(listing))
    call = tel_href(listing["phone"])
    brand_line = ""
    named_brands = listing.get("brands") or []
    if named_brands:
        extra_b = (" +" + str(len(named_brands) - 8) + " more") if len(named_brands) > 8 else ""
        brand_line = '\n  <p class="meta"><strong>Brands named:</strong> ' + e(", ".join(named_brands[:8]) + extra_b) + "</p>"
    fee = extract_fee_badge(listing)
    addr = listing.get("address") or {}
    base_city = f'{addr["city"]}, {addr["state"]}' if addr.get("city") and addr.get("state") else ""
    fact_chips = []
    if base_city:
        fact_chips.append(f'<span class="fact-chip">Based in {e(base_city)}</span>')
    if fee:
        fact_chips.append(f'<span class="fact-chip fact-chip--fee">Published visit fee: {e(fee)}</span>')
    if listing.get("license"):
        fact_chips.append('<span class="fact-chip">License listed</span>')
    chips_html = ('\n  <div class="listing-facts">' + "".join(fact_chips) + "</div>") if fact_chips else ""
    flags_str = " ".join(listing.get("flags") or [])
    search_blob = " ".join([
        listing.get("name") or "",
        base_city,
        " ".join(listing.get("serviceAreas") or []),
        " ".join(named_brands),
        apps,
    ])
    return f"""<article class="listing-card" data-name="{e(listing["name"])}" data-flags="{e(flags_str)}" data-has-fee="{"1" if fee else "0"}" data-has-license="{"1" if listing.get("license") else "0"}" data-apps-count="{len(app_objs)}" data-search="{e(search_blob)}">
  {flags_html(listing)}
  <h3><a href="{e(more)}">{e(listing["name"])}</a></h3>{chips_html}
  <p class="meta"><strong>Serves:</strong> {e(areas)}</p>
  <p class="meta"><strong>Appliances:</strong> {e(apps)}</p>{brand_line}
  <div class="listing-card-actions">
    <a class="phone" href="{e(call)}">Call {e(listing["phoneDisplay"])}</a>
    <a class="listing-profile-link" href="{e(more)}">Profile &amp; sources &rarr;</a>
  </div>
</article>"""

def address_line(listing: dict) -> str | None:
    a = listing.get("address") or {}
    if a.get("street") and a.get("city") and a.get("state"):
        zip_part = f" {a['zip']}" if a.get("zip") else ""
        return f"{a['street']}, {a['city']}, {a['state']}{zip_part}"
    if a.get("city") and a.get("state"):
        zip_part = f" {a['zip']}" if a.get("zip") else ""
        return f"{a['city']}, {a['state']}{zip_part}"
    return None


def local_business_schema(listing: dict) -> dict:
    a = listing.get("address") or {}
    addr = {
        "@type": "PostalAddress",
        "addressRegion": a.get("state") or (CITY_BY_SLUG.get(listing.get("citySlug") or "", {}) or {}).get("state") or "US",
        "addressCountry": "US",
    }
    if a.get("city"):
        addr["addressLocality"] = a["city"]
    if a.get("street"):
        addr["streetAddress"] = a["street"]
    if a.get("zip"):
        addr["postalCode"] = a["zip"]
    data = {
        "@context": "https://schema.org",
        "@type": "LocalBusiness",
        "name": listing["name"],
        "telephone": f"+1{listing['phone']}",
        **({"url": listing["website"]} if listing.get("website") else {}),
        "address": addr,
        "areaServed": listing.get("serviceAreas") or [CITY_BY_SLUG.get(listing.get("citySlug") or "", {}).get("metroName") or "United States"],
    }
    if listing.get("email"):
        data["email"] = listing["email"]
    return data


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------

PHOENIX_INTRO = {
    "refrigerator": "In the Phoenix metro, a refrigerator that stops cooling is an emergency. Valley summers put a heavy load on compressors, and food can be lost quickly once the box warms up. The shops below are ones whose own sites mention refrigerator or freezer repair. Call early, keep the doors closed, and ask about same-day availability — we do not track live schedules.",
    "washer": "Won't drain, spin, or fill, or water on the floor — a washer that stops can pile up laundry in a day. The shops below mention washer repair on a source we opened.",
    "dryer": "No heat, long dry times, or a drum that will not turn. Leave gas and electrical dryer repairs to a trained technician. The shops below mention dryer repair on a source we opened.",
    "dishwasher": "Leaks, standing water, and dishes that will not come clean are the usual reasons people look for dishwasher repair. This page lists Phoenix-metro shops that mention dishwashers on their own sites.",
    "oven-range": "Won't heat, a burner that will not light, or a cooktop fault on a gas or electric range. The shops below mention oven, range, stove, or cooktop repair on a source we opened.",
    "microwave": "No heat, a turntable that will not spin, or a built-in unit that has shut down. The shops below mention microwave repair on a source we opened.",
    "ice-maker": "Standalone ice machines and in-fridge ice makers are a frequent request in the Phoenix heat. This page lists shops that specifically mentioned ice maker or ice machine repair. Confirm residential vs. commercial coverage when you call.",
    "freezer": "Frost buildup, temperature swings, or a freezer that has stopped getting cold. The shops below mention freezer repair on a source we opened.",
}

RIVERSIDE_INTRO = {
    "refrigerator": "Inland Empire and Coachella Valley summers are hard on refrigerators. A box that stops cooling can lose food quickly, especially in Palm Springs, Indio, or a hot mid-county city like Hemet. The shops below are ones whose own sites mention refrigerator repair. Call early, keep the doors closed, and ask about same-day availability — we do not track live schedules.",
    "washer": "A washer that will not drain, spin, or fill can pile up laundry in a day. This page lists Riverside County shops that mention washer repair on a source we opened.",
    "dryer": "No heat, long dry times, or a drum that will not turn. Leave gas and electrical dryer repairs to a trained technician. Several county shops also mention dryer vent cleaning; confirm that service when you call. The shops below mention dryer repair on a source we opened.",
    "dishwasher": "Leaks, standing water, and dishes that will not come clean are the usual reasons people look for dishwasher repair. This page lists Riverside County shops that mention dishwashers on their own sites.",
    "oven-range": "Won't heat, a burner that will not light, or a cooktop fault on a gas or electric range. The Coachella Valley in particular has many built-in and professional-style ranges; confirm brand coverage when you call. The shops below mention oven, range, stove, or cooktop repair on a source we opened.",
    "microwave": "No heat, a turntable that will not spin, or a built-in unit that has shut down. The shops below mention microwave repair on a source we opened.",
    "ice-maker": "Standalone ice machines and in-fridge ice makers are a frequent request in Coachella Valley and Inland Empire heat. This page lists shops that specifically mentioned ice maker or ice machine repair. Confirm residential vs. commercial coverage when you call.",
    "freezer": "Frost buildup, temperature swings, or a freezer that has stopped getting cold — another high-urgency job in a desert or inland summer. The shops below mention freezer repair on a source we opened.",
}


def appliance_intro(metro: dict, app: dict) -> str:
    if metro["slug"] == "riverside-county":
        return RIVERSIDE_INTRO.get(app["slug"] or "", app.get("blurb") or "")
    if metro["slug"] == "phoenix":
        return PHOENIX_INTRO.get(app["slug"] or "", app.get("blurb") or "")
    return app.get("blurb") or ""


def page_home() -> None:
    page = "index.html"
    live = live_metros()
    total_shops = sum(len(listings_for_metro(m["slug"])) for m in live)

    metro_cta = []
    for m in live:
        n = len(listings_for_metro(m["slug"]))
        metro_cta.append(
            f'<a class="btn {"btn-primary" if not metro_cta else "btn-ghost"}" href="{e(href(page, f"/{m['slug']}/"))}">'
            f'Browse {e(metro_nav_label(m))} ({n})</a>'
        )

    area_opts = []
    for m in live:
        area_opts.append(f'<optgroup label="{e(metro_nav_label(m))}">')
        area_opts.append(f'<option value="{e(m['slug'])}">All {e(metro_nav_label(m))}</option>')
        for sub in m.get("cities") or []:
            area_opts.append(f'<option value="{e(m['slug'])}/{e(sub['slug'])}">{e(sub['name'])}</option>')
        area_opts.append("</optgroup>")
    app_opts = ['<option value="">All appliances</option>'] + [
        f'<option value="{e(a['pathSegment'])}">{e(a['name'])}</option>' for a in appliances
    ]

    metro_cards = []
    planned_names = []
    for c in cities:
        if c.get("status") == "live":
            n = len(listings_for_metro(c["slug"]))
            img_path, img_alt, _ = METRO_MEDIA.get(c["slug"], ("/assets/media/phoenix-valley.webp", c["name"], False))
            subs = c.get("cities") or []
            pills = "".join(
                f'<a class="city-pill" href="{e(href(page, f"/{c['slug']}/{sub['slug']}/"))}">{e(sub["name"])}</a>'
                for sub in subs
            )
            metro_cards.append(
                f"""<article class="metro-feature">
        <div class="metro-feature-media">
          <img src="{e(href(page, img_path))}" alt="{e(img_alt)}" loading="lazy" decoding="async">
          <div class="metro-feature-overlay">
            <p class="kicker">Live directory &middot; {n} shops</p>
            <h3><a href="{e(href(page, f'/{c["slug"]}/'))}">{e(c.get("metroName") or c["name"])}</a></h3>
          </div>
        </div>
        <div class="metro-feature-body">
          <p>{e(c.get("summary") or "")}</p>
          <div class="city-pills" aria-label="{e(metro_nav_label(c))} city directories">{pills}</div>
          <div class="metro-feature-foot">
            <a class="btn btn-primary" href="{e(href(page, f'/{c["slug"]}/'))}">Browse all {n} {e(metro_nav_label(c))} shops</a>
            <a href="{e(href(page, fees_path_for(c)))}">Service-call fees &rarr;</a>
          </div>
        </div>
      </article>"""
            )
        else:
            planned_names.append(c.get("metroName") or c["name"])

    planned_strip = ""
    if planned_names:
        planned_strip = (
            f'<div class="planned-strip"><strong>Planned expansion:</strong> '
            f'<span>{e(" · ".join(planned_names))}</span>'
            f'<span>&mdash; we go deep on one region at a time before opening the next.</span></div>'
        )

    bento_specs = [
        ("refrigerator", "Refrigerators & Freezers", "Not cooling, leaking, noisy, or struggling in 110 °F desert heat.", "/assets/media/refrigerator-unit.webp", "Stainless steel French-door refrigerator", True, True),
        ("washer", "Washers & Dryers", "Won't drain, spin, or heat, squealing drums, or gas dryer faults.", "/assets/media/laundry-washer-dryer.webp", "Residential washer and dryer", False, False),
        ("oven-range", "Ovens & Ranges", "Gas burners that won't light, bake igniters, or electric elements.", "/assets/media/oven-range.webp", "Blue gas range burner flame", False, False),
        ("dishwasher", "Dishwashers", "Standing water, door leaks, cloudy dishes, or failed drain pumps.", "/assets/media/dishwasher-kitchen.webp", "Loading a residential dishwasher in a bright kitchen", False, False),
        ("microwave", "Built-in & Microwaves", "Built-in wall units, over-the-range microwaves, and specialty kitchen gear.", "/assets/media/kitchen-refrigerator.webp", "Built-in residential kitchen wall ovens", False, False),
        ("ice-maker", "Ice Makers & Freezers", "Standalone ice machines, door dispensers, and hard-water buildup.", "/assets/media/technician-multimeter.webp", "Digital multimeter used for appliance diagnostics", False, True),
    ]
    bento_tiles = []
    for app_slug, title, blurb, img_p, img_a, contain, wide in bento_specs:
        app_obj = next((a for a in appliances if a["slug"] == app_slug), None)
        if not app_obj:
            continue
        links = []
        for m in live:
            n = len(listings_for_appliance(app_slug, m["slug"]))
            if n:
                links.append(
                    f'<a class="bento-link" href="{e(href(page, f"/{m['slug']}/{app_obj['pathSegment']}/"))}">'
                    f'{e(metro_nav_label(m))} ({n})</a>'
                )
        if app_slug == "washer":
            for m in live:
                nd = len(listings_for_appliance("dryer", m["slug"]))
                if nd:
                    links.append(
                        f'<a class="bento-link" href="{e(href(page, f"/{m['slug']}/dryer-repair/"))}">'
                        f'{e(metro_nav_label(m))} Dryers ({nd})</a>'
                    )
        elif app_slug == "refrigerator":
            for m in live:
                nf = len(listings_for_appliance("freezer", m["slug"]))
                if nf:
                    links.append(
                        f'<a class="bento-link" href="{e(href(page, f"/{m['slug']}/freezer-repair/"))}">'
                        f'{e(metro_nav_label(m))} Freezers ({nf})</a>'
                    )
        wide_cls = " bento-tile--wide" if wide else ""
        cont_cls = " bento-tile-media--contain" if contain else ""
        bento_tiles.append(
            f"""<article class="bento-tile{wide_cls}">
        <div class="bento-tile-media{cont_cls}">
          <img src="{e(href(page, img_p))}" alt="{e(img_a)}" loading="lazy" decoding="async">
        </div>
        <div class="bento-tile-body">
          <h3>{e(title)}</h3>
          <p>{e(blurb)}</p>
          <div class="bento-links">{"".join(links)}</div>
        </div>
      </article>"""
        )

    hero_video = href(page, "/assets/media/hero-southwest.mp4")
    hero_poster = href(page, "/assets/media/hero-southwest-poster.webp")

    body = f"""
    <header class="hero-split">
      <div class="hero-copy">
        <p class="kicker">Independent technician directory &middot; No lead mills</p>
        <h1>Find an independent technician. Skip the lead mill.</h1>
        <p class="lede">A source-verified directory of owner-operated and locally owned appliance repair shops in Phoenix, Arizona, and Riverside County, California. Call shops directly &mdash; we do not sell leads, invent star ratings, or guess prices.</p>
        <form class="quick-finder" data-quick-finder data-base="" aria-label="Quick directory finder">
          <p class="quick-finder-label">Jump straight to local shops</p>
          <div class="quick-finder-row">
            <select data-qf-area aria-label="Choose metro or city">{"".join(area_opts)}</select>
            <select data-qf-app aria-label="Choose appliance">{"".join(app_opts)}</select>
            <button class="btn btn-rust" type="submit">Find shops</button>
          </div>
        </form>
        <div class="hero-actions">
          {"".join(metro_cta)}
        </div>
      </div>
      <div class="hero-media-frame">
        <span class="hero-media-caption">Phoenix Valley &amp; Riverside County</span>
        <video data-ambient autoplay muted loop playsinline preload="metadata" poster="{e(hero_poster)}" aria-label="Southwest desert sunset time-lapse">
          <source src="{e(hero_video)}" type="video/mp4">
          <img src="{e(hero_poster)}" alt="Southwest desert landscape at sunset" fetchpriority="high">
        </video>
        <div class="hero-media-scrim"></div>
        <div class="hero-media-stats">
          <div class="hero-stat"><strong>{total_shops}</strong><span>Independent shops</span></div>
          <div class="hero-stat"><strong>0</strong><span>Lead-mill fees</span></div>
          <div class="hero-stat"><strong>100%</strong><span>Source-cited facts</span></div>
        </div>
      </div>
    </header>

    <section class="section">
      <div class="section-head">
        <h2>Explore by region</h2>
        <p class="lede">Two deep Southwest directories &mdash; pick a metro or jump directly to your city.</p>
      </div>
      <div class="metro-showcase">{"".join(metro_cards)}</div>
      {planned_strip}
    </section>

    <section class="section">
      <div class="section-head">
        <h2>Browse by appliance</h2>
        <p class="lede">Built only from shops that explicitly list that appliance on a source we opened.</p>
      </div>
      <div class="bento-cats">{"".join(bento_tiles)}</div>
    </section>

    <section class="trust-band" aria-label="Why independent shops instead of lead mills">
      <div class="trust-grid">
        <div>
          <p class="kicker">How this directory works</p>
          <h2>Facts from the shop's own site &mdash; never a call-center auction.</h2>
          <p class="lede">Big directories sell your phone number to whichever franchise bids highest. Here, click-to-call rings the local shop directly, and every profile cites the exact public URLs we checked.</p>
          <div class="trust-compare">
            <div class="trust-col">
              <h3>What you get here</h3>
              <ul>
                <li>Direct phone number published by the shop</li>
                <li>Published service-call fees &amp; hours when stated</li>
                <li>State license lookup guides (CA BHGS &amp; AZ ROC)</li>
                <li>Zero fabricated star ratings or review scores</li>
              </ul>
            </div>
            <div class="trust-col trust-col--warn">
              <h3>What we keep out</h3>
              <ul>
                <li>National call-center lead-generation sites</li>
                <li>Pay-to-play "3 companies will call you" forms</li>
                <li>Undisclosed franchise dispatchers</li>
                <li>Unverified pricing guesses or fake badges</li>
              </ul>
            </div>
          </div>
          <div class="hero-actions">
            <a class="btn btn-rust" href="{e(href(page, "/guides/spot-a-lead-mill-repair-site/"))}">Spot a lead-mill site</a>
            <a class="btn btn-ghost" href="{e(href(page, "/compare/independent-vs-chains/"))}">Independent vs. chains</a>
            <a class="btn btn-ghost" href="{e(href(page, "/about/"))}">Our verification method</a>
          </div>
        </div>
        <figure class="trust-media">
          <img src="{e(href(page, "/assets/media/repair-tools.webp"))}" alt="Organized appliance repair hand tools including wrenches, screwdrivers, and pliers" loading="lazy" decoding="async">
          <figcaption>Independent techs bring their own tools, diagnose the real fault, and stand behind their own name.</figcaption>
        </figure>
      </div>
    </section>

    <section class="section">
      <div class="section-head">
        <h2>Guides, DIY fixes &amp; local playbooks</h2>
        <p class="lede">Plain-English troubleshooting, state license checks, published fee comparisons, and city-level repair guides.</p>
      </div>
      <div class="guides-spotlight">
        <a class="spotlight-card" href="{e(href(page, "/diy/"))}">
          <img src="{e(href(page, "/assets/media/technician-multimeter.webp"))}" alt="Digital multimeter for testing appliance parts" loading="lazy" decoding="async">
          <div class="spotlight-body">
            <p class="kicker">DIY appliance fixes</p>
            <h3>8 step-by-step DIY guides &mdash; and where to stop</h3>
            <p>Dryer not heating, oven bake igniters, dishwashers not draining, and clear safety cutoffs for when to call a pro.</p>
          </div>
        </a>
        <a class="spotlight-card" href="{e(href(page, "/guides/repair-vs-replace/"))}">
          <img src="{e(href(page, "/assets/media/kitchen-refrigerator.webp"))}" alt="Residential built-in kitchen appliances" loading="lazy" decoding="async">
          <div class="spotlight-body">
            <p class="kicker">Decision guide</p>
            <h3>Repair vs. replace: run the real numbers</h3>
            <p>Get a real diagnosis first, then compare the quoted repair with the cost and expected lifespan of a replacement.</p>
          </div>
        </a>
        <a class="spotlight-card" href="{e(href(page, "/for-shops/"))}">
          <img src="{e(href(page, "/assets/media/oven-range.webp"))}" alt="Gas stove burner flame" loading="lazy" decoding="async">
          <div class="spotlight-body">
            <p class="kicker">For independent shops</p>
            <h3>Free listing &amp; "Find us" shop badge</h3>
            <p>Owner-operated in Phoenix or Riverside County? Request a free listing or grab a badge linking to your verified profile.</p>
          </div>
        </a>
      </div>
      <div class="guides-index">
        <div>
          <h3>Licenses, fees &amp; specialty guides</h3>
          <ul>
            <li><a href="{e(href(page, "/guides/check-california-bhgs-registration/"))}">Check a California BHGS registration</a></li>
            <li><a href="{e(href(page, "/guides/check-arizona-roc-license/"))}">Check an Arizona ROC license</a></li>
            <li><a href="{e(href(page, "/riverside-county/service-call-fees/"))}">Riverside County service-call fees</a></li>
            <li><a href="{e(href(page, "/phoenix/service-call-fees/"))}">Phoenix service-call fees</a></li>
            <li><a href="{e(href(page, "/guides/spot-a-lead-mill-repair-site/"))}">Spot a lead-generation repair site</a></li>
            <li><a href="{e(href(page, "/guides/refrigerator-not-cooling-coachella-valley/"))}">Fridge not cooling in the Coachella Valley</a></li>
            <li><a href="{e(href(page, "/best/sub-zero/"))}">Techs who list Sub-Zero (Phoenix)</a></li>
            <li><a href="{e(href(page, "/best/sub-zero/riverside-county/"))}">Sub-Zero &amp; Wolf in Riverside County</a></li>
          </ul>
        </div>
        <div>
          <h3>Phoenix Valley city + appliance guides</h3>
          <ul>
            <li><a href="{e(href(page, "/phoenix/mesa/refrigerator-repair/"))}">Refrigerator repair in Mesa, AZ</a></li>
            <li><a href="{e(href(page, "/phoenix/scottsdale/refrigerator-repair/"))}">Refrigerator repair in Scottsdale, AZ</a></li>
            <li><a href="{e(href(page, "/phoenix/scottsdale/washer-dryer-repair/"))}">Washer &amp; dryer repair in Scottsdale, AZ</a></li>
            <li><a href="{e(href(page, "/phoenix/mesa/washer-dryer-repair/"))}">Washer &amp; dryer repair in Mesa, AZ</a></li>
            <li><a href="{e(href(page, "/phoenix/chandler/refrigerator-repair/"))}">Refrigerator repair in Chandler, AZ</a></li>
            <li><a href="{e(href(page, "/phoenix/chandler/washer-dryer-repair/"))}">Washer &amp; dryer repair in Chandler, AZ</a></li>
            <li><a href="{e(href(page, "/phoenix/tempe/refrigerator-repair/"))}">Refrigerator repair in Tempe, AZ</a></li>
            <li><a href="{e(href(page, "/phoenix/gilbert/refrigerator-repair/"))}">Refrigerator repair in Gilbert, AZ</a></li>
            <li><a href="{e(href(page, "/phoenix/glendale/refrigerator-repair/"))}">Refrigerator repair in Glendale, AZ</a></li>
            <li><a href="{e(href(page, "/phoenix/peoria/refrigerator-repair/"))}">Refrigerator repair in Peoria, AZ</a></li>
          </ul>
        </div>
        <div>
          <h3>Riverside County city + appliance guides</h3>
          <ul>
            <li><a href="{e(href(page, "/riverside-county/hemet/refrigerator-repair/"))}">Refrigerator repair in Hemet</a></li>
            <li><a href="{e(href(page, "/riverside-county/temecula/refrigerator-repair/"))}">Refrigerator repair in Temecula</a></li>
            <li><a href="{e(href(page, "/riverside-county/corona/refrigerator-repair/"))}">Refrigerator repair in Corona</a></li>
            <li><a href="{e(href(page, "/riverside-county/riverside/refrigerator-repair/"))}">Refrigerator repair in Riverside</a></li>
            <li><a href="{e(href(page, "/riverside-county/murrieta/refrigerator-repair/"))}">Refrigerator repair in Murrieta</a></li>
            <li><a href="{e(href(page, "/riverside-county/menifee/refrigerator-repair/"))}">Refrigerator repair in Menifee</a></li>
            <li><a href="{e(href(page, "/riverside-county/riverside/washer-dryer-repair/"))}">Washer &amp; dryer repair in Riverside</a></li>
            <li><a href="{e(href(page, "/riverside-county/corona/washer-dryer-repair/"))}">Washer &amp; dryer repair in Corona</a></li>
            <li><a href="{e(href(page, "/riverside-county/temecula/washer-dryer-repair/"))}">Washer &amp; dryer repair in Temecula</a></li>
            <li><a href="{e(href(page, "/riverside-county/murrieta/washer-dryer-repair/"))}">Washer &amp; dryer repair in Murrieta</a></li>
            <li><a href="{e(href(page, "/riverside-county/menifee/washer-dryer-repair/"))}">Washer &amp; dryer repair in Menifee</a></li>
            <li><a href="{e(href(page, "/riverside-county/murrieta/oven-range-repair/"))}">Oven &amp; range repair in Murrieta</a></li>
            <li><a href="{e(href(page, "/riverside-county/temecula/oven-range-repair/"))}">Oven &amp; range repair in Temecula</a></li>
          </ul>
        </div>
      </div>
    </section>
    """
    desc = fit_seo(
        "Find independent appliance repair techs in Phoenix, Arizona, and Riverside County, California. "
        "Call shops directly — not a lead mill.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": site["name"],
        "description": site["description"],
        "about": "Independent appliance repair technician directory",
        "url": ((site.get("canonicalOrigin") or "").rstrip("/") + "/") or None,
        "publisher": {
            "@type": "Organization",
            "name": site["name"],
            "url": (site.get("canonicalOrigin") or "").rstrip("/") + "/",
            "logo": {
                "@type": "ImageObject",
                "url": (site.get("canonicalOrigin") or "").rstrip("/") + "/assets/brand/icon-512.png",
                "width": 512,
                "height": 512,
            },
        },
    })
    item_elements = []
    pos = 1
    for m in live:
        for app in appliances:
            if listings_for_appliance(app["slug"], m["slug"]):
                item_elements.append({
                    "@type": "ListItem",
                    "position": pos,
                    "name": f"{app['name']} repair in {metro_nav_label(m)}",
                    "url": f"/{m['slug']}/{app['pathSegment']}/",
                })
                pos += 1
    itemlist = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Appliance repair categories",
        "itemListElement": item_elements,
    })
    if schema and '"url": null' in schema:
        schema = schema.replace(', "url": null', "")
    write_page(page, layout(page, fit_seo("Independent Appliance Repair in Phoenix & Riverside County", 60), desc, body, "home", extra_head=schema + itemlist))


SPONSOR_BANNER_METROS = {"riverside-county"}


def sponsor_banner_html(page_file: str, metro_slug: str) -> str:
    """Sponsored B & B Gas & Electric Appliance Repair banner. Riverside County pages only (728x90 desktop, 300x250 mobile)."""
    if metro_slug not in SPONSOR_BANNER_METROS:
        return ""
    url = "https://www.bandbgasappliance.com/"
    tel = "tel:+19516524399"
    rel = "sponsored noopener"
    disclosure = href(page_file, "/disclosure/")
    return f"""
    <aside class="sponsor-slot" aria-label="Sponsored: B &amp; B Gas &amp; Electric Appliance Repair">
      <div class="sponsor-ad sponsor-ad--728x90" data-sponsor="bandb">
        <span class="ad-label">Sponsored</span>
        <a class="ad-main" href="{url}" rel="{rel}" target="_blank">
          <span class="ad-name">B &amp; B Gas &amp; Electric Appliance Repair</span>
          <span class="ad-tag">Serving Hemet since 1966</span>
          <span class="ad-sub">Hemet &amp; San Jacinto · Same-day estimates · 90-day labor warranty</span>
        </a>
        <a class="ad-phone" href="{tel}" rel="{rel}">(951) 652-4399</a>
      </div>
      <div class="sponsor-ad sponsor-ad--300x250" data-sponsor="bandb">
        <span class="ad-label">Sponsored</span>
        <a class="ad-main" href="{url}" rel="{rel}" target="_blank">
          <span class="ad-name">B &amp; B Gas &amp; Electric Appliance Repair</span>
          <span class="ad-tag">Serving Hemet since 1966</span>
          <span class="ad-sub">Hemet &amp; San Jacinto. Same-day estimates, 90-day labor warranty.</span>
        </a>
        <div class="ad-actions">
          <a class="ad-phone" href="{tel}" rel="{rel}">Call (951) 652-4399</a>
          <a class="ad-cta" href="{url}" rel="{rel}" target="_blank">Visit bandbgasappliance.com</a>
        </div>
      </div>
      <p class="sponsor-note">Sponsored placement. <a href="{e(disclosure)}">Advertising disclosure</a></p>
    </aside>"""


def page_metro(metro: dict) -> None:
    page = f"{metro['slug']}/index.html"
    shops = listings_for_metro(metro["slug"])
    label = metro_nav_label(metro)
    place = metro.get("metroName") or f"{metro['name']}, {metro.get('stateName') or metro.get('state', '')}"

    app_links = []
    for app in appliances:
        n = len(listings_for_appliance(app["slug"], metro["slug"]))
        if n:
            app_links.append(
                f'<a href="{e(href(page, f"/{metro["slug"]}/{app["pathSegment"]}/"))}">{e(app["name"])} ({n})</a>'
            )
    app_nav = (", ".join(app_links) + ".") if app_links else "Category pages appear when at least one shop mentions that appliance."

    city_cards = []
    for sub in metro.get("cities") or []:
        n = len(listings_for_subcity(metro["slug"], sub))
        city_cards.append(
            f"""<a class="city-card" href="{e(href(page, f'/{metro["slug"]}/{sub["slug"]}/'))}">
          <h3>{e(sub["name"])}</h3>
          <p>{e((sub.get("blurb") or "")[:180])}{"…" if len(sub.get("blurb") or "") > 180 else ""}</p>
          <p class="meta">{n} listing{"s" if n != 1 else ""} naming this area</p>
        </a>"""
        )
    cities_section = ""
    if city_cards:
        cities_section = f"""
    <section class="section">
      <h2>Cities and areas</h2>
      <p>These pages list only shops that published that city (or a named nearby community) on a source we opened.</p>
      <div class="grid grid-2">{"".join(city_cards)}</div>
    </section>"""

    lede_extra = metro.get("summary") or ""
    if metro["slug"] == "phoenix":
        heading = "Independent appliance repair in Phoenix, Arizona"
        lede = (
            f"A directory of {len(shops)} independent or locally based shops serving Phoenix and the Valley of the Sun. "
            "We gathered these from the businesses' own websites. Always call to confirm that they still serve your ZIP, and that the phone number is current."
        )
        why = (
            "Phoenix is our first metro because it is a large, year-round repair market — desert heat puts extra load on refrigerators, "
            "ice makers, and laundry equipment — and because we could document a deep bench of owner-operated and locally owned shops. "
            "City pages are rolling out one at a time: Mesa, Chandler, Scottsdale, Gilbert, Tempe, Glendale, and Peoria are live; Surprise and others are next. Riverside County, California, is live as a second market."
        )
        faq_coverage = "Many Valley shops cover several cities. Each profile lists only the service areas named on a source we opened. If your city is not listed, still call — coverage can be broader than the website copy, or it may have changed."
        faq_only = "No. This is a researched starting set, not a complete census. If you run or know an independent shop that should be here, use the Get listed page."
        schema_name = "Independent appliance repair in Phoenix, AZ"
    else:
        heading = "Independent appliance repair in Riverside County, California"
        lede = (
            f"A directory of {len(shops)} independent or locally based shops serving Riverside County — from Corona and the city of Riverside "
            "through Temecula, Hemet, and the Coachella Valley. We gathered these from the businesses' own websites or other public pages we recorded. "
            "Always call to confirm that they still serve your ZIP, and that the phone number is current."
        )
        why = lede_extra or (
            "Riverside County is our second market: a large Inland Empire and desert-valley area where summer heat stresses refrigerators and ice makers, "
            "with a documented mix of owner-operated and long-running family shops."
        )
        faq_coverage = (
            "Many shops cover several cities, and some west-county businesses also drive into San Bernardino or Orange County. "
            "Each profile lists only the service areas named on a source we opened. If your city is not listed, still call — coverage can be broader than the website copy, or it may have changed."
        )
        faq_only = (
            "No. This is a researched starting set, not a complete census of every independent in the county. "
            "Some cities, especially San Jacinto, still have few shops that published that city by name. "
            "If you run or know an independent shop that should be here, use the Get listed page."
        )
        schema_name = "Independent appliance repair in Riverside County, CA"

    cards = "".join(listing_card(page, l) for l in shops)
    costs_html = typical_repair_costs_html(page, label, metro)
    brands_html = brands_serviced_html(page, shops, label)
    faq_items = metro_faq_items(metro, shops, faq_coverage, faq_only)
    faq_html, faq = faq_block(f"{label} appliance repair questions", faq_items)
    m_img, m_alt, m_contain = METRO_MEDIA.get(metro["slug"], ("/assets/media/phoenix-valley.webp", label, False))
    body = f"""
    <header class="dir-hero">
      <div>
        <p class="kicker">{e(place)}</p>
        <h1>{e(heading)}</h1>
        <p class="lede">{e(lede)}</p>
        <div class="dir-hero-meta">
          <span class="pill">{len(shops)} independent shops</span>
          <span class="pill pill-rust">Direct phone numbers</span>
        </div>
      </div>
      {media_figure_html(page, m_img, m_alt, eager=True, contain=m_contain)}
    </header>
    {sponsor_banner_html(page, metro["slug"])}{registration_html(page, metro)}
    <p class="note">{e(why)}</p>
    <p>Browse by appliance: {app_nav}</p>
    {diy_link_html(page)}
    {cities_section}
    {costs_html}
    {brands_html}
    <section class="section">
      <h2>{len(shops)} shops in this directory</h2>
      {shop_toolbar_html("metro-shops", len(shops))}
      <div class="grid grid-2" id="metro-shops">{cards}</div>
      <p class="shop-empty" id="metro-shops-empty" hidden>No shops match that filter. Clear the search or select "All shops."</p>
    </section>
    {aff_program_unit(page, "choicehomewarranty")}
    {faq_html}
    """
    desc = metro_seo_desc(metro, len(shops))
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": schema_name,
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": listing_url(l)}
            for i, l in enumerate(shops)
        ],
    })
    crumbs = [("/", "Home"), (f"/{metro['slug']}/", label)]
    write_page(page, layout(
        page,
        metro_seo_title(metro, len(shops)),
        desc,
        body,
        metro["slug"],
        crumbs,
        extra_head=schema + faq,
    ))


DIY_APPLIANCE_GUIDE = {
    "dryer": ("/diy/dryer-not-heating/", "dryer not heating"),
    "dishwasher": ("/diy/dishwasher-not-draining/", "dishwasher not draining"),
    "washer": ("/diy/washer-not-draining/", "washer not draining"),
    "ice-maker": ("/diy/ice-maker-not-working/", "ice maker not making ice"),
    "refrigerator": ("/diy/refrigerator-not-cooling/", "refrigerator not cooling"),
}


DIY_APPLIANCE_EXTRA = {
    "dryer": [("/diy/dryer-drum-not-turning/", "dryer drum not turning or squealing")],
    "oven-range": [("/diy/oven-bake-igniter-replacement/", "gas oven bake igniter replacement"),
                   ("/diy/electric-oven-not-heating/", "electric oven not heating")],
}


def diy_link_html(page_file: str, app_slug: str = "") -> str:
    guides = []
    g = DIY_APPLIANCE_GUIDE.get(app_slug)
    if g:
        guides.append(g)
    guides += DIY_APPLIANCE_EXTRA.get(app_slug, [])
    extra = ""
    if guides:
        links = [f'<a href="{e(href(page_file, gp))}">{e(gl)}</a>' for gp, gl in guides]
        if len(links) == 1:
            joined = links[0]
        else:
            joined = ", ".join(links[:-1]) + " or " + links[-1]
        extra = f' Start with our guide to {joined}.'
    return (f'<p class="note">Need a DIY fix? Our <a href="{e(href(page_file, "/diy/"))}">DIY repair guides</a> '
            f'walk through simple repairs and say when to stop and call a technician.{extra}</p>')


FRIDGE_CV_PATH = "/guides/refrigerator-not-cooling-coachella-valley/"
# (metro slug, subcity or appliance slug) -> guides to surface near the top of that page.
RELATED_GUIDES = {
    ("riverside-county", key): [(FRIDGE_CV_PATH, "Refrigerator not cooling in the Coachella Valley? What to do first")]
    for key in ("coachella-valley", "palm-springs", "palm-desert", "indio", "cathedral-city", "refrigerator")
}
for _key in ("hemet", "san-jacinto", "refrigerator"):
    RELATED_GUIDES.setdefault(("riverside-county", _key), []).insert(
        0, ("/riverside-county/hemet/refrigerator-repair/", "Refrigerator repair in Hemet: first steps, garage-fridge tips, local shops"))
for _key in ("temecula", "murrieta", "refrigerator", "ice-maker"):
    RELATED_GUIDES.setdefault(("riverside-county", _key), []).insert(
        0, ("/riverside-county/temecula/refrigerator-repair/", "Refrigerator repair in Temecula: food safety, hard-water ice tips, local shops"))
for _key in ("corona", "refrigerator"):
    RELATED_GUIDES.setdefault(("riverside-county", _key), []).insert(
        0, ("/riverside-county/corona/refrigerator-repair/", "Refrigerator repair in Corona: Corona Utilities vs. SCE outages, hard-water ice tips, local shops"))
for _key in ("riverside", "refrigerator"):
    RELATED_GUIDES.setdefault(("riverside-county", _key), []).insert(
        0, ("/riverside-county/riverside/refrigerator-repair/", "Refrigerator repair in Riverside: RPU outage line, hard-water ice tips, local shops"))
for _key in ("murrieta", "refrigerator"):
    RELATED_GUIDES.setdefault(("riverside-county", _key), []).insert(
        0, ("/riverside-county/murrieta/refrigerator-repair/", "Refrigerator repair in Murrieta: SCE outage check, which water district serves you, local shops"))
for _key in ("menifee", "refrigerator"):
    RELATED_GUIDES.setdefault(("riverside-county", _key), []).insert(
        0, ("/riverside-county/menifee/refrigerator-repair/", "Refrigerator repair in Menifee: SCE outage check, EMWD water hardness and filter tips, local shops"))
for _key in ("riverside", "washer", "dryer"):
    RELATED_GUIDES.setdefault(("riverside-county", _key), []).insert(
        0, ("/riverside-county/riverside/washer-dryer-repair/", "Washer and dryer repair in Riverside: gas and dryer-vent safety, RPU outage line, hose checks, local shops"))
for _key in ("corona", "washer", "dryer"):
    RELATED_GUIDES.setdefault(("riverside-county", _key), []).insert(
        0, ("/riverside-county/corona/washer-dryer-repair/", "Washer and dryer repair in Corona: dryer-vent safety, Corona Utilities vs. SCE outages, rebates, local shops"))
for _key in ("temecula", "murrieta", "washer", "dryer"):
    RELATED_GUIDES.setdefault(("riverside-county", _key), []).insert(
        0, ("/riverside-county/temecula/washer-dryer-repair/", "Washer and dryer repair in Temecula: gas and dryer-vent safety, SCE outage check, rebates, local shops"))
for _key in ("murrieta", "menifee", "washer", "dryer"):
    RELATED_GUIDES.setdefault(("riverside-county", _key), []).insert(
        0, ("/riverside-county/murrieta/washer-dryer-repair/", "Washer and dryer repair in Murrieta: gas and dryer-vent safety, SCE outage check, water-district rebates, local shops"))
for _key in ("menifee", "murrieta", "washer", "dryer"):
    RELATED_GUIDES.setdefault(("riverside-county", _key), []).insert(
        0, ("/riverside-county/menifee/washer-dryer-repair/", "Washer and dryer repair in Menifee: gas and dryer-vent safety, SCE outage check, EMWD water &amp; rebates, local shops"))
for _key in ("murrieta", "temecula", "menifee", "oven-range"):
    RELATED_GUIDES.setdefault(("riverside-county", _key), []).insert(
        0, ("/riverside-county/murrieta/oven-range-repair/", "Oven and range repair in Murrieta: gas-leak safety, SCE outage and 240V breaker checks, local shops"))
for _key in ("temecula", "murrieta", "oven-range"):
    RELATED_GUIDES.setdefault(("riverside-county", _key), []).insert(
        0, ("/riverside-county/temecula/oven-range-repair/", "Oven and range repair in Temecula: gas-leak safety, SCE outage and 240V breaker checks, local shops with published fees"))
for _key in ("mesa", "refrigerator", "ice-maker"):
    RELATED_GUIDES.setdefault(("phoenix", _key), []).insert(
        0, ("/phoenix/mesa/refrigerator-repair/", "Refrigerator repair in Mesa, AZ: food safety, outage check, hard-water ice tips, local shops"))
for _key in ("scottsdale", "washer", "dryer"):
    RELATED_GUIDES.setdefault(("phoenix", _key), []).insert(
        0, ("/phoenix/scottsdale/washer-dryer-repair/", "Washer and dryer repair in Scottsdale, AZ: gas and dryer-vent safety, SRP/APS outage check, hard water, local shops"))
for _key in ("mesa", "washer", "dryer"):
    RELATED_GUIDES.setdefault(("phoenix", _key), []).insert(
        0, ("/phoenix/mesa/washer-dryer-repair/", "Washer and dryer repair in Mesa, AZ: gas and dryer-vent safety, Mesa/SRP outage check, hard water, local shops"))
for _key in ("chandler", "washer", "dryer"):
    RELATED_GUIDES.setdefault(("phoenix", _key), []).insert(
        0, ("/phoenix/chandler/washer-dryer-repair/", "Washer and dryer repair in Chandler, AZ: gas and dryer-vent safety, SRP/APS outage check, hard water, local shops"))
for _key in ("scottsdale", "refrigerator", "ice-maker"):
    RELATED_GUIDES.setdefault(("phoenix", _key), []).insert(
        0, ("/phoenix/scottsdale/refrigerator-repair/", "Refrigerator repair in Scottsdale, AZ: SRP/APS outage check, hard-water ice tips, built-in brands, local shops"))
for _key in ("chandler", "refrigerator", "ice-maker"):
    RELATED_GUIDES.setdefault(("phoenix", _key), []).insert(
        0, ("/phoenix/chandler/refrigerator-repair/", "Refrigerator repair in Chandler, AZ: SRP/APS outage check, hard-water ice tips, built-in refrigerator questions, local shops"))
for _key in ("tempe", "refrigerator", "ice-maker"):
    RELATED_GUIDES.setdefault(("phoenix", _key), []).insert(
        0, ("/phoenix/tempe/refrigerator-repair/", "Refrigerator repair in Tempe, AZ: SRP/APS outage check, renter tips, hard-water ice tips, local shops"))
for _key in ("gilbert", "refrigerator", "ice-maker"):
    RELATED_GUIDES.setdefault(("phoenix", _key), []).insert(
        0, ("/phoenix/gilbert/refrigerator-repair/", "Refrigerator repair in Gilbert, AZ: SRP/APS outage check, hard-water ice tips, garage-fridge and sealed-system questions, local shops"))
for _key in ("glendale", "peoria", "refrigerator", "ice-maker"):
    RELATED_GUIDES.setdefault(("phoenix", _key), []).insert(
        0, ("/phoenix/glendale/refrigerator-repair/", "Refrigerator repair in Glendale, AZ: APS/SRP outage numbers, hard-water ice tips, garage-fridge and sealed-system questions, local shops"))
for _key in ("peoria", "glendale", "refrigerator", "ice-maker"):
    RELATED_GUIDES.setdefault(("phoenix", _key), []).insert(
        0, ("/phoenix/peoria/refrigerator-repair/", "Refrigerator repair in Peoria, AZ: APS/SRP outage numbers, Peoria water hardness and ice checks, garage-fridge and sealed-system questions, local shops"))


def related_guides_html(page_file: str, metro_slug: str, key: str) -> str:
    guides = RELATED_GUIDES.get((metro_slug, key)) or []
    if not guides:
        return ""
    links = " · ".join(f'<a href="{e(href(page_file, path))}">{e(label)}</a>' for path, label in guides)
    word = "Related guides" if len(guides) > 1 else "Related guide"
    return f'<p class="note">{word}: {links}</p>'


def page_subcity(metro: dict, subcity: dict) -> None:
    page = f"{metro['slug']}/{subcity['slug']}/index.html"
    names = subcity.get("match") or [subcity["name"]]
    names_l = {n.lower() for n in names}
    shops_all = listings_for_subcity(metro["slug"], subcity)
    label = metro_nav_label(metro)
    name = subcity["name"]
    state = metro.get("state") or ""
    state_name = metro.get("stateName") or state
    is_region = bool(subcity.get("isRegion"))
    kind = "area" if is_region else "city"

    def based_here(l: dict) -> bool:
        return ((l.get("address") or {}).get("city") or "").lower() in names_l

    based = [l for l in shops_all if based_here(l)]
    others = [l for l in shops_all if not based_here(l)]
    # Split into "based here" and "also lists" only when a page has some of each
    # and opts in (Riverside County pages keep their original single list).
    split = bool(subcity.get("splitBased")) and based and others
    shops = based + others if split else shops_all

    thin = ""
    if len(shops) <= 2:
        thin = (
            f'<p class="note"><strong>Thin on published names.</strong> Only {len(shops)} shop'
            f'{"s" if len(shops) != 1 else ""} in this directory published {e(name)} on a source we opened. '
            f"A nearby city page, or the <a href=\"{e(href(page, f'/{metro['slug']}/'))}\">{e(label)} directory</a>, "
            "may have shops that will still drive to you — call and ask.</p>"
        )
    app_links = []
    for app in appliances:
        n = len([l for l in shops if app["slug"] in l.get("appliances", [])])
        if n:
            app_links.append(
                f'<a href="{e(href(page, f"/{metro["slug"]}/{app["pathSegment"]}/"))}">{e(app["name"])} ({n})</a>'
            )
    scope_word = "county" if metro.get("hubKind") == "county" else "metro"
    app_nav = (f"Related {scope_word} category pages: " + ", ".join(app_links) + ".") if app_links else ""

    if split:
        listing_sections = f"""
    <section class="section">
      <h2>{len(based)} shop{"s" if len(based) != 1 else ""} based in {e(name)}</h2>
      <p>The address on the shop's own website (or the public business listing we recorded) is in {e(name)}.</p>
      {shop_toolbar_html("city-shops-based", len(based))}
      <div class="grid grid-2" id="city-shops-based">{"".join(listing_card(page, l) for l in based)}</div>
      <p class="shop-empty" id="city-shops-based-empty" hidden>No shops match that filter.</p>
    </section>
    <section class="section">
      <h2>{len(others)} more shop{"s" if len(others) != 1 else ""} serving {e(name)}</h2>
      <p>Based elsewhere in the {e(label)} area, with {e(name)} named on a source we opened.</p>
      {shop_toolbar_html("city-shops-other", len(others))}
      <div class="grid grid-2" id="city-shops-other">{"".join(listing_card(page, l) for l in others)}</div>
      <p class="shop-empty" id="city-shops-other-empty" hidden>No shops match that filter.</p>
    </section>"""
    else:
        listing_sections = f"""
    <section class="section">
      <h2>{len(shops)} shop{"s" if len(shops) != 1 else ""} that name {e(name)}</h2>
      {shop_toolbar_html("city-shops-all", len(shops))}
      <div class="grid grid-2" id="city-shops-all">{"".join(listing_card(page, l) for l in shops)}</div>
      <p class="shop-empty" id="city-shops-all-empty" hidden>No shops match that filter.</p>
    </section>"""

    tips_html = ""
    tips = subcity.get("tips") or []
    if tips:
        items = "".join(f"<li>{e(t)}</li>" for t in tips)
        lic = ""
        if metro.get("licenseSearchUrl"):
            lic = (
                f'<p><a href="{e(metro["licenseSearchUrl"])}" rel="noopener noreferrer">Arizona ROC contractor search</a>'
                + (f' · <a href="{e(metro["licenseGuideUrl"])}" rel="noopener noreferrer">ROC: before you hire a contractor</a>' if metro.get("licenseGuideUrl") else "")
                + "</p>"
            )
        tip_sources = subcity.get("tipSources") or []
        if tip_sources:
            lic += "<p>Sources for the tips above: " + " · ".join(
                f'<a href="{e(t["url"])}" rel="noopener noreferrer">{e(t["label"])}</a>' for t in tip_sources
            ) + "</p>"
        tips_html = f"""
    <section class="section">
      <h2>Before you call a {e(name)} repair shop</h2>
      <ul>{items}</ul>
      {lic}
    </section>"""

    costs_html = typical_repair_costs_html(page, name, metro)
    brands_html = brands_serviced_html(page, shops, name)
    faq_html, faq_ld = subcity_local_faq(metro, subcity, shops, based, others, split)

    sc_img, sc_alt, sc_contain = METRO_MEDIA.get(metro["slug"], ("/assets/media/phoenix-valley.webp", label, False))
    body = f"""
    <header class="dir-hero">
      <div>
        <p class="kicker">{e(label)}</p>
        <h1>Independent appliance repair in {e(name)}</h1>
        <p class="lede">{e(subcity.get("blurb") or f"Shops in the {label} directory whose own sources name {name}.")}</p>
        <div class="dir-hero-meta">
          <span class="pill">{len(shops)} local listing{"s" if len(shops) != 1 else ""}</span>
          <span class="pill pill-rust">Call directly</span>
        </div>
      </div>
      {media_figure_html(page, sc_img, sc_alt, eager=True, contain=sc_contain)}
    </header>
    {sponsor_banner_html(page, metro["slug"])}{registration_html(page, metro)}
    {thin}
    <p><a href="{e(href(page, f'/{metro["slug"]}/'))}">All {e(label)} shops</a></p>
    <p>{app_nav}</p>
    {related_guides_html(page, metro["slug"], subcity["slug"])}
    {diy_link_html(page)}
    {listing_sections}
    {aff_program_unit(page, "choicehomewarranty")}
    {costs_html}
    {brands_html}
    {tips_html}
    {faq_html}
    """
    region = f"{label}, {state_name}" if metro.get("hubKind") == "county" else state_name
    focus = CITY_TITLE_FOCUS.get((metro["slug"], subcity["slug"]), "Appliance")
    desc = subcity_seo_desc(name, region, len(shops), based, split, shops, focus)
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": f"Independent appliance repair in {name}, {state}",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": listing_url(l)}
            for i, l in enumerate(shops)
        ],
    })
    crumbs = [("/", "Home"), (f"/{metro['slug']}/", label), (f"/{metro['slug']}/{subcity['slug']}/", name)]
    write_page(page, layout(
        page,
        subcity_seo_title(name, state, len(shops), focus),
        desc,
        body,
        metro["slug"],
        crumbs,
        extra_head=schema + faq_ld,
    ))


def page_appliance(metro: dict, app: dict) -> None:
    shops = listings_for_appliance(app["slug"], metro["slug"])
    page = f"{metro['slug']}/{app['pathSegment']}/index.html"
    label = metro_nav_label(metro)
    place = metro.get("metroName") or label
    cards = "".join(listing_card(page, l) for l in shops)
    intro = appliance_intro(metro, app)
    a_img, a_alt, a_contain = APPLIANCE_MEDIA.get(app["slug"], METRO_MEDIA.get(metro["slug"], ("/assets/media/repair-tools.webp", app["name"], False)))
    body = f"""
    <header class="dir-hero">
      <div>
        <p class="kicker">{e(place)}</p>
        <h1>{e(app["name"])} repair in {e(label)}</h1>
        <p class="lede">{e(intro)}</p>
        <div class="dir-hero-meta">
          <span class="pill">{len(shops)} shop{"s" if len(shops) != 1 else ""}</span>
          <span class="pill pill-rust">Source-verified</span>
        </div>
      </div>
      {media_figure_html(page, a_img, a_alt, eager=True, contain=a_contain)}
    </header>
    {sponsor_banner_html(page, metro["slug"])}{registration_html(page, metro)}
    <p>
      <a href="{e(href(page, f"/{metro["slug"]}/"))}">All shops</a>
    </p>
    {related_guides_html(page, metro["slug"], app["slug"])}
    {diy_link_html(page, app["slug"])}
    <section class="section">
      <h2>{len(shops)} shop{"s" if len(shops) != 1 else ""} that mention {e(app["name"].lower())} repair</h2>
      {shop_toolbar_html("app-shops", len(shops))}
      <div class="grid grid-2" id="app-shops">{cards}</div>
      <p class="shop-empty" id="app-shops-empty" hidden>No shops match that filter.</p>
    </section>
    {aff_box(page, "parts-common")}
    {aff_program_unit(page, "choicehomewarranty")}
    """
    desc = appliance_seo_desc(app, place, len(shops), metro["slug"])
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": f"{app['name']} repair in {label}",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": listing_url(l)}
            for i, l in enumerate(shops)
        ],
    })
    crumbs = [("/", "Home"), (f"/{metro['slug']}/", label), (f"/{metro['slug']}/{app['pathSegment']}/", f"{app['name']} repair")]
    write_page(page, layout(
        page,
        appliance_seo_title(app, label, len(shops)),
        desc,
        body,
        metro["slug"],
        crumbs,
        extra_head=schema,
    ))


def page_profile(listing: dict) -> None:
    metro = CITY_BY_SLUG.get(listing.get("citySlug") or "phoenix") or {
        "slug": listing.get("citySlug") or "phoenix",
        "name": "Directory",
        "metroName": "this area",
        "state": "",
    }
    page = f"{metro['slug']}/techs/{listing['slug']}/index.html"
    apps = appliances_for(listing)
    app_links = ", ".join(
        f'<a href="{e(href(page, f"/{metro["slug"]}/{a["pathSegment"]}/"))}">{e(a["name"])}</a>' for a in apps
    ) or ("See the company website" if listing.get("website") else "Not published on the sources we opened — confirm when you call")
    areas = ", ".join(listing.get("serviceAreas") or []) or "Confirm when you call"
    addr = address_line(listing)
    sources = "".join(
        f"<li><a class='source-url' href='{e(s['url'])}' rel='noopener noreferrer'>{e(s['url'])}</a>"
        f" — {e(s['facts'])} (accessed {e(s['accessed'])})</li>"
        for s in listing.get("sources", [])
    )
    facts = "".join(f"<li>{e(f)}</li>" for f in listing.get("facts", []))
    brands = ", ".join(listing.get("brands") or [])
    rows = []
    if addr:
        rows.append(f"<div><dt>Address</dt><dd>{e(addr)}</dd></div>")
    if listing.get("addressNotes"):
        rows.append(f"<div><dt>Address note</dt><dd>{e(listing['addressNotes'])}</dd></div>")
    rows.append(f"<div><dt>Phone</dt><dd><a href='{e(tel_href(listing['phone']))}'>{e(listing['phoneDisplay'])}</a></dd></div>")
    if listing.get("email"):
        rows.append(f"<div><dt>Email</dt><dd><a href='mailto:{e(listing['email'])}'>{e(listing['email'])}</a></dd></div>")
    if listing.get("website"):
        rows.append(f"<div><dt>Website</dt><dd><a href='{e(listing['website'])}' rel='noopener noreferrer'>{e(listing['website'])}</a></dd></div>")
    if listing.get("hours"):
        rows.append(f"<div><dt>Hours</dt><dd>{e(listing['hours'])}</dd></div>")
    rows.append(f"<div><dt>Service area</dt><dd>{e(areas)}</dd></div>")
    rows.append(f"<div><dt>Appliances listed</dt><dd>{app_links}</dd></div>")
    if brands or listing.get("brandsNote"):
        brand_dd = e(brands) if brands else ""
        if listing.get("brandsNote"):
            brand_dd = (brand_dd + ". " if brand_dd else "") + e(listing["brandsNote"])
        rows.append(f"<div><dt>Brands</dt><dd>{brand_dd}</dd></div>")
    if listing.get("license"):
        lic_dd = e(listing["license"])
        if listing.get("citySlug") == "phoenix" and ("ROC" in listing["license"] or "Registrar of Contractors" in listing["license"]):
            lic_dd += f' <a href="{e(href(page, "/guides/check-arizona-roc-license/"))}">How to check an ROC number</a>.'
        rows.append(f"<div><dt>License</dt><dd>{lic_dd}</dd></div>")

    website_btn = (
        f'<a class="btn btn-ghost" href="{e(listing["website"])}" rel="noopener noreferrer">Website</a>'
        if listing.get("website") else ""
    )
    website_btn_hero = (
        f'<a class="btn btn-ghost" href="{e(listing["website"])}" rel="noopener noreferrer">Visit website</a>'
        if listing.get("website") else ""
    )
    sticky = f"""<div class="sticky-call" role="region" aria-label="Call this shop">
      <a class="btn btn-call" href="{e(tel_href(listing['phone']))}">Call {e(listing['phoneDisplay'])}</a>
      {website_btn}
    </div>"""

    place = metro.get("metroName") or metro_nav_label(metro)
    p_img, p_alt, p_contain = METRO_MEDIA.get(metro["slug"], ("/assets/media/phoenix-valley.webp", place, False))
    fee_badge = extract_fee_badge(listing)
    strip_tiles = [
        f'<div class="profile-fact-tile"><dt>Direct Phone</dt><dd><a href="{e(tel_href(listing['phone']))}">{e(listing['phoneDisplay'])}</a></dd></div>',
    ]
    if addr:
        strip_tiles.append(f'<div class="profile-fact-tile"><dt>Location</dt><dd>{e(addr)}</dd></div>')
    if fee_badge:
        strip_tiles.append(f'<div class="profile-fact-tile"><dt>Published Visit Fee</dt><dd>{e(fee_badge)}</dd></div>')
    if listing.get("hours"):
        strip_tiles.append(f'<div class="profile-fact-tile"><dt>Hours</dt><dd>{e(listing['hours'][:70])}{"…" if len(listing['hours']) > 70 else ""}</dd></div>')
    if listing.get("license"):
        strip_tiles.append(f'<div class="profile-fact-tile"><dt>License / Reg.</dt><dd>{e(listing['license'][:60])}{"…" if len(listing['license']) > 60 else ""}</dd></div>')
    body = f"""
    <header class="profile-hero">
      <div>
        <p class="kicker">{e(place)} listing</p>
        <h1>{e(listing["name"])}</h1>
        {flags_html(listing)}
        <p class="lede">An independent or locally based appliance repair business serving the {e(place)} area. Details below were taken from the sources listed at the bottom of this page. Confirm everything when you call — websites go out of date.</p>
        <dl class="profile-facts-strip">{"".join(strip_tiles)}</dl>
        <div class="hero-actions">
          <a class="btn btn-call" href="{e(tel_href(listing['phone']))}">Call {e(listing['phoneDisplay'])}</a>
          {website_btn_hero}
        </div>
      </div>
      {media_figure_html(page, p_img, p_alt, eager=True, contain=p_contain)}
    </header>
    {registration_html(page, metro)}
    <div class="profile-grid">
      <div>
        <section class="section">
          <h2>What we verified</h2>
          <dl class="dl">{"".join(rows)}</dl>
        </section>
        <section class="section">
          <h2>From the business</h2>
          <ul class="fact-list">{facts}</ul>
          <p class="fine-print">These are claims or details published by the business, not reviews or ratings from this directory.</p>
        </section>
        <section class="section sources">
          <h2>Sources</h2>
          <ul>{sources}</ul>
        </section>
      </div>
      <aside class="profile-side">
        <div class="card">
          <h2>Call this shop</h2>
          <p>We do not book appointments and we do not sell this lead. You are calling the number the business published.</p>
          <p><a class="btn btn-call" href="{e(tel_href(listing['phone']))}">Call {e(listing['phoneDisplay'])}</a></p>
          <p class="fine-print">Ask about today’s availability, the service-call fee, and whether your brand and ZIP are covered.</p>
        </div>
        {aff_program_unit(page, "choicehomewarranty")}
      </aside>
    </div>
    """
    desc = profile_seo_desc(listing, metro)
    crumbs = [("/", "Home"), (f"/{metro['slug']}/", metro_nav_label(metro)), (listing_url(listing), listing["name"])]
    write_page(page, layout(
        page,
        profile_seo_title(listing, metro),
        desc,
        body,
        metro["slug"],
        crumbs,
        extra_head=ld_json(local_business_schema(listing)),
        extra_after=sticky,
    ))


def page_guide() -> None:
    page = "guides/repair-vs-replace/index.html"
    body = """
    <article class="prose hero">
      <p class="kicker">Guide</p>
      <h1>Repair or replace that appliance?</h1>
      <p class="lede">Get a diagnosis first, then compare the quoted repair with the cost and remaining life of a new machine. This page does not invent average Phoenix repair prices.</p>
      <h2>Start with a diagnosis, not a guess</h2>
      <p>A “click” from a dryer or a warm refrigerator can have more than one cause. An independent technician can often tell you whether the job is a modest part and labor bill or a major sealed-system or control-board repair. Several shops in our Phoenix directory publish a service-call fee that is waived or applied if you approve the work — ask about the current policy when you book.</p>
      <h2>Questions worth asking</h2>
      <ol>
        <li>What failed, and is the part still available?</li>
        <li>What will the repair cost, including labor, and what is warranted after the visit?</li>
        <li>How old is the appliance, and has it needed other repairs recently?</li>
        <li>If you replaced it, what would a comparable new unit cost, installed?</li>
        <li>Would a newer model use meaningfully less energy in your home?</li>
      </ol>
      <h2>A common rule of thumb — and its limits</h2>
      <p>Consumer writers often suggest repairing when the quote is well under half the price of a comparable new appliance, and replacing when the machine is near the end of a typical life and the repair is a large share of that replacement cost. Treat this as a starting point, not a law. A $400 repair on a well-maintained refrigerator can be sensible; the same bill on a washer that has already failed twice this year may not be.</p>
      <p>We are not publishing made-up “average repair costs in Phoenix.” Those figures vary by brand, part, and travel, and they go stale. Use the quote in your hand.</p>
      <h2>When replacement is often the better path</h2>
      <ul>
        <li>The technician cannot get a part, or the appliance uses a refrigerant or control system that is no longer practical to service.</li>
        <li>The box, tub, or cabinet itself is rusted or damaged.</li>
        <li>You already have a written diagnosis, and stacking another major repair on a short remaining life does not make sense to you.</li>
      </ul>
      <h2>If the refrigerator already failed</h2>
      <p>Keep the doors closed. Food-safety time limits depend on the appliance, how full it is, and the room temperature — which in a Phoenix summer can be unforgiving. Use a thermometer if you have one, and follow current food-safety guidance from a public-health source such as FoodSafety.gov or USDA, not a memory of a rule of thumb.</p>
      <h2>Talk to a local tech</h2>
      <p>If you are in the Valley, browse the <a href="PHOENIX_HREF">Phoenix directory</a> and call a shop that lists your appliance. Ask for a diagnosis and a written or on-site price before you decide.</p>
    </article>
    """
    body = body.replace("PHOENIX_HREF", href(page, "/phoenix/"))
    insert = (
        aff_box(page, "parts-common")
        + aff_box(page, "replace-appliance")
        + aff_box(page, "warranty-protect")
        + aff_box(page, "tools")
    )
    body = body.replace("    </article>", insert + "    </article>", 1)
    desc = fit_seo("How to decide whether to repair or replace a refrigerator, washer, dryer, or other home appliance — start with a diagnosis.", 155)
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "Should I repair or replace a broken appliance?",
             "acceptedAnswer": {"@type": "Answer", "text": "Get a diagnosis first. Compare the quoted repair with the cost of a comparable new machine, the appliance's age, and how often it has already failed. A common rule of thumb is to repair when the quote is well under half the replacement cost, but that is only a starting point."}},
            {"@type": "Question", "name": "Why doesn't this guide list average repair prices?",
             "acceptedAnswer": {"@type": "Answer", "text": "Average prices vary by brand, part, and travel and go stale quickly. This directory does not invent prices. Use the quote a technician gives you."}},
        ],
    })
    crumbs = [("/", "Home"), ("/guides/repair-vs-replace/", "Repair vs. replace")]
    write_page(page, layout(page, "Repair or Replace an Appliance? A Practical Guide", desc, body, "guides", crumbs, extra_head=faq))


BHGS_GUIDE_PATH = "/guides/check-california-bhgs-registration/"


def page_bhgs_guide() -> None:
    page = "guides/check-california-bhgs-registration/index.html"
    src = {
        "ear": "https://www.bhgs.dca.ca.gov/consumers/ear.html",
        "law": "https://www.bhgs.dca.ca.gov/laws/ear_law_book-effective_1-1-24_with_links.pdf",
        "search": "https://search.dca.ca.gov/",
        "faq": "https://search.dca.ca.gov/FAQ",
        "lookup": "https://www.bhgs.dca.ca.gov/enforcement/lookup.html",
        "complaint": "https://www.bhgs.dca.ca.gov/consumers/complaint.html",
        "online": "https://connect.dca.ca.gov/bhgs/public/submitcomplaint/bhgs",
        "form": "https://www.bhgs.dca.ca.gov/forms_pubs/complaint_form.pdf",
        "cslb": "https://www.cslb.ca.gov/OnlineServices/CheckLicenseII/CheckLicense.aspx",
    }
    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'
    riverside = href(page, "/riverside-county/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Guide · California · Riverside County</p>
      <h1>How to check an appliance repair shop’s California BHGS registration</h1>
      <p class="lede">In California, a business that repairs major home appliances for pay has to be registered with the Bureau of Household Goods and Services (BHGS) as a service dealer. Here is what that registration is, how to look a shop up in the state’s free license search, and where to file a complaint. Every rule below links to the official source.</p>
      <p class="note">This is a plain-language summary, not legal advice. Laws and state websites change. If anything here differs from the official pages linked below, the official pages win. Last checked: November 19, 2026.</p>

      <h2>What a “service dealer” registration is</h2>
      <p>California’s Electronic and Appliance Repair Dealer Registration Law (Business and Professions Code, starting at section 9800) defines a <strong>service dealer</strong> as a person or business that, for compensation, repairs, services, or maintains major appliances or home electronics, or advertises that it does (section 9801(f)). The law defines “major home appliance” to include refrigerators, freezers, ranges, microwave ovens, washers, dryers, dishwashers, trash compactors, ice makers, dehumidifiers, residential portable furnaces, and room air conditioners used in the home or home office (section 9801(i)). {a("law", "Source: BHGS law book, 2024 edition (PDF)")}.</p>
      <p>The bureau that enforces this law is BHGS, part of the California Department of Consumer Affairs (DCA). BHGS says it regulates “service dealers and the repair of major home appliances and electronic equipment used for personal or home office use,” and handles complaints about the repair or installation — not the sale — of those items. {a("ear", "Source: BHGS consumer guide to electronic and appliance repair")}.</p>

      <h2>Who has to register</h2>
      <ul>
        <li><strong>Any business acting as a service dealer.</strong> Section 9840 makes it unlawful to act as a service dealer without first registering and without a registration that is currently valid.</li>
        <li><strong>Each location.</strong> Section 9830 requires the registration fee for each place of business and each drop-off location the dealer operates in California.</li>
        <li><strong>Out-of-state businesses, too.</strong> Under section 9830, a service dealer with no place of business in California that still does appliance or electronic repair work in the state must hold a valid BHGS registration.</li>
        <li><strong>Renewal is not optional.</strong> Section 9832 says registrations expire no more than 12 months after issue and must be renewed.</li>
      </ul>
      <p>{a("law", "Source: sections 9830, 9832, and 9840 in the BHGS law book (PDF)")}.</p>

      <h2>Where the registration number should show up</h2>
      <p>You often do not have to ask for the number. The BHGS regulations require it on paperwork you will see:</p>
      <ul>
        <li><strong>Receipts or claim checks</strong> when a shop takes an appliance away for repair must show the dealer’s name and registration number (California Code of Regulations, title 16, section 2721).</li>
        <li><strong>Invoices</strong> must show the dealer’s state registration number(s), identified as such (section 2725).</li>
        <li><strong>The registration certificate</strong> must be displayed in a conspicuous place at the registered place of business (section 2714).</li>
      </ul>
      <p>Numbers in BHGS’s own published citation list look like <code>A-49953</code> for appliance businesses and <code>E-93487</code> for electronics businesses. {a("lookup", "Source: BHGS citations and disciplinary actions")}. {a("law", "Regulations: BHGS law book (PDF)")}.</p>

      <h2>How to search, step by step</h2>
      <ol>
        <li>Open the {a("search", "DCA License Search")} at search.dca.ca.gov. (BHGS’s own {a("lookup", "license search page")} sends “All Other Industries” — everything except household movers — to this same search.)</li>
        <li>Under <strong>Boards and Bureaus</strong>, choose <strong>Household Goods and Services, Bureau of</strong>.</li>
        <li>Under <strong>License Type</strong>, you can pick <strong>Major Appliance Repair</strong> or <strong>Combination-Electric and Appliance Repair</strong>. If you are not sure which one the shop holds, leave the type unselected so you do not filter it out.</li>
        <li>Search by <strong>License Number</strong> if the shop published one or it appears on your estimate or invoice. Otherwise, search by <strong>Business Name</strong>, or by the owner’s first and last name.</li>
        <li>Open <strong>More Details</strong> on the matching record. DCA says each record shows whether a license is current, expired, or has been subject to disciplinary action such as suspension or revocation. {a("search", "Source: DCA License Search")}.</li>
        <li>Check that the name and address on the record match the business you are about to hire. A shop that advertises appliance repair is required to show its firm name and address as they appear on its registration certificate (regulation section 2751).</li>
      </ol>

      <h2>What the results mean</h2>
      <ul>
        <li><strong>Status.</strong> The record tells you whether the registration is current or expired, and whether there has been disciplinary action. When a status has a question-mark hint, DCA says the hint gives that status’s detailed definition — read it rather than guessing. {a("faq", "Source: DCA License Search FAQ")}.</li>
        <li><strong>Icons on “More Details.”</strong> Per DCA, one icon means the record has public record or disciplinary actions; another means public documents are available. Open them. {a("faq", "Source: DCA License Search FAQ")}.</li>
        <li><strong>City filters can miss shops.</strong> DCA says city and county filters use the address of record, which does not always match where a business works. A shop based in Riverside or Temecula can still serve Hemet or San Jacinto, so search by name or number instead of filtering by your own city. {a("faq", "Source: DCA License Search FAQ")}.</li>
        <li><strong>Citations are listed separately.</strong> BHGS publishes a table of citations and disciplinary actions, including fines issued to businesses marked “UNLICENSED.” {a("lookup", "BHGS citations and disciplinary actions")}.</li>
        <li><strong>No match?</strong> Try the exact legal name, the DBA, or the owner’s name before drawing conclusions. DCA’s disclaimer notes its data can contain errors or posting delays. If you still cannot find a current registration, ask the shop for its number and look it up again.</li>
      </ul>

      <h2>Contractor licenses are a separate check</h2>
      <p>A BHGS registration covers appliance repair. Some shops also hold a Contractors State License Board (CSLB) license for other work. CSLB licenses are not in the DCA License Search; DCA points to the {a("cslb", "CSLB license check")} instead. {a("search", "Source: DCA License Search")}.</p>

      <h2>Your rights on a repair (what BHGS says)</h2>
      <ul>
        <li><strong>Written estimate first.</strong> Service dealers must give you a written estimate with the total price before repairs. (Business and Professions Code section 9844.)</li>
        <li><strong>Trip and diagnostic charges.</strong> A trip charge, if any, must be quoted before the service call. The dealer may charge a reasonable diagnostic fee, and charges for the actual repair only if you agree to it.</li>
        <li><strong>More than the estimate.</strong> Extra parts or labor require your approval of the revised total.</li>
        <li><strong>Your old parts.</strong> You can get replaced parts back, except unsafe or toxic parts, parts rebuilt on an exchange basis, or if you waived it.</li>
        <li><strong>Part prices are not regulated.</strong> BHGS says it does not regulate the price of parts.</li>
      </ul>
      <p>{a("ear", "Source: BHGS consumer guide FAQ")}. {a("law", "Law: section 9844 (PDF)")}.</p>

      <h2>How to file a complaint</h2>
      <ol>
        <li><strong>Try the business first.</strong> BHGS suggests writing to the manager, explaining the service, the problem, and the resolution you want, with copies of receipts or warranties.</li>
        <li><strong>File with BHGS.</strong> Use the {a("online", "online complaint form on DCA Connect")} (BHGS’s recommended option), or the {a("form", "printable complaint form (PDF)")} by email or mail. The form asks for the business’s license number if you know it and copies of estimates, invoices, and other papers.</li>
        <li><strong>Include the model and serial number</strong> if your complaint involves an appliance the shop took away. BHGS says that if a dealer went out of business while holding your item, you can call DCA at 1-800-952-5210 or file with BHGS, and it will try to help locate the item.</li>
      </ol>
      <p><strong>What can happen.</strong> BHGS reviews whether a complaint is within its authority. Depending on the investigation, outcomes range from education or a warning letter to a citation and fine, probation, suspension or revocation, or a referral to law enforcement or a district attorney. BHGS says a refund, repair, or replacement is not guaranteed, and it cannot force a business to settle or refund you. For money recovery, it points to small claims court (claims under $10,000) or civil court. Manufacturer-warranty and home-warranty problems go elsewhere (the Song-Beverly Warranty Act and the California Department of Insurance, respectively). {a("complaint", "Source: BHGS File a Complaint page")}.</p>
      <p>BHGS’s phone number, as published on its website and complaint form: (916) 999-2041.</p>

      <h2>How we use registration on this site</h2>
      <p>On our {f'<a href="{e(riverside)}">Riverside County pages</a>'}, when a shop publishes a registration number on its own website, we quote it as the shop’s claim and link to the official search. We do not invent license numbers, and a number on a shop’s website is not proof that the registration is current today. Look it up before you book.</p>

      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("ear", "BHGS — A Consumer Guide to Electronic and Appliance Repair")} (accessed 2026-11-19)</li>
          <li>{a("law", "BHGS — Electronic and Appliance Repair Dealer Registration Law and Regulations, 2024 edition (PDF)")}: B&amp;P Code §§ 9801, 9830, 9832, 9840, 9844; 16 CCR §§ 2714, 2721, 2725, 2751 (accessed 2026-11-19)</li>
          <li>{a("search", "DCA License Search")}, its {a("faq", "FAQ")}, and its disclaimer (accessed 2026-11-19)</li>
          <li>{a("lookup", "BHGS — License Search and Citations and Disciplinary Actions")} (accessed 2026-11-19)</li>
          <li>{a("complaint", "BHGS — File a Complaint")} and {a("form", "BHGS complaint form (PDF, rev. 02/26)")} (accessed 2026-11-19)</li>
        </ul>
      </section>

      <h2>Find a local tech</h2>
      <p>Browse the <a href="{e(riverside)}">Riverside County directory</a> — Riverside, Moreno Valley, Corona, Temecula, Murrieta, Hemet, San Jacinto, Menifee, Perris, Lake Elsinore, and the Coachella Valley. Before you book, look up the shop’s registration with the steps above. Related: <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair or replace?</a>, <a href="{e(href(page, "/compare/independent-vs-chains/"))}">independent shops vs. chains</a>, and <a href="{e(href(page, "/guides/spot-a-lead-mill-repair-site/"))}">how to spot a lead-generation repair site</a>.</p>
    </article>
    """
    desc = fit_seo(
        "Look up a California appliance repair shop’s BHGS registration and citations in the DCA License Search, and how to file a complaint.",
        155,
    )
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "Do appliance repair businesses in California need to register?",
             "acceptedAnswer": {"@type": "Answer", "text": "Yes. Under California Business and Professions Code section 9840, it is unlawful to act as a service dealer — a business that repairs, services, or maintains major home appliances or home electronics for pay — without a currently valid registration with the Bureau of Household Goods and Services (BHGS)."}},
            {"@type": "Question", "name": "How do I check an appliance repair shop's BHGS registration?",
             "acceptedAnswer": {"@type": "Answer", "text": "Use the DCA License Search at search.dca.ca.gov. Choose Household Goods and Services, Bureau of; optionally pick the Major Appliance Repair or Combination-Electric and Appliance Repair license type; then search by license number, business name, or owner name and open More Details to see whether the registration is current, expired, or subject to discipline."}},
            {"@type": "Question", "name": "Where do I file a complaint about an appliance repair in California?",
             "acceptedAnswer": {"@type": "Answer", "text": "BHGS accepts complaints about the repair or installation of major home appliances. BHGS recommends filing online through DCA Connect; a printable complaint form can be sent by email or mail. BHGS says a refund is not guaranteed and it cannot force a business to settle."}},
        ],
    })
    crumbs = [("/", "Home"), ("/riverside-county/", "Riverside County"), (BHGS_GUIDE_PATH, "Check a BHGS registration")]
    write_page(page, layout(page, "California BHGS Registration & Citation Lookup", desc, body, "guides", crumbs, extra_head=faq))


ROC_GUIDE_PATH = "/guides/check-arizona-roc-license/"

# Phoenix shops whose own websites print an ROC number (re-checked on each site 2026-12-06).
ROC_PUBLISHED = [
    ("beyer-appliance-service", "ROC #342422", "Homepage", "https://beyerapplianceservice.com/"),
    ("appliance-works", "ROC #323128", "Homepage", "https://applianceworksaz.com/"),
    ("frost-appliance", "“Register of Contractors Number: 319575”", "Homepage footer", "https://www.frostappliancerepair.com/"),
    ("valley-services", "ROC #081753 and #081733", "Mesa appliance repair page", "https://www.azvalleyservices.com/appliance-repair-mesa-az/"),
    ("true-home-maintenance", "ROC# 284503", "Homepage footer", "https://truehomeac.com/"),
    ("united-appliances-and-air", "ROC#348336", "Homepage", "https://unitedapplianceandair.com/"),
    ("tiger-appliance-repair", "ROC# 299148", "Peoria page footer", "https://tigermechanical.net/peoria-az/"),
]


def page_roc_guide() -> None:
    page = "guides/check-arizona-roc-license/index.html"
    phx_metro = next((m for m in cities if m.get("slug") == "phoenix"), {})
    src = {
        "search": phx_metro.get("licenseSearchUrl") or "https://azroc.my.site.com/AZRoc/s/contractor-search",
        "hire": "https://roc.az.gov/before-hire",
        "classes": "https://roc.az.gov/license-classifications-page",
        "complaint": "https://roc.az.gov/file-complaint",
        "s1121": "https://www.azleg.gov/ars/32/01121.htm",
        "s1124": "https://www.azleg.gov/ars/32/01124.htm",
        "s1162": "https://www.azleg.gov/ars/32/01162.htm",
        "ag": "https://www.azag.gov/complaints/consumer",
    }

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    by_slug = {l["slug"]: l for l in LISTINGS}
    rows = []
    for slug, number, where, url in ROC_PUBLISHED:
        l = by_slug.get(slug)
        if not l:
            continue
        rows.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a></th>'
            f'<td>{e(number)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">{e(where)}</a></td>'
            f'<td><a href="{tel_href(l["phone"])}">{e(l["phoneDisplay"])}</a></td></tr>'
        )
    n_phx = len(listings_for_metro("phoenix"))
    phoenix = href(page, "/phoenix/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Guide · Arizona · Phoenix metro</p>
      <h1>How to check an Arizona ROC license before an appliance repair</h1>
      <p class="lede">Arizona licenses contractors through the Registrar of Contractors (ROC). Plenty of good appliance techs never need an ROC license, but some jobs do — and when a shop prints an ROC number, you can check it for free in about two minutes. Here is when a license applies, how to look one up, what to look for, and where to complain. Every rule below links to the official source.</p>
      <p class="note">This is a plain-language summary, not legal advice. If anything here differs from the official pages linked below, the official pages win. Last checked: December 6, 2026.</p>

      <h2>Does an appliance repair shop need an ROC license?</h2>
      <p>Arizona does not have an appliance-repair registration like California’s BHGS that we could find. Instead, the ROC licenses <em>contractors</em>: the ROC says any business that contracts to build, alter, or repair a building or structure, or do any part of that work — including “connections to utility service lines” and “mechanical or structural service to a structure” — must be licensed. {a("classes", "Source: ROC License Classifications page")}.</p>
      <p>The state’s “handyman exemption” covers small jobs. Under A.R.S. § 32-1121(A)(14), a person without a license may take a job whose total price, labor and materials included, is <strong>less than $1,000</strong>, if the work is “casual or minor.” The price of a plug-in appliance that is unmodified and runs only on electricity is left out of that total. The exemption does <strong>not</strong> apply when:</p>
      <ul>
        <li>the work needs a local building permit;</li>
        <li>the job is part of a larger project, or is split into smaller contracts to stay under $1,000; or</li>
        <li>the person advertises without the words <strong>“not a licensed contractor.”</strong></li>
      </ul>
      <p><strong>Gas appliances are the big exception.</strong> Section 32-1121(D)(2) says the exemption never applies to work — “including installing, maintaining and repairing devices, appliances or equipment” — that involves connecting to a supply of natural gas, propane, or other gaseous fuel. If a tech will disconnect or reconnect a gas range, oven, cooktop, or gas dryer, ask for an ROC number and look it up. {a("s1121", "Source: A.R.S. § 32-1121")}.</p>
      <p>In practice, a plug-in refrigerator or washer repair under $1,000 may be done by an unlicensed tech, which is why many appliance-only shops do not print an ROC number. Shops that also do HVAC or refrigeration contracting often do. Ask which credential covers <em>your</em> job.</p>

      <h2>How to look up an ROC license (step by step)</h2>
      <ol>
        <li><strong>Get the number.</strong> A licensed contractor must show its license number, preceded by “ROC,” on written bids and estimates, on advertising and letterhead, and on internet ads (or on the website an ad links to). {a("s1124", "Source: A.R.S. § 32-1124(B)")}.</li>
        <li><strong>Open the official search.</strong> Use the {a("search", "ROC Contractor Search")}. You can search by license number or by name; no field is required.</li>
        <li><strong>Enter all six digits.</strong> The ROC says license numbers are six digits and a leading zero must be included — “1234” is searched as “001234.” For a person’s name, type first name then last name.</li>
        <li><strong>No number?</strong> Use Advanced Search to filter by city, license classification, and status. A license search also lists qualifying parties, officers, former names, and DBAs, which helps when the truck says one name and the invoice says another.</li>
      </ol>
      <p>{a("search", "Source: ROC Contractor Search instructions")}. You can also call the ROC at (602) 542-1525 or toll-free 1-877-692-9762 (customer service Mon–Fri 8:30 a.m.–4:30 p.m., as published on the ROC site).</p>

      <h2>What to check on the record</h2>
      <ul>
        <li><strong>The name matches.</strong> The business on the record should be the business on your estimate and the one you pay. The ROC says to make checks payable to the company named in your contract, never to someone else.</li>
        <li><strong>The class fits the job.</strong> The ROC tells homeowners to make sure the license class allows the work listed in the contract, and to call its License Department with questions.</li>
        <li><strong>The person is real.</strong> The ROC suggests confirming that the person you are dealing with represents the licensed company by calling the phone number listed on the ROC record — not just the number on an ad.</li>
        <li><strong>“Licensed, bonded and insured” is not proof.</strong> The ROC warns that ad claims are not verified, that a licensed contractor must carry a bond, and that apart from workers’ compensation the ROC does not require insurance. It also warns that a “local” number may be answered by a telemarketer in another state.</li>
      </ul>
      <p>{a("hire", "Source: ROC, Before You Hire a Contractor")}.</p>

      <h2>Valley shops in our directory that print an ROC number</h2>
      <p>Of the {n_phx} Phoenix-metro shops in our directory, these {len(rows)} print an ROC number on their own websites. We re-checked each number on the page linked below on December 6, 2026. This is the shop’s claim; we have not confirmed the status in the ROC search, so look it up yourself before you book. A shop missing from this list may simply not need a license for appliance-only work.</p>
      <div class="table-wrap">
        <table>
          <thead><tr><th scope="col">Shop</th><th scope="col">Number as printed</th><th scope="col">Where we saw it</th><th scope="col">Phone</th></tr></thead>
          <tbody>
            {"".join(rows)}
          </tbody>
        </table>
      </div>

      <h2>Get the price in writing first</h2>
      <p>The ROC’s hiring advice fits a repair visit, too:</p>
      <ul>
        <li>Get a written estimate that spells out the work and the price, and make sure the final paperwork matches it.</li>
        <li>Any change that adds cost should be written down and signed by both of you.</li>
        <li>Do not pay in cash, and do not let payments get ahead of the work (special-order parts may need to be paid up front).</li>
        <li>Never make a hurried decision, and be wary of door-to-door offers.</li>
      </ul>
      <p>{a("hire", "Source: ROC, Before You Hire a Contractor")}. For typical diagnostic charges, see the <a href="{e(href(page, "/phoenix/service-call-fees/"))}">service-call fees Valley shops publish</a>.</p>

      <h2>If something goes wrong</h2>
      <ol>
        <li><strong>Talk to the shop first,</strong> in writing, with your invoice and dates.</li>
        <li><strong>Licensed contractor: file with the ROC.</strong> The ROC investigates complaints against licensed and unlicensed contractors. For repairs, a complaint against a licensed contractor must be filed within two years of the date the work was last performed. You file through the ROC online portal, and the ROC says an investigator will reach out within a couple of days. {a("complaint", "Source: ROC, File a Formal Complaint")}; {a("s1162", "A.R.S. § 32-1162")}.</li>
        <li><strong>Recovery Fund (licensed residential contractors only).</strong> Under certain conditions, a homeowner who used a licensed residential contractor can apply to the ROC’s Residential Contractors’ Recovery Fund for up to $30,000 to have work corrected or completed. The ROC says you have no recourse through the ROC if you hire an unlicensed entity. {a("hire", "Source: ROC, Before You Hire a Contractor")}.</li>
        <li><strong>Deceptive pricing or advertising: the Attorney General.</strong> The Arizona Attorney General’s Office takes consumer complaints about deceptive or unfair practices in selling or advertising goods or services, online or by a mailed form. Its page notes that a private person may also sue under the Consumer Fraud Act within one year. Phoenix consumer line: (602) 542-5763. {a("ag", "Source: Arizona Attorney General, File a Consumer Complaint")}.</li>
      </ol>

      <h2>How we use ROC numbers on this site</h2>
      <p>When a Phoenix-area shop prints an ROC number on its own website, we quote it on that shop’s profile as the shop’s claim and link here. We do not invent license numbers, and a number on a website does not prove the license is active today. In California, the matching check is a BHGS registration — see <a href="{e(href(page, BHGS_GUIDE_PATH))}">how to check a California BHGS registration</a>.</p>

      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("s1121", "A.R.S. § 32-1121 — Persons not required to be licensed")} (accessed 2026-12-06)</li>
          <li>{a("s1124", "A.R.S. § 32-1124 — License issuance; required posting and placement")} (accessed 2026-12-06)</li>
          <li>{a("s1162", "A.R.S. § 32-1162 — Statute of limitations")} (accessed 2026-12-06)</li>
          <li>{a("hire", "Arizona Registrar of Contractors — Before You Hire a Contractor")} (accessed 2026-12-06)</li>
          <li>{a("classes", "Arizona Registrar of Contractors — License Classifications")} (accessed 2026-12-06)</li>
          <li>{a("complaint", "Arizona Registrar of Contractors — File a Formal Complaint")} (accessed 2026-12-06)</li>
          <li>{a("search", "Arizona Registrar of Contractors — Contractor Search")} (accessed 2026-12-06)</li>
          <li>{a("ag", "Arizona Attorney General — File a Consumer Complaint")} (accessed 2026-12-06)</li>
          <li>Shop websites linked in the table above (each re-checked 2026-12-06)</li>
        </ul>
      </section>

      <h2>Find a local tech</h2>
      <p>Browse the <a href="{e(phoenix)}">Phoenix-metro directory</a> or a city page: <a href="{e(href(page, "/phoenix/mesa/"))}">Mesa</a>, <a href="{e(href(page, "/phoenix/chandler/"))}">Chandler</a>, <a href="{e(href(page, "/phoenix/scottsdale/"))}">Scottsdale</a>, <a href="{e(href(page, "/phoenix/gilbert/"))}">Gilbert</a>, <a href="{e(href(page, "/phoenix/tempe/"))}">Tempe</a>, <a href="{e(href(page, "/phoenix/glendale/"))}">Glendale</a>, <a href="{e(href(page, "/phoenix/peoria/"))}">Peoria</a>. Related: <a href="{e(href(page, "/guides/spot-a-lead-mill-repair-site/"))}">how to spot a lead-generation repair site</a>, <a href="{e(href(page, "/compare/independent-vs-chains/"))}">independent shops vs. chains</a>, and <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair or replace?</a></p>
    </article>
    """
    desc = fit_seo(
        "When an Arizona appliance repair needs an ROC license (gas work, $1,000+ jobs), how to look up an ROC number, and where to complain.",
        155,
    )
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "Does an appliance repair technician in Arizona need an ROC license?",
             "acceptedAnswer": {"@type": "Answer", "text": "Not always. Under A.R.S. 32-1121(A)(14), an unlicensed person may do casual or minor work under $1,000 (labor and materials, not counting an unmodified electric plug-in appliance) if no building permit is needed and ads say \"not a licensed contractor.\" Under 32-1121(D)(2), that exemption never applies to work that involves connecting appliances to natural gas, propane, or other gaseous fuel."}},
            {"@type": "Question", "name": "How do I look up an Arizona ROC license number?",
             "acceptedAnswer": {"@type": "Answer", "text": "Use the Arizona Registrar of Contractors Contractor Search. Enter the six-digit license number including any leading zero (1234 becomes 001234), or a business or person's name (first name then last name). Advanced Search filters by city, classification, and status. You can also call the ROC at (602) 542-1525."}},
            {"@type": "Question", "name": "How long do I have to file an ROC complaint about a repair?",
             "acceptedAnswer": {"@type": "Answer", "text": "For remodels and repairs, the ROC says a complaint against a licensed contractor must be filed within two years from the date the work was last performed. Complaints are filed through the ROC online portal."}},
        ],
    })
    crumbs = [("/", "Home"), ("/phoenix/", "Phoenix"), (ROC_GUIDE_PATH, "Check an Arizona ROC license")]
    write_page(page, layout(page, "Arizona ROC License Lookup for Appliance Repair", desc, body, "guides", crumbs, extra_head=faq))


FEES_PATH = "/riverside-county/service-call-fees/"


def page_rc_fees() -> None:
    """Riverside County: sourced table of shop-published service-call / diagnostic fees."""
    page = "riverside-county/service-call-fees/index.html"
    by_slug = {l["slug"]: l for l in LISTINGS}
    # (slug, fee shown in table, fee number for sorting, what the shop says, source url, accessed)
    rows = [
        ("appliance-solutions-corona", "$25", 25,
         "Service call waived with repair charges; the listing page also offers free phone estimates. The page did not load when we re-checked on 2026-11-23, so treat this figure as older.",
         "http://www.shopcorona.com/appliancesolutionsnow", "2026-11-18"),
        ("techpulse-services", "$60", 60,
         "Service call applied to the repair if you go ahead.",
         "https://techpulseapplianceservice.com/", "2026-11-23"),
        ("av-appliance-repair", "$65 or $85", 65,
         "$65 for refrigerator, washer, dryer, dishwasher, gas range/cooktop, disposal, and wine cooler visits; $85 for built-in refrigerator, electric range/oven, microwave, and A/C visits. Waived when a repair is done with your consent.",
         "https://avappliancerepair.com/appliance-service-call-pricing/", "2026-11-23"),
        ("quick-n-easy-appliance", "From $75", 75,
         "Service call starts at $75; labor starts at $175, which includes the service call fee. The fee is applied toward labor if you proceed; the site says same-day emergency calls carry a higher fee.",
         "https://www.quickneasy.net/", "2026-11-23"),
        ("appliance-showroom-hemet", "$76, $109, or $129", 76,
         "Priced by city: $76 for Hemet, San Jacinto, Valle Vista, Homeland, Nuevo, Romoland; $109 for Sun City, Menifee, Perris, Winchester, Moreno Valley, Canyon Lake, Banning, Beaumont; $129 for Temecula, Murrieta, Wildomar, Lake Elsinore, Sage, Anza, Aguanga, Idyllwild. Basic labor is listed as the initial visit plus $99.",
         "https://www.applianceshowroom.com/copy-of-sales", "2026-11-23"),
        ("nash-appliance-group", "$79", 79,
         "Diagnostic fee waived with repair.",
         "https://nashappliance.com/", "2026-11-23"),
        ("tims-fridge-repair", "$80 or $120", 80,
         "$80 residential refrigerator or freezer diagnostic, applied to the final balance if you move forward; $120 diagnostic for business refrigerators. Mileage of $0.55 per mile may apply when travel is over one hour.",
         "https://chillynow.com/", "2026-11-23"),
    ]
    rows = [r for r in rows if r[0] in by_slug]
    no_number = [
        ("mmo-appliance-repair", "Service-call fee waived with a completed repair; call or text your ZIP code to confirm the rate for your address.", "https://mmoappliancerepair.com/"),
        ("mg-service", "Service call waived with a repair (the diagnostic fee is waived when you book the repair).", "https://mgserviceappliance.com/"),
        ("solvanta-home-services", "“$0 service call with completed repair” — the service-call fee is waived when you proceed.", "https://www.solvanta-appliancerepair.com/"),
        ("action-appliance-temecula", "Staff tell you the cost of the initial visit and diagnosis when they call to confirm the appointment.", "https://www.actionmaytag.com/service-request"),
    ]
    no_number = [r for r in no_number if r[0] in by_slug]
    lo = min(r[2] for r in rows)
    hi_vals = [129 if r[0] == "appliance-showroom-hemet" else (120 if r[0] == "tims-fridge-repair" else (85 if r[0] == "av-appliance-repair" else r[2])) for r in rows]
    hi = max(hi_vals)
    bhgs = "https://www.bhgs.dca.ca.gov/consumers/ear.html"
    law = "https://www.bhgs.dca.ca.gov/laws/ear_law_book-effective_1-1-24_with_links.pdf"

    def base(l: dict) -> str:
        city = (l.get("address") or {}).get("city")
        return city or "Riverside County"

    trs = []
    for slug, fee, _n, note, url, acc in rows:
        l = by_slug[slug]
        trs.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">{e(base(l))}</span></th>'
            f'<td><strong>{e(fee)}</strong></td><td>{e(note)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(acc)}</span></td></tr>'
        )
    lis = []
    for slug, note, url in no_number:
        l = by_slug[slug]
        lis.append(
            f'<li><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a> ({e(base(l))}): {e(note)} '
            f'<a href="{e(url)}" rel="noopener noreferrer">Source</a> (accessed 2026-11-23).</li>'
        )
    riverside = href(page, "/riverside-county/")
    guide = href(page, BHGS_GUIDE_PATH)
    city_links = ", ".join(
        f'<a href="{e(href(page, "/riverside-county/" + c["slug"] + "/"))}">{e(c["name"])}</a>'
        for m in cities if m.get("slug") == "riverside-county" for c in m.get("cities", [])
    )
    body = f"""
    <article class="prose hero">
      <p class="kicker">Guide · Riverside County, California</p>
      <h1>Appliance repair service-call fees in Riverside County: what local shops publish</h1>
      <p class="lede">Before an appliance tech drives to your house, most will charge a service-call or diagnostic fee. Here are the fees that independent shops in our Riverside County directory publish on their own websites — {len(rows)} shops with a dollar figure, from ${lo} to ${hi} — plus what “waived with repair” means and what California requires a shop to tell you first.</p>
      <p class="note">These are each shop’s own published numbers, copied with the date we read them. They are not our prices, not quotes, and not an average of the market. Fees change; confirm the amount for your address when you call. Last checked: November 23, 2026.</p>

      <h2>Published service-call and diagnostic fees</h2>
      <p>Sorted from the lowest starting fee. Each shop name links to its profile in our directory; the source link goes to the page where the shop states the fee.</p>
      <div class="table-scroll">
      <table>
        <thead><tr><th scope="col">Shop (base)</th><th scope="col">Published fee</th><th scope="col">What the shop says</th><th scope="col">Source</th></tr></thead>
        <tbody>
          {"".join(trs)}
        </tbody>
      </table>
      </div>

      <h3>Shops that waive the fee but do not publish a number</h3>
      <ul>
        {"".join(lis)}
      </ul>

      <h2>What “waived with repair” usually means</h2>
      <p>Most of the shops above use some version of the same policy: you pay the service-call or diagnostic fee only if you decide <em>not</em> to go ahead with the repair. If you approve the repair, the fee is either dropped or credited toward the bill. The wording matters, so read it closely:</p>
      <ul>
        <li><strong>“Waived”</strong> (AV Appliance Repair, NaSh, MMO, MG Service, Solvanta): the fee goes away when the repair is done.</li>
        <li><strong>“Applied to the repair” or “applied toward labor”</strong> (TechPulse, Tim’s Fridge Repair, Quick N’ Easy): the fee counts toward the final bill. Quick N’ Easy, for example, says labor starts at $175 and that figure already includes the service call.</li>
        <li><strong>Priced by distance</strong> (Appliance Showroom in Hemet): the same visit costs $76, $109, or $129 depending on which city you live in. Tim’s Fridge Repair says mileage may be added when travel is over an hour. If you live at the edge of a shop’s area, ask.</li>
      </ul>

      <h2>What California requires (BHGS)</h2>
      <p>Appliance repair dealers in California are regulated by the Bureau of Household Goods and Services (BHGS). Its consumer guide answers the fee question directly:</p>
      <ul>
        <li><strong>Trip charges must be quoted first.</strong> BHGS says a service dealer must quote a trip charge, if any, for each service call before it happens.</li>
        <li><strong>A reasonable diagnostic fee is allowed.</strong> The dealer can charge a reasonable fee to find the problem, and charges for the actual repair work only if you agree to the repairs.</li>
        <li><strong>Written estimate before repairs.</strong> Service dealers must give you a written estimate of the cost, including the total price, before repairs.</li>
      </ul>
      <p><a href="{e(bhgs)}" rel="noopener noreferrer">Source: BHGS, A Consumer Guide to Electronic and Appliance Repair</a>. <a href="{e(law)}" rel="noopener noreferrer">Law: Business and Professions Code section 9844 (PDF)</a>. To confirm a shop is registered, follow our <a href="{e(guide)}">step-by-step BHGS lookup guide</a>.</p>

      <h2>Questions to ask when you book</h2>
      <ol>
        <li>What is the service-call or diagnostic fee to my address (give your ZIP code)?</li>
        <li>Is it waived, or credited toward the repair, if I go ahead? Is there a minimum labor charge?</li>
        <li>Is the fee different for built-in refrigerators, gas appliances, or a second appliance on the same visit?</li>
        <li>Will I get a written estimate before any repair starts?</li>
        <li>What warranty comes with the repair, and does it cover parts, labor, or both?</li>
        <li>What is your BHGS registration number? (Then look it up yourself.)</li>
      </ol>
      <p>Have the brand, model number, and a short description of the problem ready; several shops ask for it, and it helps them bring the right part.</p>

      <h2>Find a tech</h2>
      <p>Browse the <a href="{e(riverside)}">Riverside County directory</a> or go straight to a city: {city_links}. Related: <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair or replace?</a>, <a href="{e(href(page, "/compare/independent-vs-chains/"))}">independent shops vs. chains</a>, and <a href="{e(href(page, PHX_FEES_PATH))}">Phoenix-area service-call fees</a>.</p>

      <p class="note">Run a shop on this list and your fee changed? Or publish a fee we missed? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> and include the URL where the fee is posted.</p>

      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          {"".join(f'<li><a href="{e(url)}" rel="noopener noreferrer">{e(by_slug[slug]["name"])} — fee page</a> (accessed {e(acc)})</li>' for slug, _f, _n, _x, url, acc in rows)}
          {"".join(f'<li><a href="{e(url)}" rel="noopener noreferrer">{e(by_slug[slug]["name"])} — fee policy</a> (accessed 2026-11-23)</li>' for slug, _x, url in no_number)}
          <li><a href="{e(bhgs)}" rel="noopener noreferrer">BHGS — A Consumer Guide to Electronic and Appliance Repair (FAQ on trip charges, diagnostic fees, written estimates)</a> (accessed 2026-11-23)</li>
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"Service-call fees published by {len(rows)} independent Riverside County shops (${lo}–${hi}), "
        "what “waived with repair” means, and BHGS rules. Sourced and dated.",
        155,
    )
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "How much is an appliance repair service call in Riverside County?",
             "acceptedAnswer": {"@type": "Answer", "text": f"Among {len(rows)} independent Riverside County shops in our directory that publish a dollar figure, the published service-call or diagnostic fees ran from ${lo} to ${hi} when we checked in November 2026. Several shops price by distance or appliance type. Confirm the fee for your address when you call."}},
            {"@type": "Question", "name": "What does 'service call waived with repair' mean?",
             "acceptedAnswer": {"@type": "Answer", "text": "You pay the service-call or diagnostic fee only if you decline the repair. If you approve it, the shop either drops the fee or credits it toward the final bill. Ask which one applies and whether there is a minimum labor charge."}},
            {"@type": "Question", "name": "Can a California appliance repair shop charge a trip fee and a diagnostic fee?",
             "acceptedAnswer": {"@type": "Answer", "text": "BHGS says a service dealer must quote any trip charge before the service call, may charge a reasonable diagnostic fee to find the problem, and may charge for the actual repair only if you agree. Dealers must give a written estimate with the total price before repairs."}},
        ],
    })
    crumbs = [("/", "Home"), ("/riverside-county/", "Riverside County"), (FEES_PATH, "Service-call fees")]
    write_page(page, layout(page, "Riverside County Appliance Repair Service-Call Fees", desc, body, "riverside-county", crumbs, extra_head=faq))


PHX_FEES_PATH = "/phoenix/service-call-fees/"


def page_phx_fees() -> None:
    """Phoenix metro: sourced table of shop-published service-call / diagnostic fees."""
    page = "phoenix/service-call-fees/index.html"
    by_slug = {l["slug"]: l for l in LISTINGS}
    acc = "2026-11-24"
    # (slug, fee shown, low number, high number, what the shop says, source url)
    rows = [
        ("promaster-az", "$55–$125", 55, 125,
         "“Diagnostic visit — applies toward your repair.” The same page publishes typical repair ranges: refrigerator $150–$1,100, oven/stovetop $125–$600, washer/dryer $125–$300, and a free second opinion by phone if another company already quoted you. Exact price is quoted on site before work starts.",
         "https://promasteraz.com/phoenix-appliance-repair/"),
        ("robbys-appliance-repair", "$75", 75, 75,
         "“The service fee is $75, and waived if you get repairs done.” Every visit includes a diagnosis and repair options.",
         "https://www.robbysappliancerepair.com/"),
        ("high-desert-appliance-repair", "$89", 89, 89,
         "“$89.00 Diagnosis Fee,” waived when you choose to repair with them. Military, first responder, educator, senior, and repeat-customer discounts must be mentioned before payment is processed.",
         "https://highdesertappliancerepair.com/pricing-discounts/"),
        ("arizona-freeze", "$100", 100, 100,
         "“Service call is $100, which is waived if you proceed with repairs.” You talk directly to the technician who does the repair.",
         "https://azfreeze.com/"),
        ("az-major-appliance", "$100", 100, 100,
         "“We charge a $100 service call, which applies toward the cost of necessary repairs and parts.”",
         "https://azmajor.com/"),
    ]
    rows = [r for r in rows if r[0] in by_slug]
    no_number = [
        ("all-city-appliance-repair", "“Our service call is always free with the repair.”", "https://www.allcityappliancerepairservice.com/"),
        ("valley-services", "Diagnostic fee waived if you go ahead with the repair. The Mesa page says a typical repair is about $250, quoted after the diagnostic (your price may be higher or lower), and offers $25 off when you book online.", "https://www.azvalleyservices.com/appliance-repair-mesa-az/"),
        ("kaelric-appliance-solutions", "Service-call fee waived if you approve the repair; if you decline, you pay only the service-call fee. The site says you will know the fee before the appointment is confirmed.", "https://www.kappliancesolutions.com/"),
        ("jazz-appliance-repair", "A service charge applies for travel and diagnosis, and is waived if you go ahead with the complete repair (parts and labor). Free advice by phone first.", "https://jazzappliancerepair.com/home-appliance-repair/about-us/"),
        ("lux-appliance-care", "Charges a service-call fee, applied to the repair cost if you proceed.", "https://luxappliancecare.com/"),
        ("hometech-appliance-repair", "Asks you to discuss the diagnosis charge, proposed repair, and warranty with the owner (Joe) before arranging service.", "https://hometechappliancerepair.com/"),
    ]
    no_number = [r for r in no_number if r[0] in by_slug]
    lo = min(r[2] for r in rows)
    hi = max(r[3] for r in rows)
    roc_guide = "https://roc.az.gov/before-hire"
    roc_search = next((m.get("licenseSearchUrl") for m in cities if m.get("slug") == "phoenix"), None) or "https://azroc.my.site.com/AZRoc/s/contractor-search"

    def base(l: dict) -> str:
        city = (l.get("address") or {}).get("city")
        return city or "Phoenix metro"

    trs = []
    for slug, fee, _lo, _hi, note, url in rows:
        l = by_slug[slug]
        trs.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">{e(base(l))}</span></th>'
            f'<td><strong>{e(fee)}</strong></td><td>{e(note)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {acc}</span></td></tr>'
        )
    lis = []
    for slug, note, url in no_number:
        l = by_slug[slug]
        lis.append(
            f'<li><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a> ({e(base(l))}): {e(note)} '
            f'<a href="{e(url)}" rel="noopener noreferrer">Source</a> (accessed {acc}).</li>'
        )
    phx = href(page, "/phoenix/")
    city_links = ", ".join(
        f'<a href="{e(href(page, "/phoenix/" + c["slug"] + "/"))}">{e(c["name"])}</a>'
        for m in cities if m.get("slug") == "phoenix" for c in m.get("cities", [])
    )
    body = f"""
    <article class="prose hero">
      <p class="kicker">Guide · Phoenix metro, Arizona</p>
      <h1>Appliance repair service-call fees in the Phoenix area: what local shops publish</h1>
      <p class="lede">Most Valley appliance techs charge a service-call or diagnostic fee to come out and find the problem. Here are the fees that independent shops in our Phoenix directory publish on their own websites — {len(rows)} shops with a dollar figure, from ${lo} to ${hi} — plus {len(no_number)} more that explain their fee policy without a number, and what to ask before you book.</p>
      <p class="note">These are each shop’s own published numbers, copied with the date we read them. They are not our prices, not quotes, and not a market average. Fees change; confirm the amount for your address when you call. Last checked: November 24, 2026.</p>

      <h2>Published service-call and diagnostic fees</h2>
      <p>Sorted from the lowest starting fee. Each shop name links to its profile in our directory; the source link goes to the page where the shop states the fee.</p>
      <div class="table-scroll">
      <table>
        <thead><tr><th scope="col">Shop (base)</th><th scope="col">Published fee</th><th scope="col">What the shop says</th><th scope="col">Source</th></tr></thead>
        <tbody>
          {"".join(trs)}
        </tbody>
      </table>
      </div>

      <h3>Shops that explain the fee but do not publish a number</h3>
      <ul>
        {"".join(lis)}
      </ul>

      <h2>“Waived” vs. “applied toward the repair”</h2>
      <p>Almost every shop above uses one of two policies. They sound alike but can produce different bills, so ask which one you are getting:</p>
      <ul>
        <li><strong>Waived with repair</strong> (Robby’s, High Desert, Arizona Freeze, All City, Valley Services, Kaelric, Jazz): if you approve the repair, the visit fee disappears. If you decline, you pay only the fee.</li>
        <li><strong>Applied toward the repair</strong> (ProMaster AZ, AZ Major, Lux): the fee is credited to the final bill. The total can be the same as “waived” — or not, if the shop also has a minimum labor charge. Ask.</li>
        <li><strong>A range instead of one number</strong> (ProMaster AZ, $55–$125): the visit fee depends on the job. Ask for the figure for your appliance and ZIP code before the tech is dispatched.</li>
        <li><strong>Discounts have conditions</strong>: High Desert says discounts must be mentioned before payment is processed; Valley Services’ $25 off applies to online booking. Mention them up front.</li>
      </ul>

      <h2>What the published repair figures look like</h2>
      <p>Only two shops in our Phoenix directory publish repair-cost figures beyond the visit fee, and both are clearly labeled as typical, not quotes:</p>
      <ul>
        <li><strong>ProMaster AZ</strong> lists typical ranges of $150–$1,100 for refrigerator repair, $125–$600 for oven or stovetop repair, and $125–$300 for washer or dryer repair.</li>
        <li><strong>Valley Services</strong> says a typical repair is about $250, quoted after the diagnostic.</li>
      </ul>
      <p>That is a small sample. Use it to sanity-check a quote, not as a price list — and if a repair quote is a large share of the cost of a new machine, read <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair or replace?</a> first.</p>

      <h2>Arizona: who to check, and the out-of-state phone number problem</h2>
      <p>Arizona does not have an appliance-repair registration like California’s BHGS that we could find. Some Valley shops also do HVAC or other contracting work and hold a license from the Arizona Registrar of Contractors (ROC), which you can look up in the <a href="{e(roc_search)}" rel="noopener noreferrer">ROC contractor search</a> (<a href="{e(href(page, "/guides/check-arizona-roc-license/"))}">step-by-step guide, and when a license is required</a>). The ROC’s “Before You Hire a Contractor” page has two warnings that apply to booking any home repair:</p>
      <ul>
        <li><strong>The local number may not be local.</strong> The ROC warns that the local phone number you think you are calling may be answered by a telemarketer in another state. Every shop on this page publishes its own number on its own website, and click-to-call on our profiles goes to that number.</li>
        <li><strong>Get the price in writing and do not pay in cash.</strong> The ROC advises written estimates, checks or payments made to the company named on the paperwork, and never letting payments get ahead of the work.</li>
      </ul>
      <p><a href="{e(roc_guide)}" rel="noopener noreferrer">Source: Arizona Registrar of Contractors, Before You Hire a Contractor</a>.</p>

      <h2>Questions to ask when you book</h2>
      <ol>
        <li>What is the service-call or diagnostic fee to my address (give your ZIP code)?</li>
        <li>Is it waived, or credited toward the repair, if I go ahead? Is there a minimum labor charge?</li>
        <li>Is the fee different for built-in refrigerators, gas appliances, or a second appliance on the same visit?</li>
        <li>Will I get the repair price before any work starts?</li>
        <li>What warranty comes with the repair — parts, labor, or both, and for how long?</li>
        <li>Is the appliance still under the manufacturer’s warranty? If so, call the manufacturer first; an independent shop’s visit fee is usually not covered.</li>
      </ol>
      <p>Have the brand, model number, and a short description of the problem ready; it helps the shop quote accurately and bring the right part.</p>

      <h2>Find a tech</h2>
      <p>Browse the <a href="{e(phx)}">Phoenix-metro directory</a> or go straight to a city: {city_links}. Riverside County, California readers: see <a href="{e(href(page, FEES_PATH))}">Riverside County service-call fees</a>, which also covers California’s BHGS rules on trip charges. Related: <a href="{e(href(page, "/compare/independent-vs-chains/"))}">independent shops vs. chains</a>.</p>

      <p class="note">Run a shop on this list and your fee changed? Or publish a fee we missed? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> and include the URL where the fee is posted.</p>

      {aff_program_unit(page, "choicehomewarranty")}
      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          {"".join(f'<li><a href="{e(url)}" rel="noopener noreferrer">{e(by_slug[slug]["name"])} — fee page</a> (accessed {acc})</li>' for slug, _f, _a, _b, _x, url in rows)}
          {"".join(f'<li><a href="{e(url)}" rel="noopener noreferrer">{e(by_slug[slug]["name"])} — fee policy</a> (accessed {acc})</li>' for slug, _x, url in no_number)}
          <li><a href="{e(roc_guide)}" rel="noopener noreferrer">Arizona Registrar of Contractors — Before You Hire a Contractor</a> (accessed {acc})</li>
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"Service-call fees published by {len(rows)} independent Phoenix-area shops (${lo}–${hi}), plus {len(no_number)} fee policies, and what “waived” means. Sourced and dated.",
        155,
    )
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "How much is an appliance repair service call in Phoenix?",
             "acceptedAnswer": {"@type": "Answer", "text": f"Among {len(rows)} independent Phoenix-area shops in our directory that publish a dollar figure, the published service-call or diagnostic fees ran from ${lo} to ${hi} when we checked on November 24, 2026. Confirm the fee for your address when you call."}},
            {"@type": "Question", "name": "Is the service-call fee waived if I get the repair?",
             "acceptedAnswer": {"@type": "Answer", "text": "At most shops we list, yes: the fee is either waived or credited toward the repair if you go ahead. Ask which one applies and whether there is a minimum labor charge."}},
            {"@type": "Question", "name": "What does a typical appliance repair cost in Phoenix?",
             "acceptedAnswer": {"@type": "Answer", "text": "Few shops publish this. ProMaster AZ lists typical ranges of $150–$1,100 for refrigerators, $125–$600 for ovens or stovetops, and $125–$300 for washers or dryers; Valley Services says a typical repair is about $250. These are the shops' own figures, not quotes."}},
        ],
    })
    crumbs = [("/", "Home"), ("/phoenix/", "Phoenix"), (PHX_FEES_PATH, "Service-call fees")]
    write_page(page, layout(page, "Phoenix Appliance Repair Service-Call Fees (Local)", desc, body, "phoenix", crumbs, extra_head=faq))


LEADMILL_PATH = "/guides/spot-a-lead-mill-repair-site/"


def page_leadmill_guide() -> None:
    """Riverside County first: checklist for telling a local shop from a lead-generation site."""
    page = "guides/spot-a-lead-mill-repair-site/index.html"
    src = {
        "law": "https://www.bhgs.dca.ca.gov/laws/ear_law_book-effective_1-1-24_with_links.pdf",
        "search": "https://search.dca.ca.gov/",
        "complaint": "https://www.bhgs.dca.ca.gov/consumers/complaint.html",
        "ecfr": "https://www.ecfr.gov/current/title-16/chapter-I/subchapter-D/part-465",
        "fr": "https://www.federalregister.gov/documents/2024/08/22/2024-18519/trade-regulation-rule-on-the-use-of-consumer-reviews-and-testimonials",
        "bbb": "https://www.bbb.org/article/news-releases/20282-scam-alert-fridge-broken-be-careful-when-calling-for-repairs",
        "nanpa": "https://www.nanpa.com/sites/default/files/planning_letters/PL-381.pdf",
        "cpuc": "https://docs.cpuc.ca.gov/PUBLISHED/NEWS_RELEASE/108284.htm",
        "wiki951": "https://en.wikipedia.org/wiki/Area_code_951",
    }

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    rc = [l for l in listings_for_metro("riverside-county")]
    rc_total = len(rc)
    build_date = f"{date.today():%B} {date.today().day}, {date.today().year}"
    rc_with_number = sum(1 for l in rc if l.get("license"))
    rc_with_street = sum(1 for l in rc if (l.get("address") or {}).get("street"))
    riverside = href(page, "/riverside-county/")
    bhgs = href(page, BHGS_GUIDE_PATH)
    fees = href(page, FEES_PATH)
    compare = href(page, "/compare/independent-vs-chains/")
    about = href(page, "/about/")
    metro = next((m for m in live_metros() if m["slug"] == "riverside-county"), None)
    city_links = ""
    if metro:
        city_links = ", ".join(
            f'<a href="{e(href(page, "/riverside-county/" + c["slug"] + "/"))}">{e(c["name"])}</a>'
            for c in metro.get("cities", [])
        )
    body = f"""
    <article class="prose hero">
      <p class="kicker">Guide · California · Riverside County</p>
      <h1>How to tell a real local appliance repair shop from a lead-generation site</h1>
      <p class="lede">Search “appliance repair Temecula” or “fridge repair Hemet” and many results are not repair shops at all. They are websites built to look local that pass your call or form to whoever is paying for leads. This checklist shows what to look for before you book, using California’s own rules for appliance repair advertising. Every rule links to the official source.</p>
      <p class="note">This is a plain-language summary, not legal advice, and it does not name any business. A site that fails one check is not automatically a scam, and a site that passes every check can still do poor work. Use the checks to decide what to ask. Last checked: November 25, 2026.</p>

      <h2>What a “lead mill” is</h2>
      <p>We use “lead mill” for a website or phone line that presents itself as a local repair shop but mainly collects requests and sends them on to other companies. You often cannot tell who will show up, what they charge, or who stands behind the repair until a stranger is at your door.</p>
      <p>California treats that middle step as part of the repair business. Under the BHGS regulations, a person who “accepts requests for repair” and “transmits such requests for repair” to another service dealer is deemed a service dealer (California Code of Regulations, title 16, section 2711(d)). So is anyone who advertises appliance repair by any method that leads you to believe they do the repair (section 2711(a)). Service dealers must hold a current BHGS registration (Business and Professions Code section 9840). {a("law", "Source: BHGS law book, 2024 edition (PDF)")}.</p>

      <h2>Patterns we ran into while building this directory</h2>
      <p>Between November 18 and November 25, 2026, we checked dozens of Riverside County repair websites before choosing which to list. These are patterns we saw on sites we left out. We describe the pattern, not the businesses:</p>
      <ul>
        <li><strong>One template, many towns.</strong> Several sites with different city names in the domain (Hemet, San Jacinto, Perris) used the same layout and the same “family-owned, founded over a decade ago” story, with phone numbers that differed only in the last digits.</li>
        <li><strong>A “local branch” with an out-of-area number.</strong> A page headed with a Riverside County city, but a contact page that switched to a San Diego County area code and no street address.</li>
        <li><strong>A city name as the business name.</strong> “{{City}} Appliance Repair Techs”-style sites repeated across many towns, with county-wide city lists and no named owner.</li>
        <li><strong>Map listings that say “Open 24 hours”</strong> and link to a website named after the city rather than the business.</li>
      </ul>
      <p>None of these is proof on its own. Real shops use templates, cell phones travel with their owners, and some small shops have no website at all. But when several show up together, slow down and ask the questions below.</p>

      <h2>The checklist</h2>
      <ol>
        <li><strong>Is there a real business name and address?</strong> California says appliance repair advertising is untrue or misleading if it fails to include the firm name and address of the business as shown on its BHGS registration certificate, and its business telephone number (16 CCR section 2751(a)). If a site shows only a city name and a phone number, ask for the business’s legal name and address, then look it up.</li>
        <li><strong>Does the name match a current BHGS registration?</strong> Search the {a("search", "DCA License Search")} by business name, owner name, or number. Our <a href="{e(bhgs)}">step-by-step BHGS lookup guide</a> shows how. The registration number must appear on your invoice and on any claim receipt if the shop takes your appliance away (16 CCR sections 2721 and 2725). Many real shops do not print it on their websites: as of {build_date}, {rc_with_number} of the {rc_total} Riverside County shops in our directory publish a registration or license number on their own site, and {rc_with_street} publish a street address. A missing number on a website is a reason to ask, not a verdict.</li>
        <li><strong>Does the phone number fit the area?</strong> Western Riverside County — Riverside, Corona, Moreno Valley, Perris, Menifee, Hemet, San Jacinto, Lake Elsinore, Murrieta, Temecula — is area code 951 ({a("wiki951", "area code 951")}). The Coachella Valley is in the 760 area, with 442 as an overlay for the same region ({a("nanpa", "NANPA planning letter PL-381")}; {a("cpuc", "CPUC")}). A different area code is common for cell phones, so do not rule a shop out for it. Do ask, “Where is your shop based, and who will come to my house?”</li>
        <li><strong>Is “24/7” real?</strong> Under 16 CCR section 2751(f), terms like “24 hour” or “Day and Night” may be used only if service is actually available at any hour. An answering service that takes messages to schedule a visit later does not count. If a site says 24/7, ask when a technician could actually be at your house.</li>
        <li><strong>Is “factory authorized” or “certified” backed up?</strong> Section 2751(g) bars implying a tech is “Factory Trained,” “Factory Authorized,” “Licensed,” “Certified,” or similar unless it is true and not misleading. Ask which manufacturer authorized them. If your appliance is still under the maker’s warranty, call the number in your owner’s manual or on the maker’s own website instead of a search ad.</li>
        <li><strong>Are “free” and “guaranteed” spelled out?</strong> “Free” is not allowed unless the service is actually free or the conditions are clearly stated (section 2751(e)). A “guarantee” must state its time, parts, and labor terms and who the guarantor is (section 2751(b)).</li>
        <li><strong>Will they quote the visit before they come?</strong> The service dealer must quote the service-call charge, and the diagnostic fee if there is one, before the service call (16 CCR section 2752), and give you a written estimate before doing the repair (Business and Professions Code section 9844). See what <a href="{e(fees)}">Riverside County shops publish for service calls</a>.</li>
        <li><strong>Can you trust the reviews?</strong> Since October 21, 2024, a federal rule bars businesses from writing or buying fake reviews and from claiming that a review website they control gives independent opinions (16 CFR sections 465.2 and 465.6). Reviews still are not proof. Look for detail about a specific repair, compare more than one site, and remember that a page of perfect quotes on the company’s own website is marketing. {a("ecfr", "Source: 16 CFR Part 465")}; {a("fr", "Federal Register, Aug. 22, 2024")}.</li>
      </ol>

      <h2>A related trap: fake “customer service” numbers</h2>
      <p>The Better Business Bureau has warned about a scam where people search for a manufacturer’s or warranty company’s phone number, call a top search result, and pay a fee up front for “next-day service” — then no one shows up, and the number later claims to have no record. Its advice: get the number from the manufacturer’s official website or your warranty paperwork, learn how your warranty handles repairs when you buy, and pay by credit card, which you can dispute, rather than wire transfer or prepaid debit card. {a("bbb", "Source: BBB Scam Alert, July 12, 2019")}.</p>

      <h2>Questions to ask on the first call</h2>
      <ul>
        <li>What is the name of your business, and where are you based?</li>
        <li>Will someone from your company come out, or do you send the job to another company?</li>
        <li>What is your BHGS registration number? (Then look it up.)</li>
        <li>What is the service-call or diagnostic fee, and is it waived or applied if I approve the repair?</li>
        <li>Will I get a written estimate before you start, and what warranty comes with the repair?</li>
      </ul>
      <p>A real local shop can usually answer all five in a minute. If the person on the phone cannot tell you who will come, that tells you something too.</p>

      <h2>If something already went wrong</h2>
      <p>BHGS takes complaints about appliance repair and installation. Write to the business first, keep your estimates and invoices, and then file with BHGS online or by mail. BHGS says it cannot guarantee a refund or force a settlement. {a("complaint", "Source: BHGS File a Complaint")}. Our <a href="{e(bhgs)}">BHGS guide</a> covers the steps.</p>

      <h2>How we screen this directory</h2>
      <p>We do not list national franchises or lead-generation sites. Every shop on our <a href="{e(riverside)}">Riverside County pages</a> is sourced from its own website or another public record, with the source link and the date we checked it on its profile. When a shop publishes a registration number, we show it as the shop’s claim and link to the state search. We do not invent ratings, reviews, or prices. More on <a href="{e(about)}">how we work</a>, and how calling a shop differs from a <a href="{e(compare)}">lead marketplace or chain</a>.</p>

      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("law", "BHGS — Electronic and Appliance Repair Dealer Registration Law and Regulations, 2024 edition (PDF)")}: B&amp;P Code §§ 9840, 9844; 16 CCR §§ 2711, 2721, 2725, 2751, 2752 (accessed 2026-11-25)</li>
          <li>{a("search", "DCA License Search")} (accessed 2026-11-25)</li>
          <li>{a("complaint", "BHGS — File a Complaint")} (accessed 2026-11-19)</li>
          <li>{a("ecfr", "eCFR — 16 CFR Part 465, Rule on the Use of Consumer Reviews and Testimonials")} (§§ 465.2, 465.6) and the {a("fr", "Federal Register final rule, effective October 21, 2024")} (accessed 2026-11-25)</li>
          <li>{a("bbb", "BBB Scam Alert: Fridge broken? Be careful when calling for repairs (July 12, 2019)")} (accessed 2026-11-25)</li>
          <li>{a("nanpa", "NANPA Planning Letter PL-381: NPA 442 to overlay NPA 760")}, {a("cpuc", "CPUC news release on the 760/442 overlay (Oct. 13, 2009)")}, and {a("wiki951", "Wikipedia: Area code 951")} (accessed 2026-11-25)</li>
          <li>Directory counts: our own Riverside County listings data, as built on the date shown in the page footer.</li>
        </ul>
      </section>

      <h2>Find a local tech</h2>
      <p>Browse the <a href="{e(riverside)}">Riverside County directory</a> or go straight to a city: {city_links}. Phoenix readers: the same questions apply; see <a href="{e(href(page, PHX_FEES_PATH))}">Phoenix-area service-call fees</a>.</p>
    </article>
    """
    desc = fit_seo(
        "A checklist for telling a real local appliance repair shop from a lead-generation site: name, address, BHGS registration, 24/7 claims, fees, and reviews.",
        155,
    )
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "What is an appliance repair lead-generation site?",
             "acceptedAnswer": {"@type": "Answer", "text": "A website or phone line that looks like a local repair shop but mainly collects repair requests and passes them to other companies. Under California's BHGS regulations (16 CCR section 2711(d)), a business that accepts repair requests and transmits them to another service dealer is itself treated as a service dealer and must be registered."}},
            {"@type": "Question", "name": "What must a California appliance repair ad include?",
             "acceptedAnswer": {"@type": "Answer", "text": "Under 16 CCR section 2751(a), appliance repair advertising must include the firm name and address as shown on the business's BHGS registration certificate and its business telephone number. Claims such as 24 hour, factory authorized, free, or guaranteed are restricted unless they are true and their terms are stated."}},
            {"@type": "Question", "name": "Does a missing registration number on a website mean a shop is not legitimate?",
             "acceptedAnswer": {"@type": "Answer", "text": "No. Many real shops do not print their BHGS number on their websites. The number must appear on invoices and claim receipts. Ask the shop for it and look it up in the DCA License Search before you book."}},
            {"@type": "Question", "name": "Can a 24/7 appliance repair company use an answering service?",
             "acceptedAnswer": {"@type": "Answer", "text": "Under 16 CCR section 2751(f), terms like 24 hour may be used only if service is actually available at any time of day or night. An answering service that relays messages to schedule a later visit is not enough."}},
        ],
    })
    crumbs = [("/", "Home"), ("/riverside-county/", "Riverside County"), (LEADMILL_PATH, "Spot a lead-generation site")]
    write_page(page, layout(page, "How to Spot a Lead-Mill Appliance Repair Website", desc, body, "guides", crumbs, extra_head=faq))


def page_fridge_cv_guide() -> None:
    """Riverside County (Coachella Valley): refrigerator stopped cooling in desert heat — what to do first, then who to call."""
    page = "guides/refrigerator-not-cooling-coachella-valley/index.html"
    accessed = "2026-11-29"
    src = {
        "fsis": "https://www.fsis.usda.gov/food-safety/safe-food-handling-and-preparation/food-safety-basics/refrigeration",
        "outage": "https://www.foodsafety.gov/food-safety-charts/food-safety-during-power-outage",
        "noaa": "https://www.ncei.noaa.gov/access/services/data/v1?dataTypes=MLY-TMAX-NORMAL&dataset=normals-monthly-1991-2020&format=pdf&stations=USW00093138",
        "wp_cool": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/All_Refrigerator/Operation/Temperature_Concerns/Not_Cooling",
        "wp_loc": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Product_Info/Installation_Support/What_is_the_Proper_Location_and_Environment_for_a_Refrigerator",
        "wp_vents": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Product_Info/Tips_and_Tricks/How_to_Check_the_Air_Vents_for_Blockage_-_Ensuring_Proper_Air_Flow",
        "frigidaire": "https://frigidaire.bynder.com/asset/f656a666-19e4-4d00-9a21-db9971b9098e/A28483801en-pdf.pdf",
        "epa608": "https://www.epa.gov/section608/section-608-technician-certification-requirements",
        "epasales": "https://www.epa.gov/section608/refrigerant-sales-restriction",
        "bhgs": "https://www.bhgs.dca.ca.gov/consumers/ear.html",
    }

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    def base(l: dict) -> str:
        return (l.get("address") or {}).get("city") or ""

    shops = [l for l in listings_for_metro("riverside-county")
             if base(l) in COACHELLA_AREAS and "refrigerator" in l.get("appliances", [])]
    if not shops:
        return
    # What each shop's own site says about urgent / same-day visits and hours (re-checked on `accessed`).
    urgent = {
        "solvanta-home-services": ("Mon–Sun 7:00 a.m.–10:00 p.m.", "Homepage advertises “Same-Day Appliance Repair” for urgent problems and a $0 service call with a completed repair.", "https://www.solvanta-appliancerepair.com/"),
        "precision-appliance-repair": ("Every day 7:00 a.m.–9:00 p.m. (site footer)", "Palm Springs page says it strives to provide same-day repair whenever possible.", "https://www.precision-appliance-repair.com/service-areas/appliance-repair-palm-springs"),
        "quick-n-easy-appliance": ("Mon–Fri 8:00 a.m.–6:00 p.m.; Sat 9:00 a.m.–5:00 p.m.; Sun closed", "FAQ says a same-day emergency call is available and that the service fee for it is higher than the regular one.", "https://www.quickneasy.net/"),
        "synergy-appliance-repair": ("Mon–Fri 8:00 a.m.–6:00 p.m.; Sat 9:00 a.m.–4:00 p.m.; Sun closed", "Site header says “Same-day appliance repair.”", "https://synergyservice.co/about"),
        "all-valley-appliances": ("Mon–Fri 7:30 a.m.–4:30 p.m. in one place, 8:00 a.m.–5:00 p.m. in another; Sat 8:00 a.m.–12:00 p.m.; Sun closed", "Homepage says same-day service “in most cases” and a free house call with any repair.", "https://www.allvalleyappliances.com/"),
        "desertech-appliance-service": ("Office 8:00 a.m.–4:00 p.m.; service hours start at 8:00 a.m. and vary with the time of year", "No same-day claim on the homepage we opened; says techs carry common parts.", "https://desertech.net/"),
        "master-tech-mechanical": ("Mon–Fri 8:30 a.m.–5:00 p.m.; Sat 8:30 a.m.–12:00 p.m.; Sun closed", "No same-day claim on the appliance-repair page we opened; says no work is done unless you approve a written estimate.", "https://www.mastertechca.com/appliance-repair"),
    }
    order = list(urgent.keys())
    shops.sort(key=lambda l: order.index(l["slug"]) if l["slug"] in order else len(order))
    rows = []
    for l in shops:
        hours, note, url = urgent.get(l["slug"], (l.get("hours") or "Not published on the page we opened", "See the profile for what the shop publishes.", l.get("website") or ""))
        src_cell = f'<a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(accessed)}</span>' if url else ""
        rows.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">{e(base(l))}</span></th>'
            f'<td><a href="{e(tel_href(l["phone"]))}">{e(l["phoneDisplay"])}</a></td>'
            f'<td>{e(hours)}</td><td>{e(note)}</td><td>{src_cell}</td></tr>'
        )
    cards = "".join(listing_card(page, l) for l in shops)
    cv = href(page, "/riverside-county/coachella-valley/")
    rc_fridge = href(page, "/riverside-county/refrigerator-repair/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Guide · Coachella Valley · Riverside County, California</p>
      <h1>Refrigerator not cooling in the Coachella Valley? What to do first</h1>
      <p class="lede">When a refrigerator quits in Palm Springs, Palm Desert, or Indio, the clock on your food starts right away. Here is what the USDA says to do with the food, a few checks the manufacturers say you can make yourself, why desert heat matters, and the {len(shops)} Coachella Valley shops in our directory that list refrigerator repair — with the hours and same-day wording each one publishes.</p>
      <p class="note">General information, not a diagnosis. If you smell burning, see sparks, or hear loud electrical buzzing, unplug the refrigerator (or switch off its breaker) and call a technician. Last checked: November 29, 2026.</p>

      <h2>1. Protect the food first</h2>
      <ul>
        <li><strong>Know the safe number: 40 °F.</strong> The USDA says a refrigerator should hold 40 °F or below, and that food held above 40 °F for more than 2 hours should not be eaten. An appliance thermometer on a middle shelf tells you where you stand. {a("fsis", "Source: USDA FSIS, Refrigeration &amp; Food Safety")}.</li>
        <li><strong>Keep the doors shut.</strong> In a power outage, the USDA says an unopened refrigerator keeps food safe for about 4 hours, and a full freezer holds a safe temperature for about 48 hours (about 24 hours if half full). A refrigerator that is running but not cooling is not the same as a dead one, but the same rule applies: every opening lets cold out. {a("outage", "Source: FoodSafety.gov")}.</li>
        <li><strong>Move what matters.</strong> If the thermometer is creeping up, put meat, dairy, eggs, and leftovers in a cooler with ice. Frozen food that still has ice crystals, or is at 40 °F or below, can be refrozen, though quality may suffer.</li>
        <li><strong>When in doubt, throw it out.</strong> FoodSafety.gov’s chart lists which foods to discard after more than 2 hours at 40 °F or above (meat, poultry, seafood, soft cheeses, milk, eggs, cooked leftovers, cut fruit) and which can usually be kept (hard cheeses, butter, uncut fruit and vegetables, most condiments). Never taste food to decide.</li>
      </ul>

      <h2>2. Checks you can make in a few minutes</h2>
      <p>These come from Whirlpool’s and Frigidaire’s own help pages and manuals. Your model may differ, so check your owner’s manual.</p>
      <ol>
        <li><strong>Is cooling turned on?</strong> Whirlpool notes that some refrigerators have to be turned back on by hand after a power outage or power surge, and that cooling can be switched off by accident during cleaning. {a("wp_cool", "Whirlpool: Not Cooling")}.</li>
        <li><strong>Check the setting, then give it time.</strong> Controls ship at a middle setting. If you change it, Whirlpool says to wait at least 24 hours before adjusting again. A refrigerator that was just installed also needs about 24 hours to reach temperature.</li>
        <li><strong>Clear the vents inside.</strong> Cold air moves between the freezer and the fresh-food section through vents. Food packed against them can cause warm spots, frost, or freezing in one area and warm shelves in another. {a("wp_vents", "Whirlpool: checking the air vents")}.</li>
        <li><strong>Check the door seal.</strong> Make sure a bin, shelf, or package is not holding a door slightly open.</li>
        <li><strong>Clear the grille at the bottom front.</strong> Frigidaire’s manual says not to block the toe grille, because enough air flow is essential for the refrigerator to work properly. {a("frigidaire", "Frigidaire use &amp; care manual (PDF)")}.</li>
        <li><strong>Look at the condenser coils.</strong> Whirlpool’s Not Cooling page says coils may need cleaning as often as every other month in a dusty or greasy home or one with pets: unplug the refrigerator, remove the base grille, vacuum with a soft brush, and replace the grille. Some models do not need coil cleaning, and on some only a technician can reach them.</li>
      </ol>

      <h2>3. Why the desert is harder on refrigerators</h2>
      <p>Most of a refrigerator’s job is moving heat out of the box and into the room. The hotter the room, the harder that gets.</p>
      <ul>
        <li><strong>Summer highs here sit near the limit in many manuals.</strong> NOAA’s 1991–2020 climate normals for Palm Springs Regional Airport put the average daily high at 103.6 °F in June, 108.6 °F in July, 108.1 °F in August, and 101.8 °F in September, with about 115 days a year reaching 100 °F. {a("noaa", "Source: NOAA NCEI monthly normals (PDF)")}.</li>
        <li><strong>Manufacturers name a temperature range.</strong> Whirlpool says its full-size refrigerators are meant for a location between 55 °F and 110 °F, and that the best range for performance and electricity use is 60–90 °F. Frigidaire’s manual says not to install where the temperature will rise above 110 °F, because the compressor will not be able to keep proper temperatures inside. {a("wp_loc", "Whirlpool: proper location")}; {a("frigidaire", "Frigidaire manual")}.</li>
        <li><strong>Garage refrigerators.</strong> Whirlpool says garages often fall outside the right range, that summer garage heat can overwork the cooling system, and that unless the space is insulated and climate-controlled, it does not recommend a garage for a standard refrigerator. If your second refrigerator lives in the garage and struggles every July, it may not be broken — it may be working outside the range it was built for. Your manual will say whether your model is rated for a garage.</li>
        <li><strong>Heat sources and sun.</strong> Both brands say to keep a refrigerator away from ovens and other heat sources, and Frigidaire adds direct sunlight. In a kitchen with west-facing windows, that is worth a look.</li>
      </ul>

      <h2>4. When to stop and call a technician</h2>
      <ul>
        <li>The checks above did not help and the thermometer keeps rising, or both the freezer and the fresh-food section are warm.</li>
        <li>You hear unusual clicking, buzzing, or no fan or compressor sound at all, or the refrigerator runs constantly without getting cold.</li>
        <li><strong>A tech says it needs refrigerant.</strong> That is sealed-system work. Under the Clean Air Act Section 608 rules, anyone who adds or removes refrigerant from a small appliance such as a household refrigerator must hold EPA Section 608 certification (Type I or Universal), and refrigerant for this equipment can only be sold to certified technicians or their employers. It is fair to ask the tech about their certification. {a("epa608", "EPA: Section 608 certification")}; {a("epasales", "EPA: refrigerant sales restriction")}.</li>
        <li><strong>Still under warranty?</strong> Call the manufacturer or the store first, so you do not pay for a repair that should have been covered. Sub-Zero owners: see our <a href="{e(href(page, RC_SUBZERO_PATH))}">Sub-Zero and Wolf page for Riverside County</a> for what the factory warranty requires.</li>
      </ul>
      <p>In California, appliance repair dealers must be registered with the Bureau of Household Goods and Services, and the BHGS consumer guide says the shop must give you a written estimate, including the total price, before repairs. {a("bhgs", "BHGS consumer guide")}. Ask for the registration number and <a href="{e(href(page, BHGS_GUIDE_PATH))}">look it up</a>. If the first result you find for “fridge repair Palm Desert” has no business name or address, read our checklist for <a href="{e(href(page, LEADMILL_PATH))}">spotting a lead-generation site</a> before you call.</p>

      <h2>5. Coachella Valley shops that list refrigerator repair ({len(shops)})</h2>
      <p>Every shop below is in our directory, is based in the Coachella Valley by the address or city on its own site, and names refrigerators among the appliances it repairs. Hours and same-day wording are copied from each shop’s website on the date shown. “Same-day” on a website is a claim, not a promise from us — in July, ask when the soonest visit really is. This list is not ranked.</p>
      <div class="table-scroll">
      <table>
        <thead><tr><th scope="col">Shop (base)</th><th scope="col">Phone</th><th scope="col">Published hours</th><th scope="col">What the site says about urgent visits</th><th scope="col">Source</th></tr></thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
      </div>
      <div class="grid grid-2">{cards}</div>
      <p>Some of these shops publish a service-call fee or say the fee is waived when you go ahead with the repair. Compare them on our <a href="{e(href(page, FEES_PATH))}">Riverside County service-call fees</a> page. More shops: the <a href="{e(cv)}">Coachella Valley directory page</a> and <a href="{e(rc_fridge)}">refrigerator repair across Riverside County</a>. Deciding whether to fix an older unit at all? See <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair or replace?</a></p>
      <p class="note">Run a Coachella Valley shop that repairs refrigerators and is not here? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a>.</p>
    </article>
    {aff_box(page, "parts-common")}
    <article class="prose">
      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("fsis", "USDA FSIS — Refrigeration &amp; Food Safety")} (accessed {accessed})</li>
          <li>{a("outage", "FoodSafety.gov — Food Safety During Power Outage")} (accessed {accessed})</li>
          <li>{a("noaa", "NOAA NCEI — 1991–2020 monthly normals, Palm Springs Regional Airport (USW00093138), PDF")} (accessed {accessed})</li>
          <li>{a("wp_cool", "Whirlpool Product Help — Not Cooling (refrigerators)")} (accessed {accessed})</li>
          <li>{a("wp_loc", "Whirlpool Product Help — Proper location and environment for a refrigerator")} (accessed {accessed})</li>
          <li>{a("wp_vents", "Whirlpool Product Help — How to check the air vents for blockage")} (accessed {accessed})</li>
          <li>{a("frigidaire", "Frigidaire refrigerator use &amp; care manual A28483801 (May 2024, PDF)")} (accessed {accessed})</li>
          <li>{a("epa608", "U.S. EPA — Section 608 Technician Certification Requirements")} and {a("epasales", "Refrigerant Sales Restriction")} (accessed {accessed})</li>
          <li>{a("bhgs", "BHGS — A Consumer Guide to Electronic and Appliance Repair")} (accessed 2026-11-23)</li>
          {"".join(f'<li><a href="{e(urgent[l["slug"]][2])}" rel="noopener noreferrer">{e(l["name"])} — hours and service wording</a> (accessed {accessed})</li>' for l in shops if l["slug"] in urgent)}
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"Refrigerator stopped cooling in Palm Springs, Palm Desert, or Indio? Food-safety steps, desert-heat notes, and {len(shops)} local shops with published hours.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Coachella Valley appliance shops that list refrigerator repair",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": absolute_url(listing_url(l))}
            for i, l in enumerate(shops)
        ],
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "How long is food safe if my refrigerator stops cooling?",
             "acceptedAnswer": {"@type": "Answer", "text": "The USDA says refrigerated food held above 40 °F for more than 2 hours should not be eaten, and that during a power outage an unopened refrigerator keeps food safe for about 4 hours. Keep the doors closed, check with an appliance thermometer, and move perishables to a cooler with ice if the temperature is rising."}},
            {"@type": "Question", "name": "Can Coachella Valley heat stop a refrigerator from cooling?",
             "acceptedAnswer": {"@type": "Answer", "text": "It can make it harder. NOAA's 1991-2020 normals put the average July high at Palm Springs Regional Airport at 108.6 °F. Whirlpool says its full-size refrigerators are meant for locations between 55 °F and 110 °F, and Frigidaire says not to install where the temperature rises above 110 °F. Whirlpool does not recommend a garage for a standard refrigerator unless the space is insulated and climate-controlled."}},
            {"@type": "Question", "name": "Who is allowed to add refrigerant to a home refrigerator?",
             "acceptedAnswer": {"@type": "Answer", "text": "Under EPA Section 608 rules, technicians who add or remove refrigerant from small appliances such as household refrigerators must be certified (Type I or Universal), and refrigerant for this equipment may only be sold to certified technicians or their employers."}},
        ],
    })
    crumbs = [("/", "Home"), ("/riverside-county/", "Riverside County"), ("/riverside-county/coachella-valley/", "Coachella Valley"), (FRIDGE_CV_PATH, "Refrigerator not cooling")]
    write_page(page, layout(page, "Refrigerator Not Cooling in the Coachella Valley?",
                            desc, body, "guides", crumbs, extra_head=schema + faq))


HEMET_FRIDGE_PATH = "/riverside-county/hemet/refrigerator-repair/"


def page_hemet_fridge() -> None:
    """Riverside County city + appliance page: refrigerator repair in Hemet (shops re-checked on `accessed`)."""
    page = "riverside-county/hemet/refrigerator-repair/index.html"
    accessed = "2026-12-01"
    src = {
        "fsis": "https://www.fsis.usda.gov/food-safety/safe-food-handling-and-preparation/food-safety-basics/refrigeration",
        "outage": "https://www.foodsafety.gov/food-safety-charts/food-safety-during-power-outage",
        "sce_area": "https://newsroom.edison.com/internal_redirect/cms.ipressroom.com.s3.amazonaws.com/166/files/20193/SCE%20Service%20Area%20Fact%20Sheet_Ver2_04252019.pdf",
        "sce_out": "https://www.sce.com/outages-safety/outage-center/check-outage-status",
        "noaa": "https://www.ncei.noaa.gov/access/services/data/v1?dataTypes=MLY-TMAX-NORMAL,MLY-TMIN-NORMAL&dataset=normals-monthly-1991-2020&format=pdf&stations=USC00043896",
        "wp_cool": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/All_Refrigerator/Operation/Temperature_Concerns/Not_Cooling",
        "wp_loc": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Product_Info/Installation_Support/What_is_the_Proper_Location_and_Environment_for_a_Refrigerator",
        "epa608": "https://www.epa.gov/section608/section-608-technician-certification-requirements",
        "epasales": "https://www.epa.gov/section608/refrigerant-sales-restriction",
        "bhgs": "https://www.bhgs.dca.ca.gov/consumers/ear.html",
    }

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    # Only shops re-checked tonight on their own sites. Each value: what the site says about
    # refrigerators, the visit fee it publishes, hours, and the source URL we opened.
    checked = {
        "appliance-showroom-hemet": (
            "In-house service department; its service page lists refrigerators and freezers, in- and out-of-warranty repairs, and a parts department.",
            "$76 service call for Hemet, San Jacinto, and Valle Vista on its published rate list; basic labor is listed as the initial visit plus $99.",
            "Store: Mon–Fri 9 a.m.–5 p.m.; Sat 9 a.m.–3 p.m.; Sun closed",
            "https://www.applianceshowroom.com/copy-of-sales",
        ),
        "b-and-b-gas-and-electric": (
            "Refrigerator page lists temperature-control problems, ice makers, leaks, strange noises, compressor failures, door seals, and defrost problems.",
            "No service-call fee on the pages we opened. Lists same-day estimates, service within 1 to 2 days, a 90-day labor warranty, and 10% off for seniors and for military.",
            "Mon–Fri 10 a.m.–6 p.m.; Sat–Sun closed (site footer)",
            "https://www.bandbgasappliance.com/refrigerator-repair",
        ),
        "tims-fridge-repair": (
            "Refrigerator and freezer specialist based in Menifee; Hemet is on its list of cities served, and it says availability depends on the day and location.",
            "$80 residential diagnostic, applied to the final balance if you go ahead. Mileage of $0.55 per mile may apply when travel is over one hour.",
            "Not published on the page we opened",
            "https://chillynow.com/",
        ),
        "izzy-5-star": (
            "Services page lists refrigerator and freezer repair for cooling problems, excess frost, leaks, and unusual noises. Based in Beaumont; its BBB profile lists Hemet as a service area (BBB accessed 2026-11-21).",
            "No fee on the pages we opened. Its homepage says you can text (951) 761-2398 to schedule service.",
            "Not published on the pages we opened",
            "https://www.izzy5star.com/services",
        ),
    }
    rc_metro = next(m for m in live_metros() if m["slug"] == "riverside-county")
    by_slug = {l["slug"]: l for l in listings_for_metro("riverside-county")}
    shops = [by_slug[s] for s in checked if s in by_slug and "refrigerator" in by_slug[s].get("appliances", [])]
    if not shops:
        return

    def base(l: dict) -> str:
        return (l.get("address") or {}).get("city") or ""

    based = [l for l in shops if base(l) == "Hemet"]
    rows = []
    for l in shops:
        what, fee, hours, url = checked[l["slug"]]
        rows.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">Based in {e(base(l))}</span></th>'
            f'<td><a href="{e(tel_href(l["phone"]))}">{e(l["phoneDisplay"])}</a></td>'
            f'<td>{e(what)}</td><td>{e(fee)}</td><td>{e(hours)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(accessed)}</span></td></tr>'
        )
    cards = "".join(listing_card(page, l) for l in shops)
    hemet = href(page, "/riverside-county/hemet/")
    sj = href(page, "/riverside-county/san-jacinto/")
    rc_fridge = href(page, "/riverside-county/refrigerator-repair/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Hemet · San Jacinto Valley · Riverside County, California</p>
      <h1>Refrigerator repair in Hemet, CA</h1>
      <p class="lede">A refrigerator that quits in Hemet puts your groceries on a clock. This page covers what to do with the food first, how to tell a power problem from a broken refrigerator, why a garage refrigerator can act up in a Hemet winter, and the {len(shops)} shops in our directory that list refrigerator repair and name Hemet — {len(based)} of them based in town — with the fees and hours each one publishes.</p>
      <p class="note">General information, not a diagnosis. If you smell burning, see sparks, or hear loud electrical buzzing, unplug the refrigerator (or switch off its breaker) and call a technician. Last checked: December 1, 2026.</p>
    </article>
    {sponsor_banner_html(page, "riverside-county")}{registration_html(page, rc_metro)}
    <article class="prose">
      <h2>1. Protect the food first</h2>
      <ul>
        <li><strong>40 °F is the line.</strong> The USDA says a refrigerator should hold 40 °F or below, and food held above 40 °F for more than 2 hours should not be eaten. An appliance thermometer on a middle shelf tells you where you stand. {a("fsis", "Source: USDA FSIS")}.</li>
        <li><strong>Keep the doors shut.</strong> FoodSafety.gov says a refrigerator keeps food safe for up to 4 hours without power if the door stays closed, and a full freezer holds a safe temperature for about 48 hours (about 24 hours if half full). {a("outage", "Source: FoodSafety.gov")}.</li>
        <li><strong>When in doubt, throw it out.</strong> The FoodSafety.gov chart lists what to discard after more than 2 hours at 40 °F or above — meat, poultry, seafood, milk, soft cheeses, eggs, cooked leftovers, cut fruit — and what can usually be kept, such as hard cheeses, butter, and uncut produce. Frozen food that still has ice crystals or is at 40 °F or below can be refrozen. Never taste food to decide.</li>
      </ul>

      <h2>2. Is it the refrigerator or the power?</h2>
      <p>Hemet is in Southern California Edison’s service area. {a("sce_area", "Source: SCE service-area fact sheet (PDF)")}. If the lights are out too, or a neighbor has lost power, check your address on {a("sce_out", "SCE’s outage status page")} before you book a repair. If only the refrigerator is dark, check that it is plugged in and that its breaker has not tripped. If the light is on but it is not cooling, the next two sections apply.</p>

      <h2>3. Garage refrigerator acting up this winter?</h2>
      <p>Many Hemet homes keep a second refrigerator in the garage. Whirlpool says its full-size refrigerators are designed for indoor use, in a location between 55 °F and 110 °F, and that garages often fall outside that range: “in cold weather, low temperatures can alter compressor cycling and cause freezer fluctuations or partial thawing.” Unless the space is insulated and climate-controlled, Whirlpool does not recommend a garage. {a("wp_loc", "Source: Whirlpool, proper location")}.</p>
      <p>NOAA’s 1991–2020 climate normals for the Hemet station put the average overnight low at 43.1 °F in December and 44.2 °F in January — well under 55 °F — and the average daytime high at 95.6 °F in July and 96.7 °F in August. {a("noaa", "Source: NOAA NCEI monthly normals, Hemet (USC00043896)")}. A garage is not the same as outdoor air, but if a garage freezer goes soft on cold nights and recovers by afternoon, the location may be the problem rather than a part. Your owner’s manual says whether your model is rated for a garage; ask that question before paying for a repair.</p>

      <h2>4. Quick checks from Whirlpool’s “Not Cooling” page</h2>
      <p>Your model may differ, so check your owner’s manual. {a("wp_cool", "Source: Whirlpool, Not Cooling")}.</p>
      <ol>
        <li><strong>Controls:</strong> they ship at a middle setting. If you change them, wait at least 24 hours before adjusting again.</li>
        <li><strong>Just installed or just moved?</strong> Allow 24 hours for the freezer to reach temperature, and check that the freezer door seals and no packaging is in the way.</li>
        <li><strong>Air vents:</strong> do not block the vents inside with food packages; blocked vents cause temperature and moisture problems.</li>
        <li><strong>Condenser coils:</strong> in a dusty or greasy home or one with pets, Whirlpool says the coils may need cleaning as often as every other month. Unplug the refrigerator first, remove the base grille, vacuum with a soft brush, and replace the grille.</li>
        <li><strong>Big grocery run or lots of door openings?</strong> It can take several hours for the temperature to settle after adding a lot of warm food.</li>
      </ol>

      <h2>5. Hemet-area shops that list refrigerator repair ({len(shops)})</h2>
      <p>Every shop below is in our directory, names Hemet on a source we opened, and lists refrigerator repair. We re-checked each shop’s own website on December 1, 2026; fees and hours are copied from those pages and can change, so confirm when you call. Hemet-based shops are listed first. Not ranked.</p>
      <div class="table-scroll">
      <table>
        <thead><tr><th scope="col">Shop</th><th scope="col">Phone</th><th scope="col">What the site says about refrigerators</th><th scope="col">Published fee and terms</th><th scope="col">Published hours</th><th scope="col">Source</th></tr></thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
      </div>
    </article>
    <section class="section">
      <div class="grid grid-2">{cards}</div>
    </section>
    <article class="prose">
      <h2>6. Before you book</h2>
      <ul>
        <li><strong>Ask what the visit costs for your address.</strong> Two shops above publish a fee: Appliance Showroom’s $76 Hemet service call and Tim’s Fridge Repair’s $80 diagnostic, which is applied to the repair if you go ahead. Compare more shops on our <a href="{e(href(page, FEES_PATH))}">Riverside County service-call fees</a> page.</li>
        <li><strong>Get the estimate in writing.</strong> The BHGS consumer guide says California service dealers must give you a written estimate, including the total price, before repairs. {a("bhgs", "Source: BHGS consumer guide")}. Ask for the shop’s BHGS registration number and <a href="{e(href(page, BHGS_GUIDE_PATH))}">look it up</a>.</li>
        <li><strong>If a tech says it needs refrigerant,</strong> that is sealed-system work. EPA rules require technicians who add or remove refrigerant from a household refrigerator to hold Section 608 certification (Type I or Universal), and that refrigerant can only be sold to certified technicians or their employers. {a("epa608", "EPA: Section 608 certification")}; {a("epasales", "EPA: refrigerant sales restriction")}.</li>
        <li><strong>Still under warranty?</strong> Call the manufacturer or the store first. Appliance Showroom’s service page says it handles in-warranty and out-of-warranty repairs and asks whether you bought the unit there.</li>
        <li><strong>Searching “fridge repair Hemet”?</strong> Several search results use the same template copy, no street address, and no named owner. Our checklist for <a href="{e(href(page, LEADMILL_PATH))}">spotting a lead-generation site</a> shows what to look for before you call.</li>
      </ul>
      <p>More options: the full <a href="{e(hemet)}">Hemet directory page</a> (washers, dryers, ovens, and more), <a href="{e(sj)}">San Jacinto</a>, and <a href="{e(rc_fridge)}">refrigerator repair across Riverside County</a>. Deciding whether an older refrigerator is worth fixing? See <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair or replace?</a></p>
      <p class="note">Run a Hemet-area shop that repairs refrigerators and is not here? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> or email contact@indieappliancerepair.com.</p>
    </article>
    {aff_box(page, "parts-common")}
    <article class="prose">
      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("fsis", "USDA FSIS — Refrigeration &amp; Food Safety")} (accessed {accessed})</li>
          <li>{a("outage", "FoodSafety.gov — Food Safety During Power Outage")} (accessed {accessed})</li>
          <li>{a("sce_area", "Southern California Edison — service-area fact sheet (PDF; lists Hemet)")} and {a("sce_out", "SCE outage status")} (accessed {accessed})</li>
          <li>{a("noaa", "NOAA NCEI — 1991–2020 monthly normals, Hemet, CA (USC00043896)")} (accessed {accessed})</li>
          <li>{a("wp_loc", "Whirlpool Product Help — Proper location and environment for a refrigerator")} (accessed {accessed})</li>
          <li>{a("wp_cool", "Whirlpool Product Help — Not Cooling (refrigerators)")} (accessed {accessed})</li>
          <li>{a("epa608", "U.S. EPA — Section 608 Technician Certification Requirements")} and {a("epasales", "Refrigerant Sales Restriction")} (accessed {accessed})</li>
          <li>{a("bhgs", "BHGS — A Consumer Guide to Electronic and Appliance Repair")} (accessed {accessed})</li>
          {"".join(f'<li><a href="{e(checked[l["slug"]][3])}" rel="noopener noreferrer">{e(l["name"])} — refrigerator services, fees, and hours</a> (accessed {accessed})</li>' for l in shops)}
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"Refrigerator not cooling in Hemet? Food-safety steps, SCE outage check, garage-fridge winter tips, and {len(shops)} shops that serve Hemet, with published fees.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Refrigerator repair shops that serve Hemet, CA",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": absolute_url(listing_url(l))}
            for i, l in enumerate(shops)
        ],
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "How long is food safe if my refrigerator stops cooling?",
             "acceptedAnswer": {"@type": "Answer", "text": "The USDA says food held above 40 °F for more than 2 hours should not be eaten. FoodSafety.gov says a closed refrigerator keeps food safe for up to 4 hours without power, and a full freezer about 48 hours (24 if half full). Use an appliance thermometer and keep the doors shut."}},
            {"@type": "Question", "name": "Why does my garage refrigerator in Hemet act up in winter?",
             "acceptedAnswer": {"@type": "Answer", "text": "Whirlpool says its full-size refrigerators are designed for 55 °F to 110 °F and that cold garages can alter compressor cycling and cause freezer fluctuations or partial thawing. NOAA's 1991-2020 normals for Hemet put the average December low at 43.1 °F. Check your manual to see whether your model is rated for a garage."}},
            {"@type": "Question", "name": "What does a refrigerator service call cost in Hemet?",
             "acceptedAnswer": {"@type": "Answer", "text": "Only what shops publish: on December 1, 2026, Appliance Showroom listed a $76 service call for Hemet, San Jacinto, and Valle Vista, and Tim's Fridge Repair listed an $80 residential diagnostic applied to the final balance. Other shops did not publish a fee on the pages we opened. Confirm when you call."}},
        ],
    })
    crumbs = [("/", "Home"), ("/riverside-county/", "Riverside County"), ("/riverside-county/hemet/", "Hemet"), (HEMET_FRIDGE_PATH, "Refrigerator repair")]
    write_page(page, layout(page, "Refrigerator Repair in Hemet, CA: Local Shops & First Steps",
                            desc, body, "riverside-county", crumbs, extra_head=schema + faq))


TEMECULA_FRIDGE_PATH = "/riverside-county/temecula/refrigerator-repair/"


def page_temecula_fridge() -> None:
    """Riverside County city + appliance page: refrigerator repair in Temecula (shops re-checked on `accessed`)."""
    page = "riverside-county/temecula/refrigerator-repair/index.html"
    accessed = "2026-12-03"
    src = {
        "fsis": "https://www.fsis.usda.gov/food-safety/safe-food-handling-and-preparation/food-safety-basics/refrigeration",
        "outage": "https://www.foodsafety.gov/food-safety-charts/food-safety-during-power-outage",
        "sce_area": "https://newsroom.edison.com/internal_redirect/cms.ipressroom.com.s3.amazonaws.com/166/files/20193/SCE%20Service%20Area%20Fact%20Sheet_Ver2_04252019.pdf",
        "sce_out": "https://www.sce.com/outages-safety/outage-center/check-outage-status",
        "rcwd": "https://www.ranchowater.com/DocumentCenter/View/10695/CCR-2025-sm",
        "wp_filter": "https://producthelp.whirlpool.com/Refrigeration/Water_Filter_Information/Product_Assistance/Does_the_Water_Filter_Need_to_be_Replaced%3F",
        "wp_filter2": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Bottom_Freezer_Refrigerator/Control_Usage_and_Idicator_Lights/Indicator_Alerts_and_Dispenser_Control/Replace_Filter_-_Refrigerator",
        "wp_cool": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/All_Refrigerator/Operation/Temperature_Concerns/Not_Cooling",
        "wp_loc": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Product_Info/Installation_Support/What_is_the_Proper_Location_and_Environment_for_a_Refrigerator",
        "epa608": "https://www.epa.gov/section608/section-608-technician-certification-requirements",
        "epasales": "https://www.epa.gov/section608/refrigerant-sales-restriction",
        "bhgs": "https://www.bhgs.dca.ca.gov/consumers/ear.html",
    }
    # USDA FSIS and FoodSafety.gov refuse our fetcher (HTTP 403); their figures were read on 2026-12-01.
    src_accessed = {"fsis": "2026-12-01", "outage": "2026-12-01"}

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    def acc(key: str) -> str:
        return src_accessed.get(key, accessed)

    # Only shops re-checked tonight on their own sites. Each value: what the site says about
    # refrigerators, the visit fee it publishes, hours, and the source URL we opened.
    checked = {
        "assured-appliance-repair": (
            "Lists refrigerators among the household appliances it services. Owner Michael says he is a Temecula Valley native; the site says it strives for same-day or next-day service but cannot promise same day every time.",
            "No fee published on the homepage we opened.",
            "Not published on the homepage we opened",
            "https://www.assuredappliancerepair.com/",
        ),
        "adessa-appliance-repair": (
            "Refrigerator repair for not cooling, leaking, or noise; says same-day service is available for all major brands. Family-owned; serves French Valley, Temecula, Murrieta, and nearby cities.",
            "No fee amount published; the site advertises upfront pricing and a 6-month warranty.",
            "Mon–Thu 8 a.m.–6 p.m.; Fri 8 a.m.–5 p.m.; Sun emergency only (site footer)",
            "https://adessaappliance.com/",
        ),
        "socal-appliance-co": (
            "Lists refrigerators among the appliances it repairs; address line reads Temecula, CA. Says it is BEAR certified, licensed, and insured (no registration number on the homepage).",
            "No fee published on the homepage we opened.",
            "Says it is available 24 hours a day, 7 days a week, including weekends and holidays",
            "https://socalapplianceco.com/",
        ),
        "action-appliance-temecula": (
            "Appliance store at 26810 Ynez Court with its own technicians; its Temecula repair page says they handle everything from refrigerator to washing machine repair and can supply hard-to-find parts.",
            "No amount published. The service-request page says staff will tell you the cost of the initial visit and diagnosis when they confirm.",
            "Service generally Mon–Fri 8 a.m.–6 p.m.; Sat 9 a.m.–5 p.m.; Sun closed, no service",
            "https://www.actionmaytag.com/service-request",
        ),
        "inland-valley-appliance-service": (
            "Murrieta family business; lists refrigerator repair and names Temecula among the cities it serves. Owner Rob Trousas; 43+ years of experience; License #A43064 published on the site.",
            "No amount published. Says appointments include a complete written estimate covering all parts and labor.",
            "Mon–Fri 8 a.m.–5 p.m.",
            "https://inlandvalleyappliance.com/",
        ),
        "tims-fridge-repair": (
            "Refrigerator and freezer specialist based in Menifee; Temecula is on its list of cities served, and it says availability depends on the day and location.",
            "$80 residential diagnostic, applied to the final balance if you go ahead. Mileage of $0.55 per mile may apply when travel is over one hour.",
            "Not published on the page we opened",
            "https://chillynow.com/",
        ),
        "nash-appliance-group": (
            "Lists refrigerator and freezer repair and names Temecula first among the cities it serves; brands named include Sub-Zero, Viking, LG, and Samsung. No street address on the homepage.",
            "$79 diagnostic fee, waived with repair.",
            "Mon–Sat 9 a.m.–8 p.m.; Sun closed",
            "https://nashappliance.com/",
        ),
        "appliance-showroom-hemet": (
            "Hemet appliance store with an in-house service department that lists refrigerators and freezers. Temecula is in its farthest rate tier.",
            "$129 service call for Temecula, Murrieta, Wildomar, and Lake Elsinore on its published rate list; basic labor is listed as the initial visit plus $99.",
            "Store: Mon–Fri 9 a.m.–5 p.m.; Sat 9 a.m.–3 p.m.; Sun closed",
            "https://www.applianceshowroom.com/copy-of-sales",
        ),
        "mmo-appliance-repair": (
            "Owner-operated mobile service based in Riverside; lists refrigerator repair. Its service-area page says the territory reaches Temecula in the south.",
            "Service-call fee waived with a completed repair; rates vary by distance, so it asks you to call or text your ZIP.",
            "Not published on the pages we opened",
            "https://mmoappliancerepair.com/service-area",
        ),
    }
    rc_metro = next(m for m in live_metros() if m["slug"] == "riverside-county")
    by_slug = {l["slug"]: l for l in listings_for_metro("riverside-county")}
    shops = [by_slug[s] for s in checked if s in by_slug and "refrigerator" in by_slug[s].get("appliances", [])]
    if not shops:
        return

    def base(l: dict) -> str:
        return (l.get("address") or {}).get("city") or "Not published"

    based = [l for l in shops if base(l) == "Temecula"]
    rows = []
    for l in shops:
        what, fee, hours, url = checked[l["slug"]]
        rows.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">Based in {e(base(l))}</span></th>'
            f'<td><a href="{e(tel_href(l["phone"]))}">{e(l["phoneDisplay"])}</a></td>'
            f'<td>{e(what)}</td><td>{e(fee)}</td><td>{e(hours)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(accessed)}</span></td></tr>'
        )
    cards = "".join(listing_card(page, l) for l in shops)
    tem = href(page, "/riverside-county/temecula/")
    mur = href(page, "/riverside-county/murrieta/")
    rc_fridge = href(page, "/riverside-county/refrigerator-repair/")
    rc_ice = href(page, "/riverside-county/ice-maker-repair/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Temecula · Temecula Valley · Riverside County, California</p>
      <h1>Refrigerator repair in Temecula, CA</h1>
      <p class="lede">When a refrigerator quits in Temecula, the food comes first and the repair call second. This page covers the food-safety rules, a quick SCE outage check, what Temecula’s hard water can do to an ice maker and dispenser, the checks Whirlpool suggests before you book, and the {len(shops)} shops in our directory that list refrigerator repair and name Temecula — {len(based)} of them based in Temecula — with the fees and hours each one publishes.</p>
      <p class="note">General information, not a diagnosis. If you smell burning, see sparks, or hear loud electrical buzzing, unplug the refrigerator (or switch off its breaker) and call a technician. Last checked: December 3, 2026.</p>
    </article>
    {sponsor_banner_html(page, "riverside-county")}{registration_html(page, rc_metro)}
    <article class="prose">
      <h2>1. Protect the food first</h2>
      <ul>
        <li><strong>40 °F is the line.</strong> The USDA says a refrigerator should hold 40 °F or below, and food held above 40 °F for more than 2 hours should not be eaten. An appliance thermometer on a middle shelf tells you where you stand. {a("fsis", "Source: USDA FSIS")}.</li>
        <li><strong>Keep the doors shut.</strong> FoodSafety.gov says a refrigerator keeps food safe for up to 4 hours without power if the door stays closed, and a full freezer holds a safe temperature for about 48 hours (about 24 hours if half full). {a("outage", "Source: FoodSafety.gov")}.</li>
        <li><strong>When in doubt, throw it out.</strong> The FoodSafety.gov chart lists what to discard after more than 2 hours at 40 °F or above — meat, poultry, seafood, milk, soft cheeses, eggs, cooked leftovers, cut fruit — and what can usually be kept, such as hard cheeses, butter, and uncut produce. Never taste food to decide.</li>
      </ul>

      <h2>2. Is it the refrigerator or the power?</h2>
      <p>Temecula is on Southern California Edison’s service-area list. {a("sce_area", "Source: SCE service-area fact sheet (PDF)")}. If the lights are out too, or a neighbor has lost power, check your address on {a("sce_out", "SCE’s outage status page")} before you book a repair. If only the refrigerator is dark, check that it is plugged in and that its breaker has not tripped.</p>

      <h2>3. Slow dispenser or small ice? Check the water filter first</h2>
      <p>Much of Temecula gets its water from Rancho California Water District. Its 2025 water quality report lists hardness of 228–232 mg/L (average 230) for imported water and 5–340 mg/L (average 151) for district wells, and says imported water makes up about two-thirds of its supply. {a("rcwd", "Source: Rancho Water 2025 Consumer Confidence Report (PDF)")}. Check your water bill to see which district serves your address.</p>
      <p>Whirlpool recommends replacing its refrigerator water filter every 6 months, when the indicator light comes on, or as needed, and says that depending on your usage and water quality it may need to be changed more often. {a("wp_filter2", "Source: Whirlpool, Replace Filter")}. A clogged or badly installed filter can cause thin or hollow ice, low or no ice production, odd-tasting ice or water, and slow dispensing. To test it, note the water flow, remove the filter, and dispense again: if the flow noticeably increases, the filter is clogged or installed wrong. {a("wp_filter", "Source: Whirlpool, Does the water filter need to be replaced?")}. That is a cheap thing to rule out before paying for an <a href="{e(rc_ice)}">ice maker repair</a> visit.</p>

      <h2>4. Garage refrigerator in a Temecula summer</h2>
      <p>Whirlpool says its full-size refrigerators are designed for indoor household use in a location between 55 °F and 110 °F, and that operating outside that range may cause improper temperatures. {a("wp_loc", "Source: Whirlpool, proper location")}. A closed garage on a hot Temecula afternoon can run well above the house. If a garage refrigerator struggles only on the hottest days, the location may be the problem rather than a part. Your owner’s manual says whether your model is rated for a garage; ask that question before paying for a repair.</p>

      <h2>5. Quick checks from Whirlpool’s “Not Cooling” page</h2>
      <p>Your model may differ, so check your owner’s manual. {a("wp_cool", "Source: Whirlpool, Not Cooling")}.</p>
      <ol>
        <li><strong>Controls:</strong> they ship at a middle setting. If you change them, wait at least 24 hours before adjusting again.</li>
        <li><strong>Just installed or just moved?</strong> Allow 24 hours for the freezer to reach temperature, and check that the doors seal and no packaging is in the way.</li>
        <li><strong>Air vents:</strong> do not block the vents inside with food packages.</li>
        <li><strong>Condenser coils:</strong> in a dusty home or one with pets, the coils may need cleaning as often as every other month. Unplug the refrigerator first, remove the base grille, vacuum with a soft brush, and replace the grille.</li>
        <li><strong>Big grocery run or lots of door openings?</strong> It can take several hours for the temperature to settle after adding a lot of warm food.</li>
      </ol>

      <h2>6. Shops that list refrigerator repair and name Temecula ({len(shops)})</h2>
      <p>Every shop below is in our directory, names Temecula on a source we opened, and lists refrigerator repair. We re-checked each shop’s own website on December 3, 2026; fees and hours are copied from those pages and can change, so confirm when you call. Temecula-based shops are listed first. Not ranked.</p>
      <div class="table-scroll">
      <table>
        <thead><tr><th scope="col">Shop</th><th scope="col">Phone</th><th scope="col">What the site says about refrigerators</th><th scope="col">Published fee and terms</th><th scope="col">Published hours</th><th scope="col">Source</th></tr></thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
      </div>
    </article>
    <section class="section">
      <div class="grid grid-2">{cards}</div>
    </section>
    <article class="prose">
      <h2>7. Before you book</h2>
      <ul>
        <li><strong>Ask what the visit costs for a Temecula address.</strong> Three shops above publish a number: NaSh Appliance Group’s $79 diagnostic (waived with repair), Tim’s Fridge Repair’s $80 diagnostic (applied to the repair if you go ahead), and Appliance Showroom’s $129 service call for Temecula. Shops farther away may charge more for distance. Compare more on our <a href="{e(href(page, FEES_PATH))}">Riverside County service-call fees</a> page.</li>
        <li><strong>Get the estimate in writing.</strong> The BHGS consumer guide says California service dealers must give you a written estimate, including the total price, before repairs. {a("bhgs", "Source: BHGS consumer guide")}. Ask for the shop’s BHGS registration number and <a href="{e(href(page, BHGS_GUIDE_PATH))}">look it up</a>.</li>
        <li><strong>If a tech says it needs refrigerant,</strong> that is sealed-system work. EPA rules require technicians who add or remove refrigerant from a household refrigerator to hold Section 608 certification (Type I or Universal), and that refrigerant can only be sold to certified technicians or their employers. {a("epa608", "EPA: Section 608 certification")}; {a("epasales", "EPA: refrigerant sales restriction")}.</li>
        <li><strong>Still under warranty?</strong> Call the manufacturer or the store you bought it from first. Action Appliance in Temecula is a store with its own service department.</li>
        <li><strong>Searching “appliance repair Temecula”?</strong> Not every result is a local shop. One Temecula-named domain we opened tonight said it is a parked domain for sale that connects callers to unnamed “independent local providers.” Our checklist for <a href="{e(href(page, LEADMILL_PATH))}">spotting a lead-generation site</a> shows what to look for before you call.</li>
      </ul>
      <p>More options: the full <a href="{e(tem)}">Temecula directory page</a> (washers, dryers, ovens, and more), <a href="{e(href(page, TEMECULA_LAUNDRY_PATH))}">washer and dryer repair in Temecula</a>, <a href="{e(mur)}">Murrieta</a>, and <a href="{e(rc_fridge)}">refrigerator repair across Riverside County</a>. Deciding whether an older refrigerator is worth fixing? See <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair or replace?</a></p>
      <p class="note">Run a Temecula-area shop that repairs refrigerators and is not here? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> or email contact@indieappliancerepair.com.</p>
    </article>
    {aff_box(page, "parts-common")}
    <article class="prose">
      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("fsis", "USDA FSIS — Refrigeration &amp; Food Safety")} (accessed {acc("fsis")})</li>
          <li>{a("outage", "FoodSafety.gov — Food Safety During Power Outage")} (accessed {acc("outage")})</li>
          <li>{a("sce_area", "Southern California Edison — service-area fact sheet (PDF; lists Temecula)")} and {a("sce_out", "SCE outage status")} (accessed {accessed})</li>
          <li>{a("rcwd", "Rancho California Water District — 2025 Consumer Confidence Report (PDF)")} (accessed {accessed})</li>
          <li>{a("wp_filter", "Whirlpool Product Help — Does the water filter need to be replaced?")} and {a("wp_filter2", "Replace Filter")} (accessed {accessed})</li>
          <li>{a("wp_loc", "Whirlpool Product Help — Proper location and environment for a refrigerator")} (accessed {accessed})</li>
          <li>{a("wp_cool", "Whirlpool Product Help — Not Cooling (refrigerators)")} (accessed {accessed})</li>
          <li>{a("epa608", "U.S. EPA — Section 608 Technician Certification Requirements")} and {a("epasales", "Refrigerant Sales Restriction")} (accessed {accessed})</li>
          <li>{a("bhgs", "BHGS — A Consumer Guide to Electronic and Appliance Repair")} (accessed {accessed})</li>
          {"".join(f'<li><a href="{e(checked[l["slug"]][3])}" rel="noopener noreferrer">{e(l["name"])} — refrigerator services, fees, and hours</a> (accessed {accessed})</li>' for l in shops)}
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"Fridge not cooling in Temecula? Food-safety steps, SCE outage check, hard-water ice maker tips, and {len(shops)} local shops with published fees and hours.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Refrigerator repair shops that serve Temecula, CA",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": absolute_url(listing_url(l))}
            for i, l in enumerate(shops)
        ],
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "How long is food safe if my refrigerator stops cooling?",
             "acceptedAnswer": {"@type": "Answer", "text": "The USDA says food held above 40 °F for more than 2 hours should not be eaten. FoodSafety.gov says a closed refrigerator keeps food safe for up to 4 hours without power, and a full freezer about 48 hours (24 if half full). Use an appliance thermometer and keep the doors shut."}},
            {"@type": "Question", "name": "Why is my refrigerator making small ice or dispensing slowly in Temecula?",
             "acceptedAnswer": {"@type": "Answer", "text": "Check the water filter first. Whirlpool says a clogged or badly installed filter can cause thin or hollow ice, low ice production, and slow dispensing, and that filters may need changing more often than every 6 months depending on water quality. Rancho California Water District's 2025 report lists hardness averaging 230 mg/L for imported water and 151 mg/L for its wells."}},
            {"@type": "Question", "name": "What does a refrigerator service call cost in Temecula?",
             "acceptedAnswer": {"@type": "Answer", "text": "Only what shops publish: on December 3, 2026, NaSh Appliance Group listed a $79 diagnostic waived with repair, Tim's Fridge Repair an $80 residential diagnostic applied to the final balance, and Appliance Showroom a $129 service call for Temecula. Other shops did not publish a fee on the pages we opened. Confirm when you call."}},
        ],
    })
    crumbs = [("/", "Home"), ("/riverside-county/", "Riverside County"), ("/riverside-county/temecula/", "Temecula"), (TEMECULA_FRIDGE_PATH, "Refrigerator repair")]
    write_page(page, layout(page, "Refrigerator Repair in Temecula, CA: Local Shops & Fees",
                            desc, body, "riverside-county", crumbs, extra_head=schema + faq))


CORONA_FRIDGE_PATH = "/riverside-county/corona/refrigerator-repair/"


def page_corona_fridge() -> None:
    """Riverside County city + appliance page: refrigerator repair in Corona (shops re-checked on `accessed`)."""
    page = "riverside-county/corona/refrigerator-repair/index.html"
    accessed = "2026-12-05"
    src = {
        "fsis": "https://www.fsis.usda.gov/food-safety/safe-food-handling-and-preparation/food-safety-basics/refrigeration",
        "outage": "https://www.foodsafety.gov/food-safety-charts/food-safety-during-power-outage",
        "cor_elec": "https://www.coronaca.gov/departments/utilities/customer-care/services/electric-service",
        "cor_issue": "https://www.coronaca.gov/departments/utilities/customer-care/report-an-issue",
        "cor_map": "https://www.coronaca.gov/departments/corona-power-outage-map",
        "sce_area": "https://newsroom.edison.com/internal_redirect/cms.ipressroom.com.s3.amazonaws.com/166/files/20193/SCE%20Service%20Area%20Fact%20Sheet_Ver2_04252019.pdf",
        "sce_out": "https://www.sce.com/outages-safety/outage-center/check-outage-status",
        "ccr": "https://www.coronaca.gov/departments/utilities/about-dwp/consumer-confidence-report-translation",
        "wp_filter": "https://producthelp.whirlpool.com/Refrigeration/Water_Filter_Information/Product_Assistance/Does_the_Water_Filter_Need_to_be_Replaced%3F",
        "wp_filter2": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Bottom_Freezer_Refrigerator/Control_Usage_and_Idicator_Lights/Indicator_Alerts_and_Dispenser_Control/Replace_Filter_-_Refrigerator",
        "wp_cool": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/All_Refrigerator/Operation/Temperature_Concerns/Not_Cooling",
        "wp_loc": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Product_Info/Installation_Support/What_is_the_Proper_Location_and_Environment_for_a_Refrigerator",
        "epa608": "https://www.epa.gov/section608/section-608-technician-certification-requirements",
        "epasales": "https://www.epa.gov/section608/refrigerant-sales-restriction",
        "bhgs": "https://www.bhgs.dca.ca.gov/consumers/ear.html",
    }
    # USDA FSIS and FoodSafety.gov refuse our fetcher (HTTP 403); their figures were read on 2026-12-01.
    # Whirlpool, EPA, and BHGS pages were last opened for the Temecula page on 2026-12-03.
    src_accessed = {"fsis": "2026-12-01", "outage": "2026-12-01", "wp_filter": "2026-12-03", "wp_filter2": "2026-12-03",
                    "wp_cool": "2026-12-03", "wp_loc": "2026-12-03", "epa608": "2026-12-03", "epasales": "2026-12-03", "bhgs": "2026-12-03"}

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    def acc(key: str) -> str:
        return src_accessed.get(key, accessed)

    # Only shops re-checked tonight on their own sites. Each value: what the site says about
    # refrigerators, the visit fee it publishes, hours, and the source URL we opened.
    checked = {
        "brand-appliance-repair": (
            "Family-owned and operated; has a Refrigerator Repair page covering not cooling, dripping water, not making ice, and noise. Brands named there include Whirlpool, KitchenAid, Samsung, Frigidaire, Kenmore, and Maytag. Says it is located in Corona and lists Corona, Norco, Eastvale, Jurupa Valley, and Riverside ZIP codes.",
            "No fee published; the site says to call for a quote.",
            "Not published on the pages we opened",
            "https://www.brandappliancerepair.com/refrigerator-repairs",
        ),
        "jim-appliance-repair": (
            "Family-owned company (est. 1999) offering appliance, heating, cooling, and refrigeration service. Its Appliance Repair page lists refrigerators and freezers among the appliance types it works on. The Corona page lists 290 Sabina Peak Cir, Corona 92881, and (951) 808-0500.",
            "No fee published; the site advertises a 10% discount for booking online.",
            "Not published on the pages we opened",
            "https://jimappliances.com/corona-ca/",
        ),
        "sams-services": (
            "Family-owned appliance and HVAC company in Corona (CEO Sam Channaoui; 4155 Crooked Stick Ln). Says it fixes everything “from fridges to ovens” and lists freezer repair; says same-day repairs are offered for major home appliances.",
            "No fee published on the homepage we opened.",
            "Mon–Fri 8 a.m.–7 p.m.; Sat 8 a.m.–5 p.m. The site also says evening, weekend, and 24/7 emergency service is available when needed.",
            "https://www.samsservicescl.com/index.html",
        ),
        "av-appliance-repair": (
            "Based out of Corona, local since 2008; repairs standard and built-in refrigerators (built-in brands named: Sub-Zero, Viking, Thermador, KitchenAid, JennAir). Site shows Lic. #A45173.",
            "$65 refrigerator service call; $85 for a built-in refrigerator. Waived when you go ahead with the repair.",
            "Mon–Fri 9 a.m.–5 p.m.; weekends closed (warranty work during business hours only)",
            "https://avappliancerepair.com/appliance-service-call-pricing/",
        ),
        "tru-way-appliance": (
            "Family-owned parts store and repair service in Corona since 1976 (1141 Pomona Rd #F). Its repairs page lists refrigerators and freezers; it sells parts and offers free do-it-yourself advice by phone.",
            "No fee published on the pages we opened.",
            "Mon–Fri 8 a.m.–5 p.m.; summer hours add Sat 9 a.m.–1 p.m.",
            "https://www.tru-wayappliance.com/appliance-repairs",
        ),
        "mg-service": (
            "Owner-operated (George); based in Anaheim Hills and names Corona, Norco, Eastvale, Jurupa Valley, Temescal Valley, and Riverside. Lists refrigerators and freezers of all brands.",
            "Service call waived with repair (no amount published). Says to call before 4 p.m. for same-day service.",
            "Mon–Fri 8 a.m.–8 p.m.; Sat 9 a.m.–4 p.m.; Sun closed; emergency calls by phone",
            "https://mgserviceappliance.com/",
        ),
        "mmo-appliance-repair": (
            "Owner-operated mobile service based in Riverside (owner Michael); lists refrigerator repair for not cooling, leaking, ice maker down, or running constantly. Corona is on its service-area list.",
            "Service-call fee waived with a completed repair; rates vary by distance, so it asks you to call or text your ZIP.",
            "Mon–Sat 6 a.m.–10 p.m.; Sun closed",
            "https://mmoappliancerepair.com/service-area",
        ),
        "nash-appliance-group": (
            "Lists refrigerator and freezer repair and names Corona among the cities it serves; brands named include Sub-Zero, Viking, Wolf, LG, and Samsung. No street address on the homepage.",
            "$79 diagnostic fee, waived with repair.",
            "Mon–Sat 9 a.m.–8 p.m.; Sun closed",
            "https://nashappliance.com/",
        ),
    }
    rc_metro = next(m for m in live_metros() if m["slug"] == "riverside-county")
    by_slug = {l["slug"]: l for l in listings_for_metro("riverside-county")}
    shops = [by_slug[s] for s in checked if s in by_slug and "refrigerator" in by_slug[s].get("appliances", [])]
    if not shops:
        return

    def base(l: dict) -> str:
        return (l.get("address") or {}).get("city") or "Not published"

    based = [l for l in shops if base(l) == "Corona"]
    rows = []
    for l in shops:
        what, fee, hours, url = checked[l["slug"]]
        rows.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">Based in {e(base(l))}</span></th>'
            f'<td><a href="{e(tel_href(l["phone"]))}">{e(l["phoneDisplay"])}</a></td>'
            f'<td>{e(what)}</td><td>{e(fee)}</td><td>{e(hours)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(accessed)}</span></td></tr>'
        )
    cards = "".join(listing_card(page, l) for l in shops)
    cor = href(page, "/riverside-county/corona/")
    rsd = href(page, "/riverside-county/riverside/")
    rc_fridge = href(page, "/riverside-county/refrigerator-repair/")
    rc_ice = href(page, "/riverside-county/ice-maker-repair/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Corona · Norco · Eastvale · Temescal Valley · Riverside County, California</p>
      <h1>Refrigerator repair in Corona, CA</h1>
      <p class="lede">When a refrigerator quits in Corona, save the food first, then make the repair call. This page covers the food-safety rules, how to tell whether your outage belongs to Corona Utilities or Southern California Edison, what Corona’s hard water can do to an ice maker and dispenser, the checks Whirlpool suggests before you book, and the {len(shops)} shops in our directory that list refrigerator repair and name Corona — {len(based)} of them based in Corona — with the fees and hours each one publishes.</p>
      <p class="note">General information, not a diagnosis. If you smell burning, see sparks, or hear loud electrical buzzing, unplug the refrigerator (or switch off its breaker) and call a technician. Last checked: December 5, 2026.</p>
    </article>
    {sponsor_banner_html(page, "riverside-county")}{registration_html(page, rc_metro)}
    <article class="prose">
      <h2>1. Protect the food first</h2>
      <ul>
        <li><strong>40 °F is the line.</strong> The USDA says a refrigerator should hold 40 °F or below, and food held above 40 °F for more than 2 hours should not be eaten. An appliance thermometer on a middle shelf tells you where you stand. {a("fsis", "Source: USDA FSIS")}.</li>
        <li><strong>Keep the doors shut.</strong> FoodSafety.gov says a refrigerator keeps food safe for up to 4 hours without power if the door stays closed, and a full freezer holds a safe temperature for about 48 hours (about 24 hours if half full). {a("outage", "Source: FoodSafety.gov")}.</li>
        <li><strong>When in doubt, throw it out.</strong> The FoodSafety.gov chart lists what to discard after more than 2 hours at 40 °F or above — meat, poultry, seafood, milk, soft cheeses, eggs, cooked leftovers, cut fruit — and what can usually be kept, such as hard cheeses, butter, and uncut produce. Never taste food to decide.</li>
      </ul>

      <h2>2. Is it the refrigerator or the power? Corona has two electric providers</h2>
      <p>Most Corona homes get power from Southern California Edison, which lists Corona in its service area. {a("sce_area", "Source: SCE service-area fact sheet (PDF)")}. But the City of Corona also runs its own electric utility: it was created in 2001, serves customers inside the city’s electric service area, and new developments there become city electric customers when capacity is available. The city says its electric customers are the ones who do not receive an electric bill from Edison. {a("cor_elec", "Source: City of Corona, Electric Service")}.</p>
      <ul>
        <li><strong>You get an Edison bill:</strong> check your address on {a("sce_out", "SCE’s outage status page")}.</li>
        <li><strong>You get your electric bill from the City of Corona:</strong> call the Utilities Department at (951) 736-2234 (Monday–Thursday, 7 a.m.–6 p.m.); on weekends and after hours, call the same number and press 4. {a("cor_issue", "Source: City of Corona, Report an Issue")}.</li>
      </ul>
      <p>The city’s {a("cor_map", "power outage page")} also links to Edison’s Public Safety Power Shutoff information. If the lights are on and only the refrigerator is dark, check that it is plugged in and that its breaker has not tripped before you book a repair.</p>

      <h2>3. Slow dispenser or small ice? Check the water filter first</h2>
      <p>The City of Corona’s 2025 water quality report gives an average system hardness of 146 mg/L — 8.5 grains per gallon — and calls that hard water. It says hardness changes with demand and season; in 2025 the city’s supply was about 45.5% city groundwater wells, 49.6% Colorado River water through Lake Mathews, and 4.9% State Water Project water. {a("ccr", "Source: City of Corona 2025 Consumer Confidence Report")}. Parts of the Corona area are served by other water districts, so check your water bill to see who serves your address.</p>
      <p>Whirlpool recommends replacing its refrigerator water filter every 6 months, when the indicator light comes on, or as needed, and says that depending on your usage and water quality it may need to be changed more often. {a("wp_filter2", "Source: Whirlpool, Replace Filter")}. A clogged or badly installed filter can cause thin or hollow ice, low or no ice production, odd-tasting ice or water, and slow dispensing. To test it, note the water flow, remove the filter, and dispense again: if the flow noticeably increases, the filter is clogged or installed wrong. {a("wp_filter", "Source: Whirlpool, Does the water filter need to be replaced?")}. That is a cheap thing to rule out before paying for an <a href="{e(rc_ice)}">ice maker repair</a> visit.</p>
      <p><strong>Milky water from the dispenser?</strong> Corona’s report says white, milky tap water is dissolved air, that it clears within a minute from the bottom of the glass up, and that the water is safe to drink. {a("ccr", "Source: City of Corona CCR, FAQ")}. That alone is not a reason to call a repair shop.</p>

      <h2>4. Garage refrigerator in an Inland Empire summer</h2>
      <p>Whirlpool says its full-size refrigerators are designed for indoor household use in a location between 55 °F and 110 °F, and that operating outside that range may cause improper temperatures. {a("wp_loc", "Source: Whirlpool, proper location")}. A closed garage on a hot afternoon can run well above the house. If a garage refrigerator struggles only on the hottest days, the location may be the problem rather than a part. Your owner’s manual says whether your model is rated for a garage; ask that question before paying for a repair.</p>

      <h2>5. Quick checks from Whirlpool’s “Not Cooling” page</h2>
      <p>Your model may differ, so check your owner’s manual. {a("wp_cool", "Source: Whirlpool, Not Cooling")}.</p>
      <ol>
        <li><strong>Controls:</strong> they ship at a middle setting. If you change them, wait at least 24 hours before adjusting again.</li>
        <li><strong>Just installed or just moved?</strong> Allow 24 hours for the freezer to reach temperature, and check that the doors seal and no packaging is in the way.</li>
        <li><strong>Air vents:</strong> do not block the vents inside with food packages.</li>
        <li><strong>Condenser coils:</strong> in a dusty home or one with pets, the coils may need cleaning as often as every other month. Unplug the refrigerator first, remove the base grille, vacuum with a soft brush, and replace the grille.</li>
        <li><strong>Big grocery run or lots of door openings?</strong> It can take several hours for the temperature to settle after adding a lot of warm food.</li>
      </ol>
      <p>Prefer to try a simple fix yourself? Tru-Way Appliance, a Corona parts store listed below, says on its site that it sells refrigerator and freezer parts and gives free do-it-yourself advice by phone. Leave refrigerant and sealed-system work to a certified technician (see below).</p>

      <h2>6. Shops that list refrigerator repair and name Corona ({len(shops)})</h2>
      <p>Every shop below is in our directory, names Corona on a source we opened, and lists refrigerator repair. We re-checked each shop’s own website on December 5, 2026; fees and hours are copied from those pages and can change, so confirm when you call. Corona-based shops are listed first. Not ranked.</p>
      <div class="table-scroll">
      <table>
        <thead><tr><th scope="col">Shop</th><th scope="col">Phone</th><th scope="col">What the site says about refrigerators</th><th scope="col">Published fee and terms</th><th scope="col">Published hours</th><th scope="col">Source</th></tr></thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
      </div>
    </article>
    <section class="section">
      <div class="grid grid-2">{cards}</div>
    </section>
    <article class="prose">
      <h2>7. Before you book</h2>
      <ul>
        <li><strong>Ask what the visit costs for your address.</strong> Two shops above publish a number: AV Appliance Repair’s $65 refrigerator service call ($85 for a built-in), waived with a repair, and NaSh Appliance Group’s $79 diagnostic, waived with a repair. MG Service and MMO also say the service call is waived with a repair but do not publish the amount. Compare more on our <a href="{e(href(page, FEES_PATH))}">Riverside County service-call fees</a> page.</li>
        <li><strong>Built-in or panel-ready refrigerator?</strong> Say so on the first call. AV Appliance Repair prices built-in visits separately, and our <a href="{e(href(page, "/best/sub-zero/riverside-county/"))}">Sub-Zero and Wolf page for Riverside County</a> lists shops whose sites name those brands. If a Sub-Zero is still under the factory warranty, call Sub-Zero first.</li>
        <li><strong>Get the estimate in writing.</strong> The BHGS consumer guide says California service dealers must give you a written estimate, including the total price, before repairs. {a("bhgs", "Source: BHGS consumer guide")}. Ask for the shop’s BHGS registration number and <a href="{e(href(page, BHGS_GUIDE_PATH))}">look it up</a>. A contractor’s license number (one shop above shows one) is a different license.</li>
        <li><strong>If a tech says it needs refrigerant,</strong> that is sealed-system work. EPA rules require technicians who add or remove refrigerant from a household refrigerator to hold Section 608 certification (Type I or Universal), and that refrigerant can only be sold to certified technicians or their employers. {a("epa608", "EPA: Section 608 certification")}; {a("epasales", "EPA: refrigerant sales restriction")}.</li>
        <li><strong>Searching “refrigerator repair Corona”?</strong> Not every result is a local shop. Our checklist for <a href="{e(href(page, LEADMILL_PATH))}">spotting a lead-generation site</a> shows what to look for before you call: a business name, a street address or base city, and a registration number.</li>
      </ul>
      <p>More options: the full <a href="{e(cor)}">Corona directory page</a> (washers, dryers, ovens, and more), <a href="{e(href(page, CORONA_LAUNDRY_PATH))}">washer and dryer repair in Corona</a>, <a href="{e(rsd)}">Riverside</a>, and <a href="{e(rc_fridge)}">refrigerator repair across Riverside County</a>. Deciding whether an older refrigerator is worth fixing? See <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair or replace?</a></p>
      <p class="note">Run a Corona-area shop that repairs refrigerators and is not here? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> or email contact@indieappliancerepair.com.</p>
    </article>
    {aff_box(page, "parts-common")}
    <article class="prose">
      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("fsis", "USDA FSIS — Refrigeration &amp; Food Safety")} (accessed {acc("fsis")})</li>
          <li>{a("outage", "FoodSafety.gov — Food Safety During Power Outage")} (accessed {acc("outage")})</li>
          <li>{a("cor_elec", "City of Corona — Electric Service")}, {a("cor_issue", "Report an Issue (outage numbers)")}, and {a("cor_map", "Corona Power Outage Map page")} (accessed {accessed})</li>
          <li>{a("sce_area", "Southern California Edison — service-area fact sheet (PDF; lists Corona)")} and {a("sce_out", "SCE outage status")} (accessed {accessed})</li>
          <li>{a("ccr", "City of Corona Utilities — Consumer Confidence Report for 2025 (published 2026)")} (accessed {accessed})</li>
          <li>{a("wp_filter", "Whirlpool Product Help — Does the water filter need to be replaced?")} and {a("wp_filter2", "Replace Filter")} (accessed {acc("wp_filter")})</li>
          <li>{a("wp_loc", "Whirlpool Product Help — Proper location and environment for a refrigerator")} (accessed {acc("wp_loc")})</li>
          <li>{a("wp_cool", "Whirlpool Product Help — Not Cooling (refrigerators)")} (accessed {acc("wp_cool")})</li>
          <li>{a("epa608", "U.S. EPA — Section 608 Technician Certification Requirements")} and {a("epasales", "Refrigerant Sales Restriction")} (accessed {acc("epa608")})</li>
          <li>{a("bhgs", "BHGS — A Consumer Guide to Electronic and Appliance Repair")} (accessed {acc("bhgs")})</li>
          {"".join(f'<li><a href="{e(checked[l["slug"]][3])}" rel="noopener noreferrer">{e(l["name"])} — refrigerator services, fees, and hours</a> (accessed {accessed})</li>' for l in shops)}
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"Fridge not cooling in Corona, CA? Food-safety steps, Corona Utilities vs. SCE outage check, hard-water ice tips, and {len(shops)} local shops with published fees.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Refrigerator repair shops that serve Corona, CA",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": absolute_url(listing_url(l))}
            for i, l in enumerate(shops)
        ],
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "How long is food safe if my refrigerator stops cooling?",
             "acceptedAnswer": {"@type": "Answer", "text": "The USDA says food held above 40 °F for more than 2 hours should not be eaten. FoodSafety.gov says a closed refrigerator keeps food safe for up to 4 hours without power, and a full freezer about 48 hours (24 if half full). Use an appliance thermometer and keep the doors shut."}},
            {"@type": "Question", "name": "Who do I call about a power outage in Corona, CA?",
             "acceptedAnswer": {"@type": "Answer", "text": "It depends on who bills you for electricity. Most Corona homes are Southern California Edison customers and can check SCE's outage status page. The City of Corona also runs its own electric utility; its customers do not get an Edison bill and should call the Utilities Department at (951) 736-2234 (after hours, press 4)."}},
            {"@type": "Question", "name": "What does a refrigerator service call cost in Corona?",
             "acceptedAnswer": {"@type": "Answer", "text": "Only what shops publish: on December 5, 2026, AV Appliance Repair listed a $65 refrigerator service call ($85 for built-in models) and NaSh Appliance Group a $79 diagnostic, both waived with a repair. MG Service and MMO Appliance Repair say the service call is waived with a repair but do not publish the amount. Confirm when you call."}},
        ],
    })
    crumbs = [("/", "Home"), ("/riverside-county/", "Riverside County"), ("/riverside-county/corona/", "Corona"), (CORONA_FRIDGE_PATH, "Refrigerator repair")]
    write_page(page, layout(page, "Refrigerator Repair in Corona, CA: Local Shops & Fees",
                            desc, body, "riverside-county", crumbs, extra_head=schema + faq))


RIVERSIDE_FRIDGE_PATH = "/riverside-county/riverside/refrigerator-repair/"


def page_riverside_fridge() -> None:
    """Riverside County city + appliance page: refrigerator repair in the City of Riverside (shops re-checked on `accessed`)."""
    page = "riverside-county/riverside/refrigerator-repair/index.html"
    accessed = "2026-12-07"
    src = {
        "fsis": "https://www.fsis.usda.gov/food-safety/safe-food-handling-and-preparation/food-safety-basics/refrigeration",
        "outage": "https://www.foodsafety.gov/food-safety-charts/food-safety-during-power-outage",
        "rpu_out": "https://www.riversideca.gov/utilities/power-outage-information",
        "rpu_types": "https://riversideca.gov/utilities/outage-types",
        "rpu_contact": "https://riversideca.gov/utilities/residents/contact-us",
        "rpu_wmp": "https://riversideca.gov/utilities/sites/riversideca.gov.utilities/files/pdf/2025%20Wildfire%20Mitigation%20Plan.pdf",
        "rpu_fin": "https://riversideca.gov/finance/acfr/pdf/2025%20ACFR/2_Electric%20and%20Water%202025%20Financial%20Report.pdf",
        "sce_out": "https://www.sce.com/outages-safety/outage-center/check-outage-status",
        "ccr": "https://riversideca.gov/utilities/sites/riversideca.gov.utilities/files/pdf/water-quality/2025%20Water%20Quality%20Report.pdf",
        "wp_filter": "https://producthelp.whirlpool.com/Refrigeration/Water_Filter_Information/Product_Assistance/Does_the_Water_Filter_Need_to_be_Replaced%3F",
        "wp_filter2": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Bottom_Freezer_Refrigerator/Control_Usage_and_Idicator_Lights/Indicator_Alerts_and_Dispenser_Control/Replace_Filter_-_Refrigerator",
        "wp_cool": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/All_Refrigerator/Operation/Temperature_Concerns/Not_Cooling",
        "wp_loc": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Product_Info/Installation_Support/What_is_the_Proper_Location_and_Environment_for_a_Refrigerator",
        "epa608": "https://www.epa.gov/section608/section-608-technician-certification-requirements",
        "epasales": "https://www.epa.gov/section608/refrigerant-sales-restriction",
        "bhgs": "https://www.bhgs.dca.ca.gov/consumers/ear.html",
    }
    # USDA FSIS and FoodSafety.gov refuse our fetcher (HTTP 403); their figures were read on 2026-12-01.
    # Whirlpool, EPA, and BHGS pages were last opened for the Temecula page on 2026-12-03.
    src_accessed = {"fsis": "2026-12-01", "outage": "2026-12-01", "wp_filter": "2026-12-03", "wp_filter2": "2026-12-03",
                    "wp_cool": "2026-12-03", "wp_loc": "2026-12-03", "epa608": "2026-12-03", "epasales": "2026-12-03",
                    "bhgs": "2026-12-03", "sce_out": "2026-12-05"}

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    def acc(key: str) -> str:
        return src_accessed.get(key, accessed)

    # Only shops re-checked tonight on their own sites, and only where a page we opened names Riverside.
    # Each value: what the site says, the visit fee it publishes, hours, and the source URL we opened.
    checked = {
        "mmo-appliance-repair": (
            "Owner-operated mobile service based in Riverside, locally owned since 2013, no walk-in storefront; the owner, Michael, answers the phone and does the repair. Lists refrigerator repair for not cooling, leaking, ice maker down, or running constantly. Riverside is on its service-area list.",
            "Service-call fee waived with a completed repair (amount not published); it asks you to call or text your ZIP. Says every completed repair has a written parts-and-labor warranty.",
            "Mon–Sat 6 a.m.–10 p.m.; Sun closed",
            "https://mmoappliancerepair.com/service-area",
        ),
        "brand-appliance-repair": (
            "Family-owned and operated, located in Corona. Its Refrigerator Repair page covers not cooling, dripping water, not making ice, and noise. The ZIP list it serves includes Riverside ZIPs 92501–92508.",
            "No fee published; the site says to call for a quote.",
            "Not published on the pages we opened",
            "https://www.brandappliancerepair.com/refrigerator-repairs",
        ),
        "jim-appliance-repair": (
            "Locally owned, family-operated company (appliance repair plus heating, air conditioning, and refrigeration). Its city list includes Riverside, CA, and its Appliance Repair page lists refrigerators among the appliance types it works on.",
            "No appliance-repair fee published. States a 5-year limited manufacturer warranty on installed parts and a 30-day labor warranty.",
            "Not published on the pages we opened",
            "https://jimappliances.com/services/appliance-repair/",
        ),
        "av-appliance-repair": (
            "Based in Corona, local since 2008; repairs standard and built-in refrigerators (built-in brands named include Sub-Zero, GE Monogram, and Viking). Riverside is on its service-area list. Site shows Lic. #A45173.",
            "$65 refrigerator service call; $85 for a built-in refrigerator. Waived when you go ahead with the repair.",
            "Mon–Fri 9 a.m.–5 p.m.",
            "https://avappliancerepair.com/appliance-service-call-pricing/",
        ),
        "mg-service": (
            "Owner-operated (George); based in Anaheim Hills. Riverside is on its Riverside County service list. Lists refrigerators and freezers of all brands.",
            "Service call waived with repair (no amount published). Says to call before 4 p.m. for same-day service.",
            "Not published on the homepage we opened",
            "https://mgserviceappliance.com/",
        ),
        "adessa-appliance-repair": (
            "Family-owned; based in the French Valley / Temecula area. Its Areas page says it serves Riverside and surrounding areas; lists refrigerator repair and a 6-month warranty on all repairs.",
            "No fee published on the pages we opened.",
            "Mon–Thu 8 a.m.–6 p.m.; Fri 8 a.m.–5 p.m.; Sun emergency only",
            "https://adessaappliance.com/areas",
        ),
        "family-appliance-repair": (
            "Says it has served the Inland Empire for over 20 years and refers to family-owned expertise. Riverside is on its city list (most others are in San Bernardino County). Lists refrigeration repair. No base city or street address published.",
            "No fee published on the homepage we opened.",
            "Mon–Sun 8 a.m.–6 p.m.",
            "https://www.familyappliancerepairservices.com/",
        ),
    }
    rc_metro = next(m for m in live_metros() if m["slug"] == "riverside-county")
    by_slug = {l["slug"]: l for l in listings_for_metro("riverside-county")}
    shops = [by_slug[s] for s in checked if s in by_slug and "refrigerator" in by_slug[s].get("appliances", [])]
    if not shops:
        return
    techpulse = by_slug.get("techpulse-services")

    def base(l: dict) -> str:
        return (l.get("address") or {}).get("city") or "Not published"

    based = [l for l in shops if base(l) == "Riverside"]
    rows = []
    for l in shops:
        what, fee, hours, url = checked[l["slug"]]
        rows.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">Based in {e(base(l))}</span></th>'
            f'<td><a href="{e(tel_href(l["phone"]))}">{e(l["phoneDisplay"])}</a></td>'
            f'<td>{e(what)}</td><td>{e(fee)}</td><td>{e(hours)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(accessed)}</span></td></tr>'
        )
    cards = "".join(listing_card(page, l) for l in shops)
    rsd = href(page, "/riverside-county/riverside/")
    cor_fridge = href(page, CORONA_FRIDGE_PATH)
    rc_fridge = href(page, "/riverside-county/refrigerator-repair/")
    rc_ice = href(page, "/riverside-county/ice-maker-repair/")
    tp_note = ""
    if techpulse:
        tp_note = (f'<p class="note"><a href="{e(href(page, listing_url(techpulse)))}">{e(techpulse["name"])}</a>, a Riverside-based shop in our directory, '
                   f'is not in the table: its website did not load when we re-checked it on December 7, 2026, so we could not confirm tonight what it says about refrigerators. Its profile shows what we recorded earlier.</p>')
    body = f"""
    <article class="prose hero">
      <p class="kicker">Riverside · Arlington · La Sierra · Riverside County, California</p>
      <h1>Refrigerator repair in Riverside, CA</h1>
      <p class="lede">When a refrigerator quits in Riverside, save the food first, then make the repair call. This page covers the food-safety rules, the Riverside Public Utilities outage line (the city runs its own electric utility, so most Riverside homes do not call Edison), what Riverside’s hard water can do to an ice maker and dispenser, the checks Whirlpool suggests before you book, and the {len(shops)} shops in our directory that list refrigerator repair and name Riverside — with the fees and hours each one publishes.</p>
      <p class="note">General information, not a diagnosis. If you smell burning, see sparks, or hear loud electrical buzzing, unplug the refrigerator (or switch off its breaker) and call a technician. Last checked: December 7, 2026.</p>
    </article>
    {sponsor_banner_html(page, "riverside-county")}{registration_html(page, rc_metro)}
    <article class="prose">
      <h2>1. Protect the food first</h2>
      <ul>
        <li><strong>40 °F is the line.</strong> The USDA says a refrigerator should hold 40 °F or below, and food held above 40 °F for more than 2 hours should not be eaten. An appliance thermometer on a middle shelf tells you where you stand. {a("fsis", "Source: USDA FSIS")}.</li>
        <li><strong>Keep the doors shut.</strong> FoodSafety.gov says a refrigerator keeps food safe for up to 4 hours without power if the door stays closed, and a full freezer holds a safe temperature for about 48 hours (about 24 hours if half full). {a("outage", "Source: FoodSafety.gov")}.</li>
        <li><strong>When in doubt, throw it out.</strong> The FoodSafety.gov chart lists what to discard after more than 2 hours at 40 °F or above — meat, poultry, seafood, milk, soft cheeses, eggs, cooked leftovers, cut fruit — and what can usually be kept, such as hard cheeses, butter, and uncut produce. Never taste food to decide.</li>
      </ul>

      <h2>2. Is it the refrigerator or the power? In Riverside, call RPU — not Edison</h2>
      <p>Riverside Public Utilities is the city’s own electric and water utility. Its 2025 Wildfire Mitigation Plan says the electric utility serves the entire City of Riverside, a territory of about 81.5 square miles. {a("rpu_wmp", "Source: RPU 2025 Wildfire Mitigation Plan (PDF)")}. So if your home is inside Riverside city limits, a power outage is RPU’s to fix:</p>
      <ul>
        <li><strong>Check the breaker first.</strong> RPU says that if your outage is not on its outage map, check your circuit breaker; if that does not restore power, report it. {a("rpu_types", "Source: RPU, Outage Types")}.</li>
        <li><strong>Report or check an outage:</strong> call RPU at (951) 782-0330 (24-hour line for power and water emergencies), use RPU’s live outage map, or file a 311 service request during business hours. For a major or life-threatening emergency, call 9-1-1. {a("rpu_out", "Source: RPU, Power Outage Information")}.</li>
        <li><strong>Billing or account questions:</strong> RPU Customer Service at the same number, Monday–Friday 7 a.m.–6 p.m. {a("rpu_contact", "Source: RPU, Contact Us")}.</li>
        <li><strong>Outside city limits?</strong> Many shops below also serve Jurupa Valley, Eastvale, and other nearby areas with a Riverside mailing address. Check who sends your electric bill; if it is Southern California Edison, use {a("sce_out", "SCE’s outage status page")}.</li>
      </ul>
      <p>If the lights are on and only the refrigerator is dark, check that it is plugged in and that its breaker has not tripped before you book a repair.</p>

      <h2>3. Slow dispenser or small ice? Check the water filter first</h2>
      <p>Riverside Public Utilities’ 2025 water quality report lists an average hardness of 197 mg/L — 12 grains per gallon — with a range of 180–210 mg/L. RPU says it met all of its 2025 water needs from groundwater in the Bunker Hill and Riverside basins and blends its sources before the water enters the system. {a("ccr", "Source: RPU 2025 Water Quality Report (PDF)")}. RPU delivers water to most, but not all, of the city, so check your water bill to see who serves your address. {a("rpu_fin", "Source: RPU 2025 Financial Report (PDF)")}.</p>
      <p>Whirlpool recommends replacing its refrigerator water filter every 6 months, when the indicator light comes on, or as needed, and says that depending on your usage and water quality it may need to be changed more often. {a("wp_filter2", "Source: Whirlpool, Replace Filter")}. A clogged or badly installed filter can cause thin or hollow ice, low or no ice production, odd-tasting ice or water, and slow dispensing. To test it, note the water flow, remove the filter, and dispense again: if the flow noticeably increases, the filter is clogged or installed wrong. {a("wp_filter", "Source: Whirlpool, Does the water filter need to be replaced?")}. That is a cheap thing to rule out before paying for an <a href="{e(rc_ice)}">ice maker repair</a> visit.</p>

      <h2>4. Garage refrigerator in a Riverside summer</h2>
      <p>Whirlpool says its full-size refrigerators are designed for indoor household use in a location between 55 °F and 110 °F, and that operating outside that range may cause improper temperatures. {a("wp_loc", "Source: Whirlpool, proper location")}. Riverside gets close to that ceiling outdoors: RPU’s 2025 financial report records the utility’s highest single hour of electric use at 4 p.m. on September 6, 2024, at 109.7 degrees. {a("rpu_fin", "Source: RPU 2025 Financial Report (PDF)")}. A closed garage on an afternoon like that can run hotter than the outdoor air. If a garage refrigerator struggles only on the hottest days, the location may be the problem rather than a part. Your owner’s manual says whether your model is rated for a garage; ask that question before paying for a repair.</p>

      <h2>5. Quick checks from Whirlpool’s “Not Cooling” page</h2>
      <p>Your model may differ, so check your owner’s manual. {a("wp_cool", "Source: Whirlpool, Not Cooling")}.</p>
      <ol>
        <li><strong>Controls:</strong> they ship at a middle setting. If you change them, wait at least 24 hours before adjusting again.</li>
        <li><strong>Just installed or just moved?</strong> Allow 24 hours for the freezer to reach temperature, and check that the doors seal and no packaging is in the way.</li>
        <li><strong>Air vents:</strong> do not block the vents inside with food packages.</li>
        <li><strong>Condenser coils:</strong> in a dusty home or one with pets, the coils may need cleaning as often as every other month. Unplug the refrigerator first, remove the base grille, vacuum with a soft brush, and replace the grille.</li>
        <li><strong>Big grocery run or lots of door openings?</strong> It can take several hours for the temperature to settle after adding a lot of warm food.</li>
      </ol>
      <p>Prefer to try a simple fix yourself? Our <a href="{e(href(page, "/diy/refrigerator-not-cooling/"))}">refrigerator not cooling DIY guide</a> walks through the safe checks and says when to stop. Leave refrigerant and sealed-system work to a certified technician (see below).</p>

      <h2>6. Shops that list refrigerator repair and name Riverside ({len(shops)})</h2>
      <p>Every shop below is in our directory, names Riverside on a page we opened, and lists refrigerator repair. We re-checked each shop’s own website on December 7, 2026; fees and hours are copied from those pages and can change, so confirm when you call. {"The Riverside-based shop is listed first." if len(based) == 1 else "Riverside-based shops are listed first."} Not ranked.</p>
      <div class="table-scroll">
      <table>
        <thead><tr><th scope="col">Shop</th><th scope="col">Phone</th><th scope="col">What the site says about refrigerators</th><th scope="col">Published fee and terms</th><th scope="col">Published hours</th><th scope="col">Source</th></tr></thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
      </div>
      {tp_note}
    </article>
    <section class="section">
      <div class="grid grid-2">{cards}</div>
    </section>
    <article class="prose">
      <h2>7. Before you book</h2>
      <ul>
        <li><strong>Ask what the visit costs for your address.</strong> One shop above publishes a number: AV Appliance Repair’s $65 refrigerator service call ($85 for a built-in), waived with a repair. MMO and MG Service say the service call is waived with a repair but do not publish the amount. Compare more on our <a href="{e(href(page, FEES_PATH))}">Riverside County service-call fees</a> page.</li>
        <li><strong>Built-in or panel-ready refrigerator?</strong> Say so on the first call. AV Appliance Repair prices built-in visits separately, and our <a href="{e(href(page, "/best/sub-zero/riverside-county/"))}">Sub-Zero and Wolf page for Riverside County</a> lists shops whose sites name those brands. If a Sub-Zero is still under the factory warranty, call Sub-Zero first.</li>
        <li><strong>Ask about the warranty.</strong> Terms differ: on the pages we opened, MMO says it gives a written parts-and-labor warranty, Adessa says 6 months on all repairs, and J.I.M. states a 30-day labor warranty. Get the terms on your invoice.</li>
        <li><strong>Get the estimate in writing.</strong> The BHGS consumer guide says California service dealers must give you a written estimate, including the total price, before repairs. {a("bhgs", "Source: BHGS consumer guide")}. Ask for the shop’s BHGS registration number and <a href="{e(href(page, BHGS_GUIDE_PATH))}">look it up</a>. A contractor’s license number (one shop above shows one) is a different license.</li>
        <li><strong>If a tech says it needs refrigerant,</strong> that is sealed-system work. EPA rules require technicians who add or remove refrigerant from a household refrigerator to hold Section 608 certification (Type I or Universal), and that refrigerant can only be sold to certified technicians or their employers. {a("epa608", "EPA: Section 608 certification")}; {a("epasales", "EPA: refrigerant sales restriction")}.</li>
        <li><strong>Searching “refrigerator repair Riverside”?</strong> Not every result is a local shop. Our checklist for <a href="{e(href(page, LEADMILL_PATH))}">spotting a lead-generation site</a> shows what to look for before you call: a business name, a street address or base city, and a registration number.</li>
      </ul>
      <p>More options: the full <a href="{e(rsd)}">Riverside directory page</a> (washers, dryers, ovens, and more), <a href="{e(cor_fridge)}">refrigerator repair in Corona</a>, <a href="{e(href(page, RIVERSIDE_LAUNDRY_PATH))}">washer and dryer repair in Riverside</a>, and <a href="{e(rc_fridge)}">refrigerator repair across Riverside County</a>. Deciding whether an older refrigerator is worth fixing? See <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair or replace?</a></p>
      <p class="note">Run a Riverside-area shop that repairs refrigerators and is not here? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> or email contact@indieappliancerepair.com.</p>
    </article>
    {aff_box(page, "parts-common")}
    <article class="prose">
      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("fsis", "USDA FSIS — Refrigeration &amp; Food Safety")} (accessed {acc("fsis")})</li>
          <li>{a("outage", "FoodSafety.gov — Food Safety During Power Outage")} (accessed {acc("outage")})</li>
          <li>{a("rpu_out", "Riverside Public Utilities — Power Outage Information")}, {a("rpu_types", "Outage Types")}, and {a("rpu_contact", "Contact Us")} (accessed {accessed})</li>
          <li>{a("rpu_wmp", "Riverside Public Utilities — 2025 Wildfire Mitigation Plan (PDF; electric service area)")} and {a("rpu_fin", "2025 Electric and Water Financial Report (PDF; water service area, peak-hour temperature)")} (accessed {accessed})</li>
          <li>{a("ccr", "Riverside Public Utilities — 2025 Water Quality Report (PDF)")} (accessed {accessed})</li>
          <li>{a("sce_out", "SCE outage status")} (accessed {acc("sce_out")})</li>
          <li>{a("wp_filter", "Whirlpool Product Help — Does the water filter need to be replaced?")} and {a("wp_filter2", "Replace Filter")} (accessed {acc("wp_filter")})</li>
          <li>{a("wp_loc", "Whirlpool Product Help — Proper location and environment for a refrigerator")} (accessed {acc("wp_loc")})</li>
          <li>{a("wp_cool", "Whirlpool Product Help — Not Cooling (refrigerators)")} (accessed {acc("wp_cool")})</li>
          <li>{a("epa608", "U.S. EPA — Section 608 Technician Certification Requirements")} and {a("epasales", "Refrigerant Sales Restriction")} (accessed {acc("epa608")})</li>
          <li>{a("bhgs", "BHGS — A Consumer Guide to Electronic and Appliance Repair")} (accessed {acc("bhgs")})</li>
          {"".join(f'<li><a href="{e(checked[l["slug"]][3])}" rel="noopener noreferrer">{e(l["name"])} — refrigerator services, fees, and hours</a> (accessed {accessed})</li>' for l in shops)}
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"Fridge not cooling in Riverside, CA? Food-safety steps, the RPU outage line, hard-water ice tips, and {len(shops)} local shops with published fees and hours.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Refrigerator repair shops that serve Riverside, CA",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": absolute_url(listing_url(l))}
            for i, l in enumerate(shops)
        ],
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "How long is food safe if my refrigerator stops cooling?",
             "acceptedAnswer": {"@type": "Answer", "text": "The USDA says food held above 40 °F for more than 2 hours should not be eaten. FoodSafety.gov says a closed refrigerator keeps food safe for up to 4 hours without power, and a full freezer about 48 hours (24 if half full). Use an appliance thermometer and keep the doors shut."}},
            {"@type": "Question", "name": "Who do I call about a power outage in Riverside, CA?",
             "acceptedAnswer": {"@type": "Answer", "text": "Riverside Public Utilities serves the entire City of Riverside with electricity. Check your breaker first, then call RPU at (951) 782-0330 (24-hour power and water emergencies) or check its outage map. If you live outside city limits and get an Edison bill, use SCE's outage status page."}},
            {"@type": "Question", "name": "What does a refrigerator service call cost in Riverside?",
             "acceptedAnswer": {"@type": "Answer", "text": "Only what shops publish: on December 7, 2026, AV Appliance Repair listed a $65 refrigerator service call ($85 for built-in models), waived with a repair. MMO Appliance Repair and MG Service say the service call is waived with a repair but do not publish the amount. Confirm when you call."}},
        ],
    })
    crumbs = [("/", "Home"), ("/riverside-county/", "Riverside County"), ("/riverside-county/riverside/", "Riverside"), (RIVERSIDE_FRIDGE_PATH, "Refrigerator repair")]
    write_page(page, layout(page, "Refrigerator Repair in Riverside, CA: Local Shops & Fees",
                            desc, body, "riverside-county", crumbs, extra_head=schema + faq))


MESA_FRIDGE_PATH = "/phoenix/mesa/refrigerator-repair/"


def page_mesa_fridge() -> None:
    """Phoenix city + appliance page: refrigerator repair in Mesa, AZ (shops re-checked on `accessed`)."""
    page = "phoenix/mesa/refrigerator-repair/index.html"
    accessed = "2026-12-04"
    src = {
        "fsis": "https://www.fsis.usda.gov/food-safety/safe-food-handling-and-preparation/food-safety-basics/refrigeration",
        "outage": "https://www.foodsafety.gov/food-safety-charts/food-safety-during-power-outage",
        "mesa_out": "https://www.mesaaz.gov/Utilities/Power-Outage",
        "srp_out": "https://www.srpnet.com/customer-service/safety/outages-storm",
        "mesa_ccr": "https://www.mesaaz.gov/files/content/public/v/14/utilities/water-wastewater/water-quality/english-water-quality-report-2025.pdf",
        "mesa_wq": "https://www.mesaaz.gov/Utilities/Water-Wastewater/Water-Quality",
        "wp_filter": "https://producthelp.whirlpool.com/Refrigeration/Water_Filter_Information/Product_Assistance/Does_the_Water_Filter_Need_to_be_Replaced%3F",
        "wp_filter2": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Bottom_Freezer_Refrigerator/Control_Usage_and_Idicator_Lights/Indicator_Alerts_and_Dispenser_Control/Replace_Filter_-_Refrigerator",
        "wp_cool": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/All_Refrigerator/Operation/Temperature_Concerns/Not_Cooling",
        "wp_loc": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Product_Info/Installation_Support/What_is_the_Proper_Location_and_Environment_for_a_Refrigerator",
        "noaa": "https://www.ncei.noaa.gov/access/services/data/v1?dataTypes=MLY-TMAX-NORMAL,MLY-TMAX-AVGNDS-GRTH100&dataset=normals-monthly-1991-2020&format=pdf&stations=USW00023183",
        "epa608": "https://www.epa.gov/section608/section-608-technician-certification-requirements",
        "epasales": "https://www.epa.gov/section608/refrigerant-sales-restriction",
    }
    # USDA FSIS and FoodSafety.gov refuse our fetcher (HTTP 403); their figures were read on 2026-12-01.
    src_accessed = {"fsis": "2026-12-01", "outage": "2026-12-01"}
    phx_metro = next(m for m in live_metros() if m["slug"] == "phoenix")
    roc_search = phx_metro.get("licenseSearchUrl") or "https://azroc.my.site.com/AZRoc/s/contractor-search"

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    def acc(key: str) -> str:
        return src_accessed.get(key, accessed)

    # Only shops re-checked tonight on their own sites. Each value: what the site says about
    # refrigerators and Mesa, the visit fee it publishes, hours, and the source URL we opened.
    checked = {
        "valley-services": (
            "Has a Mesa refrigerator page: repairs refrigerators, freezers, and ice makers; based at 535 W. Iron Ave in Mesa; says same day is usually open if you call before 3 p.m. (not guaranteed). Family business, second generation.",
            "$129 diagnostic, waived if you go ahead with the repair; says a typical repair is about $250, quoted after the diagnostic; $25 off when you book online; 1-year parts and labor warranty.",
            "6 a.m.–9 p.m., 7 days a week (Mesa page)",
            "https://www.azvalleyservices.com/refrigerator-repair-mesa-az/",
        ),
        "jerrys-affordable-appliance-repair": (
            "One-man, owner-operated shop in Mesa (85212); lists refrigerator repair and says it covers a 30-mile radius.",
            "No fee amount published; the site advertises free estimates.",
            "Mon–Fri 7 a.m.–6 p.m.; Sat 7 a.m.–noon by appointment; Sun closed",
            "https://jerrysaffordableappliancerepair.com/",
        ),
        "true-home-maintenance": (
            "Mesa HVAC and appliance company (4611 E Virginia St.); lists refrigerators, freezers, and ice makers, names Sub-Zero among brands, and says it offers same-day and emergency appliance repair at no additional cost.",
            "No diagnostic amount published on the appliance page we opened.",
            "Not published on the pages we opened (says 24/7 emergency service)",
            "https://truehomeac.com/appliances/",
        ),
        "a-and-d-appliance-repair": (
            "Homepage says family-owned and operated in Mesa for 30+ years; lists refrigerators and ice makers; serves Mesa and the East Valley. No street address published.",
            "No fee published on the homepage we opened.",
            "Not published on the homepage we opened",
            "https://ad-appliance.com/",
        ),
        "appliance-care-and-repair": (
            "Has a Mesa appliance-repair page that covers refrigerator and freezer repair; the page footer lists an office at 3707 E Southern Ave Ste 1049, Mesa 85206 (its directory profile shows the Phoenix storefront). Family-owned; 1-year parts and labor warranty on the Mesa page.",
            "$125 dispatch (service) fee, waived if you move forward with the repair (published on its Phoenix storefront page, which says Mesa-area calls are likely dispatched from Mesa).",
            "Mon–Fri 7 a.m.–7 p.m.; Sat 8 a.m.–2 p.m. (Mesa page)",
            "https://www.appliancecareandrepair.com/mesa-appliance-repair",
        ),
        "beyer-appliance-service": (
            "Tempe repair shop and parts store (2400 W Southern Ave) in business since 1992; lists refrigerators, freezers, and ice makers; Mesa is on its areas list; says it offers same-day service.",
            "No fee published on the homepage we opened.",
            "Mon, Tue, Thu, Fri 8 a.m.–5 p.m.; Wed 9 a.m.–5 p.m.; Sat–Sun closed",
            "https://beyerapplianceservice.com/",
        ),
        "e-and-j-appliance": (
            "Family-owned Tempe shop serving the East Valley since 1982; lists refrigerators and freezers and names Mesa on its site.",
            "Service call and diagnosis fee waived with repair (amount not published); 90-day labor warranty.",
            "Not published on the homepage we opened",
            "https://www.ejappliance.com/",
        ),
        "valley-wide-appliance-repair": (
            "Lists refrigerator repair; Mesa is on its service-area list. Says it gives a written quote in person before starting work.",
            "$95 service call, free if you have the shop do the repair.",
            "Mon–Fri 8 a.m.–4 p.m.; Sat–Sun closed",
            "https://www.valleywideappliancerepair.com/",
        ),
        "arizona-freeze": (
            "Owner-technician shop (you talk to the technician who does the repair); says it specializes in refrigerator repair, including ice makers and dispensers, and is EPA 608 certified for refrigerant handling. Serves Mesa.",
            "$100 service call, waived if you proceed with repairs; 12-month parts and labor warranty.",
            "Not published on the homepage we opened",
            "https://azfreeze.com/",
        ),
        "az-major-appliance": (
            "Family-owned Gilbert shop; names refrigerator repair among its specialties and Mesa among the areas it serves.",
            "$100 service call, applied toward the cost of repairs and parts.",
            "Mon–Fri 9 a.m.–4 p.m., by appointment",
            "https://azmajor.com/",
        ),
        "a-quality-refrigeration": (
            "Gilbert company (also HVAC) that lists refrigerator, freezer, and ice maker repair; Mesa is first on its South-East Valley list, with Mesa ZIP codes 85201–85215 named.",
            "No refrigerator service-call amount published on the page we opened.",
            "Mon–Fri 8 a.m.–5 p.m.; Sat emergency repairs only, upon availability",
            "https://www.aqualityrefrigeration.com/appliances",
        ),
        "rhino-appliance-repair": (
            "Gilbert shop; lists refrigerator, freezer, and ice maker repair and names Mesa; says it usually offers same-day service and gives a diagnosis and parts estimate.",
            "No fee amount published; homepage lists a 90-day labor, 1-year parts warranty.",
            "Mon–Fri 7 a.m.–7 p.m.; Sat 8 a.m.–1 p.m.; Sun closed",
            "https://rhinoappliancerepair.com/",
        ),
        "hometech-appliance-repair": (
            "Owner-operated: Joe is the owner and technician. Lists refrigerators and names Mesa among the cities served; asks you to call with your model and symptoms.",
            "No fee amount published; the site says to discuss the diagnosis charge, repair, and warranty with Joe before arranging service.",
            "Not published on the homepage we opened",
            "https://hometechappliancerepair.com/",
        ),
        "kaelric-appliance-solutions": (
            "Lists refrigerator repair and names Mesa among the cities it serves; says you hear what the repair costs before any work starts.",
            "Service call fee waived with repair (amount given before your visit is confirmed); if you decline the repair, you pay only the service call fee.",
            "Mon–Fri 8 a.m.–6 p.m. Arizona time",
            "https://www.kappliancesolutions.com/",
        ),
    }
    by_slug = {l["slug"]: l for l in listings_for_metro("phoenix")}
    shops = [by_slug[s] for s in checked if s in by_slug and "refrigerator" in by_slug[s].get("appliances", [])]
    if not shops:
        return

    def base(l: dict) -> str:
        return (l.get("address") or {}).get("city") or "Not published"

    based = [l for l in shops if base(l) == "Mesa"]
    rows = []
    for l in shops:
        what, fee, hours, url = checked[l["slug"]]
        rows.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">Based in {e(base(l))}</span></th>'
            f'<td><a href="{e(tel_href(l["phone"]))}">{e(l["phoneDisplay"])}</a></td>'
            f'<td>{e(what)}</td><td>{e(fee)}</td><td>{e(hours)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(accessed)}</span></td></tr>'
        )
    cards = "".join(listing_card(page, l) for l in shops)
    mesa = href(page, "/phoenix/mesa/")
    gilbert = href(page, "/phoenix/gilbert/")
    tempe = href(page, "/phoenix/tempe/")
    phx_fridge = href(page, "/phoenix/refrigerator-repair/")
    phx_ice = href(page, "/phoenix/ice-maker-repair/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Mesa · East Valley · Phoenix metro, Arizona</p>
      <h1>Refrigerator repair in Mesa, AZ</h1>
      <p class="lede">When a refrigerator quits in Mesa, the food comes first and the repair call second. This page covers the food-safety rules, how to check for a power outage (Mesa has two electric providers), what Mesa’s hard water can do to an ice maker and dispenser, why a garage fridge struggles here in summer, and the {len(shops)} shops in our directory that list refrigerator repair and name Mesa — {len(based)} of them based in Mesa — with the fees and hours each one publishes.</p>
      <p class="note">General information, not a diagnosis. If you smell burning, see sparks, or hear loud electrical buzzing, unplug the refrigerator (or switch off its breaker) and call a technician. Last checked: December 4, 2026.</p>
    </article>
    {registration_html(page, phx_metro)}
    <article class="prose">
      <h2>1. Protect the food first</h2>
      <ul>
        <li><strong>40 °F is the line.</strong> The USDA says a refrigerator should hold 40 °F or below, and food held above 40 °F for more than 2 hours should not be eaten. An appliance thermometer on a middle shelf tells you where you stand. {a("fsis", "Source: USDA FSIS")}.</li>
        <li><strong>Keep the doors shut.</strong> FoodSafety.gov says a refrigerator keeps food safe for up to 4 hours without power if the door stays closed, and a full freezer holds a safe temperature for about 48 hours (about 24 hours if half full). {a("outage", "Source: FoodSafety.gov")}.</li>
        <li><strong>When in doubt, throw it out.</strong> The FoodSafety.gov chart lists what to discard after more than 2 hours at 40 °F or above — meat, poultry, seafood, milk, soft cheeses, eggs, cooked leftovers, cut fruit — and what can usually be kept, such as hard cheeses, butter, and uncut produce. Never taste food to decide.</li>
      </ul>

      <h2>2. Is it the refrigerator or the power?</h2>
      <p>Mesa homes get electricity from either the City of Mesa (in its electric service area) or SRP. The city’s power-outage page lists both numbers: City of Mesa electric, 480-644-2262, and SRP, 602-236-8888, plus an outage map for each. {a("mesa_out", "Source: City of Mesa, Power Outage")}. SRP says its outage map shows areas without power and estimated restoration times. {a("srp_out", "Source: SRP, outages and storm safety")}. Your electric bill tells you which one serves your address. If only the refrigerator is dark, check that it is plugged in and that its breaker has not tripped.</p>

      <h2>3. Slow dispenser or small ice? Check the water filter first</h2>
      <p>The City of Mesa’s 2025 water quality report says City Zone water averages about 12 grains per gallon of hardness and Eastern and Southern Zone water averages 16 gpg, with 2025 samples ranging from 0.4 to 25 gpg. The report has a zone map and suggests starting a water softener at 16 gpg. {a("mesa_ccr", "Source: City of Mesa 2025 Water Quality Report (PDF)")}. If you are not on City of Mesa water, check your own provider’s report.</p>
      <p>Whirlpool recommends replacing its refrigerator water filter every 6 months, when the indicator light comes on, or as needed, and says that depending on your usage and water quality it may need to be changed more often. {a("wp_filter2", "Source: Whirlpool, Replace Filter")}. A clogged or badly installed filter can cause thin or hollow ice, low or no ice production, odd-tasting ice or water, and slow dispensing. To test it, note the water flow, remove the filter, and dispense again: if the flow noticeably increases, the filter is clogged or installed wrong. {a("wp_filter", "Source: Whirlpool, Does the water filter need to be replaced?")}. That is a cheap thing to rule out before paying for an <a href="{e(phx_ice)}">ice maker repair</a> visit.</p>

      <h2>4. Garage refrigerator in a Mesa summer</h2>
      <p>Whirlpool says its full-size refrigerators are designed for indoor household use in a location between 55 °F and 110 °F, and that operating outside that range may cause improper temperatures. {a("wp_loc", "Source: Whirlpool, proper location")}. NOAA’s 1991–2020 climate normals for Phoenix Sky Harbor, the nearest official normals station to Mesa, put the average daily high at 104.2 °F in June, 106.5 °F in July, and 105.1 °F in August, with about 111 days a year at 100 °F or hotter. {a("noaa", "Source: NOAA NCEI monthly normals, Phoenix Sky Harbor (USW00023183)")}. A closed garage is not the same as outdoor air, but if a garage refrigerator struggles only on the hottest afternoons, the location may be the problem rather than a part. Your owner’s manual says whether your model is rated for a garage; ask that before paying for a repair. Back from a summer away? Check the refrigerator before you restock it.</p>

      <h2>5. Quick checks from Whirlpool’s “Not Cooling” page</h2>
      <p>Your model may differ, so check your owner’s manual. {a("wp_cool", "Source: Whirlpool, Not Cooling")}.</p>
      <ol>
        <li><strong>Controls:</strong> they ship at a middle setting. If you change them, wait at least 24 hours before adjusting again.</li>
        <li><strong>Just installed or just moved?</strong> Allow 24 hours for the freezer to reach temperature, and check that the doors seal and no packaging is in the way.</li>
        <li><strong>Air vents:</strong> do not block the vents inside with food packages.</li>
        <li><strong>Condenser coils:</strong> in a dusty home or one with pets, the coils may need cleaning as often as every other month. Unplug the refrigerator first, remove the base grille, vacuum with a soft brush, and replace the grille.</li>
        <li><strong>Big grocery run or lots of door openings?</strong> It can take several hours for the temperature to settle after adding a lot of warm food.</li>
      </ol>

      <h2>6. Shops that list refrigerator repair and name Mesa ({len(shops)})</h2>
      <p>Every shop below is in our directory, names Mesa on a source we opened, and lists refrigerator repair. We re-checked each shop’s own website on December 4, 2026; fees and hours are copied from those pages and can change, so confirm by phone. Mesa-based shops are listed first. Not ranked.</p>
      <div class="table-scroll">
      <table>
        <thead><tr><th scope="col">Shop</th><th scope="col">Phone</th><th scope="col">What the site says about refrigerators</th><th scope="col">Published fee and terms</th><th scope="col">Published hours</th><th scope="col">Source</th></tr></thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
      </div>
    </article>
    <section class="section">
      <div class="grid grid-2">{cards}</div>
    </section>
    <article class="prose">
      <h2>7. Before you book</h2>
      <ul>
        <li><strong>Ask what the visit costs for your Mesa address.</strong> Five shops above publish a number: Valley Services’ $129 diagnostic (waived with repair), Appliance Care &amp; Repair’s $125 dispatch fee (waived if you go ahead), Arizona Freeze’s $100 service call (waived if you proceed), AZ Major Appliance’s $100 service call (applied toward the repair), and Valley Wide’s $95 service call (free with the repair). Southeast Mesa can be at the edge of some service areas, so ask about distance. Compare more on our <a href="{e(href(page, PHX_FEES_PATH))}">Phoenix-area service-call fees</a> page.</li>
        <li><strong>Get the quote before work starts.</strong> Several shops above say they quote the repair after the diagnosis and before any work. Ask for it in writing, with parts and labor and the warranty terms.</li>
        <li><strong>Check a license claim.</strong> Some shops publish an Arizona Registrar of Contractors (ROC) number, often because they also do HVAC work. We record it as the shop’s claim; you can confirm it in the <a href="{e(roc_search)}" rel="noopener noreferrer">ROC contractor search</a>.</li>
        <li><strong>If a tech says it needs refrigerant,</strong> that is sealed-system work. EPA rules require technicians who add or remove refrigerant from a household refrigerator to hold Section 608 certification (Type I or Universal), and that refrigerant can only be sold to certified technicians or their employers. {a("epa608", "EPA: Section 608 certification")}; {a("epasales", "EPA: refrigerant sales restriction")}.</li>
        <li><strong>Still under warranty?</strong> Call the manufacturer or the store you bought it from first.</li>
        <li><strong>Searching “refrigerator repair Mesa AZ”?</strong> Not every result is a local shop. Our checklist for <a href="{e(href(page, LEADMILL_PATH))}">spotting a lead-generation site</a> shows what to look for before you call.</li>
      </ul>
      <p>More options: the full <a href="{e(mesa)}">Mesa directory page</a> (washers, dryers, ovens, and more), <a href="{e(href(page, MESA_LAUNDRY_PATH))}">washer and dryer repair in Mesa</a>, <a href="{e(gilbert)}">Gilbert</a>, <a href="{e(href(page, "/phoenix/gilbert/refrigerator-repair/"))}">refrigerator repair in Gilbert</a>, <a href="{e(href(page, "/phoenix/tempe/refrigerator-repair/"))}">refrigerator repair in Tempe</a>, and <a href="{e(phx_fridge)}">refrigerator repair across the Phoenix metro</a>. Deciding whether an older refrigerator is worth fixing? See <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair or replace?</a></p>
      <p class="note">Run a Mesa-area shop that repairs refrigerators and is not here? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> or email contact@indieappliancerepair.com.</p>
    </article>
    {aff_box(page, "parts-common")}
    <article class="prose">
      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("fsis", "USDA FSIS — Refrigeration &amp; Food Safety")} (accessed {acc("fsis")})</li>
          <li>{a("outage", "FoodSafety.gov — Food Safety During Power Outage")} (accessed {acc("outage")})</li>
          <li>{a("mesa_out", "City of Mesa — Power Outage (Mesa electric and SRP numbers)")} and {a("srp_out", "SRP — Power outages and storm safety")} (accessed {accessed})</li>
          <li>{a("mesa_ccr", "City of Mesa — 2025 Water Quality Consumer Confidence Report (PDF)")}, linked from the city’s {a("mesa_wq", "Water Quality page")} (accessed {accessed})</li>
          <li>{a("wp_filter", "Whirlpool Product Help — Does the water filter need to be replaced?")} and {a("wp_filter2", "Replace Filter")} (accessed {accessed})</li>
          <li>{a("wp_loc", "Whirlpool Product Help — Proper location and environment for a refrigerator")} (accessed {accessed})</li>
          <li>{a("noaa", "NOAA NCEI — 1991–2020 monthly normals, Phoenix Sky Harbor (USW00023183), PDF")} (accessed {accessed})</li>
          <li>{a("wp_cool", "Whirlpool Product Help — Not Cooling (refrigerators)")} (accessed {accessed})</li>
          <li>{a("epa608", "U.S. EPA — Section 608 Technician Certification Requirements")} and {a("epasales", "Refrigerant Sales Restriction")} (accessed {accessed})</li>
          {"".join(f'<li><a href="{e(checked[l["slug"]][3])}" rel="noopener noreferrer">{e(l["name"])} — refrigerator services, fees, and hours</a> (accessed {accessed})</li>' for l in shops)}
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"Fridge not cooling in Mesa, AZ? Food-safety steps, SRP/Mesa outage check, hard-water ice maker tips, and {len(shops)} local shops with published fees.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Refrigerator repair shops that serve Mesa, AZ",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": absolute_url(listing_url(l))}
            for i, l in enumerate(shops)
        ],
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "How long is food safe if my refrigerator stops cooling?",
             "acceptedAnswer": {"@type": "Answer", "text": "The USDA says food held above 40 °F for more than 2 hours should not be eaten. FoodSafety.gov says a closed refrigerator keeps food safe for up to 4 hours without power, and a full freezer about 48 hours (24 if half full). Use an appliance thermometer and keep the doors shut."}},
            {"@type": "Question", "name": "Why is my refrigerator making small ice or dispensing slowly in Mesa?",
             "acceptedAnswer": {"@type": "Answer", "text": "Check the water filter first. Whirlpool says a clogged or badly installed filter can cause thin or hollow ice, low ice production, and slow dispensing, and that filters may need changing more often than every 6 months depending on water quality. The City of Mesa's 2025 water quality report lists average hardness of about 12 grains per gallon in the City Zone and 16 gpg in the Eastern and Southern Zones."}},
            {"@type": "Question", "name": "What does a refrigerator service call cost in Mesa?",
             "acceptedAnswer": {"@type": "Answer", "text": "Only what shops publish: on December 4, 2026, Valley Services listed a $129 diagnostic waived with repair, Appliance Care & Repair a $125 dispatch fee waived if you go ahead, Arizona Freeze and AZ Major Appliance a $100 service call (waived or applied toward the repair), and Valley Wide Appliance Repair a $95 service call that is free with the repair. Other shops did not publish an amount on the pages we opened. Confirm by phone."}},
        ],
    })
    crumbs = [("/", "Home"), ("/phoenix/", "Phoenix"), ("/phoenix/mesa/", "Mesa"), (MESA_FRIDGE_PATH, "Refrigerator repair")]
    write_page(page, layout(page, "Refrigerator Repair in Mesa, AZ: Local Shops & Fees",
                            desc, body, "phoenix", crumbs, extra_head=schema + faq))


SCOTTSDALE_FRIDGE_PATH = "/phoenix/scottsdale/refrigerator-repair/"


def page_scottsdale_fridge() -> None:
    """Phoenix city + appliance page: refrigerator repair in Scottsdale, AZ (shops re-checked on `accessed`)."""
    page = "phoenix/scottsdale/refrigerator-repair/index.html"
    accessed = "2026-12-09"
    src = {
        "fsis": "https://www.fsis.usda.gov/food-safety/safe-food-handling-and-preparation/food-safety-basics/refrigeration",
        "outage": "https://www.foodsafety.gov/food-safety-charts/food-safety-during-power-outage",
        "elec_map": "https://ww2.scottsdaleaz.gov/Assets/ScottsdaleAZ/General+Plan/maps/ElectricalReferenceMap.pdf",
        "aps_contact": "https://www.aps.com/en/Utility/Contact-Us",
        "srp_out": "https://www.srpnet.com/customer-service/safety/outages-storm",
        "sc_ccr": "https://www.scottsdaleaz.gov/docs/default-source/scottsdaleaz/water/water-quality/annual-reports/2025-water-quality-report.pdf",
        "sc_wq": "https://www.scottsdaleaz.gov/water/water-quality/water-quality-reports",
        "wp_filter": "https://producthelp.whirlpool.com/Refrigeration/Water_Filter_Information/Product_Assistance/Does_the_Water_Filter_Need_to_be_Replaced%3F",
        "wp_filter2": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Bottom_Freezer_Refrigerator/Control_Usage_and_Idicator_Lights/Indicator_Alerts_and_Dispenser_Control/Replace_Filter_-_Refrigerator",
        "wp_cool": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/All_Refrigerator/Operation/Temperature_Concerns/Not_Cooling",
        "wp_loc": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Product_Info/Installation_Support/What_is_the_Proper_Location_and_Environment_for_a_Refrigerator",
        "noaa": "https://www.ncei.noaa.gov/access/services/data/v1?dataTypes=MLY-TMAX-NORMAL,MLY-TMAX-AVGNDS-GRTH100&dataset=normals-monthly-1991-2020&format=pdf&stations=USW00023183",
        "epa608": "https://www.epa.gov/section608/section-608-technician-certification-requirements",
        "epasales": "https://www.epa.gov/section608/refrigerant-sales-restriction",
    }
    # USDA FSIS and FoodSafety.gov refuse our fetcher (HTTP 403); their figures were read on 2026-12-01.
    src_accessed = {"fsis": "2026-12-01", "outage": "2026-12-01"}
    phx_metro = next(m for m in live_metros() if m["slug"] == "phoenix")
    roc_search = phx_metro.get("licenseSearchUrl") or "https://azroc.my.site.com/AZRoc/s/contractor-search"

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    def acc(key: str) -> str:
        return src_accessed.get(key, accessed)

    # Only shops re-checked on `accessed` on their own sites. Each value: what the site says about
    # refrigerators and Scottsdale, the visit fee it publishes, hours, and the source URL we opened.
    checked = {
        "scottsdale-refrigeration": (
            "Scottsdale-based, family-owned company (says three generations in the appliance business); lists refrigerator and freezer repair for built-in and freestanding units, plus wine coolers and residential ice machines. Names Sub-Zero, Viking, Monogram, U-Line, and Marvel among its brands. Says you get a fixed price in writing before work starts, 7 days a week.",
            "$89.95 residential diagnostic ($59.95 for each additional appliance in the same visit), waived when you go ahead with the repair; 90-day labor warranty.",
            "Mon–Sun 8 a.m.–8 p.m.",
            "https://scottsdalerefrigeration.com/services/refrigerator-freezer-repair/",
        ),
        "anderson-appliance": (
            "Owner-operated by Steve Anderson, in the Phoenix area since 1996; focuses on luxury residential appliances, including premium refrigeration. Says it is a Viking Platinum Preferred Service Company and an authorized factory servicer for AGA, Marvel, and U-Line. A good first call for built-in brands.",
            "No fee published on the homepage we opened.",
            "Not published on the homepage we opened",
            "https://andersonappliancellc.com/",
        ),
        "all-city-appliance-repair": (
            "Has a Scottsdale page that lists refrigerator repair (leaking, not keeping food cold, noisy) and says most calls get same-day service. The pages we opened do not say who owns it.",
            "Service call is free with the repair (amount not published); site also advertises 10% off online booking.",
            "Not published on the pages we opened",
            "https://www.allcityappliancerepairservice.com/appliance-repair/scottsdale.html",
        ),
        "hillside-appliance-services": (
            "Based at 10975 E Mary Katherine Dr, Scottsdale 85259; family-owned since 2004. Lists refrigerator and freezer repair (not cooling, leaks, ice buildup), names Sub-Zero, Wolf, Thermador, Viking, Miele, and Monogram, and says it comes the same day when it can.",
            "No fee amount published on the homepage we opened; 90-day labor warranty, manufacturer warranty on parts.",
            "Mon–Fri 8 a.m.–6 p.m.; Sat 9 a.m.–2 p.m.; Sun closed",
            "https://hillsideappliancerepair.com/",
        ),
        "high-desert-appliance-repair": (
            "Locally owned and operated at 16427 N Scottsdale Rd, Scottsdale 85254; lists refrigerators and serves Scottsdale, North Phoenix, Cave Creek, Carefree, Paradise Valley, and Fountain Hills. Says its employees pass background checks and drug screenings.",
            "$89 diagnosis fee, waived when you repair with them; discounts listed for military, first responders, educators, and seniors (mention them before you pay).",
            "Mon–Fri 8 a.m.–6 p.m.; Sat 8 a.m.–2 p.m.; Sun closed",
            "https://highdesertappliancerepair.com/pricing-discounts/",
        ),
        "frost-appliance": (
            "Family-owned and in the Phoenix area since 1981; lists refrigerator repair and names Sub-Zero and Wolf among its brands. The site lists a Scottsdale office at 8390 E Via de Ventura, Suite F-110 (85258) alongside its Phoenix shop, and shows Arizona ROC number 319575.",
            "No fee published on the homepage we opened.",
            "Mon–Fri 9 a.m.–5 p.m.",
            "https://www.frostappliancerepair.com/",
        ),
        "appliance-works": (
            "Arizona family-owned company with a Scottsdale page; lists refrigerator repair and names Sub-Zero and GE Monogram among the brands it works on in Scottsdale. Shows ROC #323128 on its pages. Multi-office company (main office on N Cave Creek Rd in Phoenix), so ask which office and technician will come.",
            "No fee published on the Scottsdale page we opened.",
            "Not published on the Scottsdale page we opened",
            "https://applianceworksaz.com/scottsdale-appliance-repair/",
        ),
        "lux-appliance-care": (
            "North Phoenix-based, family-owned company founded in 2021; lists refrigerator and freezer repair and names Scottsdale among its service areas. Says it offers same-day service based on availability and a warranty on parts and labor.",
            "Charges a service call fee (amount not published) that is applied to the repair cost if you go ahead.",
            "Mon–Fri 8 a.m.–6 p.m.; Sat–Sun 9 a.m.–6 p.m.",
            "https://luxappliancecare.com/",
        ),
        "robbys-appliance-repair": (
            "Owner-operated Phoenix business (10 years) that lists refrigerator and freezer repair and names Scottsdale among the cities it serves. Says same-day appointments are available and you work with the owner. Veterans get 10% off and seniors 5%.",
            "$75 service fee, waived if you have the repair done.",
            "Mon–Fri 8 a.m.–5 p.m.; Sat–Sun 9 a.m.–2 p.m.",
            "https://www.robbysappliancerepair.com/",
        ),
        "arizona-freeze": (
            "Owner-technician shop (you talk to the technician who does the repair); says it specializes in refrigerator repair, including ice makers and dispensers, and is EPA 608 certified for refrigerant handling. Names Scottsdale among the cities it serves and says to call before noon for same-day service.",
            "$100 service call, waived if you proceed with repairs; 12-month parts and labor warranty.",
            "Not published on the homepage we opened",
            "https://azfreeze.com/",
        ),
        "kaelric-appliance-solutions": (
            "Has a Scottsdale refrigerator page and lists ZIP codes 85250–85266 for Scottsdale. Says you hear what the repair costs before any work starts. Note: it says it does not take on sealed-system, compressor, or refrigerant work, so ask whether your problem is one it handles.",
            "Service call fee waived with repair (amount given before your visit is confirmed); if you decline the repair, you pay only the service call fee.",
            "Mon–Fri 8 a.m.–6 p.m. Arizona time",
            "https://www.kappliancesolutions.com/service-areas",
        ),
    }
    by_slug = {l["slug"]: l for l in listings_for_metro("phoenix")}
    shops = [by_slug[s] for s in checked if s in by_slug and "refrigerator" in by_slug[s].get("appliances", [])]
    if not shops:
        return

    def base(l: dict) -> str:
        return (l.get("address") or {}).get("city") or "Not published"

    based = [l for l in shops if base(l) == "Scottsdale"]
    rows = []
    for l in shops:
        what, fee, hours, url = checked[l["slug"]]
        rows.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">Based in {e(base(l))}</span></th>'
            f'<td><a href="{e(tel_href(l["phone"]))}">{e(l["phoneDisplay"])}</a></td>'
            f'<td>{e(what)}</td><td>{e(fee)}</td><td>{e(hours)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(accessed)}</span></td></tr>'
        )
    cards = "".join(listing_card(page, l) for l in shops)
    scottsdale = href(page, "/phoenix/scottsdale/")
    mesa_fridge = href(page, "/phoenix/mesa/refrigerator-repair/")
    tempe = href(page, "/phoenix/tempe/")
    phx_fridge = href(page, "/phoenix/refrigerator-repair/")
    phx_ice = href(page, "/phoenix/ice-maker-repair/")
    sz = href(page, "/best/sub-zero/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Scottsdale · Phoenix metro, Arizona</p>
      <h1>Refrigerator repair in Scottsdale, AZ</h1>
      <p class="lede">When a refrigerator quits in Scottsdale, the food comes first and the repair call second. This page covers the food-safety rules, how to tell whether it is your refrigerator or the power (Scottsdale is split between two electric companies), what Scottsdale’s hard water can do to an ice maker and dispenser, why a garage fridge struggles here in summer, and the {len(shops)} shops in our directory that list refrigerator repair and name Scottsdale — {len(based)} of them based in Scottsdale — with the fees and hours each one publishes.</p>
      <p class="note">General information, not a diagnosis. If you smell burning, see sparks, or hear loud electrical buzzing, unplug the refrigerator (or switch off its breaker) and call a technician. Last checked: December 9, 2026.</p>
    </article>
    {registration_html(page, phx_metro)}
    <article class="prose">
      <h2>1. Protect the food first</h2>
      <ul>
        <li><strong>40 °F is the line.</strong> The USDA says a refrigerator should hold 40 °F or below, and food held above 40 °F for more than 2 hours should not be eaten. An appliance thermometer on a middle shelf tells you where you stand. {a("fsis", "Source: USDA FSIS")}.</li>
        <li><strong>Keep the doors shut.</strong> FoodSafety.gov says a refrigerator keeps food safe for up to 4 hours without power if the door stays closed, and a full freezer holds a safe temperature for about 48 hours (about 24 hours if half full). {a("outage", "Source: FoodSafety.gov")}.</li>
        <li><strong>When in doubt, throw it out.</strong> The FoodSafety.gov chart lists what to discard after more than 2 hours at 40 °F or above — meat, poultry, seafood, milk, soft cheeses, eggs, cooked leftovers, cut fruit — and what can usually be kept, such as hard cheeses, butter, and uncut produce. Never taste food to decide.</li>
      </ul>

      <h2>2. Is it the refrigerator or the power?</h2>
      <p>Scottsdale has no city electric company; two utilities split the city. The City of Scottsdale’s General Plan electrical map shades the areas served by SRP and the areas served by APS, and the dividing line does not follow a single street. {a("elec_map", "Source: City of Scottsdale, Electrical Reference Map (PDF)")}. Your electric bill, or the address lookup on either utility’s site, tells you which one is yours.</p>
      <ul>
        <li><strong>SRP:</strong> call (602) 236-8888, available 24 hours a day, 7 days a week; SRP’s outage map shows areas without power, customers affected, and estimated restoration times. {a("srp_out", "Source: SRP, power outages and storm safety")}.</li>
        <li><strong>APS:</strong> its Contact Us page lists an outage hotline of 602-371-3680 or 855-688-2437. {a("aps_contact", "Source: APS, Contact Us")}. If you see a downed power line, stay away and call 911.</li>
      </ul>
      <p>If only the refrigerator is dark, check that it is plugged in and that its breaker has not tripped.</p>

      <h2>3. Slow dispenser or small ice? Check the water filter first</h2>
      <p>Scottsdale Water’s 2025 Water Quality Report lists approximate hardness of 13–15 grains per gallon south of Indian School Road, and 13–17 grains per gallon from Indian School Road north (about 215–290 mg/L). {a("sc_ccr", "Source: Scottsdale Water 2025 Water Quality Report (PDF)")}. If your home is not on Scottsdale Water, check your own provider’s report.</p>
      <p>Whirlpool recommends replacing its refrigerator water filter every 6 months, when the indicator light comes on, or as needed, and says that depending on your usage and water quality it may need to be changed more often. {a("wp_filter2", "Source: Whirlpool, Replace Filter")}. A clogged or badly installed filter can cause thin or hollow ice, low or no ice production, odd-tasting ice or water, and slow dispensing. To test it, note the water flow, remove the filter, and dispense again: if the flow noticeably increases, the filter is clogged or installed wrong. {a("wp_filter", "Source: Whirlpool, Does the water filter need to be replaced?")}. That is a cheap thing to rule out before paying for an <a href="{e(phx_ice)}">ice maker repair</a> visit.</p>

      <h2>4. Garage or patio refrigerator in a Scottsdale summer</h2>
      <p>Whirlpool says its full-size refrigerators are designed for indoor household use in a location between 55 °F and 110 °F, and that operating outside that range may cause improper temperatures. {a("wp_loc", "Source: Whirlpool, proper location")}. NOAA’s 1991–2020 climate normals for Phoenix Sky Harbor, the official normals station we use across our Phoenix pages, put the average daily high at 104.2 °F in June, 106.5 °F in July, and 105.1 °F in August, with about 111 days a year at 100 °F or hotter. {a("noaa", "Source: NOAA NCEI monthly normals, Phoenix Sky Harbor (USW00023183)")}. A closed garage is not the same as outdoor air, but if a garage refrigerator struggles only on the hottest afternoons, the location may be the problem rather than a part. Your owner’s manual says whether your model is rated for a garage or covered patio; check that before paying for a repair. Back from a summer away? Check the refrigerator before you restock it.</p>

      <h2>5. Quick checks from Whirlpool’s “Not Cooling” page</h2>
      <p>Your model may differ, so check your owner’s manual. {a("wp_cool", "Source: Whirlpool, Not Cooling")}.</p>
      <ol>
        <li><strong>Controls:</strong> they ship at a middle setting. If you change them, wait at least 24 hours before adjusting again.</li>
        <li><strong>Just installed or just moved?</strong> Allow 24 hours for the freezer to reach temperature, and check that the doors seal and no packaging is in the way.</li>
        <li><strong>Air vents:</strong> do not block the vents inside with food packages.</li>
        <li><strong>Condenser coils:</strong> in a dusty home or one with pets, the coils may need cleaning as often as every other month. Unplug the refrigerator first, remove the base grille, vacuum with a soft brush, and replace the grille.</li>
        <li><strong>Big grocery run or lots of door openings?</strong> It can take several hours for the temperature to settle after adding a lot of warm food.</li>
      </ol>

      <h2>6. Built-in or luxury refrigerator? Ask before you book</h2>
      <p>Scottsdale kitchens often have built-in refrigeration. Several shops below name Sub-Zero, Wolf, Viking, Monogram, or U-Line on their own sites, and one says it is a Viking Platinum Preferred Service Company. Those are the shops’ own claims, so ask whether the technician has worked on your exact model, and call the manufacturer first if the unit is still under warranty. Our <a href="{e(sz)}">Sub-Zero page</a> lists Phoenix-area shops whose sites mention that brand.</p>

      <h2>7. Shops that list refrigerator repair and name Scottsdale ({len(shops)})</h2>
      <p>Every shop below is in our directory, names Scottsdale on a source we opened, and lists refrigerator repair. We re-checked each shop’s own website on December 9, 2026; fees and hours are copied from those pages and can change, so confirm by phone. Scottsdale-based shops are listed first. Not ranked.</p>
      <div class="table-scroll">
      <table>
        <thead><tr><th scope="col">Shop</th><th scope="col">Phone</th><th scope="col">What the site says about refrigerators</th><th scope="col">Published fee and terms</th><th scope="col">Published hours</th><th scope="col">Source</th></tr></thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
      </div>
    </article>
    <section class="section">
      <div class="grid grid-2">{cards}</div>
    </section>
    <article class="prose">
      <h2>8. Before you book</h2>
      <ul>
        <li><strong>Ask what the visit costs for your address.</strong> Four shops above publish a number: Scottsdale Refrigeration’s $89.95 diagnostic (waived with repair), High Desert’s $89 diagnosis fee (waived if you repair with them), Robby’s $75 service fee (waived with repair), Arizona Freeze’s $100 service call (waived if you proceed), and several others say the fee is waived or applied to the repair without giving an amount. North Scottsdale and the Carefree and Cave Creek edge can be at the far end of some service areas, so ask about distance. Compare more on our <a href="{e(href(page, PHX_FEES_PATH))}">Phoenix-area service-call fees</a> page.</li>
        <li><strong>Get the quote before work starts.</strong> Several shops above say they quote the repair after the diagnosis and before any work. Ask for it in writing, with parts and labor and the warranty terms.</li>
        <li><strong>Check a license claim.</strong> Some shops publish an Arizona Registrar of Contractors (ROC) number, often because they also do HVAC work. We record it as the shop’s claim; you can confirm it in the <a href="{e(roc_search)}" rel="noopener noreferrer">ROC contractor search</a>. Our <a href="{e(href(page, "/guides/check-arizona-roc-license/"))}">Arizona ROC guide</a> walks through it.</li>
        <li><strong>If a tech says it needs refrigerant,</strong> that is sealed-system work. EPA rules require technicians who add or remove refrigerant from a household refrigerator to hold Section 608 certification (Type I or Universal), and that refrigerant can only be sold to certified technicians or their employers. {a("epa608", "EPA: Section 608 certification")}; {a("epasales", "EPA: refrigerant sales restriction")}. Some shops, such as Kaelric above, say they do not do sealed-system work at all.</li>
        <li><strong>Still under warranty?</strong> Call the manufacturer or the store you bought it from first.</li>
        <li><strong>Searching “refrigerator repair Scottsdale AZ”?</strong> Not every result is a local shop. Our checklist for <a href="{e(href(page, LEADMILL_PATH))}">spotting a lead-generation site</a> shows what to look for before you call.</li>
      </ul>
      <p>More options: the full <a href="{e(scottsdale)}">Scottsdale directory page</a> (washers, dryers, ovens, and more), <a href="{e(mesa_fridge)}">refrigerator repair in Mesa</a>, <a href="{e(tempe)}">Tempe</a>, and <a href="{e(phx_fridge)}">refrigerator repair across the Phoenix metro</a>. Deciding whether an older refrigerator is worth fixing? See <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair or replace?</a></p>
      <p class="note">Run a Scottsdale-area shop that repairs refrigerators and is not here? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> or email contact@indieappliancerepair.com.</p>
    </article>
    {aff_box(page, "parts-common")}
    <article class="prose">
      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("fsis", "USDA FSIS — Refrigeration &amp; Food Safety")} (accessed {acc("fsis")})</li>
          <li>{a("outage", "FoodSafety.gov — Food Safety During Power Outage")} (accessed {acc("outage")})</li>
          <li>{a("elec_map", "City of Scottsdale — General Plan, Electrical Reference Map (PDF)")}, {a("srp_out", "SRP — Power outages and storm safety")}, and {a("aps_contact", "APS — Contact Us")} (accessed {accessed})</li>
          <li>{a("sc_ccr", "Scottsdale Water — 2025 Water Quality Report (PDF)")}, linked from {a("sc_wq", "Scottsdale Water quality reports")} (accessed {accessed})</li>
          <li>{a("wp_filter", "Whirlpool Product Help — Does the water filter need to be replaced?")} and {a("wp_filter2", "Replace Filter")} (accessed {accessed})</li>
          <li>{a("wp_loc", "Whirlpool Product Help — Proper location and environment for a refrigerator")} (accessed {accessed})</li>
          <li>{a("noaa", "NOAA NCEI — 1991–2020 monthly normals, Phoenix Sky Harbor (USW00023183), PDF")} (accessed {accessed})</li>
          <li>{a("wp_cool", "Whirlpool Product Help — Not Cooling (refrigerators)")} (accessed {accessed})</li>
          <li>{a("epa608", "U.S. EPA — Section 608 Technician Certification Requirements")} and {a("epasales", "Refrigerant Sales Restriction")} (accessed {accessed})</li>
          {"".join(f'<li><a href="{e(checked[l["slug"]][3])}" rel="noopener noreferrer">{e(l["name"])} — refrigerator services, fees, and hours</a> (accessed {accessed})</li>' for l in shops)}
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"Fridge not cooling in Scottsdale, AZ? Food-safety steps, SRP/APS outage check, hard-water ice maker tips, and {len(shops)} local shops with published fees.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Refrigerator repair shops that serve Scottsdale, AZ",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": absolute_url(listing_url(l))}
            for i, l in enumerate(shops)
        ],
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "How long is food safe if my refrigerator stops cooling?",
             "acceptedAnswer": {"@type": "Answer", "text": "The USDA says food held above 40 °F for more than 2 hours should not be eaten. FoodSafety.gov says a closed refrigerator keeps food safe for up to 4 hours without power, and a full freezer about 48 hours (24 if half full). Use an appliance thermometer and keep the doors shut."}},
            {"@type": "Question", "name": "Is Scottsdale on SRP or APS power?",
             "acceptedAnswer": {"@type": "Answer", "text": "Both. The City of Scottsdale's General Plan electrical map shows areas served by SRP and areas served by APS, and the line does not follow one street. Check your electric bill. SRP's outage line is (602) 236-8888; APS lists an outage hotline of 602-371-3680 or 855-688-2437."}},
            {"@type": "Question", "name": "Why is my refrigerator making small ice or dispensing slowly in Scottsdale?",
             "acceptedAnswer": {"@type": "Answer", "text": "Check the water filter first. Whirlpool says a clogged or badly installed filter can cause thin or hollow ice, low ice production, and slow dispensing, and that filters may need changing more often than every 6 months depending on water quality. Scottsdale Water's 2025 report lists approximate hardness of 13 to 17 grains per gallon."}},
            {"@type": "Question", "name": "What does a refrigerator service call cost in Scottsdale?",
             "acceptedAnswer": {"@type": "Answer", "text": "Only what shops publish: on December 9, 2026, Scottsdale Refrigeration listed an $89.95 residential diagnostic waived with repair, High Desert Appliance Repair an $89 diagnosis fee waived with repair, Robby's Appliance Repair a $75 service fee waived with repair, and Arizona Freeze a $100 service call waived if you proceed. Other shops did not publish an amount on the pages we opened. Confirm by phone."}},
        ],
    })
    crumbs = [("/", "Home"), ("/phoenix/", "Phoenix"), ("/phoenix/scottsdale/", "Scottsdale"), (SCOTTSDALE_FRIDGE_PATH, "Refrigerator repair")]
    write_page(page, layout(page, "Refrigerator Repair in Scottsdale, AZ: Local Shops & Fees",
                            desc, body, "phoenix", crumbs, extra_head=schema + faq))


MURRIETA_FRIDGE_PATH = "/riverside-county/murrieta/refrigerator-repair/"


def page_murrieta_fridge() -> None:
    """Riverside County city + appliance page: refrigerator repair in Murrieta (shops re-checked on `accessed`)."""
    page = "riverside-county/murrieta/refrigerator-repair/index.html"
    accessed = "2026-12-09"
    shop_accessed = {"dons-appliances": "2026-12-11"}
    src = {
        "fsis": "https://www.fsis.usda.gov/food-safety/safe-food-handling-and-preparation/food-safety-basics/refrigeration",
        "outage": "https://www.foodsafety.gov/food-safety-charts/food-safety-during-power-outage",
        "city_util": "https://www.murrietaca.gov/DocumentCenter/View/16623/Utility-and-School-District-Contact-Information-PDF",
        "sce_out": "https://www.sce.com/outages-safety/outage-center/check-outage-status",
        "wmwd_ccr": "https://ear.waterboards.ca.gov/Home/ViewCCR?PwsID=CA3310049&Year=2025&isCert=false",
        "rcwd": "https://www.ranchowater.com/DocumentCenter/View/10695/CCR-2025-sm",
        "wp_filter": "https://producthelp.whirlpool.com/Refrigeration/Water_Filter_Information/Product_Assistance/Does_the_Water_Filter_Need_to_be_Replaced%3F",
        "wp_filter2": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Bottom_Freezer_Refrigerator/Control_Usage_and_Idicator_Lights/Indicator_Alerts_and_Dispenser_Control/Replace_Filter_-_Refrigerator",
        "wp_cool": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/All_Refrigerator/Operation/Temperature_Concerns/Not_Cooling",
        "wp_loc": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Product_Info/Installation_Support/What_is_the_Proper_Location_and_Environment_for_a_Refrigerator",
        "epa608": "https://www.epa.gov/section608/section-608-technician-certification-requirements",
        "epasales": "https://www.epa.gov/section608/refrigerant-sales-restriction",
        "bhgs": "https://www.bhgs.dca.ca.gov/consumers/ear.html",
    }
    # USDA FSIS and FoodSafety.gov refuse our fetcher (HTTP 403); their figures were read on 2026-12-01.
    # Whirlpool, EPA, BHGS, and Rancho Water pages were read for the Temecula page on 2026-12-03.
    src_accessed = {"fsis": "2026-12-01", "outage": "2026-12-01", "rcwd": "2026-12-03", "wp_filter": "2026-12-03",
                    "wp_filter2": "2026-12-03", "wp_cool": "2026-12-03", "wp_loc": "2026-12-03", "epa608": "2026-12-03",
                    "epasales": "2026-12-03", "bhgs": "2026-12-03", "sce_out": "2026-12-03"}

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    def acc(key: str) -> str:
        return src_accessed.get(key, accessed)

    # Only shops re-checked tonight on their own sites, and only if that site names Murrieta.
    checked = {
        "inland-valley-appliance-service": (
            "Murrieta family business (mailing address on Washington Ave, Murrieta); lists refrigerator repair and names Murrieta among the cities it serves. Publishes License #A43064.",
            "No amount published on the homepage we opened.",
            "Mon–Fri 8 a.m.–5 p.m.",
            "https://inlandvalleyappliance.com/",
        ),
        "dons-appliances": (
            "Lists refrigerator repair among its services (not cooling or leaking) and names Murrieta, Temecula, Wildomar, Menifee, Lake Elsinore, French Valley, Winchester, and Canyon Lake. Family-owned; also has a Long Beach office. Advertises a 1-year warranty.",
            "No amount published; its Nextdoor page says the service fee is guaranteed for 30 days, so same-issue follow-up work in that time has no extra service-visit charge.",
            "Service: Mon–Fri 8 a.m.–7 p.m.; Sat by availability; Sun closed",
            "https://donsappliancessocal.com/request-service/",
        ),
        "assured-appliance-repair": (
            "Lists refrigerators among the appliances it services and names Murrieta on its list of southwest Riverside County communities. Owner Michael says he is a Temecula Valley native; it strives for same-day or next-day service but says it cannot promise same day every time.",
            "No fee published on the homepage we opened.",
            "Not published on the homepage we opened",
            "https://www.assuredappliancerepair.com/",
        ),
        "adessa-appliance-repair": (
            "Refrigerator repair for not cooling, leaking, or noise; says same-day service is available for all major brands. Family-owned; names French Valley, Temecula, and Murrieta.",
            "No fee amount published; the site advertises a 6-month warranty.",
            "Mon–Thu 8 a.m.–6 p.m.; Fri 8 a.m.–5 p.m.; Sun emergency only",
            "https://adessaappliance.com/",
        ),
        "socal-appliance-co": (
            "Lists refrigerators among the appliances it repairs and names Murrieta among its service areas; address line reads Temecula, CA. Says it is BEAR certified, licensed, and insured (no registration number on the homepage).",
            "No fee published on the homepage we opened.",
            "Says it is available 24 hours a day, 7 days a week, including weekends and holidays",
            "https://socalapplianceco.com/",
        ),
        "nash-appliance-group": (
            "Lists refrigerator and freezer repair and names Murrieta among the cities it serves; brands named include Sub-Zero, Wolf, Viking, LG, and Samsung. No street address on the homepage.",
            "$79 diagnostic fee, waived with repair.",
            "Mon–Sat 9 a.m.–8 p.m.; Sun closed",
            "https://nashappliance.com/",
        ),
        "appliance-showroom-hemet": (
            "Hemet appliance store with an in-house service department that lists refrigerators and freezers. Murrieta is in its farthest rate tier.",
            "$129 service call for Temecula, Murrieta, Wildomar, and Lake Elsinore on its published rate list; basic labor is listed as the initial visit plus $99.",
            "Store: Mon–Fri 9 a.m.–5 p.m.; Sat 9 a.m.–3 p.m.; Sun closed",
            "https://www.applianceshowroom.com/copy-of-sales",
        ),
    }
    rc_metro = next(m for m in live_metros() if m["slug"] == "riverside-county")
    by_slug = {l["slug"]: l for l in listings_for_metro("riverside-county")}
    shops = [by_slug[s] for s in checked if s in by_slug and "refrigerator" in by_slug[s].get("appliances", [])]
    if not shops:
        return

    def base(l: dict) -> str:
        return (l.get("address") or {}).get("city") or "Not published"

    based = [l for l in shops if base(l) == "Murrieta"]
    rows = []
    for l in shops:
        what, fee, hours, url = checked[l["slug"]]
        rows.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">Based in {e(base(l))}</span></th>'
            f'<td><a href="{e(tel_href(l["phone"]))}">{e(l["phoneDisplay"])}</a></td>'
            f'<td>{e(what)}</td><td>{e(fee)}</td><td>{e(hours)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(shop_accessed.get(l["slug"], accessed))}</span></td></tr>'
        )
    cards = "".join(listing_card(page, l) for l in shops)
    tims = by_slug.get("tims-fridge-repair")
    tims_note = (f' <a href="{e(href(page, listing_url(tims)))}">Tim’s Fridge Repair</a> (Menifee, a refrigerator specialist) is in our directory for this area, but its website did not load for our checker tonight, so it is not in the table; call to confirm it serves your Murrieta address.'
                 if tims else "")
    mur = href(page, "/riverside-county/murrieta/")
    tem_fridge = href(page, TEMECULA_FRIDGE_PATH)
    rc_fridge = href(page, "/riverside-county/refrigerator-repair/")
    rc_ice = href(page, "/riverside-county/ice-maker-repair/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Murrieta · Southwest Riverside County, California</p>
      <h1>Refrigerator repair in Murrieta, CA</h1>
      <p class="lede">When a refrigerator stops cooling in Murrieta, protect the food first, then rule out the power and the water filter before you pay for a visit. This page covers the food-safety rules, which utilities serve Murrieta, a quick SCE outage check, the checks Whirlpool suggests before you book, and the {len(shops)} shops in our directory whose own sites list refrigerator repair and name Murrieta — {len(based)} of them based in Murrieta — with the fees and hours each one publishes.</p>
      <p class="note">General information, not a diagnosis. If you smell burning, see sparks, or hear loud electrical buzzing, unplug the refrigerator (or switch off its breaker) and call a technician. Last checked: December 9, 2026.</p>
    </article>
    {sponsor_banner_html(page, "riverside-county")}{registration_html(page, rc_metro)}
    <article class="prose">
      <h2>1. Protect the food first</h2>
      <ul>
        <li><strong>40 °F is the line.</strong> The USDA says a refrigerator should hold 40 °F or below, and food held above 40 °F for more than 2 hours should not be eaten. An appliance thermometer on a middle shelf tells you where you stand. {a("fsis", "Source: USDA FSIS")}.</li>
        <li><strong>Keep the doors shut.</strong> FoodSafety.gov says a refrigerator keeps food safe for up to 4 hours without power if the door stays closed, and a full freezer holds a safe temperature for about 48 hours (about 24 hours if half full). {a("outage", "Source: FoodSafety.gov")}.</li>
        <li><strong>When in doubt, throw it out.</strong> The FoodSafety.gov chart lists what to discard after more than 2 hours at 40 °F or above — meat, poultry, seafood, milk, soft cheeses, eggs, cooked leftovers, cut fruit. Never taste food to decide.</li>
      </ul>

      <h2>2. Is it the refrigerator or the power?</h2>
      <p>The City of Murrieta’s utility contact sheet (revised June 2026) lists Southern California Edison as the electric company, at 1-800-655-4555. {a("city_util", "Source: City of Murrieta utility information (PDF)")}. If the lights are out too, or a neighbor has lost power, check your address on {a("sce_out", "SCE’s outage status page")} before you book a repair. If only the refrigerator is dark, check that it is plugged in and that its breaker has not tripped.</p>

      <h2>3. Slow dispenser or small ice? Know your water district, then check the filter</h2>
      <p>Murrieta does not have a single water provider. The same city sheet lists four water districts with service boundaries inside the city: Western Municipal Water District, Eastern Municipal Water District, Elsinore Valley Municipal Water District, and Rancho California Water District. {a("city_util", "Source: City of Murrieta utility information (PDF)")}. Your water bill tells you which one serves your address, and each district publishes an annual water quality report with its hardness figures.</p>
      <ul>
        <li><strong>Western Water (Murrieta service area):</strong> its 2025 water quality report says Murrieta customers receive a blend of imported water and groundwater from two wells. {a("wmwd_ccr", "Source: Western Water 2025 report")}.</li>
        <li><strong>Rancho Water:</strong> its 2025 report lists hardness of 228–232 mg/L (average 230) for imported water and 5–340 mg/L (average 151) for district wells. {a("rcwd", "Source: Rancho Water 2025 Consumer Confidence Report (PDF)")}.</li>
      </ul>
      <p>Whirlpool recommends replacing its refrigerator water filter every 6 months, when the indicator light comes on, or as needed, and says that depending on usage and water quality it may need changing more often. {a("wp_filter2", "Source: Whirlpool, Replace Filter")}. A clogged or badly installed filter can cause thin or hollow ice, low or no ice production, and slow dispensing. To test it, note the water flow, remove the filter, and dispense again: if the flow noticeably increases, the filter is clogged or installed wrong. {a("wp_filter", "Source: Whirlpool, Does the water filter need to be replaced?")}. That is a cheap thing to rule out before paying for an <a href="{e(rc_ice)}">ice maker repair</a> visit.</p>

      <h2>4. Garage refrigerator in a Murrieta summer</h2>
      <p>Whirlpool says its full-size refrigerators are designed for indoor household use in a location between 55 °F and 110 °F, and that operating outside that range may cause improper temperatures. {a("wp_loc", "Source: Whirlpool, proper location")}. A closed garage on a hot afternoon can run well above the house. If a garage refrigerator struggles only on the hottest days, the location may be the problem rather than a part. Your owner’s manual says whether your model is rated for a garage; ask that before paying for a repair.</p>

      <h2>5. Quick checks from Whirlpool’s “Not Cooling” page</h2>
      <p>Your model may differ, so check your owner’s manual. {a("wp_cool", "Source: Whirlpool, Not Cooling")}.</p>
      <ol>
        <li><strong>Controls:</strong> they ship at a middle setting. If you change them, wait at least 24 hours before adjusting again.</li>
        <li><strong>Just installed or just moved?</strong> Allow 24 hours for the freezer to reach temperature, and check that the doors seal and no packaging is in the way.</li>
        <li><strong>Air vents:</strong> do not block the vents inside with food packages.</li>
        <li><strong>Condenser coils:</strong> in a dusty home or one with pets, the coils may need cleaning as often as every other month. Unplug the refrigerator first, remove the base grille, vacuum with a soft brush, and replace the grille.</li>
        <li><strong>Big grocery run or lots of door openings?</strong> It can take several hours for the temperature to settle after adding a lot of warm food.</li>
      </ol>

      <h2>6. Shops that list refrigerator repair and name Murrieta ({len(shops)})</h2>
      <p>Every shop below is in our directory, names Murrieta on its own website, and lists refrigerator repair. We re-checked each site on December 9, 2026 (Don’s Appliances on December 11, 2026); fees and hours are copied from those pages and can change, so confirm when you call. Murrieta-based shops are listed first. Not ranked.{tims_note}</p>
      <div class="table-scroll">
      <table>
        <thead><tr><th scope="col">Shop</th><th scope="col">Phone</th><th scope="col">What the site says about refrigerators</th><th scope="col">Published fee and terms</th><th scope="col">Published hours</th><th scope="col">Source</th></tr></thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
      </div>
    </article>
    <section class="section">
      <div class="grid grid-2">{cards}</div>
    </section>
    <article class="prose">
      <h2>7. Before you book</h2>
      <ul>
        <li><strong>Ask what the visit costs for a Murrieta address.</strong> Two shops above publish a number: NaSh Appliance Group’s $79 diagnostic (waived with repair) and Appliance Showroom’s $129 service call for Murrieta. Compare more on our <a href="{e(href(page, FEES_PATH))}">Riverside County service-call fees</a> page.</li>
        <li><strong>Get the estimate in writing.</strong> The BHGS consumer guide says California service dealers must give you a written estimate, including the total price, before repairs. {a("bhgs", "Source: BHGS consumer guide")}. Ask for the shop’s BHGS registration number and <a href="{e(href(page, BHGS_GUIDE_PATH))}">look it up</a>.</li>
        <li><strong>If a tech says it needs refrigerant,</strong> that is sealed-system work. EPA rules require technicians who add or remove refrigerant from a household refrigerator to hold Section 608 certification (Type I or Universal), and that refrigerant can only be sold to certified technicians or their employers. {a("epa608", "EPA: Section 608 certification")}; {a("epasales", "EPA: refrigerant sales restriction")}.</li>
        <li><strong>Still under warranty?</strong> Call the manufacturer or the store you bought it from first.</li>
        <li><strong>Searching “refrigerator repair Murrieta”?</strong> Not every result is a local shop. Our checklist for <a href="{e(href(page, LEADMILL_PATH))}">spotting a lead-generation site</a> shows what to look for before you call.</li>
      </ul>
      <p>More options: the full <a href="{e(mur)}">Murrieta directory page</a> (washers, dryers, ovens, and more), <a href="{e(tem_fridge)}">refrigerator repair in Temecula</a>, <a href="{e(href(page, "/riverside-county/menifee/refrigerator-repair/"))}">refrigerator repair in Menifee</a>, <a href="{e(MURRIETA_LAUNDRY_PATH)}">washer and dryer repair in Murrieta</a>, <a href="{e(href(page, MURRIETA_OVEN_PATH))}">oven and range repair in Murrieta</a>, and <a href="{e(rc_fridge)}">refrigerator repair across Riverside County</a>. Deciding whether an older refrigerator is worth fixing? See <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair or replace?</a></p>
      <p class="note">Run a Murrieta-area shop that repairs refrigerators and is not here? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> or email contact@indieappliancerepair.com.</p>
    </article>
    {aff_box(page, "parts-common")}
    <article class="prose">
      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("fsis", "USDA FSIS — Refrigeration &amp; Food Safety")} (accessed {acc("fsis")})</li>
          <li>{a("outage", "FoodSafety.gov — Food Safety During Power Outage")} (accessed {acc("outage")})</li>
          <li>{a("city_util", "City of Murrieta — Utility and School District Contact Information (PDF, revised 06/2026)")} (accessed {acc("city_util")})</li>
          <li>{a("sce_out", "SCE outage status")} (accessed {acc("sce_out")})</li>
          <li>{a("wmwd_ccr", "Western Municipal Water District — 2025 Annual Water Quality Report (State Water Board copy)")} (accessed {acc("wmwd_ccr")})</li>
          <li>{a("rcwd", "Rancho California Water District — 2025 Consumer Confidence Report (PDF)")} (accessed {acc("rcwd")})</li>
          <li>{a("wp_filter", "Whirlpool Product Help — Does the water filter need to be replaced?")} and {a("wp_filter2", "Replace Filter")} (accessed {acc("wp_filter")})</li>
          <li>{a("wp_loc", "Whirlpool Product Help — Proper location and environment for a refrigerator")} (accessed {acc("wp_loc")})</li>
          <li>{a("wp_cool", "Whirlpool Product Help — Not Cooling (refrigerators)")} (accessed {acc("wp_cool")})</li>
          <li>{a("epa608", "U.S. EPA — Section 608 Technician Certification Requirements")} and {a("epasales", "Refrigerant Sales Restriction")} (accessed {acc("epa608")})</li>
          <li>{a("bhgs", "BHGS — A Consumer Guide to Electronic and Appliance Repair")} (accessed {acc("bhgs")})</li>
          {"".join(f'<li><a href="{e(checked[l["slug"]][3])}" rel="noopener noreferrer">{e(l["name"])} — refrigerator services, fees, and hours</a> (accessed {shop_accessed.get(l["slug"], accessed)})</li>' for l in shops)}
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"Fridge not cooling in Murrieta? Food-safety steps, SCE outage check, which water district serves you, and {len(shops)} local shops with published fees and hours.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Refrigerator repair shops that serve Murrieta, CA",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": absolute_url(listing_url(l))}
            for i, l in enumerate(shops)
        ],
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "How long is food safe if my refrigerator stops cooling?",
             "acceptedAnswer": {"@type": "Answer", "text": "The USDA says food held above 40 °F for more than 2 hours should not be eaten. FoodSafety.gov says a closed refrigerator keeps food safe for up to 4 hours without power, and a full freezer about 48 hours (24 if half full). Use an appliance thermometer and keep the doors shut."}},
            {"@type": "Question", "name": "Who provides electricity and water in Murrieta?",
             "acceptedAnswer": {"@type": "Answer", "text": "The City of Murrieta's utility sheet (revised June 2026) lists Southern California Edison for electricity and four water districts: Western Municipal, Eastern Municipal, Elsinore Valley Municipal, and Rancho California. Your water bill shows which district serves your address."}},
            {"@type": "Question", "name": "What does a refrigerator service call cost in Murrieta?",
             "acceptedAnswer": {"@type": "Answer", "text": "Only what shops publish: on December 9, 2026, NaSh Appliance Group listed a $79 diagnostic waived with repair, and Appliance Showroom listed a $129 service call for Murrieta. Other shops did not publish a fee on the pages we opened. Confirm when you call."}},
        ],
    })
    crumbs = [("/", "Home"), ("/riverside-county/", "Riverside County"), ("/riverside-county/murrieta/", "Murrieta"), (MURRIETA_FRIDGE_PATH, "Refrigerator repair")]
    write_page(page, layout(page, "Refrigerator Repair in Murrieta, CA: Local Shops & Fees",
                            desc, body, "riverside-county", crumbs, extra_head=schema + faq))


MENIFEE_FRIDGE_PATH = "/riverside-county/menifee/refrigerator-repair/"


def page_menifee_fridge() -> None:
    """Riverside County city + appliance page: refrigerator repair in Menifee (shops re-checked on `accessed`)."""
    page = "riverside-county/menifee/refrigerator-repair/index.html"
    accessed = "2026-12-12"
    src = {
        "fsis": "https://www.fsis.usda.gov/food-safety/safe-food-handling-and-preparation/food-safety-basics/refrigeration",
        "outage": "https://www.foodsafety.gov/food-safety-charts/food-safety-during-power-outage",
        "city_util": "https://www.menifee.ca.gov/BusinessDirectoryII.aspx?lngBusinessCategoryID=35",
        "sce_out": "https://www.sce.com/outages-safety/outage-center/check-outage-status",
        "emwd_area": "https://www.emwd.org/what-we-do/drinking-water-service",
        "emwd_ccr": "https://content.emwd.org/sites/default/files/2026-06/2025%20CCR%20FINAL%20-%20for%20web_2.pdf",
        "wp_filter": "https://producthelp.whirlpool.com/Refrigeration/Water_Filter_Information/Product_Assistance/Does_the_Water_Filter_Need_to_be_Replaced%3F",
        "wp_filter2": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Bottom_Freezer_Refrigerator/Control_Usage_and_Idicator_Lights/Indicator_Alerts_and_Dispenser_Control/Replace_Filter_-_Refrigerator",
        "wp_cool": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/All_Refrigerator/Operation/Temperature_Concerns/Not_Cooling",
        "wp_loc": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Product_Info/Installation_Support/What_is_the_Proper_Location_and_Environment_for_a_Refrigerator",
        "epa608": "https://www.epa.gov/section608/section-608-technician-certification-requirements",
        "epasales": "https://www.epa.gov/section608/refrigerant-sales-restriction",
        "bhgs": "https://www.bhgs.dca.ca.gov/consumers/ear.html",
    }
    # USDA FSIS and FoodSafety.gov refuse our fetcher (HTTP 403); their figures were read on 2026-12-01.
    # Whirlpool, EPA, BHGS, and SCE pages were read for the Temecula page on 2026-12-03.
    src_accessed = {"fsis": "2026-12-01", "outage": "2026-12-01", "wp_filter": "2026-12-03",
                    "wp_filter2": "2026-12-03", "wp_cool": "2026-12-03", "wp_loc": "2026-12-03", "epa608": "2026-12-03",
                    "epasales": "2026-12-03", "bhgs": "2026-12-03", "sce_out": "2026-12-03"}

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    def acc(key: str) -> str:
        return src_accessed.get(key, accessed)

    # Only shops re-checked tonight on their own sites, and only if that site names Menifee.
    checked = {
        "tims-fridge-repair": (
            "Refrigerator and freezer specialist based in Menifee. Repairs residential refrigerators and freezers plus business refrigerators; says walk-in refrigerators and freezers are not serviced.",
            "$80 residential diagnostic, applied to the final balance when you approve the repair ($120 at a business location). Mileage of $0.55 per mile may apply when travel is over one hour.",
            "Not published on the page we opened",
            "https://chillynow.com/",
        ),
        "inland-valley-appliance-service": (
            "Murrieta family business (owner Rob Trousas, 43+ years in appliance repair); lists refrigerator repair and names Menifee among the cities it serves. Publishes License #A43064.",
            "No amount published; says each appointment includes a complete written estimate of parts and labor.",
            "Mon–Fri 8 a.m.–5 p.m.",
            "https://inlandvalleyappliance.com/",
        ),
        "dons-appliances": (
            "Lists refrigerator repair among its services; its Murrieta service-area page names Menifee. Also has a Long Beach office.",
            "No fee published on the pages we opened.",
            "Service: Mon–Fri 8 a.m.–7 p.m.; Sat by availability; Sun closed",
            "https://donsappliancessocal.com/murrieta/",
        ),
        "assured-appliance-repair": (
            "Lists refrigerators among the appliances it services and names Menifee and Sun City on its list of southwest Riverside County communities. Strives for same-day or next-day service but says it cannot promise same day every time.",
            "No fee published on the homepage we opened.",
            "Not published on the homepage we opened",
            "https://www.assuredappliancerepair.com/",
        ),
        "adessa-appliance-repair": (
            "Refrigerator repair for not cooling, leaking, or noise; says same-day service is available for all major brands. Family-owned; names Menifee among the areas it serves.",
            "No fee amount published; the site advertises a 6-month warranty.",
            "Mon–Thu 8 a.m.–6 p.m.; Fri 8 a.m.–5 p.m.; Sun emergency only",
            "https://adessaappliance.com/",
        ),
        "socal-appliance-co": (
            "Lists refrigerators among the appliances it repairs and names Menifee and Sun City among its service areas. Says it is BEAR certified, licensed, and insured (no registration number on the homepage).",
            "No fee published on the homepage we opened.",
            "Says it is available 24 hours a day, 7 days a week, including weekends and holidays",
            "https://socalapplianceco.com/",
        ),
        "nash-appliance-group": (
            "Lists refrigerator and freezer repair and names Menifee among the areas it serves; brands named include Sub-Zero, Wolf, Viking, LG, and Samsung. No street address on the homepage.",
            "$79 diagnostic fee, waived with repair.",
            "Mon–Sat 9 a.m.–8 p.m.; Sun closed",
            "https://nashappliance.com/",
        ),
        "jim-appliance-repair": (
            "Locally owned, family-operated company (appliance repair plus heating, air conditioning, and refrigeration). Its city list includes Menifee, and its Appliance Repair page lists refrigerators and freezers among the appliance types it works on.",
            "No appliance-repair fee published. States a 5-year limited manufacturer warranty on installed parts and a 30-day labor warranty.",
            "Not published on the pages we opened",
            "https://jimappliances.com/services/appliance-repair/",
        ),
        "mmo-appliance-repair": (
            "Owner-operated mobile service based in Riverside (owner Michael); lists refrigerator repair for not cooling, leaking, ice maker down, or running constantly. Menifee is on its list of cities served.",
            "Service-call fee waived with a completed repair; it asks you to call or text your city or ZIP for the fee before booking.",
            "Mon–Sat 6 a.m.–10 p.m.; Sun closed",
            "https://mmoappliancerepair.com/",
        ),
        "appliance-showroom-hemet": (
            "Hemet appliance store with an in-house service department that lists refrigerators and freezers. Menifee and Sun City are in its middle rate tier.",
            "$109 service call for Sun City, Menifee, Perris, Winchester, and others on its published rate list (Romoland is listed at $76); basic labor is listed as the initial visit plus $99.",
            "Store: Mon–Fri 9 a.m.–5 p.m.; Sat 9 a.m.–3 p.m.; Sun closed",
            "https://www.applianceshowroom.com/copy-of-sales",
        ),
    }
    rc_metro = next(m for m in live_metros() if m["slug"] == "riverside-county")
    by_slug = {l["slug"]: l for l in listings_for_metro("riverside-county")}
    shops = [by_slug[s] for s in checked if s in by_slug and "refrigerator" in by_slug[s].get("appliances", [])]
    if not shops:
        return

    def base(l: dict) -> str:
        return (l.get("address") or {}).get("city") or "Not published"

    based = [l for l in shops if base(l) == "Menifee"]
    rows = []
    for l in shops:
        what, fee, hours, url = checked[l["slug"]]
        rows.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">Based in {e(base(l))}</span></th>'
            f'<td><a href="{e(tel_href(l["phone"]))}">{e(l["phoneDisplay"])}</a></td>'
            f'<td>{e(what)}</td><td>{e(fee)}</td><td>{e(hours)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(accessed)}</span></td></tr>'
        )
    cards = "".join(listing_card(page, l) for l in shops)
    men = href(page, "/riverside-county/menifee/")
    mur_fridge = href(page, MURRIETA_FRIDGE_PATH)
    hem_fridge = href(page, HEMET_FRIDGE_PATH)
    rc_fridge = href(page, "/riverside-county/refrigerator-repair/")
    rc_ice = href(page, "/riverside-county/ice-maker-repair/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Menifee · Southwest Riverside County, California</p>
      <h1>Refrigerator repair in Menifee, CA</h1>
      <p class="lede">When a refrigerator stops cooling in Menifee, protect the food first, then rule out the power and the water filter before you pay for a visit. This page covers the food-safety rules, a quick SCE outage check, what Eastern Municipal Water District’s 2025 report says about the water Menifee gets, the checks Whirlpool suggests before you book, and the {len(shops)} shops in our directory whose own sites list refrigerator repair and name Menifee — {len(based)} of them based in Menifee — with the fees and hours each one publishes.</p>
      <p class="note">General information, not a diagnosis. If you smell burning, see sparks, or hear loud electrical buzzing, unplug the refrigerator (or switch off its breaker) and call a technician. Last checked: December 12, 2026.</p>
    </article>
    {sponsor_banner_html(page, "riverside-county")}{registration_html(page, rc_metro)}
    <article class="prose">
      <h2>1. Protect the food first</h2>
      <ul>
        <li><strong>40 °F is the line.</strong> The USDA says a refrigerator should hold 40 °F or below, and food held above 40 °F for more than 2 hours should not be eaten. An appliance thermometer on a middle shelf tells you where you stand. {a("fsis", "Source: USDA FSIS")}.</li>
        <li><strong>Keep the doors shut.</strong> FoodSafety.gov says a refrigerator keeps food safe for up to 4 hours without power if the door stays closed, and a full freezer holds a safe temperature for about 48 hours (about 24 hours if half full). {a("outage", "Source: FoodSafety.gov")}.</li>
        <li><strong>When in doubt, throw it out.</strong> The FoodSafety.gov chart lists what to discard after more than 2 hours at 40 °F or above — meat, poultry, seafood, milk, soft cheeses, eggs, cooked leftovers, cut fruit. Never taste food to decide.</li>
      </ul>

      <h2>2. Is it the refrigerator or the power?</h2>
      <p>The City of Menifee’s utility listings name Southern California Edison for electricity, at (800) 655-4555, and Eastern Municipal Water District for water, at (951) 928-3777. {a("city_util", "Source: City of Menifee resource directory, utilities")}. If the lights are out too, or a neighbor has lost power, check your address on {a("sce_out", "SCE’s outage status page")} before you book a repair. If only the refrigerator is dark, check that it is plugged in and that its breaker has not tripped.</p>

      <h2>3. Slow dispenser or small ice? Check the filter before the ice maker</h2>
      <p>EMWD says it provides drinking water to retail customers in Menifee, plus the nearby unincorporated community of Romoland. {a("emwd_area", "Source: EMWD drinking water service")}. Its 2025 water quality report places Menifee in the Mills service area and says Menifee is typically served by the Mills Filtration Plant and occasionally by the Skinner Filtration Plant; it also names Menifee among the communities that receive blended water from EMWD’s desalination complex. {a("emwd_ccr", "Source: EMWD 2025 Water Quality Report (PDF)")}. The same report lists these 2025 hardness figures, in grains per gallon:</p>
      <ul>
        <li><strong>Mills Filtration Plant:</strong> 4.8–5.5 (average 5.1).</li>
        <li><strong>Desalination complex:</strong> 4.1–8.9 (average 6.3).</li>
        <li><strong>Skinner Filtration Plant:</strong> 13.3–13.6 (average 13.4).</li>
      </ul>
      <p>On the report’s own scale, 4.4–8.8 grains per gallon is moderately hard and 8.8–17.5 is hard. If your water bill comes from a different district, check that district’s annual report instead.</p>
      <p>Whirlpool recommends replacing its refrigerator water filter every 6 months, when the indicator light comes on, or as needed, and says that depending on usage and water quality it may need changing more often. {a("wp_filter2", "Source: Whirlpool, Replace Filter")}. A clogged or badly installed filter can cause thin or hollow ice, low or no ice production, and slow dispensing. To test it, note the water flow, remove the filter, and dispense again: if the flow noticeably increases, the filter is clogged or installed wrong. {a("wp_filter", "Source: Whirlpool, Does the water filter need to be replaced?")}. That is a cheap thing to rule out before paying for an <a href="{e(rc_ice)}">ice maker repair</a> visit.</p>

      <h2>4. Garage refrigerator in a Menifee summer</h2>
      <p>Whirlpool says its full-size refrigerators are designed for indoor household use in a location between 55 °F and 110 °F, and that operating outside that range may cause improper temperatures. {a("wp_loc", "Source: Whirlpool, proper location")}. A closed garage on a hot afternoon can run well above the house. If a garage refrigerator struggles only on the hottest days, the location may be the problem rather than a part. Your owner’s manual says whether your model is rated for a garage; check that before paying for a repair.</p>

      <h2>5. Quick checks from Whirlpool’s “Not Cooling” page</h2>
      <p>Your model may differ, so check your owner’s manual. {a("wp_cool", "Source: Whirlpool, Not Cooling")}.</p>
      <ol>
        <li><strong>Controls:</strong> they ship at a middle setting. If you change them, wait at least 24 hours before adjusting again.</li>
        <li><strong>Just installed or just moved?</strong> Allow 24 hours for the freezer to reach temperature, and check that the doors seal and no packaging is in the way.</li>
        <li><strong>Air vents:</strong> do not block the vents inside with food packages.</li>
        <li><strong>Condenser coils:</strong> in a dusty home or one with pets, the coils may need cleaning as often as every other month. Unplug the refrigerator first, remove the base grille, vacuum with a soft brush, and replace the grille.</li>
        <li><strong>Big grocery run or lots of door openings?</strong> It can take several hours for the temperature to settle after adding a lot of warm food.</li>
      </ol>

      <h2>6. Shops that list refrigerator repair and name Menifee ({len(shops)})</h2>
      <p>Every shop below is in our directory, names Menifee on its own website, and lists refrigerator repair. We re-checked each site on December 12, 2026; fees and hours are copied from those pages and can change, so confirm when you call. The Menifee-based shop is listed first. Not ranked.</p>
      <div class="table-scroll">
      <table>
        <thead><tr><th scope="col">Shop</th><th scope="col">Phone</th><th scope="col">What the site says about refrigerators</th><th scope="col">Published fee and terms</th><th scope="col">Published hours</th><th scope="col">Source</th></tr></thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
      </div>
    </article>
    <section class="section">
      <div class="grid grid-2">{cards}</div>
    </section>
    <article class="prose">
      <h2>7. Before you book</h2>
      <ul>
        <li><strong>Ask what the visit costs for a Menifee address.</strong> Three shops above publish a number: Tim’s Fridge Repair’s $80 residential diagnostic (applied to the repair), NaSh Appliance Group’s $79 diagnostic (waived with repair), and Appliance Showroom’s $109 service call for Menifee. Compare more on our <a href="{e(href(page, FEES_PATH))}">Riverside County service-call fees</a> page.</li>
        <li><strong>Get the estimate in writing.</strong> The BHGS consumer guide says California service dealers must give you a written estimate, including the total price, before repairs. {a("bhgs", "Source: BHGS consumer guide")}. Ask for the shop’s BHGS registration number and <a href="{e(href(page, BHGS_GUIDE_PATH))}">look it up</a>.</li>
        <li><strong>If a tech says it needs refrigerant,</strong> that is sealed-system work. EPA rules require technicians who add or remove refrigerant from a household refrigerator to hold Section 608 certification (Type I or Universal), and that refrigerant can only be sold to certified technicians or their employers. {a("epa608", "EPA: Section 608 certification")}; {a("epasales", "EPA: refrigerant sales restriction")}.</li>
        <li><strong>Still under warranty?</strong> Call the manufacturer or the store you bought it from first.</li>
        <li><strong>Searching “refrigerator repair Menifee”?</strong> Not every result is a local shop. Our checklist for <a href="{e(href(page, LEADMILL_PATH))}">spotting a lead-generation site</a> shows what to look for before you call.</li>
      </ul>
      <p>More options: the full <a href="{e(men)}">Menifee directory page</a> (washers, dryers, ovens, and more), <a href="{e(href(page, MENIFEE_LAUNDRY_PATH))}">washer and dryer repair in Menifee</a>, <a href="{e(mur_fridge)}">refrigerator repair in Murrieta</a>, <a href="{e(hem_fridge)}">refrigerator repair in Hemet</a>, and <a href="{e(rc_fridge)}">refrigerator repair across Riverside County</a>. Deciding whether an older refrigerator is worth fixing? See <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair or replace?</a></p>
      <p class="note">Run a Menifee-area shop that repairs refrigerators and is not here? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> or email contact@indieappliancerepair.com.</p>
    </article>
    {aff_box(page, "parts-common")}
    <article class="prose">
      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("fsis", "USDA FSIS — Refrigeration &amp; Food Safety")} (accessed {acc("fsis")})</li>
          <li>{a("outage", "FoodSafety.gov — Food Safety During Power Outage")} (accessed {acc("outage")})</li>
          <li>{a("city_util", "City of Menifee — Resource Directory: utilities")} (accessed {acc("city_util")})</li>
          <li>{a("sce_out", "SCE outage status")} (accessed {acc("sce_out")})</li>
          <li>{a("emwd_area", "Eastern Municipal Water District — Drinking Water Service")} (accessed {acc("emwd_area")})</li>
          <li>{a("emwd_ccr", "Eastern Municipal Water District — 2025 Water Quality Report (PDF, published 2026)")} (accessed {acc("emwd_ccr")})</li>
          <li>{a("wp_filter", "Whirlpool Product Help — Does the water filter need to be replaced?")} and {a("wp_filter2", "Replace Filter")} (accessed {acc("wp_filter")})</li>
          <li>{a("wp_loc", "Whirlpool Product Help — Proper location and environment for a refrigerator")} (accessed {acc("wp_loc")})</li>
          <li>{a("wp_cool", "Whirlpool Product Help — Not Cooling (refrigerators)")} (accessed {acc("wp_cool")})</li>
          <li>{a("epa608", "U.S. EPA — Section 608 Technician Certification Requirements")} and {a("epasales", "Refrigerant Sales Restriction")} (accessed {acc("epa608")})</li>
          <li>{a("bhgs", "BHGS — A Consumer Guide to Electronic and Appliance Repair")} (accessed {acc("bhgs")})</li>
          {"".join(f'<li><a href="{e(checked[l["slug"]][3])}" rel="noopener noreferrer">{e(l["name"])} — refrigerator services, fees, and hours</a> (accessed {accessed})</li>' for l in shops)}
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"Fridge not cooling in Menifee? Food-safety steps, SCE outage check, EMWD water hardness and filter tips, and {len(shops)} local shops with published fees and hours.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Refrigerator repair shops that serve Menifee, CA",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": absolute_url(listing_url(l))}
            for i, l in enumerate(shops)
        ],
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "How long is food safe if my refrigerator stops cooling?",
             "acceptedAnswer": {"@type": "Answer", "text": "The USDA says food held above 40 °F for more than 2 hours should not be eaten. FoodSafety.gov says a closed refrigerator keeps food safe for up to 4 hours without power, and a full freezer about 48 hours (24 if half full). Use an appliance thermometer and keep the doors shut."}},
            {"@type": "Question", "name": "Who provides electricity and water in Menifee?",
             "acceptedAnswer": {"@type": "Answer", "text": "The City of Menifee's utility listings name Southern California Edison for electricity and Eastern Municipal Water District for water. EMWD's 2025 water quality report says Menifee is typically served by the Mills Filtration Plant (hardness 4.8 to 5.5 grains per gallon) and occasionally by the Skinner Filtration Plant (13.3 to 13.6)."}},
            {"@type": "Question", "name": "What does a refrigerator service call cost in Menifee?",
             "acceptedAnswer": {"@type": "Answer", "text": "Only what shops publish: on December 12, 2026, Tim's Fridge Repair listed an $80 residential diagnostic applied to the repair, NaSh Appliance Group a $79 diagnostic waived with repair, and Appliance Showroom a $109 service call for Menifee. Other shops did not publish a fee on the pages we opened. Confirm when you call."}},
        ],
    })
    crumbs = [("/", "Home"), ("/riverside-county/", "Riverside County"), ("/riverside-county/menifee/", "Menifee"), (MENIFEE_FRIDGE_PATH, "Refrigerator repair")]
    write_page(page, layout(page, "Refrigerator Repair in Menifee, CA: Local Shops & Fees",
                            desc, body, "riverside-county", crumbs, extra_head=schema + faq))


RIVERSIDE_LAUNDRY_PATH = "/riverside-county/riverside/washer-dryer-repair/"


def page_riverside_laundry() -> None:
    """Riverside County city + appliance page: washer and dryer repair in the City of Riverside (shops re-checked on `accessed`)."""
    page = "riverside-county/riverside/washer-dryer-repair/index.html"
    accessed = "2026-12-14"
    src = {
        "socalgas": "https://www.socalgas.com/safety/safety-and-prevention/natural-gas-leak",
        "cpsc": "https://www.cpsc.gov/s3fs-public/pdfs/5022.pdf",
        "usfa": "https://apps.usfa.fema.gov/publications/display?id=1178&page=1",
        "wp_hose": "https://www.manualslib.com/manual/4252351/Whirlpool-Cabrio-Wtw8040dw.html?page=13",
        "rpu_out": "https://www.riversideca.gov/utilities/power-outage-information",
        "rpu_types": "https://riversideca.gov/utilities/outage-types",
        "rpu_wmp": "https://riversideca.gov/utilities/sites/riversideca.gov.utilities/files/pdf/2025%20Wildfire%20Mitigation%20Plan.pdf",
        "sce_out": "https://www.sce.com/outages-safety/outage-center/check-outage-status",
        "rpu_es": "https://riversideca.gov/utilities/residents/rebates/energy-rebates/energy-star",
        "rpu_water": "https://riversideca.gov/utilities/residents/rebates/water-rebates/water-rebates",
        "bhgs": "https://www.bhgs.dca.ca.gov/consumers/ear.html",
    }
    # RPU outage pages and the 2025 Wildfire Mitigation Plan were read for the Riverside refrigerator page on 2026-12-07;
    # BHGS consumer guide on 2026-12-03; SCE outage page on 2026-12-05. The USFA publication page and the Whirlpool
    # manual page (ManualsLib) were read through the fetch tool / search index tonight because curl gets 403.
    src_accessed = {"rpu_out": "2026-12-07", "rpu_types": "2026-12-07", "rpu_wmp": "2026-12-07",
                    "sce_out": "2026-12-05", "bhgs": "2026-12-03"}

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    def acc(key: str) -> str:
        return src_accessed.get(key, accessed)

    # Only shops re-checked tonight on their own sites, and only where a page we opened names Riverside
    # and lists washer and dryer repair. Each value: what the site says, the fee it publishes, hours, source URL.
    checked = {
        "mmo-appliance-repair": (
            "Owner-operated mobile service based in Riverside (owner Michael), locally owned since 2013, no walk-in storefront. Repairs front-load and top-load washers (won’t drain, won’t spin, leaking, shaking) and gas and electric dryers, including stacked units (no heat, no tumble, long dry times). Riverside is on its service-area list.",
            "Service-call fee waived with a completed repair; amount not published — it asks you to call or text your city and ZIP for the rate. Says every completed repair has a warranty.",
            "Mon–Sat 6 a.m.–10 p.m.; Sun closed",
            "https://mmoappliancerepair.com/services/dryer-repair",
        ),
        "brand-appliance-repair": (
            "Family-owned and operated, located in Corona. Its Washer and Dryer Repair page covers leaking washers and dryers that lose heat, and recommends an annual dryer vent cleaning of the whole vent path. The ZIP list it serves includes Riverside ZIPs 92501–92508.",
            "No fee published; the site says to call for a quote.",
            "Not published on the pages we opened",
            "https://www.brandappliancerepair.com/washer-and-dryer-repair",
        ),
        "jim-appliance-repair": (
            "Locally owned, family-operated company (appliance repair plus heating, air conditioning, and refrigeration). Its city list includes Riverside, CA, and its Appliance Repair page lists washers and dryers among the appliance types it works on.",
            "No appliance-repair fee published. States a 5-year limited manufacturer warranty on installed parts and a 30-day labor warranty.",
            "Not published on the pages we opened",
            "https://jimappliances.com/services/appliance-repair/",
        ),
        "av-appliance-repair": (
            "Based in Corona, 18+ years in business per its homepage; repairs washers that won’t spin, drain, or start and dryers with no heat, noise, or a drum that won’t turn. Riverside is on its service-area list. Site shows State license #A45173.",
            "$65 washer service call and $65 dryer service call, waived when you go ahead with the repair.",
            "Mon–Fri 9 a.m.–5 p.m.; weekends closed",
            "https://avappliancerepair.com/appliance-service-call-pricing/",
        ),
        "mg-service": (
            "Owner-operated (George), based in Anaheim Hills. Lists front-load and top-load washers and gas and electric dryers, all brands; Riverside is on its Riverside County area list. Says same-day service if you call before 4 p.m.",
            "Service call (diagnostic fee) waived when you book the repair; amount not published.",
            "Mon–Fri 8 a.m.–8 p.m.; Sat 9 a.m.–4 p.m.; Sun closed",
            "https://mgserviceappliance.com/",
        ),
        "adessa-appliance-repair": (
            "Family-owned; its homepage advertises same-day repair in French Valley, Temecula, Murrieta, Riverside, and surrounding areas. Services page lists front-load, top-load, and HE washers (leaking, won’t spin or drain, door won’t lock) and gas and electric dryers (not heating, overheating or burning smell, drum not turning).",
            "“Free service call with repair” and a 6-month warranty, per its services page; no fee amount published.",
            "Mon–Thu 8 a.m.–6 p.m.; Fri 8 a.m.–5 p.m.; Sun emergency only",
            "https://adessaappliance.com/services",
        ),
        "family-appliance-repair": (
            "Says it has served the Inland Empire for over 20 years and repairs “laundry units” (washers and dryers). Riverside is on the list of cities on its homepage, alongside San Bernardino County cities.",
            "No fee published on the homepage we opened.",
            "Mon–Sun 8 a.m.–6 p.m.",
            "https://www.familyappliancerepairservices.com/",
        ),
    }
    rc_metro = next(m for m in live_metros() if m["slug"] == "riverside-county")
    by_slug = {l["slug"]: l for l in listings_for_metro("riverside-county")}
    shops = [by_slug[s] for s in checked if s in by_slug
             and {"washer", "dryer"} & set(by_slug[s].get("appliances", []))]
    if not shops:
        return

    def base(l: dict) -> str:
        return (l.get("address") or {}).get("city") or "Not published"

    based = [l for l in shops if base(l) == "Riverside"]
    rows = []
    for l in shops:
        what, fee, hours, url = checked[l["slug"]]
        rows.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">Based in {e(base(l))}</span></th>'
            f'<td><a href="{e(tel_href(l["phone"]))}">{e(l["phoneDisplay"])}</a></td>'
            f'<td>{e(what)}</td><td>{e(fee)}</td><td>{e(hours)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(accessed)}</span></td></tr>'
        )
    cards = "".join(listing_card(page, l) for l in shops)
    riv = href(page, "/riverside-county/riverside/")
    riv_fridge = href(page, RIVERSIDE_FRIDGE_PATH)
    rc_washer = href(page, "/riverside-county/washer-repair/")
    rc_dryer = href(page, "/riverside-county/dryer-repair/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Riverside · Inland Empire, California</p>
      <h1>Washer and dryer repair in Riverside, CA</h1>
      <p class="lede">A washer that won’t drain or a dryer that takes three cycles to dry is a problem you want fixed this week — but a few of the causes are free to check, and one of them is a fire risk. This page covers the safety steps first, how to tell a power problem from a broken machine in Riverside Public Utilities territory, the dryer-vent and washer-hose checks federal safety agencies and Whirlpool recommend, the rebates Riverside Public Utilities lists if you decide to replace instead, and the {len(shops)} shops in our directory whose own sites list washer and dryer repair and name Riverside — {len(based)} of them based in the city — with the fees and hours each one publishes.</p>
      <p class="note">General information, not a diagnosis. Last checked: December 14, 2026.</p>
    </article>
    {sponsor_banner_html(page, "riverside-county")}{registration_html(page, rc_metro)}
    <article class="prose">
      <h2>1. Safety first</h2>
      <ul>
        <li><strong>Smell gas near a gas dryer?</strong> SoCalGas says to leave the area immediately and call it at 1-800-427-2200 from a safe location, and to call 9-1-1 if the leak may endanger life or property. Do not light a flame, do not switch appliances or lights on or off, and do not try to fix the leak yourself. {a("socalgas", "Source: SoCalGas, Natural Gas Leaks")}.</li>
        <li><strong>Burning smell, smoke, or a dryer that is hot to the touch?</strong> Stop the cycle and unplug the dryer (or switch off its breaker). Do not leave just-dried clothes piled in the dryer or a basket if they were soiled with oils or solvents — the CPSC warns they can ignite after drying. {a("cpsc", "Source: CPSC, Overheated Clothes Dryers Can Cause Fires")}.</li>
        <li><strong>Water on the floor?</strong> Turn off the two faucets behind the washer and unplug it before you mop or move it.</li>
      </ul>

      <h2>2. Is it the machine or the power? In Riverside, call RPU — not Edison</h2>
      <p>Riverside Public Utilities is the city’s own electric utility, and its 2025 Wildfire Mitigation Plan says it serves the entire City of Riverside. {a("rpu_wmp", "Source: RPU 2025 Wildfire Mitigation Plan (PDF)")}. If the washer or dryer is dead and other things in the house are too:</p>
      <ul>
        <li><strong>Check the breaker first.</strong> RPU says that if your outage is not on its outage map, check your circuit breaker; if that does not restore power, report it. {a("rpu_types", "Source: RPU, Outage Types")}.</li>
        <li><strong>Report or check an outage:</strong> call RPU at (951) 782-0330 (24-hour line for power and water emergencies) or use its live outage map. {a("rpu_out", "Source: RPU, Power Outage Information")}.</li>
        <li><strong>Outside city limits?</strong> If your electric bill comes from Southern California Edison, use {a("sce_out", "SCE’s outage status page")} instead.</li>
      </ul>

      <h2>3. Dryer taking forever? Check the vent before you pay for a part</h2>
      <p>The U.S. Consumer Product Safety Commission says lint that builds up in the dryer or exhaust duct can block airflow, cause excessive heat, and start a fire in some dryers. It says clothes that are still damp after a normal cycle, or drying that takes longer than normal, may be a sign that the lint screen or exhaust duct is blocked. {a("cpsc", "Source: CPSC Publication 5022 (PDF)")}. The U.S. Fire Administration says you are at higher risk of a dryer fire if you don’t clean your lint filter and dryer vents. {a("usfa", "Source: USFA, Clothes Dryer Fire Safety")}. The CPSC’s checklist:</p>
      <ol>
        <li>Clean the lint screen before or after every load.</li>
        <li>With the dryer running, go outside and check that exhaust air is coming out of the wall or roof vent. If it is not, the vent or duct may be blocked.</li>
        <li>Clean behind the dryer, where lint builds up, and keep the area clear of clutter.</li>
        <li>Replace plastic or foil accordion-style duct with rigid or corrugated semi-rigid metal duct, which most manufacturers specify.</li>
        <li>Have a qualified service person clean the inside of the dryer cabinet from time to time.</li>
      </ol>
      <p>If the vent is clear and the dryer still runs cold, the usual suspects are a thermal fuse, heating element, or (on gas models) an igniter. Our step-by-step guides cover <a href="{e(href(page, DIY_DRYER_PATH))}">a dryer that runs but won’t heat</a> and <a href="{e(href(page, DIY_DRYERDRUM_PATH))}">a dryer drum that won’t turn</a>. Gas valve and gas line work is a job for a technician.</p>

      <h2>4. Washer leaking or not draining? Start with the hoses and the drain</h2>
      <ul>
        <li><strong>Inlet hoses have a shelf life.</strong> Whirlpool’s use-and-care guide says to replace washer inlet hoses after 5 years of use to reduce the risk of hose failure, and to replace them sooner if you see bulges, kinks, cuts, wear, or leaks. It suggests writing the replacement date on the hose label. {a("wp_hose", "Source: Whirlpool WTW8040DW Use &amp; Care Guide, p. 13 (via ManualsLib)")}.</li>
        <li><strong>Leaving for a trip?</strong> The same guide says to turn off the water supply to the washer and unplug it while you are away, to avoid flooding from a pressure surge.</li>
        <li><strong>Odor or residue in an HE washer?</strong> Whirlpool says to use HE detergent and never more than the recommended amount, leave the lid open between loads, and run its cleaning cycle at least once a month or every 30 loads.</li>
        <li><strong>Water left in the drum?</strong> A clogged pump filter or kinked drain hose is common and often fixable at home; see our guide to <a href="{e(href(page, DIY_WASHER_PATH))}">a washer that won’t drain</a>.</li>
      </ul>

      <h2>5. Thinking about replacing? Check RPU’s rebates first</h2>
      <p>If a repair quote on an older machine is close to the price of a new one, our <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair or replace?</a> guide walks through the decision. Riverside Public Utilities’ Energy Star rebate page lists $75 for an Energy Star high-efficiency clothes washer and $200 for an Energy Star electric heat pump dryer, with the application due within 90 days of purchase. {a("rpu_es", "Source: RPU, Energy Star rebates")}. Separately, RPU’s water rebate page says high-efficiency clothes washer rebates through SoCal Water$mart start at $285 for qualified washers. {a("rpu_water", "Source: RPU, Water Rebates")}. Rebates change and have program rules; read the current terms before you buy.</p>

      <h2>6. Shops that list washer and dryer repair and name Riverside ({len(shops)})</h2>
      <p>Every shop below is in our directory, names Riverside on its own website, and lists washer and dryer repair. We re-checked each site on December 14, 2026; fees and hours are copied from those pages and can change, so confirm when you call. The Riverside-based shop is listed first. Not ranked.</p>
      <div class="table-scroll">
      <table>
        <thead><tr><th scope="col">Shop</th><th scope="col">Phone</th><th scope="col">What the site says about washers and dryers</th><th scope="col">Published fee and terms</th><th scope="col">Published hours</th><th scope="col">Source</th></tr></thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
      </div>
    </article>
    <section class="section">
      <div class="grid grid-2">{cards}</div>
    </section>
    <article class="prose">
      <h2>7. Before you book</h2>
      <ul>
        <li><strong>Ask what the visit costs for your Riverside address.</strong> Only AV Appliance Repair publishes a number: $65 for a washer or dryer service call, waived if you go ahead with the repair. MMO, MG Service, and Adessa say the service call is waived or free with a repair but do not publish the amount. Compare more on our <a href="{e(href(page, FEES_PATH))}">Riverside County service-call fees</a> page.</li>
        <li><strong>Gas or electric?</strong> Tell the shop which kind of dryer you have, and whether it is a stacked or laundry-center unit, when you call.</li>
        <li><strong>Get the estimate in writing.</strong> The BHGS consumer guide says California service dealers must give you a written estimate, including the total price, before repairs. {a("bhgs", "Source: BHGS consumer guide")}. Ask for the shop’s BHGS registration number and <a href="{e(href(page, BHGS_GUIDE_PATH))}">look it up</a>.</li>
        <li><strong>Still under warranty?</strong> Call the manufacturer or the store you bought it from first.</li>
        <li><strong>Searching “washer repair Riverside”?</strong> Not every result is a local shop. Our checklist for <a href="{e(href(page, LEADMILL_PATH))}">spotting a lead-generation site</a> shows what to look for before you call.</li>
      </ul>
      <p>More options: the full <a href="{e(riv)}">Riverside directory page</a>, <a href="{e(riv_fridge)}">refrigerator repair in Riverside</a>, <a href="{e(href(page, CORONA_LAUNDRY_PATH))}">washer and dryer repair in Corona</a>, and county-wide lists for <a href="{e(rc_washer)}">washer repair</a> and <a href="{e(rc_dryer)}">dryer repair</a> in Riverside County.</p>
      <p class="note">Run a Riverside-area shop that repairs washers and dryers and is not here? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> or email contact@indieappliancerepair.com.</p>
    </article>
    {aff_box(page, "parts-common")}
    <article class="prose">
      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("socalgas", "SoCalGas — Natural Gas Leaks")} (accessed {acc("socalgas")})</li>
          <li>{a("cpsc", "U.S. CPSC — Overheated Clothes Dryers Can Cause Fires (Publication 5022, PDF)")} (accessed {acc("cpsc")})</li>
          <li>{a("usfa", "U.S. Fire Administration — Clothes Dryer Fire Safety")} (accessed {acc("usfa")})</li>
          <li>{a("wp_hose", "Whirlpool WTW8040DW Use &amp; Care Guide, Washer Maintenance (ManualsLib copy)")} (accessed {acc("wp_hose")})</li>
          <li>{a("rpu_wmp", "Riverside Public Utilities — 2025 Wildfire Mitigation Plan (PDF)")} (accessed {acc("rpu_wmp")})</li>
          <li>{a("rpu_types", "RPU — Outage Types")} and {a("rpu_out", "Power Outage Information")} (accessed {acc("rpu_out")})</li>
          <li>{a("sce_out", "SCE outage status")} (accessed {acc("sce_out")})</li>
          <li>{a("rpu_es", "RPU — Energy Star rebates")} (accessed {acc("rpu_es")})</li>
          <li>{a("rpu_water", "RPU — Water Rebates (SoCal Water$mart)")} (accessed {acc("rpu_water")})</li>
          <li>{a("bhgs", "BHGS — A Consumer Guide to Electronic and Appliance Repair")} (accessed {acc("bhgs")})</li>
          {"".join(f'<li><a href="{e(checked[l["slug"]][3])}" rel="noopener noreferrer">{e(l["name"])} — washer and dryer services, fees, and hours</a> (accessed {accessed})</li>' for l in shops)}
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"Washer or dryer broken in Riverside, CA? Dryer-vent and gas safety, RPU outage line, hose checks, rebates, and {len(shops)} local shops with fees and hours.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Washer and dryer repair shops that serve Riverside, CA",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": absolute_url(listing_url(l))}
            for i, l in enumerate(shops)
        ],
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "What should I do if I smell gas near my gas dryer?",
             "acceptedAnswer": {"@type": "Answer", "text": "SoCalGas says to leave the area immediately and call it at 1-800-427-2200 from a safe location, and to call 9-1-1 if the leak may endanger life or property. Do not light a flame, switch lights or appliances on or off, or try to fix the leak yourself."}},
            {"@type": "Question", "name": "Why does my dryer take so long to dry?",
             "acceptedAnswer": {"@type": "Answer", "text": "The U.S. Consumer Product Safety Commission says damp clothes after a normal cycle, or longer-than-normal drying, may mean the lint screen or exhaust duct is blocked. Clean the lint screen, check that air is coming out of the outside vent while the dryer runs, and replace plastic or foil duct with metal duct. Lint buildup can also cause a fire."}},
            {"@type": "Question", "name": "What does a washer or dryer service call cost in Riverside?",
             "acceptedAnswer": {"@type": "Answer", "text": "Only what shops publish: on December 14, 2026, AV Appliance Repair listed a $65 washer or dryer service call, waived if you go ahead with the repair. Several other shops say the service call is waived or free with a repair but do not publish an amount. Confirm when you call."}},
        ],
    })
    crumbs = [("/", "Home"), ("/riverside-county/", "Riverside County"), ("/riverside-county/riverside/", "Riverside"), (RIVERSIDE_LAUNDRY_PATH, "Washer and dryer repair")]
    write_page(page, layout(page, "Washer & Dryer Repair in Riverside, CA: Local Shops & Fees",
                            desc, body, "riverside-county", crumbs, extra_head=schema + faq))


CORONA_LAUNDRY_PATH = "/riverside-county/corona/washer-dryer-repair/"


def page_corona_laundry() -> None:
    """Riverside County city + appliance page: washer and dryer repair in Corona (shops re-checked on `accessed`)."""
    page = "riverside-county/corona/washer-dryer-repair/index.html"
    accessed = "2026-12-16"
    src = {
        "socalgas": "https://www.socalgas.com/safety/safety-and-prevention/natural-gas-leak",
        "cpsc": "https://www.cpsc.gov/s3fs-public/pdfs/5022.pdf",
        "usfa": "https://apps.usfa.fema.gov/publications/display?id=1178&page=1",
        "wp_hose": "https://www.manualslib.com/manual/4252351/Whirlpool-Cabrio-Wtw8040dw.html?page=13",
        "cor_elec": "https://www.coronaca.gov/departments/utilities/customer-care/services/electric-service",
        "cor_issue": "https://www.coronaca.gov/departments/utilities/customer-care/report-an-issue",
        "cor_map": "https://www.coronaca.gov/departments/corona-power-outage-map",
        "cor_terms": "https://cdn.prod.website-files.com/65799af8ef225180fdf1ba2e/687831837dbfb163749e35f0_Electric%20Rebates%20Terms%20and%20Conditions_20250220.pdf",
        "cor_water": "https://www.coronaca.gov/departments/utilities/residents/residential-programs-rebates",
        "sce_area": "https://newsroom.edison.com/internal_redirect/cms.ipressroom.com.s3.amazonaws.com/166/files/20193/SCE%20Service%20Area%20Fact%20Sheet_Ver2_04252019.pdf",
        "sce_out": "https://www.sce.com/outages-safety/outage-center/check-outage-status",
        "bhgs": "https://www.bhgs.dca.ca.gov/consumers/ear.html",
    }
    # Re-read tonight (2026-12-16): SoCalGas gas-leak page, CPSC 5022, City of Corona electric-service (rebate table),
    # report-an-issue, outage map, and residential water rebates pages. USFA and the Whirlpool manual (ManualsLib)
    # were read for the Riverside washer/dryer page on 2026-12-14 (curl gets 403); SCE pages 2026-12-05; BHGS 2026-12-03.
    src_accessed = {"usfa": "2026-12-14", "wp_hose": "2026-12-14", "sce_area": "2026-12-05",
                    "sce_out": "2026-12-05", "bhgs": "2026-12-03", "cor_terms": "2026-12-16"}

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    def acc(key: str) -> str:
        return src_accessed.get(key, accessed)

    # Only shops re-checked tonight on their own sites, and only where a page we opened names Corona (or Corona ZIPs)
    # and lists washer and dryer repair. Each value: what the site says, the fee it publishes, hours, source URL.
    # Left off: Sam's Services (Corona) — its site names washers and dryers only inside customer testimonials, not in
    # its own service list; Appliance Solutions (Corona) — no washer/dryer repair in our sourced profile.
    checked = {
        "av-appliance-repair": (
            "Based in Corona and local since 2008, per its homepage. Lists washer repair (won’t spin, drain, or start) and dryer repair (no heat, noise, won’t turn), and notes that a clogged dryer vent can cause slow drying and overheating. Site shows State license #A45173.",
            "$65 washer service call and $65 dryer service call, waived when you go ahead with the repair; parts and labor under warranty.",
            "Mon–Fri 9 a.m.–5 p.m.",
            "https://avappliancerepair.com/appliance-service-call-pricing/",
        ),
        "brand-appliance-repair": (
            "Family-owned and operated, located in Corona; serves Corona ZIPs 92879–92883 plus nearby Riverside County ZIPs. Its Washer and Dryer Repair page covers leaking washers and dryers that lose heat, and recommends an annual professional dryer vent cleaning of the whole vent path, including inside the dryer.",
            "No fee published; the site says to call for a quote.",
            "Not published on the pages we opened",
            "https://www.brandappliancerepair.com/washer-and-dryer-repair",
        ),
        "jim-appliance-repair": (
            "Locally owned, family-operated appliance, heating, and air conditioning company. Its Corona page gives 290 Sabina Peak Cir, Corona 92881, and lists the Corona ZIPs it serves; its Appliance Repair page lists washers and dryers among the appliance types it works on.",
            "No appliance-repair fee published. States a 5-year limited manufacturer warranty on installed parts and a 30-day labor warranty.",
            "Not published on the pages we opened",
            "https://jimappliances.com/corona-ca/",
        ),
        "tru-way-appliance": (
            "Family-owned parts store and repair service in Corona since 1976 (1141 Pomona Rd #F). Its repairs page lists washers and dryers, and it offers free do-it-yourself advice by phone. Site shows State Contractor’s License #635254.",
            "No fee published on the pages we opened.",
            "Winter: Mon–Fri 8 a.m.–5 p.m.; summer adds Sat 9 a.m.–1 p.m.",
            "https://www.tru-wayappliance.com/appliance-repairs",
        ),
        "mg-service": (
            "Owner-operated (George), based in Anaheim Hills; Corona, Norco, Eastvale, Jurupa Valley, Temescal Valley, and Riverside are on its Riverside County list. Lists front-load and top-load washers and gas and electric dryers, all brands. Says to call before 4 p.m. for same-day service.",
            "Service call (diagnostic fee) waived when you book the repair; amount not published. Promises a quote before work begins.",
            "Mon–Fri 8 a.m.–8 p.m.; Sat 9 a.m.–4 p.m.; Sun closed; emergency calls by phone",
            "https://mgserviceappliance.com/",
        ),
        "mmo-appliance-repair": (
            "Owner-operated mobile service based in Riverside (owner Michael), locally owned since 2013; Corona is on its service-area list. Repairs front-load and top-load washers and stacked laundry centers (draining, spinning, filling, leaking, error codes) and gas and electric dryers.",
            "Service-call fee waived with a completed repair; amount not published — call or text your city and ZIP for the rate. Warranty on every completed repair.",
            "Mon–Sat 6 a.m.–10 p.m.; Sun closed",
            "https://mmoappliancerepair.com/services/washer-repair",
        ),
        "nash-appliance-group": (
            "Lists washer and dryer repair among its services and names Corona among the cities it serves (with Temecula, Murrieta, Menifee, Perris, Wildomar, and Lake Elsinore). No street address on the homepage.",
            "$79 diagnostic fee, waived with repair.",
            "Mon–Sat 9 a.m.–8 p.m.; Sun closed",
            "https://nashappliance.com/",
        ),
    }
    rc_metro = next(m for m in live_metros() if m["slug"] == "riverside-county")
    by_slug = {l["slug"]: l for l in listings_for_metro("riverside-county")}
    shops = [by_slug[s] for s in checked if s in by_slug
             and {"washer", "dryer"} <= set(by_slug[s].get("appliances", []))]
    if not shops:
        return

    def base(l: dict) -> str:
        return (l.get("address") or {}).get("city") or "Not published"

    based = [l for l in shops if base(l) == "Corona"]
    rows = []
    for l in shops:
        what, fee, hours, url = checked[l["slug"]]
        rows.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">Based in {e(base(l))}</span></th>'
            f'<td><a href="{e(tel_href(l["phone"]))}">{e(l["phoneDisplay"])}</a></td>'
            f'<td>{e(what)}</td><td>{e(fee)}</td><td>{e(hours)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(accessed)}</span></td></tr>'
        )
    cards = "".join(listing_card(page, l) for l in shops)
    cor = href(page, "/riverside-county/corona/")
    cor_fridge = href(page, CORONA_FRIDGE_PATH)
    riv_laundry = href(page, RIVERSIDE_LAUNDRY_PATH)
    rc_washer = href(page, "/riverside-county/washer-repair/")
    rc_dryer = href(page, "/riverside-county/dryer-repair/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Corona · Inland Empire, California</p>
      <h1>Washer and dryer repair in Corona, CA</h1>
      <p class="lede">A washer that won’t drain or a dryer that needs two cycles is worth fixing soon — and a clogged dryer vent is a fire risk, not just an annoyance. This page covers the safety steps first, how to tell a power problem from a broken machine when Corona has two electric providers, the dryer-vent and washer-hose checks federal safety agencies and Whirlpool recommend, the City of Corona and Water$mart rebates if you decide to replace, and the {len(shops)} shops in our directory whose own sites list washer and dryer repair and name Corona — {len(based)} of them based in the city — with the fees and hours each one publishes.</p>
      <p class="note">General information, not a diagnosis. Last checked: December 16, 2026.</p>
    </article>
    {sponsor_banner_html(page, "riverside-county")}{registration_html(page, rc_metro)}
    <article class="prose">
      <h2>1. Safety first</h2>
      <ul>
        <li><strong>Smell gas near a gas dryer?</strong> SoCalGas says to leave the area immediately and call it at 1-800-427-2200 from a safe location, and to call 9-1-1 if the leak may endanger life or property. Do not light a flame, do not switch appliances or lights on or off, and do not try to fix the leak yourself. {a("socalgas", "Source: SoCalGas, Natural Gas Leaks")}.</li>
        <li><strong>Burning smell, smoke, or a dryer that is hot to the touch?</strong> Stop the cycle and unplug the dryer (or switch off its breaker). Do not leave just-dried clothes piled up if they were soiled with oils or solvents — the CPSC warns they can ignite after drying. {a("cpsc", "Source: CPSC, Overheated Clothes Dryers Can Cause Fires")}.</li>
        <li><strong>Water on the floor?</strong> Turn off the two faucets behind the washer and unplug it before you mop or move it.</li>
      </ul>

      <h2>2. Is it the machine or the power? Corona has two electric providers</h2>
      <p>Most Corona homes get power from Southern California Edison, which lists Corona in its service area. {a("sce_area", "Source: SCE service-area fact sheet (PDF)")}. The City of Corona also runs its own electric utility, created in 2001; it serves the city’s electric service area, and new developments there become city customers when capacity is available. The city says its electric customers are the ones who do not get an electric bill from Edison. {a("cor_elec", "Source: City of Corona, Electric Service")}.</p>
      <ul>
        <li><strong>Check the breaker first.</strong> If only the laundry room is dead, look for a tripped breaker before you book a repair.</li>
        <li><strong>You get an Edison bill:</strong> check your address on {a("sce_out", "SCE’s outage status page")}.</li>
        <li><strong>You get your electric bill from the City of Corona:</strong> call the Utilities Department at (951) 736-2234 (Monday–Thursday, 7 a.m.–6 p.m.); on weekends and after hours, call the same number and press 4. {a("cor_issue", "Source: City of Corona, Report an Issue")}. The city’s {a("cor_map", "power outage page")} also links to Edison’s Public Safety Power Shutoff information.</li>
      </ul>

      <h2>3. Dryer taking forever? Check the vent before you pay for a part</h2>
      <p>The U.S. Consumer Product Safety Commission says lint that builds up in the dryer or exhaust duct can block airflow, cause excessive heat, and start a fire in some dryers, and that clothes still damp after a normal cycle, or drying that takes longer than normal, may be a sign the lint screen or exhaust duct is blocked. {a("cpsc", "Source: CPSC Publication 5022 (PDF)")}. The U.S. Fire Administration says you are at higher risk of a dryer fire if you don’t clean your lint filter and dryer vents. {a("usfa", "Source: USFA, Clothes Dryer Fire Safety")}. The CPSC’s checklist:</p>
      <ol>
        <li>Clean the lint screen before or after every load.</li>
        <li>With the dryer running, go outside and check that exhaust air is coming out of the wall or roof vent. If it is not, the vent or duct may be blocked.</li>
        <li>Clean behind the dryer, where lint builds up, and keep the area clear of clutter.</li>
        <li>Replace plastic or foil accordion-style duct with rigid or corrugated semi-rigid metal duct, which most manufacturers specify.</li>
        <li>Have a qualified service person clean the inside of the dryer cabinet from time to time.</li>
      </ol>
      <p>Two Corona shops below say the same on their own sites: Brand Appliance Repair recommends an annual professional cleaning of the whole vent path, and AV Appliance Repair notes that a clogged vent can cause slow drying and overheating. If the vent is clear and the dryer still runs cold, common causes are a thermal fuse, heating element, or (on gas models) an igniter. Our step-by-step guides cover <a href="{e(href(page, DIY_DRYER_PATH))}">a dryer that runs but won’t heat</a> and <a href="{e(href(page, DIY_DRYERDRUM_PATH))}">a dryer drum that won’t turn</a>. Gas valve and gas line work is a job for a technician.</p>

      <h2>4. Washer leaking or not draining? Start with the hoses and the drain</h2>
      <ul>
        <li><strong>Inlet hoses have a shelf life.</strong> Whirlpool’s use-and-care guide says to replace washer inlet hoses after 5 years of use to reduce the risk of hose failure, and sooner if you see bulges, kinks, cuts, wear, or leaks. It suggests writing the replacement date on the hose label. {a("wp_hose", "Source: Whirlpool WTW8040DW Use &amp; Care Guide, p. 13 (via ManualsLib)")}.</li>
        <li><strong>Leaving for a trip?</strong> The same guide says to turn off the water supply to the washer and unplug it while you are away, to avoid flooding from a pressure surge.</li>
        <li><strong>Odor or residue in an HE washer?</strong> Whirlpool says to use HE detergent and never more than the recommended amount, leave the lid open between loads, and run its cleaning cycle at least once a month or every 30 loads.</li>
        <li><strong>Water left in the drum?</strong> A clogged pump filter or kinked drain hose is common and often fixable at home; see our guide to <a href="{e(href(page, DIY_WASHER_PATH))}">a washer that won’t drain</a>.</li>
        <li><strong>Prefer to fix it yourself?</strong> Tru-Way Appliance, a Corona parts store listed below, says on its site that it gives free do-it-yourself advice by phone.</li>
      </ul>

      <h2>5. Thinking about replacing? Check Corona’s rebates first</h2>
      <p>If a repair quote on an older machine is close to the price of a new one, our <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair or replace?</a> guide walks through the decision. Before you buy:</p>
      <ul>
        <li><strong>City of Corona electric customers</strong> (no Edison bill): the city’s residential rebate table lists up to $100 for a clothes washer and up to $100 for an electric clothes dryer, one each per 5 years, and the product must be listed on energystar.gov. You apply online with your receipt and a photo of the item installed, and the credit can take up to two billing cycles to appear. {a("cor_elec", "Source: City of Corona, Electric Service — Residential Rebates")}; the city’s {a("cor_terms", "rebate terms and conditions (PDF)")} say to submit within 180 days of purchase with a dated sales receipt.</li>
        <li><strong>Edison customers:</strong> the city’s page points you to SCE for its own rebate offers; the city rebate above does not apply.</li>
        <li><strong>Water rebate (any Corona Utilities water customer):</strong> the city’s residential rebate page lists up to $200 for a high-efficiency clothes washer with a water factor of 4.0 or less, one per property, applied for at SoCalWaterSmart.com while funding lasts; the city and Western Municipal Water District add to the Metropolitan Water District rebate automatically. {a("cor_water", "Source: City of Corona, Residential Programs &amp; Rebates")}.</li>
      </ul>
      <p>Rebates change and have program rules; read the current terms before you buy.</p>

      <h2>6. Shops that list washer and dryer repair and name Corona ({len(shops)})</h2>
      <p>Every shop below is in our directory, names Corona (or Corona ZIP codes) on its own website, and lists washer and dryer repair. We re-checked each site on December 16, 2026; fees and hours are copied from those pages and can change, so confirm when you call. Corona-based shops are listed first. Not ranked.</p>
      <div class="table-scroll">
      <table>
        <thead><tr><th scope="col">Shop</th><th scope="col">Phone</th><th scope="col">What the site says about washers and dryers</th><th scope="col">Published fee and terms</th><th scope="col">Published hours</th><th scope="col">Source</th></tr></thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
      </div>
    </article>
    <section class="section">
      <div class="grid grid-2">{cards}</div>
    </section>
    <article class="prose">
      <h2>7. Before you book</h2>
      <ul>
        <li><strong>Ask what the visit costs for your Corona address.</strong> Two shops publish a number: AV Appliance Repair lists a $65 washer or dryer service call and NaSh Appliance Group a $79 diagnostic fee, both waived if you go ahead with the repair. MMO and MG Service say the service call is waived with a repair but do not publish the amount. Compare more on our <a href="{e(href(page, FEES_PATH))}">Riverside County service-call fees</a> page.</li>
        <li><strong>Gas or electric?</strong> Tell the shop which kind of dryer you have, and whether it is a stacked or laundry-center unit, when you call.</li>
        <li><strong>Get the estimate in writing.</strong> The BHGS consumer guide says California service dealers must give you a written estimate, including the total price, before repairs. {a("bhgs", "Source: BHGS consumer guide")}. Ask for the shop’s BHGS registration number and <a href="{e(href(page, BHGS_GUIDE_PATH))}">look it up</a>.</li>
        <li><strong>Still under warranty?</strong> Call the manufacturer or the store you bought it from first.</li>
        <li><strong>Searching “washer repair Corona”?</strong> Not every result is a local shop. Our checklist for <a href="{e(href(page, LEADMILL_PATH))}">spotting a lead-generation site</a> shows what to look for before you call.</li>
      </ul>
      <p>More options: the full <a href="{e(cor)}">Corona directory page</a>, <a href="{e(cor_fridge)}">refrigerator repair in Corona</a>, <a href="{e(riv_laundry)}">washer and dryer repair in Riverside</a>, <a href="{e(href(page, TEMECULA_LAUNDRY_PATH))}">washer and dryer repair in Temecula</a>, and county-wide lists for <a href="{e(rc_washer)}">washer repair</a> and <a href="{e(rc_dryer)}">dryer repair</a> in Riverside County.</p>
      <p class="note">Run a Corona-area shop that repairs washers and dryers and is not here? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> or email contact@indieappliancerepair.com.</p>
    </article>
    {aff_box(page, "parts-common")}
    <article class="prose">
      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("socalgas", "SoCalGas — Natural Gas Leaks")} (accessed {acc("socalgas")})</li>
          <li>{a("cpsc", "U.S. CPSC — Overheated Clothes Dryers Can Cause Fires (Publication 5022, PDF)")} (accessed {acc("cpsc")})</li>
          <li>{a("usfa", "U.S. Fire Administration — Clothes Dryer Fire Safety")} (accessed {acc("usfa")})</li>
          <li>{a("wp_hose", "Whirlpool WTW8040DW Use &amp; Care Guide, Washer Maintenance (ManualsLib copy)")} (accessed {acc("wp_hose")})</li>
          <li>{a("sce_area", "SCE service-area fact sheet (PDF)")} and {a("sce_out", "SCE outage status")} (accessed {acc("sce_out")})</li>
          <li>{a("cor_elec", "City of Corona — Electric Service and Residential Rebates")} (accessed {acc("cor_elec")})</li>
          <li>{a("cor_terms", "City of Corona — Electric Rebates Terms and Conditions (PDF)")} (linked from the Electric Service page, accessed {acc("cor_terms")})</li>
          <li>{a("cor_issue", "City of Corona — Report an Issue (outage numbers)")} and {a("cor_map", "Power Outage Map")} (accessed {acc("cor_issue")})</li>
          <li>{a("cor_water", "City of Corona — Residential Programs &amp; Rebates (SoCal Water$mart)")} (accessed {acc("cor_water")})</li>
          <li>{a("bhgs", "BHGS — A Consumer Guide to Electronic and Appliance Repair")} (accessed {acc("bhgs")})</li>
          {"".join(f'<li><a href="{e(checked[l["slug"]][3])}" rel="noopener noreferrer">{e(l["name"])} — washer and dryer services, fees, and hours</a> (accessed {accessed})</li>' for l in shops)}
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"Washer or dryer broken in Corona, CA? Gas and dryer-vent safety, Corona Utilities vs. SCE outages, rebates, and {len(shops)} local shops with fees and hours.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Washer and dryer repair shops that serve Corona, CA",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": absolute_url(listing_url(l))}
            for i, l in enumerate(shops)
        ],
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "What should I do if I smell gas near my gas dryer?",
             "acceptedAnswer": {"@type": "Answer", "text": "SoCalGas says to leave the area immediately and call it at 1-800-427-2200 from a safe location, and to call 9-1-1 if the leak may endanger life or property. Do not light a flame, switch lights or appliances on or off, or try to fix the leak yourself."}},
            {"@type": "Question", "name": "Who do I call about a power outage in Corona?",
             "acceptedAnswer": {"@type": "Answer", "text": "It depends on who bills you for electricity. Most Corona homes are Southern California Edison customers and should check SCE's outage status page. If you get your electric bill from the City of Corona instead, call the Utilities Department at (951) 736-2234; after hours and on weekends, call the same number and press 4."}},
            {"@type": "Question", "name": "Are there rebates for a new washer or dryer in Corona?",
             "acceptedAnswer": {"@type": "Answer", "text": "On December 16, 2026, the City of Corona listed up to $100 for an Energy Star clothes washer and up to $100 for an Energy Star electric dryer for its own electric customers (not Edison customers), and up to $200 for a high-efficiency clothes washer with a water factor of 4.0 or less through SoCal Water$mart for its water customers. Check the current terms before you buy."}},
            {"@type": "Question", "name": "What does a washer or dryer service call cost in Corona?",
             "acceptedAnswer": {"@type": "Answer", "text": "Only what shops publish: on December 16, 2026, AV Appliance Repair listed a $65 washer or dryer service call and NaSh Appliance Group a $79 diagnostic fee, both waived if you go ahead with the repair. Other shops say the service call is waived with a repair or ask you to call for a quote. Confirm when you call."}},
        ],
    })
    crumbs = [("/", "Home"), ("/riverside-county/", "Riverside County"), ("/riverside-county/corona/", "Corona"), (CORONA_LAUNDRY_PATH, "Washer and dryer repair")]
    write_page(page, layout(page, "Washer & Dryer Repair in Corona, CA: Local Shops & Fees",
                            desc, body, "riverside-county", crumbs, extra_head=schema + faq))



TEMECULA_LAUNDRY_PATH = "/riverside-county/temecula/washer-dryer-repair/"


def page_temecula_laundry() -> None:
    """Riverside County city + appliance page: washer and dryer repair in Temecula (shops re-checked on `accessed`)."""
    page = "riverside-county/temecula/washer-dryer-repair/index.html"
    accessed = "2026-12-18"
    src = {
        "socalgas": "https://www.socalgas.com/safety/safety-and-prevention/natural-gas-leak",
        "cpsc": "https://www.cpsc.gov/s3fs-public/pdfs/5022.pdf",
        "usfa": "https://apps.usfa.fema.gov/publications/display?id=1178&page=1",
        "wp_hose": "https://www.manualslib.com/manual/4252351/Whirlpool-Cabrio-Wtw8040dw.html?page=13",
        "sce_area": "https://newsroom.edison.com/internal_redirect/cms.ipressroom.com.s3.amazonaws.com/166/files/20193/SCE%20Service%20Area%20Fact%20Sheet_Ver2_04252019.pdf",
        "sce_out": "https://www.sce.com/outages-safety/outage-center/check-outage-status",
        "rcwd_reb": "https://www.ranchowater.com/rebates",
        "watersmart": "https://socalwatersmart.com/en/residential/",
        "bhgs": "https://www.bhgs.dca.ca.gov/consumers/ear.html",
    }
    src_accessed = {
        "socalgas": "2026-12-16", "cpsc": "2026-12-16", "usfa": "2026-12-14",
        "wp_hose": "2026-12-14", "sce_area": "2026-12-05", "sce_out": "2026-12-05",
        "bhgs": "2026-12-03",
    }

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    def acc(key: str) -> str:
        return src_accessed.get(key, accessed)

    checked = {
        "assured-appliance-repair": (
            "Family-owned and operated by Temecula Valley natives, servicing the valley for over 15 years with 35+ years of industry experience. Lists washers and dryers among the household appliances it repairs and stocks common parts on its trucks.",
            "No fee published on the homepage we opened.",
            "Not published on the homepage we opened",
            "https://www.assuredappliancerepair.com/",
        ),
        "adessa-appliance-repair": (
            "Family-owned service covering French Valley, Temecula, Murrieta, and nearby cities; lists washer repair and dryer repair with same-day service in most cases.",
            "$99 inspection fee applied toward your repair; quotes an upfront flat rate before work starts. 3-month warranty on every repair.",
            "Mon–Fri 8 a.m.–5:30 p.m.; Sat 9 a.m.–4 p.m.; Sun emergency only",
            "https://adessaappliance.com/",
        ),
        "socal-appliance-co": (
            "Based in Temecula and serves Temecula, Murrieta, Menifee, Lake Elsinore, Wildomar, French Valley, Winchester, and Canyon Lake. Lists washers and dryers among the residential and commercial appliances it repairs.",
            "No fee published on the homepage we opened.",
            "Advertises 24/7 availability, including weekends and holidays",
            "https://socalapplianceco.com/",
        ),
        "action-appliance-temecula": (
            "Local appliance store at 26810 Ynez Court in Temecula with its own factory-trained service and parts department; repairs washing machines and dryers and helps source hard-to-find replacement parts.",
            "No amount published. The service-request page says staff will tell you the cost of the initial visit and diagnosis when they call to confirm.",
            "Service generally Mon–Fri 8 a.m.–6 p.m.; Sat 9 a.m.–5 p.m.; Sun closed, no service",
            "https://www.actionmaytag.com/service-request",
        ),
        "inland-valley-appliance-service": (
            "Murrieta family business (State license #A43064) serving Temecula, Murrieta, Menifee, Wildomar, Canyon Lake, South Winchester, and parts of Lake Elsinore. Lists major household appliances including washers and dryers.",
            "No fee published on the homepage we opened.",
            "Mon–Fri 8 a.m.–5 p.m.",
            "https://inlandvalleyappliance.com/",
        ),
        "dons-appliances": (
            "Based in Murrieta; its service-area page names Temecula, Murrieta, Menifee, Wildomar, Lake Elsinore, French Valley, Winchester, and Canyon Lake, and lists washers and dryers across major brands including Whirlpool and Frigidaire.",
            "No fee published on the pages we opened.",
            "Service Mon–Fri 8 a.m.–7 p.m.; Sat depending on availability; Sun closed (office Mon–Fri 9 a.m.–4:30 p.m.)",
            "https://donsappliancessocal.com/murrieta/",
        ),
        "mmo-appliance-repair": (
            "Owner-operated mobile service based in Riverside (owner Michael), locally owned since 2013; Temecula is on its service-area list. Repairs front-load and top-load washers, stacked laundry centers, and gas and electric dryers.",
            "Service-call fee waived with a completed repair; amount not published — call or text your city and ZIP for the rate. Warranty on every completed repair.",
            "Mon–Sat 6 a.m.–10 p.m.; Sun closed",
            "https://mmoappliancerepair.com/services/washer-repair",
        ),
        "nash-appliance-group": (
            "Lists washer and dryer repair among its services and names Temecula among the cities it serves (with Murrieta, Menifee, Perris, Wildomar, Lake Elsinore, and Corona). No street address on the homepage.",
            "$79 diagnostic fee, waived with repair.",
            "Mon–Sat 9 a.m.–8 p.m.; Sun closed",
            "https://nashappliance.com/",
        ),
        "jim-appliance-repair": (
            "Locally owned, family-operated appliance and HVAC company based in Corona; names Temecula in its service area and lists washers and dryers on its Appliance Repair page.",
            "No appliance-repair fee published. States a 5-year limited manufacturer warranty on installed parts and a 30-day labor warranty.",
            "Not published on the pages we opened",
            "https://jimappliances.com/appliance-repair/",
        ),
        "appliance-showroom-hemet": (
            "Hemet-based sales, parts, and repair shop servicing washers and gas or electric dryers (in-warranty and out-of-warranty); stocks common parts and ships parts by phone.",
            "$129.00 service-call rate for Temecula, Murrieta, Wildomar, and Lake Elsinore; basic total labor listed as initial visit + $99.",
            "Store hours Mon–Fri 9 a.m.–5 p.m.; Sat 9 a.m.–3 p.m.; Sun closed (confirm service scheduling by phone)",
            "https://www.applianceshowroom.com/copy-of-sales",
        ),
    }
    rc_metro = next(m for m in live_metros() if m["slug"] == "riverside-county")
    by_slug = {l["slug"]: l for l in listings_for_metro("riverside-county")}
    shops = [by_slug[s] for s in checked if s in by_slug
             and {"washer", "dryer"} <= set(by_slug[s].get("appliances", []))]
    if not shops:
        return

    def base(l: dict) -> str:
        return (l.get("address") or {}).get("city") or "Not published"

    based = [l for l in shops if base(l) == "Temecula"]
    rows = []
    for l in shops:
        what, fee, hours, url = checked[l["slug"]]
        rows.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">Based in {e(base(l))}</span></th>'
            f'<td><a href="{e(tel_href(l["phone"]))}">{e(l["phoneDisplay"])}</a></td>'
            f'<td>{e(what)}</td><td>{e(fee)}</td><td>{e(hours)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(accessed)}</span></td></tr>'
        )
    cards = "".join(listing_card(page, l) for l in shops)
    tem = href(page, "/riverside-county/temecula/")
    tem_fridge = href(page, TEMECULA_FRIDGE_PATH)
    mur = href(page, "/riverside-county/murrieta/")
    cor_laundry = href(page, CORONA_LAUNDRY_PATH)
    riv_laundry = href(page, RIVERSIDE_LAUNDRY_PATH)
    rc_washer = href(page, "/riverside-county/washer-repair/")
    rc_dryer = href(page, "/riverside-county/dryer-repair/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Temecula · Southwest Riverside County, California</p>
      <h1>Washer and dryer repair in Temecula, CA</h1>
      <p class="lede">A washer that won’t drain or a dryer that needs two cycles is worth fixing soon — and a clogged dryer vent is a fire risk, not just an annoyance. This page covers the safety steps first, how to rule out a power outage, the dryer-vent and washer-hose checks federal safety agencies and Whirlpool recommend, local water rebates if you decide to replace, and the {len(shops)} shops in our directory whose own sites list washer and dryer repair and name Temecula — {len(based)} of them based right in the city — with the fees and hours each one publishes.</p>
      <p class="note">General information, not a diagnosis. Last checked: December 18, 2026.</p>
    </article>
    {sponsor_banner_html(page, "riverside-county")}{registration_html(page, rc_metro)}
    <article class="prose">
      <h2>1. Safety first</h2>
      <ul>
        <li><strong>Smell gas near a gas dryer?</strong> SoCalGas says to leave the area immediately and call it at 1-800-427-2200 from a safe location, and to call 9-1-1 if the leak may endanger life or property. Do not light a flame, do not switch appliances or lights on or off, and do not try to fix the leak yourself. {a("socalgas", "Source: SoCalGas, Natural Gas Leaks")}.</li>
        <li><strong>Burning smell, smoke, or a dryer that is hot to the touch?</strong> Stop the cycle and unplug the dryer (or switch off its breaker). Do not leave just-dried clothes piled up if they were soiled with oils or solvents — the CPSC warns they can ignite after drying. {a("cpsc", "Source: CPSC, Overheated Clothes Dryers Can Cause Fires")}.</li>
        <li><strong>Water on the floor?</strong> Turn off the two faucets behind the washer and unplug it before you mop or move it.</li>
      </ul>

      <h2>2. Is it the machine or the power?</h2>
      <p>Temecula is in Southern California Edison’s service area. {a("sce_area", "Source: SCE service-area fact sheet (PDF)")}. Before you pay for a service call on a dead washer or electric dryer:</p>
      <ul>
        <li><strong>Check the breaker first.</strong> Electric dryers run on a double-pole 240-volt breaker; if half of that breaker trips, the drum can still tumble without any heat. Flip it fully off and back on once.</li>
        <li><strong>Check for an outage:</strong> if other rooms or neighbors are out too, check your address on {a("sce_out", "SCE’s outage status page")}.</li>
      </ul>

      <h2>3. Dryer taking forever? Check the vent before you pay for a part</h2>
      <p>The U.S. Consumer Product Safety Commission says lint that builds up in the dryer or exhaust duct can block airflow, cause excessive heat, and start a fire in some dryers, and that clothes still damp after a normal cycle, or drying that takes longer than normal, may be a sign the lint screen or exhaust duct is blocked. {a("cpsc", "Source: CPSC Publication 5022 (PDF)")}. The U.S. Fire Administration says you are at higher risk of a dryer fire if you don’t clean your lint filter and dryer vents. {a("usfa", "Source: USFA, Clothes Dryer Fire Safety")}. The CPSC’s checklist:</p>
      <ol>
        <li>Clean the lint screen before or after every load.</li>
        <li>With the dryer running, go outside and check that exhaust air is coming out of the wall or roof vent. If it is not, the vent or duct may be blocked.</li>
        <li>Clean behind the dryer, where lint builds up, and keep the area clear of clutter.</li>
        <li>Replace plastic or foil accordion-style duct with rigid or corrugated semi-rigid metal duct, which most manufacturers specify.</li>
        <li>Have a qualified service person clean the inside of the dryer cabinet from time to time.</li>
      </ol>
      <p>If the vent is clear and the dryer still runs cold, common causes are a thermal fuse, heating element, or (on gas models) an igniter. Our step-by-step guides cover <a href="{e(href(page, DIY_DRYER_PATH))}">a dryer that runs but won’t heat</a> and <a href="{e(href(page, DIY_DRYERDRUM_PATH))}">a dryer drum that won’t turn</a>. Gas valve and gas line work is a job for a technician.</p>

      <h2>4. Washer leaking or not draining? Start with the hoses and the drain</h2>
      <ul>
        <li><strong>Inlet hoses have a shelf life.</strong> Whirlpool’s use-and-care guide says to replace washer inlet hoses after 5 years of use to reduce the risk of hose failure, and sooner if you see bulges, kinks, cuts, wear, or leaks. It suggests writing the replacement date on the hose label. {a("wp_hose", "Source: Whirlpool WTW8040DW Use &amp; Care Guide, p. 13 (via ManualsLib)")}.</li>
        <li><strong>Leaving for a trip?</strong> The same guide says to turn off the water supply to the washer and unplug it while you are away, to avoid flooding from a pressure surge.</li>
        <li><strong>Odor or residue in an HE washer?</strong> Whirlpool says to use HE detergent and never more than the recommended amount, leave the lid open between loads, and run its cleaning cycle at least once a month or every 30 loads.</li>
        <li><strong>Water left in the drum?</strong> A clogged pump filter or kinked drain hose is common and often fixable at home; see our guide to <a href="{e(href(page, DIY_WASHER_PATH))}">a washer that won’t drain</a>.</li>
        <li><strong>Looking for a replacement part locally?</strong> Action Appliance on Ynez Court in Temecula has a parts department that helps identify hard-to-find parts, and Appliance Showroom in Hemet stocks common parts and ships by phone.</li>
      </ul>

      <h2>5. Thinking about replacing? Check water rebates first</h2>
      <p>If a repair quote on an older machine is close to the price of a new one, our <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair or replace?</a> guide walks through the decision. Before you buy a new washer:</p>
      <ul>
        <li><strong>Rancho California Water District &amp; SoCal Water$mart:</strong> Rancho Water’s rebates page lists residential clothes washer rebates administered through the Metropolitan Water District’s SoCal Water$mart program. {a("rcwd_reb", "Source: Rancho California Water District, Rebates &amp; Programs")}.</li>
        <li><strong>Qualifying models and amounts:</strong> SoCal Water$mart lists residential High-Efficiency Clothes Washer rebates starting at $85 for models that meet or exceed the CEE Tier 1 standard. Exact amounts vary by water agency and depend on available funding, so check your address and current terms online before you buy. {a("watersmart", "Source: SoCal Water$mart, Residential Rebates")}.</li>
      </ul>

      <h2>6. Shops that list washer and dryer repair and name Temecula ({len(shops)})</h2>
      <p>Every shop below is in our directory, names Temecula on its own website, and lists washer and dryer repair. We re-checked each site on December 18, 2026; fees and hours are copied from those pages and can change, so confirm when you call. Temecula-based shops are listed first, followed by Murrieta and nearby regional shops. Not ranked.</p>
      <div class="table-scroll">
      <table>
        <thead>
          <tr><th scope="col">Shop</th><th scope="col">Phone</th><th scope="col">What its site says</th><th scope="col">Published visit fee</th><th scope="col">Hours</th><th scope="col">Source</th></tr>
        </thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
      </div>
    </article>
    <section class="section">
      <div class="grid grid-2">{cards}</div>
    </section>
    <article class="prose">
      <h2>7. Before you book</h2>
      <ul>
        <li><strong>Ask what the visit costs for your Temecula address.</strong> Three shops publish a number: NaSh Appliance Group lists a $79 diagnostic fee (waived with repair), Adessa Appliance Repair lists a $99 inspection fee (applied toward your repair), and Appliance Showroom lists a $129.00 service-call rate for Temecula. MMO says its service call is waived with a completed repair without publishing the amount. Compare more on our <a href="{e(href(page, FEES_PATH))}">Riverside County service-call fees</a> page.</li>
        <li><strong>Gas or electric?</strong> Tell the shop which kind of dryer you have, and whether it is a stacked or laundry-center unit, when you call.</li>
        <li><strong>Get the estimate in writing.</strong> The BHGS consumer guide says California service dealers must give you a written estimate, including the total price, before repairs. {a("bhgs", "Source: BHGS consumer guide")}. Ask for the shop’s BHGS registration number and <a href="{e(href(page, BHGS_GUIDE_PATH))}">look it up</a>.</li>
        <li><strong>Still under warranty?</strong> Call the manufacturer or the store you bought it from first.</li>
        <li><strong>Searching “washer repair Temecula”?</strong> Not every result is a local shop. Our checklist for <a href="{e(href(page, LEADMILL_PATH))}">spotting a lead-generation site</a> shows what to look for before you call.</li>
      </ul>
      <p>More options: the full <a href="{e(tem)}">Temecula directory page</a>, <a href="{e(tem_fridge)}">refrigerator repair in Temecula</a>, <a href="{e(MURRIETA_LAUNDRY_PATH)}">washer and dryer repair in Murrieta</a>, <a href="{e(cor_laundry)}">washer and dryer repair in Corona</a>, <a href="{e(riv_laundry)}">washer and dryer repair in Riverside</a>, and county-wide lists for <a href="{e(rc_washer)}">washer repair</a> and <a href="{e(rc_dryer)}">dryer repair</a> in Riverside County.</p>
      <p class="note">Run a Temecula-area shop that repairs washers and dryers and is not here? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> or email contact@indieappliancerepair.com.</p>
    </article>
    {aff_box(page, "parts-common")}
    <article class="prose">
      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("socalgas", "SoCalGas — Natural Gas Leaks")} (accessed {acc("socalgas")})</li>
          <li>{a("cpsc", "U.S. CPSC — Overheated Clothes Dryers Can Cause Fires (Publication 5022, PDF)")} (accessed {acc("cpsc")})</li>
          <li>{a("usfa", "U.S. Fire Administration — Clothes Dryer Fire Safety")} (accessed {acc("usfa")})</li>
          <li>{a("wp_hose", "Whirlpool WTW8040DW Use &amp; Care Guide, Washer Maintenance (ManualsLib copy)")} (accessed {acc("wp_hose")})</li>
          <li>{a("sce_area", "SCE service-area fact sheet (PDF; lists Temecula)")} and {a("sce_out", "SCE outage status")} (accessed {acc("sce_out")})</li>
          <li>{a("rcwd_reb", "Rancho California Water District — Rebates &amp; Programs")} (accessed {accessed})</li>
          <li>{a("watersmart", "SoCal Water$mart — Residential Rebates (High-Efficiency Clothes Washers)")} (accessed {accessed})</li>
          <li>{a("bhgs", "BHGS — A Consumer Guide to Electronic and Appliance Repair")} (accessed {acc("bhgs")})</li>
          {"".join(f'<li><a href="{e(checked[l["slug"]][3])}" rel="noopener noreferrer">{e(l["name"])} — washer and dryer services, fees, and hours</a> (accessed {accessed})</li>' for l in shops)}
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"Washer or dryer broken in Temecula, CA? Gas and dryer-vent safety, SCE outage check, Water$mart rebates, and {len(shops)} local shops with fees and hours.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Washer and dryer repair shops that serve Temecula, CA",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": absolute_url(listing_url(l))}
            for i, l in enumerate(shops)
        ],
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "What should I do if I smell gas near my gas dryer?",
             "acceptedAnswer": {"@type": "Answer", "text": "SoCalGas says to leave the area immediately and call it at 1-800-427-2200 from a safe location, and to call 9-1-1 if the leak may endanger life or property. Do not light a flame, switch lights or appliances on or off, or try to fix the leak yourself."}},
            {"@type": "Question", "name": "Why is my electric dryer tumbling with no heat?",
             "acceptedAnswer": {"@type": "Answer", "text": "Electric dryers use a double-pole 240-volt circuit; if one side of the breaker trips, the drum can still turn without heating. Check the breaker first, check SCE's outage status if other power is out, and inspect the lint screen and exhaust vent before paying for a part."}},
            {"@type": "Question", "name": "Are there rebates for a new clothes washer in Temecula?",
             "acceptedAnswer": {"@type": "Answer", "text": "On December 18, 2026, Rancho California Water District listed residential clothes washer rebates through the Metropolitan Water District's SoCal Water$mart program, which starts at $85 for models meeting or exceeding the CEE Tier 1 standard. Rebates vary by water agency and funding availability; verify eligibility before buying."}},
            {"@type": "Question", "name": "What does a washer or dryer service call cost in Temecula?",
             "acceptedAnswer": {"@type": "Answer", "text": "Only what shops publish: on December 18, 2026, NaSh Appliance Group listed a $79 diagnostic fee (waived with repair), Adessa Appliance Repair listed a $99 inspection fee (applied toward the repair), and Appliance Showroom listed a $129.00 service-call rate for Temecula. Other shops do not publish a fee amount; confirm when you call."}},
        ],
    })
    crumbs = [("/", "Home"), ("/riverside-county/", "Riverside County"), ("/riverside-county/temecula/", "Temecula"), (TEMECULA_LAUNDRY_PATH, "Washer and dryer repair")]
    write_page(page, layout(page, "Washer & Dryer Repair in Temecula, CA: Local Shops & Fees",
                            desc, body, "riverside-county", crumbs, extra_head=schema + faq))


MURRIETA_LAUNDRY_PATH = "/riverside-county/murrieta/washer-dryer-repair/"


def page_murrieta_laundry() -> None:
    """Riverside County city + appliance page: washer and dryer repair in Murrieta (shops re-checked on `accessed`)."""
    page = "riverside-county/murrieta/washer-dryer-repair/index.html"
    accessed = "2026-12-20"
    src = {
        "socalgas": "https://www.socalgas.com/safety/safety-and-prevention/natural-gas-leak",
        "cpsc": "https://www.cpsc.gov/s3fs-public/pdfs/5022.pdf",
        "usfa": "https://apps.usfa.fema.gov/publications/display?id=1178&page=1",
        "wp_hose": "https://www.manualslib.com/manual/4252351/Whirlpool-Cabrio-Wtw8040dw.html?page=13",
        "mur_util": "https://www.murrietaca.gov/DocumentCenter/View/16623/Utility-and-School-District-Contact-Information-PDF",
        "sce_out": "https://www.sce.com/outages-safety/outage-center/check-outage-status",
        "wmwd_reb": "https://www.wmwd.com/rebates",
        "emwd_reb": "https://www.emwd.org/save-us/waterwise-programs-and-rebates/residential-programs-rebates",
        "evmwd_reb": "https://www.evmwd.com/rebates",
        "rcwd_reb": "https://www.ranchowater.com/rebates",
        "watersmart": "https://socalwatersmart.com/en/residential/rebates/available-rebates/clothes-washers/",
        "bhgs": "https://www.bhgs.dca.ca.gov/consumers/ear.html",
    }
    src_accessed = {"usfa": "2026-12-14", "wp_hose": "2026-12-14", "bhgs": "2026-12-03"}

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    def acc(key: str) -> str:
        return src_accessed.get(key, accessed)

    NP_FEE = "No fee published on the pages we opened."
    # Only shops re-checked on `accessed` on their own sites. Each value: what the site says about
    # washers/dryers and Murrieta, the visit fee it publishes, hours, and the source URL we opened.
    checked = {
        "inland-valley-appliance-service": (
            "Murrieta local family business (43+ years; State license #A43064) serving Murrieta, Temecula, Menifee, Wildomar, Canyon Lake, South Winchester, and parts of Lake Elsinore. Lists washer and dryer repair among its services.",
            NP_FEE,
            "Mon–Fri 8 a.m.–5 p.m.",
            "https://inlandvalleyappliance.com/",
        ),
        "dons-appliances": (
            "Murrieta office of a family-owned business (locally owned and operated since 1983); its Murrieta page lists washer and dryer repair and names Murrieta, Temecula, Wildomar, Menifee, Lake Elsinore, French Valley, Winchester, and Canyon Lake. Advertises senior and veteran discounts.",
            NP_FEE,
            "Service Mon–Fri 8 a.m.–7 p.m.; Sat depending on availability; Sun closed (office Mon–Fri 9 a.m.–4:30 p.m.)",
            "https://donsappliancessocal.com/murrieta/",
        ),
        "assured-appliance-repair": (
            "Family-owned and operated by Temecula Valley natives, servicing the valley for over 15 years with 35+ years of industry experience. Lists washers and dryers and names Murrieta among the southwest Riverside County communities it serves; stocks common parts on its trucks.",
            "No fee published on the homepage we opened.",
            "Not published on the homepage we opened",
            "https://www.assuredappliancerepair.com/",
        ),
        "adessa-appliance-repair": (
            "Family-owned service based in French Valley, covering Temecula, Murrieta, Menifee, and nearby cities; lists washer repair and dryer repair with same-day service in most cases.",
            "$99 inspection fee applied toward your repair; quotes an upfront flat rate before work starts. 3-month warranty on every repair.",
            "Mon–Fri 8 a.m.–5:30 p.m.; Sat 9 a.m.–4 p.m.; Sun emergency only",
            "https://adessaappliance.com/",
        ),
        "socal-appliance-co": (
            "Based in Temecula; names Murrieta in its service area (with Temecula, Menifee, Lake Elsinore, Wildomar, French Valley, Winchester, Canyon Lake, and Sun City). Lists washers and dryers, and says dryer vent cleaning is available upon request.",
            "No fee published on the homepage we opened.",
            "Advertises 24/7 availability, including weekends and holidays",
            "https://socalapplianceco.com/",
        ),
        "mmo-appliance-repair": (
            "Owner-operated mobile service based in Riverside, locally owned since 2013; Murrieta is on its service-area list. Repairs front-load and top-load washers and stacked laundry centers, and its dryer page covers no-heat, no-tumble, and long-dry-time problems.",
            "Service-call fee waived with a completed repair; amount not published — call or text to confirm. Warranty on every completed repair.",
            "Mon–Sat 6 a.m.–10 p.m.; Sun closed",
            "https://mmoappliancerepair.com/services/washer-repair",
        ),
        "nash-appliance-group": (
            "Lists washer and dryer repair among its services and names Murrieta among the cities it serves (with Temecula, Menifee, Perris, Corona, Wildomar, and Lake Elsinore). No street address on the homepage.",
            "$79 diagnostic fee, waived with repair.",
            "Mon–Sat 9 a.m.–8 p.m.; Sun closed",
            "https://nashappliance.com/",
        ),
        "jim-appliance-repair": (
            "Locally owned, family-operated appliance and HVAC company based in Corona; its city list includes Murrieta, and its Appliance Repair page lists washers and dryers.",
            "No appliance-repair fee published. States a 5-year limited manufacturer warranty on installed parts and a 30-day labor warranty.",
            "Not published on the pages we opened",
            "https://jimappliances.com/appliance-repair/",
        ),
        "appliance-showroom-hemet": (
            "Hemet-based sales, parts, and repair shop servicing washers and dryers (in-warranty and out-of-warranty); asks callers to say whether the dryer is gas or electric. Stocks common parts.",
            "$129.00 service-call rate for Temecula, Murrieta, Wildomar, and Lake Elsinore; basic total labor listed as initial visit + $99.",
            "Store hours Mon–Fri 9 a.m.–5 p.m.; Sat 9 a.m.–3 p.m.; Sun closed (confirm service scheduling by phone)",
            "https://www.applianceshowroom.com/copy-of-sales",
        ),
    }
    rc_metro = next(m for m in live_metros() if m["slug"] == "riverside-county")
    by_slug = {l["slug"]: l for l in listings_for_metro("riverside-county")}
    shops = [by_slug[s] for s in checked if s in by_slug
             and {"washer", "dryer"} <= set(by_slug[s].get("appliances", []))]
    if not shops:
        return

    def base(l: dict) -> str:
        return (l.get("address") or {}).get("city") or "Not published"

    based = [l for l in shops if base(l) == "Murrieta"]
    rows = []
    for l in shops:
        what, fee, hours, url = checked[l["slug"]]
        rows.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">Based in {e(base(l))}</span></th>'
            f'<td><a href="{e(tel_href(l["phone"]))}">{e(l["phoneDisplay"])}</a></td>'
            f'<td>{e(what)}</td><td>{e(fee)}</td><td>{e(hours)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(accessed)}</span></td></tr>'
        )
    cards = "".join(listing_card(page, l) for l in shops)
    mur = href(page, "/riverside-county/murrieta/")
    mur_fridge = href(page, MURRIETA_FRIDGE_PATH)
    tem = href(page, "/riverside-county/temecula/")
    tem_laundry = href(page, TEMECULA_LAUNDRY_PATH)
    men_fridge = href(page, MENIFEE_FRIDGE_PATH)
    cor_laundry = href(page, CORONA_LAUNDRY_PATH)
    rc_washer = href(page, "/riverside-county/washer-repair/")
    rc_dryer = href(page, "/riverside-county/dryer-repair/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Murrieta · Southwest Riverside County, California</p>
      <h1>Washer and dryer repair in Murrieta, CA</h1>
      <p class="lede">A washer that won’t drain or a dryer that needs two cycles is worth fixing soon — and a clogged dryer vent is a fire risk, not just an annoyance. This page covers the safety steps first, how to rule out a power outage, the dryer-vent and washer-hose checks federal safety agencies and Whirlpool recommend, which of Murrieta’s four water districts to check for washer rebates if you decide to replace, and the {len(shops)} shops in our directory whose own sites list washer and dryer repair and name Murrieta — {len(based)} of them based right in the city — with the fees and hours each one publishes.</p>
      <p class="note">General information, not a diagnosis. Last checked: December 20, 2026.</p>
    </article>
    {sponsor_banner_html(page, "riverside-county")}{registration_html(page, rc_metro)}
    <article class="prose">
      <h2>1. Safety first</h2>
      <ul>
        <li><strong>Smell gas near a gas dryer?</strong> SoCalGas says to immediately evacuate the area and call it from a safe location at 1-800-427-2200, and to call 911 promptly from a safe location if the leak may endanger life or property. Do not light a flame, do not switch appliances or lights on or off, and do not try to fix the leak yourself. {a("socalgas", "Source: SoCalGas, Natural Gas Leaks")}.</li>
        <li><strong>Burning smell, smoke, or a dryer that is hot to the touch?</strong> Stop the cycle and unplug the dryer (or switch off its breaker). Do not leave just-dried clothes piled up if they were soiled with oils or solvents — the CPSC warns they can ignite after drying. {a("cpsc", "Source: CPSC, Overheated Clothes Dryers Can Cause Fires")}.</li>
        <li><strong>Water on the floor?</strong> Turn off the two faucets behind the washer and unplug it before you mop or move it.</li>
      </ul>

      <h2>2. Is it the machine or the power?</h2>
      <p>The City of Murrieta’s utility sheet (revised June 2026) lists Southern California Edison as the city’s electric company. {a("mur_util", "Source: City of Murrieta utility contact sheet (PDF)")}. Before you pay for a service call on a dead washer or electric dryer:</p>
      <ul>
        <li><strong>Check the breaker first.</strong> Electric dryers run on a double-pole 240-volt breaker; if half of that breaker trips, the drum can still tumble without any heat. Flip it fully off and back on once.</li>
        <li><strong>Check for an outage:</strong> if other rooms or neighbors are out too, check your address on {a("sce_out", "SCE’s outage status page")}, or call SCE at 1-800-611-1911 if the outage does not appear there.</li>
      </ul>

      <h2>3. Dryer taking forever? Check the vent before you pay for a part</h2>
      <p>The U.S. Consumer Product Safety Commission says lint that builds up in the dryer or exhaust duct can block airflow, cause excessive heat, and start a fire in some dryers, and that clothes still damp after a normal cycle, or drying that takes longer than normal, may be a sign the lint screen or exhaust duct is blocked. {a("cpsc", "Source: CPSC Publication 5022 (PDF)")}. The U.S. Fire Administration says you are at higher risk of a dryer fire if you don’t clean your lint filter and dryer vents. {a("usfa", "Source: USFA, Clothes Dryer Fire Safety")}. The CPSC’s checklist:</p>
      <ol>
        <li>Clean the lint screen before or after every load.</li>
        <li>With the dryer running, go outside and check that exhaust air is coming out of the wall or roof vent. If it is not, the vent or duct may be blocked.</li>
        <li>Clean behind the dryer, where lint builds up, and keep the area clear of clutter.</li>
        <li>Replace plastic or foil accordion-style duct with rigid or corrugated semi-rigid metal duct, which most manufacturers specify.</li>
        <li>Have a qualified service person clean the inside of the dryer cabinet from time to time.</li>
      </ol>
      <p>If the vent is clear and the dryer still runs cold, common causes are a thermal fuse, heating element, or (on gas models) an igniter. Our step-by-step guides cover <a href="{e(href(page, DIY_DRYER_PATH))}">a dryer that runs but won’t heat</a> and <a href="{e(href(page, DIY_DRYERDRUM_PATH))}">a dryer drum that won’t turn</a>. Gas valve and gas line work is a job for a technician.</p>

      <h2>4. Washer leaking or not draining? Start with the hoses and the drain</h2>
      <ul>
        <li><strong>Inlet hoses have a shelf life.</strong> Whirlpool’s use-and-care guide says to replace washer inlet hoses after 5 years of use to reduce the risk of hose failure, and sooner if you see bulges, kinks, cuts, wear, or leaks. It suggests writing the replacement date on the hose label. {a("wp_hose", "Source: Whirlpool WTW8040DW Use &amp; Care Guide, p. 13 (via ManualsLib)")}.</li>
        <li><strong>Leaving for a trip?</strong> The same guide says to turn off the water supply to the washer and unplug it while you are away, to avoid flooding from a pressure surge.</li>
        <li><strong>Odor or residue in an HE washer?</strong> Whirlpool says to use HE detergent and never more than the recommended amount, leave the lid open between loads, and run its cleaning cycle at least once a month or every 30 loads.</li>
        <li><strong>Water left in the drum?</strong> A clogged pump filter or kinked drain hose is common and often fixable at home; see our guide to <a href="{e(href(page, DIY_WASHER_PATH))}">a washer that won’t drain</a>.</li>
        <li><strong>Looking for a replacement part locally?</strong> Appliance Showroom in Hemet says its parts department stocks most common parts.</li>
      </ul>

      <h2>5. Thinking about replacing? Check your water district’s washer rebate first</h2>
      <p>If a repair quote on an older machine is close to the price of a new one, our <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair or replace?</a> guide walks through the decision. The City of Murrieta’s utility sheet lists four water districts — Western Municipal, Eastern Municipal, Elsinore Valley Municipal, and Rancho California — so check your water bill to see which one serves your address. On December 20, 2026:</p>
      <ul>
        <li><strong>Western Municipal Water District:</strong> lists $350 for a qualifying high-efficiency clothes washer, obtained through SoCal Water$mart; funding is limited. {a("wmwd_reb", "Source: Western Municipal Water District, Rebates and Programs")}.</li>
        <li><strong>Elsinore Valley Municipal Water District:</strong> lists high-efficiency clothes washer rebates starting at $85 per eligible model through SoCal Water$mart, and says customers have 12 months from purchase to apply. {a("evmwd_reb", "Source: Elsinore Valley Municipal Water District, Rebates")}.</li>
        <li><strong>Rancho California Water District:</strong> lists clothes washers among the residential rebates available to its customers through the Metropolitan Water District’s program. {a("rcwd_reb", "Source: Rancho California Water District, Rebates &amp; Programs")}.</li>
        <li><strong>Eastern Municipal Water District:</strong> lists high-efficiency clothes washers among its SoCal Water$mart residential rebates, and notes amounts can change and may be limited. {a("emwd_reb", "Source: EMWD, Residential Programs &amp; Rebates")}.</li>
        <li><strong>SoCal Water$mart:</strong> says high-efficiency clothes washer rebates start at $85 for models that meet or exceed the CEE Tier 1 standard; your district’s amount can be higher. {a("watersmart", "Source: SoCal Water$mart, High-Efficiency Clothes Washers")}.</li>
      </ul>

      <h2>6. Shops that list washer and dryer repair and name Murrieta ({len(shops)})</h2>
      <p>Every shop below is in our directory, names Murrieta on its own website, and lists washer and dryer repair. We re-checked each site on December 20, 2026; fees and hours are copied from those pages and can change, so confirm when you call. Murrieta-based shops are listed first, followed by Temecula and nearby regional shops. Not ranked.</p>
      <div class="table-scroll">
      <table>
        <thead>
          <tr><th scope="col">Shop</th><th scope="col">Phone</th><th scope="col">What its site says</th><th scope="col">Published visit fee</th><th scope="col">Hours</th><th scope="col">Source</th></tr>
        </thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
      </div>
      <p class="note">Left off this list: Tim’s Fridge Repair (Menifee), which lists refrigerators and freezers, not laundry; and Appliance Solutions (Corona), whose directory listing does not name washers or dryers.</p>
    </article>
    <section class="section">
      <div class="grid grid-2">{cards}</div>
    </section>
    <article class="prose">
      <h2>7. Before you book</h2>
      <ul>
        <li><strong>Ask what the visit costs for your Murrieta address.</strong> Three shops publish a number: NaSh Appliance Group lists a $79 diagnostic fee (waived with repair), Adessa Appliance Repair lists a $99 inspection fee (applied toward your repair), and Appliance Showroom lists a $129.00 service-call rate for Murrieta. MMO says its service call is waived with a completed repair without publishing the amount. Compare more on our <a href="{e(href(page, FEES_PATH))}">Riverside County service-call fees</a> page.</li>
        <li><strong>Gas or electric?</strong> Tell the shop which kind of dryer you have, and whether it is a stacked or laundry-center unit, when you call.</li>
        <li><strong>Get the estimate in writing.</strong> The BHGS consumer guide says California service dealers must give you a written estimate, including the total price, before repairs. {a("bhgs", "Source: BHGS consumer guide")}. Ask for the shop’s BHGS registration number and <a href="{e(href(page, BHGS_GUIDE_PATH))}">look it up</a>.</li>
        <li><strong>Still under warranty?</strong> Call the manufacturer or the store you bought it from first.</li>
        <li><strong>Searching “washer repair Murrieta”?</strong> Not every result is a local shop. Our checklist for <a href="{e(href(page, LEADMILL_PATH))}">spotting a lead-generation site</a> shows what to look for before you call.</li>
      </ul>
      <p>More options: the full <a href="{e(mur)}">Murrieta directory page</a>, <a href="{e(mur_fridge)}">refrigerator repair in Murrieta</a>, <a href="{e(href(page, MURRIETA_OVEN_PATH))}">oven and range repair in Murrieta</a>, <a href="{e(tem_laundry)}">washer and dryer repair in Temecula</a>, <a href="{e(cor_laundry)}">washer and dryer repair in Corona</a>, <a href="{e(href(page, MENIFEE_LAUNDRY_PATH))}">washer and dryer repair in Menifee</a>, <a href="{e(men_fridge)}">refrigerator repair in Menifee</a>, and county-wide lists for <a href="{e(rc_washer)}">washer repair</a> and <a href="{e(rc_dryer)}">dryer repair</a> in Riverside County.</p>
      <p class="note">Run a Murrieta-area shop that repairs washers and dryers and is not here? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> or email contact@indieappliancerepair.com.</p>
    </article>
    {aff_box(page, "parts-common")}
    <article class="prose">
      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("socalgas", "SoCalGas — Natural Gas Leaks")} (accessed {acc("socalgas")})</li>
          <li>{a("cpsc", "U.S. CPSC — Overheated Clothes Dryers Can Cause Fires (Publication 5022, PDF)")} (accessed {acc("cpsc")})</li>
          <li>{a("usfa", "U.S. Fire Administration — Clothes Dryer Fire Safety")} (accessed {acc("usfa")})</li>
          <li>{a("wp_hose", "Whirlpool WTW8040DW Use &amp; Care Guide, Washer Maintenance (ManualsLib copy)")} (accessed {acc("wp_hose")})</li>
          <li>{a("mur_util", "City of Murrieta — Utility and School District Contact Information (PDF, revised 06/2026)")} (accessed {accessed})</li>
          <li>{a("sce_out", "SCE — Check Outage Status")} (accessed {accessed})</li>
          <li>{a("wmwd_reb", "Western Municipal Water District — Rebates and Programs")} (accessed {accessed})</li>
          <li>{a("emwd_reb", "Eastern Municipal Water District — SoCal Water$mart Residential Programs &amp; Rebates")} (accessed {accessed})</li>
          <li>{a("evmwd_reb", "Elsinore Valley Municipal Water District — Rebates")} (accessed {accessed})</li>
          <li>{a("rcwd_reb", "Rancho California Water District — Rebates &amp; Programs")} (accessed {accessed})</li>
          <li>{a("watersmart", "SoCal Water$mart — High-Efficiency Clothes Washers")} (accessed {accessed})</li>
          <li>{a("bhgs", "BHGS — A Consumer Guide to Electronic and Appliance Repair")} (accessed {acc("bhgs")})</li>
          {"".join(f'<li><a href="{e(checked[l["slug"]][3])}" rel="noopener noreferrer">{e(l["name"])} — washer and dryer services, fees, and hours</a> (accessed {accessed})</li>' for l in shops)}
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"Washer or dryer broken in Murrieta, CA? Gas and dryer-vent safety, SCE outage check, water-district rebates, and {len(shops)} local shops with fees and hours.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Washer and dryer repair shops that serve Murrieta, CA",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": absolute_url(listing_url(l))}
            for i, l in enumerate(shops)
        ],
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "What should I do if I smell gas near my gas dryer?",
             "acceptedAnswer": {"@type": "Answer", "text": "SoCalGas says to immediately evacuate the area and call it from a safe location at 1-800-427-2200, and to call 911 promptly from a safe location if the leak may endanger life or property. Do not light a flame, switch lights or appliances on or off, or try to fix the leak yourself."}},
            {"@type": "Question", "name": "Why is my electric dryer tumbling with no heat?",
             "acceptedAnswer": {"@type": "Answer", "text": "Electric dryers use a double-pole 240-volt circuit; if one side of the breaker trips, the drum can still turn without heating. Check the breaker first, check SCE's outage status if other power is out, and inspect the lint screen and exhaust vent before paying for a part."}},
            {"@type": "Question", "name": "Are there rebates for a new clothes washer in Murrieta?",
             "acceptedAnswer": {"@type": "Answer", "text": "It depends on your water district. On December 20, 2026, Western Municipal Water District listed $350 for a qualifying high-efficiency clothes washer, and Elsinore Valley Municipal Water District listed high-efficiency clothes washer rebates starting at $85. Eastern Municipal and Rancho California also list clothes washer rebates through SoCal Water$mart. Check your water bill for your district and verify current terms before buying."}},
            {"@type": "Question", "name": "What does a washer or dryer service call cost in Murrieta?",
             "acceptedAnswer": {"@type": "Answer", "text": "Only what shops publish: on December 20, 2026, NaSh Appliance Group listed a $79 diagnostic fee (waived with repair), Adessa Appliance Repair listed a $99 inspection fee (applied toward the repair), and Appliance Showroom listed a $129.00 service-call rate for Murrieta. Other shops do not publish a fee amount; confirm when you call."}},
        ],
    })
    crumbs = [("/", "Home"), ("/riverside-county/", "Riverside County"), ("/riverside-county/murrieta/", "Murrieta"), (MURRIETA_LAUNDRY_PATH, "Washer and dryer repair")]
    write_page(page, layout(page, "Washer & Dryer Repair in Murrieta, CA: Local Shops & Fees",
                            desc, body, "riverside-county", crumbs, extra_head=schema + faq))


MENIFEE_LAUNDRY_PATH = "/riverside-county/menifee/washer-dryer-repair/"


def page_menifee_laundry() -> None:
    """Riverside County city + appliance page: washer and dryer repair in Menifee (shops re-checked on accessed date)."""
    page = "riverside-county/menifee/washer-dryer-repair/index.html"
    accessed = "2026-12-24"
    src = {
        "socalgas": "https://www.socalgas.com/safety/safety-and-prevention/natural-gas-leak",
        "cpsc": "https://www.cpsc.gov/s3fs-public/pdfs/5022.pdf",
        "usfa": "https://apps.usfa.fema.gov/publications/display?id=1178&page=1",
        "wp_hose": "https://www.manualslib.com/manual/4252351/Whirlpool-Cabrio-Wtw8040dw.html?page=13",
        "city_util": "https://www.menifee.ca.gov/BusinessDirectoryII.aspx?lngBusinessCategoryID=35",
        "sce_out": "https://www.sce.com/outages-safety/outage-center/check-outage-status",
        "emwd_area": "https://www.emwd.org/what-we-do/drinking-water-service",
        "emwd_ccr": "https://content.emwd.org/sites/default/files/2026-06/2025%20CCR%20FINAL%20-%20for%20web_2.pdf",
        "emwd_reb": "https://www.emwd.org/save-us/waterwise-programs-and-rebates/residential-programs-rebates",
        "watersmart": "https://socalwatersmart.com/en/residential/rebates/available-rebates/clothes-washers/",
        "bhgs": "https://www.bhgs.dca.ca.gov/consumers/ear.html",
    }
    src_accessed = {
        "socalgas": "2026-12-20",
        "cpsc": "2026-12-20",
        "usfa": "2026-12-14",
        "wp_hose": "2026-12-14",
        "city_util": "2026-12-12",
        "sce_out": "2026-12-20",
        "emwd_area": "2026-12-12",
        "emwd_ccr": "2026-12-12",
        "bhgs": "2026-12-03",
    }

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    def acc(key: str) -> str:
        return src_accessed.get(key, accessed)

    checked = {
        "appliance-showroom-hemet": (
            "Hemet appliance store with an in-house service department that lists washers and gas or electric dryers. Menifee and Sun City are in its middle rate tier.",
            "$109.00 service-call rate for Sun City, Menifee, Perris, and Winchester ($76.00 for Romoland, Homeland, and Nuevo); basic labor listed as initial visit plus $99.",
            "Store: Mon–Fri 9 a.m.–5 p.m.; Sat 9 a.m.–3 p.m.; Sun closed",
            "https://www.applianceshowroom.com/copy-of-sales",
        ),
        "inland-valley-appliance-service": (
            "Murrieta family business (owner Rob Trousas, 43+ years in appliance repair); lists washer and dryer repair and names Menifee among the cities it serves. Publishes License #A43064.",
            "Not published on the site",
            "Mon–Fri 8 a.m.–5 p.m.",
            "https://inlandvalleyappliance.com/",
        ),
        "dons-appliances": (
            "Murrieta-area family-owned-and-operated shop; lists washer and dryer repair plus coin-operated laundry repair, and serves Menifee.",
            "Not published on the site",
            "Service: Mon–Fri 8 a.m.–7 p.m.; Sat by availability; Sun closed (office Mon–Fri 9 a.m.–4:30 p.m.)",
            "https://donsappliancessocal.com/",
        ),
        "assured-appliance-repair": (
            "Temecula family-owned shop (owner Michael, a Temecula Valley native); lists washer and dryer repair and names Menifee and Sun City on its homepage.",
            "Not published on the site",
            "Not published on the page we opened",
            "https://www.assuredappliancerepair.com/",
        ),
        "adessa-appliance-repair": (
            "Temecula-area shop that lists washers and dryers, names Menifee in its service area, and advertises upfront flat-rate pricing with a 3-month warranty.",
            "$99 inspection fee, applied to your repair.",
            "Mon–Fri 8 a.m.–5:30 p.m.; Sat 9 a.m.–4 p.m.; Sun emergency only",
            "https://adessaappliance.com/",
        ),
        "socal-appliance-co": (
            "Temecula-area shop (says BEAR Certified, licensed, and insured); lists washers, dryers, and dryer vent cleaning upon request, and names Menifee and Sun City.",
            "Not published on the site",
            "24/7 customer service listed on site",
            "https://socalapplianceco.com/",
        ),
        "mmo-appliance-repair": (
            "Owner-operated mobile service based in Riverside (owner Michael); lists washer repair and dryer repair and names Menifee in its service area.",
            "Service-call fee waived with a completed repair; asks you to call or text your city or ZIP for the fee before booking.",
            "Mon–Sat 6 a.m.–10 p.m.; Sun closed",
            "https://mmoappliancerepair.com/",
        ),
        "nash-appliance-group": (
            "Lists washer and dryer repair and names Menifee among the areas it serves. No street address published on the homepage.",
            "$79 diagnostic fee, waived with repair.",
            "Mon–Sat 9 a.m.–8 p.m.; Sun closed",
            "https://nashappliance.com/",
        ),
        "jim-appliance-repair": (
            "Corona-based, locally owned, family-operated company; lists washers and dryers on its Appliance Repair page and includes Menifee in its service area.",
            "No appliance-repair fee published. States a 5-year limited manufacturer warranty on installed parts and a 30-day labor warranty.",
            "Not published on the pages we opened",
            "https://jimappliances.com/services/appliance-repair/",
        ),
    }
    rc_metro = next(m for m in live_metros() if m["slug"] == "riverside-county")
    by_slug = {l["slug"]: l for l in listings_for_metro("riverside-county")}
    shops = [by_slug[s] for s in checked if s in by_slug
             and {"washer", "dryer"} <= set(by_slug[s].get("appliances", []))]
    if not shops:
        return

    def base(l: dict) -> str:
        return (l.get("address") or {}).get("city") or "Not published"

    rows = []
    for l in shops:
        what, fee, hours, url = checked[l["slug"]]
        rows.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">Based in {e(base(l))}</span></th>'
            f'<td><a href="{e(tel_href(l["phone"]))}">{e(l["phoneDisplay"])}</a></td>'
            f'<td>{e(what)}</td><td>{e(fee)}</td><td>{e(hours)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(accessed)}</span></td></tr>'
        )
    cards = "".join(listing_card(page, l) for l in shops)
    men = href(page, "/riverside-county/menifee/")
    men_fridge = href(page, MENIFEE_FRIDGE_PATH)
    mur_laundry = href(page, MURRIETA_LAUNDRY_PATH)
    tem_laundry = href(page, TEMECULA_LAUNDRY_PATH)
    cor_laundry = href(page, CORONA_LAUNDRY_PATH)
    rc_washer = href(page, "/riverside-county/washer-repair/")
    rc_dryer = href(page, "/riverside-county/dryer-repair/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Menifee · Southwest Riverside County, California</p>
      <h1>Washer and dryer repair in Menifee, CA</h1>
      <p class="lede">A washer that will not drain or a dryer that needs two cycles is worth checking right away — and a clogged dryer vent is a fire risk, not just a nuisance. This page covers the safety steps first, how to rule out a power outage or half-tripped 240-volt breaker, the dryer-vent and inlet-hose checks federal safety agencies and Whirlpool recommend, what Eastern Municipal Water District’s report says about Menifee water and high-efficiency washer rebates, and the {len(shops)} shops in our directory whose own sites list washer and dryer repair and name Menifee — with the fees and hours each one publishes.</p>
      <p class="note">General information, not a diagnosis. None of the {len(shops)} laundry shops below publishes a Menifee street address; all {len(shops)} dispatch from nearby Riverside County cities (Hemet, Murrieta, Temecula, Riverside, or Corona) and name Menifee in their service area. Last checked: December 24, 2026.</p>
    </article>
    {sponsor_banner_html(page, "riverside-county")}{registration_html(page, rc_metro)}
    <article class="prose">
      <h2>1. Safety first</h2>
      <ul>
        <li><strong>Smell gas near a gas dryer?</strong> SoCalGas says to immediately evacuate the area and call it from a safe location at 1-800-427-2200, and to call 911 promptly from a safe location if the leak may endanger life or property. Do not light a flame, do not switch appliances or lights on or off, and do not try to fix the leak yourself. {a("socalgas", "Source: SoCalGas, Natural Gas Leaks")}.</li>
        <li><strong>Burning smell, smoke, or a dryer that is hot to the touch?</strong> Stop the cycle and unplug the dryer (or switch off its breaker). Do not leave just-dried clothes piled up if they were soiled with oils or solvents — the CPSC warns they can ignite after drying. {a("cpsc", "Source: CPSC, Overheated Clothes Dryers Can Cause Fires")}.</li>
        <li><strong>Water on the floor?</strong> Turn off the two faucets behind the washer and unplug it before you mop or move it.</li>
      </ul>

      <h2>2. Is it the machine or the power?</h2>
      <p>The City of Menifee’s utility directory lists Southern California Edison for electricity, at (800) 655-4555. {a("city_util", "Source: City of Menifee resource directory, utilities")}. Before you pay for a service call on a dead washer or electric dryer:</p>
      <ul>
        <li><strong>Check the breaker first.</strong> Electric dryers run on a double-pole 240-volt breaker; if half of that breaker trips, the drum can still tumble without any heat. Flip it fully off and back on once.</li>
        <li><strong>Check for an outage:</strong> if other rooms or neighbors are out too, check your address on {a("sce_out", "SCE’s outage status page")}, or call SCE at 1-800-611-1911 if the outage does not appear there.</li>
      </ul>

      <h2>3. Dryer taking forever? Check the vent before you pay for a part</h2>
      <p>The U.S. Consumer Product Safety Commission says lint that builds up in the dryer or exhaust duct can block airflow, cause excessive heat, and start a fire in some dryers, and that clothes still damp after a normal cycle, or drying that takes longer than normal, may be a sign the lint screen or exhaust duct is blocked. {a("cpsc", "Source: CPSC Publication 5022 (PDF)")}. The U.S. Fire Administration says you are at higher risk of a dryer fire if you don’t clean your lint filter and dryer vents. {a("usfa", "Source: USFA, Clothes Dryer Fire Safety")}. The CPSC’s checklist:</p>
      <ol>
        <li>Clean the lint screen before or after every load.</li>
        <li>With the dryer running, go outside and check that exhaust air is coming out of the wall or roof vent. If it is not, the vent or duct may be blocked.</li>
        <li>Clean behind the dryer, where lint builds up, and keep the area clear of clutter.</li>
        <li>Replace plastic or foil accordion-style duct with rigid or corrugated semi-rigid metal duct, which most manufacturers specify.</li>
        <li>Have a qualified service person clean the inside of the dryer cabinet from time to time. (SoCal Appliance Co below notes dryer vent cleaning upon request.)</li>
      </ol>
      <p>If the vent is clear and the dryer still runs cold, common causes are a thermal fuse, heating element, or (on gas models) an igniter. Our step-by-step guides cover <a href="{e(href(page, DIY_DRYER_PATH))}">a dryer that runs but won’t heat</a> and <a href="{e(href(page, DIY_DRYERDRUM_PATH))}">a dryer drum that won’t turn</a>. Gas valve and gas line work is a job for a technician.</p>

      <h2>4. Washer hoses, drains, and Menifee water hardness</h2>
      <ul>
        <li><strong>Inlet hoses have a shelf life.</strong> Whirlpool’s use-and-care guide says to replace washer inlet hoses after 5 years of use to reduce the risk of hose failure, and sooner if you see bulges, kinks, cuts, wear, or leaks. It suggests writing the replacement date on the hose label. {a("wp_hose", "Source: Whirlpool WTW8040DW Use &amp; Care Guide")}.</li>
        <li><strong>Slow fill or mineral buildup?</strong> Eastern Municipal Water District (EMWD, 951-928-3777) provides retail drinking water to Menifee and nearby Romoland. {a("emwd_area", "Source: EMWD drinking water service")}. Its 2025 water quality report places Menifee in the Mills service area (Mills Filtration Plant: 4.8–5.5 grains per gallon, average 5.1; desalination complex blend: 4.1–8.9 gpg, average 6.3; occasional Skinner Filtration Plant: 13.3–13.6 gpg, average 13.4 — moderately hard to hard on EMWD’s own scale). {a("emwd_ccr", "Source: EMWD 2025 Water Quality Report (PDF)")}. If a washer fills slowly, turn off the faucets, disconnect the hoses, and inspect the small inlet screens for sediment or mineral scale before replacing the water valve.</li>
        <li><strong>Standing water in the tub?</strong> Check for a kinked drain hose or a clogged pump filter (on front-loaders) before booking. See our guide on <a href="{e(href(page, DIY_WASHER_PATH))}">a washer that won’t drain</a>.</li>
      </ul>

      <h2>5. Replacing instead of repairing? Menifee washer rebates</h2>
      <p>If an older washer needs a major bearing, transmission, or control-board repair, check <a href="{e(href(page, "/guides/repair-vs-replace/"))}">our repair-or-replace guide</a> first. If you decide to replace, EMWD lists High Efficiency Clothes Washers on its {a("emwd_reb", "SoCal Water$mart residential rebates page")}, and {a("watersmart", "SoCal Water$mart")} lists clothes-washer rebates starting at $85 for models that meet or exceed the CEE Tier 1 standard. Check the Qualifying Products List and current funding before buying.</p>

      <h2>6. Local shops that list washer and dryer repair and name Menifee ({len(shops)})</h2>
      <p>Every shop below was checked on its own website on December 24, 2026. Only shops whose own pages list washer and dryer repair and name Menifee are included. We do not rank them, and we list only the fee and hour details each shop publishes.</p>
      <div class="table-wrap">
      <table class="data-table">
        <thead><tr><th>Shop</th><th>Phone</th><th>What its site says</th><th>Published fee</th><th>Published hours</th><th>Source</th></tr></thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
      </div>
    </article>
    <section class="section">
      <div class="grid grid-2">{cards}</div>
    </section>
    <article class="prose">
      <h2>7. Before you book</h2>
      <ul>
        <li><strong>Ask what the visit costs for your Menifee address.</strong> Three shops above publish a number: NaSh Appliance Group lists a $79 diagnostic fee (waived with repair), Adessa Appliance Repair lists a $99 inspection fee (applied toward your repair), and Appliance Showroom lists a $109.00 service-call rate for Menifee and Sun City ($76.00 for Romoland). MMO says its service call is waived with a completed repair without publishing the amount. Compare more on our <a href="{e(href(page, FEES_PATH))}">Riverside County service-call fees</a> page.</li>
        <li><strong>Gas or electric?</strong> Tell the shop whether your dryer is gas or electric, and whether it is a stacked or laundry-center unit, when you call.</li>
        <li><strong>Get the estimate in writing.</strong> The BHGS consumer guide says California service dealers must give you a written estimate, including the total price, before repairs. {a("bhgs", "Source: BHGS consumer guide")}. Ask for the shop’s BHGS registration number and <a href="{e(href(page, BHGS_GUIDE_PATH))}">look it up</a>.</li>
        <li><strong>Still under warranty?</strong> Call the manufacturer or the store you bought it from first.</li>
        <li><strong>Searching “washer repair Menifee”?</strong> Not every result is a local shop. Our checklist for <a href="{e(href(page, LEADMILL_PATH))}">spotting a lead-generation site</a> shows what to look for before you call.</li>
      </ul>
      <p>More options: the full <a href="{e(men)}">Menifee directory page</a>, <a href="{e(men_fridge)}">refrigerator repair in Menifee</a>, <a href="{e(mur_laundry)}">washer and dryer repair in Murrieta</a>, <a href="{e(tem_laundry)}">washer and dryer repair in Temecula</a>, <a href="{e(cor_laundry)}">washer and dryer repair in Corona</a>, and county-wide lists for <a href="{e(rc_washer)}">washer repair</a> and <a href="{e(rc_dryer)}">dryer repair</a> in Riverside County.</p>
      <p class="note">Run a Menifee-area shop that repairs washers and dryers and is not here? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> or email contact@indieappliancerepair.com.</p>
    </article>
    {aff_box(page, "parts-common")}
    <article class="prose">
      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("socalgas", "SoCalGas — Natural Gas Leaks")} (accessed {acc("socalgas")})</li>
          <li>{a("cpsc", "U.S. CPSC — Overheated Clothes Dryers Can Cause Fires (Publication 5022, PDF)")} (accessed {acc("cpsc")})</li>
          <li>{a("usfa", "U.S. Fire Administration — Clothes Dryer Fire Safety")} (accessed {acc("usfa")})</li>
          <li>{a("wp_hose", "Whirlpool WTW8040DW Use &amp; Care Guide, Washer Maintenance (ManualsLib copy)")} (accessed {acc("wp_hose")})</li>
          <li>{a("city_util", "City of Menifee — Resource Directory: utilities")} (accessed {acc("city_util")})</li>
          <li>{a("sce_out", "SCE — Check Outage Status")} (accessed {acc("sce_out")})</li>
          <li>{a("emwd_area", "Eastern Municipal Water District — Drinking Water Service")} (accessed {acc("emwd_area")})</li>
          <li>{a("emwd_ccr", "Eastern Municipal Water District — 2025 Water Quality Report (PDF, published 2026)")} (accessed {acc("emwd_ccr")})</li>
          <li>{a("emwd_reb", "Eastern Municipal Water District — SoCal Water$mart Residential Programs &amp; Rebates")} (accessed {accessed})</li>
          <li>{a("watersmart", "SoCal Water$mart — High-Efficiency Clothes Washers")} (accessed {accessed})</li>
          <li>{a("bhgs", "BHGS — A Consumer Guide to Electronic and Appliance Repair")} (accessed {acc("bhgs")})</li>
          {"".join(f'<li><a href="{e(checked[l["slug"]][3])}" rel="noopener noreferrer">{e(l["name"])} — washer and dryer services, fees, and hours</a> (accessed {accessed})</li>' for l in shops)}
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"Washer or dryer broken in Menifee, CA? Gas and dryer-vent safety, SCE outage check, EMWD washer rebates, and {len(shops)} local shops with fees and hours.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Washer and dryer repair shops that serve Menifee, CA",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": absolute_url(listing_url(l))}
            for i, l in enumerate(shops)
        ],
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "What should I do if I smell gas near my gas dryer?",
             "acceptedAnswer": {"@type": "Answer", "text": "SoCalGas says to immediately evacuate the area and call it from a safe location at 1-800-427-2200, and to call 911 promptly from a safe location if the leak may endanger life or property. Do not light a flame, switch lights or appliances on or off, or try to fix the leak yourself."}},
            {"@type": "Question", "name": "Why is my electric dryer tumbling with no heat?",
             "acceptedAnswer": {"@type": "Answer", "text": "Electric dryers use a double-pole 240-volt circuit; if one side of the breaker trips, the drum can still turn without heating. Check the breaker first, check SCE’s outage status if other power is out, and inspect the lint screen and exhaust vent before paying for a part."}},
            {"@type": "Question", "name": "Are there rebates for a new clothes washer in Menifee?",
             "acceptedAnswer": {"@type": "Answer", "text": "Eastern Municipal Water District lists High Efficiency Clothes Washers on its SoCal Water$mart residential rebates page, and on December 24, 2026 SoCal Water$mart listed clothes-washer rebates starting at $85 for CEE Tier 1 qualifying models. Check the Qualifying Products List and current funding before buying."}},
            {"@type": "Question", "name": "What does a washer or dryer service call cost in Menifee?",
             "acceptedAnswer": {"@type": "Answer", "text": "Only what shops publish: on December 24, 2026, NaSh Appliance Group listed a $79 diagnostic fee (waived with repair), Adessa Appliance Repair listed a $99 inspection fee (applied toward the repair), and Appliance Showroom listed a $109.00 service-call rate for Menifee and Sun City ($76.00 for Romoland). Other shops do not publish a fee amount; confirm when you call."}},
        ],
    })
    crumbs = [("/", "Home"), ("/riverside-county/", "Riverside County"), ("/riverside-county/menifee/", "Menifee"), (MENIFEE_LAUNDRY_PATH, "Washer and dryer repair")]
    write_page(page, layout(page, "Washer & Dryer Repair in Menifee, CA: Local Shops & Fees",
                            desc, body, "riverside-county", crumbs, extra_head=schema + faq))

MURRIETA_OVEN_PATH = "/riverside-county/murrieta/oven-range-repair/"


def page_murrieta_oven_range() -> None:
    """Riverside County city + appliance page: oven and range repair in Murrieta (shops re-checked on `accessed`)."""
    page = "riverside-county/murrieta/oven-range-repair/index.html"
    accessed = "2026-12-22"
    src = {
        "socalgas": "https://www.socalgas.com/safety/safety-and-prevention/natural-gas-leak",
        "cdc_co": "https://www.cdc.gov/natural-disasters/psa-toolkit/dont-heat-your-home-with-a-gas-oven.html",
        "nfpa": "https://www.nfpa.org/en/education-and-research/home-fire-safety/cooking",
        "mur_util": "https://www.murrietaca.gov/DocumentCenter/View/16623/Utility-and-School-District-Contact-Information-PDF",
        "sce_out": "https://www.sce.com/outages-safety/outage-center/check-outage-status",
        "ge_power": "https://products.geappliances.com/appliance/gea-support-search-content?contentId=17866",
        "ge_noheat": "https://products.geappliances.com/appliance/gea-support-search-content?contentId=16242",
        "ge_selfclean": "https://products.geappliances.com/appliance/gea-support-search-content?contentId=19655",
        "bhgs": "https://www.bhgs.dca.ca.gov/consumers/ear.html",
    }
    src_accessed = {"mur_util": "2026-12-20", "sce_out": "2026-12-20", "bhgs": "2026-12-03"}

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    def acc(key: str) -> str:
        return src_accessed.get(key, accessed)

    NP_FEE = "No fee published on the pages we opened."
    # Only shops re-checked on `accessed` on their own sites. Each value: what the site says about
    # ovens/ranges and Murrieta, the visit fee it publishes, hours, and the source URL we opened.
    checked = {
        "inland-valley-appliance-service": (
            "Murrieta local family business (State license #A43064) serving southern Riverside County including Murrieta. Lists Oven & Range Repair for electrical faults, gas connection issues, and worn components.",
            NP_FEE,
            "Mon–Fri 8 a.m.–5 p.m.",
            "https://inlandvalleyappliance.com/",
        ),
        "dons-appliances": (
            "Murrieta office of a family-owned business; its Murrieta page lists ovens among the appliances it services and names Murrieta, Temecula, Menifee, and nearby cities.",
            NP_FEE,
            "Service Mon–Fri 8 a.m.–7 p.m.; Sat depending on availability; Sun closed (office Mon–Fri 9 a.m.–4:30 p.m.)",
            "https://donsappliancessocal.com/murrieta/",
        ),
        "assured-appliance-repair": (
            "Family-owned Temecula Valley service; lists ovens on its homepage, names Murrieta in its service area, and says it stocks common parts on its trucks to aim for one-trip repairs.",
            "No fee published on the homepage we opened.",
            "Not published on the homepage we opened",
            "https://www.assuredappliancerepair.com/",
        ),
        "adessa-appliance-repair": (
            "Family-owned service based in French Valley covering Murrieta, Temecula, Menifee, and nearby cities; lists Oven & Range Repair with same-day service in most cases.",
            "$99 inspection fee applied toward your repair; quotes a flat rate before work starts. 3-month warranty on every repair.",
            "Mon–Fri 8 a.m.–5:30 p.m.; Sat 9 a.m.–4 p.m.; Sun emergency only",
            "https://adessaappliance.com/",
        ),
        "socal-appliance-co": (
            "Based in Temecula; names Murrieta in its service area and lists oven ranges and stoves among the residential and emergency appliances it services.",
            "No fee published on the homepage we opened.",
            "Advertises 24/7 availability, including weekends and holidays",
            "https://socalapplianceco.com/",
        ),
        "mmo-appliance-repair": (
            "Owner-operated mobile service based in Riverside since 2013; Murrieta is on its service-area list. Lists Oven & Stove Repair for bake or broil elements out, burners not lighting, and temperature issues.",
            "Service-call fee waived with a completed repair; amount not published — call or text to confirm. Warranty on every completed repair.",
            "Mon–Sat 6 a.m.–10 p.m.; Sun closed",
            "https://mmoappliancerepair.com/",
        ),
        "nash-appliance-group": (
            "Lists oven and stove repair among its services and names Murrieta among the cities it serves (with Temecula, Menifee, Perris, Corona, Wildomar, and Lake Elsinore). No street address on the homepage.",
            "$79 diagnostic fee, waived with repair.",
            "Mon–Sat 9 a.m.–8 p.m.; Sun closed",
            "https://nashappliance.com/",
        ),
        "jim-appliance-repair": (
            "Locally owned, family-operated appliance and HVAC company based in Corona; its city list includes Murrieta, and its Appliance Repair page lists ovens, ranges, cooktops, and range hoods.",
            "No appliance-repair fee published. States a 5-year limited manufacturer warranty on installed parts and a 30-day labor warranty.",
            "Not published on the pages we opened",
            "https://jimappliances.com/appliance-repair/",
        ),
        "appliance-showroom-hemet": (
            "Hemet-based sales, parts, and repair shop servicing ovens, ranges, and cooktops; stocks most common parts in its parts department and can order others by phone.",
            "$129.00 service-call rate for Temecula, Murrieta, Wildomar, and Lake Elsinore; basic total labor listed as initial visit + $99.",
            "Store hours Mon–Fri 9 a.m.–5 p.m.; Sat 9 a.m.–3 p.m.; Sun closed (confirm service scheduling by phone)",
            "https://www.applianceshowroom.com/copy-of-sales",
        ),
    }
    rc_metro = next(m for m in live_metros() if m["slug"] == "riverside-county")
    by_slug = {l["slug"]: l for l in listings_for_metro("riverside-county")}
    shops = [by_slug[s] for s in checked if s in by_slug
             and "oven-range" in set(by_slug[s].get("appliances", []))]
    if not shops:
        return

    def base(l: dict) -> str:
        return (l.get("address") or {}).get("city") or "Not published"

    based = [l for l in shops if base(l) == "Murrieta"]
    rows = []
    for l in shops:
        what, fee, hours, url = checked[l["slug"]]
        rows.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">Based in {e(base(l))}</span></th>'
            f'<td><a href="{e(tel_href(l["phone"]))}">{e(l["phoneDisplay"])}</a></td>'
            f'<td>{e(what)}</td><td>{e(fee)}</td><td>{e(hours)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(accessed)}</span></td></tr>'
        )
    cards = "".join(listing_card(page, l) for l in shops)
    mur = href(page, "/riverside-county/murrieta/")
    mur_fridge = href(page, MURRIETA_FRIDGE_PATH)
    mur_laundry = href(page, MURRIETA_LAUNDRY_PATH)
    tem = href(page, "/riverside-county/temecula/")
    rc_oven = href(page, "/riverside-county/oven-range-repair/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Murrieta · Southwest Riverside County, California</p>
      <h1>Oven and range repair in Murrieta, CA</h1>
      <p class="lede">An oven that stops heating right before a big meal or holiday dinner is stressful — and a gas smell or electrical fault needs the right first step. This page covers gas-leak and cooking safety first, how to check for a Southern California Edison outage or a half-tripped 240-volt breaker, simple control and self-clean checks before you book, and the {len(shops)} shops in our directory whose own sites list oven and range repair and name Murrieta — {len(based)} of them based right in the city — with the fees and hours each one publishes.</p>
      <p class="note">General information, not a diagnosis. Last checked: December 22, 2026.</p>
    </article>
    {sponsor_banner_html(page, "riverside-county")}{registration_html(page, rc_metro)}
    <article class="prose">
      <h2>1. Safety first</h2>
      <ul>
        <li><strong>Smell gas near a gas range or oven?</strong> SoCalGas says to immediately evacuate the area and call it from a safe location at 1-800-427-2200, and to call 911 promptly from a safe location if the leak may endanger life or property. Do not light a flame, do not switch appliances or lights on or off, and do not try to fix the leak yourself. {a("socalgas", "Source: SoCalGas, Natural Gas Leaks")}.</li>
        <li><strong>Never use a gas oven to heat your home.</strong> The CDC warns that using a gas oven to heat your home puts you and your family at risk for carbon monoxide poisoning. {a("cdc_co", "Source: CDC, Don’t Heat Your Home with a Gas Oven")}.</li>
        <li><strong>Cooking fire precautions, especially during holiday cooking.</strong> The NFPA reports that ranges or cooktops account for over half (51%) of home cooking fire incidents, with Thanksgiving, Christmas Day, and Christmas Eve as peak days. Stay in the kitchen while frying, grilling, boiling, or broiling; check baking or roasting food regularly with a timer; and keep oven mitts, towels, packaging, and wooden utensils away from the stovetop. {a("nfpa", "Source: NFPA, Safety with Cooking Equipment")}.</li>
      </ul>

      <h2>2. Is it the range or the power?</h2>
      <p>The City of Murrieta’s utility contact sheet (revised June 2026) lists Southern California Edison as the city’s electric utility. {a("mur_util", "Source: City of Murrieta utility contact sheet (PDF)")}. Before paying for a service call on an electric range or wall oven:</p>
      <ul>
        <li><strong>Check for partial 240-volt power.</strong> GE Appliances notes that electric ranges require 240/208 volts and that with partial voltage, the clock may still work while the burners or oven will not heat properly. Test a surface burner on high to see if it glows red, and check the range’s double-pole circuit breaker by flipping it fully OFF and back ON. {a("ge_power", "Source: GE Appliances, Electric Range — Check Power Supply")}.</li>
        <li><strong>Rule out a local outage:</strong> if other rooms or neighbors lost power too, check your address on {a("sce_out", "SCE’s outage status page")}, or call SCE at 1-800-611-1911.</li>
      </ul>

      <h2>3. Quick checks before you book a technician</h2>
      <ul>
        <li><strong>Burners heat, but the oven stays cold?</strong> GE Appliances recommends verifying that the oven controls are set properly for Bake or Broil, checking that any mechanical self-clean door latch is fully unlocked, and making sure temperature and function knobs are seated in the right position. {a("ge_noheat", "Source: GE Appliances, Oven Doesn’t Heat But Burners Do Heat")}.</li>
        <li><strong>Running a self-clean cycle before guests arrive?</strong> GE Appliances says to remove all pans, probes, aluminum foil, silicone mats, and oven racks (unless labeled “Self-Clean” or “Never-Scrub”) before starting self-clean, and notes that on double ovens you cannot self-clean both cavities at once or bake in one while self-cleaning the other. {a("ge_selfclean", "Source: GE Appliances, Tips for Self Clean")}.</li>
        <li><strong>Common failed parts on older ovens:</strong> on gas ovens, a weak bake igniter that glows without opening the gas valve is a frequent cause of no heat; on electric ovens, a burned-out bake element is common. See our guides to <a href="{e(href(page, DIY_BAKEIGNITER_PATH))}">replacing a gas oven bake igniter</a> and <a href="{e(href(page, DIY_BAKEELEMENT_PATH))}">troubleshooting an electric oven that won’t heat</a>. Leave gas-line, gas-valve, and high-voltage wiring repairs to a qualified technician.</li>
      </ul>

      <h2>4. Shops that list oven and range repair and name Murrieta ({len(shops)})</h2>
      <p>Every shop below is in our directory, names Murrieta on its own website, and lists oven, range, or stove repair. We re-checked each site on December 22, 2026; fees and hours are copied from those pages and can change (especially around holidays), so confirm when you call. Murrieta-based shops are listed first, followed by Temecula and nearby regional shops. Not ranked.</p>
      <div class="table-scroll">
      <table>
        <thead>
          <tr><th scope="col">Shop</th><th scope="col">Phone</th><th scope="col">What its site says</th><th scope="col">Published visit fee</th><th scope="col">Hours</th><th scope="col">Source</th></tr>
        </thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
      </div>
      <p class="note">Left off this list: Tim’s Fridge Repair (Menifee), which lists refrigerators and freezers, not ovens or ranges; and Appliance Solutions (Corona), whose directory listing does not name ovens or ranges.</p>
    </article>
    <section class="section">
      <div class="grid grid-2">{cards}</div>
    </section>
    <article class="prose">
      <h2>5. Before you book</h2>
      <ul>
        <li><strong>Confirm the visit fee for Murrieta.</strong> Three shops publish a dollar figure: NaSh Appliance Group lists a $79 diagnostic fee (waived with repair), Adessa Appliance Repair lists a $99 inspection fee (applied toward your repair), and Appliance Showroom lists a $129.00 service-call rate for Murrieta. MMO says its service call is waived with a completed repair without publishing the amount. Compare more on our <a href="{e(href(page, FEES_PATH))}">Riverside County service-call fees</a> page.</li>
        <li><strong>Share fuel type and model number up front.</strong> Tell the shop whether the unit is gas, electric, or dual-fuel, whether it is a freestanding range or built-in wall oven, and read the model tag (often on the oven frame behind the door or storage drawer). If you need a common part locally, Appliance Showroom in Hemet says its parts department stocks most common parts.</li>
        <li><strong>Ask about holiday or weekend scheduling.</strong> Adessa lists Sunday emergency-only service, SoCal Appliance Co advertises 24/7 availability including weekends and holidays, and MMO lists Mon–Sat 6 a.m.–10 p.m. Always confirm actual availability by phone.</li>
        <li><strong>Get a written estimate and check BHGS registration.</strong> The BHGS consumer guide says California service dealers must give you a written estimate, including the total price, before repairs. {a("bhgs", "Source: BHGS consumer guide")}. Ask for the shop’s BHGS registration number and <a href="{e(href(page, BHGS_GUIDE_PATH))}">look it up</a>.</li>
        <li><strong>Comparing quotes against a new range?</strong> See our <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair or replace?</a> guide, and check our tips for <a href="{e(href(page, LEADMILL_PATH))}">spotting a lead-generation site</a> before calling an unfamiliar number.</li>
      </ul>
      <p>More options: the full <a href="{e(mur)}">Murrieta directory page</a>, <a href="{e(mur_fridge)}">refrigerator repair in Murrieta</a>, <a href="{e(mur_laundry)}">washer and dryer repair in Murrieta</a>, the <a href="{e(tem)}">Temecula directory page</a>, <a href="{e(href(page, "/riverside-county/temecula/oven-range-repair/"))}">oven and range repair in Temecula</a>, and the county-wide <a href="{e(rc_oven)}">oven and range repair in Riverside County</a> list.</p>
      <p class="note">Run a Murrieta-area shop that repairs ovens and ranges and is not here? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> or email contact@indieappliancerepair.com.</p>
    </article>
    {aff_box(page, "parts-common")}
    <article class="prose">
      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("socalgas", "SoCalGas — Natural Gas Leaks")} (accessed {acc("socalgas")})</li>
          <li>{a("cdc_co", "CDC — Don’t Heat Your Home with a Gas Oven")} (accessed {acc("cdc_co")})</li>
          <li>{a("nfpa", "NFPA — Safety with Cooking Equipment")} (accessed {acc("nfpa")})</li>
          <li>{a("mur_util", "City of Murrieta — Utility and School District Contact Information (PDF, revised 06/2026)")} (accessed {acc("mur_util")})</li>
          <li>{a("sce_out", "SCE — Check Outage Status")} (accessed {acc("sce_out")})</li>
          <li>{a("ge_power", "GE Appliances — Electric Range: Check Power Supply")} (accessed {acc("ge_power")})</li>
          <li>{a("ge_noheat", "GE Appliances — Electric Range: Oven Doesn’t Heat But Burners Do Heat")} (accessed {acc("ge_noheat")})</li>
          <li>{a("ge_selfclean", "GE Appliances — Range &amp; Wall Oven: Tips for Self Clean")} (accessed {acc("ge_selfclean")})</li>
          <li>{a("bhgs", "BHGS — A Consumer Guide to Electronic and Appliance Repair")} (accessed {acc("bhgs")})</li>
          {"".join(f'<li><a href="{e(checked[l["slug"]][3])}" rel="noopener noreferrer">{e(l["name"])} — oven and range services, fees, and hours</a> (accessed {accessed})</li>' for l in shops)}
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"Oven or range not heating in Murrieta, CA? Gas-leak safety, SCE outage and 240V breaker checks, and {len(shops)} local shops with published fees and hours.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Oven and range repair shops that serve Murrieta, CA",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": absolute_url(listing_url(l))}
            for i, l in enumerate(shops)
        ],
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "What should I do if I smell gas near my gas oven or range?",
             "acceptedAnswer": {"@type": "Answer", "text": "SoCalGas says to immediately evacuate the area and call it from a safe location at 1-800-427-2200, and to call 911 promptly from a safe location if the leak may endanger life or property. Do not light a flame, switch lights or appliances on or off, or try to fix the leak yourself."}},
            {"@type": "Question", "name": "Why does my electric range clock work when the oven will not heat?",
             "acceptedAnswer": {"@type": "Answer", "text": "Electric ranges need 240/208 volts. GE Appliances notes that with partial voltage, the clock can still work while burners or heating elements do not heat properly. Check the double-pole circuit breaker by flipping it fully off and back on, and check SCE outage status if other power is out."}},
            {"@type": "Question", "name": "What does an oven or range service call cost in Murrieta?",
             "acceptedAnswer": {"@type": "Answer", "text": "Only what shops publish: on December 22, 2026, NaSh Appliance Group listed a $79 diagnostic fee (waived with repair), Adessa Appliance Repair listed a $99 inspection fee (applied toward the repair), and Appliance Showroom listed a $129.00 service-call rate for Murrieta. Other shops do not publish a fee amount; confirm when you call."}},
            {"@type": "Question", "name": "How can I verify a Murrieta oven repair shop before booking?",
             "acceptedAnswer": {"@type": "Answer", "text": "California appliance repair dealers must register with the Bureau of Household Goods and Services (BHGS) and give a written estimate before repairs. Ask for the shop’s BHGS registration number and check it on the California DCA license search."}},
        ],
    })
    crumbs = [("/", "Home"), ("/riverside-county/", "Riverside County"), ("/riverside-county/murrieta/", "Murrieta"), (MURRIETA_OVEN_PATH, "Oven and range repair")]
    write_page(page, layout(page, "Oven & Range Repair in Murrieta, CA: Local Shops & Fees",
                            desc, body, "riverside-county", crumbs, extra_head=schema + faq))


TEMECULA_OVEN_PATH = "/riverside-county/temecula/oven-range-repair/"


def page_temecula_oven_range() -> None:
    """Riverside County city + appliance page: oven and range repair in Temecula (shops re-checked on `accessed`)."""
    page = "riverside-county/temecula/oven-range-repair/index.html"
    accessed = "2026-12-26"
    src = {
        "socalgas": "https://www.socalgas.com/safety/safety-and-prevention/natural-gas-leak",
        "cdc_co": "https://www.cdc.gov/natural-disasters/psa-toolkit/dont-heat-your-home-with-a-gas-oven.html",
        "nfpa": "https://www.nfpa.org/en/education-and-research/home-fire-safety/cooking",
        "tem_util": "https://temeculaca.gov/754/Utilities",
        "sce_out": "https://www.sce.com/outages-safety/outage-center/check-outage-status",
        "ge_power": "https://products.geappliances.com/appliance/gea-support-search-content?contentId=17866",
        "ge_noheat": "https://products.geappliances.com/appliance/gea-support-search-content?contentId=16242",
        "ge_selfclean": "https://products.geappliances.com/appliance/gea-support-search-content?contentId=19655",
        "bhgs": "https://www.bhgs.dca.ca.gov/consumers/ear.html",
    }
    src_accessed = {"socalgas": "2026-12-22", "cdc_co": "2026-12-22", "nfpa": "2026-12-22", "sce_out": "2026-12-20", "ge_power": "2026-12-22", "ge_noheat": "2026-12-22", "ge_selfclean": "2026-12-22", "bhgs": "2026-12-03"}

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    def acc(key: str) -> str:
        return src_accessed.get(key, accessed)

    NP_FEE = "No fee published on the pages we opened."
    # Only shops re-checked on `accessed` on their own sites. Each value: what the site says about
    # ovens/ranges and Murrieta, the visit fee it publishes, hours, and the source URL we opened.
    checked = {
        "assured-appliance-repair": (
            "Family-owned Temecula Valley service run by Temecula natives who say they have serviced the valley for over 15 years; lists ovens among the household appliances it services and offers same-day service when it can.",
            "No fee published on the homepage we opened.",
            "Not published on the homepage we opened",
            "https://www.assuredappliancerepair.com/",
        ),
        "adessa-appliance-repair": (
            "Family-owned service based in French Valley covering Temecula, Murrieta, Menifee, and nearby cities within a 50-mile radius; lists Oven & Range Repair with same-day appointments in most cities.",
            "$99 inspection fee applied toward your repair; quotes a flat rate before work starts. 3-month warranty on every repair.",
            "Mon–Fri 8 a.m.–5:30 p.m.; Sat 9 a.m.–4 p.m.; Sun emergency only",
            "https://adessaappliance.com/",
        ),
        "socal-appliance-co": (
            "Based in Temecula and lists Temecula first in its service area; services oven ranges and stoves among residential and commercial appliances.",
            "No fee published on the homepage we opened.",
            "Advertises 24/7 availability, including weekends and holidays",
            "https://socalapplianceco.com/",
        ),
        "inland-valley-appliance-service": (
            "Murrieta local family business (License #A43064, owner Rob Trousas) that names Temecula among the cities it serves. Lists Oven & Range Repair for electrical faults, gas connection problems, and worn components, with a complete written estimate covering parts and labor.",
            NP_FEE,
            "Mon–Fri 8 a.m.–5 p.m.",
            "https://inlandvalleyappliance.com/",
        ),
        "dons-appliances": (
            "Murrieta office of a family-owned business; its Murrieta page lists ovens among the appliances it repairs and names Temecula in its service area.",
            NP_FEE,
            "Not published on the page we opened",
            "https://donsappliancessocal.com/murrieta/",
        ),
        "nash-appliance-group": (
            "Lists oven and stove repair among its services and names Temecula first among the cities it serves (with Murrieta, Menifee, Perris, Corona, Wildomar, and Lake Elsinore). No street address on the homepage.",
            "$79 diagnostic fee, waived with repair.",
            "Not published on the homepage we opened",
            "https://nashappliance.com/",
        ),
        "mmo-appliance-repair": (
            "Owner-operated mobile service based in Riverside since 2013; its service area runs south to Temecula. Lists Oven, Stove & Range repair for bake or broil elements out, burners not lighting, and temperature problems.",
            "Service-call rates vary slightly by distance — call or text your ZIP to confirm; amount not published.",
            "Not published on the homepage we opened",
            "https://mmoappliancerepair.com/",
        ),
        "jim-appliance-repair": (
            "Locally owned, family-operated appliance and HVAC company based in Corona; its city list includes Temecula, and its Appliance Repair page lists ovens, ranges, cooktops, and range hoods.",
            "No appliance-repair fee published on the page we opened.",
            "Not published on the page we opened",
            "https://jimappliances.com/appliance-repair/",
        ),
        "appliance-showroom-hemet": (
            "Hemet-based sales, parts, and repair shop whose service page lists ovens and ranges among the appliances its technicians service.",
            "$129.00 service-call rate for Temecula, Murrieta, Wildomar, and Lake Elsinore.",
            "Not confirmed for service scheduling — call the shop",
            "https://www.applianceshowroom.com/copy-of-sales",
        ),
    }
    rc_metro = next(m for m in live_metros() if m["slug"] == "riverside-county")
    by_slug = {l["slug"]: l for l in listings_for_metro("riverside-county")}
    shops = [by_slug[s] for s in checked if s in by_slug
             and "oven-range" in set(by_slug[s].get("appliances", []))]
    if not shops:
        return

    def base(l: dict) -> str:
        return (l.get("address") or {}).get("city") or "Not published"

    based = [l for l in shops if base(l) == "Temecula"]
    rows = []
    for l in shops:
        what, fee, hours, url = checked[l["slug"]]
        rows.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">Based in {e(base(l))}</span></th>'
            f'<td><a href="{e(tel_href(l["phone"]))}">{e(l["phoneDisplay"])}</a></td>'
            f'<td>{e(what)}</td><td>{e(fee)}</td><td>{e(hours)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(accessed)}</span></td></tr>'
        )
    cards = "".join(listing_card(page, l) for l in shops)
    tem = href(page, "/riverside-county/temecula/")
    tem_fridge = href(page, TEMECULA_FRIDGE_PATH)
    tem_laundry = href(page, TEMECULA_LAUNDRY_PATH)
    mur_oven = href(page, MURRIETA_OVEN_PATH)
    rc_oven = href(page, "/riverside-county/oven-range-repair/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Temecula · Southwest Riverside County, California</p>
      <h1>Oven and range repair in Temecula, CA</h1>
      <p class="lede">An oven that stops heating right before a big meal or holiday dinner is stressful — and a gas smell or electrical fault needs the right first step. This page covers gas-leak and cooking safety first, how to check for a Southern California Edison outage or a half-tripped 240-volt breaker, simple control and self-clean checks before you book, and the {len(shops)} shops in our directory whose own sites list oven and range repair and name Temecula — {len(based)} of them with a Temecula address — with the fees and hours each one publishes.</p>
      <p class="note">General information, not a diagnosis. Last checked: December 26, 2026.</p>
    </article>
    {sponsor_banner_html(page, "riverside-county")}{registration_html(page, rc_metro)}
    <article class="prose">
      <h2>1. Safety first</h2>
      <ul>
        <li><strong>Smell gas near a gas range or oven?</strong> SoCalGas says to immediately evacuate the area and call it from a safe location at 1-800-427-2200, and to call 911 promptly from a safe location if the leak may endanger life or property. Do not light a flame, do not switch appliances or lights on or off, and do not try to fix the leak yourself. {a("socalgas", "Source: SoCalGas, Natural Gas Leaks")}.</li>
        <li><strong>Never use a gas oven to heat your home.</strong> The CDC warns that using a gas oven to heat your home puts you and your family at risk for carbon monoxide poisoning. {a("cdc_co", "Source: CDC, Don’t Heat Your Home with a Gas Oven")}.</li>
        <li><strong>Cooking fire precautions, especially during holiday cooking.</strong> The NFPA reports that ranges or cooktops account for over half (51%) of home cooking fire incidents, with Thanksgiving, Christmas Day, and Christmas Eve as peak days. Stay in the kitchen while frying, grilling, boiling, or broiling; check baking or roasting food regularly with a timer; and keep oven mitts, towels, packaging, and wooden utensils away from the stovetop. {a("nfpa", "Source: NFPA, Safety with Cooking Equipment")}.</li>
      </ul>

      <h2>2. Is it the range or the power?</h2>
      <p>The City of Temecula’s Utilities page lists Southern California Edison (800-684-8123) for electric service and Southern California Gas Company (800-427-2200) for gas. {a("tem_util", "Source: City of Temecula, Utilities")}. Before paying for a service call on an electric range or wall oven:</p>
      <ul>
        <li><strong>Check for partial 240-volt power.</strong> GE Appliances notes that electric ranges require 240/208 volts and that with partial voltage, the clock may still work while the burners or oven will not heat properly. Test a surface burner on high to see if it glows red, and check the range’s double-pole circuit breaker by flipping it fully OFF and back ON. {a("ge_power", "Source: GE Appliances, Electric Range — Check Power Supply")}.</li>
        <li><strong>Rule out a local outage:</strong> if other rooms or neighbors lost power too, check your address on {a("sce_out", "SCE’s outage status page")}, or call SCE at 1-800-611-1911.</li>
      </ul>

      <h2>3. Quick checks before you book a technician</h2>
      <ul>
        <li><strong>Burners heat, but the oven stays cold?</strong> GE Appliances recommends verifying that the oven controls are set properly for Bake or Broil, checking that any mechanical self-clean door latch is fully unlocked, and making sure temperature and function knobs are seated in the right position. {a("ge_noheat", "Source: GE Appliances, Oven Doesn’t Heat But Burners Do Heat")}.</li>
        <li><strong>Running a self-clean cycle before guests arrive?</strong> GE Appliances says to remove all pans, probes, aluminum foil, silicone mats, and oven racks (unless labeled “Self-Clean” or “Never-Scrub”) before starting self-clean, and notes that on double ovens you cannot self-clean both cavities at once or bake in one while self-cleaning the other. {a("ge_selfclean", "Source: GE Appliances, Tips for Self Clean")}.</li>
        <li><strong>Common failed parts on older ovens:</strong> on gas ovens, a weak bake igniter that glows without opening the gas valve is a frequent cause of no heat; on electric ovens, a burned-out bake element is common. See our guides to <a href="{e(href(page, DIY_BAKEIGNITER_PATH))}">replacing a gas oven bake igniter</a> and <a href="{e(href(page, DIY_BAKEELEMENT_PATH))}">troubleshooting an electric oven that won’t heat</a>. Leave gas-line, gas-valve, and high-voltage wiring repairs to a qualified technician.</li>
      </ul>

      <h2>4. Shops that list oven and range repair and name Temecula ({len(shops)})</h2>
      <p>Every shop below is in our directory, names Temecula on its own website, and lists oven, range, or stove repair. We re-checked each site on December 26, 2026; fees and hours are copied from those pages and can change (especially around holidays), so confirm when you call. Temecula-based shops are listed first (Adessa is in French Valley, just outside city limits), followed by Murrieta and other regional shops. Not ranked.</p>
      <div class="table-scroll">
      <table>
        <thead>
          <tr><th scope="col">Shop</th><th scope="col">Phone</th><th scope="col">What its site says</th><th scope="col">Published visit fee</th><th scope="col">Hours</th><th scope="col">Source</th></tr>
        </thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
      </div>
      <p class="note">Left off this list: Action Appliance (Temecula), whose directory listing covers refrigerators, washers, and dryers but not ovens or ranges; and Tim’s Fridge Repair (Menifee), which lists refrigerators and freezers only.</p>
    </article>
    <section class="section">
      <div class="grid grid-2">{cards}</div>
    </section>
    <article class="prose">
      <h2>5. Before you book</h2>
      <ul>
        <li><strong>Confirm the visit fee for Temecula.</strong> Three shops publish a dollar figure: NaSh Appliance Group lists a $79 diagnostic fee (waived with repair), Adessa Appliance Repair lists a $99 inspection fee (applied toward your repair), and Appliance Showroom lists a $129.00 service-call rate for Temecula. MMO says its service-call rate varies by distance and asks you to call or text your ZIP code. Compare more on our <a href="{e(href(page, FEES_PATH))}">Riverside County service-call fees</a> page.</li>
        <li><strong>Share fuel type and model number up front.</strong> Tell the shop whether the unit is gas, electric, or dual-fuel, whether it is a freestanding range or built-in wall oven, and read the model tag (often on the oven frame behind the door or storage drawer). Appliance Showroom asks for the appliance type, brand, model number, and approximate age when you book.</li>
        <li><strong>Ask about holiday or weekend scheduling.</strong> Adessa lists Sunday emergency-only service and same-day appointments in most cities, SoCal Appliance Co advertises 24/7 availability including weekends and holidays, and Assured says it offers same-day service when it can. Always confirm actual availability by phone.</li>
        <li><strong>Get a written estimate and check BHGS registration.</strong> The BHGS consumer guide says California service dealers must give you a written estimate, including the total price, before repairs. {a("bhgs", "Source: BHGS consumer guide")}. Ask for the shop’s BHGS registration number and <a href="{e(href(page, BHGS_GUIDE_PATH))}">look it up</a>.</li>
        <li><strong>Comparing quotes against a new range?</strong> See our <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair or replace?</a> guide, and check our tips for <a href="{e(href(page, LEADMILL_PATH))}">spotting a lead-generation site</a> before calling an unfamiliar number.</li>
      </ul>
      <p>More options: the full <a href="{e(tem)}">Temecula directory page</a>, <a href="{e(tem_fridge)}">refrigerator repair in Temecula</a>, <a href="{e(tem_laundry)}">washer and dryer repair in Temecula</a>, <a href="{e(mur_oven)}">oven and range repair in Murrieta</a>, and the county-wide <a href="{e(rc_oven)}">oven and range repair in Riverside County</a> list.</p>
      <p class="note">Run a Temecula-area shop that repairs ovens and ranges and is not here? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> or email contact@indieappliancerepair.com.</p>
    </article>
    {aff_box(page, "parts-common")}
    <article class="prose">
      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("socalgas", "SoCalGas — Natural Gas Leaks")} (accessed {acc("socalgas")})</li>
          <li>{a("cdc_co", "CDC — Don’t Heat Your Home with a Gas Oven")} (accessed {acc("cdc_co")})</li>
          <li>{a("nfpa", "NFPA — Safety with Cooking Equipment")} (accessed {acc("nfpa")})</li>
          <li>{a("tem_util", "City of Temecula — Utilities")} (accessed {acc("tem_util")})</li>
          <li>{a("sce_out", "SCE — Check Outage Status")} (accessed {acc("sce_out")})</li>
          <li>{a("ge_power", "GE Appliances — Electric Range: Check Power Supply")} (accessed {acc("ge_power")})</li>
          <li>{a("ge_noheat", "GE Appliances — Electric Range: Oven Doesn’t Heat But Burners Do Heat")} (accessed {acc("ge_noheat")})</li>
          <li>{a("ge_selfclean", "GE Appliances — Range &amp; Wall Oven: Tips for Self Clean")} (accessed {acc("ge_selfclean")})</li>
          <li>{a("bhgs", "BHGS — A Consumer Guide to Electronic and Appliance Repair")} (accessed {acc("bhgs")})</li>
          {"".join(f'<li><a href="{e(checked[l["slug"]][3])}" rel="noopener noreferrer">{e(l["name"])} — oven and range services, fees, and hours</a> (accessed {accessed})</li>' for l in shops)}
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"Oven or range not heating in Temecula, CA? Gas-leak safety, SCE outage and 240V breaker checks, and {len(shops)} local shops with published fees and hours.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Oven and range repair shops that serve Temecula, CA",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": absolute_url(listing_url(l))}
            for i, l in enumerate(shops)
        ],
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "What should I do if I smell gas near my gas oven or range?",
             "acceptedAnswer": {"@type": "Answer", "text": "SoCalGas says to immediately evacuate the area and call it from a safe location at 1-800-427-2200, and to call 911 promptly from a safe location if the leak may endanger life or property. Do not light a flame, switch lights or appliances on or off, or try to fix the leak yourself."}},
            {"@type": "Question", "name": "Why does my electric range clock work when the oven will not heat?",
             "acceptedAnswer": {"@type": "Answer", "text": "Electric ranges need 240/208 volts. GE Appliances notes that with partial voltage, the clock can still work while burners or heating elements do not heat properly. Check the double-pole circuit breaker by flipping it fully off and back on, and check SCE outage status if other power is out."}},
            {"@type": "Question", "name": "What does an oven or range service call cost in Temecula?",
             "acceptedAnswer": {"@type": "Answer", "text": "Only what shops publish: on December 26, 2026, NaSh Appliance Group listed a $79 diagnostic fee (waived with repair), Adessa Appliance Repair listed a $99 inspection fee (applied toward the repair), and Appliance Showroom listed a $129.00 service-call rate for Temecula. Other shops do not publish a fee amount; confirm when you call."}},
            {"@type": "Question", "name": "How can I verify a Temecula oven repair shop before booking?",
             "acceptedAnswer": {"@type": "Answer", "text": "California appliance repair dealers must register with the Bureau of Household Goods and Services (BHGS) and give a written estimate before repairs. Ask for the shop’s BHGS registration number and check it on the California DCA license search."}},
        ],
    })
    crumbs = [("/", "Home"), ("/riverside-county/", "Riverside County"), ("/riverside-county/temecula/", "Temecula"), (TEMECULA_OVEN_PATH, "Oven and range repair")]
    write_page(page, layout(page, "Oven & Range Repair in Temecula, CA: Local Shops & Fees",
                            desc, body, "riverside-county", crumbs, extra_head=schema + faq))



SCOTTSDALE_LAUNDRY_PATH = "/phoenix/scottsdale/washer-dryer-repair/"


def page_scottsdale_laundry() -> None:
    """Phoenix city + appliance page: washer and dryer repair in Scottsdale, AZ (shops re-checked on `accessed`)."""
    page = "phoenix/scottsdale/washer-dryer-repair/index.html"
    accessed = "2026-12-19"
    src = {
        "swgas": "https://www.swgas.com/en/safety",
        "cpsc": "https://www.cpsc.gov/s3fs-public/pdfs/5022.pdf",
        "usfa": "https://apps.usfa.fema.gov/publications/display?id=1178&page=1",
        "wp_hose": "https://www.manualslib.com/manual/4252351/Whirlpool-Cabrio-Wtw8040dw.html?page=13",
        "elec_map": "https://ww2.scottsdaleaz.gov/Assets/ScottsdaleAZ/General+Plan/maps/ElectricalReferenceMap.pdf",
        "aps_contact": "https://www.aps.com/en/Utility/Contact-Us",
        "srp_out": "https://www.srpnet.com/customer-service/safety/outages-storm",
        "sc_ccr": "https://www.scottsdaleaz.gov/docs/default-source/scottsdaleaz/water/water-quality/annual-reports/2025-water-quality-report.pdf",
        "sc_reb": "https://www.scottsdaleaz.gov/water/water-conservation/rebates",
    }
    src_accessed = {"cpsc": "2026-12-16", "usfa": "2026-12-14", "wp_hose": "2026-12-14"}
    phx_metro = next(m for m in live_metros() if m["slug"] == "phoenix")
    roc_search = phx_metro.get("licenseSearchUrl") or "https://azroc.my.site.com/AZRoc/s/contractor-search"

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    def acc(key: str) -> str:
        return src_accessed.get(key, accessed)

    NP_FEE = "No fee published on the pages we opened."
    NP_HRS = "Not published on the pages we opened"
    # Only shops re-checked on `accessed` on their own sites. Each value: what the site says about
    # washers/dryers and Scottsdale, the visit fee it publishes, hours, and the source URL we opened.
    checked = {
        "high-desert-appliance-repair": (
            "Locally owned and operated at 16427 N Scottsdale Rd, Scottsdale 85254; lists washers and dryers among the appliances it services and serves Scottsdale, North Phoenix, Cave Creek, Carefree, Paradise Valley, and Fountain Hills.",
            "$89.00 diagnosis fee, waived when you choose to repair with them; discounts listed for military, first responders, educators, and seniors (mention them before you pay).",
            "Office hours Mon–Fri 8 a.m.–6 p.m.; Sat 8 a.m.–2 p.m.",
            "https://highdesertappliancerepair.com/pricing-discounts/",
        ),
        "hillside-appliance-services": (
            "Based at 10975 E Mary Katherine Dr, Scottsdale 85259; family-owned business that says it specializes in home refrigeration, kitchen, and laundry appliances. Lists washers and dryers.",
            NP_FEE,
            "Mon–Fri 8 a.m.–6 p.m.; Sat 9 a.m.–2 p.m.; Sun closed",
            "https://hillsideappliancerepair.com/",
        ),
        "scottsdale-refrigeration": (
            "Scottsdale-based company; its homepage lists laundry appliance repair for washers and dryers, including gas and electric dryers.",
            "No fee quoted here for laundry repair; confirm by phone.",
            "Mon–Sun 8 a.m.–8 p.m.",
            "https://scottsdalerefrigeration.com/",
        ),
        "anderson-appliance": (
            "Scottsdale residential appliance company; says its technicians work on everything from refrigerators, ovens, microwaves, and dishwashers to washers and dryers.",
            NP_FEE,
            NP_HRS,
            "https://andersonappliancellc.com/",
        ),
        "all-city-appliance-repair": (
            "Has a Scottsdale page that says it repairs most models and brands of appliances in the Scottsdale, Tempe, Chandler, Gilbert, Mesa, and Phoenix area and that most service calls receive same-day service. The page does not name washers or dryers; our directory listing records washer and dryer repair for this shop.",
            "Says its service call is always free with the repair (amount not published).",
            NP_HRS,
            "https://www.allcityappliancerepairservice.com/appliance-repair/scottsdale.html",
        ),
        "valley-services": (
            "Mesa-based family business; has a Scottsdale page titled “Fridge, Washer, Dryer and Oven Repair in Scottsdale.”",
            "Says the diagnostic fee is waived if you go ahead with the repair (amount not published on the pages used here).",
            "Appliance repair 7 days a week, 6 a.m.–9 p.m.",
            "https://www.azvalleyservices.com/appliance-repair-scottsdale-az/",
        ),
        "tiger-appliance-repair": (
            "Family owned and operated; has a Scottsdale page and a Scottsdale office at 3430 N Scottsdale Rd Ste 104-13. Its Scottsdale page lists washer repair and dryer repair.",
            "Service charge starting at $139.95 depending on the brand and type of appliance; non-refundable and applied toward the repair if you go ahead. Written estimate for parts and labor.",
            "Mon–Fri 8 a.m.–5 p.m.",
            "https://tigermechanical.net/scottsdale-az/",
        ),
        "frost-appliance": (
            "Family-owned and in the Phoenix area since 1981; lists washers, dryers, and dryer vents among its services. Names Scottsdale among the areas it serves.",
            NP_FEE,
            "Mon–Fri 9 a.m.–5 p.m.",
            "https://www.frostappliancerepair.com/",
        ),
        "appliance-works": (
            "Arizona family-owned company; lists Washer Repair and Dryer Repair and has a Scottsdale appliance repair page.",
            NP_FEE,
            NP_HRS,
            "https://applianceworksaz.com/",
        ),
        "lux-appliance-care": (
            "Phoenix-based, family-owned company; lists washer repair and dryer repair and names Scottsdale among its service areas.",
            "Charges a service call fee (amount not published) that is applied to the repair cost if you proceed.",
            "Mon–Fri 8 a.m.–6 p.m.; Sat–Sun 9 a.m.–6 p.m.",
            "https://luxappliancecare.com/",
        ),
        "robbys-appliance-repair": (
            "Owner-operated Phoenix business; lists washer repair and dryer repair (electric and gas) and names Scottsdale among the cities it serves.",
            "$75 service fee, waived if repairs are done.",
            "Mon–Fri 8 a.m.–5 p.m.; Sat–Sun 9 a.m.–2 p.m.",
            "https://www.robbysappliancerepair.com/",
        ),
        "arizona-freeze": (
            "Owner-technician shop (you talk to the technician who does the repair); lists washer repair, dryer repair, and dryer vent cleaning, and says it repairs top-load, front-load, and commercial washers. Names Scottsdale among the cities it serves.",
            "$100 service call, waived if you proceed with repairs.",
            NP_HRS,
            "https://azfreeze.com/",
        ),
        "kaelric-appliance-solutions": (
            "Phoenix-area company that lists washers and dryers and names Scottsdale among its service areas. Note: its list of work it does not take on includes washer transmissions or bearings, so ask whether your problem is one it handles.",
            "Service call fee waived with repair (amount given before your visit is confirmed); if you decline the repair, the service call fee applies.",
            "Mon–Fri 8 a.m.–6 p.m. Arizona time",
            "https://www.kappliancesolutions.com/",
        ),
        "appliance-care-and-repair": (
            "Family-owned and operated; lists washer repair and dryer repair and says it dispatches to Phoenix and Scottsdale.",
            "$125 dispatch (service) fee, applied toward the total cost of service if you move forward.",
            "Mon–Fri 7 a.m.–6 p.m.; Sat 8 a.m.–2 p.m.",
            "https://www.appliancecareandrepair.com/appliance-repair/location/phoenix-storefront",
        ),
        "a-and-d-appliance-repair": (
            "Family-owned and operated, with 30+ years of experience; lists washers and dryers and names Scottsdale in its East Valley service area.",
            NP_FEE,
            NP_HRS,
            "https://ad-appliance.com/",
        ),
        "beyer-appliance-service": (
            "Tempe-based since 1992; lists washers and dryers and names Scottsdale among the areas it serves. Also runs a parts counter.",
            NP_FEE,
            "Mon, Tue, Thu, Fri 8 a.m.–5 p.m.; Wed 9 a.m.–5 p.m.; Sat–Sun closed",
            "https://beyerapplianceservice.com/",
        ),
        "e-and-j-appliance": (
            "Tempe-based, family-owned East Valley company serving homeowners since 1982; lists washer and dryer repair and names Scottsdale among its service areas.",
            "Says its service call and diagnosis fee is waived with repair (amount not published).",
            "Mon–Thu 7:30 a.m.–5 p.m.; Fri 7:30 a.m.–4 p.m.; Sat–Sun closed",
            "https://www.ejappliance.com/",
        ),
        "true-home-maintenance": (
            "Mesa-based HVAC and appliance company, family owned since 2012; lists washers and dryers and names Scottsdale among its service areas.",
            NP_FEE,
            NP_HRS,
            "https://truehomeac.com/appliances/",
        ),
        "united-appliances-and-air": (
            "Phoenix appliance repair and HVAC/refrigeration contractor (ROC #348336); lists washing machines and dryers and names Scottsdale among its service areas.",
            NP_FEE,
            NP_HRS,
            "https://unitedapplianceandair.com/",
        ),
        "az-major-appliance": (
            "Gilbert-based, family-owned company; calls itself washer, dryer, refrigerator, and range repair specialists and names Scottsdale among its service areas.",
            "$100 service call, applied toward the cost of necessary repairs and parts.",
            "Primarily Mon–Fri 9 a.m.–4 p.m., by appointment",
            "https://azmajor.com/",
        ),
        "hometech-appliance-repair": (
            "Small, owner-operated Chandler company; lists washers and dryers and names Scottsdale among its service areas.",
            NP_FEE,
            "Mon–Sat 8 a.m.–8 p.m.; Sun emergencies only",
            "https://hometechappliancerepair.com/about/",
        ),
        "jazz-appliance-repair": (
            "Family-run Chandler business; lists washer and dryer repair and names Scottsdale in its service area.",
            "Says a service charge applies for travel and diagnosis and is waived if you go ahead with the complete repair (amount not published); offers free advice over the phone.",
            NP_HRS,
            "https://jazzappliancerepair.com/",
        ),
        "valley-wide-appliance-repair": (
            "Valley company for over 30 years; lists washer repair, dryer repair, front-loading washers, and stackable washers and dryers, and names Scottsdale and South Scottsdale in its service area.",
            "$95 service call; free if you choose the company to do the repair. Written quote in person before work starts.",
            "Mon–Fri 8 a.m.–4 p.m.; Sat–Sun closed",
            "https://www.valleywideappliancerepair.com/",
        ),
        "elite-appliance-repair": (
            "Family-owned company; lists washers and dryers and names Scottsdale among the areas it serves.",
            NP_FEE,
            "Mon–Fri 8 a.m.–5 p.m.; Sat–Sun closed",
            "https://www.eliteappliancesrepair.com/",
        ),
        "menmax-appliance-repair": (
            "Peoria-based; lists washer repair and electric and gas dryers and names Scottsdale among its service areas.",
            NP_FEE,
            "Office Mon–Fri 7 a.m.–7 p.m., Sat–Sun 8 a.m.–6 p.m.; appointments daily 8 a.m.–6 p.m.",
            "https://menmaxrepair.com/",
        ),
    }
    by_slug = {l["slug"]: l for l in listings_for_metro("phoenix")}
    shops = [by_slug[s] for s in checked if s in by_slug
             and {"washer", "dryer"} <= set(by_slug[s].get("appliances", []))
             and s != "a-quality-refrigeration"]
    shops.sort(key=lambda l: 0 if ((l.get("address") or {}).get("city") == "Scottsdale") else 1)
    if not shops:
        return

    def base(l: dict) -> str:
        return (l.get("address") or {}).get("city") or "Not published"

    based = [l for l in shops if base(l) == "Scottsdale"]
    rows = []
    for l in shops:
        what, fee, hours, url = checked[l["slug"]]
        rows.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">Based in {e(base(l))}</span></th>'
            f'<td><a href="{e(tel_href(l["phone"]))}">{e(l["phoneDisplay"])}</a></td>'
            f'<td>{e(what)}</td><td>{e(fee)}</td><td>{e(hours)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(accessed)}</span></td></tr>'
        )
    cards = "".join(listing_card(page, l) for l in shops)
    scottsdale = href(page, "/phoenix/scottsdale/")
    scot_fridge = href(page, SCOTTSDALE_FRIDGE_PATH)
    phx_washer = href(page, "/phoenix/washer-repair/")
    phx_dryer = href(page, "/phoenix/dryer-repair/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Scottsdale · Phoenix metro, Arizona</p>
      <h1>Washer and dryer repair in Scottsdale, AZ</h1>
      <p class="lede">A washer that won’t drain or a dryer that needs two cycles is worth fixing soon — and a clogged dryer vent is a fire risk, not just an annoyance. This page covers the safety steps first, how to tell whether it is the machine or the power (Scottsdale is split between two electric companies), the dryer-vent and washer-hose checks federal safety agencies and Whirlpool recommend, Scottsdale’s hard water and rebates, and the {len(shops)} shops in our directory whose listings include washer and dryer repair and that name Scottsdale — {len(based)} of them based in Scottsdale — with the fees and hours each one publishes.</p>
      <p class="note">General information, not a diagnosis. Last checked: December 19, 2026.</p>
    </article>
    {sponsor_banner_html(page, "phoenix")}{registration_html(page, phx_metro)}
    <article class="prose">
      <h2>1. Safety first</h2>
      <ul>
        <li><strong>Smell rotten eggs near a gas dryer?</strong> Southwest Gas adds an odor like sulfur or rotten eggs to natural gas. If you smell it, leave the area, then from a safe place call 911 and Southwest Gas at 877-860-6020. Do not smoke or use matches or lighters. {a("swgas", "Source: Southwest Gas, Safety")}.</li>
        <li><strong>Burning smell, smoke, or a dryer that is hot to the touch?</strong> Stop the cycle and unplug the dryer (or switch off its breaker). Do not leave just-dried clothes piled up if they were soiled with oils or solvents — the CPSC warns they can ignite after drying. {a("cpsc", "Source: CPSC, Overheated Clothes Dryers Can Cause Fires")}.</li>
        <li><strong>Water on the floor?</strong> Turn off the two faucets behind the washer and unplug it before you mop or move it.</li>
      </ul>

      <h2>2. Is it the machine or the power?</h2>
      <p>Scottsdale has no city electric company; two utilities split the city. The City of Scottsdale’s General Plan electrical map shades the areas served by SRP and the areas served by APS, and the dividing line does not follow a single street. {a("elec_map", "Source: City of Scottsdale, Electrical Reference Map (PDF)")}. Your electric bill, or the address lookup on either utility’s site, tells you which one is yours. Before you pay for a service call on a dead washer or electric dryer:</p>
      <ul>
        <li><strong>Check the breaker first.</strong> Electric dryers run on a double-pole 240-volt breaker; if half of that breaker trips, the drum can still tumble without any heat. Flip it fully off and back on once.</li>
        <li><strong>SRP:</strong> call (602) 236-8888, available 24 hours a day, 7 days a week; SRP’s outage map shows areas without power, customers affected, and estimated restoration times. {a("srp_out", "Source: SRP, power outages and storm safety")}.</li>
        <li><strong>APS:</strong> its Contact Us page lists an outage hotline of 602-371-3680 or 855-688-2437. {a("aps_contact", "Source: APS, Contact Us")}. If you see a downed power line, stay away and call 911.</li>
      </ul>

      <h2>3. Dryer taking forever? Check the vent before you pay for a part</h2>
      <p>The U.S. Consumer Product Safety Commission says lint that builds up in the dryer or exhaust duct can block airflow, cause excessive heat, and start a fire in some dryers, and that clothes still damp after a normal cycle, or drying that takes longer than normal, may be a sign the lint screen or exhaust duct is blocked. {a("cpsc", "Source: CPSC Publication 5022 (PDF)")}. The U.S. Fire Administration says you are at higher risk of a dryer fire if you don’t clean your lint filter and dryer vents. {a("usfa", "Source: USFA, Clothes Dryer Fire Safety")}. The CPSC’s checklist:</p>
      <ol>
        <li>Clean the lint screen before or after every load.</li>
        <li>With the dryer running, go outside and check that exhaust air is coming out of the wall or roof vent. If it is not, the vent or duct may be blocked.</li>
        <li>Clean behind the dryer, where lint builds up, and keep the area clear of clutter.</li>
        <li>Replace plastic or foil accordion-style duct with rigid or corrugated semi-rigid metal duct, which most manufacturers specify.</li>
        <li>Have a qualified service person clean the inside of the dryer cabinet from time to time.</li>
      </ol>
      <p>If the vent is clear and the dryer still runs cold, common causes are a thermal fuse, heating element, or (on gas models) an igniter. Our step-by-step guides cover <a href="{e(href(page, DIY_DRYER_PATH))}">a dryer that runs but won’t heat</a> and <a href="{e(href(page, DIY_DRYERDRUM_PATH))}">a dryer drum that won’t turn</a>. Gas valve and gas line work is a job for a technician.</p>

      <h2>4. Washer leaking or not draining? Start with the hoses and the drain</h2>
      <ul>
        <li><strong>Inlet hoses have a shelf life.</strong> Whirlpool’s use-and-care guide says to replace washer inlet hoses after 5 years of use to reduce the risk of hose failure, and sooner if you see bulges, kinks, cuts, wear, or leaks. It suggests writing the replacement date on the hose label. {a("wp_hose", "Source: Whirlpool WTW8040DW Use &amp; Care Guide, p. 13 (via ManualsLib)")}.</li>
        <li><strong>Leaving for a trip?</strong> The same guide says to turn off the water supply to the washer and unplug it while you are away, to avoid flooding from a pressure surge.</li>
        <li><strong>Odor or residue in an HE washer?</strong> Whirlpool says to use HE detergent and never more than the recommended amount, leave the lid open between loads, and run its cleaning cycle at least once a month or every 30 loads.</li>
        <li><strong>Water left in the drum?</strong> A clogged pump filter or kinked drain hose is common and often fixable at home; see our guide to <a href="{e(href(page, DIY_WASHER_PATH))}">a washer that won’t drain</a>.</li>
        <li><strong>Hard water:</strong> Scottsdale Water’s 2025 Water Quality Report lists approximate hardness of 13–15 grains per gallon south of Indian School Road, and 13–17 grains per gallon from Indian School Road north (about 215–290 mg/L). {a("sc_ccr", "Source: Scottsdale Water 2025 Water Quality Report (PDF)")}. If your home is not on Scottsdale Water, check your own provider’s report.</li>
      </ul>

      <h2>5. Thinking about replacing? Check rebates first</h2>
      <p>If a repair quote on an older machine is close to the price of a new one, our <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair or replace?</a> guide walks through the decision. The Scottsdale Water residential rebates page lists rebates such as smart irrigation controllers, toilets, and pool removal, but it does not list a clothes-washer rebate. {a("sc_reb", "Source: Scottsdale Water, Rebates")} (checked December 19, 2026). If you get water from another provider, check that provider’s own rebate page.</p>

      <h2>6. Shops that list washer and dryer repair and name Scottsdale ({len(shops)})</h2>
      <p>Every shop below is in our directory, names Scottsdale, and has washer and dryer repair in its directory listing. We re-checked the shops’ own sites on December 19, 2026; fees and hours are copied from those pages and can change, so confirm when you call. Scottsdale-based shops are listed first, followed by shops based elsewhere in the Valley. Not ranked. A-Quality Refrigeration is left off because it serves only South Scottsdale.</p>
      <div class="table-scroll">
      <table>
        <thead>
          <tr><th scope="col">Shop</th><th scope="col">Phone</th><th scope="col">What its site says</th><th scope="col">Published visit fee</th><th scope="col">Hours</th><th scope="col">Source</th></tr>
        </thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
      </div>
    </article>
    <section class="section">
      <div class="grid grid-2">{cards}</div>
    </section>
    <article class="prose">
      <h2>7. Before you book</h2>
      <ul>
        <li><strong>Ask what the visit costs for your Scottsdale address.</strong> Seven shops above publish a number: High Desert Appliance Repair lists an $89 diagnosis fee (waived with repair), Robby’s Appliance Repair a $75 service fee (waived with repair), Arizona Freeze a $100 service call (waived with repair), Valley Wide Appliance Repair a $95 service call (free with repair), Appliance Care &amp; Repair a $125 dispatch fee (applied toward the repair), AZ Major Appliance Repair a $100 service call (applied toward the repair), and Tiger Appliance Repair a service charge starting at $139.95 (applied toward the repair). Lux, E&amp;J, Jazz, Kaelric, and All City mention a fee or waiver without giving an amount. Compare more on our <a href="{e(href(page, PHX_FEES_PATH))}">Phoenix-area service-call fees</a> page.</li>
        <li><strong>Gas or electric?</strong> Tell the shop which kind of dryer you have, and whether it is a stacked or laundry-center unit, when you call.</li>
        <li><strong>Check a license claim.</strong> Some shops publish an Arizona Registrar of Contractors (ROC) number, often because they also do HVAC work. We record it as the shop’s claim; you can confirm it in the <a href="{e(roc_search)}" rel="noopener noreferrer">ROC contractor search</a>. Our <a href="{e(href(page, "/guides/check-arizona-roc-license/"))}">Arizona ROC guide</a> walks through it.</li>
        <li><strong>Still under warranty?</strong> Call the manufacturer or the store you bought it from first.</li>
        <li><strong>Searching “washer repair Scottsdale”?</strong> Not every result is a local shop. Our checklist for <a href="{e(href(page, LEADMILL_PATH))}">spotting a lead-generation site</a> shows what to look for before you call.</li>
      </ul>
      <p>More options: the full <a href="{e(scottsdale)}">Scottsdale directory page</a>, <a href="{e(scot_fridge)}">refrigerator repair in Scottsdale</a>, <a href="{e(href(page, MESA_LAUNDRY_PATH))}">washer and dryer repair in Mesa</a>, and metro-wide lists for <a href="{e(phx_washer)}">washer repair</a> and <a href="{e(phx_dryer)}">dryer repair</a> in the Phoenix area.</p>
      <p class="note">Run a Scottsdale-area shop that repairs washers and dryers and is not here? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> or email contact@indieappliancerepair.com.</p>
    </article>
    {aff_box(page, "parts-common")}
    <article class="prose">
      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("swgas", "Southwest Gas — Safety")} (accessed {accessed})</li>
          <li>{a("cpsc", "U.S. CPSC — Overheated Clothes Dryers Can Cause Fires (Publication 5022, PDF)")} (accessed {acc("cpsc")})</li>
          <li>{a("usfa", "U.S. Fire Administration — Clothes Dryer Fire Safety")} (accessed {acc("usfa")})</li>
          <li>{a("wp_hose", "Whirlpool WTW8040DW Use &amp; Care Guide, Washer Maintenance (ManualsLib copy)")} (accessed {acc("wp_hose")})</li>
          <li>{a("elec_map", "City of Scottsdale — General Plan, Electrical Reference Map (PDF)")}, {a("srp_out", "SRP — Power outages and storm safety")}, and {a("aps_contact", "APS — Contact Us")} (accessed {accessed})</li>
          <li>{a("sc_ccr", "Scottsdale Water — 2025 Water Quality Report (PDF)")} (accessed {accessed})</li>
          <li>{a("sc_reb", "Scottsdale Water — Rebates")} (accessed {accessed})</li>
          {"".join(f'<li><a href="{e(checked[l["slug"]][3])}" rel="noopener noreferrer">{e(l["name"])} — washer and dryer services, fees, and hours</a> (accessed {accessed})</li>' for l in shops)}
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"Washer or dryer broken in Scottsdale, AZ? Gas and dryer-vent safety, SRP/APS outage check, hard water, and {len(shops)} local shops with published fees and hours.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Washer and dryer repair shops that serve Scottsdale, AZ",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": absolute_url(listing_url(l))}
            for i, l in enumerate(shops)
        ],
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "What should I do if I smell gas near my gas dryer in Scottsdale?",
             "acceptedAnswer": {"@type": "Answer", "text": "Southwest Gas says natural gas has an odor like rotten eggs. If you smell it, leave the area, then from a safe place call 911 and Southwest Gas at 877-860-6020. Do not smoke or use matches or lighters."}},
            {"@type": "Question", "name": "Is Scottsdale on SRP or APS power?",
             "acceptedAnswer": {"@type": "Answer", "text": "Both. The City of Scottsdale's General Plan electrical map shows areas served by SRP and areas served by APS, and the line does not follow one street. Check your electric bill. SRP's outage line is (602) 236-8888; APS lists an outage hotline of 602-371-3680 or 855-688-2437."}},
            {"@type": "Question", "name": "Are there rebates for a new clothes washer in Scottsdale?",
             "acceptedAnswer": {"@type": "Answer", "text": "The Scottsdale Water residential rebates page, checked on December 19, 2026, does not list a clothes-washer rebate. If another provider supplies your water, check that provider's rebate page."}},
            {"@type": "Question", "name": "What does a washer or dryer service call cost in Scottsdale?",
             "acceptedAnswer": {"@type": "Answer", "text": "Only what shops publish: on December 19, 2026, High Desert Appliance Repair listed an $89 diagnosis fee waived with repair, Robby's Appliance Repair a $75 service fee waived with repair, Arizona Freeze a $100 service call waived with repair, Valley Wide Appliance Repair a $95 service call free with repair, Appliance Care & Repair a $125 dispatch fee applied toward the repair, AZ Major Appliance Repair a $100 service call applied toward the repair, and Tiger Appliance Repair a service charge starting at $139.95 applied toward the repair. Other shops do not publish a fee amount; confirm when you call."}},
        ],
    })
    crumbs = [("/", "Home"), ("/phoenix/", "Phoenix"), ("/phoenix/scottsdale/", "Scottsdale"), (SCOTTSDALE_LAUNDRY_PATH, "Washer and dryer repair")]
    write_page(page, layout(page, "Washer & Dryer Repair in Scottsdale, AZ: Local Shops & Fees",
                            desc, body, "phoenix", crumbs, extra_head=schema + faq))




MESA_LAUNDRY_PATH = "/phoenix/mesa/washer-dryer-repair/"


def page_mesa_laundry() -> None:
    """Phoenix city + appliance page: washer and dryer repair in Mesa, AZ (shops re-checked on `accessed`)."""
    page = "phoenix/mesa/washer-dryer-repair/index.html"
    accessed = "2026-12-23"
    src = {
        "mesa_gas": "https://www.mesaaz.gov/Utilities/Energy/Energy-Safety-Education",
        "swgas": "https://www.swgas.com/en/safety",
        "cpsc": "https://www.cpsc.gov/s3fs-public/pdfs/5022.pdf",
        "usfa": "https://apps.usfa.fema.gov/publications/display?id=1178&page=1",
        "wp_hose": "https://www.manualslib.com/manual/4252351/Whirlpool-Cabrio-Wtw8040dw.html?page=13",
        "mesa_out": "https://www.mesaaz.gov/Utilities/Power-Outage",
        "srp_out": "https://www.srpnet.com/customer-service/safety/outages-storm",
        "mesa_ccr": "https://www.mesaaz.gov/files/content/public/v/14/utilities/water-wastewater/water-quality/english-water-quality-report-2025.pdf",
        "mesa_reb": "https://www.mesaaz.gov/Utilities/Savings-Rebates",
    }
    src_accessed = {"cpsc": "2026-12-16", "usfa": "2026-12-14", "wp_hose": "2026-12-14"}
    phx_metro = next(m for m in live_metros() if m["slug"] == "phoenix")
    roc_search = phx_metro.get("licenseSearchUrl") or "https://azroc.my.site.com/AZRoc/s/contractor-search"
    dnl = {d.get("slug") for d in do_not_list}

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    def acc(key: str) -> str:
        return src_accessed.get(key, accessed)

    NP_FEE = "No fee published on the pages we opened."
    NP_HRS = "Not published on the pages we opened"
    # Only shops re-checked on `accessed` on their own sites. Each value: what the site says about
    # washers/dryers and Mesa, the visit fee it publishes, hours, and the source URL we opened.
    checked = {
        "valley-services": (
            "Mesa-based family business (second generation) at 535 W. Iron Ave, Mesa; its Mesa page covers washer and dryer repair and notes that hard East Valley water can leave scale in washers.",
            "$129 diagnostic fee, waived if you go ahead with the repair.",
            "6 a.m.–9 p.m., 7 days a week",
            "https://www.azvalleyservices.com/appliance-repair-mesa-az/",
        ),
        "jerrys-affordable-appliance-repair": (
            "One-man, owner-operated shop based in Mesa (85212); has laundry, washer, and dryer repair pages and says it serves a 30-mile radius.",
            "No fee amount published; the site advertises free estimates.",
            "Mon–Fri 7 a.m.–6 p.m.; Sat 7 a.m.–noon by appointment; Sun closed",
            "https://jerrysaffordableappliancerepair.com/",
        ),
        "true-home-maintenance": (
            "Mesa-based HVAC and appliance company (4611 E Virginia St.), family owned since 2012; lists washers and dryers and says it offers same-day and 24/7 emergency appliance repair at no additional cost. ROC #284503 (shop’s claim).",
            NP_FEE,
            "Not published on the pages we opened (says 24/7 emergency service)",
            "https://truehomeac.com/appliances/",
        ),
        "arizona-freeze": (
            "Owner-technician shop (you talk to the technician who does the repair); lists washer repair, dryer repair, and dryer vent cleaning, and says it repairs top-load, front-load, and commercial washers. Names Mesa among the cities it serves.",
            "$100 service call, waived if you proceed with repairs.",
            NP_HRS,
            "https://azfreeze.com/",
        ),
        "valley-wide-appliance-repair": (
            "Valley company for over 30 years; lists washer repair, dryer repair, front-loading washers, and stackable washers and dryers, and names Mesa in its service area.",
            "$95 service call; free if you choose the company to do the repair. Written quote in person before work starts.",
            "Mon–Fri 8 a.m.–4 p.m.; Sat–Sun closed",
            "https://www.valleywideappliancerepair.com/",
        ),
        "tiger-appliance-repair": (
            "Family owned and operated since 1997; lists washer and dryer repair. Its Gilbert office’s service area lists Mesa.",
            "Service charge starting at $139.95 depending on the brand and type of appliance; non-refundable and applied toward the repair if you go ahead. Written estimate for parts and labor.",
            "Mon–Fri 8 a.m.–5 p.m.",
            "https://tigermechanical.net/repair-pricing/",
        ),
        "appliance-care-and-repair": (
            "Family-owned and operated; lists washer repair and dryer repair and has a Mesa appliance-repair page (its Mesa page footer lists an office at 3707 E Southern Ave Ste 1049, Mesa).",
            "$125 dispatch (service) fee, applied toward the total cost of service if you move forward.",
            "Mon–Fri 7 a.m.–7 p.m.; Sat 8 a.m.–2 p.m. (Mesa page)",
            "https://www.appliancecareandrepair.com/mesa-appliance-repair",
        ),
        "az-major-appliance": (
            "Gilbert-based, family-owned company; calls itself washer, dryer, refrigerator, and range repair specialists and names Mesa among its service areas.",
            "$100 service call, applied toward the cost of necessary repairs and parts.",
            "Primarily Mon–Fri 9 a.m.–4 p.m., by appointment",
            "https://azmajor.com/",
        ),
        "kaelric-appliance-solutions": (
            "Phoenix-area company that lists washers and dryers and names Mesa among its service areas; coverage is by an approved ZIP-code list, so check your ZIP. Note: its list of work it does not take on includes washer transmissions or bearings, so ask whether your problem is one it handles.",
            "Service call fee waived with repair (amount given before your visit is confirmed); if you decline the repair, the service call fee applies.",
            "Mon–Fri 8 a.m.–6 p.m. Arizona time",
            "https://www.kappliancesolutions.com/",
        ),
        "hillside-appliance-services": (
            "Scottsdale-based, family-owned business that says it specializes in home refrigeration, kitchen, and laundry appliances; lists washers and dryers. Its service-areas page lists Mesa in the East Valley.",
            NP_FEE,
            "Mon–Fri 8 a.m.–6 p.m.; Sat 9 a.m.–2 p.m.; Sun closed",
            "https://hillsideappliancerepair.com/",
        ),
        "frost-appliance": (
            "Family-owned and in the Phoenix area since 1981; lists washers, dryers, and dryer vents among its services. Names Mesa among the areas it serves.",
            NP_FEE,
            "Mon–Fri 9 a.m.–5 p.m.",
            "https://www.frostappliancerepair.com/",
        ),
        "beyer-appliance-service": (
            "Tempe-based since 1992; lists washers and dryers and names Mesa among the areas it serves. Also runs a parts counter.",
            NP_FEE,
            "Mon, Tue, Thu, Fri 8 a.m.–5 p.m.; Wed 9 a.m.–5 p.m.; Sat–Sun closed",
            "https://beyerapplianceservice.com/",
        ),
        "a-and-d-appliance-repair": (
            "Family-owned and operated, with 30+ years of experience; lists washers and dryers and names Mesa in its East Valley service area.",
            NP_FEE,
            NP_HRS,
            "https://ad-appliance.com/",
        ),
        "hometech-appliance-repair": (
            "Small, owner-operated Chandler company; lists washers and dryers and names Mesa among its service areas.",
            NP_FEE,
            "Mon–Sat 8 a.m.–8 p.m.; Sun emergencies only",
            "https://hometechappliancerepair.com/about/",
        ),
        "rhino-appliance-repair": (
            "Gilbert shop; lists washers and dryers and names Mesa among the East Valley cities it serves; says it usually offers same-day service and gives a diagnosis and parts estimate.",
            NP_FEE,
            "Mon–Fri 7 a.m.–7 p.m.; Sat 8 a.m.–1 p.m.; Sun closed",
            "https://rhinoappliancerepair.com/",
        ),
        "e-and-j-appliance": (
            "Tempe-based, family-owned East Valley company serving homeowners since 1982; lists washer and dryer repair and names Mesa among its service areas.",
            "Says its service call and diagnosis fee is waived with repair (amount not published).",
            "Mon–Thu 7:30 a.m.–5 p.m.; Fri 7:30 a.m.–4 p.m.; Sat–Sun closed",
            "https://www.ejappliance.com/",
        ),
        "all-city-appliance-repair": (
            "Says it repairs most models and brands of appliances in the Scottsdale, Tempe, Chandler, Gilbert, Mesa, and Phoenix area and that most service calls receive same-day service. Our directory listing records washer and dryer repair for this shop.",
            "Says its service call is always free with the repair (amount not published).",
            NP_HRS,
            "https://www.allcityappliancerepairservice.com/",
        ),
        "menmax-appliance-repair": (
            "Peoria-based; lists washers and gas and electric dryers, and its site footer lists Gilbert and Mesa among its service areas.",
            NP_FEE,
            "Office Mon–Fri 7 a.m.–7 p.m., Sat–Sun 8 a.m.–6 p.m.; appointments daily 8 a.m.–6 p.m.",
            "https://menmaxrepair.com/",
        ),
        "lux-appliance-care": (
            "Phoenix-based, family-owned company; lists washer repair and dryer repair and names Mesa among its service areas.",
            "Charges a service call fee (amount not published) that is applied to the repair cost if you proceed.",
            "Mon–Fri 8 a.m.–6 p.m.; Sat–Sun 9 a.m.–6 p.m.",
            "https://luxappliancecare.com/",
        ),
        "scottsdale-refrigeration": (
            "Scottsdale-based company; its homepage lists laundry appliance repair for washers and dryers, including gas and electric dryers. Names Mesa among its service areas.",
            "No fee quoted here for laundry repair; confirm by phone.",
            "Mon–Sun 8 a.m.–8 p.m.",
            "https://scottsdalerefrigeration.com/",
        ),
        "united-appliances-and-air": (
            "Phoenix appliance repair and HVAC/refrigeration contractor (ROC #348336); lists washing machines and dryers and names Mesa among its service areas.",
            NP_FEE,
            NP_HRS,
            "https://unitedapplianceandair.com/",
        ),
        "jazz-appliance-repair": (
            "Family-run Chandler business; lists washer and dryer repair and names Mesa in its service area.",
            "Says a service charge applies for travel and diagnosis and is waived if you go ahead with the complete repair (amount not published); offers free advice over the phone.",
            NP_HRS,
            "https://jazzappliancerepair.com/",
        ),
        "a-quality-refrigeration": (
            "Gilbert company (also HVAC); its appliances page lists washers and dryers, and Mesa is first on its South-East Valley list, with Mesa ZIP codes 85201–85215 named.",
            "No service-call amount published on the page we opened; lists a $79 preventative dryer-maintenance special.",
            "Mon–Fri 8 a.m.–5 p.m.; Sat emergency repairs only, upon availability",
            "https://www.aqualityrefrigeration.com/appliances",
        ),
    }
    by_slug = {l["slug"]: l for l in listings_for_metro("phoenix")}
    # Same filter logic as page_scottsdale_laundry(): directory listing must include both washer and dryer.
    # A-Quality Refrigeration is included here (unlike Scottsdale, where it serves only South Scottsdale)
    # because its listing includes washer and dryer repair and names Mesa.
    shops = [by_slug[s] for s in checked if s in by_slug
             and {"washer", "dryer"} <= set(by_slug[s].get("appliances", []))
             and s not in dnl
             and ("Mesa" in (by_slug[s].get("serviceAreas") or []) or ((by_slug[s].get("address") or {}).get("city") == "Mesa"))]
    shops.sort(key=lambda l: 0 if ((l.get("address") or {}).get("city") == "Mesa") else 1)
    if not shops:
        return

    def base(l: dict) -> str:
        return (l.get("address") or {}).get("city") or "Not published"

    based = [l for l in shops if base(l) == "Mesa"]
    rows = []
    for l in shops:
        what, fee, hours, url = checked[l["slug"]]
        rows.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">Based in {e(base(l))}</span></th>'
            f'<td><a href="{e(tel_href(l["phone"]))}">{e(l["phoneDisplay"])}</a></td>'
            f'<td>{e(what)}</td><td>{e(fee)}</td><td>{e(hours)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(accessed)}</span></td></tr>'
        )
    cards = "".join(listing_card(page, l) for l in shops)
    mesa = href(page, "/phoenix/mesa/")
    mesa_fridge = href(page, MESA_FRIDGE_PATH)
    scot_laundry = href(page, SCOTTSDALE_LAUNDRY_PATH)
    phx_washer = href(page, "/phoenix/washer-repair/")
    phx_dryer = href(page, "/phoenix/dryer-repair/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Mesa · East Valley · Phoenix metro, Arizona</p>
      <h1>Washer and dryer repair in Mesa, AZ</h1>
      <p class="lede">A washer that won’t drain or a dryer that needs two cycles is worth fixing soon — and a clogged dryer vent is a fire risk, not just an annoyance. This page covers the safety steps first, how to tell whether it is the machine or the power or gas supply (Mesa has more than one gas and electric provider), the dryer-vent and washer-hose checks federal safety agencies and Whirlpool recommend, Mesa’s hard water and rebates, and the {len(shops)} shops in our directory whose listings include washer and dryer repair and that serve Mesa — {len(based)} of them based in Mesa — with the fees and hours each one publishes.</p>
      <p class="note">General information, not a diagnosis. Last checked: December 23, 2026.</p>
    </article>
    {registration_html(page, phx_metro)}
    <article class="prose">
      <h2>1. Safety first</h2>
      <ul>
        <li><strong>Smell rotten eggs near a gas dryer?</strong> City of Mesa Energy Resources runs Mesa’s municipal natural gas utility, which serves more than 82,000 homes and businesses. If you suspect a gas leak, leave the area immediately, then call 9-1-1 and Mesa’s gas emergency line at 480-644-4277. Do not turn electrical switches on or off, ring a doorbell, smoke, or use matches or lighters, because a spark could ignite the gas. {a("mesa_gas", "Source: City of Mesa, Energy Safety &amp; Education")}.</li>
        <li><strong>Southwest Gas customers:</strong> Mesa’s Savings &amp; Rebates page notes that Southwest Gas serves some Mesa residents. If you are a Southwest Gas customer and smell gas, leave the area, then from a safe place call 911 and Southwest Gas at 877-860-6020. {a("swgas", "Source: Southwest Gas, Safety")}; {a("mesa_reb", "City of Mesa, Savings &amp; Rebates")}. Your gas bill shows which utility serves you.</li>
        <li><strong>Burning smell, smoke, or a dryer that is hot to the touch?</strong> Stop the cycle and unplug the dryer (or switch off its breaker). Do not leave just-dried clothes piled up if they were soiled with oils or solvents — the CPSC warns they can ignite after drying. {a("cpsc", "Source: CPSC, Overheated Clothes Dryers Can Cause Fires")}.</li>
        <li><strong>Water on the floor?</strong> Turn off the two faucets behind the washer and unplug it before you mop or move it.</li>
      </ul>

      <h2>2. Is it the machine or the power?</h2>
      <p>Mesa homes get electricity from either the City of Mesa Electric Utility (in its electric service area) or SRP. Mesa’s Savings &amp; Rebates page says SRP supplies electric service to about 90% of Mesa residents. {a("mesa_reb", "Source: City of Mesa, Savings &amp; Rebates")}. Your electric bill tells you which one serves your address. Before you pay for a service call on a dead washer or electric dryer:</p>
      <ul>
        <li><strong>Check the breaker first.</strong> Electric dryers run on a double-pole 240-volt breaker; if half of that breaker trips, the drum can still tumble without any heat. Flip it fully off and back on once.</li>
        <li><strong>City of Mesa Electric Utility:</strong> the city’s power-outage page lists 480-644-2262. {a("mesa_out", "Source: City of Mesa, Power Outage")}.</li>
        <li><strong>SRP:</strong> call (602) 236-8888, available 24 hours a day, 7 days a week; SRP’s outage map shows affected areas, customers affected, and estimated restoration times. {a("srp_out", "Source: SRP, power outages and storm safety")}.</li>
      </ul>

      <h2>3. Dryer taking forever? Check the vent before you pay for a part</h2>
      <p>The U.S. Consumer Product Safety Commission says lint that builds up in the dryer or exhaust duct can block airflow, cause excessive heat, and start a fire in some dryers, and that clothes still damp after a normal cycle, or drying that takes longer than normal, may be a sign the lint screen or exhaust duct is blocked. {a("cpsc", "Source: CPSC Publication 5022 (PDF)")}. The U.S. Fire Administration says you are at higher risk of a dryer fire if you don’t clean your lint filter and dryer vents. {a("usfa", "Source: USFA, Clothes Dryer Fire Safety")}. The CPSC’s checklist:</p>
      <ol>
        <li>Clean the lint screen before or after every load.</li>
        <li>With the dryer running, go outside and check that exhaust air is coming out of the wall or roof vent. If it is not, the vent or duct may be blocked.</li>
        <li>Clean behind the dryer, where lint builds up, and keep the area clear of clutter.</li>
        <li>Replace plastic or foil accordion-style duct with rigid or corrugated semi-rigid metal duct, which most manufacturers specify.</li>
        <li>Have a qualified service person clean the inside of the dryer cabinet from time to time.</li>
      </ol>
      <p>If the vent is clear and the dryer still runs cold, common causes are a thermal fuse, heating element, or (on gas models) an igniter. Our step-by-step guides cover <a href="{e(href(page, DIY_DRYER_PATH))}">a dryer that runs but won’t heat</a> and <a href="{e(href(page, DIY_DRYERDRUM_PATH))}">a dryer drum that won’t turn</a>. Gas valve and gas line work is a job for a technician.</p>

      <h2>4. Washer leaking, filling slowly, or not draining? Start with the hoses and the water</h2>
      <ul>
        <li><strong>Inlet hoses have a shelf life.</strong> Whirlpool’s use-and-care guide says to replace washer inlet hoses after 5 years of use to reduce the risk of hose failure, and sooner if you see bulges, kinks, cuts, wear, or leaks. It suggests writing the replacement date on the hose label. {a("wp_hose", "Source: Whirlpool WTW8040DW Use &amp; Care Guide, p. 13 (via ManualsLib)")}.</li>
        <li><strong>Leaving for a trip?</strong> The same guide says to turn off the water supply to the washer and unplug it while you are away, to avoid flooding from a pressure surge.</li>
        <li><strong>Hard water:</strong> the City of Mesa’s 2025 water quality report says City Zone water averages about 12 grains per gallon of hardness and Eastern and Southern Zone water averages about 16 gpg, with 2025 samples ranging from 0.4 to 25 gpg. {a("mesa_ccr", "Source: City of Mesa 2025 Water Quality Report (PDF)")}. If you are not on City of Mesa water, check your own provider’s report. Whirlpool notes that washer inlet screens can clog with mineral buildup or debris, so a washer that fills slowly is worth checking there first.</li>
        <li><strong>Detergent:</strong> Whirlpool says to use only HE detergent in an HE washer and never more than the recommended amount; if your dispenser has a water-hardness setting, set it for your water.</li>
        <li><strong>Water left in the drum?</strong> A clogged pump filter or kinked drain hose is common and often fixable at home; see our guide to <a href="{e(href(page, DIY_WASHER_PATH))}">a washer that won’t drain</a>.</li>
      </ul>

      <h2>5. Thinking about replacing? Check rebates first</h2>
      <p>If a repair quote on an older machine is close to the price of a new one, our <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair or replace?</a> guide walks through the decision. The City of Mesa’s Savings &amp; Rebates page lists programs such as the residential grass-to-xeriscape incentive and water management for HOAs, and a Natural Gas Appliance Rebate for Mesa gas customers that covers gas water heaters and pool/spa heaters — but it does not list a residential clothes-washer rebate. {a("mesa_reb", "Source: City of Mesa, Savings &amp; Rebates")} (checked December 23, 2026). If you get water or energy from another provider, check that provider’s own rebate page.</p>

      <h2>6. Shops that list washer and dryer repair and serve Mesa ({len(shops)})</h2>
      <p>Every shop below is in our directory, serves Mesa, and has washer and dryer repair in its directory listing. We re-checked the shops’ own sites on December 23, 2026; fees and hours are copied from those pages and can change, so confirm when you call. Mesa-based shops are listed first, followed by shops based elsewhere in the Valley. Not ranked.</p>
      <div class="table-scroll">
      <table>
        <thead>
          <tr><th scope="col">Shop</th><th scope="col">Phone</th><th scope="col">What its site says</th><th scope="col">Published visit fee</th><th scope="col">Hours</th><th scope="col">Source</th></tr>
        </thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
      </div>
    </article>
    <section class="section">
      <div class="grid grid-2">{cards}</div>
    </section>
    <article class="prose">
      <h2>7. Before you book</h2>
      <ul>
        <li><strong>Ask what the visit costs for your Mesa address.</strong> Six shops above publish a number: Valley Services lists a $129 diagnostic fee (waived with repair), Arizona Freeze a $100 service call (waived with repair), Valley Wide Appliance Repair a $95 service call (free with repair), AZ Major Appliance Repair a $100 service call (applied toward the repair), Appliance Care &amp; Repair a $125 dispatch fee (applied toward the repair), and Tiger Appliance Repair a service charge starting at $139.95 (applied toward the repair). Jerry’s Affordable Appliance Repair advertises free estimates. Lux, E&amp;J, Jazz, Kaelric, and All City mention a fee or waiver without giving an amount. Southeast Mesa can be at the edge of some service areas, so ask about distance. Compare more on our <a href="{e(href(page, PHX_FEES_PATH))}">Phoenix-area service-call fees</a> page.</li>
        <li><strong>Gas or electric?</strong> Tell the shop which kind of dryer you have, and whether it is a stacked or laundry-center unit, when you call.</li>
        <li><strong>Check a license claim.</strong> Some shops publish an Arizona Registrar of Contractors (ROC) number, often because they also do HVAC work. We record it as the shop’s claim; you can confirm it in the <a href="{e(roc_search)}" rel="noopener noreferrer">ROC contractor search</a>. Our <a href="{e(href(page, "/guides/check-arizona-roc-license/"))}">Arizona ROC guide</a> walks through it.</li>
        <li><strong>Still under warranty?</strong> Call the manufacturer or the store you bought it from first.</li>
        <li><strong>Searching “washer repair Mesa AZ”?</strong> Not every result is a local shop. Our checklist for <a href="{e(href(page, LEADMILL_PATH))}">spotting a lead-generation site</a> shows what to look for before you call.</li>
      </ul>
      <p>More options: the full <a href="{e(mesa)}">Mesa directory page</a>, <a href="{e(mesa_fridge)}">refrigerator repair in Mesa</a>, <a href="{e(href(page, CHANDLER_LAUNDRY_PATH))}">washer and dryer repair in Chandler</a>, <a href="{e(scot_laundry)}">washer and dryer repair in Scottsdale</a>, and metro-wide lists for <a href="{e(phx_washer)}">washer repair</a> and <a href="{e(phx_dryer)}">dryer repair</a> in the Phoenix area.</p>
      <p class="note">Run a Mesa-area shop that repairs washers and dryers and is not here? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> or email contact@indieappliancerepair.com.</p>
    </article>
    {aff_box(page, "parts-common")}
    <article class="prose">
      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("mesa_gas", "City of Mesa — Energy Safety &amp; Education (natural gas leak steps)")} and {a("swgas", "Southwest Gas — Safety")} (accessed {accessed})</li>
          <li>{a("cpsc", "U.S. CPSC — Overheated Clothes Dryers Can Cause Fires (Publication 5022, PDF)")} (accessed {acc("cpsc")})</li>
          <li>{a("usfa", "U.S. Fire Administration — Clothes Dryer Fire Safety")} (accessed {acc("usfa")})</li>
          <li>{a("wp_hose", "Whirlpool WTW8040DW Use &amp; Care Guide, Washer Maintenance (ManualsLib copy)")} (accessed {acc("wp_hose")})</li>
          <li>{a("mesa_out", "City of Mesa — Power Outage (Mesa electric and SRP numbers)")} and {a("srp_out", "SRP — Power outages and storm safety")} (accessed {accessed})</li>
          <li>{a("mesa_ccr", "City of Mesa — 2025 Water Quality Consumer Confidence Report (PDF)")} (accessed {accessed})</li>
          <li>{a("mesa_reb", "City of Mesa — Savings &amp; Rebates")} (accessed {accessed})</li>
          {"".join(f'<li><a href="{e(checked[l["slug"]][3])}" rel="noopener noreferrer">{e(l["name"])} — washer and dryer services, fees, and hours</a> (accessed {accessed})</li>' for l in shops)}
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"Washer or dryer broken in Mesa, AZ? Gas and dryer-vent safety, Mesa/SRP outage check, hard water, and {len(shops)} local shops with published fees and hours.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Washer and dryer repair shops that serve Mesa, AZ",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": absolute_url(listing_url(l))}
            for i, l in enumerate(shops)
        ],
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "What should I do if I smell gas near my gas dryer in Mesa?",
             "acceptedAnswer": {"@type": "Answer", "text": "Leave the area immediately. If City of Mesa Energy Resources supplies your gas, call 9-1-1 and 480-644-4277; if Southwest Gas (which serves some Mesa residents) is your provider, call 911 and 877-860-6020. Do not turn switches on or off, ring a doorbell, smoke, or use matches or lighters."}},
            {"@type": "Question", "name": "Is my Mesa home on City of Mesa or SRP power?",
             "acceptedAnswer": {"@type": "Answer", "text": "Either is possible. Mesa's Savings & Rebates page says SRP supplies electric service to about 90% of Mesa residents; the City of Mesa Electric Utility serves its own electric service area. Check your electric bill. City of Mesa electric: 480-644-2262; SRP outage line: (602) 236-8888, 24/7."}},
            {"@type": "Question", "name": "Are there rebates for a new clothes washer in Mesa?",
             "acceptedAnswer": {"@type": "Answer", "text": "The City of Mesa Savings & Rebates page, checked on December 23, 2026, does not list a residential clothes-washer rebate. If another provider supplies your water or energy, check that provider's rebate page."}},
            {"@type": "Question", "name": "What does a washer or dryer service call cost in Mesa?",
             "acceptedAnswer": {"@type": "Answer", "text": "Only what shops publish: on December 23, 2026, Valley Services listed a $129 diagnostic fee waived with repair, Arizona Freeze a $100 service call waived with repair, Valley Wide Appliance Repair a $95 service call free with repair, AZ Major Appliance Repair a $100 service call applied toward the repair, Appliance Care & Repair a $125 dispatch fee applied toward the repair, and Tiger Appliance Repair a service charge starting at $139.95 applied toward the repair. Jerry's Affordable Appliance Repair advertises free estimates. Other shops do not publish a fee amount; confirm when you call."}},
        ],
    })
    crumbs = [("/", "Home"), ("/phoenix/", "Phoenix"), ("/phoenix/mesa/", "Mesa"), (MESA_LAUNDRY_PATH, "Washer and dryer repair")]
    write_page(page, layout(page, "Washer & Dryer Repair in Mesa, AZ: Local Shops & Fees",
                            desc, body, "phoenix", crumbs, extra_head=schema + faq))


CHANDLER_LAUNDRY_PATH = "/phoenix/chandler/washer-dryer-repair/"


def page_chandler_laundry() -> None:
    """Phoenix city + appliance page: washer and dryer repair in Chandler, AZ (shops re-checked on `accessed`)."""
    page = "phoenix/chandler/washer-dryer-repair/index.html"
    accessed = "2026-12-25"
    src = {
        "swgas": "https://www.swgas.com/en/safety",
        "cpsc": "https://www.cpsc.gov/s3fs-public/pdfs/5022.pdf",
        "usfa": "https://apps.usfa.fema.gov/publications/display?id=1178&page=1",
        "wp_hose": "https://www.manualslib.com/manual/4252351/Whirlpool-Cabrio-Wtw8040dw.html?page=13",
        "ch_energy": "https://www.chandleraz.gov/government/city-managers-office/sustainability/energy-conservation",
        "srp_out": "https://www.srpnet.com/customer-service/safety/outages-storm",
        "aps_contact": "https://www.aps.com/en/Utility/Contact-Us",
        "ch_ccr": "https://www.chandleraz.gov/sites/default/files/departments/water/City-of-Chandler-2025-Drinking-Water-Quality-Consumer-Confidence-Report.pdf",
        "ch_wq_faq": "https://www.chandleraz.gov/residents/water/water-quality/faqs",
        "ch_reb": "https://www.chandleraz.gov/residents/water/water-conservation/rebate-and-incentive-programs/residential",
    }
    src_accessed = {"cpsc": "2026-12-16", "usfa": "2026-12-14", "wp_hose": "2026-12-14"}
    phx_metro = next(m for m in live_metros() if m["slug"] == "phoenix")
    roc_search = phx_metro.get("licenseSearchUrl") or "https://azroc.my.site.com/AZRoc/s/contractor-search"
    dnl = {d.get("slug") for d in do_not_list}

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    def acc(key: str) -> str:
        return src_accessed.get(key, accessed)

    NP_FEE = "No fee published on the pages we opened."
    NP_HRS = "Not published on the pages we opened"
    # Shops in our directory whose listings include washer & dryer repair and whose sites name Chandler.
    # Each value: what the site says about washers/dryers and Chandler, published visit fee, hours, source URL.
    checked = {
        "hometech-appliance-repair": (
            "Owner-operated Chandler shop (Joe is the owner and technician); explicitly lists laundry equipment — washers and dryers (won’t spin, won’t drain, dryer not heating) — for Chandler and the East Valley.",
            NP_FEE,
            "Mon–Sat 8 a.m.–8 p.m.; Sun emergencies only",
            "https://hometechappliancerepair.com/",
        ),
        "jazz-appliance-repair": (
            "Family-run Chandler East Valley shop; lists washer and dryer repair for Samsung, LG, GE, Whirlpool, Maytag, Kenmore, and more, with a 90-day labor and 1-year parts warranty.",
            "Service charge applies for travel and diagnosis, waived with completed repair (amount not published); offers free advice over the phone and an estimate before repair begins.",
            NP_HRS,
            "https://jazzappliancerepair.com/",
        ),
        "valley-services": (
            "Second-generation East Valley family business based in Mesa; has a dedicated Chandler appliance repair page covering washers and dryers.",
            "$129 diagnostic fee, waived if you go ahead with the repair.",
            "6 a.m.–9 p.m., 7 days a week",
            "https://www.azvalleyservices.com/appliance-repair-chandler-az/",
        ),
        "arizona-freeze": (
            "Owner-technician shop (you talk to the technician who does the repair); lists washer repair, dryer repair, and dryer vent cleaning, including top-load, front-load, and commercial washers. Names Chandler among the cities it serves.",
            "$100 service call, waived if you proceed with repairs.",
            NP_HRS,
            "https://azfreeze.com/",
        ),
        "valley-wide-appliance-repair": (
            "Valley company for over 30 years; lists washer repair, dryer repair, front-loading washers, and stackable washers and dryers, and names Chandler and Sun Lakes in its service area.",
            "$95 service call; free if you choose the company to do the repair. Written quote in person before work starts.",
            "Mon–Fri 8 a.m.–4 p.m.; Sat–Sun closed",
            "https://www.valleywideappliancerepair.com/",
        ),
        "tiger-appliance-repair": (
            "Family owned and operated since 1997; lists washer and dryer repair. Its Gilbert office’s East Valley service area includes Chandler.",
            "Service charge starting at $139.95 depending on the brand and type of appliance; non-refundable and applied toward the repair if you go ahead. Written estimate for parts and labor.",
            "Mon–Fri 8 a.m.–5 p.m.",
            "https://tigermechanical.net/repair-pricing/",
        ),
        "appliance-care-and-repair": (
            "Family-owned and operated with Phoenix and Mesa offices; lists washer repair and dryer repair and names Chandler and Chandler Heights among the cities it serves.",
            "$125 dispatch (service) fee, applied toward the total cost of service if you move forward.",
            "Mon–Fri 7 a.m.–6 p.m.; Sat 8 a.m.–2 p.m.; Sun closed",
            "https://www.appliancecareandrepair.com/appliance-repair/location/phoenix-storefront",
        ),
        "az-major-appliance": (
            "Gilbert-based, family-owned company; calls itself washer, dryer, refrigerator, and range repair specialists and names Chandler among its service areas.",
            "$100 service call, applied toward the cost of necessary repairs and parts.",
            "Primarily Mon–Fri 9 a.m.–4 p.m., by appointment",
            "https://azmajor.com/",
        ),
        "kaelric-appliance-solutions": (
            "Phoenix-area company that lists washers and dryers and lists Chandler ZIP codes 85224, 85225, 85226, 85248, 85249, and 85286. Note: its list of work it does not take on includes washer transmissions or bearings, so ask whether your problem is one it handles.",
            "Service call fee waived with repair (amount given before your visit is confirmed); if you decline the repair, only the service call fee applies.",
            "Mon–Fri 8 a.m.–6 p.m. Arizona time",
            "https://www.kappliancesolutions.com/service-areas",
        ),
        "e-and-j-appliance": (
            "Tempe-based, family-owned East Valley company serving homeowners since 1982; lists washer and dryer repair and names Chandler among its service areas.",
            "Says its service call and diagnosis fee is waived with repair (amount not published).",
            "Mon–Thu 7:30 a.m.–5 p.m.; Fri 7:30 a.m.–4 p.m.; Sat–Sun closed",
            "https://www.ejappliance.com/",
        ),
        "beyer-appliance-service": (
            "Tempe-based since 1992; lists washers and dryers and names Chandler among the areas it serves. Also runs a parts counter.",
            NP_FEE,
            "Mon, Tue, Thu, Fri 8 a.m.–5 p.m.; Wed 9 a.m.–5 p.m.; Sat–Sun closed",
            "https://beyerapplianceservice.com/",
        ),
        "rhino-appliance-repair": (
            "Gilbert shop; lists washers and dryers and names Chandler among the East Valley cities it serves; says it usually offers same-day service and gives a diagnosis and parts estimate.",
            NP_FEE,
            "Mon–Fri 7 a.m.–7 p.m.; Sat 8 a.m.–1 p.m.; Sun closed",
            "https://rhinoappliancerepair.com/",
        ),
        "a-quality-refrigeration": (
            "Gilbert company (also HVAC); its appliances page lists washers and dryers and serves the South-East Valley including Chandler.",
            "No service-call amount published on the page we opened; lists a $79 preventative dryer-maintenance special.",
            "Mon–Fri 8 a.m.–5 p.m.; Sat emergency repairs only, upon availability",
            "https://www.aqualityrefrigeration.com/appliances",
        ),
        "true-home-maintenance": (
            "Mesa-based HVAC and appliance company, family owned since 2012; lists washers and dryers, serves Chandler, and says it offers same-day and 24/7 emergency appliance repair at no additional cost. ROC #284503 (shop’s claim).",
            NP_FEE,
            "Not published on the pages we opened (says 24/7 emergency service)",
            "https://truehomeac.com/appliances/",
        ),
        "hillside-appliance-services": (
            "Scottsdale-based, family-owned business that says it specializes in home refrigeration, kitchen, and laundry appliances; lists washers and dryers and names Chandler in its East Valley service area.",
            NP_FEE,
            "Mon–Fri 8 a.m.–6 p.m.; Sat 9 a.m.–2 p.m.; Sun closed",
            "https://hillsideappliancerepair.com/",
        ),
        "frost-appliance": (
            "Family-owned and in the Phoenix area since 1981; lists washers, dryers, and dryer vents among its services. Names Chandler among the areas it serves.",
            NP_FEE,
            "Mon–Fri 9 a.m.–5 p.m.",
            "https://www.frostappliancerepair.com/",
        ),
        "a-and-d-appliance-repair": (
            "Family-owned and operated, with 30+ years of experience; lists washers and dryers and names Chandler in its East Valley service area.",
            NP_FEE,
            NP_HRS,
            "https://ad-appliance.com/",
        ),
        "all-city-appliance-repair": (
            "Says it repairs most models and brands of appliances in the Scottsdale, Tempe, Chandler, Gilbert, Mesa, and Phoenix area and that most service calls receive same-day service. Our directory listing records washer and dryer repair for this shop.",
            "Says its service call is always free with the repair (amount not published).",
            NP_HRS,
            "https://www.allcityappliancerepairservice.com/",
        ),
        "lux-appliance-care": (
            "Phoenix-based, family-owned company; lists washer repair and dryer repair and names Chandler among its service areas.",
            "Charges a service call fee (amount not published) that is applied to the repair cost if you proceed.",
            "Mon–Fri 8 a.m.–6 p.m.; Sat–Sun 9 a.m.–6 p.m.",
            "https://luxappliancecare.com/",
        ),
        "united-appliances-and-air": (
            "Phoenix appliance repair and HVAC/refrigeration contractor (ROC #348336); lists washing machines and dryers and names Chandler among its service areas.",
            NP_FEE,
            "Listed as 24/7, every day",
            "https://unitedapplianceandair.com/",
        ),
    }
    by_slug = {l["slug"]: l for l in listings_for_metro("phoenix") if l["slug"] not in dnl}
    shops = [by_slug[s] for s in checked if s in by_slug and {"washer", "dryer"}.issubset(by_slug[s].get("appliances", []))]
    if not shops:
        return

    def base(l: dict) -> str:
        return (l.get("address") or {}).get("city") or "Not published"

    based = [l for l in shops if base(l) == "Chandler"]
    rows = []
    for l in shops:
        what, fee, hours, url = checked[l["slug"]]
        rows.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">Based in {e(base(l))}</span></th>'
            f'<td><a href="{e(tel_href(l["phone"]))}">{e(l["phoneDisplay"])}</a></td>'
            f'<td>{e(what)}</td><td>{e(fee)}</td><td>{e(hours)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(accessed)}</span></td></tr>'
        )
    cards = "".join(listing_card(page, l) for l in shops)
    qos = by_slug.get("quality-on-site")
    qos_note = (f' <a href="{e(href(page, listing_url(qos)))}">Quality On-Site</a> is based in Chandler and repairs dryers, but its published service list does not include washers, so it is not in the table below (see its profile if you only need dryer repair).'
                if qos else "")
    menmax = by_slug.get("menmax-appliance-repair")
    menmax_note = (f' <a href="{e(href(page, listing_url(menmax)))}">MENMAX Appliance Repair</a> (Peoria) is also left off because its homepage service-area list does not name Chandler; confirm by phone.'
                   if menmax else "")
    chandler = href(page, "/phoenix/chandler/")
    chandler_fridge = href(page, CHANDLER_FRIDGE_PATH)
    mesa_laundry = href(page, MESA_LAUNDRY_PATH)
    scot_laundry = href(page, SCOTTSDALE_LAUNDRY_PATH)
    phx_washer = href(page, "/phoenix/washer-repair/")
    phx_dryer = href(page, "/phoenix/dryer-repair/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Chandler · East Valley · Phoenix metro, Arizona</p>
      <h1>Washer and dryer repair in Chandler, AZ</h1>
      <p class="lede">A washer that won’t drain or a dryer that takes two cycles is worth fixing soon — and a clogged dryer vent is a fire risk, not just an annoyance. This page covers the safety steps first, how to tell whether it is the machine or the power supply (Chandler is split between SRP and APS), the dryer-vent and washer-hose checks federal safety agencies and Whirlpool recommend, Chandler’s hard water and rebates, and the {len(shops)} shops in our directory whose listings include washer and dryer repair and that name Chandler on their sites — {len(based)} of them based in Chandler — with the fees and hours each one publishes.</p>
      <p class="note">General information, not a diagnosis. Last checked: December 25, 2026.</p>
    </article>
    {registration_html(page, phx_metro)}
    <article class="prose">
      <h2>1. Safety first</h2>
      <ul>
        <li><strong>Smell rotten eggs near a gas dryer?</strong> Southwest Gas advises leaving the area immediately, not turning electrical switches on or off or using flames or phones near the smell, and from a safe location calling 911 and Southwest Gas at 877-860-6020. {a("swgas", "Source: Southwest Gas, Safety")}.</li>
        <li><strong>Burning smell, smoke, or a dryer that is hot to the touch?</strong> Stop the cycle and unplug the dryer (or switch off its breaker). Do not leave just-dried clothes piled up if they were soiled with oils or solvents — the CPSC warns they can ignite after drying. {a("cpsc", "Source: CPSC, Overheated Clothes Dryers Can Cause Fires")}.</li>
        <li><strong>Water on the floor?</strong> Turn off the two faucets behind the washer and unplug it before you mop or move it.</li>
      </ul>

      <h2>2. Is it the machine or the power?</h2>
      <p>Chandler has no city electric company; two utilities serve it. The City of Chandler’s energy conservation page lists both SRP and APS as providers serving residents. {a("ch_energy", "Source: City of Chandler, Energy Conservation")}. Your electric bill tells you which one serves your address. Before you pay for a service call on a dead washer or electric dryer:</p>
      <ul>
        <li><strong>Check the breaker first.</strong> Electric dryers run on a double-pole 240-volt breaker; if half of that breaker trips, the drum can still tumble without any heat. Flip it fully off and back on once.</li>
        <li><strong>SRP:</strong> call (602) 236-8888, available 24 hours a day, 7 days a week; SRP’s outage map shows affected areas, customers affected, and estimated restoration times. {a("srp_out", "Source: SRP, power outages and storm safety")}.</li>
        <li><strong>APS:</strong> its Contact Us page lists an outage hotline of 602-371-3680 or 855-688-2437. {a("aps_contact", "Source: APS, Contact Us")}. If you see a downed power line, stay away and call 911.</li>
      </ul>
      <p><strong>Peak-hour tip:</strong> the City of Chandler’s energy conservation page notes that metro Phoenix peak electric demand usually runs between 4 and 6 p.m., and recommends avoiding clothes dryers and washers during afternoon hours and using cold water for wash and rinse cycles when possible.</p>

      <h2>3. Dryer taking forever? Check the vent before you pay for a part</h2>
      <p>The U.S. Consumer Product Safety Commission says lint that builds up in the dryer or exhaust duct can block airflow, cause excessive heat, and start a fire in some dryers, and that clothes still damp after a normal cycle, or drying that takes longer than normal, may be a sign the lint screen or exhaust duct is blocked. {a("cpsc", "Source: CPSC Publication 5022 (PDF)")}. The U.S. Fire Administration says you are at higher risk of a dryer fire if you don’t clean your lint filter and dryer vents. {a("usfa", "Source: USFA, Clothes Dryer Fire Safety")}. The CPSC’s checklist:</p>
      <ol>
        <li>Clean the lint screen before or after every load.</li>
        <li>With the dryer running, go outside and check that exhaust air is coming out of the wall or roof vent. If it is not, the vent or duct may be blocked.</li>
        <li>Clean behind the dryer, where lint builds up, and keep the area clear of clutter.</li>
        <li>Replace plastic or foil accordion-style duct with rigid or corrugated semi-rigid metal duct, which most manufacturers specify.</li>
        <li>Have a qualified service person clean the inside of the dryer cabinet from time to time.</li>
      </ol>
      <p>If the vent is clear and the dryer still runs cold, common causes are a thermal fuse, heating element, or (on gas models) an igniter. Our step-by-step guides cover <a href="{e(href(page, DIY_DRYER_PATH))}">a dryer that runs but won’t heat</a> and <a href="{e(href(page, DIY_DRYERDRUM_PATH))}">a dryer drum that won’t turn</a>. Gas valve and gas line work is a job for a technician.</p>

      <h2>4. Washer leaking, filling slowly, or not draining? Start with the hoses and the water</h2>
      <ul>
        <li><strong>Inlet hoses have a shelf life.</strong> Whirlpool’s use-and-care guide says to replace washer inlet hoses after 5 years of use to reduce the risk of hose failure, and to inspect them periodically for bulges, kinks, cuts, wear, or leaks. {a("wp_hose", "Source: Whirlpool Cabrio Use and Care Guide")}.</li>
        <li><strong>Chandler’s water is hard.</strong> The City of Chandler’s 2025 Drinking Water Quality Report lists total hardness of 173–288 mg/L, or 10.1–16.8 grains per gallon. {a("ch_ccr", "Source: City of Chandler 2025 Drinking Water Quality Report (PDF)")}. The city’s water quality FAQs give a softener setting range of 5 to 20 grains per gallon, averaging 16.5. {a("ch_wq_faq", "Source: City of Chandler water quality FAQs")}. Mineral buildup can slowly clog the small mesh screens where the hot and cold hoses screw into the back of the washer — worth checking (with the faucets shut off) if a washer fills slowly. Use HE detergent in HE machines, since excess suds can look like a drain failure.</li>
        <li><strong>Won’t drain?</strong> Check for a kinked drain hose or a clogged coin trap (on front-loaders with an access door) before calling. Our step-by-step <a href="{e(href(page, DIY_WASHER_PATH))}">washer not draining guide</a> walks through those checks safely.</li>
      </ul>

      <h2>5. Thinking about replacing? Check rebates first</h2>
      <p>If a repair quote on an older machine is close to the price of a new one, our <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair or replace?</a> guide walks through the decision. The City of Chandler’s residential water conservation rebates page covers grass-to-xeriscape landscape conversion and smart irrigation controllers — it does not list a residential clothes-washer rebate. {a("ch_reb", "Source: City of Chandler, Residential Water Conservation Rebates")} (checked December 25, 2026). Check your electric or gas provider’s site if you want to see current appliance incentives.</p>

      <h2>6. Shops that list washer and dryer repair and serve Chandler ({len(shops)})</h2>
      <p>Every shop below is in our directory, serves Chandler, and has washer and dryer repair in its directory listing. Fees and hours are copied from the shops’ own sites and can change, so confirm when you call. Chandler-based shops are listed first, followed by shops based elsewhere in the Valley. Not ranked.{qos_note}{menmax_note}</p>
      <div class="table-scroll">
      <table>
        <thead>
          <tr><th scope="col">Shop</th><th scope="col">Phone</th><th scope="col">What its site says</th><th scope="col">Published visit fee</th><th scope="col">Hours</th><th scope="col">Source</th></tr>
        </thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
      </div>
    </article>
    <section class="section">
      <div class="grid grid-2">{cards}</div>
    </section>
    <article class="prose">
      <h2>7. Before you book</h2>
      <ul>
        <li><strong>Ask what the visit costs for your Chandler address.</strong> Six shops above publish a number: Valley Wide Appliance Repair lists a $95 service call (free with repair), Arizona Freeze a $100 service call (waived with repair), AZ Major Appliance Repair a $100 service call (applied toward the repair), Appliance Care &amp; Repair a $125 dispatch fee (applied toward the repair), Valley Services a $129 diagnostic fee (waived with repair), and Tiger Appliance Repair a service charge starting at $139.95 (applied toward the repair). Jazz, Kaelric, E&amp;J, Lux, and All City mention a fee or waiver without giving an amount. Sun Lakes, Chandler Heights, and the San Tan Valley edge can sit at the edge of some service areas, so confirm whether there is an extra trip charge. Compare more on our <a href="{e(href(page, PHX_FEES_PATH))}">Phoenix-area service-call fees</a> page.</li>
        <li><strong>Gas or electric?</strong> Tell the shop which kind of dryer you have, and whether it is a stacked or laundry-center unit, when you call.</li>
        <li><strong>Check a license claim.</strong> Some shops publish an Arizona Registrar of Contractors (ROC) number, often because they also do HVAC work. We record it as the shop’s claim; you can confirm it in the <a href="{e(roc_search)}" rel="noopener noreferrer">ROC contractor search</a>. Our <a href="{e(href(page, "/guides/check-arizona-roc-license/"))}">Arizona ROC guide</a> walks through it.</li>
        <li><strong>Still under warranty?</strong> Call the manufacturer or the store you bought it from first.</li>
        <li><strong>Searching “washer repair Chandler AZ”?</strong> Not every result is a local shop. Our checklist for <a href="{e(href(page, LEADMILL_PATH))}">spotting a lead-generation site</a> shows what to look for before you call.</li>
      </ul>
      <p>More options: the full <a href="{e(chandler)}">Chandler directory page</a>, <a href="{e(chandler_fridge)}">refrigerator repair in Chandler</a>, <a href="{e(mesa_laundry)}">washer and dryer repair in Mesa</a>, <a href="{e(scot_laundry)}">washer and dryer repair in Scottsdale</a>, and metro-wide lists for <a href="{e(phx_washer)}">washer repair</a> and <a href="{e(phx_dryer)}">dryer repair</a> in the Phoenix area.</p>
      <p class="note">Run an independent shop that repairs washers or dryers in Chandler and is not here? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> or email contact@indieappliancerepair.com.</p>
      <details class="sources">
        <summary>Sources used on this page</summary>
        <ul>
          <li>{a("swgas", "Southwest Gas — Safety (gas-leak reporting)")} (accessed {acc("swgas")})</li>
          <li>{a("cpsc", "U.S. Consumer Product Safety Commission — Overheated Clothes Dryers Can Cause Fires, Pub. 5022 (PDF)")} (accessed {acc("cpsc")})</li>
          <li>{a("usfa", "U.S. Fire Administration — Clothes Dryer Fire Safety")} (accessed {acc("usfa")})</li>
          <li>{a("wp_hose", "Whirlpool — Cabrio Use and Care Guide (5-year washer inlet hose replacement)")} (accessed {acc("wp_hose")})</li>
          <li>{a("ch_energy", "City of Chandler — Energy Conservation (SRP/APS providers and peak hours)")}, {a("srp_out", "SRP — Power outages and storm safety")}, and {a("aps_contact", "APS — Contact Us")} (accessed {acc("ch_energy")})</li>
          <li>{a("ch_ccr", "City of Chandler — 2025 Drinking Water Quality Report (PDF)")} and {a("ch_wq_faq", "City of Chandler — Water quality FAQs")} (accessed {acc("ch_ccr")})</li>
          <li>{a("ch_reb", "City of Chandler — Residential Water Conservation Rebates")} (accessed {acc("ch_reb")})</li>
          <li>Each shop’s own website linked in the table above (last checked {accessed}).</li>
        </ul>
      </details>
    </article>"""
    desc = fit_seo(
        f"Washer or dryer broken in Chandler, AZ? Gas and dryer-vent safety, SRP/APS outage check, hard water, and {len(shops)} local shops with published fees and hours.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Washer and dryer repair shops that serve Chandler, AZ",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": absolute_url(listing_url(l))}
            for i, l in enumerate(shops)
        ],
    })
    faq = ld_json({
        "@context": "https://schema.org", "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "What should I do if I smell gas near my dryer in Chandler?",
             "acceptedAnswer": {"@type": "Answer", "text": "Southwest Gas advises leaving the area immediately without operating electrical switches, flames, or phones near the smell, and from a safe location calling 911 and Southwest Gas at 877-860-6020."}},
            {"@type": "Question", "name": "Why is my electric dryer tumbling without heating?",
             "acceptedAnswer": {"@type": "Answer", "text": "Electric dryers use a double-pole 240-volt breaker. If one side trips, the motor can still turn the drum while the heating element gets no power. Flip the double-pole breaker fully off and back on once, and check SRP (602-236-8888) or APS (602-371-3680 / 855-688-2437) for outages before booking a repair."}},
            {"@type": "Question", "name": "Are there rebates for a new clothes washer in Chandler?",
             "acceptedAnswer": {"@type": "Answer", "text": "The City of Chandler Residential Water Conservation Rebates page, checked on December 25, 2026, covers grass-to-xeriscape conversion and smart irrigation controllers and does not list a residential clothes-washer rebate."}},
            {"@type": "Question", "name": "What does a washer or dryer service call cost in Chandler?",
             "acceptedAnswer": {"@type": "Answer", "text": "Only what shops publish: on December 25, 2026, Valley Wide Appliance Repair listed a $95 service call free with repair, Arizona Freeze a $100 service call waived with repair, AZ Major Appliance Repair a $100 service call applied toward repair, Appliance Care & Repair a $125 dispatch fee applied toward repair, Valley Services a $129 diagnostic fee waived with repair, and Tiger Appliance Repair a service charge starting at $139.95 applied toward repair. Other shops do not publish a fee amount; confirm when you call."}},
        ],
    })
    crumbs = [("/", "Home"), ("/phoenix/", "Phoenix"), ("/phoenix/chandler/", "Chandler"), (CHANDLER_LAUNDRY_PATH, "Washer and dryer repair")]
    write_page(page, layout(page, "Washer & Dryer Repair in Chandler, AZ: Local Shops & Fees",
                            desc, body, "phoenix", crumbs, extra_head=schema + faq))


CHANDLER_FRIDGE_PATH = "/phoenix/chandler/refrigerator-repair/"


def page_chandler_fridge() -> None:
    """Phoenix city + appliance page: refrigerator repair in Chandler, AZ (shops re-checked on `accessed`)."""
    page = "phoenix/chandler/refrigerator-repair/index.html"
    accessed = "2026-12-10"
    src = {
        "fsis": "https://www.fsis.usda.gov/food-safety/safe-food-handling-and-preparation/food-safety-basics/refrigeration",
        "outage": "https://www.foodsafety.gov/food-safety-charts/food-safety-during-power-outage",
        "ch_energy": "https://www.chandleraz.gov/government/city-managers-office/sustainability/energy-conservation",
        "aps_contact": "https://www.aps.com/en/Utility/Contact-Us",
        "srp_out": "https://www.srpnet.com/customer-service/safety/outages-storm",
        "ch_ccr": "https://www.chandleraz.gov/sites/default/files/departments/water/City-of-Chandler-2025-Drinking-Water-Quality-Consumer-Confidence-Report.pdf",
        "ch_wq_faq": "https://www.chandleraz.gov/residents/water/water-quality/faqs",
        "wp_filter": "https://producthelp.whirlpool.com/Refrigeration/Water_Filter_Information/Product_Assistance/Does_the_Water_Filter_Need_to_be_Replaced%3F",
        "wp_filter2": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Bottom_Freezer_Refrigerator/Control_Usage_and_Idicator_Lights/Indicator_Alerts_and_Dispenser_Control/Replace_Filter_-_Refrigerator",
        "wp_cool": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/All_Refrigerator/Operation/Temperature_Concerns/Not_Cooling",
        "wp_loc": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Product_Info/Installation_Support/What_is_the_Proper_Location_and_Environment_for_a_Refrigerator",
        "noaa": "https://www.ncei.noaa.gov/access/services/data/v1?dataTypes=MLY-TMAX-NORMAL,MLY-TMAX-AVGNDS-GRTH100&dataset=normals-monthly-1991-2020&format=pdf&stations=USW00023183",
        "epa608": "https://www.epa.gov/section608/section-608-technician-certification-requirements",
        "epasales": "https://www.epa.gov/section608/refrigerant-sales-restriction",
    }
    phx_metro = next(m for m in live_metros() if m["slug"] == "phoenix")
    roc_search = phx_metro.get("licenseSearchUrl") or "https://azroc.my.site.com/AZRoc/s/contractor-search"

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    # Only shops re-checked on `accessed` on their own sites, each naming Chandler and listing
    # refrigerator repair. Each value: what the site says, the visit fee it publishes, hours, source URL.
    checked = {
        "hometech-appliance-repair": (
            "Small, owner-operated company at 451 W Ranch Rd, Chandler 85225; founder Joe has more than 20 years in appliance repair and, the Chandler page says, does every job himself. Its refrigerator page covers units that stop cooling, leak, frost up, or run nonstop, says it repairs built-in and counter-depth models, and says same-day visits are often available Monday to Saturday. Its Chandler page names Ocotillo, Fulton Ranch, Sun Lakes, Downtown Chandler, and Andersen Springs.",
            "No fee amount published; the pricing page says to ask Joe what the diagnosis visit and proposed repair include, and the site promises a clear price before work starts.",
            "Mon–Sat 8 a.m.–8 p.m.; Sun emergencies only",
            "https://hometechappliancerepair.com/service-areas/chandler/",
        ),
        "jazz-appliance-repair": (
            "Family-run appliance repair business based in Chandler, AZ (About Us page); lists refrigerator repair and same-day or next-day service, with a parts-and-service estimate before work begins. Offers free advice over the phone first. Service area listed: Chandler, Gilbert, Mesa, Tempe, Guadalupe, Scottsdale, Queen Creek, San Tan Valley.",
            "Service charge for travel and diagnosis (amount not published), waived if you go ahead with the complete repair (parts and labor); flat-rate price plus parts; 90-day labor, 1-year parts warranty.",
            "Mon–Thu 8 a.m.–6 p.m.; Fri 8 a.m.–5 p.m.; Sat–Sun 10 a.m.–3 p.m. (About Us page; the homepage words its hours differently)",
            "https://jazzappliancerepair.com/home-appliance-repair/about-us/",
        ),
        "quality-on-site": (
            "Family-owned business at 4055 W Dublin St., Chandler 85226; lists refrigerator repair for cooling issues, leaks, and other common problems. Offers discounts to military personnel and senior citizens. Its published service list is dryers, refrigerators, microwaves, ranges, stoves, ovens, and cooktops.",
            "No fee amount published; the refrigerator page says you get an estimate when the technician arrives.",
            "Not published on the pages we opened",
            "https://www.qualityonsite.com/service-page/refrigerator-repair",
        ),
        "valley-services": (
            "Mesa-based family business; its Chandler appliance page says it sends appliance techs to homes all over Chandler, lists refrigerator, freezer, and ice maker repair, and names Chandler neighborhoods from downtown to Ocotillo, Fulton Ranch, and Sun Lakes. Says same-day visits are usually available if you call before 3 p.m. and that appliance techs work Saturday and Sunday.",
            "$129 diagnostic visit, waived if you go ahead with the repair; says a typical repair is around $250, quoted after the diagnostic; $25 off when you book online; 1-year parts and labor warranty.",
            "Appliance techs work weekends (Chandler page); main site lists appliance repair 7 days, 6 a.m.–9 p.m.",
            "https://www.azvalleyservices.com/appliance-repair-chandler-az/",
        ),
        "true-home-maintenance": (
            "Mesa HVAC and appliance company (4611 E Virginia St.); lists refrigerators, freezers, and ice makers, names Sub-Zero among brands, and says it offers same-day and 24/7 emergency appliance repair at no additional cost. Its service-area list names Chandler.",
            "No diagnostic amount published on the appliance page we opened; says it gives free estimates.",
            "Not published on the appliance page (says 24/7 emergency service)",
            "https://truehomeac.com/appliances/",
        ),
        "a-and-d-appliance-repair": (
            "Homepage says family-owned and operated in Mesa for 30+ years; lists refrigerators and ice makers, and lists Chandler among the East Valley cities it serves. No street address published.",
            "No fee published on the homepage we opened.",
            "Not published on the homepage we opened",
            "https://ad-appliance.com/",
        ),
        "beyer-appliance-service": (
            "Tempe repair shop and parts store (2400 W Southern Ave) in business since 1992; lists refrigerators, freezers, and ice makers, names Chandler on its cities list, and says it offers same-day service. Shows ROC #342422. Also works with landlords and property managers.",
            "No fee published on the homepage we opened.",
            "Mon, Tue, Thu, Fri 8 a.m.–5 p.m.; Wed 9 a.m.–5 p.m.; Sat–Sun closed",
            "https://beyerapplianceservice.com/",
        ),
        "e-and-j-appliance": (
            "Family-owned Tempe shop (5010 S Ash Ave) serving the East Valley since 1982; lists refrigerators and names Chandler on its serving-area list and FAQ.",
            "No fee published on the pages we opened; 90-day labor warranty.",
            "Mon–Thu 7:30 a.m.–5 p.m.; Fri 7:30 a.m.–4 p.m.; Sat–Sun closed",
            "https://www.ejappliance.com/about",
        ),
        "az-major-appliance": (
            "Family-owned Gilbert shop; names refrigerator repair among its specialties and Chandler among the areas it serves.",
            "$100 service call, applied toward the cost of repairs and parts.",
            "Primarily Mon–Fri 9 a.m.–4 p.m., by appointment",
            "https://azmajor.com/",
        ),
        "a-quality-refrigeration": (
            "Gilbert company (835 W. Warner Rd.; also HVAC) that lists refrigerator and freezer repair; Chandler and Sun Lakes are on its South-East Valley list.",
            "$85 service charge (pricing page); 30-day labor warranty on service calls, parts guaranteed 90 days.",
            "Mon–Fri 8 a.m.–5 p.m.; Sat emergency repairs only, upon availability; Sun closed",
            "https://www.aqualityrefrigeration.com/pricing",
        ),
        "rhino-appliance-repair": (
            "Gilbert shop; lists refrigerator, freezer, and ice maker repair and names Chandler and Sun Lakes among its East Valley areas; advertises same-day service and a diagnosis and parts estimate.",
            "No fee amount published; homepage lists a 90-day labor, 1-year parts warranty.",
            "Mon–Fri 7 a.m.–7 p.m.; Sat 8 a.m.–1 p.m.; Sun closed",
            "https://rhinoappliancerepair.com/",
        ),
        "tiger-appliance-repair": (
            "Family-owned company with a Gilbert office (1330 West Boxwood Ave) whose Gilbert service area lists Chandler; says it is factory authorized for brands such as Bosch and Thermador (its claim). Shows ROC #299148. Multi-office company, so ask which office will send the technician.",
            "Service charge starting at $139.95 depending on brand and appliance, non-refundable, applied toward the repair; written estimate for parts and labor.",
            "Mon–Fri 8 a.m.–5 p.m.; weekends and holidays closed",
            "https://tigermechanical.net/locations/",
        ),
        "hillside-appliance-services": (
            "Scottsdale-based, family-owned since 2004; its Chandler page lists refrigerator, freezer, and ice maker repair, says it services built-in refrigerators in Ocotillo, Fulton Ranch, and other South Chandler neighborhoods, and names Sub-Zero, Wolf, Viking, and Thermador among brands it repairs. Military and veterans save 5%.",
            "No fee amount published on the Chandler page; quote before any work; 90-day labor warranty.",
            "Mon–Fri 8 a.m.–6 p.m.; Sat 9 a.m.–2 p.m.; Sun closed",
            "https://hillsideappliancerepair.com/areas/chandler-appliance-repair-services",
        ),
        "all-city-appliance-repair": (
            "Scottsdale-area company that names Chandler in its service area and says most service calls receive same-day service. Refrigerator repair is named on its Scottsdale page. The pages we opened do not say who owns it.",
            "Service call is free with the repair (amount not published); site also advertises 10% off online booking.",
            "Not published on the pages we opened",
            "https://www.allcityappliancerepairservice.com/",
        ),
        "arizona-freeze": (
            "Owner-technician shop (you talk to the technician who does the repair); says it specializes in refrigerator repair, including ice makers and dispensers, and is EPA 608 certified for refrigerant handling. Names Chandler among the cities it serves and says to call before noon for same-day service.",
            "$100 service call, waived if you proceed with repairs; 12-month parts and labor warranty.",
            "Not published on the homepage we opened",
            "https://azfreeze.com/",
        ),
        "frost-appliance": (
            "Family-owned and in the Phoenix area since 1981; lists refrigerator repair and names Sub-Zero and Wolf among its brands. Lists Chandler under Eastern Phoenix service areas and shows ROC number 319575.",
            "No fee published on the homepage we opened.",
            "Mon–Fri 9 a.m.–5 p.m.; Sat–Sun closed",
            "https://www.frostappliancerepair.com/",
        ),
        "lux-appliance-care": (
            "North Phoenix-based, family-owned company founded in 2021; lists refrigerator and freezer repair (built-in, French door, side-by-side) and names Chandler among its service areas. Says it offers same-day service based on availability.",
            "Charges a service call fee (amount not published) that is applied to the repair cost if you go ahead.",
            "Mon–Fri 8 a.m.–6 p.m.; Sat–Sun 9 a.m.–6 p.m.",
            "https://luxappliancecare.com/",
        ),
        "appliance-care-and-repair": (
            "Family-owned company with Phoenix and Mesa offices; lists Chandler and Chandler Heights among the cities it serves, and covers refrigerator problems such as leaks, frost in the dispenser, and temperature issues. 1-year labor warranty and a “Lifetime Part” warranty on residential repairs (some exclusions).",
            "$125 dispatch (service) fee, waived if you move forward with the repair (published on its Phoenix storefront page).",
            "Office: Mon–Fri 7 a.m.–6 p.m.; Sat 8 a.m.–2 p.m.; Sun closed (contact page)",
            "https://www.appliancecareandrepair.com/appliance-repair/location/phoenix-storefront",
        ),
        "kaelric-appliance-solutions": (
            "Lists Chandler refrigerator repair with ZIP codes 85224, 85225, 85226, 85248, 85249, and 85286; says you hear what the repair costs before any work starts. Note: it says it does not take on sealed-system or refrigerant work, so ask whether your problem is one it handles.",
            "Service call fee waived with repair (amount given before your visit is confirmed); if you decline the repair, you pay only the service call fee.",
            "Mon–Fri 8 a.m.–6 p.m. Arizona time",
            "https://www.kappliancesolutions.com/service-areas",
        ),
        "united-appliances-and-air": (
            "Phoenix appliance and HVAC/refrigeration contractor (4722 E Bell Rd); lists refrigerator and freezer repair, names Chandler among its service areas, and shows ROC #348336. Also does commercial refrigeration, so confirm the job type when you call.",
            "No fee published on the homepage we opened.",
            "Listed as 24/7, every day",
            "https://unitedapplianceandair.com/",
        ),
        "valley-wide-appliance-repair": (
            "Says it has served the Valley for over 30 years; lists refrigerator repair and names Chandler and Sun Lakes in its service areas. Says it gives a written quote in person before starting work. No street address or base city on the site.",
            "$95 service call, free if you choose the company to do the repair.",
            "Mon–Fri 8 a.m.–4 p.m.; Sat–Sun closed",
            "https://www.valleywideappliancerepair.com/",
        ),
    }
    by_slug = {l["slug"]: l for l in listings_for_metro("phoenix")}
    shops = [by_slug[s] for s in checked if s in by_slug and "refrigerator" in by_slug[s].get("appliances", [])]
    if not shops:
        return

    def base(l: dict) -> str:
        return (l.get("address") or {}).get("city") or "Not published"

    based = [l for l in shops if base(l) == "Chandler"]
    rows = []
    for l in shops:
        what, fee, hours, url = checked[l["slug"]]
        rows.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">Based in {e(base(l))}</span></th>'
            f'<td><a href="{e(tel_href(l["phone"]))}">{e(l["phoneDisplay"])}</a></td>'
            f'<td>{e(what)}</td><td>{e(fee)}</td><td>{e(hours)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(accessed)}</span></td></tr>'
        )
    cards = "".join(listing_card(page, l) for l in shops)
    menmax = by_slug.get("menmax-appliance-repair")
    menmax_note = (f' <a href="{e(href(page, listing_url(menmax)))}">MENMAX Appliance Repair</a> (Peoria) is in our directory and was listed for Chandler earlier, but its own homepage tonight lists Phoenix, Scottsdale, Tempe, Peoria &amp; Surprise, and Gilbert &amp; Mesa as service areas, without Chandler, so it is not in the table; ask when you call.'
                   if menmax else "")
    chandler = href(page, "/phoenix/chandler/")
    mesa_fridge = href(page, "/phoenix/mesa/refrigerator-repair/")
    scottsdale_fridge = href(page, SCOTTSDALE_FRIDGE_PATH)
    gilbert = href(page, "/phoenix/gilbert/")
    tempe = href(page, "/phoenix/tempe/")
    phx_fridge = href(page, "/phoenix/refrigerator-repair/")
    phx_ice = href(page, "/phoenix/ice-maker-repair/")
    sz = href(page, "/best/sub-zero/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Chandler · Phoenix metro, Arizona</p>
      <h1>Refrigerator repair in Chandler, AZ</h1>
      <p class="lede">When a refrigerator quits in Chandler, the food comes first and the repair call second. This page covers the food-safety rules, how to tell whether it is your refrigerator or the power (Chandler is split between two electric companies), what Chandler’s hard water can do to an ice maker and dispenser, why a garage fridge struggles here in summer, and the {len(shops)} shops in our directory that list refrigerator repair and name Chandler on their own sites — {len(based)} of them based in Chandler — with the fees and hours each one publishes.</p>
      <p class="note">General information, not a diagnosis. If you smell burning, see sparks, or hear loud electrical buzzing, unplug the refrigerator (or switch off its breaker) and call a technician. Last checked: December 10, 2026.</p>
    </article>
    {registration_html(page, phx_metro)}
    <article class="prose">
      <h2>1. Protect the food first</h2>
      <ul>
        <li><strong>40 °F is the line.</strong> The USDA says a refrigerator should hold 40 °F or below, and food held above 40 °F for more than 2 hours should not be eaten. An appliance thermometer on a middle shelf tells you where you stand. {a("fsis", "Source: USDA FSIS")}.</li>
        <li><strong>Keep the doors shut.</strong> FoodSafety.gov says a refrigerator keeps food safe for up to 4 hours without power if the door stays closed, and a full freezer holds a safe temperature for about 48 hours (about 24 hours if half full). {a("outage", "Source: FoodSafety.gov")}.</li>
        <li><strong>When in doubt, throw it out.</strong> The FoodSafety.gov chart lists what to discard after more than 2 hours at 40 °F or above — meat, poultry, seafood, milk, soft cheeses, eggs, cooked leftovers, cut fruit — and what can usually be kept, such as hard cheeses, butter, and uncut produce. Never taste food to decide.</li>
      </ul>

      <h2>2. Is it the refrigerator or the power?</h2>
      <p>Chandler has no city electric company; two utilities serve it. The City of Chandler’s energy conservation page lists both APS and SRP as providers that residents can call with energy-use questions. {a("ch_energy", "Source: City of Chandler, energy conservation")}. Your electric bill, or the address lookup on either utility’s site, tells you which one is yours.</p>
      <ul>
        <li><strong>SRP:</strong> call (602) 236-8888, available 24 hours a day, 7 days a week; SRP’s outage map shows areas without power, customers affected, and estimated restoration times. {a("srp_out", "Source: SRP, power outages and storm safety")}.</li>
        <li><strong>APS:</strong> its Contact Us page lists an outage hotline of 602-371-3680 or 855-688-2437. {a("aps_contact", "Source: APS, Contact Us")}. If you see a downed power line, stay away and call 911.</li>
      </ul>
      <p>If only the refrigerator is dark, check that it is plugged in and that its breaker has not tripped.</p>

      <h2>3. Slow dispenser or small ice? Check the water filter first</h2>
      <p>The City of Chandler’s 2025 Drinking Water Quality Report lists total hardness of 173–288 mg/L, or 10.1–16.8 grains per gallon. {a("ch_ccr", "Source: City of Chandler 2025 Drinking Water Quality Report (PDF)")}. The city’s water quality FAQ gives a wider range for setting a softener, from 5 to 20 grains per gallon, with an average of 16.5. {a("ch_wq_faq", "Source: City of Chandler water quality FAQs")}. Hometech, a Chandler-based shop in the table below, says on its Chandler page that scale buildup in ice makers and refrigerator water lines is behind many of the repairs it makes.</p>
      <p>Whirlpool recommends replacing its refrigerator water filter every 6 months, when the indicator light comes on, or as needed, and says that depending on your usage and water quality it may need to be changed more often. {a("wp_filter2", "Source: Whirlpool, Replace Filter")}. A clogged or badly installed filter can cause thin or hollow ice, low or no ice production, odd-tasting ice or water, and slow dispensing. To test it, note the water flow, remove the filter, and dispense again: if the flow noticeably increases, the filter is clogged or installed wrong. {a("wp_filter", "Source: Whirlpool, Does the water filter need to be replaced?")}. That is a cheap thing to rule out before paying for an <a href="{e(phx_ice)}">ice maker repair</a> visit.</p>

      <h2>4. Garage or patio refrigerator in a Chandler summer</h2>
      <p>Whirlpool says its full-size refrigerators are designed for indoor household use in a location between 55 °F and 110 °F, and that operating outside that range may cause improper temperatures. {a("wp_loc", "Source: Whirlpool, proper location")}. NOAA’s 1991–2020 climate normals for Phoenix Sky Harbor, the official normals station we use across our Phoenix pages, put the average daily high at 104.2 °F in June, 106.5 °F in July, and 105.1 °F in August, with about 111 days a year at 100 °F or hotter. {a("noaa", "Source: NOAA NCEI monthly normals, Phoenix Sky Harbor (USW00023183)")}. A closed garage is not the same as outdoor air, but if a garage refrigerator struggles only on the hottest afternoons, the location may be the problem rather than a part. Your owner’s manual says whether your model is rated for a garage or covered patio; check that before paying for a repair.</p>

      <h2>5. Quick checks from Whirlpool’s “Not Cooling” page</h2>
      <p>Your model may differ, so check your owner’s manual. {a("wp_cool", "Source: Whirlpool, Not Cooling")}.</p>
      <ol>
        <li><strong>Controls:</strong> if you change them, wait at least 24 hours before adjusting again.</li>
        <li><strong>Just installed or just moved?</strong> Allow 24 hours for the freezer to reach temperature, and check that the doors seal and no packaging is in the way.</li>
        <li><strong>Air vents:</strong> do not block the vents inside with food packages.</li>
        <li><strong>Condenser coils:</strong> in a dusty home or one with pets, the coils may need cleaning as often as every other month. Unplug the refrigerator first, remove the base grille, vacuum with a soft brush, and replace the grille.</li>
        <li><strong>Big grocery run or lots of door openings?</strong> It can take several hours for the temperature to settle after adding a lot of warm food.</li>
      </ol>

      <h2>6. Built-in refrigerator? Ask before you book</h2>
      <p>If you have a built-in refrigerator, ask about it before you book. Hillside’s Chandler page says it services built-in refrigerators in Ocotillo, Fulton Ranch, and other South Chandler neighborhoods; Hometech says it repairs built-in and counter-depth models; and Frost, True Home, and Lux name built-in or premium brands such as Sub-Zero and Viking on their sites. Those are the shops’ own claims, so ask whether the technician has worked on your exact model, and call the manufacturer first if the unit is still under warranty. Our <a href="{e(sz)}">Sub-Zero page</a> lists Phoenix-area shops whose sites mention that brand.</p>

      <h2>7. Shops that list refrigerator repair and name Chandler ({len(shops)})</h2>
      <p>Every shop below is in our directory, names Chandler on its own website, and lists refrigerator repair. We re-checked each shop’s own website on December 10, 2026; fees and hours are copied from those pages and can change, so confirm by phone. Chandler-based shops are listed first. Not ranked.{menmax_note}</p>
      <div class="table-scroll">
      <table>
        <thead><tr><th scope="col">Shop</th><th scope="col">Phone</th><th scope="col">What the site says about refrigerators and Chandler</th><th scope="col">Published fee and terms</th><th scope="col">Published hours</th><th scope="col">Source</th></tr></thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
      </div>
    </article>
    <section class="section">
      <div class="grid grid-2">{cards}</div>
    </section>
    <article class="prose">
      <h2>8. Before you book</h2>
      <ul>
        <li><strong>Ask what the visit costs for your address.</strong> Shops above that publish a number include Valley Services ($129 diagnostic, waived with repair), Tiger (from $139.95, applied toward the repair), Appliance Care &amp; Repair ($125 dispatch fee, waived with repair), Arizona Freeze and AZ Major ($100 service call), and A-Quality ($85) and Valley Wide ($95). Several others say the fee is waived or applied to the repair without giving an amount. Sun Lakes and the Chandler Heights edge can be at the far end of some service areas, so ask about distance. Compare more on our <a href="{e(href(page, PHX_FEES_PATH))}">Phoenix-area service-call fees</a> page.</li>
        <li><strong>Get the quote before work starts.</strong> Several shops above say they quote the repair after the diagnosis and before any work. Ask for it in writing, with parts and labor and the warranty terms.</li>
        <li><strong>Check a license claim.</strong> Some shops publish an Arizona Registrar of Contractors (ROC) number, often because they also do HVAC work. We record it as the shop’s claim; you can confirm it in the <a href="{e(roc_search)}" rel="noopener noreferrer">ROC contractor search</a>. Our <a href="{e(href(page, "/guides/check-arizona-roc-license/"))}">Arizona ROC guide</a> walks through it.</li>
        <li><strong>If a tech says it needs refrigerant,</strong> that is sealed-system work. EPA rules require technicians who add or remove refrigerant from a household refrigerator to hold Section 608 certification (Type I or Universal), and that refrigerant can only be sold to certified technicians or their employers. {a("epa608", "EPA: Section 608 certification")}; {a("epasales", "EPA: refrigerant sales restriction")}. Some shops, such as Kaelric above, say they do not do sealed-system work at all.</li>
        <li><strong>Still under warranty?</strong> Call the manufacturer or the store you bought it from first. If the manufacturer’s authorized technician cannot come for days, ask the manufacturer what it allows in the meantime before paying an independent shop.</li>
        <li><strong>Searching “refrigerator repair Chandler AZ”?</strong> Not every result is a local shop. Our checklist for <a href="{e(href(page, LEADMILL_PATH))}">spotting a lead-generation site</a> shows what to look for before you call.</li>
      </ul>
      <p>More options: the full <a href="{e(chandler)}">Chandler directory page</a> (washers, dryers, ovens, and more), <a href="{e(href(page, CHANDLER_LAUNDRY_PATH))}">washer and dryer repair in Chandler</a>, <a href="{e(mesa_fridge)}">refrigerator repair in Mesa</a>, <a href="{e(scottsdale_fridge)}">refrigerator repair in Scottsdale</a>, <a href="{e(href(page, GILBERT_FRIDGE_PATH))}">refrigerator repair in Gilbert</a>, <a href="{e(gilbert)}">Gilbert</a>, <a href="{e(tempe)}">Tempe</a>, and <a href="{e(phx_fridge)}">refrigerator repair across the Phoenix metro</a>. Deciding whether an older refrigerator is worth fixing? See <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair or replace?</a></p>
      <p class="note">Run a Chandler-area shop that repairs refrigerators and is not here? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> or email contact@indieappliancerepair.com.</p>
    </article>
    {aff_box(page, "parts-common")}
    <article class="prose">
      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("fsis", "USDA FSIS — Refrigeration &amp; Food Safety")} (accessed {accessed})</li>
          <li>{a("outage", "FoodSafety.gov — Food Safety During Power Outage")} (accessed {accessed})</li>
          <li>{a("ch_energy", "City of Chandler — Energy Conservation (APS and SRP contacts)")}, {a("srp_out", "SRP — Power outages and storm safety")}, and {a("aps_contact", "APS — Contact Us")} (accessed {accessed})</li>
          <li>{a("ch_ccr", "City of Chandler — 2025 Drinking Water Quality Report (PDF)")} and {a("ch_wq_faq", "City of Chandler — Water quality FAQs")} (accessed {accessed})</li>
          <li>{a("wp_filter", "Whirlpool Product Help — Does the water filter need to be replaced?")} and {a("wp_filter2", "Replace Filter")} (accessed {accessed})</li>
          <li>{a("wp_loc", "Whirlpool Product Help — Proper location and environment for a refrigerator")} (accessed {accessed})</li>
          <li>{a("noaa", "NOAA NCEI — 1991–2020 monthly normals, Phoenix Sky Harbor (USW00023183), PDF")} (accessed {accessed})</li>
          <li>{a("wp_cool", "Whirlpool Product Help — Not Cooling (refrigerators)")} (accessed {accessed})</li>
          <li>{a("epa608", "U.S. EPA — Section 608 Technician Certification Requirements")} and {a("epasales", "Refrigerant Sales Restriction")} (accessed {accessed})</li>
          {"".join(f'<li><a href="{e(checked[l["slug"]][3])}" rel="noopener noreferrer">{e(l["name"])} — refrigerator services, fees, and hours</a> (accessed {accessed})</li>' for l in shops)}
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"Fridge not cooling in Chandler, AZ? Food-safety steps, SRP/APS outage check, hard-water ice maker tips, and {len(shops)} local shops with published fees and hours.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Refrigerator repair shops that serve Chandler, AZ",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": absolute_url(listing_url(l))}
            for i, l in enumerate(shops)
        ],
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "How long is food safe if my refrigerator stops cooling?",
             "acceptedAnswer": {"@type": "Answer", "text": "The USDA says food held above 40 °F for more than 2 hours should not be eaten. FoodSafety.gov says a closed refrigerator keeps food safe for up to 4 hours without power, and a full freezer about 48 hours (24 if half full). Use an appliance thermometer and keep the doors shut."}},
            {"@type": "Question", "name": "Is Chandler on SRP or APS power?",
             "acceptedAnswer": {"@type": "Answer", "text": "Both. The City of Chandler's energy conservation page lists APS and SRP as providers residents can call with energy-use questions. Check your electric bill. SRP's outage line is (602) 236-8888; APS lists an outage hotline of 602-371-3680 or 855-688-2437."}},
            {"@type": "Question", "name": "Why is my refrigerator making small ice or dispensing slowly in Chandler?",
             "acceptedAnswer": {"@type": "Answer", "text": "Check the water filter first. Whirlpool says a clogged or badly installed filter can cause thin or hollow ice, low ice production, and slow dispensing, and that filters may need changing more often than every 6 months depending on water quality. Chandler's 2025 water quality report lists total hardness of 10.1 to 16.8 grains per gallon."}},
            {"@type": "Question", "name": "What does a refrigerator service call cost in Chandler?",
             "acceptedAnswer": {"@type": "Answer", "text": "Only what shops publish: on December 10, 2026, Valley Services listed a $129 diagnostic waived with repair, Tiger a service charge starting at $139.95 applied toward the repair, Appliance Care & Repair a $125 dispatch fee waived with repair, Arizona Freeze a $100 service call waived if you proceed, AZ Major a $100 service call applied to the repair, and A-Quality an $85 service charge and Valley Wide a $95 service call. Other shops did not publish an amount on the pages we opened. Confirm by phone."}},
        ],
    })
    crumbs = [("/", "Home"), ("/phoenix/", "Phoenix"), ("/phoenix/chandler/", "Chandler"), (CHANDLER_FRIDGE_PATH, "Refrigerator repair")]
    write_page(page, layout(page, "Refrigerator Repair in Chandler, AZ: Local Shops & Fees",
                            desc, body, "phoenix", crumbs, extra_head=schema + faq))


TEMPE_FRIDGE_PATH = "/phoenix/tempe/refrigerator-repair/"


def page_tempe_fridge() -> None:
    """Phoenix city + appliance page: refrigerator repair in Tempe, AZ (shops re-checked on `accessed`)."""
    page = "phoenix/tempe/refrigerator-repair/index.html"
    accessed = "2026-12-11"
    src = {
        "fsis": "https://www.fsis.usda.gov/food-safety/safe-food-handling-and-preparation/food-safety-basics/refrigeration",
        "outage": "https://www.foodsafety.gov/food-safety-charts/food-safety-during-power-outage",
        "tp_energy": "https://www.tempe.gov/EnergyResourceHub",
        "aps_contact": "https://www.aps.com/en/Utility/Contact-Us",
        "srp_out": "https://www.srpnet.com/customer-service/safety/outages-storm",
        "tp_ccr": "https://www.tempe.gov/ccr",
        "tp_wq_faq": "https://tempe.gov/government/public-works/water/water-quality/faq-water",
        "ars1324": "https://www.azleg.gov/ars/33/01324.htm",
        "wp_filter": "https://producthelp.whirlpool.com/Refrigeration/Water_Filter_Information/Product_Assistance/Does_the_Water_Filter_Need_to_be_Replaced%3F",
        "wp_filter2": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Bottom_Freezer_Refrigerator/Control_Usage_and_Idicator_Lights/Indicator_Alerts_and_Dispenser_Control/Replace_Filter_-_Refrigerator",
        "wp_cool": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/All_Refrigerator/Operation/Temperature_Concerns/Not_Cooling",
        "wp_loc": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Product_Info/Installation_Support/What_is_the_Proper_Location_and_Environment_for_a_Refrigerator",
        "noaa": "https://www.ncei.noaa.gov/access/services/data/v1?dataTypes=MLY-TMAX-NORMAL,MLY-TMAX-AVGNDS-GRTH100&dataset=normals-monthly-1991-2020&format=pdf&stations=USW00023183",
        "epa608": "https://www.epa.gov/section608/section-608-technician-certification-requirements",
        "epasales": "https://www.epa.gov/section608/refrigerant-sales-restriction",
    }
    # General references carried over from the Chandler page (opened 2026-12-10); Tempe sources
    # and every shop below were opened on `accessed`.
    src_accessed = {k: "2026-12-10" for k in ("fsis", "outage", "aps_contact", "srp_out", "wp_filter", "wp_filter2", "wp_cool", "wp_loc", "noaa", "epa608", "epasales")}

    def acc(key: str) -> str:
        return src_accessed.get(key, accessed)

    phx_metro = next(m for m in live_metros() if m["slug"] == "phoenix")
    roc_search = phx_metro.get("licenseSearchUrl") or "https://azroc.my.site.com/AZRoc/s/contractor-search"

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    # Only shops re-checked on `accessed` on their own sites, each naming Tempe and listing
    # refrigerator repair. Tempe-based shops first. Each value: what the site says, the visit fee
    # it publishes, hours, source URL.
    checked = {
        "beyer-appliance-service": (
            "Tempe repair shop, parts counter, and used-appliance store at 2400 W Southern Ave #101 (85282); says it has been part of the community since 1992 and calls Tempe its home base. Lists refrigerators and freezers, says it offers same-day service, and works with landlords, tenants, and property managers. Shows ROC #342422.",
            "No fee published on the homepage we opened.",
            "Mon, Tue, Thu, Fri 8 a.m.–5 p.m.; Wed 9 a.m.–5 p.m.; Sat–Sun closed",
            "https://beyerapplianceservice.com/",
        ),
        "e-and-j-appliance": (
            "Family-owned Tempe shop at 5010 S Ash Ave #103 (85282); says it has served Tempe since 1982 and lists kitchen and laundry repairs, including refrigerators.",
            "No fee published on the homepage we opened; 90-day labor warranty, manufacturer warranties on parts.",
            "Mon–Thu 7:30 a.m.–5 p.m.; Fri 7:30 a.m.–4 p.m.; Sat–Sun closed",
            "https://www.ejappliance.com/",
        ),
        "hometech-appliance-repair": (
            "Owner-operated Chandler company (451 W Ranch Rd); its Tempe page says owner Joe has more than 20 years of repair experience and does every job himself, lists refrigerator problems from not cooling to leaks and frost, and names South Tempe, Lakeshore, Warner Ranch, Kiwanis Park, and The Lakes. Says hard-water scale is behind many of the repairs it makes.",
            "No fee amount on the Tempe page we opened; the site has a separate pricing page — ask what the visit includes.",
            "Mon–Sat 8 a.m.–8 p.m.; Sun emergencies only",
            "https://hometechappliancerepair.com/service-areas/tempe/",
        ),
        "jazz-appliance-repair": (
            "Family-run business based in Chandler (About Us page); lists refrigerator repair and same-day or next-day service, with a parts-and-service estimate before work begins, and offers free advice over the phone first. Its service list names Tempe and Guadalupe.",
            "Service charge for travel and diagnosis (amount not published), waived if you go ahead with the complete repair; flat-rate price plus parts; 90-day labor, 1-year parts warranty.",
            "Mon–Thu 8 a.m.–6 p.m.; Fri 8 a.m.–5 p.m.; Sat–Sun 10 a.m.–3 p.m.",
            "https://jazzappliancerepair.com/home-appliance-repair/about-us/",
        ),
        "valley-services": (
            "Mesa-based family business; its Tempe page says it sends appliance techs to homes, condos, and rentals all over Tempe, and that same-day visits are usually available. Says appliance techs work Saturday and Sunday and text when they are on the way, with a 3-hour arrival window.",
            "$129 diagnostic visit, waived if you go ahead with the repair; says a typical repair is around $250, quoted after the diagnostic; $25 off when you book online; 1-year parts and labor warranty.",
            "Appliance techs work weekends (Tempe page); main site lists appliance repair 7 days, 6 a.m.–9 p.m.",
            "https://www.azvalleyservices.com/appliance-repair-tempe-az/",
        ),
        "true-home-maintenance": (
            "Mesa HVAC and appliance company (4611 E Virginia St.); lists refrigerators, freezers, and ice makers, names Sub-Zero among brands, and says it offers same-day and 24/7 emergency appliance repair at no additional cost. Its service-area list names Tempe. Shows ROC# 284503.",
            "No diagnostic amount published on the appliance page we opened; says it gives free estimates.",
            "Not published on the appliance page (says on-call technicians 24/7)",
            "https://truehomeac.com/appliances/",
        ),
        "a-and-d-appliance-repair": (
            "Homepage says family-owned and operated in Mesa for 30+ years; lists refrigerators and names Tempe among the East Valley cities it serves. No street address published.",
            "No fee published on the homepage we opened.",
            "Not published on the homepage we opened",
            "https://ad-appliance.com/",
        ),
        "az-major-appliance": (
            "Family-owned Gilbert shop; names refrigerator repair among its specialties and Tempe among the areas it serves.",
            "$100 service call, applied toward the cost of repairs and parts.",
            "Primarily Mon–Fri 9 a.m.–4 p.m., by appointment",
            "https://azmajor.com/",
        ),
        "a-quality-refrigeration": (
            "Gilbert company (835 W. Warner Rd.; also HVAC) that lists refrigerator and freezer repair; Tempe is on its South-East Valley list.",
            "$85 service charge (pricing page); 30-day labor warranty on service calls.",
            "Mon–Fri 8 a.m.–5 p.m.; Sat emergency repairs only, upon availability; Sun closed",
            "https://www.aqualityrefrigeration.com/pricing",
        ),
        "rhino-appliance-repair": (
            "Gilbert shop; lists refrigerator, freezer, and ice maker repair and names Tempe among its East Valley areas; says usually same-day service and a diagnosis and parts estimate.",
            "No fee amount published; homepage lists a 90-day labor, 1-year parts warranty.",
            "Mon–Fri 7 a.m.–7 p.m.; Sat 8 a.m.–1 p.m.; Sun closed",
            "https://rhinoappliancerepair.com/",
        ),
        "tiger-appliance-repair": (
            "Family-owned company with several Maricopa County offices; its locations page lists Tempe under the Gilbert office (1330 West Boxwood Ave, (480) 275-7872), says it is factory authorized for leading brands (its claim), and says to call before noon to request same-day service. Shows ROC# 299148. Ask which office will send the technician.",
            "No fee amount on the locations page we opened; ask about the service charge.",
            "Mon–Fri 8 a.m.–5 p.m.; weekends and holidays closed",
            "https://tigermechanical.net/locations/",
        ),
        "hillside-appliance-services": (
            "Scottsdale-based, family-owned company (10975 E Mary Katherine Dr); its Tempe page lists refrigerator, freezer, and ice maker repair, says it repairs built-in and premium appliances from The Lakes to Warner Ranch and South Tempe, and offers same-day visits when available.",
            "No fee amount published on the Tempe page; quote before any work; 90-day labor warranty.",
            "Mon–Fri 8 a.m.–6 p.m.; Sat 9 a.m.–2 p.m.; Sun closed",
            "https://hillsideappliancerepair.com/areas/tempe-appliance-repair-services/",
        ),
        "all-city-appliance-repair": (
            "Scottsdale-area company that names Tempe in its service area and says most service calls receive same-day service. The pages we opened do not say who owns it.",
            "Service call is free with the repair (amount not published); site also advertises 10% off online booking.",
            "Not published on the pages we opened",
            "https://www.allcityappliancerepairservice.com/",
        ),
        "arizona-freeze": (
            "Owner-technician shop (you talk to the technician who does the repair); says it specializes in refrigerator repair, including ice makers and dispensers, and names Tempe among the cities it serves. Says to call before noon for same-day service.",
            "$100 service call, waived if you proceed with repairs.",
            "Not published on the homepage we opened",
            "https://azfreeze.com/",
        ),
        "frost-appliance": (
            "Family-owned and in the Phoenix area since 1981; lists refrigerator repair and names Sub-Zero and Wolf among its brands. Lists Tempe among its service areas and shows ROC number 319575.",
            "No fee published on the homepage we opened.",
            "Mon–Fri 9 a.m.–5 p.m.; Sat–Sun closed",
            "https://www.frostappliancerepair.com/",
        ),
        "lux-appliance-care": (
            "North Phoenix-based, family-owned company; lists refrigerator and freezer repair (built-in, French door, side-by-side) and names Tempe among its service areas. Says it strives to offer same-day service based on availability and gives an upfront estimate before starting.",
            "Charges a service call fee (amount not published) that is applied to the repair cost if you go ahead.",
            "Mon–Fri 8 a.m.–6 p.m.; Sat–Sun 9 a.m.–6 p.m.",
            "https://luxappliancecare.com/",
        ),
        "appliance-care-and-repair": (
            "Family-owned company with Phoenix and Mesa offices; lists Tempe among the cities it dispatches to and covers refrigerators that cannot stay cold.",
            "$125 dispatch (service) fee, waived if you move forward with the repair (published on its Phoenix storefront page).",
            "Mon–Fri 7 a.m.–6 p.m.; Sat 8 a.m.–2 p.m.; Sun closed",
            "https://www.appliancecareandrepair.com/appliance-repair/location/phoenix-storefront",
        ),
        "appliance-works": (
            "Arizona multi-office company (main office in Phoenix, plus Tucson and Prescott-area numbers) with a Tempe page that calls it a family owned and operated Tempe appliance repair company and lists fridges among the appliances it works on. Shows ROC #323128. Ask which office and technician will come.",
            "No fee published on the Tempe page we opened.",
            "Not published on the Tempe page we opened",
            "https://applianceworksaz.com/tempe-appliance-repair/",
        ),
        "kaelric-appliance-solutions": (
            "Lists Tempe appliance repair with ZIP codes 85281, 85282, 85283, 85284, and 85288, and lists refrigerators among its repairs. Says the team calls to go over the fee before booking and the technician tells you what the repair will cost after the diagnosis. Also has programs for rental portfolios and property managers.",
            "Fee explained by phone before your visit is confirmed (amount not published on the page we opened).",
            "Mon–Fri 8 a.m.–6 p.m. Arizona time",
            "https://www.kappliancesolutions.com/service-areas",
        ),
        "valley-wide-appliance-repair": (
            "Lists refrigerator repair and names Tempe in its service areas. No street address or base city on the site.",
            "$95 service call, free if you choose the company to do the repair.",
            "Mon–Fri 8 a.m.–4 p.m.; Sat–Sun closed",
            "https://www.valleywideappliancerepair.com/",
        ),
        "robbys-appliance-repair": (
            "Owner-operated Phoenix business (ZIP 85024) that lists refrigerator and freezer repair and names Tempe among the areas it serves; says same-day appointments are often available.",
            "$75 service fee, waived if you get the repair done.",
            "Mon–Fri 8 a.m.–5 p.m.; Sat–Sun 9 a.m.–2 p.m.",
            "https://www.robbysappliancerepair.com/",
        ),
        "promaster-az": (
            "Phoenix company whose Phoenix page lists refrigerator and freezer repair and says that near Phoenix it also covers Tempe; says same-day service when you call by 4 p.m.",
            "Diagnostic visit $55–125, which it says comes off your repair bill.",
            "Mon–Sat 9 a.m.–6 p.m.",
            "https://promasteraz.com/phoenix-appliance-repair/",
        ),
        "menmax-appliance-repair": (
            "Peoria-based company (85382) whose homepage lists refrigerators and names Tempe among its service areas. Also sells monthly memberships; you do not need one to book a repair.",
            "No standalone service-call amount on the homepage we opened (membership plans list free diagnostics for members).",
            "Office Mon–Fri 7 a.m.–7 p.m.; Sat–Sun 8 a.m.–6 p.m.",
            "https://menmaxrepair.com/",
        ),
    }
    by_slug = {l["slug"]: l for l in listings_for_metro("phoenix")}
    shops = [by_slug[s] for s in checked if s in by_slug and "refrigerator" in by_slug[s].get("appliances", [])]
    if not shops:
        return

    def base(l: dict) -> str:
        return (l.get("address") or {}).get("city") or "Not published"

    based = [l for l in shops if base(l) == "Tempe"]
    rows = []
    for l in shops:
        what, fee, hours, url = checked[l["slug"]]
        rows.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">Based in {e(base(l))}</span></th>'
            f'<td><a href="{e(tel_href(l["phone"]))}">{e(l["phoneDisplay"])}</a></td>'
            f'<td>{e(what)}</td><td>{e(fee)}</td><td>{e(hours)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(accessed)}</span></td></tr>'
        )
    cards = "".join(listing_card(page, l) for l in shops)
    tempe = href(page, "/phoenix/tempe/")
    mesa_fridge = href(page, "/phoenix/mesa/refrigerator-repair/")
    scottsdale_fridge = href(page, SCOTTSDALE_FRIDGE_PATH)
    chandler_fridge = href(page, CHANDLER_FRIDGE_PATH)
    phx_fridge = href(page, "/phoenix/refrigerator-repair/")
    phx_ice = href(page, "/phoenix/ice-maker-repair/")
    sz = href(page, "/best/sub-zero/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Tempe · Phoenix metro, Arizona</p>
      <h1>Refrigerator repair in Tempe, AZ</h1>
      <p class="lede">When a refrigerator quits in Tempe, protect the food first and book the repair second. This page covers the food-safety rules, how to tell whether it is the refrigerator or the power (Tempe homes can be on SRP or APS), what to do first if you rent, what Tempe’s hard water can do to an ice maker and dispenser, why a garage fridge struggles in summer, and the {len(shops)} shops in our directory that list refrigerator repair and name Tempe on their own sites — {len(based)} of them based in Tempe — with the fees and hours each one publishes.</p>
      <p class="note">General information, not a diagnosis. If you smell burning, see sparks, or hear loud electrical buzzing, unplug the refrigerator (or switch off its breaker) and call a technician. Last checked: December 11, 2026.</p>
    </article>
    {registration_html(page, phx_metro)}
    <article class="prose">
      <h2>1. Protect the food first</h2>
      <ul>
        <li><strong>40 °F is the line.</strong> The USDA says a refrigerator should hold 40 °F or below, and food held above 40 °F for more than 2 hours should not be eaten. An appliance thermometer on a middle shelf tells you where you stand. {a("fsis", "Source: USDA FSIS")}.</li>
        <li><strong>Keep the doors shut.</strong> FoodSafety.gov says a refrigerator keeps food safe for up to 4 hours without power if the door stays closed, and a full freezer holds a safe temperature for about 48 hours (about 24 hours if half full). {a("outage", "Source: FoodSafety.gov")}.</li>
        <li><strong>When in doubt, throw it out.</strong> The FoodSafety.gov chart lists what to discard after more than 2 hours at 40 °F or above — meat, poultry, seafood, milk, soft cheeses, eggs, cooked leftovers, cut fruit — and what can usually be kept, such as hard cheeses, butter, and uncut produce. Never taste food to decide.</li>
      </ul>

      <h2>2. Is it the refrigerator or the power?</h2>
      <p>Tempe does not run its own electric company. The City of Tempe’s Energy Resource Hub lists utility-assistance programs for both SRP and APS customers and links power-outage information for each utility, so check your electric bill to see which one serves your address. {a("tp_energy", "Source: City of Tempe, Energy Resource Hub")}.</p>
      <ul>
        <li><strong>SRP:</strong> call (602) 236-8888, available 24 hours a day, 7 days a week; SRP’s outage map shows areas without power, customers affected, and estimated restoration times. {a("srp_out", "Source: SRP, power outages and storm safety")}.</li>
        <li><strong>APS:</strong> its Contact Us page lists an outage hotline of 602-371-3680 or 855-688-2437. {a("aps_contact", "Source: APS, Contact Us")}. If you see a downed power line, stay away and call 911.</li>
      </ul>
      <p>If only the refrigerator is dark, check that it is plugged in and that its breaker has not tripped.</p>

      <h2>3. Renting in Tempe? Call the landlord first</h2>
      <p>If the refrigerator came with your apartment or rental house, tell your landlord or property manager before you book a shop. Arizona’s landlord-tenant law says a landlord must maintain in good and safe working order the appliances the landlord supplied or is required to supply. {a("ars1324", "Source: A.R.S. 33-1324")}. Check your lease for how to report a repair, and get approval in writing if you are told to hire someone yourself. Several shops below say they work with landlords and property managers, including Beyer and Kaelric; Valley Services says it goes to homes, condos, and rentals all over Tempe.</p>

      <h2>4. Slow dispenser or small ice? Check the water filter first</h2>
      <p>The City of Tempe’s 2025 Consumer Confidence and Water Quality Report lists hardness averaging 211 ppm, or 12.3 grains per gallon, with a range of 177–557 ppm (10.4–32.6 grains per gallon). {a("tp_ccr", "Source: City of Tempe 2025 Water Quality Report")}. The city’s water FAQ says the Verde River supply is higher in hardness and that the blend changes seasonally; to get grains per gallon for a softener or dishwasher setting, divide the mg/L value by 17.1. {a("tp_wq_faq", "Source: City of Tempe water FAQ")}. Hometech says on its Tempe page that scale buildup in ice makers and refrigerator water lines is behind many of the repairs it makes.</p>
      <p>Whirlpool recommends replacing its refrigerator water filter every 6 months, when the indicator light comes on, or as needed, and says that depending on your usage and water quality it may need to be changed more often. {a("wp_filter2", "Source: Whirlpool, Replace Filter")}. A clogged or badly installed filter can cause thin or hollow ice, low or no ice production, odd-tasting ice or water, and slow dispensing. To test it, note the water flow, remove the filter, and dispense again: if the flow noticeably increases, the filter is clogged or installed wrong. {a("wp_filter", "Source: Whirlpool, Does the water filter need to be replaced?")}. That is a cheap thing to rule out before paying for an <a href="{e(phx_ice)}">ice maker repair</a> visit.</p>

      <h2>5. Garage or patio refrigerator in a Tempe summer</h2>
      <p>Whirlpool says its full-size refrigerators are designed for indoor household use in a location between 55 °F and 110 °F, and that operating outside that range may cause improper temperatures. {a("wp_loc", "Source: Whirlpool, proper location")}. NOAA’s 1991–2020 climate normals for Phoenix Sky Harbor — the official normals station we use across our Phoenix pages, a few miles west of Tempe — put the average daily high at 104.2 °F in June, 106.5 °F in July, and 105.1 °F in August, with about 111 days a year at 100 °F or hotter. {a("noaa", "Source: NOAA NCEI monthly normals, Phoenix Sky Harbor (USW00023183)")}. A closed garage is not the same as outdoor air, but if a garage refrigerator struggles only on the hottest afternoons, the location may be the problem rather than a part. Your owner’s manual says whether your model is rated for a garage or covered patio; check that before paying for a repair.</p>

      <h2>6. Quick checks from Whirlpool’s “Not Cooling” page</h2>
      <p>Your model may differ, so check your owner’s manual. {a("wp_cool", "Source: Whirlpool, Not Cooling")}.</p>
      <ol>
        <li><strong>Controls:</strong> if you change them, wait at least 24 hours before adjusting again.</li>
        <li><strong>Just installed or just moved?</strong> Allow 24 hours for the freezer to reach temperature, and check that the doors seal and no packaging is in the way.</li>
        <li><strong>Air vents:</strong> do not block the vents inside with food packages.</li>
        <li><strong>Condenser coils:</strong> in a dusty home or one with pets, the coils may need cleaning as often as every other month. Unplug the refrigerator first, remove the base grille, vacuum with a soft brush, and replace the grille.</li>
        <li><strong>Big grocery run or lots of door openings?</strong> It can take several hours for the temperature to settle after adding a lot of warm food.</li>
      </ol>

      <h2>7. Shops that list refrigerator repair and name Tempe ({len(shops)})</h2>
      <p>Every shop below is in our directory, names Tempe on its own website, and lists refrigerator repair. We re-checked each shop’s own website on December 11, 2026; fees and hours are copied from those pages and can change, so confirm by phone. Tempe-based shops are listed first. Not ranked. Built-in refrigerator? Hillside’s Tempe page says it repairs built-in and premium appliances, and Frost and True Home name Sub-Zero; see our <a href="{e(sz)}">Sub-Zero page</a> and ask about your exact model.</p>
      <div class="table-scroll">
      <table>
        <thead><tr><th scope="col">Shop</th><th scope="col">Phone</th><th scope="col">What the site says about refrigerators and Tempe</th><th scope="col">Published fee and terms</th><th scope="col">Published hours</th><th scope="col">Source</th></tr></thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
      </div>
    </article>
    <section class="section">
      <div class="grid grid-2">{cards}</div>
    </section>
    <article class="prose">
      <h2>8. Before you book</h2>
      <ul>
        <li><strong>Ask what the visit costs for your address.</strong> Shops above that publish a number include Valley Services ($129 diagnostic, waived with repair), Appliance Care &amp; Repair ($125 dispatch fee, waived with repair), Arizona Freeze and AZ Major ($100 service call), A-Quality ($85) and Valley Wide ($95), Robby’s ($75, waived with repair), and ProMaster ($55–125 diagnostic, credited to the repair). Several others say the fee is waived or applied to the repair without giving an amount. Compare more on our <a href="{e(href(page, PHX_FEES_PATH))}">Phoenix-area service-call fees</a> page.</li>
        <li><strong>Get the quote before work starts.</strong> Several shops above say they quote the repair after the diagnosis and before any work. Ask for it in writing, with parts and labor and the warranty terms.</li>
        <li><strong>Check a license claim.</strong> Some shops publish an Arizona Registrar of Contractors (ROC) number, often because they also do HVAC work. We record it as the shop’s claim; you can confirm it in the <a href="{e(roc_search)}" rel="noopener noreferrer">ROC contractor search</a>. Our <a href="{e(href(page, "/guides/check-arizona-roc-license/"))}">Arizona ROC guide</a> walks through it.</li>
        <li><strong>If a tech says it needs refrigerant,</strong> that is sealed-system work. EPA rules require technicians who add or remove refrigerant from a household refrigerator to hold Section 608 certification (Type I or Universal), and that refrigerant can only be sold to certified technicians or their employers. {a("epa608", "EPA: Section 608 certification")}; {a("epasales", "EPA: refrigerant sales restriction")}. Ask whether the shop does sealed-system work before you book.</li>
        <li><strong>Still under warranty?</strong> Call the manufacturer or the store you bought it from first. If the manufacturer’s authorized technician cannot come for days, ask the manufacturer what it allows in the meantime before paying an independent shop.</li>
        <li><strong>Searching “refrigerator repair Tempe AZ”?</strong> Not every result is a local shop. Our checklist for <a href="{e(href(page, LEADMILL_PATH))}">spotting a lead-generation site</a> shows what to look for before you call.</li>
      </ul>
      <p>More options: the full <a href="{e(tempe)}">Tempe directory page</a> (washers, dryers, dishwashers, and more), <a href="{e(chandler_fridge)}">refrigerator repair in Chandler</a>, <a href="{e(mesa_fridge)}">refrigerator repair in Mesa</a>, <a href="{e(scottsdale_fridge)}">refrigerator repair in Scottsdale</a>, <a href="{e(href(page, GILBERT_FRIDGE_PATH))}">refrigerator repair in Gilbert</a>, and <a href="{e(phx_fridge)}">refrigerator repair across the Phoenix metro</a>. Deciding whether an older refrigerator is worth fixing? See <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair or replace?</a></p>
      <p class="note">Run a Tempe-area shop that repairs refrigerators and is not here? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> or email contact@indieappliancerepair.com.</p>
    </article>
    {aff_box(page, "parts-common")}
    <article class="prose">
      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("fsis", "USDA FSIS — Refrigeration &amp; Food Safety")} (accessed {acc("fsis")})</li>
          <li>{a("outage", "FoodSafety.gov — Food Safety During Power Outage")} (accessed {acc("outage")})</li>
          <li>{a("tp_energy", "City of Tempe — Energy Resource Hub (SRP and APS programs and outage links)")} (accessed {acc("tp_energy")}); {a("srp_out", "SRP — Power outages and storm safety")} and {a("aps_contact", "APS — Contact Us")} (accessed {acc("srp_out")})</li>
          <li>{a("ars1324", "Arizona Revised Statutes 33-1324 — Landlord to maintain fit premises")} (accessed {acc("ars1324")})</li>
          <li>{a("tp_ccr", "City of Tempe — 2025 Consumer Confidence and Water Quality Report")} and {a("tp_wq_faq", "City of Tempe — Water FAQ")} (accessed {acc("tp_ccr")})</li>
          <li>{a("wp_filter", "Whirlpool Product Help — Does the water filter need to be replaced?")} and {a("wp_filter2", "Replace Filter")} (accessed {acc("wp_filter")})</li>
          <li>{a("wp_loc", "Whirlpool Product Help — Proper location and environment for a refrigerator")} (accessed {acc("wp_loc")})</li>
          <li>{a("noaa", "NOAA NCEI — 1991–2020 monthly normals, Phoenix Sky Harbor (USW00023183), PDF")} (accessed {acc("noaa")})</li>
          <li>{a("wp_cool", "Whirlpool Product Help — Not Cooling (refrigerators)")} (accessed {acc("wp_cool")})</li>
          <li>{a("epa608", "U.S. EPA — Section 608 Technician Certification Requirements")} and {a("epasales", "Refrigerant Sales Restriction")} (accessed {acc("epa608")})</li>
          {"".join(f'<li><a href="{e(checked[l["slug"]][3])}" rel="noopener noreferrer">{e(l["name"])} — refrigerator services, Tempe service area, fees, and hours</a> (accessed {accessed})</li>' for l in shops)}
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"Fridge not cooling in Tempe, AZ? Food-safety steps, SRP/APS outage check, renter tips, hard-water ice maker fixes, and {len(shops)} local shops with published fees.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Refrigerator repair shops that serve Tempe, AZ",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": absolute_url(listing_url(l))}
            for i, l in enumerate(shops)
        ],
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "How long is food safe if my refrigerator stops cooling?",
             "acceptedAnswer": {"@type": "Answer", "text": "The USDA says food held above 40 °F for more than 2 hours should not be eaten. FoodSafety.gov says a closed refrigerator keeps food safe for up to 4 hours without power, and a full freezer about 48 hours (24 if half full). Use an appliance thermometer and keep the doors shut."}},
            {"@type": "Question", "name": "Is Tempe on SRP or APS power?",
             "acceptedAnswer": {"@type": "Answer", "text": "It depends on your address. The City of Tempe's Energy Resource Hub lists programs and outage information for both SRP and APS customers. Check your electric bill. SRP's outage line is (602) 236-8888; APS lists an outage hotline of 602-371-3680 or 855-688-2437."}},
            {"@type": "Question", "name": "My rental's refrigerator broke in Tempe. Who pays for the repair?",
             "acceptedAnswer": {"@type": "Answer", "text": "Tell your landlord or property manager first. Arizona law (A.R.S. 33-1324) says a landlord must maintain in good and safe working order the appliances the landlord supplied or is required to supply. Check your lease and get approval in writing before hiring a shop yourself."}},
            {"@type": "Question", "name": "What does a refrigerator service call cost in Tempe?",
             "acceptedAnswer": {"@type": "Answer", "text": "Only what shops publish: on December 11, 2026, Valley Services listed a $129 diagnostic waived with repair, Appliance Care & Repair a $125 dispatch fee waived with repair, Arizona Freeze and AZ Major a $100 service call, A-Quality $85 and Valley Wide $95, Robby's $75 waived with repair, and ProMaster a $55–125 diagnostic credited to the repair. Other shops did not publish an amount on the pages we opened. Confirm by phone."}},
        ],
    })
    crumbs = [("/", "Home"), ("/phoenix/", "Phoenix"), ("/phoenix/tempe/", "Tempe"), (TEMPE_FRIDGE_PATH, "Refrigerator repair")]
    write_page(page, layout(page, "Refrigerator Repair in Tempe, AZ: Local Shops & Fees",
                            desc, body, "phoenix", crumbs, extra_head=schema + faq))


GILBERT_FRIDGE_PATH = "/phoenix/gilbert/refrigerator-repair/"


def page_gilbert_fridge() -> None:
    """Phoenix city + appliance page: refrigerator repair in Gilbert, AZ (shops re-checked on `accessed`)."""
    page = "phoenix/gilbert/refrigerator-repair/index.html"
    accessed = "2026-12-13"
    src = {
        "fsis": "https://www.fsis.usda.gov/food-safety/safe-food-handling-and-preparation/food-safety-basics/refrigeration",
        "outage": "https://www.foodsafety.gov/food-safety-charts/food-safety-during-power-outage",
        "gb_outage": "https://www.gilbertaz.gov/departments/emergency-management/hazards-emergency-situations/power-outage",
        "gb_util": "https://www.gilbertaz.gov/residents/utilities",
        "srp_out": "https://www.srpnet.com/customer-service/safety/outages-storm",
        "gb_ccr": "https://www.gilbertaz.gov/home/showpublisheddocument/54483",
        "gb_reports": "https://www.gilbertaz.gov/departments/public-works/water/reports",
        "wp_filter": "https://producthelp.whirlpool.com/Refrigeration/Water_Filter_Information/Product_Assistance/Does_the_Water_Filter_Need_to_be_Replaced%3F",
        "wp_filter2": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Bottom_Freezer_Refrigerator/Control_Usage_and_Idicator_Lights/Indicator_Alerts_and_Dispenser_Control/Replace_Filter_-_Refrigerator",
        "wp_cool": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/All_Refrigerator/Operation/Temperature_Concerns/Not_Cooling",
        "wp_loc": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Product_Info/Installation_Support/What_is_the_Proper_Location_and_Environment_for_a_Refrigerator",
        "noaa": "https://www.ncei.noaa.gov/access/services/data/v1?dataTypes=MLY-TMAX-NORMAL,MLY-TMAX-AVGNDS-GRTH100&dataset=normals-monthly-1991-2020&format=pdf&stations=USW00023183",
        "epa608": "https://www.epa.gov/section608/section-608-technician-certification-requirements",
        "epasales": "https://www.epa.gov/section608/refrigerant-sales-restriction",
        "kael_fridge": "https://www.kappliancesolutions.com/refrigerator-repair/gilbert",
        "acr_g": "https://www.appliancecareandrepair.com/gilbert-appliance-repair",
        "pro_g": "https://promasteraz.com/gilbert-appliance-repair/",
    }
    # General references carried over from the Chandler page (opened 2026-12-10); Gilbert sources
    # and every shop below were opened on `accessed`.
    src_accessed = {k: "2026-12-10" for k in ("fsis", "outage", "srp_out", "wp_filter", "wp_filter2", "wp_cool", "wp_loc", "noaa", "epa608", "epasales")}

    def acc(key: str) -> str:
        return src_accessed.get(key, accessed)

    phx_metro = next(m for m in live_metros() if m["slug"] == "phoenix")
    roc_search = phx_metro.get("licenseSearchUrl") or "https://azroc.my.site.com/AZRoc/s/contractor-search"

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    # Only shops re-checked on `accessed` on their own sites, each naming Gilbert and listing
    # refrigerator repair. Gilbert-based shops first. Each value: what the site says, the visit fee
    # it publishes, hours, source URL.
    checked = {
        "az-major-appliance": (
            "Family-owned shop that says it is based in Gilbert; names refrigerators among the appliances it repairs and Gilbert, Queen Creek, San Tan, Chandler, and other East Valley towns among the areas it serves.",
            "$100 service call, applied toward the cost of repairs and parts.",
            "Primarily Mon–Fri 9 a.m.–4 p.m., by appointment",
            "https://azmajor.com/",
        ),
        "a-quality-refrigeration": (
            "Gilbert company (835 W. Warner Rd.; also does HVAC) that lists refrigerator and freezer repair; Gilbert is on its South-East Valley list.",
            "$85 service charge (pricing page); 30-day labor warranty on service calls.",
            "Mon–Fri 8 a.m.–5 p.m.; Sat emergency repairs only, upon availability; Sun closed",
            "https://www.aqualityrefrigeration.com/pricing",
        ),
        "rhino-appliance-repair": (
            "Shop whose homepage headline says it does appliance repair every day in Gilbert, Arizona; lists refrigerator repair and names Gilbert, Chandler, Queen Creek, Tempe, Mesa, Ahwatukee, and Sun Lakes. Says usually same-day service and a diagnosis and parts estimate. No street address on the site.",
            "No fee amount published; homepage lists a 90-day labor, 1-year parts warranty.",
            "Mon–Fri 7 a.m.–7 p.m.; Sat 8 a.m.–1 p.m.; Sun closed",
            "https://rhinoappliancerepair.com/",
        ),
        "jims-place-specialty-appliances": (
            "Locally owned Gilbert shop (2376 E Willis Rd, 85297; founder and owner Kyle Collier). Its repair page lists refrigerators and freezers among the major and high-end appliances it works on; also does installs and dryer vent cleaning.",
            "No fee published on the pages we opened; 90-day parts and labor warranty.",
            "Mon–Fri 9 a.m.–5 p.m.",
            "https://jimsplaceappliance.com/appliance-repair/",
        ),
        "tiger-appliance-repair": (
            "Family-owned company with several Arizona offices; its locations page lists a Gilbert office (1330 West Boxwood Ave, Ste 1, (480) 275-7872), says it is factory authorized for leading brands (its claim), and says to call before noon to request same-day service. Shows ROC# 299148. The phone in our listing is its Peoria office; Gilbert callers can use the Gilbert number.",
            "No fee amount on the locations page we opened; ask about the service charge.",
            "Not published on the locations page we opened",
            "https://tigermechanical.net/locations/",
        ),
        "hometech-appliance-repair": (
            "Owner-operated Chandler company; its Gilbert page says owner Joe does the work, lists refrigerators, and names Val Vista Lakes, Power Ranch, Agritopia, Seville, and Morrison Ranch. Says hard-water scale in ice makers and refrigerator water lines is behind many of the repairs it makes.",
            "No fee amount on the Gilbert page we opened; the site has a separate pricing page — ask what the visit includes.",
            "Mon–Sat 8 a.m.–8 p.m.",
            "https://hometechappliancerepair.com/service-areas/gilbert/",
        ),
        "jazz-appliance-repair": (
            "Family-run business based in Chandler (About Us page); lists refrigerator repair, same-day or next-day service, and a parts-and-service estimate before work begins, and offers free advice over the phone first. Its service list names Gilbert.",
            "Service charge for travel and diagnosis (amount not published), waived if you go ahead with the complete repair; flat-rate price plus parts; 90-day labor, 1-year parts warranty.",
            "Mon–Thu 8 a.m.–6 p.m.; Fri 8 a.m.–5 p.m.; Sat–Sun 10 a.m.–3 p.m.",
            "https://jazzappliancerepair.com/home-appliance-repair/about-us/",
        ),
        "valley-services": (
            "Mesa-based business that says it has been family owned since 1976; its Gilbert page lists refrigerator repair, names neighborhoods from the Heritage District to Seville and San Tan Ranch, and says most Gilbert calls get a same-day or next-day visit. Gilbert / East Valley line (480) 649-0000. Shows ROC #081753 and #081733.",
            "Gilbert page says the diagnostic fee is waived with repair but gives no amount (its Tempe page lists $129); 1-year parts and labor warranty; $25 off when you book online.",
            "Main site lists appliance repair 7 days, 6 a.m.–9 p.m.",
            "https://www.azvalleyservices.com/appliance-repair-gilbert-az/",
        ),
        "true-home-maintenance": (
            "Mesa HVAC and appliance company (4611 E Virginia St.); lists refrigerators, freezers, and ice makers, names Sub-Zero among brands, and says it offers same-day service across Mesa, Chandler, Gilbert, and the East Valley, plus 24/7 emergency repair at no additional cost. Shows ROC# 284503.",
            "No diagnostic amount published on the appliance page we opened; says it gives free estimates.",
            "Not published on the appliance page (says 24/7 emergency service)",
            "https://truehomeac.com/appliances/",
        ),
        "a-and-d-appliance-repair": (
            "Homepage says family-owned and operated in Mesa for 30+ years; lists refrigerators and names Gilbert among the East Valley cities it serves. No street address published.",
            "No fee published on the homepage we opened.",
            "Not published on the homepage we opened",
            "https://ad-appliance.com/",
        ),
        "beyer-appliance-service": (
            "Tempe repair shop, parts counter, and used-appliance store (2400 W Southern Ave #101); lists refrigerators, says it offers same-day service, and names Gilbert among the cities it serves.",
            "No fee published on the homepage we opened.",
            "Mon, Tue, Thu, Fri 8 a.m.–5 p.m.; Wed 9 a.m.–5 p.m.; Sat–Sun closed",
            "https://beyerapplianceservice.com/",
        ),
        "e-and-j-appliance": (
            "Family-owned Tempe shop (5010 S Ash Ave #103) that says it has served Tempe since 1982; lists refrigerators and puts Gilbert first on its serving-area list.",
            "Service call and diagnosis fee waived with repair (amount not published); 90-day labor warranty, manufacturer warranties on parts.",
            "Mon–Thu 7:30 a.m.–5 p.m.; Fri 7:30 a.m.–4 p.m.; Sat–Sun closed",
            "https://www.ejappliance.com/",
        ),
        "hillside-appliance-services": (
            "Scottsdale-based, family-owned company; its Gilbert page lists refrigerator, freezer, and ice maker repair, says its technicians are in Gilbert every week, mentions premium refrigerators in Val Vista Lakes, Seville, and Morrison Ranch, and offers same-day visits when its schedule allows.",
            "No fee amount on the Gilbert page; quote before any work; 90-day labor warranty.",
            "Mon–Fri 8 a.m.–6 p.m.; Sat 9 a.m.–2 p.m.; Sun closed",
            "https://hillsideappliancerepair.com/areas/gilbert-appliance-repair-service/",
        ),
        "all-city-appliance-repair": (
            "Scottsdale-area company that names Gilbert in its service area and says most service calls receive same-day service. The pages we opened do not say who owns it.",
            "Service call is free with the repair (amount not published); site also advertises 10% off online booking.",
            "Not published on the pages we opened",
            "https://www.allcityappliancerepairservice.com/",
        ),
        "arizona-freeze": (
            "Owner-operator shop (you talk to the technician, not a call center); says it specializes in refrigerator repair, including ice makers, and names Gilbert among the cities it serves. Says it is EPA 608 certified.",
            "$100 service call, waived if you proceed with repairs.",
            "Not published on the homepage we opened",
            "https://azfreeze.com/",
        ),
        "frost-appliance": (
            "Family-owned and serving the Phoenix area since 1981; lists refrigerator repair, names Sub-Zero and Wolf among its brands, and lists Gilbert among its service areas. Shows ROC number 319575.",
            "No fee published on the homepage we opened.",
            "Mon–Fri 9 a.m.–5 p.m.; Sat–Sun closed",
            "https://www.frostappliancerepair.com/",
        ),
        "lux-appliance-care": (
            "North Phoenix company; lists refrigerator and freezer repair (built-in, French door, side-by-side) and names Gilbert among its service areas.",
            "Charges a service call fee (amount not published) that is applied to the repair cost if you go ahead.",
            "Mon–Fri 8 a.m.–6 p.m.; Sat–Sun 9 a.m.–6 p.m.",
            "https://luxappliancecare.com/",
        ),
        "appliance-care-and-repair": (
            "Company with Phoenix offices; its Gilbert page says it started its Gilbert business in 2021, lists refrigerators that will not cool and ice makers among common Gilbert calls, and says it offers a lifetime warranty on its work (its terms are on its guarantees page).",
            "$125 dispatch (service) fee, waived if you move forward with the repair (Phoenix storefront page).",
            "Mon–Fri 7 a.m.–6 p.m.; Sat 8 a.m.–2 p.m. (storefront page)",
            "https://www.appliancecareandrepair.com/gilbert-appliance-repair",
        ),
        "appliance-works": (
            "Arizona multi-office company (main shop and office in Central Phoenix) whose Gilbert page says it has technicians who live and work in Gilbert and calls it a family owned and operated Gilbert appliance repair company. Its homepage shows ROC #323128.",
            "No fee published on the Gilbert page we opened.",
            "Not published on the Gilbert page we opened",
            "https://applianceworksaz.com/gilbert-appliance-repair/",
        ),
        "kaelric-appliance-solutions": (
            "Has a Gilbert refrigerator page; takes requests in six Gilbert ZIP codes (85233, 85234, 85295, 85296, 85297, 85298) and says sealed-system work, including the compressor and refrigerant, is outside what it repairs. Says you see the repair cost, then decide.",
            "Service call fee waived with repair (amount not published on the page we opened).",
            "Mon–Fri 8 a.m.–6 p.m. Arizona time",
            "https://www.kappliancesolutions.com/refrigerator-repair/gilbert",
        ),
        "valley-wide-appliance-repair": (
            "Says it has served the Valley for over 30 years; lists refrigerator repair and names Gilbert in its service areas. No street address or base city on the site.",
            "$95 service call, free if you choose the company to do the repair.",
            "Mon–Fri 8 a.m.–4 p.m.",
            "https://www.valleywideappliancerepair.com/",
        ),
        "robbys-appliance-repair": (
            "Owner-operated Phoenix business (ZIP 85024) that lists refrigerator and freezer repair and names Gilbert among the areas it serves; says same-day appointments are often available.",
            "$75 service fee, waived if you get the repair done.",
            "Mon–Fri 8 a.m.–5 p.m.; Sat–Sun 9 a.m.–2 p.m.",
            "https://www.robbysappliancerepair.com/",
        ),
        "promaster-az": (
            "Phoenix company with a Gilbert page listing refrigerator and freezer repair in six Gilbert ZIP codes; says same-day service if you call by 4 p.m. on most days and that you approve the price by text before work.",
            "Diagnostic visit $55–125, which it says comes off your repair bill; its Gilbert page lists refrigerator sealed-system work from $700; parts warranty 1–12 months depending on the part.",
            "Mon–Sat 9 a.m.–6 p.m.",
            "https://promasteraz.com/gilbert-appliance-repair/",
        ),
        "united-appliances-and-air": (
            "Phoenix appliance and HVAC contractor (4722 E Bell Rd) that lists refrigerators and freezers and names Gilbert in its service areas. Shows ROC#348336.",
            "No fee published on the homepage we opened.",
            "Listed as 24/7",
            "https://unitedapplianceandair.com/",
        ),
        "menmax-appliance-repair": (
            "Peoria-based company (85382) whose homepage lists refrigerators and names Gilbert and Mesa among its service areas. Also sells monthly memberships; you do not need one to book a repair.",
            "No standalone service-call amount on the homepage we opened (membership plans list free diagnostics for members).",
            "Office Mon–Fri 7 a.m.–7 p.m.; Sat–Sun 8 a.m.–6 p.m.",
            "https://menmaxrepair.com/",
        ),
    }
    by_slug = {l["slug"]: l for l in listings_for_metro("phoenix")}
    shops = [by_slug[s] for s in checked if s in by_slug and "refrigerator" in by_slug[s].get("appliances", [])]
    if not shops:
        return

    def base(l: dict) -> str:
        return (l.get("address") or {}).get("city") or "Not published"

    based = [l for l in shops if base(l) == "Gilbert"]
    rows = []
    for l in shops:
        what, fee, hours, url = checked[l["slug"]]
        rows.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">Based in {e(base(l))}</span></th>'
            f'<td><a href="{e(tel_href(l["phone"]))}">{e(l["phoneDisplay"])}</a></td>'
            f'<td>{e(what)}</td><td>{e(fee)}</td><td>{e(hours)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(accessed)}</span></td></tr>'
        )
    cards = "".join(listing_card(page, l) for l in shops)
    gilbert = href(page, "/phoenix/gilbert/")
    mesa_fridge = href(page, "/phoenix/mesa/refrigerator-repair/")
    chandler_fridge = href(page, CHANDLER_FRIDGE_PATH)
    tempe_fridge = href(page, TEMPE_FRIDGE_PATH)
    phx_fridge = href(page, "/phoenix/refrigerator-repair/")
    phx_ice = href(page, "/phoenix/ice-maker-repair/")
    sz = href(page, "/best/sub-zero/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Gilbert · Phoenix metro, Arizona</p>
      <h1>Refrigerator repair in Gilbert, AZ</h1>
      <p class="lede">When a refrigerator quits in Gilbert, protect the food first and book the repair second. This page covers the food-safety rules, how to tell whether it is the refrigerator or the power (Gilbert has both SRP and APS customers), what Gilbert’s hard water can do to an ice maker and dispenser, why a garage fridge struggles in summer, what to ask if a tech mentions the sealed system, and the {len(shops)} shops in our directory that list refrigerator repair and name Gilbert on their own sites — {len(based)} of them based in Gilbert — with the fees and hours each one publishes.</p>
      <p class="note">General information, not a diagnosis. If you smell burning, see sparks, or hear loud electrical buzzing, unplug the refrigerator (or switch off its breaker) and call a technician. Last checked: December 13, 2026.</p>
    </article>
    {registration_html(page, phx_metro)}
    <article class="prose">
      <h2>1. Protect the food first</h2>
      <ul>
        <li><strong>40 °F is the line.</strong> The USDA says a refrigerator should hold 40 °F or below, and food held above 40 °F for more than 2 hours should not be eaten. An appliance thermometer on a middle shelf tells you where you stand. {a("fsis", "Source: USDA FSIS")}.</li>
        <li><strong>Keep the doors shut.</strong> FoodSafety.gov says a refrigerator keeps food safe for up to 4 hours without power if the door stays closed, and a full freezer holds a safe temperature for about 48 hours (about 24 hours if half full). {a("outage", "Source: FoodSafety.gov")}.</li>
        <li><strong>When in doubt, throw it out.</strong> The FoodSafety.gov chart lists what to discard after more than 2 hours at 40 °F or above — meat, poultry, seafood, milk, soft cheeses, eggs, cooked leftovers, cut fruit — and what can usually be kept, such as hard cheeses, butter, and uncut produce. Never taste food to decide.</li>
      </ul>

      <h2>2. Is it the refrigerator or the power?</h2>
      <p>The Town of Gilbert runs water, sewer, and trash service, not electricity. Its power-outage page says two utility companies operate within the town, SRP and APS, and tells residents to contact their own utility during an outage; its utilities page lists both under residential electric service. {a("gb_outage", "Source: Town of Gilbert, Power Outage")}; {a("gb_util", "Town of Gilbert, Utilities")}. Check the company name on your electric bill.</p>
      <ul>
        <li><strong>SRP:</strong> (602) 236-8888 (listed by the town and by SRP); SRP’s outage map shows areas without power and estimated restoration times. {a("srp_out", "Source: SRP, power outages and storm safety")}.</li>
        <li><strong>APS:</strong> the town lists the APS Customer Care Center at 855-688-2437 (855-OUTAGES) for outages. If you see a downed power line, stay away and call 911.</li>
      </ul>
      <p>If only the refrigerator is dark, check that it is plugged in and that its breaker has not tripped.</p>

      <h2>3. Slow dispenser or small ice? Check the water filter first</h2>
      <p>The Town of Gilbert’s 2025 Annual Drinking Water Quality Report lists total hardness averaging 184 mg/L, or 10.79 grains per gallon, with a range of 113–300 mg/L (6.61–17.54 grains per gallon). The same report says Gilbert’s water comes from two treatment plants plus town wells, and that the distribution system typically runs between 50 and 80 psi. {a("gb_ccr", "Source: Town of Gilbert 2025 Water Quality Report (PDF)")}; older reports are on the {a("gb_reports", "town’s water quality reports page")}. If another provider bills you for water, check its own report. Hometech says on its Gilbert page that scale buildup in ice makers and refrigerator water lines is behind many of the repairs it makes.</p>
      <p>Whirlpool recommends replacing its refrigerator water filter every 6 months, when the indicator light comes on, or as needed, and says that depending on your usage and water quality it may need to be changed more often. {a("wp_filter2", "Source: Whirlpool, Replace Filter")}. A clogged or badly installed filter can cause thin or hollow ice, low or no ice production, odd-tasting ice or water, and slow dispensing. To test it, note the water flow, remove the filter, and dispense again: if the flow noticeably increases, the filter is clogged or installed wrong. {a("wp_filter", "Source: Whirlpool, Does the water filter need to be replaced?")}. That is a cheap thing to rule out before paying for an <a href="{e(phx_ice)}">ice maker repair</a> visit.</p>

      <h2>4. Garage refrigerator in a Gilbert summer</h2>
      <p>Whirlpool says its full-size refrigerators are designed for indoor household use in a location between 55 °F and 110 °F, and that operating outside that range may cause improper temperatures. {a("wp_loc", "Source: Whirlpool, proper location")}. NOAA’s 1991–2020 climate normals for Phoenix Sky Harbor — the official normals station we use across our Phoenix pages — put the average daily high at 104.2 °F in June, 106.5 °F in July, and 105.1 °F in August, with about 111 days a year at 100 °F or hotter. {a("noaa", "Source: NOAA NCEI monthly normals, Phoenix Sky Harbor (USW00023183)")}. Kaelric’s Gilbert refrigerator page is written for garage refrigerators and says it could not find a published measurement of a Gilbert garage, so no one can tell you yours is too hot without checking. {a("kael_fridge", "Source: Kaelric, Gilbert refrigerator repair")}. Put a thermometer in the garage on a hot afternoon; if a garage fridge struggles only then, the location may be the problem rather than a part. Your owner’s manual says whether your model is rated for a garage.</p>

      <h2>5. Quick checks from Whirlpool’s “Not Cooling” page</h2>
      <p>Your model may differ, so check your owner’s manual. {a("wp_cool", "Source: Whirlpool, Not Cooling")}.</p>
      <ol>
        <li><strong>Controls:</strong> if you change them, wait at least 24 hours before adjusting again.</li>
        <li><strong>Just installed or just moved?</strong> Allow 24 hours for the freezer to reach temperature, and check that the doors seal and no packaging is in the way.</li>
        <li><strong>Air vents:</strong> do not block the vents inside with food packages.</li>
        <li><strong>Condenser coils:</strong> in a dusty home or one with pets, the coils may need cleaning as often as every other month. Unplug the refrigerator first, remove the base grille, vacuum with a soft brush, and replace the grille.</li>
        <li><strong>Big grocery run or lots of door openings?</strong> It can take several hours for the temperature to settle after adding a lot of warm food.</li>
      </ol>

      <h2>6. If a tech says “sealed system”</h2>
      <p>The sealed system is the compressor, coils, and refrigerant. EPA rules require technicians who add or remove refrigerant from a household refrigerator to hold Section 608 certification (Type I or Universal), and that refrigerant can only be sold to certified technicians or their employers. {a("epa608", "EPA: Section 608 certification")}; {a("epasales", "EPA: refrigerant sales restriction")}. Not every shop does this work: Kaelric’s Gilbert page says sealed-system work, including the compressor and refrigerant, is outside what it repairs. On price, the only Gilbert figures we found are shops’ own: ProMaster’s Gilbert page lists refrigerator sealed-system work from $700 {a("pro_g", "(ProMaster, Gilbert page)")}, and Appliance Care &amp; Repair’s Gilbert page says standard fridge repairs in Gilbert typically run $200 to $400 and that a compressor replacement can run upwards of $1,000 {a("acr_g", "(Appliance Care &amp; Repair, Gilbert page)")}. Ask for a written quote and weigh it against the refrigerator’s age with our <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair-or-replace guide</a>.</p>

      <h2>7. Shops that list refrigerator repair and name Gilbert ({len(shops)})</h2>
      <p>Every shop below is in our directory, names Gilbert on its own website, and lists refrigerator repair. We re-checked each shop’s own website on December 13, 2026; fees and hours are copied from those pages and can change, so confirm by phone. Gilbert-based shops are listed first. Not ranked. Built-in refrigerator? Hillside’s Gilbert page mentions premium refrigerators, and Frost, True Home, and Valley Services name Sub-Zero; see our <a href="{e(sz)}">Sub-Zero page</a> and ask about your exact model. Live in south Gilbert near Queen Creek? Ask whether your ZIP is inside the shop’s area.</p>
      <div class="table-scroll">
      <table>
        <thead><tr><th scope="col">Shop</th><th scope="col">Phone</th><th scope="col">What the site says about refrigerators and Gilbert</th><th scope="col">Published fee and terms</th><th scope="col">Published hours</th><th scope="col">Source</th></tr></thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
      </div>
    </article>
    <section class="section">
      <div class="grid grid-2">{cards}</div>
    </section>
    <article class="prose">
      <h2>8. Before you book</h2>
      <ul>
        <li><strong>Ask what the visit costs for your address.</strong> Shops above that publish a number include Appliance Care &amp; Repair ($125 dispatch fee, waived with repair), AZ Major ($100 service call, applied to the repair), Arizona Freeze ($100, waived with repair), A-Quality ($85), Valley Wide ($95, free with repair), Robby’s ($75, waived with repair), and ProMaster ($55–125 diagnostic, credited to the repair). Several others say the fee is waived or applied to the repair without giving an amount on the page we opened. Compare more on our <a href="{e(href(page, PHX_FEES_PATH))}">Phoenix-area service-call fees</a> page.</li>
        <li><strong>Get the quote before work starts.</strong> Several shops above say they quote the repair after the diagnosis and before any work. Ask for it in writing, with parts and labor and the warranty terms.</li>
        <li><strong>Compare warranties.</strong> Published terms range from A-Quality’s 30-day labor warranty on service calls to 90 days (Hillside, Jim’s Place, E&amp;J, Jazz, Rhino) and 1 year on parts and labor (Valley Services); Appliance Care &amp; Repair advertises a lifetime warranty with its own terms. Read the fine print.</li>
        <li><strong>Check a license claim.</strong> Some shops publish an Arizona Registrar of Contractors (ROC) number, often because they also do HVAC work. We record it as the shop’s claim; you can confirm it in the <a href="{e(roc_search)}" rel="noopener noreferrer">ROC contractor search</a>. Our <a href="{e(href(page, "/guides/check-arizona-roc-license/"))}">Arizona ROC guide</a> walks through it.</li>
        <li><strong>Still under warranty?</strong> Call the manufacturer or the store you bought it from first. If the manufacturer’s authorized technician cannot come for days, ask the manufacturer what it allows in the meantime before paying an independent shop.</li>
        <li><strong>Searching “refrigerator repair Gilbert AZ”?</strong> Not every result is a local shop. Our checklist for <a href="{e(href(page, LEADMILL_PATH))}">spotting a lead-generation site</a> shows what to look for before you call.</li>
      </ul>
      <p>More options: the full <a href="{e(gilbert)}">Gilbert directory page</a> (washers, dryers, dishwashers, and more), <a href="{e(chandler_fridge)}">refrigerator repair in Chandler</a>, <a href="{e(mesa_fridge)}">refrigerator repair in Mesa</a>, <a href="{e(tempe_fridge)}">refrigerator repair in Tempe</a>, <a href="{e(href(page, "/phoenix/glendale/refrigerator-repair/"))}">refrigerator repair in Glendale</a>, and <a href="{e(phx_fridge)}">refrigerator repair across the Phoenix metro</a>.</p>
      <p class="note">Run a Gilbert-area shop that repairs refrigerators and is not here? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> or email contact@indieappliancerepair.com.</p>
    </article>
    {aff_box(page, "parts-common")}
    <article class="prose">
      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("fsis", "USDA FSIS — Refrigeration &amp; Food Safety")} (accessed {acc("fsis")})</li>
          <li>{a("outage", "FoodSafety.gov — Food Safety During Power Outage")} (accessed {acc("outage")})</li>
          <li>{a("gb_outage", "Town of Gilbert — Power Outage (SRP and APS)")} and {a("gb_util", "Town of Gilbert — Utilities")} (accessed {acc("gb_outage")}); {a("srp_out", "SRP — Power outages and storm safety")} (accessed {acc("srp_out")})</li>
          <li>{a("gb_ccr", "Town of Gilbert — 2025 Annual Drinking Water Quality Report (PDF)")} and {a("gb_reports", "Water Quality Reports page")} (accessed {acc("gb_ccr")})</li>
          <li>{a("wp_filter", "Whirlpool Product Help — Does the water filter need to be replaced?")} and {a("wp_filter2", "Replace Filter")} (accessed {acc("wp_filter")})</li>
          <li>{a("wp_loc", "Whirlpool Product Help — Proper location and environment for a refrigerator")} (accessed {acc("wp_loc")})</li>
          <li>{a("noaa", "NOAA NCEI — 1991–2020 monthly normals, Phoenix Sky Harbor (USW00023183), PDF")} (accessed {acc("noaa")})</li>
          <li>{a("wp_cool", "Whirlpool Product Help — Not Cooling (refrigerators)")} (accessed {acc("wp_cool")})</li>
          <li>{a("epa608", "U.S. EPA — Section 608 Technician Certification Requirements")} and {a("epasales", "Refrigerant Sales Restriction")} (accessed {acc("epa608")})</li>
          <li>{a("kael_fridge", "Kaelric — Refrigerator repair in Gilbert")}, {a("pro_g", "ProMaster AZ — Gilbert appliance repair")}, and {a("acr_g", "Appliance Care &amp; Repair — Gilbert appliance repair")} (shop claims, accessed {accessed})</li>
          {"".join(f'<li><a href="{e(checked[l["slug"]][3])}" rel="noopener noreferrer">{e(l["name"])} — refrigerator services, Gilbert service area, fees, and hours</a> (accessed {accessed})</li>' for l in shops)}
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"Fridge not cooling in Gilbert, AZ? Food-safety steps, SRP/APS outage check, hard-water ice maker fixes, garage-fridge tips, and {len(shops)} local shops with published fees.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Refrigerator repair shops that serve Gilbert, AZ",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": absolute_url(listing_url(l))}
            for i, l in enumerate(shops)
        ],
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "How long is food safe if my refrigerator stops cooling?",
             "acceptedAnswer": {"@type": "Answer", "text": "The USDA says food held above 40 °F for more than 2 hours should not be eaten. FoodSafety.gov says a closed refrigerator keeps food safe for up to 4 hours without power, and a full freezer about 48 hours (24 if half full). Use an appliance thermometer and keep the doors shut."}},
            {"@type": "Question", "name": "Is Gilbert on SRP or APS power?",
             "acceptedAnswer": {"@type": "Answer", "text": "Both operate in Gilbert, according to the Town of Gilbert's power-outage page, so check your electric bill. The town lists SRP at (602) 236-8888 and the APS Customer Care Center at 855-688-2437 (855-OUTAGES)."}},
            {"@type": "Question", "name": "How hard is Gilbert's water?",
             "acceptedAnswer": {"@type": "Answer", "text": "The Town of Gilbert's 2025 water quality report lists total hardness averaging 184 mg/L (10.79 grains per gallon), with a range of 6.61 to 17.54 grains per gallon. Hard water can clog refrigerator water filters and ice makers, so check the filter before booking an ice maker repair."}},
            {"@type": "Question", "name": "What does a refrigerator service call cost in Gilbert?",
             "acceptedAnswer": {"@type": "Answer", "text": "Only what shops publish: on December 13, 2026, Appliance Care & Repair listed a $125 dispatch fee waived with repair, AZ Major and Arizona Freeze a $100 service call, A-Quality $85 and Valley Wide $95, Robby's $75 waived with repair, and ProMaster a $55–125 diagnostic credited to the repair. Other shops did not publish an amount on the pages we opened. Confirm by phone."}},
        ],
    })
    crumbs = [("/", "Home"), ("/phoenix/", "Phoenix"), ("/phoenix/gilbert/", "Gilbert"), (GILBERT_FRIDGE_PATH, "Refrigerator repair")]
    write_page(page, layout(page, "Refrigerator Repair in Gilbert, AZ: Local Shops & Fees",
                            desc, body, "phoenix", crumbs, extra_head=schema + faq))


GLENDALE_FRIDGE_PATH = "/phoenix/glendale/refrigerator-repair/"


def page_glendale_fridge() -> None:
    """Phoenix city + appliance page: refrigerator repair in Glendale, AZ (shops re-checked on `accessed`)."""
    page = "phoenix/glendale/refrigerator-repair/index.html"
    accessed = "2026-12-15"
    src = {
        "fsis": "https://www.fsis.usda.gov/food-safety/safe-food-handling-and-preparation/food-safety-basics/refrigeration",
        "outage": "https://www.foodsafety.gov/food-safety-charts/food-safety-during-power-outage",
        "gl_contacts": "https://www.glendaleaz.gov/Live/City-Services/Transportation-Services/Street-Restrictions-Closures/Contacts",
        "srp_out": "https://www.srpnet.com/customer-service/safety/outages-storm",
        "gl_ccr": "https://www.glendaleaz.gov/2025ccr",
        "ctg": "https://cleartapguide.com/phoenix/glendale-water-quality-report/",
        "wp_filter": "https://producthelp.whirlpool.com/Refrigeration/Water_Filter_Information/Product_Assistance/Does_the_Water_Filter_Need_to_be_Replaced%3F",
        "wp_filter2": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Bottom_Freezer_Refrigerator/Control_Usage_and_Idicator_Lights/Indicator_Alerts_and_Dispenser_Control/Replace_Filter_-_Refrigerator",
        "wp_cool": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/All_Refrigerator/Operation/Temperature_Concerns/Not_Cooling",
        "wp_loc": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Product_Info/Installation_Support/What_is_the_Proper_Location_and_Environment_for_a_Refrigerator",
        "noaa": "https://www.ncei.noaa.gov/access/services/data/v1?dataTypes=MLY-TMAX-NORMAL,MLY-TMAX-AVGNDS-GRTH100&dataset=normals-monthly-1991-2020&format=pdf&stations=USW00023183",
        "epa608": "https://www.epa.gov/section608/section-608-technician-certification-requirements",
        "epasales": "https://www.epa.gov/section608/refrigerant-sales-restriction",
        "hs_g": "https://hillsideappliancerepair.com/areas/glendale-appliance-repair-services/",
        "ht_g": "https://hometechappliancerepair.com/service-areas/glendale/",
        "vs_g": "https://www.azvalleyservices.com/ac-appliance-repair-glendale-az/",
        "kael_home": "https://www.kappliancesolutions.com/",
        "pro_phx": "https://promasteraz.com/phoenix-appliance-repair/",
        "acr_g": "https://www.appliancecareandrepair.com/glendale-appliance-repair",
        "acr_store": "https://www.appliancecareandrepair.com/appliance-repair/location/phoenix-storefront",
        "a1": "https://a1tedsappliance.com/appliance-repair/",
    }
    # General references carried over from the Chandler/Gilbert pages (opened 2026-12-10); Glendale
    # sources and every shop below were opened on `accessed`.
    src_accessed = {k: "2026-12-10" for k in ("fsis", "outage", "srp_out", "wp_filter", "wp_filter2", "wp_cool", "wp_loc", "noaa", "epa608", "epasales")}

    def acc(key: str) -> str:
        return src_accessed.get(key, accessed)

    phx_metro = next(m for m in live_metros() if m["slug"] == "phoenix")
    roc_search = phx_metro.get("licenseSearchUrl") or "https://azroc.my.site.com/AZRoc/s/contractor-search"

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    # Only shops re-checked on `accessed` on their own sites, each naming Glendale (or, for Red & White,
    # placing its business in Glendale) and listing refrigerator repair. Glendale-based shops first.
    # Each value: what the site says, the visit fee it publishes, hours, source URL.
    checked = {
        "red-and-white-appliance-service": (
            "Family owned and operated since 1995; the business information on its own website places it at 7635 W Michigan Ave, Glendale (85308). Lists refrigerators, freezers, ice machines, and wine coolers (under-counter and full size) and says it serves the Valley of the Sun.",
            "No fee published on the homepage we opened; one-year parts and labor warranty.",
            "Not published on the homepage we opened",
            "https://www.redandwhiteappliance.com/",
        ),
        "elite-appliance-repair": (
            "Family-owned; its About page says owner Steven is the owner/operator. Says it is based out of Pinetop and Glendale, lists a Sun City location, names Glendale among the West Valley cities it serves, and lists refrigerators. Same-day service available (its claim).",
            "No fee published on the pages we opened; says all repairs come with a warranty.",
            "Mon–Fri 8 a.m.–5 p.m.; Sat–Sun closed",
            "https://www.eliteappliancesrepair.com/about-us",
        ),
        "tiger-appliance-repair": (
            "Family-owned company with several Arizona offices; its locations page lists Glendale under the Peoria office’s service area ((623) 257-6668, the number in our listing), says to call before noon to request same-day service, and says it is factory authorized for leading brands (its claim). Shows ROC# 299148.",
            "No fee amount on the locations page we opened; parts and labor warranty on completed residential repairs (exclusions apply).",
            "Not published on the locations page we opened",
            "https://tigermechanical.net/locations/",
        ),
        "hometech-appliance-repair": (
            "Owner-operated Chandler company; its Glendale page says owner Joe does every job himself, lists refrigerators, and names Arrowhead Ranch, Westgate, Catlin Court, and Bellair. Says hard-water scale in ice makers and refrigerator water lines is behind many of the repairs it makes.",
            "No fee amount on the Glendale page we opened; ask what the visit costs.",
            "Not published on the Glendale page we opened",
            "https://hometechappliancerepair.com/service-areas/glendale/",
        ),
        "hillside-appliance-services": (
            "Scottsdale-based company; its Glendale page lists refrigerator repair, says Glendale is part of its West Valley area with technicians there every week, names Arrowhead Ranch, downtown Glendale, Westgate, and Bellair, and says cooling calls are its most common Glendale requests.",
            "No fee amount on the Glendale page; quote before any work; 90-day labor warranty.",
            "Mon–Fri 8 a.m.–6 p.m.; Sat 9 a.m.–2 p.m.; Sun closed",
            "https://hillsideappliancerepair.com/areas/glendale-appliance-repair-services/",
        ),
        "valley-services": (
            "Mesa-based company with a Glendale page and a West Valley / Glendale line, (623) 931-7223. Lists refrigerator repair and says a tech finds the problem first, then you get a price before any work starts. Shows ROC #081753 and #081733 on its main site.",
            "$129 appliance diagnostic, waived when you go ahead with the repair; $25 off when you book online.",
            "Glendale page says phones are answered 24/7",
            "https://www.azvalleyservices.com/ac-appliance-repair-glendale-az/",
        ),
        "appliance-works": (
            "Arizona multi-office company (main shop in Central Phoenix) whose Glendale page calls it a family owned and operated Glendale appliance repair company, says its technicians live and work in Glendale, lists refrigerator repair, and mentions same-day service in some cases.",
            "No fee published on the Glendale page we opened.",
            "Not published on the Glendale page we opened",
            "https://applianceworksaz.com/glendale-appliance-repair/",
        ),
        "appliance-care-and-repair": (
            "Company with Phoenix offices; its Glendale page says it has offered appliance repair in Glendale since 2021, lists refrigerator repair (electrical problems, compressors, temperature controls), and advertises a one-year warranty on its work and a lifetime warranty on parts (its terms).",
            "$125 dispatch (service) fee, waived if you move forward with the repair (Phoenix storefront page).",
            "Mon–Fri 7 a.m.–7 p.m.; Sat 8 a.m.–2 p.m. (Glendale page)",
            "https://www.appliancecareandrepair.com/glendale-appliance-repair",
        ),
        "robbys-appliance-repair": (
            "Owner-operated Phoenix business (ZIP 85024) that lists refrigerator and freezer repair and names Glendale among the areas it serves; says same-day appointments are often available.",
            "$75 service fee, waived if you get the repair done.",
            "Mon–Fri 8 a.m.–5 p.m.; Sat–Sun 9 a.m.–2 p.m.",
            "https://www.robbysappliancerepair.com/",
        ),
        "frost-appliance": (
            "Family-owned and serving the Phoenix area since 1981; lists refrigerator repair and names Glendale in its areas-served list.",
            "No fee published on the homepage we opened; says it warranties all its work.",
            "Mon–Fri 9 a.m.–5 p.m.; Sat–Sun closed",
            "https://www.frostappliancerepair.com/",
        ),
        "lux-appliance-care": (
            "North Phoenix company (85032); lists refrigerator and freezer repair (built-in, French door, side-by-side), names Sub-Zero among its brands, and lists Glendale among its service areas.",
            "Charges a service call fee (amount not published) that is applied to the repair cost if you go ahead.",
            "Mon–Fri 8 a.m.–6 p.m.; Sat–Sun 9 a.m.–6 p.m.",
            "https://luxappliancecare.com/",
        ),
        "united-appliances-and-air": (
            "Phoenix appliance and HVAC contractor (4722 E Bell Rd) that lists fridges and freezers, advertises same-day service, and names Glendale in its service areas. Shows ROC#348336.",
            "No fee published on the homepage we opened.",
            "Listed as 24/7",
            "https://unitedapplianceandair.com/",
        ),
        "all-city-appliance-repair": (
            "Scottsdale-area company whose homepage names Glendale among the areas it serves, names Sub Zero among the brands it works on, and says most service calls receive same-day service. The page does not say who owns it.",
            "Service call is free with the repair (amount not published); 10% off when you book online.",
            "Not published on the homepage we opened",
            "https://www.allcityappliancerepairservice.com/",
        ),
        "valley-wide-appliance-repair": (
            "Says it has served the Valley of the Sun for over 30 years; lists refrigerator repair, names Glendale in its service areas, and says it gives a written quote in person before starting work. No street address or base city on the site.",
            "$95 service call, free if you choose the company to do the repair.",
            "Mon–Fri 8 a.m.–4 p.m.; Sat–Sun closed",
            "https://www.valleywideappliancerepair.com/",
        ),
        "promaster-az": (
            "Phoenix company whose Phoenix page lists refrigerator and freezer repair, advertises same-day service, and names Glendale in its area list.",
            "Diagnostic visit $55–125, which it says comes off your repair bill; lists refrigerator sealed-system work from $700.",
            "Not published on the Phoenix page we opened",
            "https://promasteraz.com/phoenix-appliance-repair/",
        ),
        "kaelric-appliance-solutions": (
            "Its service-area page lists Glendale under the West Valley with nine Glendale ZIP codes (85301–85308 and 85310). Its homepage lists refrigerators, says you hear what the repair costs before any work starts, and says sealed-system or refrigerant work is outside what it takes on.",
            "Service call fee waived with repair; if you decline, the fee applies (amount given before the visit is confirmed).",
            "Mon–Fri 8 a.m.–6 p.m. Arizona time",
            "https://www.kappliancesolutions.com/service-areas",
        ),
        "arizona-freeze": (
            "Owner-operator shop (you talk to the technician, not a call center); lists refrigerator repair, says it is EPA 608 certified, and names Glendale in the service-area information on its homepage. Says to call before noon for same-day service.",
            "$100 service call, waived if you proceed with repairs.",
            "Not published on the homepage we opened",
            "https://azfreeze.com/",
        ),
    }
    by_slug = {l["slug"]: l for l in listings_for_metro("phoenix")}
    shops = [by_slug[s] for s in checked if s in by_slug and "refrigerator" in by_slug[s].get("appliances", [])]
    if not shops:
        return

    def base(l: dict) -> str:
        return (l.get("address") or {}).get("city") or "Not published"

    based = [l for l in shops if base(l) == "Glendale"]
    rows = []
    for l in shops:
        what, fee, hours, url = checked[l["slug"]]
        rows.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">Based in {e(base(l))}</span></th>'
            f'<td><a href="{e(tel_href(l["phone"]))}">{e(l["phoneDisplay"])}</a></td>'
            f'<td>{e(what)}</td><td>{e(fee)}</td><td>{e(hours)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(accessed)}</span></td></tr>'
        )
    cards = "".join(listing_card(page, l) for l in shops)
    glendale = href(page, "/phoenix/glendale/")
    peoria = href(page, "/phoenix/peoria/")
    scottsdale_fridge = href(page, "/phoenix/scottsdale/refrigerator-repair/")
    gilbert_fridge = href(page, GILBERT_FRIDGE_PATH)
    phx_fridge = href(page, "/phoenix/refrigerator-repair/")
    phx_ice = href(page, "/phoenix/ice-maker-repair/")
    sz = href(page, "/best/sub-zero/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Glendale · Phoenix metro, Arizona</p>
      <h1>Refrigerator repair in Glendale, AZ</h1>
      <p class="lede">When a refrigerator quits in Glendale, protect the food first and book the repair second. This page covers the food-safety rules, how to tell whether it is the refrigerator or the power (the City of Glendale points residents to both APS and SRP), what Glendale’s hard water can do to an ice maker and dispenser, why a garage fridge struggles in a West Valley summer, what to ask if a tech mentions the sealed system, and the {len(shops)} shops in our directory that list refrigerator repair and name Glendale on their own sites — {len(based)} of them based in Glendale — with the fees and hours each one publishes.</p>
      <p class="note">General information, not a diagnosis. If you smell burning, see sparks, or hear loud electrical buzzing, unplug the refrigerator (or switch off its breaker) and call a technician. Last checked: December 15, 2026.</p>
    </article>
    {registration_html(page, phx_metro)}
    <article class="prose">
      <h2>1. Protect the food first</h2>
      <ul>
        <li><strong>40 °F is the line.</strong> The USDA says a refrigerator should hold 40 °F or below, and food held above 40 °F for more than 2 hours should not be eaten. An appliance thermometer on a middle shelf tells you where you stand. {a("fsis", "Source: USDA FSIS")}.</li>
        <li><strong>Keep the doors shut.</strong> FoodSafety.gov says a refrigerator keeps food safe for up to 4 hours without power if the door stays closed, and a full freezer holds a safe temperature for about 48 hours (about 24 hours if half full). {a("outage", "Source: FoodSafety.gov")}.</li>
        <li><strong>When in doubt, throw it out.</strong> The FoodSafety.gov chart lists what to discard after more than 2 hours at 40 °F or above — meat, poultry, seafood, milk, soft cheeses, eggs, cooked leftovers, cut fruit — and what can usually be kept, such as hard cheeses, butter, and uncut produce. Never taste food to decide.</li>
      </ul>

      <h2>2. Is it the refrigerator or the power?</h2>
      <p>The City of Glendale does not sell electricity. Its transportation contacts page tells residents to call the electric company serving their area for a household or neighborhood power outage, and lists both: Arizona Public Service (APS) at 602-371-7171 and Salt River Project (SRP) at 602-236-8888. It also says power lines are the utility’s responsibility, so report downed lines to APS or SRP. {a("gl_contacts", "Source: City of Glendale, Contacts (Outages)")}. Check the company name on your electric bill.</p>
      <ul>
        <li><strong>SRP:</strong> (602) 236-8888, 24 hours a day; SRP’s outage map shows areas without power and estimated restoration times. {a("srp_out", "Source: SRP, power outages and storm safety")}.</li>
        <li><strong>APS:</strong> 602-371-7171 as listed by the city. If you see a downed power line, stay away and call 911.</li>
        <li><strong>Street light out too?</strong> That is the city, not your utility: Glendale lists 623-930-2940 for street light outages.</li>
      </ul>
      <p>If only the refrigerator is dark, check that it is plugged in and that its breaker has not tripped.</p>

      <h2>3. Slow dispenser or small ice? Check the water filter first</h2>
      <p>The City of Glendale’s 2025 Consumer Confidence and Water Quality Report says its water comes from the Salt, Verde, and Colorado rivers plus a limited amount of groundwater (55% SRP, 41% Central Arizona Project, 4% groundwater in 2025), and that hardness minerals such as calcium and magnesium can lead to scaling in pipes, water heaters, and fixtures. {a("gl_ccr", "Source: City of Glendale 2025 Water Quality Report")}. We could not open the report’s data tables directly tonight; ClearTap Guide’s summary of the same report lists total hardness of 93–317 ppm (5.4–18.5 grains per gallon), averaging 237 ppm (13.8 grains per gallon), and notes that Luke Air Force Base and parts of some Glendale ZIP codes are served by other water systems. {a("ctg", "Source: ClearTap Guide, Glendale 2025 water report summary")}. Check the name on your water bill. Hometech says on its Glendale page that scale buildup in ice makers and refrigerator water lines is behind many of the repairs it makes.</p>
      <p>Whirlpool recommends replacing its refrigerator water filter every 6 months, when the indicator light comes on, or as needed, and says that depending on your usage and water quality it may need to be changed more often. {a("wp_filter2", "Source: Whirlpool, Replace Filter")}. A clogged or badly installed filter can cause thin or hollow ice, low or no ice production, odd-tasting ice or water, and slow dispensing. To test it, note the water flow, remove the filter, and dispense again: if the flow noticeably increases, the filter is clogged or installed wrong. {a("wp_filter", "Source: Whirlpool, Does the water filter need to be replaced?")}. That is a cheap thing to rule out before paying for an <a href="{e(phx_ice)}">ice maker repair</a> visit.</p>

      <h2>4. Garage refrigerator in a West Valley summer</h2>
      <p>Whirlpool says its full-size refrigerators are designed for indoor household use in a location between 55 °F and 110 °F, and that operating outside that range may cause improper temperatures. {a("wp_loc", "Source: Whirlpool, proper location")}. NOAA’s 1991–2020 climate normals for Phoenix Sky Harbor — the official normals station we use across our Phoenix pages — put the average daily high at 104.2 °F in June, 106.5 °F in July, and 105.1 °F in August, with about 111 days a year at 100 °F or hotter. {a("noaa", "Source: NOAA NCEI monthly normals, Phoenix Sky Harbor (USW00023183)")}. Hillside’s Glendale page says West Valley summers are especially hard on refrigerators and garage freezers and that cooling calls are its most common Glendale requests {a("hs_g", "(Hillside, Glendale page)")}; Valley Services’ Glendale page says a refrigerator in a hot garage works much harder {a("vs_g", "(Valley Services, Glendale page)")}. Put a thermometer in the garage on a hot afternoon; if a garage fridge struggles only then, the location may be the problem rather than a part. Your owner’s manual says whether your model is rated for a garage.</p>

      <h2>5. Quick checks from Whirlpool’s “Not Cooling” page</h2>
      <p>Your model may differ, so check your owner’s manual. {a("wp_cool", "Source: Whirlpool, Not Cooling")}.</p>
      <ol>
        <li><strong>Controls:</strong> if you change them, wait at least 24 hours before adjusting again.</li>
        <li><strong>Just installed or just moved?</strong> Allow 24 hours for the freezer to reach temperature, and check that the doors seal and no packaging is in the way.</li>
        <li><strong>Air vents:</strong> do not block the vents inside with food packages.</li>
        <li><strong>Condenser coils:</strong> in a dusty home or one with pets, the coils may need cleaning as often as every other month. Unplug the refrigerator first, remove the base grille, vacuum with a soft brush, and replace the grille.</li>
        <li><strong>Big grocery run or lots of door openings?</strong> It can take several hours for the temperature to settle after adding a lot of warm food.</li>
      </ol>

      <h2>6. If a tech says “sealed system”</h2>
      <p>The sealed system is the compressor, coils, and refrigerant. EPA rules require technicians who add or remove refrigerant from a household refrigerator to hold Section 608 certification (Type I or Universal), and that refrigerant can only be sold to certified technicians or their employers. {a("epa608", "EPA: Section 608 certification")}; {a("epasales", "EPA: refrigerant sales restriction")}. Not every shop does this work: Kaelric’s homepage says sealed-system or refrigerant work is outside what it takes on {a("kael_home", "(Kaelric homepage)")}, while Arizona Freeze says it is EPA 608 certified and Appliance Care &amp; Repair’s Glendale page says it replaces worn-out compressors {a("acr_g", "(Appliance Care &amp; Repair, Glendale page)")}. On price, the only figure we found is a shop’s own: ProMaster’s Phoenix page lists refrigerator sealed-system work from $700 {a("pro_phx", "(ProMaster, Phoenix page)")}. Ask for a written quote and weigh it against the refrigerator’s age with our <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair-or-replace guide</a>.</p>

      <h2>7. Shops that list refrigerator repair and serve Glendale ({len(shops)})</h2>
      <p>Every shop below is in our directory and lists refrigerator repair. All but one name Glendale on their own websites; Red &amp; White Appliance Service says it serves the Valley of the Sun and its website places the business in Glendale. We re-checked each shop’s own website on December 15, 2026; fees and hours are copied from those pages and can change, so confirm by phone. Glendale-based shops are listed first. Not ranked. Built-in refrigerator? Lux, All City, and Appliance Care &amp; Repair name Sub-Zero on the pages we opened, and Red &amp; White lists under-counter and full-size refrigeration; see our <a href="{e(sz)}">Sub-Zero page</a> and ask about your exact model. On base or near the city’s edges? Ask whether your address is inside the shop’s area.</p>
      <div class="table-scroll">
      <table>
        <thead><tr><th scope="col">Shop</th><th scope="col">Phone</th><th scope="col">What the site says about refrigerators and Glendale</th><th scope="col">Published fee and terms</th><th scope="col">Published hours</th><th scope="col">Source</th></tr></thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
      </div>
      <p>Not on this list: <a href="{e(href(page, "/phoenix/techs/a1-teds-appliances/"))}">A1 Ted’s Appliances</a>, a Glendale shop in our directory, lists ovens, dishwashers, washers, and dryers but not refrigerators on the pages we opened {a("a1", "(A1 Ted’s repair page)")}. MENMAX Appliance Repair (Peoria) no longer names Glendale on its homepage, so we left it off.</p>
    </article>
    <section class="section">
      <div class="grid grid-2">{cards}</div>
    </section>
    <article class="prose">
      <h2>8. Before you book</h2>
      <ul>
        <li><strong>Ask what the visit costs for your address.</strong> Shops above that publish a number include Valley Services ($129 appliance diagnostic, waived with repair), Appliance Care &amp; Repair ($125 dispatch fee, waived with repair), Arizona Freeze ($100, waived with repair), Valley Wide ($95, free with repair), Robby’s ($75, waived with repair), and ProMaster ($55–125 diagnostic, credited to the repair). Several others say the fee is waived or applied to the repair without giving an amount on the page we opened. Compare more on our <a href="{e(href(page, PHX_FEES_PATH))}">Phoenix-area service-call fees</a> page.</li>
        <li><strong>Get the quote before work starts.</strong> Hillside, Valley Services, Valley Wide, and Kaelric say they price the repair after the diagnosis and before any work. Ask for it in writing, with parts and labor and the warranty terms.</li>
        <li><strong>Compare warranties.</strong> Published terms range from Hillside’s 90-day labor warranty to one year on parts and labor (Red &amp; White); Appliance Care &amp; Repair advertises one year on work and a lifetime warranty on parts with its own terms. Read the fine print.</li>
        <li><strong>Check a license claim.</strong> Some shops publish an Arizona Registrar of Contractors (ROC) number, often because they also do HVAC work. We record it as the shop’s claim; you can confirm it in the <a href="{e(roc_search)}" rel="noopener noreferrer">ROC contractor search</a>. Our <a href="{e(href(page, "/guides/check-arizona-roc-license/"))}">Arizona ROC guide</a> walks through it.</li>
        <li><strong>Still under warranty?</strong> Call the manufacturer or the store you bought it from first. If the manufacturer’s authorized technician cannot come for days, ask the manufacturer what it allows in the meantime before paying an independent shop.</li>
        <li><strong>Searching “refrigerator repair Glendale AZ”?</strong> Not every result is a local shop. Our checklist for <a href="{e(href(page, LEADMILL_PATH))}">spotting a lead-generation site</a> shows what to look for before you call.</li>
      </ul>
      <p>More options: the full <a href="{e(glendale)}">Glendale directory page</a> (washers, dryers, dishwashers, and more), <a href="{e(peoria)}">Peoria</a>, <a href="{e(href(page, PEORIA_FRIDGE_PATH))}">refrigerator repair in Peoria</a>, <a href="{e(scottsdale_fridge)}">refrigerator repair in Scottsdale</a>, <a href="{e(gilbert_fridge)}">refrigerator repair in Gilbert</a>, and <a href="{e(phx_fridge)}">refrigerator repair across the Phoenix metro</a>.</p>
      <p class="note">Run a Glendale-area shop that repairs refrigerators and is not here? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> or email contact@indieappliancerepair.com.</p>
    </article>
    {aff_box(page, "parts-common")}
    <article class="prose">
      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("fsis", "USDA FSIS — Refrigeration &amp; Food Safety")} (accessed {acc("fsis")})</li>
          <li>{a("outage", "FoodSafety.gov — Food Safety During Power Outage")} (accessed {acc("outage")})</li>
          <li>{a("gl_contacts", "City of Glendale — Contacts (household power outages: APS and SRP; street light outages)")} (accessed {acc("gl_contacts")}); {a("srp_out", "SRP — Power outages and storm safety")} (accessed {acc("srp_out")})</li>
          <li>{a("gl_ccr", "City of Glendale — 2025 Consumer Confidence and Water Quality Report")} (accessed {acc("gl_ccr")}); {a("ctg", "ClearTap Guide — Glendale, AZ water quality report: 2025 data")} (third-party summary, accessed {acc("ctg")})</li>
          <li>{a("wp_filter", "Whirlpool Product Help — Does the water filter need to be replaced?")} and {a("wp_filter2", "Replace Filter")} (accessed {acc("wp_filter")})</li>
          <li>{a("wp_loc", "Whirlpool Product Help — Proper location and environment for a refrigerator")} (accessed {acc("wp_loc")})</li>
          <li>{a("noaa", "NOAA NCEI — 1991–2020 monthly normals, Phoenix Sky Harbor (USW00023183), PDF")} (accessed {acc("noaa")})</li>
          <li>{a("wp_cool", "Whirlpool Product Help — Not Cooling (refrigerators)")} (accessed {acc("wp_cool")})</li>
          <li>{a("epa608", "U.S. EPA — Section 608 Technician Certification Requirements")} and {a("epasales", "Refrigerant Sales Restriction")} (accessed {acc("epa608")})</li>
          <li>{a("hs_g", "Hillside — Glendale appliance repair")}, {a("ht_g", "Hometech — Glendale")}, {a("vs_g", "Valley Services — Glendale")}, {a("kael_home", "Kaelric — homepage")}, {a("pro_phx", "ProMaster AZ — Phoenix appliance repair")}, {a("acr_g", "Appliance Care &amp; Repair — Glendale")}, {a("acr_store", "Appliance Care &amp; Repair — Phoenix storefront (dispatch fee)")}, and {a("a1", "A1 Ted’s — appliance repair")} (shop claims, accessed {accessed})</li>
          {"".join(f'<li><a href="{e(checked[l["slug"]][3])}" rel="noopener noreferrer">{e(l["name"])} — refrigerator services, Glendale service area, fees, and hours</a> (accessed {accessed})</li>' for l in shops)}
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"Fridge not cooling in Glendale, AZ? Food-safety steps, APS/SRP outage numbers, hard-water ice maker checks, and {len(shops)} local shops with published fees.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Refrigerator repair shops that serve Glendale, AZ",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": absolute_url(listing_url(l))}
            for i, l in enumerate(shops)
        ],
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "How long is food safe if my refrigerator stops cooling?",
             "acceptedAnswer": {"@type": "Answer", "text": "The USDA says food held above 40 °F for more than 2 hours should not be eaten. FoodSafety.gov says a closed refrigerator keeps food safe for up to 4 hours without power, and a full freezer about 48 hours (24 if half full). Use an appliance thermometer and keep the doors shut."}},
            {"@type": "Question", "name": "Is Glendale on APS or SRP power?",
             "acceptedAnswer": {"@type": "Answer", "text": "Both serve parts of Glendale. The City of Glendale tells residents to call the electric company serving their area for a household or neighborhood outage and lists APS at 602-371-7171 and SRP at 602-236-8888. Check the company name on your electric bill."}},
            {"@type": "Question", "name": "How hard is Glendale's water?",
             "acceptedAnswer": {"@type": "Answer", "text": "The City of Glendale's 2025 water quality report says hardness minerals can cause scaling. ClearTap Guide's summary of that report lists total hardness of 93–317 ppm (5.4–18.5 grains per gallon), averaging 237 ppm (13.8 grains per gallon). Hard water can clog refrigerator water filters and ice makers, so check the filter before booking an ice maker repair."}},
            {"@type": "Question", "name": "What does a refrigerator service call cost in Glendale?",
             "acceptedAnswer": {"@type": "Answer", "text": "Only what shops publish: on December 15, 2026, Valley Services listed a $129 appliance diagnostic waived with repair, Appliance Care & Repair a $125 dispatch fee waived with repair, Arizona Freeze a $100 service call waived with repair, Valley Wide $95 (free with repair), Robby's $75 waived with repair, and ProMaster a $55–125 diagnostic credited to the repair. Other shops did not publish an amount on the pages we opened. Confirm by phone."}},
        ],
    })
    crumbs = [("/", "Home"), ("/phoenix/", "Phoenix"), ("/phoenix/glendale/", "Glendale"), (GLENDALE_FRIDGE_PATH, "Refrigerator repair")]
    write_page(page, layout(page, "Refrigerator Repair in Glendale, AZ: Local Shops & Fees",
                            desc, body, "phoenix", crumbs, extra_head=schema + faq))


PEORIA_FRIDGE_PATH = "/phoenix/peoria/refrigerator-repair/"


def page_peoria_fridge() -> None:
    """Phoenix city + appliance page: refrigerator repair in Peoria, AZ (shops re-checked on `accessed`)."""
    page = "phoenix/peoria/refrigerator-repair/index.html"
    accessed = "2026-12-17"
    src = {
        "fsis": "https://www.fsis.usda.gov/food-safety/safe-food-handling-and-preparation/food-safety-basics/refrigeration",
        "outage": "https://www.foodsafety.gov/food-safety-charts/food-safety-during-power-outage",
        "pe_emerg": "https://www.peoriaaz.gov/i-want-to/contact-the-city/emergency-numbers",
        "srp_out": "https://www.srpnet.com/customer-service/safety/outages-storm",
        "pe_wq": "https://www.peoriaaz.gov/government/departments/water-services/water-resources",
        "pe_reports": "https://www.peoriaaz.gov/waterreports",
        "pe_2025": "https://www.peoriaaz.gov/home/showpublisheddocument/36790/639288829301670000",
        "wp_filter": "https://producthelp.whirlpool.com/Refrigeration/Water_Filter_Information/Product_Assistance/Does_the_Water_Filter_Need_to_be_Replaced%3F",
        "wp_filter2": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Bottom_Freezer_Refrigerator/Control_Usage_and_Idicator_Lights/Indicator_Alerts_and_Dispenser_Control/Replace_Filter_-_Refrigerator",
        "wp_cool": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/All_Refrigerator/Operation/Temperature_Concerns/Not_Cooling",
        "wp_loc": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Product_Info/Installation_Support/What_is_the_Proper_Location_and_Environment_for_a_Refrigerator",
        "noaa": "https://www.ncei.noaa.gov/access/services/data/v1?dataTypes=MLY-TMAX-NORMAL,MLY-TMAX-AVGNDS-GRTH100&dataset=normals-monthly-1991-2020&format=pdf&stations=USW00023183",
        "epa608": "https://www.epa.gov/section608/section-608-technician-certification-requirements",
        "epasales": "https://www.epa.gov/section608/refrigerant-sales-restriction",
        "kael_home": "https://www.kappliancesolutions.com/",
        "acr_store": "https://www.appliancecareandrepair.com/appliance-repair/location/phoenix-storefront",
        "tiger_price": "https://tigermechanical.net/repair-pricing/",
    }
    # General USDA / FoodSafety.gov / Whirlpool / EPA / NOAA / SRP references carried over from the
    # Chandler/Gilbert/Glendale pages (opened 2026-12-10). City of Peoria sources and every shop below
    # were opened on `accessed`.
    src_accessed = {k: "2026-12-10" for k in ("fsis", "outage", "srp_out", "wp_filter", "wp_filter2", "wp_cool", "wp_loc", "noaa", "epa608", "epasales")}

    def acc(key: str) -> str:
        return src_accessed.get(key, accessed)

    phx_metro = next(m for m in live_metros() if m["slug"] == "phoenix")
    roc_search = phx_metro.get("licenseSearchUrl") or "https://azroc.my.site.com/AZRoc/s/contractor-search"

    def a(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer">{label}</a>'

    # Only shops re-checked on `accessed` on their own sites, each naming Peoria (or, for MENMAX and
    # Tiger, based in Peoria or keeping a Peoria office) and listing refrigerator repair.
    # Peoria-based shops first. Each value: what the site says, the visit fee it publishes, hours, source URL.
    checked = {
        "menmax-appliance-repair": (
            "Peoria business: its website footer lists Peoria, AZ 85382. Lists refrigerators and freezers, including ice maker repair and compressor service, plus commercial refrigeration. Offers optional monthly memberships that include free diagnostics.",
            "No diagnostic fee published outside its optional memberships; ask what a regular visit costs.",
            "Mon–Fri 7 a.m.–7 p.m.; Sat–Sun 8 a.m.–6 p.m.",
            "https://menmaxrepair.com/",
        ),
        "tiger-appliance-repair": (
            "Family-owned company founded in 1997; keeps a Peoria office at 16165 N 83rd Ave, Ste 200, and the Peoria page names refrigerators, including built-in and counter-depth models. Asks you to call before noon to request same-day service.",
            "Service charge starts at $139.95 depending on brand and appliance type; non-refundable, applied toward the repair (pricing page). Written estimate for parts and labor.",
            "Mon–Fri 8 a.m.–5 p.m.; weekends closed",
            "https://tigermechanical.net/peoria-az/",
        ),
        "elite-appliance-repair": (
            "Family-owned; lists a Sun City location and names Peoria among the West Valley cities it serves. Lists refrigerators, and its About page says its technicians specialize in refrigerator and Sub-Zero repair (its claim).",
            "No fee published on the pages we opened; says all repairs come with a warranty.",
            "Mon–Fri 8 a.m.–5 p.m.; Sat–Sun closed",
            "https://www.eliteappliancesrepair.com/about-us",
        ),
        "robbys-appliance-repair": (
            "Owner-operated Phoenix business that lists refrigerator and freezer repair and names Peoria among the areas it serves; says same-day appointments are often available.",
            "$75 service fee, waived if you get the repair done.",
            "Mon–Fri 8 a.m.–5 p.m.; Sat–Sun 9 a.m.–2 p.m.",
            "https://www.robbysappliancerepair.com/",
        ),
        "frost-appliance": (
            "Family-owned and serving the Phoenix area since 1981; lists refrigerator repair and names Peoria in its areas-served list.",
            "No fee published on the homepage we opened; says it warranties all its work.",
            "Mon–Fri 9 a.m.–5 p.m.; Sat–Sun closed",
            "https://www.frostappliancerepair.com/",
        ),
        "lux-appliance-care": (
            "North Phoenix company; lists refrigerator and freezer repair (built-in, French door, side-by-side) and names Sub-Zero among its brands. Names Peoria in its service areas.",
            "Charges a service call fee (amount not published) that is applied to the repair cost if you go ahead.",
            "Mon–Fri 8 a.m.–6 p.m.; Sat–Sun 9 a.m.–6 p.m.",
            "https://luxappliancecare.com/",
        ),
        "valley-wide-appliance-repair": (
            "Says it has served the Valley of the Sun for over 30 years; lists refrigerator repair, names Peoria in its service areas, and says it gives a written quote in person before starting work. No street address or base city on the site.",
            "$95 service call, free if you choose the company to do the repair (re-checked December 17, 2026; the site previously showed $85).",
            "Mon–Fri 8 a.m.–4 p.m.; Sat–Sun closed",
            "https://www.valleywideappliancerepair.com/",
        ),
        "hillside-appliance-services": (
            "Scottsdale-based company; its Peoria page lists refrigerator, freezer, and ice maker repair, names Vistancia, Fletcher Heights, Westbrook Village, and the Lake Pleasant area, and says it sees a lot of refrigerator calls in Peoria, especially in summer.",
            "No fee amount on the Peoria page; quote before any work; 90-day labor warranty.",
            "Mon–Fri 8 a.m.–6 p.m.; Sat 9 a.m.–2 p.m.; Sun closed",
            "https://hillsideappliancerepair.com/areas/peoria-appliance-repair-services/",
        ),
        "appliance-works": (
            "Its Peoria page calls it a local family owned and operated Peoria appliance repair company, says its main shop and office is in Central Phoenix, and lists refrigerator repair.",
            "No fee published on the Peoria page we opened.",
            "Not published on the Peoria page we opened",
            "https://applianceworksaz.com/peoria-appliance-repair/",
        ),
        "appliance-care-and-repair": (
            "Company with Phoenix offices; its Peoria page (/appliance-repair-peoria) pitches appliance repair for Peoria homes, and its brand list includes Sub-Zero. Advertises a lifetime parts warranty (its terms).",
            "$125 dispatch (service) fee, waived if you move forward with the repair (Phoenix storefront page).",
            "Mon–Fri 7 a.m.–7 p.m.; Sat 8 a.m.–2 p.m. (Peoria page)",
            "https://www.appliancecareandrepair.com/appliance-repair-peoria",
        ),
        "valley-services": (
            "Mesa-based company with a Peoria page and a Peoria / West Valley line, (623) 931-7223. Says it sends appliance techs to homes all over Peoria, including on weekends, and that you get the price before any work starts.",
            "$129 diagnostic visit, waived if you go ahead with the repair; $25 off when you book online.",
            "Peoria page says appliance techs work Saturday and Sunday",
            "https://www.azvalleyservices.com/appliance-repair-peoria-az/",
        ),
        "kaelric-appliance-solutions": (
            "Its service-area page lists Peoria under the West Valley with four Peoria ZIP codes (85345, 85381, 85382, 85383). Its homepage lists refrigerators and says you hear what the repair costs before any work starts.",
            "Service call fee waived with repair; if you decline, the fee applies (amount given before the visit is confirmed).",
            "Mon–Fri 8 a.m.–6 p.m. Arizona time",
            "https://www.kappliancesolutions.com/service-areas",
        ),
        "united-appliances-and-air": (
            "Phoenix appliance and HVAC contractor (4722 E Bell Rd) that lists fridges and freezers and names Peoria in its service areas. Shows ROC#348336.",
            "No fee published on the homepage we opened.",
            "Listed as 24/7",
            "https://unitedapplianceandair.com/",
        ),
    }
    by_slug = {l["slug"]: l for l in listings_for_metro("phoenix")}
    shops = [by_slug[s] for s in checked if s in by_slug and "refrigerator" in by_slug[s].get("appliances", [])]
    if not shops:
        return

    def base(l: dict) -> str:
        return (l.get("address") or {}).get("city") or "Not published"

    based = [l for l in shops if base(l) == "Peoria"]
    rows = []
    for l in shops:
        what, fee, hours, url = checked[l["slug"]]
        based_label = "Peoria office; main address in Gilbert" if l["slug"] == "tiger-appliance-repair" else f"Based in {base(l)}"
        rows.append(
            f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
            f'<br><span class="meta">{e(based_label)}</span></th>'
            f'<td><a href="{e(tel_href(l["phone"]))}">{e(l["phoneDisplay"])}</a></td>'
            f'<td>{e(what)}</td><td>{e(fee)}</td><td>{e(hours)}</td>'
            f'<td><a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(accessed)}</span></td></tr>'
        )
    cards = "".join(listing_card(page, l) for l in shops)
    peoria = href(page, "/phoenix/peoria/")
    glendale = href(page, "/phoenix/glendale/")
    glendale_fridge = href(page, GLENDALE_FRIDGE_PATH)
    gilbert_fridge = href(page, GILBERT_FRIDGE_PATH)
    phx_fridge = href(page, "/phoenix/refrigerator-repair/")
    phx_ice = href(page, "/phoenix/ice-maker-repair/")
    sz = href(page, "/best/sub-zero/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Peoria · Phoenix metro, Arizona</p>
      <h1>Refrigerator repair in Peoria, AZ</h1>
      <p class="lede">A warm refrigerator in Peoria is first a food question and only then a repair question. This page walks through the food-safety rules, how to find out whether the power is out (the City of Peoria lists outage lines for both APS and SRP customers), what Peoria’s own water information says about hardness and how that ties to a slow dispenser or small ice, why a garage refrigerator can struggle through a West Valley summer, what to ask if a technician talks about the sealed system, and the {len(shops)} shops in our directory that list refrigerator repair and serve Peoria — {"one" if len(based) == 1 else len(based)} of them based in Peoria, plus Tiger, which keeps a Peoria office — with the fees and hours each one publishes.</p>
      <p class="note">General information, not a diagnosis. If you smell burning, see sparks, or hear loud electrical buzzing, unplug the refrigerator (or switch off its breaker) and call a technician. Last checked: December 17, 2026.</p>
    </article>
    {registration_html(page, phx_metro)}
    <article class="prose">
      <h2>1. Protect the food first</h2>
      <ul>
        <li><strong>40 °F is the line.</strong> The USDA says a refrigerator should hold 40 °F or below, and food held above 40 °F for more than 2 hours should not be eaten. An appliance thermometer on a middle shelf tells you where you stand. {a("fsis", "Source: USDA FSIS")}.</li>
        <li><strong>Keep the doors shut.</strong> FoodSafety.gov says a refrigerator keeps food safe for up to 4 hours without power if the door stays closed, and a full freezer holds a safe temperature for about 48 hours (about 24 hours if half full). {a("outage", "Source: FoodSafety.gov")}.</li>
        <li><strong>When in doubt, throw it out.</strong> The FoodSafety.gov chart lists what to discard after more than 2 hours at 40 °F or above — meat, poultry, seafood, milk, soft cheeses, eggs, cooked leftovers, cut fruit — and what can usually be kept, such as hard cheeses, butter, and uncut produce. Never taste food to decide.</li>
      </ul>

      <h2>2. Power outage, or just the refrigerator?</h2>
      <p>Peoria is served by two electric utilities, so the number to call depends on your account. The City of Peoria’s Emergency Numbers page lists electricity outage contacts for APS customers at (602) 371-7171 and for SRP customers at (602) 236-8811. {a("pe_emerg", "Source: City of Peoria, Emergency Numbers")}. SRP’s own outage page gives (602) 236-8888, 24 hours a day, and says its outage map shows areas without power and estimated restoration times. {a("srp_out", "Source: SRP, power outages and storm safety")}. Check the company name on your electric bill, and if you see a downed power line, stay away and call 911.</p>
      <p>If the neighbors have power and only your refrigerator is dark or warm, check that it is plugged in and that its breaker has not tripped before you call anyone.</p>

      <h2>3. Slow water or small ice? Look at Peoria’s hardness information, then the filter</h2>
      <p>The City of Peoria’s Water Quality page links to its yearly water quality reports and to an interactive water hardness map, so you can look up your part of the city. {a("pe_wq", "Source: City of Peoria, Water Quality")}. The city’s 2025 Water Quality Report does not give a single hardness figure. It does list calcium at 31–130 mg/L (average 58) and magnesium at 19–48 mg/L (average 33.5), and it includes “Gr/Gal” (grains per gallon) in its key of units. {a("pe_2025", "Source: City of Peoria 2025 Water Quality Report")}. The same report says its figures apply only to people who get water from the City of Peoria, and that some residents are served by the Sunrise, Rose Valley, or EPCOR water companies, so check the name on your water bill. The reports are listed on the city’s {a("pe_reports", "Water Quality Reports page")}.</p>
      <p>Whirlpool recommends replacing its refrigerator water filter every 6 months, when the indicator light comes on, or as needed, and says that depending on your usage and water quality it may need to be changed more often. {a("wp_filter2", "Source: Whirlpool, Replace Filter")}. A clogged or badly installed filter can cause thin or hollow ice, low or no ice production, odd-tasting ice or water, and slow dispensing. To test it, note the water flow, remove the filter, and dispense again: if the flow noticeably increases, the filter is clogged or installed wrong. {a("wp_filter", "Source: Whirlpool, Does the water filter need to be replaced?")}. That is a cheap thing to rule out before paying for an <a href="{e(phx_ice)}">ice maker repair</a> visit.</p>

      <h2>4. Second refrigerator or freezer in the garage</h2>
      <p>Whirlpool says its full-size refrigerators are designed for indoor household use in a location between 55 °F and 110 °F, and that operating outside that range may cause improper temperatures. {a("wp_loc", "Source: Whirlpool, proper location")}. NOAA’s 1991–2020 climate normals for Phoenix Sky Harbor — the official normals station we use across our Phoenix pages — put the average daily high at 104.2 °F in June, 106.5 °F in July, and 105.1 °F in August, with about 111 days a year at 100 °F or hotter. {a("noaa", "Source: NOAA NCEI monthly normals, Phoenix Sky Harbor (USW00023183)")}. Hillside’s Peoria page says it sees a lot of refrigerator calls in Peoria, especially in the summer months. If a garage unit only warms up on hot afternoons, put a thermometer in the garage then; the location may be the problem rather than a part. Your owner’s manual says whether your model is rated for a garage.</p>

      <h2>5. Quick checks from Whirlpool’s “Not Cooling” page</h2>
      <p>Your model may differ, so check your owner’s manual. {a("wp_cool", "Source: Whirlpool, Not Cooling")}.</p>
      <ol>
        <li><strong>Controls:</strong> if you change them, wait at least 24 hours before adjusting again.</li>
        <li><strong>Just installed or just moved?</strong> Allow 24 hours for the freezer to reach temperature, and check that the doors seal and no packaging is in the way.</li>
        <li><strong>Air vents:</strong> do not block the vents inside with food packages.</li>
        <li><strong>Condenser coils:</strong> in a dusty home or one with pets, the coils may need cleaning as often as every other month. Unplug the refrigerator first, remove the base grille, vacuum with a soft brush, and replace the grille.</li>
        <li><strong>Big grocery run or lots of door openings?</strong> It can take several hours for the temperature to settle after adding a lot of warm food.</li>
      </ol>

      <h2>6. If a tech says “sealed system”</h2>
      <p>The sealed system is the compressor, coils, and refrigerant. EPA rules require technicians who add or remove refrigerant from a household refrigerator to hold Section 608 certification (Type I or Universal), and that refrigerant can only be sold to certified technicians or their employers. {a("epa608", "EPA: Section 608 certification")}; {a("epasales", "EPA: refrigerant sales restriction")}. Not every shop does this work: Kaelric’s homepage lists sealed-system or refrigerant work among the jobs it does not take on {a("kael_home", "(Kaelric homepage)")}, while MENMAX lists compressor service among its refrigerator services. Ask for a written quote and weigh it against the refrigerator’s age with our <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair-or-replace guide</a>.</p>

      <h2>7. Shops that list refrigerator repair and serve Peoria ({len(shops)})</h2>
      <p>Every shop below is in our directory and lists refrigerator repair. Each one names Peoria on its own website, or is based in Peoria (MENMAX) or keeps a Peoria office (Tiger). We re-checked each shop’s own website on December 17, 2026; fees and hours are copied from those pages and can change, so confirm by phone. Peoria-based shops are listed first. Not ranked. Built-in refrigerator? Elite, Lux, and Appliance Care &amp; Repair name Sub-Zero on the pages we opened, and Tiger’s Peoria page names built-in and counter-depth refrigerators; see our <a href="{e(sz)}">Sub-Zero page</a> and ask about your exact model. Far-north Peoria, Vistancia, or near Lake Pleasant? Ask whether your address is inside the shop’s area; Kaelric, for example, lists Peoria ZIPs 85345, 85381, 85382, and 85383.</p>
      <div class="table-scroll">
      <table>
        <thead><tr><th scope="col">Shop</th><th scope="col">Phone</th><th scope="col">What the site says about refrigerators and Peoria</th><th scope="col">Published fee and terms</th><th scope="col">Published hours</th><th scope="col">Source</th></tr></thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
      </div>
      <p>Not on this list: Arizona Freeze, ProMaster, Red &amp; White, Hometech, and All City are in our directory, but their websites did not name Peoria when we checked on December 17, 2026, so we left them off. They may still serve Peoria; ask when you call.</p>
    </article>
    <section class="section">
      <div class="grid grid-2">{cards}</div>
    </section>
    <article class="prose">
      <h2>8. Before you book</h2>
      <ul>
        <li><strong>Ask what the visit costs for your address.</strong> Shops above that publish a number include Tiger (service charge from $139.95, non-refundable, applied toward the repair), Valley Services ($129 diagnostic, waived with repair), Appliance Care &amp; Repair ($125 dispatch fee, waived with repair), Valley Wide ($95 service call, free with repair), and Robby’s ($75, waived with repair). Several others say the fee is waived or applied to the repair without giving an amount on the page we opened, and MENMAX publishes free diagnostics only as part of its optional memberships. Compare more on our <a href="{e(href(page, PHX_FEES_PATH))}">Phoenix-area service-call fees</a> page.</li>
        <li><strong>Get the quote before work starts.</strong> Tiger, Hillside, Valley Services, Valley Wide, and Kaelric say they price the repair after the diagnosis and before any work. Ask for it in writing, with parts and labor and the warranty terms.</li>
        <li><strong>Compare warranties.</strong> Hillside publishes a 90-day labor warranty on its Peoria page; Tiger’s pricing page lists a 1-year labor warranty and a 90-day parts warranty, with exclusions; Valley Services’ Peoria page says repairs carry a 1-year parts and labor warranty. Read the fine print.</li>
        <li><strong>Check a license claim.</strong> Some shops publish an Arizona Registrar of Contractors (ROC) number, often because they also do HVAC work. We record it as the shop’s claim; you can confirm it in the <a href="{e(roc_search)}" rel="noopener noreferrer">ROC contractor search</a>. Our <a href="{e(href(page, "/guides/check-arizona-roc-license/"))}">Arizona ROC guide</a> walks through it.</li>
        <li><strong>Still under warranty?</strong> Call the manufacturer or the store you bought it from first. If the manufacturer’s authorized technician cannot come for days, ask the manufacturer what it allows in the meantime before paying an independent shop.</li>
        <li><strong>Searching “refrigerator repair Peoria AZ”?</strong> Not every result is a local shop. Our checklist for <a href="{e(href(page, LEADMILL_PATH))}">spotting a lead-generation site</a> shows what to look for before you call.</li>
      </ul>
      <p>More options: the full <a href="{e(peoria)}">Peoria directory page</a> (washers, dryers, dishwashers, and more), <a href="{e(glendale)}">Glendale</a>, <a href="{e(glendale_fridge)}">refrigerator repair in Glendale</a>, <a href="{e(gilbert_fridge)}">refrigerator repair in Gilbert</a>, and <a href="{e(phx_fridge)}">refrigerator repair across the Phoenix metro</a>.</p>
      <p class="note">Run a Peoria-area shop that repairs refrigerators and is not here? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> or email contact@indieappliancerepair.com.</p>
    </article>
    <article class="prose">
      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li>{a("fsis", "USDA FSIS — Refrigeration &amp; Food Safety")} (accessed {acc("fsis")})</li>
          <li>{a("outage", "FoodSafety.gov — Food Safety During Power Outage")} (accessed {acc("outage")})</li>
          <li>{a("pe_emerg", "City of Peoria — Emergency Numbers (electricity outages: APS and SRP customers)")} (accessed {acc("pe_emerg")}); {a("srp_out", "SRP — Power outages and storm safety")} (accessed {acc("srp_out")})</li>
          <li>{a("pe_wq", "City of Peoria — Water Quality (reports and interactive water hardness map)")}, {a("pe_reports", "Water Quality Reports")}, and {a("pe_2025", "2025 Water Quality Report")} (accessed {acc("pe_wq")})</li>
          <li>{a("wp_filter", "Whirlpool Product Help — Does the water filter need to be replaced?")} and {a("wp_filter2", "Replace Filter")} (accessed {acc("wp_filter")})</li>
          <li>{a("wp_loc", "Whirlpool Product Help — Proper location and environment for a refrigerator")} (accessed {acc("wp_loc")})</li>
          <li>{a("noaa", "NOAA NCEI — 1991–2020 monthly normals, Phoenix Sky Harbor (USW00023183), PDF")} (accessed {acc("noaa")})</li>
          <li>{a("wp_cool", "Whirlpool Product Help — Not Cooling (refrigerators)")} (accessed {acc("wp_cool")})</li>
          <li>{a("epa608", "U.S. EPA — Section 608 Technician Certification Requirements")} and {a("epasales", "Refrigerant Sales Restriction")} (accessed {acc("epa608")})</li>
          <li>{a("kael_home", "Kaelric — homepage")}, {a("acr_store", "Appliance Care &amp; Repair — Phoenix storefront (dispatch fee)")}, and {a("tiger_price", "Tiger — repair pricing")} (shop claims, accessed {accessed})</li>
          {"".join(f'<li><a href="{e(checked[l["slug"]][3])}" rel="noopener noreferrer">{e(l["name"])} — refrigerator services, Peoria service area, fees, and hours</a> (accessed {accessed})</li>' for l in shops)}
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"Fridge not cooling in Peoria, AZ? Food-safety steps, APS/SRP outage numbers, Peoria water hardness and ice checks, and {len(shops)} shops with fees.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Refrigerator repair shops that serve Peoria, AZ",
        "numberOfItems": len(shops),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": absolute_url(listing_url(l))}
            for i, l in enumerate(shops)
        ],
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "How long is food safe if my refrigerator stops cooling?",
             "acceptedAnswer": {"@type": "Answer", "text": "The USDA says food held above 40 °F for more than 2 hours should not be eaten. FoodSafety.gov says a closed refrigerator keeps food safe for up to 4 hours without power, and a full freezer about 48 hours (24 if half full). Use an appliance thermometer and keep the doors shut."}},
            {"@type": "Question", "name": "Is Peoria on APS or SRP power?",
             "acceptedAnswer": {"@type": "Answer", "text": "Both serve parts of Peoria. The City of Peoria's Emergency Numbers page lists electricity outage contacts for APS customers at (602) 371-7171 and for SRP customers at (602) 236-8811. SRP's own outage page gives (602) 236-8888, 24 hours a day. Check the company name on your electric bill."}},
            {"@type": "Question", "name": "How hard is Peoria's water?",
             "acceptedAnswer": {"@type": "Answer", "text": "The City of Peoria's Water Quality page links an interactive water hardness map so you can look up your part of the city. The city's 2025 Water Quality Report does not give a single hardness figure, but lists calcium at 31-130 mg/L (average 58) and magnesium at 19-48 mg/L (average 33.5). Some Peoria residents are served by private water companies, so check your water bill. A clogged water filter can slow a dispenser or make small ice."}},
            {"@type": "Question", "name": "What does a refrigerator service call cost in Peoria?",
             "acceptedAnswer": {"@type": "Answer", "text": "Only what shops publish: on December 17, 2026, Tiger listed a service charge starting at $139.95 applied toward the repair, Valley Services a $129 diagnostic waived with repair, Appliance Care & Repair a $125 dispatch fee waived with repair, Valley Wide a $95 service call free with repair, and Robby's a $75 service fee waived with repair. Other shops did not publish an amount on the pages we opened. Confirm by phone."}},
        ],
    })
    crumbs = [("/", "Home"), ("/phoenix/", "Phoenix"), ("/phoenix/peoria/", "Peoria"), (PEORIA_FRIDGE_PATH, "Refrigerator repair")]
    write_page(page, layout(page, "Refrigerator Repair in Peoria, AZ: Local Shops & Fees",
                            desc, body, "phoenix", crumbs, extra_head=schema + faq))

def page_compare() -> None:
    page = "compare/independent-vs-chains/index.html"
    body = f"""
    <article class="prose hero">
      <p class="kicker">Comparison</p>
      <h1>Independent appliance techs vs. Sears, Mr. Appliance, and lead marketplaces</h1>
      <p class="lede">This is a comparison of how you hire someone, not a claim that every independent is better than every national brand. Quality varies in both groups. Confirm licensing, insurance, and price with the company you call.</p>
      <h2>What is different</h2>
      <table>
        <thead><tr><th></th><th>Independent / local shop</th><th>National chain or lead marketplace</th></tr></thead>
        <tbody>
          <tr><th scope="row">Who you call</th><td>The shop or owner, using the number they publish.</td><td>A national or regional dispatch line, or a form that may be sold as a lead to one or more providers.</td></tr>
          <tr><th scope="row">Who shows up</th><td>Often the owner or a technician employed by that local business. Ask if you want to be sure.</td><td>May be an employee, a franchisee, or a subcontractor, depending on the brand and market.</td></tr>
          <tr><th scope="row">Price and warranty</th><td>Set by that shop. Several Phoenix listings publish a service-call fee and whether it is waived with a repair.</td><td>Set by the chain, franchise, or the individual provider who buys the lead. Terms vary; read them for the company that actually visits.</td></tr>
          <tr><th scope="row">Accountability</th><td>A local reputation, plus the license or registration that applies where the work is done. In Arizona, that is often a Registrar of Contractors license. In California, appliance repair dealers must register with the Bureau of Household Goods and Services (BHGS). Some shops publish those numbers; you should still look them up in the official state search.</td><td>Brand policies plus whatever license the visiting company holds. A familiar logo is not the same thing as a local license check.</td></tr>
        </tbody>
      </table>
      <h2>About Angi, Thumbtack, and similar platforms</h2>
      <p>These can be a way to find names, but they are usually paid lead or advertising products. The technician may have paid to be introduced to you. That does not make them unqualified; it does mean you should still interview the shop as if you had found them yourself — ask who is coming, what the visit costs, and how warranty work is handled. In California, see our <a href="{e(href(page, "/guides/spot-a-lead-mill-repair-site/"))}">checklist for spotting a lead-generation repair site</a>.</p>
      <h2>Factory service and luxury brands</h2>
      <p>Some independents in our Phoenix list say they are factory-authorized or preferred providers for brands such as Viking, Sub-Zero, or U-Line. That is the shop's claim, sourced from its website. Manufacturer factory service is a different path and can be the right one if the appliance is in warranty. We are not a manufacturer directory.</p>
      <h2>Find a Phoenix independent</h2>
      <p><a href="{e(href(page, "/phoenix/"))}">Browse the Phoenix directory</a> and call a shop that lists your appliance. Or read how we decide <a href="{e(href(page, "/guides/repair-vs-replace/"))}">whether to repair or replace</a>.</p>
      {aff_box(page, "parts-common")}
      {aff_box(page, "tools")}
    </article>
    """
    desc = fit_seo("How hiring an independent appliance technician differs from calling a national chain or submitting a form on a lead marketplace.", 155)
    crumbs = [("/", "Home"), ("/compare/independent-vs-chains/", "Independent vs. chains")]
    write_page(page, layout(page, "Independent Appliance Repair vs Sears, Angi & Chains", desc, body, "compare", crumbs))


def page_subzero() -> None:
    page = "best/sub-zero/index.html"
    mentioned = []
    for l in listings_for_metro("phoenix"):
        brands = [b.lower() for b in (l.get("brands") or [])]
        note = (l.get("brandsNote") or "").lower()
        facts = " ".join(l.get("facts") or []).lower()
        if "sub-zero" in brands or "sub zero" in note or "sub-zero" in note or "sub-zero" in facts:
            mentioned.append(l)
    cards = "".join(listing_card(page, l) for l in mentioned)
    body = f"""
    <header class="hero">
      <p class="kicker">Brand page · not a ranked “best of”</p>
      <h1>Phoenix shops that list Sub-Zero service</h1>
      <p class="lede">These {len(mentioned)} listings mentioned Sub-Zero on a website we opened. That is not a ranking, an endorsement, or proof of factory authorization. Some shops specialize in luxury brands; others list Sub-Zero among many major brands. Confirm authorization and parts access when you call.</p>
    </header>
    <p class="note">In California? See <a href="{e(href(page, "/best/sub-zero/riverside-county/"))}">Riverside County shops that list Sub-Zero and Wolf</a>.</p>
    <p class="note">We titled this section carefully on purpose. “Best for Sub-Zero” searchers often want a specialist, but we will not invent a winner. If a shop claims factory authorization or exclusive specialty, that claim is quoted on its profile and sourced.</p>
    <section class="section">
      <h2>Listings that mention Sub-Zero</h2>
      <div class="grid grid-2">{cards}</div>
    </section>
    {sponsorship_box(page, "Sub-Zero")}
    {aff_box(page, "parts-common", extra_intro=(
        "Specialty brands sometimes need OEM or specialty parts. These general parts catalogs are reserved "
        "affiliate slots — not a claim that they stock every Sub-Zero part."
    ))}
    {aff_program_unit(page, "choicehomewarranty")}
    """
    desc = fit_seo(
        f"{len(mentioned)} independent Phoenix-metro shops whose own websites mention Sub-Zero service. Not a ranked list.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Phoenix appliance shops that list Sub-Zero service",
        "numberOfItems": len(mentioned),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": listing_url(l)}
            for i, l in enumerate(mentioned)
        ],
    })
    crumbs = [("/", "Home"), ("/best/sub-zero/", "Shops that list Sub-Zero")]
    write_page(page, layout(page, "Phoenix Sub-Zero Repair — Independent Shops That List It", desc, body, "guides", crumbs, extra_head=schema))


RC_SUBZERO_PATH = "/best/sub-zero/riverside-county/"
COACHELLA_AREAS = {"Palm Springs", "Palm Desert", "Cathedral City", "Rancho Mirage", "Indian Wells",
                   "La Quinta", "Indio", "Coachella", "Bermuda Dunes", "Thousand Palms", "Desert Hot Springs", "Thermal"}
LUXURY_BRANDS = ["Viking", "Thermador", "Miele", "Dacor", "GE Monogram", "Gaggenau", "Cove", "Fisher & Paykel",
                 "U-Line", "Scotsman", "Perlick", "Marvel", "Liebherr", "BlueStar", "Lacanche", "La Cornue", "Bertazzoni", "Asko"]


def _brand_has(listing: dict, name: str) -> bool:
    return any(name.lower() == (b or "").lower() for b in (listing.get("brands") or []))


def page_rc_subzero() -> None:
    """Riverside County: listings whose own sites name Sub-Zero (and Wolf), split Coachella Valley vs. west county."""
    page = "best/sub-zero/riverside-county/index.html"
    accessed = "2026-11-27"
    mentioned = [l for l in listings_for_metro("riverside-county") if _brand_has(l, "Sub-Zero")]
    def is_desert(l: dict) -> bool:
        base = (l.get("address") or {}).get("city") or ""
        return base in COACHELLA_AREAS
    desert = [l for l in mentioned if is_desert(l)]
    west = [l for l in mentioned if not is_desert(l)]
    wolf = [l for l in mentioned if _brand_has(l, "Wolf")]
    # Shops whose site shows a Wolf logo in a brand strip but does not name Wolf in text (checked 2026-11-27).
    wolf_logo_only = {"quick-n-easy-appliance"}
    if not mentioned:
        return

    # Shop-specific notes copied from each shop's own site (re-checked on the access date above).
    notes = {
        "desertech-appliance-service": ("Says it is not warranty-authorized for Sub-Zero or Wolf and provides out-of-warranty service on all Sub-Zero and Wolf products; says it was factory trained from 1989 to 2008 on Sub-Zero 300, 500, 600, and 700 series, and backs repairs with a one-year parts and labor warranty.", "https://desertech.net/"),
        "solvanta-home-services": ("Family-owned Palm Springs company; its brand list is one of the longest we have seen (Sub-Zero, Wolf, Cove, Viking, Thermador, Miele, Gaggenau, and more). Service-call fee waived when you proceed.", "https://www.solvanta-appliancerepair.com/"),
        "quick-n-easy-appliance": ("Names Sub-Zero, Viking, Miele, and Bosch in its text, and its homepage brand strip includes a Wolf logo; publishes a service call starting at $75, applied toward labor if you proceed, and a 90-day parts and labor warranty.", "https://www.quickneasy.net/"),
        "synergy-appliance-repair": ("Locally owned, Palm Desert based; names Sub-Zero and Viking among its brands. No Wolf mention on the page we opened.", "https://synergyservice.co/about"),
        "av-appliance-repair": ("Names Sub-Zero, Viking, and Thermador built-in refrigerators; publishes a higher service-call price for built-in refrigerators ($85) than for standard refrigerators ($65), waived with a repair.", "https://avappliancerepair.com/appliance-service-call-pricing/"),
        "tims-fridge-repair": ("Refrigerator and freezer specialist; Sub-Zero, Thermador, Viking, Wolf, and Dacor appear in its brand list. Publishes an $80 residential diagnostic applied to the repair.", "https://chillynow.com/"),
        "jim-appliance-repair": ("Sub Zero and Wolf appear in a long brand list on its appliance-repair page; family-owned since 1999.", "https://jimappliances.com/services/appliance-repair/"),
        "mg-service": ("Owner-operated; Sub-Zero and Wolf are named on its homepage. Based in Anaheim Hills (Orange County) and lists west Riverside County cities.", "https://mgserviceappliance.com/"),
        "nash-appliance-group": ("Names Sub-Zero, Wolf, and Viking; publishes a $79 diagnostic waived with repair. No street address on the homepage we opened.", "https://nashappliance.com/"),
    }

    def base(l: dict) -> str:
        return (l.get("address") or {}).get("city") or "Riverside County"

    def rows_for(group: list[dict]) -> str:
        out = []
        for l in group:
            other = [b for b in LUXURY_BRANDS if _brand_has(l, b)]
            note, url = notes.get(l["slug"], ("Sub-Zero appears in the brand list on the shop’s website.", l.get("website") or ""))
            src = f'<a href="{e(url)}" rel="noopener noreferrer">Shop website</a><br><span class="meta">accessed {e(accessed)}</span>' if url else ""
            out.append(
                f'<tr><th scope="row"><a href="{e(href(page, listing_url(l)))}">{e(l["name"])}</a>'
                f'<br><span class="meta">{e(base(l))}</span></th>'
                f'<td>{"Yes" if _brand_has(l, "Wolf") else ("Wolf logo on homepage" if l["slug"] in wolf_logo_only else "Not named")}</td>'
                f'<td>{e(", ".join(other) or "—")}</td>'
                f'<td>{e(note)}</td><td>{src}</td></tr>'
            )
        return "".join(out)

    thead = ('<thead><tr><th scope="col">Shop (base)</th><th scope="col">Wolf named?</th>'
             '<th scope="col">Other high-end brands named</th><th scope="col">What the shop says</th><th scope="col">Source</th></tr></thead>')
    desert_cards = "".join(listing_card(page, l) for l in desert)
    west_cards = "".join(listing_card(page, l) for l in west)
    warranty_sz = "https://www.subzero-wolf.com/-/media/files/united-states/product-downloads/sub-zero-wolf/misc/sub-zerowarranty.pdf"
    warranty_wolf = "https://www.subzero-wolf.com/-/media/files/united-states/product-downloads/sub-zero-wolf/misc/wf_fci_warranty_res_0918.pdf"
    locator = "https://www.subzero-wolf.com/owners/service-locator"
    certified = "https://www.subzero-wolf.com/owners/factory-certified"
    bhgs = "https://www.bhgs.dca.ca.gov/consumers/ear.html"
    rc = href(page, "/riverside-county/")
    cv = href(page, "/riverside-county/coachella-valley/")
    fridge = href(page, "/riverside-county/refrigerator-repair/")
    body = f"""
    <article class="prose hero">
      <p class="kicker">Brand page · Riverside County, California · not a ranked “best of”</p>
      <h1>Sub-Zero and Wolf repair in Riverside County: independent shops that list them</h1>
      <p class="lede">{len(mentioned)} shops in our Riverside County directory name Sub-Zero on their own websites — {len(desert)} based in the Coachella Valley and {len(west)} serving Riverside, Corona, and the southwest county. {len(wolf)} of them also name Wolf (one more shows a Wolf logo). Before you call any of them, check one thing: if your Sub-Zero or Wolf is still under the factory warranty, the warranty work has to go through factory certified service.</p>
      <p class="note">A brand name on a website is a claim, not proof of factory training or authorization. We list what each shop published, with the date we read it, and we do not rank them. Last checked: November 27, 2026.</p>

      <h2>Still under warranty? Start with Sub-Zero, not a repair shop</h2>
      <p>The Sub-Zero Residential Limited Warranty posted on the Sub-Zero, Wolf, and Cove website says:</p>
      <ul>
        <li><strong>Two years, parts and labor</strong> from the date of original installation, and <strong>five years, parts and labor, on the sealed system</strong> (compressor, condenser, evaporator, drier, and connecting tubing). Service under those warranties “must be performed by Sub-Zero factory certified service.”</li>
        <li><strong>Twelve years, sealed-system parts only.</strong> If you use non-certified service in that period, you have to contact Sub-Zero to get the repaired or replacement parts, and Sub-Zero says it will not reimburse parts bought from non-certified service or other sources.</li>
        <li>To find certified service, the warranty points owners to Sub-Zero customer service (800-222-7820) or the company’s <a href="{e(locator)}" rel="noopener noreferrer">Certified Service Locator</a>.</li>
      </ul>
      <p>Wolf publishes its own warranty. The version for products with factory certified installation covers parts and labor for three years and certain parts (gas burners, heating elements, control boards, and others) for five years, again through Wolf factory certified service. Your coverage depends on your model, install date, and installer, so read the warranty card that came with your appliance.</p>
      <p>Once the warranty is over, you can use any qualified shop. That is where the independents below come in. One of them, DeserTech in the Coachella Valley, says plainly on its homepage that it is not warranty-authorized for Sub-Zero or Wolf and works on them out of warranty — the kind of clear statement worth looking for.</p>

      <h2>Coachella Valley ({len(desert)} shops)</h2>
      <p>Palm Springs, Cathedral City, Rancho Mirage, Palm Desert, Indian Wells, La Quinta, and Indio. Built-in refrigerators here run through long, very hot summers, and DeserTech’s site says it coordinates with property managers and country-club security for owners who are away for the season. See also the <a href="{e(cv)}">Coachella Valley directory page</a>.</p>
      <div class="table-scroll">
      <table>
        {thead}
        <tbody>{rows_for(desert)}</tbody>
      </table>
      </div>
      <div class="grid grid-2">{desert_cards}</div>

      <h2>Riverside, Corona, and southwest Riverside County ({len(west)} shops)</h2>
      <p>Shops based in or serving Corona, Riverside, Temecula, Murrieta, Menifee, and Hemet. Several list Sub-Zero among a long set of mainstream brands rather than as a specialty, so ask about experience with your exact model.</p>
      <div class="table-scroll">
      <table>
        {thead}
        <tbody>{rows_for(west)}</tbody>
      </table>
      </div>
      <div class="grid grid-2">{west_cards}</div>

      <h2>Questions to ask before a tech opens a built-in</h2>
      <ol>
        <li><strong>Is my unit still under warranty?</strong> Find the install date. If it is within the Sub-Zero or Wolf coverage period, call the manufacturer or use the certified locator first.</li>
        <li><strong>Are you factory certified, or independent?</strong> Either can be fine out of warranty — but if a shop says “factory certified” or “authorized,” check its name in the <a href="{e(locator)}" rel="noopener noreferrer">Certified Service Locator</a> yourself.</li>
        <li><strong>Have you worked on my series and model?</strong> Give the model and serial number from the tag. Older built-ins and newer ones use different parts.</li>
        <li><strong>Where do the parts come from?</strong> Sub-Zero says its Factory Certified parts are genuine parts with a one-year replacement warranty (<a href="{e(certified)}" rel="noopener noreferrer">Sub-Zero, Wolf, and Cove factory certified programs</a>). Ask whether a shop uses genuine parts and what warranty it gives on parts and labor.</li>
        <li><strong>Is the service call different for a built-in?</strong> AV Appliance Repair, for example, publishes $85 for a built-in refrigerator visit versus $65 for a standard one. Compare published fees on our <a href="{e(href(page, FEES_PATH))}">Riverside County service-call fees</a> page.</li>
        <li><strong>Will I get a written estimate first?</strong> California’s BHGS says service dealers must give you a written estimate, including the total price, before repairs (<a href="{e(bhgs)}" rel="noopener noreferrer">BHGS consumer guide</a>). Ask for the shop’s BHGS registration and <a href="{e(href(page, BHGS_GUIDE_PATH))}">look it up</a>.</li>
      </ol>

      <h2>Watch for brand-named websites</h2>
      <p>Search “Sub-Zero repair Palm Springs” and you will find sites with the brand name in the web address, a phone number, no street address, and a line in small print saying they are not affiliated with Sub-Zero. That pattern does not prove a site is bad, but it is not a factory service center either. Our checklist for <a href="{e(href(page, LEADMILL_PATH))}">spotting a lead-generation repair site</a> covers what to look for. We have not listed sites like that here.</p>

      <h2>More ways to find a tech</h2>
      <p>Browse the full <a href="{e(rc)}">Riverside County directory</a> or the <a href="{e(fridge)}">Riverside County refrigerator repair</a> page. In Arizona, see <a href="{e(href(page, "/best/sub-zero/"))}">Phoenix-area shops that list Sub-Zero</a>. Related: <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair or replace?</a></p>
      <p class="note">Run a shop that services Sub-Zero or Wolf in Riverside County and is not here? Use the <a href="{e(href(page, "/get-listed/"))}">get listed / corrections page</a> and include the page on your own site that names the brands.</p>
    </article>
    {sponsorship_box(page, "Sub-Zero / Wolf")}
    <article class="prose">
      <section class="sources" aria-label="Sources">
        <h2>Sources</h2>
        <ul>
          <li><a href="{e(warranty_sz)}" rel="noopener noreferrer">Sub-Zero Residential Limited Warranty (PDF, subzero-wolf.com)</a> (accessed {accessed})</li>
          <li><a href="{e(warranty_wolf)}" rel="noopener noreferrer">Wolf Appliance Residential Limited Warranty — With Factory Certified Installation (PDF, subzero-wolf.com)</a> (accessed {accessed})</li>
          <li><a href="{e(locator)}" rel="noopener noreferrer">Sub-Zero, Wolf, and Cove — Certified Service Locator</a> (accessed {accessed})</li>
          <li><a href="{e(certified)}" rel="noopener noreferrer">Sub-Zero, Wolf, and Cove — Factory Certified Programs</a> (accessed {accessed})</li>
          <li><a href="{e(bhgs)}" rel="noopener noreferrer">BHGS — A Consumer Guide to Electronic and Appliance Repair</a> (accessed 2026-11-23)</li>
          {"".join(f'<li><a href="{e(notes[l["slug"]][1])}" rel="noopener noreferrer">{e(l["name"])} — brand list</a> (accessed {accessed})</li>' for l in mentioned if l["slug"] in notes)}
        </ul>
      </section>
    </article>
    """
    desc = fit_seo(
        f"{len(mentioned)} independent Riverside County shops whose own sites name Sub-Zero ({len(wolf)} also name Wolf), plus warranty notes. Not a ranked list.",
        155,
    )
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Riverside County appliance shops that list Sub-Zero service",
        "numberOfItems": len(mentioned),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l["name"], "url": absolute_url(listing_url(l))}
            for i, l in enumerate(desert + west)
        ],
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "Can an independent shop repair my Sub-Zero while it is under warranty?",
             "acceptedAnswer": {"@type": "Answer", "text": "Sub-Zero’s residential limited warranty says service under its two-year full warranty and five-year sealed-system warranty must be performed by Sub-Zero factory certified service. Call Sub-Zero (800-222-7820) or use its Certified Service Locator first. After the warranty ends, you can use any qualified shop."}},
            {"@type": "Question", "name": "Which Riverside County shops list Sub-Zero repair?",
             "acceptedAnswer": {"@type": "Answer", "text": f"{len(mentioned)} shops in our Riverside County directory name Sub-Zero on their own websites as of November 2026: {len(desert)} in the Coachella Valley and {len(west)} serving Riverside, Corona, and southwest Riverside County. A brand name on a website is a claim, not proof of factory authorization."}},
            {"@type": "Question", "name": "Do I need a written estimate for a Sub-Zero repair in California?",
             "acceptedAnswer": {"@type": "Answer", "text": "California’s Bureau of Household Goods and Services says service dealers must give a written estimate, including the total price, before repairs, and must quote any trip charge before the service call."}},
        ],
    })
    crumbs = [("/", "Home"), ("/best/sub-zero/", "Shops that list Sub-Zero"), (RC_SUBZERO_PATH, "Riverside County")]
    write_page(page, layout(page, "Sub-Zero & Wolf Repair in Riverside County, CA",
                            desc, body, "riverside-county", crumbs, extra_head=schema + faq))


def listing_request_mailto(email: str) -> str:
    subject = "Get listed: [business name]"
    body = (
        "Business name:\n"
        "Phone:\n"
        "Website:\n"
        "Cities served:\n"
        "Appliances repaired:\n"
        "Independently owned (yes/no):\n"
        "\n"
        "Anything else we should verify:\n"
    )
    return f"mailto:{email}?subject={quote(subject, safe='')}&body={quote(body, safe='')}"


def obfuscate_email_html(email: str) -> str:
    user, _, domain = email.partition("@")
    return f"{e(user)}&#64;{e(domain)}"


def page_get_listed() -> None:
    page = "get-listed/index.html"
    email = (site.get("contactEmail") or "").strip()
    if "@" not in email:
        raise SystemExit("Set contactEmail in data/site.json")
    user, _, domain = email.partition("@")
    mailto_href = e(listing_request_mailto(email)).replace("@", "&#64;")
    email_html = obfuscate_email_html(email)
    attrs = f'data-user="{e(user)}" data-domain="{e(domain)}"'
    body = f"""
    <header class="hero">
      <p class="kicker">For technicians and shop owners</p>
      <h1>Get listed, or ask about a featured listing</h1>
      <p class="lede">If you are an independent or locally owned appliance repair business serving a city we cover, we want accurate information on this site. Basic listings are free. Featured placements, if we offer them later, will be clearly labeled and will not bury or hide other shops.</p>
    </header>
    <section class="listing-request" aria-labelledby="email-to-list">
      <h2 id="email-to-list">Email us to get listed</h2>
      <p>Email us your shop details and we will verify them before publishing. We list independent and locally owned shops only — not national call centers or lead mills.</p>
      <p>Send your request to <a class="js-listing-email" {attrs} href="{mailto_href}">{email_html}</a>.</p>
      <p><a class="btn btn-primary js-listing-email" {attrs} href="{mailto_href}">Email us to get listed</a></p>
      <p class="fine-print">Your email app will open with the subject “Get listed: [business name]” and a short checklist in the body. Replace the bracketed text with your shop name, fill in the details, and send. A request is not a paid placement and does not guarantee a listing until we verify your information.</p>
      <h3>Please include</h3>
      <ul>
        <li>Business name</li>
        <li>Phone</li>
        <li>Website</li>
        <li>Cities served</li>
        <li>Appliances repaired</li>
        <li>Whether the shop is independently owned</li>
      </ul>
    </section>
    <section class="section prose">
      <h2>What we will and will not do</h2>
      <ul>
        <li>We will verify facts against a public page or a document you provide before publishing.</li>
        <li>We will not invent reviews, ratings, or prices for you.</li>
        <li>A featured listing, if offered, will be marked as paid or featured. It will not be the only way to appear in the directory.</li>
        <li>A brand-specialist sponsorship, if offered, will be labeled as a paid sponsorship and will not be presented as a ranked “best of.”</li>
      </ul>
      <h2>Featured placements</h2>
      <p>Paid featured options may come later. Nothing is for sale now, and no featured or sponsored placements have been sold. If we offer them, they will stay clearly labeled.</p>
      <h2>Already listed?</h2>
      <p>You can add a free “Find us on Indie Appliance Repair” badge that links to your listing page. Copy the HTML from the <a href="{e(href(page, "/for-shops/"))}">for shops badge page</a>.</p>
    </section>
    """
    desc = fit_seo("Request a free listing in the Indie Appliance Repair directory by email. Independent shops only. Featured placements, if offered, stay labeled.", 155)
    crumbs = [("/", "Home"), ("/get-listed/", "Get listed")]
    write_page(page, layout(page, "Get Listed on Indie Appliance Repair (Free for Shops)", desc, body, "get-listed", crumbs))


def page_disclosure() -> None:
    page = "disclosure/index.html"
    live = [prog for prog in AFF_PROGRAMS.values() if aff_is_live(prog)]
    if live:
        items = []
        for prog in live:
            network = prog.get("network") or "an affiliate network"
            geo = (prog.get("geoNote") or "").strip()
            geo_bit = f" {e(geo)}" if geo else ""
            items.append(f"<li><strong>{e(prog.get('name') or prog.get('id'))}</strong> via {e(network)}.{geo_bit}</li>")
        status = f"""      <p><strong>As of {e(TODAY)}, this site includes clearly labeled affiliate links for the programs below.</strong> We may earn a commission if you use those links. Riverside County pages also carry one clearly labeled sponsored banner (see below). There are no sponsored posts.</p>
      <ul>
        {"".join(items)}
      </ul>
      <p>Affiliate links are marked as an advertisement or sponsored link on the page where they appear. A home warranty or product-protection plan is a different product from hiring a local technician, and the company may dispatch its own network.</p>"""
        desc = fit_seo("Affiliate and advertising disclosure for Indie Appliance Repair, including live Choice Home Warranty links via Commission Junction on Phoenix pages.", 155)
    else:
        status = f"""      <p><strong>As of {e(site.get("accessedDate") or TODAY)}, this site has no active affiliate tracking links and no sponsored posts.</strong> We do not currently earn commissions from any retailer or warranty company. Riverside County pages carry one clearly labeled sponsored banner (see below).</p>"""
        desc = fit_seo("Affiliate and advertising disclosure for Indie Appliance Repair. No live tracking links or paid listings as of this build.", 155)
    body = f"""
    <article class="prose hero">
      <p class="kicker">Legal</p>
      <h1>Affiliate and advertising disclosure</h1>
{status}
      <h2>What we may add later</h2>
      <p>If we join additional affiliate programs, we will add clearly labeled links on relevant pages, keep a sponsored label on those links, and update this page so it lists the programs actually in use.</p>
      <p>Priority placements, if approved, are for higher-commission parts catalogs (for example AppliancePartsPros, RepairClinic, or Sears PartsDirect), then tools, then replacement-appliance retailers, then other warranty or product-protection plans. Warranty links stay clearly separated from the advice to call a local technician, because a warranty company may dispatch its own network.</p>
      <h2>DIY guides and Amazon links</h2>
      <p>Our <a href="{e(href(page, "/diy/"))}">DIY repair guides</a> may link to Amazon search results for common tools such as a multimeter or nut driver set. As an Amazon Associate I earn from qualifying purchases. Those links are marked rel=&quot;sponsored nofollow&quot; and appear only on DIY pages, never on directory or shop pages. Part names and numbers in the guides are plain text. We do not currently link to any parts seller's affiliate program from DIY pages.</p>
      <h2>Featured listings and sponsorships</h2>
      <p>B &amp; B Gas &amp; Electric Appliance Repair (Hemet, CA) is a sponsor of this directory. Its banner, marked &ldquo;Sponsored,&rdquo; appears at the top of the Riverside County pages (the county page, city and area pages, and appliance pages) above the shop listings, and not on Phoenix pages. This is an advertisement, and we may be compensated for it. The sponsorship does not change which shops are listed, the order of the listings, or what any profile says; B &amp; B also has a regular listing like every other shop. Ad links carry rel=&quot;sponsored&quot;.</p>
      <p>We may later offer other shops a paid, clearly labeled featured placement on a city or category page, or a labeled brand-specialist sponsorship (for example on a Sub-Zero page). Sponsored placements will not be the only way to appear in the directory, and we will not invent ratings to justify a paid slot.</p>
      <h2>Editorial standard</h2>
      <p>Listing facts come from sources recorded on each profile. We do not sell the right to hide a competitor or to publish a fake review. See <a href="{e(href(page, "/about/"))}">About &amp; method</a>.</p>
    </article>
    """
    crumbs = [("/", "Home"), ("/disclosure/", "Affiliate disclosure")]
    write_page(page, layout(page, "Affiliate and Advertising Disclosure", desc, body, "home", crumbs))


def page_about() -> None:
    page = "about/index.html"
    body = f"""
    <article class="prose hero">
      <p class="kicker">About</p>
      <h1>About Indie Appliance Repair</h1>
      <p class="lede">We are building a small, useful directory of independent appliance technicians — now in Phoenix, Arizona, and Riverside County, California — so homeowners can call a shop directly instead of entering a lead marketplace.</p>
      <h2>Where we cover</h2>
      <p>Phoenix is our first metro: a large, year-round repair market where heat stresses refrigerators and ice makers, with many documented owner-operated shops and no strong consumer directory that organizes independents by city, appliance, and brand. Riverside County is our second: the Inland Empire and Coachella Valley, where California requires appliance repair dealers to register with the Bureau of Household Goods and Services. We will keep adding verified shops and city pages in both areas, then expand to other metros one at a time.</p>
      <h2>How we research a listing</h2>
      <ul>
        <li>We open the business website (or another public page) and record the URL and the date.</li>
        <li>We include only facts stated there: name, phone, website, address, hours, service area, appliances, brands, and published fees or license numbers.</li>
        <li>We do not invent ratings, reviews, prices, or coverage areas. If a street address was not on the official site, we say so.</li>
        <li>National chains and lead-mill landing pages are out of scope for “independent” listings. Multi-office local companies can still appear if they are local businesses rather than a national franchise; the profile will say so.</li>
      </ul>
      <p>This directory currently includes {len(listings_for_metro("phoenix"))} Phoenix-metro businesses and {len(listings_for_metro("riverside-county"))} Riverside County businesses, researched on {e(site.get("accessedDate") or TODAY)}.</p>
      <h2>Get in touch</h2>
      <p>Use the <a href="{e(href(page, "/get-listed/"))}">Get listed</a> page to request an addition or a correction by email. Listings are free for independent and locally owned shops.</p>
    </article>
    """
    desc = fit_seo("How Indie Appliance Repair researches listings, why Phoenix and Riverside County are the first markets, and what we will not invent.", 155)
    crumbs = [("/", "Home"), ("/about/", "About")]
    write_page(page, layout(page, "About Indie Appliance Repair, an Independent Directory", desc, body, "home", crumbs))



# ---------------------------------------------------------------------------
# DIY section (/diy/). Amazon tool links appear ONLY on these pages.
# ---------------------------------------------------------------------------
DIY_PATH = "/diy/"
DIY_DRYER_PATH = "/diy/dryer-not-heating/"
DIY_UPDATED = "2026-12-03"
AMAZON_CFG = affiliates_cfg.get("amazon", {}) or {}
AMAZON_TAG = (AMAZON_CFG.get("tag") or "").strip()


def amazon_search_link(query: str, label: str) -> str:
    url = "https://www.amazon.com/s?k=" + quote(query, safe="")
    if AMAZON_TAG:
        url += "&tag=" + quote(AMAZON_TAG, safe="")
    return f'<a href="{e(url)}" rel="sponsored nofollow noopener" target="_blank">{e(label)}</a>'


def diy_disclosure_html(page_file: str) -> str:
    """Intentionally empty: see SITE RULE at top of file (no inline affiliate disclosures)."""
    return ""


def amazon_product_html(key: str, note: str = "") -> str:
    """Specific Amazon product link + official Associates image-widget thumbnail (DIY pages only)."""
    prod = (AMAZON_CFG.get("products") or {})[key]
    asin, title = prod["asin"], prod["title"]
    tag = quote(AMAZON_TAG, safe="")
    url = f"https://www.amazon.com/dp/{asin}?tag={tag}"
    img = prod["imageUrl"]  # explicit stored CDN URL; never P/{asin} (1x1 GIF for newer ASINs) or the adsystem widget
    return (
        f'<a class="diy-thumb" href="{e(url)}" rel="sponsored nofollow noopener" target="_blank">'
        f'<img src="{e(img)}" alt="{e(title)}" width="100" height="100" loading="lazy" decoding="async"></a>'
        f'<span><a href="{e(url)}" rel="sponsored nofollow noopener" target="_blank">{e(title)}</a>{(" " + note) if note else ""}</span>'
    )


def amazon_part_html(key: str, note: str, search_q: str, search_label: str) -> str:
    """Model-specific part: one real example listing plus a tagged Amazon search link (DIY pages only)."""
    return amazon_product_html(key, note + " " + amazon_search_link(search_q, search_label))


def page_diy_hub() -> None:
    page = "diy/index.html"
    phx = href(page, "/phoenix/")
    rc = href(page, "/riverside-county/")
    guide_cards_list = []
    for g in DIY_GUIDES:
        d_img, d_alt, d_contain = DIY_MEDIA.get(g["slug"], ("/assets/media/technician-multimeter.webp", g["title"], False))
        cont_cls = " bento-tile-media--contain" if d_contain else ""
        guide_cards_list.append(
            f'<article class="diy-card">'
            f'<div class="diy-card-media{cont_cls}"><img src="{e(href(page, d_img))}" alt="{e(d_alt)}" loading="lazy" decoding="async"></div>'
            f'<div class="diy-card-body"><h3><a href="{e(href(page, g['path']))}">{e(g["title"])}</a></h3>'
            f'<p>{e(g["blurb"])}</p><p class="meta">{e(g["meta"])}</p>'
            f'<a class="btn btn-primary" href="{e(href(page, g['path']))}">Read the guide</a></div></article>'
        )
    guide_cards = "".join(guide_cards_list)
    body = f"""
    <header class="dir-hero">
      <div>
        <p class="kicker">DIY appliance fixes</p>
        <h1>DIY appliance repair guides: simple fixes, and when to call a pro</h1>
        <p class="lede">Some appliance problems are a lint-clogged vent or a $17 fuse. Others are not safe for a homeowner. These guides cover the first kind, in plain steps, and tell you plainly when to stop and call an independent local technician instead.</p>
        {diy_disclosure_html(page)}
      </div>
      {media_figure_html(page, "/assets/media/technician-multimeter.webp", "Digital multimeter for appliance diagnostics", eager=True)}
    </header>
    <section class="section">
      <div class="section-head">
        <h2>Step-by-step guides</h2>
        <p class="lede">{len(DIY_GUIDES)} practical troubleshooting guides with clear safety cutoffs.</p>
      </div>
      <div class="grid grid-2">{guide_cards}</div>
    </section>
    <article class="prose safety-box">
      <h2>When to call a professional (any appliance)</h2>
      <p>Stop and call a technician if any of these apply. There is no shame in it, and some are real safety issues.</p>
      <ul>
        <li>You smell gas or hear hissing. Leave the area and call your gas utility first.</li>
        <li>The job touches refrigerant, a sealed system, a compressor, or a capacitor.</li>
        <li>You see scorched or melted wiring, sparks, or a breaker that keeps tripping.</li>
        <li>You cannot be sure the power is off, or the appliance is hardwired and you do not know how to isolate it.</li>
        <li>There is water near live electrical parts, or a leak you cannot stop.</li>
        <li>You replaced a part and the same symptom is back, or a new part blew right away. The cause is still undiagnosed.</li>
        <li>The appliance is heavy, built in, or in a tight space and you cannot move it without straining the cord, gas line, or water line.</li>
        <li>It is under warranty or owned by your landlord. A DIY repair may cost you coverage, and a landlord should arrange the repair.</li>
      </ul>
      <h2>Before any DIY repair</h2>
      <ol>
        <li>Unplug the appliance (and shut off water or gas where it applies) before you open any panel.</li>
        <li>Find the model and serial number. Parts are model-specific, and a wrong part is the most common reason a repair fails.</li>
        <li>Take photos of every wire and hose before you disconnect it.</li>
        <li>Wear work gloves. Sheet metal inside appliances is sharp.</li>
        <li>Never bypass a safety fuse, switch, or thermostat.</li>
      </ol>
      <h2>Prefer to hire someone?</h2>
      <p>Browse independent, locally owned shops in the <a href="{e(phx)}">Phoenix, AZ directory</a> or the <a href="{e(rc)}">Riverside County, CA directory</a>. If a repair site looks local but you cannot find a street address, read how to <a href="{e(href(page, LEADMILL_PATH))}">spot a lead-generation site</a>.</p>
    </article>
    """
    desc = fit_seo("DIY appliance repair guides with safety steps, parts lists and clear 'when to call a pro' advice: dryer, dishwasher, washer, ice maker, refrigerator, gas and electric oven.", 155)
    schema = ld_json({
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": "DIY appliance repair guides",
        "url": absolute_url(DIY_PATH),
        "description": desc,
        "hasPart": [{"@type": "Article", "name": g["h1"], "url": absolute_url(g["path"])} for g in DIY_GUIDES],
    })
    crumbs = [("/", "Home"), (DIY_PATH, "DIY fixes")]
    write_page(page, layout(page, "DIY Appliance Repair Guides: Safe Fixes, When to Call a Pro", desc, body, "diy", crumbs, extra_head=schema))


def page_diy_dryer() -> None:
    page = "diy/dryer-not-heating/index.html"
    phx = href(page, "/phoenix/")
    rc = href(page, "/riverside-county/")
    hub = href(page, DIY_PATH)
    src = {
        "fuse": "https://www.partselect.com/PS11741460-Whirlpool-WP3392519-Dryer-Thermal-Fuse.htm",
        "rc": "https://www.repairclinic.com/Repair-Library/Article/70/I-Can-Fix-This-Myself",
        "ifixit": "https://www.ifixit.com/Troubleshooting/Dryer/Electric+Dryer+Not+Heating/479829",
    }

    def x(key: str, label: str) -> str:
        return f'<a href="{e(src[key])}" rel="noopener noreferrer" target="_blank">{label}</a>'

    body = f"""
    <article class="prose hero">
      <p class="kicker">DIY guide · Dryers</p>
      <h1>Dryer not heating: how to find the cause and fix it</h1>
      <p class="lede">Your dryer tumbles but the clothes come out damp and cool. On an electric dryer the cause is usually restricted airflow that blew the thermal fuse, or a failed heating element. This guide takes the checks in the order that costs the least, and tells you when to stop.</p>
      <p class="meta">Electric dryers · Easy to medium · about 1 to 2 hours including vent cleaning · Last updated December 3, 2026</p>
      {diy_disclosure_html(page)}

      <h2>Safety first</h2>
      <ul>
        <li><strong>Unplug the dryer before you remove any panel.</strong> An electric dryer uses 240 volts, and the terminals can stay live even when the dryer looks dead.</li>
        <li><strong>Gas dryers: be careful, and know where DIY stops.</strong> If your dryer has a flexible gas line (it will have a gas supply pipe and shutoff valve behind it), you can safely check the lint screen and clear the vent. Do not repair the igniter, gas valve, or burner, and do not pull or kink the gas line when you move the dryer. If you smell gas at any point, leave the home and call your gas utility.</li>
        <li><strong>Never bypass or jumper a blown thermal fuse.</strong> It is the last safety device between a clogged dryer and a fire.</li>
        <li>Wear work gloves. The metal edges inside a dryer cabinet are sharp.</li>
      </ul>

      <h2>Pre-repair checklist (before you buy anything)</h2>
      <ol>
        <li><strong>Electric or gas?</strong> A large three- or four-prong plug and a heavy cord means electric. A normal-looking plug plus a gas pipe means gas.</li>
        <li><strong>Check the breakers.</strong> An electric dryer runs on a double breaker. If only half has tripped, the drum turns (120 volts) but there is no heat (needs 240).</li>
        <li><strong>Check the settings.</strong> Run a timed dry on the highest heat setting. Some cycles are low-heat or air-only by design.</li>
        <li><strong>Check the lint screen.</strong> Hold it up to the light. If it is coated with a film (often from dryer sheets), wash it with soap and a brush, rinse, and dry it completely.</li>
        <li><strong>Test airflow.</strong> With the dryer running on heat, go outside and feel the exhaust at the vent cap. A weak puff means the airflow is restricted, and that is the likely reason the fuse blew.</li>
        <li><strong>Find your model and serial number.</strong> It is usually on a label inside the door frame or on the back panel. Parts differ by model.</li>
        <li><strong>Plan the work area.</strong> Check that you can pull the dryer out without stretching the power cord, the vent duct, or a gas line.</li>
        <li><strong>Take a photo of the wiring</strong> before you disconnect anything.</li>
      </ol>

      <h2>Tools and supplies</h2>
      <p>Most of these are common household tools. The multimeter is the one you will likely need to buy. The links below go to specific products we picked, so you can compare before buying.</p>
      <ul class="diy-tools">
        <li>{amazon_product_html("multimeter", "The tool that tells you which part failed.")}</li>
        <li>{amazon_product_html("nut-driver", "Most dryer cabinets hold together with 1/4 in. or 5/16 in. hex screws.")}</li>
        <li class="diy-plain">Phillips and flathead screwdrivers</li>
        <li>{amazon_product_html("putty-knife", "For releasing the top panel clips on many models.")}</li>
        <li>{amazon_product_html("gloves")}</li>
        <li>{amazon_product_html("vent-brush", "Use it with a vacuum and hose attachment.")}</li>
        <li>{amazon_product_html("transition-duct", "Only if your old duct is crushed or sagging.")}</li>
      </ul>

      <h2>Step-by-step</h2>
      <h3 id="step-1">Step 1. Unplug and pull the dryer out</h3>
      <p>Unplug it. On a gas model, do not disturb the gas line. If the dryer is in a tight alcove and you cannot slide it out without straining the line, stop and call a technician. Disconnect the vent duct at the back and look into it with a flashlight.</p>

      <h3 id="step-2">Step 2. Clear the airflow first</h3>
      <p>A clogged path is the usual reason a thermal fuse blows, so do this before you test or replace parts, or the new part may fail the same way.</p>
      <ul>
        <li>Clean the lint screen slot with a vacuum hose attachment.</li>
        <li>Run the brush through the whole duct from the dryer to the outdoor cap, pulling the lint out as you go.</li>
        <li>Check the outdoor flap opens freely, and that the transition duct behind the dryer is not crushed or sagging.</li>
        <li>If the duct runs up through a wall or roof and you cannot clear it end to end, see the call-a-pro list below.</li>
      </ul>
      <p>Reconnect the duct, plug in the dryer, and run a hot load. If it heats now, you are done. The restriction was the whole problem. If it still does not heat, continue.</p>

      <h3 id="step-3">Step 3. Open the cabinet (power off again)</h3>
      <p>Unplug the dryer again. Remove the rear panel, or on many Whirlpool-family models release the top panel with the putty knife and remove the front. Photograph the layout. You are looking for three things: the thermal fuse (a small white plastic part with two spade terminals, on the blower housing), the heating element box (a metal housing with coiled wire, near the drum outlet), and the thermostats mounted on it.</p>

      <h3 id="step-4">Step 4. Test the thermal fuse</h3>
      <p>Pull the two wires off the fuse (grip the connector, not the wire). Set the multimeter to continuity or the lowest ohms setting and touch one probe to each terminal. A good fuse reads near zero ohms or beeps. No reading means it is blown. A fuse cannot be reset, it has to be replaced. If you have bought a fuse in the past and it blew again quickly, go back to Step 2.</p>

      <h3 id="step-5">Step 5. Test the heating element and thermostats (electric dryers)</h3>
      <p>With the dryer still unplugged and the wires off the element terminals, test continuity between the two element terminals. No reading means a broken coil, and the element needs replacing. Then test each thermostat across its terminals the same way. A good thermostat usually reads continuity at room temperature. Replace only the part that fails the test, because replacing parts by guesswork is the most expensive way to fix a dryer.</p>

      <h3 id="step-6">Step 6. Replace the failed part</h3>
      <p>Use the model-matched part (see the parts list below). Swap one part at a time, match each wire to your photos, and make sure no wire touches bare metal. If the wiring harness or terminals look scorched, melted, or brittle, stop. That is a job for a technician.</p>

      <h3 id="step-7">Step 7. Reassemble and test</h3>
      <p>Replace the panels, reconnect the vent, push the dryer back without crushing the duct, and plug it in. Run a medium-size load on high heat for a full cycle. Check the exhaust at the outdoor cap for strong, warm air.</p>

      <h2>Parts list</h2>
      <p>Always confirm the part against your model number on the seller's lookup, because dryers that look alike use different parts. We list names and numbers as plain text, with no links to parts sellers.</p>
      <table class="cost-table">
        <thead><tr><th>Part</th><th>Example part number</th><th>What we saw</th></tr></thead>
        <tbody>
          <tr><td>Thermal fuse (Whirlpool, Kenmore, KitchenAid, Roper)</td><td>WP3392519 (replaces 3392519, 3388651, 694511, AP6008325)</td><td>$17.15 on PartSelect, listed in stock on December 2, 2026. {x("fuse", "PartSelect listing")}</td></tr>
          <tr><td>Electric heating element (Whirlpool-family)</td><td>WP3398064, also listed as 279838</td><td>Roughly $24 to $50 across several sellers in early December 2026. We did not confirm this one on a single retailer page, so check the fit for your model first.</td></tr>
          <tr><td>High-limit or cycling thermostat</td><td>Varies by model</td><td>Look up with your model number. Replace only if it tests open.</td></tr>
        </tbody>
      </table>
      <p class="note">Prices change. These were seen in early December 2026 and are not quotes or a promise of the lowest price.</p>

      <h2>When to call a professional</h2>
      <ul>
        <li>You smell gas, or the dryer is gas and the problem is the igniter, valve, or burner.</li>
        <li>A new fuse blows again soon after. That points to hidden airflow trouble or a shorted element.</li>
        <li>Wiring or terminals look scorched, melted, or brittle.</li>
        <li>The vent runs up through a wall or roof, or is too long to clear yourself.</li>
        <li>Parts test good but the dryer still does not heat. A control board or a wiring fault needs proper test equipment.</li>
        <li>You cannot move the dryer out without straining the power cord or gas line.</li>
        <li>You are not sure the power is off, or you are uncomfortable working with 240-volt equipment.</li>
      </ul>
      <p>Independent local technicians can do this repair, and an annual vent cleaning prevents a repeat. Browse them in the <a href="{e(phx)}">Phoenix, AZ directory</a> or the <a href="{e(rc)}">Riverside County, CA directory</a>. Before you book, check the <a href="{e(href(page, FEES_PATH))}">Riverside County service-call fees</a> or <a href="{e(href(page, PHX_FEES_PATH))}">Phoenix-area fees</a> some shops publish.</p>

      <h2>Frequently asked questions</h2>
      <h3>Can a thermal fuse be reset?</h3>
      <p>No. It is a one-time device. When it opens it must be replaced, and the airflow problem that caused it must be fixed too.</p>
      <h3>Why does my dryer run but not heat?</h3>
      <p>On an electric dryer the common causes are a blown thermal fuse, a failed heating element, a bad thermostat, or a half-tripped double breaker. A clogged vent is usually behind the first one.</p>
      <h3>Is it worth repairing an old dryer?</h3>
      <p>A $17 fuse is almost always worth fixing. If the repair needs several parts or the dryer is very old, compare the cost with a replacement. See our <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair vs. replace guide</a>.</p>

      <h2>Sources</h2>
      <ul>
        <li>{x("fuse", "PartSelect: Whirlpool WP3392519 dryer thermal fuse")}: description, part number cross-references, and price (December 2, 2026)</li>
        <li>{x("rc", "RepairClinic: I Can Fix This Myself")}: the thermal fuse as the most common dryer part to fail, and the vent and blower cleaning advice</li>
        <li>{x("ifixit", "iFixit: Electric Dryer Not Heating")}: troubleshooting order and continuity testing</li>
      </ul>
      <p class="note">General information, not a diagnosis or professional advice. We wrote this from the sources above and have not had it reviewed by a licensed technician. Appliance work involves electricity and sometimes gas, so if you are unsure, stop and call a pro. Back to <a href="{e(hub)}">all DIY guides</a>.</p>
    </article>
    """
    desc = fit_seo("Dryer not heating? Check the vent, test the thermal fuse and heating element, and replace the failed part. Safety steps, parts, tools, and when to call a pro.", 155)
    steps = [
        ("Unplug and pull the dryer out", "Unplug the dryer. On a gas model do not disturb the gas line. Disconnect the vent duct and look inside it."),
        ("Clear the airflow", "Vacuum the lint screen slot, brush the full duct to the outdoor cap, and check the flap and transition duct."),
        ("Open the cabinet", "With the power off, remove the panels and locate the thermal fuse, heating element, and thermostats. Photograph the wiring."),
        ("Test the thermal fuse", "Remove the wires and check continuity with a multimeter. No continuity means the fuse is blown and must be replaced."),
        ("Test the heating element and thermostats", "Check continuity across the element terminals and each thermostat. Replace only the part that fails."),
        ("Replace the failed part", "Install the model-matched part and reconnect each wire as in your photos."),
        ("Reassemble and test", "Replace panels, reconnect the vent, and run a full cycle on high heat to confirm warm, strong exhaust."),
    ]
    howto = ld_json({
        "@context": "https://schema.org",
        "@type": "HowTo",
        "name": "How to fix an electric dryer that is not heating",
        "description": desc,
        "totalTime": "PT2H",
        "tool": [{"@type": "HowToTool", "name": n} for n in ["Digital multimeter", "Nut driver set", "Phillips and flathead screwdrivers", "Putty knife", "Work gloves", "Dryer vent brush kit"]],
        "supply": [{"@type": "HowToSupply", "name": "Thermal fuse (for example WP3392519, model-matched)"}, {"@type": "HowToSupply", "name": "Heating element (only if it tests open)"}],
        "step": [{"@type": "HowToStep", "position": i + 1, "name": n, "text": t, "url": absolute_url(DIY_DRYER_PATH) + "#step-" + str(i + 1)} for i, (n, t) in enumerate(steps)],
    })
    article = ld_json({
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": "Dryer not heating: how to find the cause and fix it",
        "description": desc,
        "datePublished": DIY_UPDATED,
        "dateModified": DIY_UPDATED,
        "mainEntityOfPage": absolute_url(DIY_DRYER_PATH),
        "author": {"@type": "Organization", "name": "Indie Appliance Repair", "url": absolute_url("/")},
        "publisher": {"@type": "Organization", "name": "Indie Appliance Repair", "url": absolute_url("/")},
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "Can a dryer thermal fuse be reset?", "acceptedAnswer": {"@type": "Answer", "text": "No. It is a one-time device. When it opens it must be replaced, and the airflow problem that caused it must be fixed too."}},
            {"@type": "Question", "name": "Why does my dryer run but not heat?", "acceptedAnswer": {"@type": "Answer", "text": "On an electric dryer the common causes are a blown thermal fuse, a failed heating element, a bad thermostat, or a half-tripped double breaker. A clogged vent is usually behind a blown fuse."}},
            {"@type": "Question", "name": "Is it worth repairing an old dryer?", "acceptedAnswer": {"@type": "Answer", "text": "A thermal fuse costing under $20 is almost always worth fixing. If the repair needs several parts or the dryer is very old, compare the cost with a replacement."}},
        ],
    })
    crumbs = [("/", "Home"), (DIY_PATH, "DIY fixes"), (DIY_DRYER_PATH, "Dryer not heating")]
    write_page(page, layout(page, "Dryer Not Heating? DIY Fix: Thermal Fuse, Element, Vent", desc, body, "diy", crumbs, extra_head=article + howto + faq))


DIY_DISHWASHER_PATH = "/diy/dishwasher-not-draining/"
DIY_WASHER_PATH = "/diy/washer-not-draining/"
DIY_ICEMAKER_PATH = "/diy/ice-maker-not-working/"
DIY_FRIDGE_PATH = "/diy/refrigerator-not-cooling/"
DIY_BAKEIGNITER_PATH = "/diy/oven-bake-igniter-replacement/"
DIY_DRYERDRUM_PATH = "/diy/dryer-drum-not-turning/"
DIY_BAKEELEMENT_PATH = "/diy/electric-oven-not-heating/"
DIY_NEW2_UPDATED = "2026-12-13"
DIY_NEW2_LABEL = "December 13, 2026"
DIY_NEW_UPDATED = "2026-12-06"
DIY_NEW_UPDATED_LABEL = "December 6, 2026"

DIY_GUIDES = [
    {"slug": "dryer-not-heating", "path": DIY_DRYER_PATH, "title": "Dryer not heating",
     "h1": "Dryer not heating: how to find the cause and fix it",
     "blurb": "The dryer tumbles but the clothes stay damp. Clear the airflow, test the thermal fuse and heating element, and replace what failed.",
     "meta": "Electric dryers · Easy to medium · about 1 to 2 hours"},
    {"slug": "dishwasher-not-draining", "path": DIY_DISHWASHER_PATH, "title": "Dishwasher not draining",
     "h1": "Dishwasher not draining: find the clog or the failed pump",
     "blurb": "Dirty water sits in the tub after the cycle. Check the filter, disposal plug, drain hose and air gap, then test and replace the drain pump if it has failed.",
     "meta": "Electric dishwashers · Easy to medium · about 1 to 3 hours"},
    {"slug": "washer-not-draining", "path": DIY_WASHER_PATH, "title": "Washer not draining",
     "h1": "Washer not draining: clear the filter and hose, then check the pump",
     "blurb": "Water stays in the drum. Clean the coin trap or pump filter, check the hose and standpipe, and know when the drain pump is the real problem.",
     "meta": "Front-load and top-load washers · Easy to medium · about 30 minutes to 2 hours"},
    {"slug": "ice-maker-not-working", "path": DIY_ICEMAKER_PATH, "title": "Ice maker not making ice",
     "h1": "Ice maker not making ice: free checks first, then the water inlet valve",
     "blurb": "Most ice maker problems start with a switch, a filter, a frozen fill tube or a warm freezer. Work through the free checks, then test the water inlet valve.",
     "meta": "Refrigerator ice makers · Easy to medium · about 30 minutes to 2 hours"},
    {"slug": "refrigerator-not-cooling", "path": DIY_FRIDGE_PATH, "title": "Refrigerator not cooling",
     "h1": "Refrigerator not cooling: coils, airflow, fan, and where DIY stops",
     "blurb": "Warm food and a cold freezer, or a fridge that just will not keep up. Check the settings, vents, door seal and coils, then the evaporator fan, and stop at the sealed system.",
     "meta": "Household refrigerators · Easy to medium · about 30 minutes to 2 hours"},
    {"slug": "oven-bake-igniter-replacement", "path": DIY_BAKEIGNITER_PATH, "title": "Gas oven bake igniter replacement",
     "h1": "Gas oven not heating: test and replace the bake igniter",
     "blurb": "The oven clicks or glows but never lights, or takes forever to heat. Watch the glow, test the igniter with the power off, and swap it with the gas and power shut off.",
     "meta": "Gas ovens and ranges · Easy to medium · about 30 to 60 minutes"},
    {"slug": "dryer-drum-not-turning", "path": DIY_DRYERDRUM_PATH, "title": "Dryer drum not turning or squealing",
     "h1": "Dryer drum not turning or squealing: replace the belt, idler pulley or rollers",
     "blurb": "The motor runs but the drum will not turn, or the dryer squeals and thumps. Check the belt, idler pulley and rollers, and replace what is worn.",
     "meta": "Electric and gas dryers · Easy to medium · about 1 to 2 hours"},
    {"slug": "electric-oven-not-heating", "path": DIY_BAKEELEMENT_PATH, "title": "Electric oven not heating",
     "h1": "Electric oven not heating: test and replace the bake element",
     "blurb": "The oven is on but stays cool. Check the range's power, inspect and test the bake element with the power off, and replace it if it has failed.",
     "meta": "Electric ovens and ranges · Easy · about 15 to 60 minutes"},
]
DIY_GUIDE_BY_SLUG = {g["slug"]: g for g in DIY_GUIDES}


def diy_x(url: str, label: str) -> str:
    return f'<a href="{e(url)}" rel="noopener noreferrer" target="_blank">{label}</a>'


def diy_related_html(page: str, current_slug: str, slugs: list[str]) -> str:
    items = "".join(
        f'<li><a href="{e(href(page, DIY_GUIDE_BY_SLUG[s]["path"]))}">{e(DIY_GUIDE_BY_SLUG[s]["title"])}</a></li>'
        for s in slugs if s != current_slug
    )
    return (f'<h2>More DIY guides</h2><ul>{items}<li><a href="{e(href(page, DIY_PATH))}">All DIY appliance repair guides</a></li></ul>')


def diy_hire_html(page: str, app_slug: str, app_label: str) -> str:
    phx = href(page, "/phoenix/")
    rc = href(page, "/riverside-county/")
    phx_app = href(page, f"/phoenix/{app_slug}-repair/")
    rc_app = href(page, f"/riverside-county/{app_slug}-repair/")
    return (
        f'<p>Independent local technicians do this repair every day. Browse them in the <a href="{e(phx)}">Phoenix, AZ directory</a> '
        f'or the <a href="{e(rc)}">Riverside County, CA directory</a>, or go straight to '
        f'<a href="{e(phx_app)}">{e(app_label)} repair in Phoenix</a> or <a href="{e(rc_app)}">{e(app_label)} repair in Riverside County</a>. '
        f'Before you book, check the <a href="{e(href(page, FEES_PATH))}">Riverside County service-call fees</a> or '
        f'<a href="{e(href(page, PHX_FEES_PATH))}">Phoenix-area fees</a> some shops publish.</p>'
    )


def diy_write_guide(page, path, seo_title, h1, desc, body, steps, tools, supplies, faqs, howto_name, total_time, updated=None):
    updated = updated or DIY_NEW_UPDATED
    howto = ld_json({
        "@context": "https://schema.org",
        "@type": "HowTo",
        "name": howto_name,
        "description": desc,
        "totalTime": total_time,
        "tool": [{"@type": "HowToTool", "name": n} for n in tools],
        "supply": [{"@type": "HowToSupply", "name": n} for n in supplies],
        "step": [{"@type": "HowToStep", "position": i + 1, "name": n, "text": t, "url": absolute_url(path) + "#step-" + str(i + 1)} for i, (n, t) in enumerate(steps)],
    })
    article = ld_json({
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": h1,
        "description": desc,
        "datePublished": updated,
        "dateModified": updated,
        "mainEntityOfPage": absolute_url(path),
        "author": {"@type": "Organization", "name": "Indie Appliance Repair", "url": absolute_url("/")},
        "publisher": {"@type": "Organization", "name": "Indie Appliance Repair", "url": absolute_url("/")},
    })
    faq = ld_json({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faqs],
    })
    guide_meta = [g for g in DIY_GUIDES if g["path"] == path][0]
    short = guide_meta["title"]
    d_img, d_alt, d_contain = DIY_MEDIA.get(guide_meta["slug"], ("/assets/media/technician-multimeter.webp", short, False))
    fig = media_figure_html(page, d_img, d_alt, eager=True, contain=d_contain, cls="guide-figure")
    if "</header>" in body:
        body = body.replace("</header>", "</header>\n    " + fig, 1)
    else:
        body = fig + "\n" + body
    crumbs = [("/", "Home"), (DIY_PATH, "DIY fixes"), (path, short)]
    write_page(page, layout(page, seo_title, desc, body, "diy", crumbs, extra_head=article + howto + faq))


DIY_COMMON_SRC = {
    "epa608": "https://www.epa.gov/section608/section-608-technician-certification-requirements",
    "epasales": "https://www.epa.gov/section608/refrigerant-sales-restriction",
}


def page_diy_dishwasher() -> None:
    page = "diy/dishwasher-not-draining/index.html"
    hub = href(page, DIY_PATH)
    src = {
        "ifixit": "https://www.ifixit.com/Troubleshooting/Dishwasher/Not+Draining/405193",
        "pump": "https://www.partselect.com/PS11753379-Whirlpool-WPW10348269-Dishwasher-Drain-Pump.htm",
    }

    def x(key, label):
        return diy_x(src[key], label)

    body = f"""
    <article class="prose hero">
      <p class="kicker">DIY guide · Dishwashers</p>
      <h1>Dishwasher not draining: find the clog or the failed pump</h1>
      <p class="lede">Dirty water sits in the bottom of the tub after the cycle ends. Most of the time the cause is a blockage: the filter, the sump, the drain hose, a garbage disposal plug, or the air gap. This guide goes from the free checks to the drain pump, and tells you when to stop.</p>
      <p class="meta">Electric dishwashers · Easy to medium · about 1 to 3 hours · Last updated {DIY_NEW_UPDATED_LABEL}</p>

      <h2>Safety first</h2>
      <ul>
        <li><strong>Turn off the dishwasher's breaker and close its water supply before you replace any electrical part or hose.</strong> iFixit gives the same order. Many dishwashers are hardwired, so there may be no plug to pull. If you cannot be sure the power is off, stop and call a pro.</li>
        <li><strong>Wear cut-resistant gloves before you reach into the tub or sump.</strong> Broken glass is one of the things that jams a drain pump.</li>
        <li><strong>Keep the garbage disposal off.</strong> If you need to reach the disposal inlet to remove a knockout plug, switch the disposal off at the wall and its breaker first. Never put your hand into a disposal.</li>
        <li>Standing water can carry bacteria and food residue. Wipe up spills right away, and do not let water run onto the wiring under the machine.</li>
        <li>A dishwasher is hooked to power, water and a drain. If pulling it out would strain any of the three, or tear into the countertop, stop and call a technician.</li>
      </ul>

      <h2>Pre-repair checklist (before you buy anything)</h2>
      <ol>
        <li><strong>Is it only the dishwasher?</strong> Run the sink faucet. If the sink drains slowly, or water backs up in the sink when the dishwasher runs, the clog is in the home's drain, which is a plumber's job. Most dishwashers share the sink or disposal drain.</li>
        <li><strong>Did the cycle finish?</strong> iFixit suggests checking that the last cycle completed. If your machine has a "Clean" light and it is off, close the door and press Start. Your owner's manual shows how to run a reset or drain cycle. If the machine does not drain after a reset, keep going.</li>
        <li><strong>Run the garbage disposal</strong> if you have one, then flush it with cold water for about 20 seconds so debris moves down the drain (iFixit).</li>
        <li><strong>Was the disposal replaced recently?</strong> A new disposal comes with a knockout plug in the dishwasher inlet. If it was never removed, the dishwasher cannot drain (iFixit).</li>
        <li><strong>Listen.</strong> A loud buzz suggests a blocked or dirty pump. A low hum or squeal also points at the pump. Silence points to power or controls. Write down what you hear and any error code.</li>
        <li><strong>Find your model and serial number.</strong> It is usually on a label on the door edge or tub rim. Check your manual. Parts differ by model.</li>
        <li><strong>Photograph hoses and wire connections</strong> before you disconnect anything.</li>
        <li><strong>Lay down towels</strong> and have a bucket ready.</li>
      </ol>

      <h2>Tools and supplies</h2>
      <p>Most of these are common household tools. The multimeter is the one you will likely need to buy if you get as far as testing the pump. The links below go to specific products we picked, so you can compare before buying.</p>
      <ul class="diy-tools">
        <li>{amazon_product_html("gloves", "For broken glass and sharp edges in the sump.")}</li>
        <li>{amazon_product_html("baster", "Pulls the last water out of the sump. A sponge and cup work too.")}</li>
        <li>{amazon_product_html("headlamp", "Keeps both hands free under the sink and in the tub.")}</li>
        <li>{amazon_product_html("nut-driver", "PartSelect lists a 5/16 in. nut driver for the drain pump swap.")}</li>
        <li>{amazon_product_html("groove-pliers", "For hose clamps and fittings. PartSelect also lists a 5/8 in. wrench.")}</li>
        <li>{amazon_product_html("multimeter", "Tells you whether the drain pump motor has failed.")}</li>
        <li class="diy-plain">Phillips and flathead screwdrivers</li>
        <li class="diy-plain">Towels, a bucket and a shallow pan</li>
      </ul>

      <h2>Step-by-step</h2>
      <h3 id="step-1">Step 1. Power off, water off, and bail the tub</h3>
      <p>Switch off the breaker and close the water supply valve under the sink. Take out the lower rack, and the spray arm if it is in the way (iFixit). Remove standing water with a sponge and bucket, or with the baster. Put towels down in front of the machine.</p>

      <h3 id="step-2">Step 2. Clean the filters and look in the sump</h3>
      <p>The filters sit in the bottom of the tub, and on many models you twist them counter-clockwise and lift them out (iFixit). Clean them under running water and soak them if they are greasy. Underneath is the sump, where water collects before the drain pump pushes it out. Look for broken glass, plastic, labels, seeds and other debris and take out anything that should not be there. Some models have a check valve or check ball under the filters, so make sure it is clean and moves freely (iFixit).</p>

      <h3 id="step-3">Step 3. Check the disposal connection, drain hose and air gap</h3>
      <ul>
        <li><strong>Knockout plug.</strong> If the dishwasher drains into a new disposal, check the inlet where the dishwasher hose connects. iFixit says the plug sits just inside that fitting and has to be removed. Do this only with the disposal switched off at the wall and its breaker. If you are not comfortable, call a pro.</li>
        <li><strong>Hose.</strong> Look for a kink behind or under the machine. If the hose is pinched, straighten it. If it stays kinked, replace it (iFixit).</li>
        <li><strong>Air gap or high loop.</strong> The hose usually runs to an air gap, check valve, or a high loop under the sink before it reaches the disposal or drain. Clear any blockage in the air gap fitting at the sink. iFixit notes air gaps are required by plumbing code in some places and optional in others, so check local rules before you change how it is plumbed.</li>
        <li><strong>Test for a clog.</strong> iFixit's method: with a pan under the connection, take the hose end off the disposal or drain fitting, hold it in a bucket, then fill and drain the dishwasher to see whether a clog blows out. If only a dribble comes out, the hose may need to be pulled and cleaned or replaced, which means sliding the machine out. Remember there is still water in the machine.</li>
      </ul>
      <p>Reconnect everything, restore power and water, and run a short cycle. If it drains now, you are done.</p>

      <h3 id="step-4">Step 4. Inspect the drain pump (power off again)</h3>
      <p>With the power and water off, remove the filters and look at the pump cover under them. iFixit says this plastic cover can often be pried out with a blunt knife or spoon. Take out any blockage and check that the impeller turns freely. If you cannot reach the pump from inside the tub, the kick plate has to come off and the machine may need to be pulled out. If the pump housing is cracked or leaking, replace the pump (iFixit).</p>

      <h3 id="step-5">Step 5. Test the drain pump</h3>
      <p>Disconnect the pump's wires after you photograph them. Set the multimeter to ohms and touch one probe to each terminal. iFixit says a reading of about 15 to 40 ohms means the pump is probably fine. No reading, or a pump that only hums when it should run, points to a failed pump. Specs vary, so check your model's service sheet if you have one. If the pump tests good and the inlet is clear, the problem may be a control board or wiring, which is a job for a technician.</p>

      <h3 id="step-6">Step 6. Replace the drain pump</h3>
      <p>Use the model-matched part (see the parts list below). PartSelect lists a Phillips screwdriver, a 5/16 in. nut driver, a 5/8 in. wrench and a flathead screwdriver for its example pump, and rates the swap "Really Easy, 15 to 30 minutes". Plan on more. One buyer on that page reports about 4 hours including pulling the dishwasher out and putting it back. Swap one part at a time, match each hose and wire to your photos, and replace any cracked hose clamp.</p>

      <h3 id="step-7">Step 7. Reassemble and test</h3>
      <p>Put the filters, spray arm and rack back. Restore water, then power. Run a short cycle with the door closed and watch under the machine and at every hose joint for drips. Confirm the tub empties. If it leaks or still holds water, switch it off and call a pro.</p>

      <h2>Parts list</h2>
      <p>Always confirm the part against your model number on the seller's lookup, because dishwashers that look alike use different pumps. We list names and numbers as plain text, with no links to parts sellers.</p>
      <table class="cost-table">
        <thead><tr><th>Part</th><th>Example part number</th><th>What we saw</th></tr></thead>
        <tbody>
          <tr><td>Drain pump (Whirlpool, KitchenAid, Kenmore, Maytag)</td><td>WPW10348269 (replaces AP6020066, 661662, 8558995, 8565839, W10084573, W10158351, W10348269)</td><td>$62.60 on PartSelect, listed in stock on December 6, 2026. {x("pump", "PartSelect listing")}</td></tr>
          <tr><td>Drain hose, check valve or hose fitting</td><td>Varies by model</td><td>Look up with your model number. Replace only if it is cracked, kinked for good, or the valve will not open.</td></tr>
          <tr><td>Hose clamps</td><td>Varies by model</td><td>Replace any that are cracked or have lost their spring.</td></tr>
        </tbody>
      </table>
      <p class="note">Prices change. These were seen on December 6, 2026 and are not quotes or a promise of the lowest price.</p>

      <h2>When to call a professional</h2>
      <ul>
        <li>Water is leaking under or around the pump, or the pump body is cracked.</li>
        <li>The sink also drains slowly or backs up. That points at the home's drain, so call a plumber.</li>
        <li>The pump tests good, the inlet and hose are clear, and the dishwasher still will not drain. A control board or wiring fault needs proper test equipment.</li>
        <li>A new pump runs but nothing changes, or it growls or screams. Diagnosis was the problem.</li>
        <li>The dishwasher is hardwired and you are not sure how to isolate the power, or you are not comfortable disconnecting plumbing and electrical connections.</li>
        <li>You cannot pull it out without tearing into the countertop, the plumbing or the wiring.</li>
        <li>You see a cut, scorched or melted wire, water damage, or mold.</li>
      </ul>
      {diy_hire_html(page, "dishwasher", "dishwasher")}

      <h2>Frequently asked questions</h2>
      <h3>Why is there standing water in the bottom of my dishwasher?</h3>
      <p>The water is not leaving the sump. Common causes are a clogged filter or sump, a kinked or clogged drain hose, a garbage disposal knockout plug that was never removed, a stuck check valve, or a failed drain pump.</p>
      <h3>Can I fix a dishwasher that will not drain myself?</h3>
      <p>Often yes. The filter, disposal plug and hose checks need no parts. Replacing the drain pump is a medium job. Turn off the breaker and water first, and stop if you hit anything on the call-a-pro list.</p>
      <h3>How much does a dishwasher drain pump cost?</h3>
      <p>It depends on the model. We saw one OEM pump listed at $62.60 on PartSelect on December 6, 2026. Compare the repair cost against the age of the machine. See our <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair vs. replace guide</a>.</p>

      {diy_related_html(page, "dishwasher-not-draining", ["dryer-not-heating", "washer-not-draining"])}

      <h2>Sources</h2>
      <ul>
        <li>{x("ifixit", "iFixit: Dishwasher Not Draining")}: troubleshooting order, disposal knockout plug, filters and sump, drain hose, air gap, check valve, pump continuity range</li>
        <li>{x("pump", "PartSelect: Whirlpool WPW10348269 dishwasher drain pump")}: part number cross-references, tools listed, install time rating, and price (December 6, 2026)</li>
      </ul>
      <p class="note">General information, not a diagnosis or professional advice. We wrote this from the sources above and have not had it reviewed by a licensed technician. Appliance work involves electricity and water, so if you are unsure, stop and call a pro. Back to <a href="{e(hub)}">all DIY guides</a>.</p>
    </article>
    """
    desc = fit_seo("Dishwasher not draining? Check the filter, disposal plug, drain hose and air gap, then test the drain pump. Safety steps, parts, tools, and when to call a pro.", 155)
    steps = [
        ("Power off, water off, and bail the tub", "Turn off the breaker and the water supply, remove the lower rack and spray arm if needed, and remove standing water."),
        ("Clean the filters and look in the sump", "Take out and clean the filters, then remove glass, plastic and other debris from the sump and check the check valve or ball."),
        ("Check the disposal connection, drain hose and air gap", "Make sure the disposal knockout plug was removed, the hose is not kinked, and the air gap or high loop is clear."),
        ("Inspect the drain pump", "With power off, remove the pump cover, clear any blockage, and check that the impeller turns freely."),
        ("Test the drain pump", "Disconnect the pump and check resistance with a multimeter. About 15 to 40 ohms suggests a good pump."),
        ("Replace the drain pump", "Install the model-matched pump and reconnect hoses and wires as in your photos."),
        ("Reassemble and test", "Restore water and power, run a short cycle, and check for leaks and for a fully emptied tub."),
    ]
    faqs = [
        ("Why is there standing water in the bottom of my dishwasher?", "The water is not leaving the sump. Common causes are a clogged filter or sump, a kinked or clogged drain hose, a garbage disposal knockout plug that was never removed, a stuck check valve, or a failed drain pump."),
        ("Can I fix a dishwasher that will not drain myself?", "Often yes. The filter, disposal plug and hose checks need no parts. Replacing the drain pump is a medium job. Turn off the breaker and water first, and stop if you hit anything on the call-a-pro list."),
        ("How much does a dishwasher drain pump cost?", "It depends on the model. One OEM pump was listed at $62.60 on PartSelect on December 6, 2026."),
    ]
    diy_write_guide(page, DIY_DISHWASHER_PATH, "Dishwasher Not Draining? DIY Fix: Filter, Hose, Pump", "Dishwasher not draining: find the clog or the failed pump", desc, body, steps,
                    ["Work gloves", "Turkey baster or sponge", "Headlamp", "Nut driver set", "Pliers", "Digital multimeter", "Phillips and flathead screwdrivers"],
                    ["Drain pump (for example WPW10348269, model-matched)", "Hose clamps (if needed)"], faqs,
                    "How to fix a dishwasher that is not draining", "PT3H")


def page_diy_washer() -> None:
    page = "diy/washer-not-draining/index.html"
    hub = href(page, DIY_PATH)
    src = {
        "rc": "https://www.repairclinic.com/Repair-Library/Article/287/How-Can-You-Unclog-A-Washing-Machine-Drain-Hose-Pump",
        "pump": "https://www.partselect.com/PS11757304-Whirlpool-WPW10730972-Washer-Drain-Pump.htm",
    }

    def x(key, label):
        return diy_x(src[key], label)

    body = f"""
    <article class="prose hero">
      <p class="kicker">DIY guide · Washers</p>
      <h1>Washer not draining: clear the filter and hose, then check the pump</h1>
      <p class="lede">The cycle ends and the water is still in the drum. Most of the time something is blocking the way out: the coin trap or pump filter, the drain hose, or the home's standpipe. Only when those are clear is the drain pump the likely culprit. This guide works from the easiest check to the hardest, and tells you when to stop.</p>
      <p class="meta">Front-load and top-load washers · Easy for the filter, medium for the pump · about 30 minutes to 2 hours · Last updated {DIY_NEW_UPDATED_LABEL}</p>

      <h2>Safety first</h2>
      <ul>
        <li><strong>Unplug the washer, or switch off its breaker, before you open any panel or touch the pump or hoses.</strong> RepairClinic gives the same rule.</li>
        <li><strong>Expect trapped water even after you unplug it.</strong> Put a shallow pan and towels down, and open filters and hoses slowly (RepairClinic).</li>
        <li><strong>Shut off the hot and cold water valves</strong> if you have to move the washer or disconnect any water connection (RepairClinic).</li>
        <li><strong>Do not pour caustic drain cleaner into the washer, pump or hose.</strong> RepairClinic warns it can damage appliance materials and can expose you to chemicals when you open the hose or pump later.</li>
        <li><strong>Do not test for voltage on the pump with the washer powered unless you are trained to.</strong> RepairClinic says to stop after the de-energized checks and have a qualified technician do that test.</li>
        <li>A washer is heavy and a drum full of water is heavier. Empty the water out before you tilt or move it, and get help for a front-loader.</li>
        <li>Wear work gloves. The sheet metal behind the panels is sharp.</li>
      </ul>

      <h2>Pre-repair checklist (before you buy anything)</h2>
      <ol>
        <li><strong>Is the washer or the house drain the problem?</strong> RepairClinic's test: if water flows out of the washer's hose but the standpipe backs up or overflows, the blockage is in the home's plumbing, not the washer. Stop running loads and clear or call a plumber for the standpipe or P-trap.</li>
        <li><strong>Listen to the drain cycle.</strong> RepairClinic says a pump that hums or strains with water left in the tub points to the filter, pump or an internal hose. A pump that never runs may not be a clog at all. It could be a control, lid or door-lock problem.</li>
        <li><strong>Look at the external drain hose.</strong> Pull the washer forward only as far as the hoses and cord allow. A kinked or crushed hose can act like a clog.</li>
        <li><strong>Front-load or top-load?</strong> Pump filter access, hose routing and pump design differ between the two (RepairClinic). Most front-loaders have a small access panel at the bottom front with a filter or coin trap.</li>
        <li><strong>Check for an error code</strong> and note it. Also check pockets and the drum for coins, socks, bra wires and small items.</li>
        <li><strong>Find your model and serial number.</strong> It is usually on a label on the back, the door frame or under the lid. RepairClinic says to use the full model number before you open panels or order parts.</li>
        <li><strong>Gather towels, a shallow pan, a bucket and a flashlight.</strong></li>
      </ol>

      <h2>Tools and supplies</h2>
      <p>Most of these are common household tools. The multimeter is the one you will likely need to buy if you get as far as testing the pump. The links below go to specific products we picked, so you can compare before buying.</p>
      <ul class="diy-tools">
        <li>{amazon_product_html("gloves")}</li>
        <li>{amazon_product_html("headlamp", "Lights up the pump area while both hands are busy.")}</li>
        <li>{amazon_product_html("groove-pliers", "For spring and screw-type hose clamps. PartSelect lists pliers for this repair.")}</li>
        <li>{amazon_product_html("nut-driver", "PartSelect lists 1/4 in. and 5/16 in. nut drivers for the pump swap.")}</li>
        <li>{amazon_product_html("multimeter", "Tells you whether the pump motor has failed, with the power off.")}</li>
        <li class="diy-plain">A flat-blade screwdriver</li>
        <li class="diy-plain">A shallow pan, a bucket and towels</li>
        <li class="diy-plain">A flexible, long-handled brush for the hose (RepairClinic lists one)</li>
      </ul>

      <h2>Step-by-step</h2>
      <h3 id="step-1">Step 1. Unplug the washer and contain the water</h3>
      <p>Stop the cycle and unplug the washer. If a front-loader has an emergency drain tube near the pump filter, uncap it and let the water into a shallow pan in small batches. Otherwise, lower an accessible drain hose into a bucket only if your model and installation allow gravity draining (RepairClinic). Have towels ready.</p>

      <h3 id="step-2">Step 2. Check the hose and the standpipe</h3>
      <p>Pull the washer forward carefully, without stretching the cord or the water hoses. Straighten any kink or crushed section in the drain hose. Pull the hose out of the standpipe or laundry tub and look at the outlet for lint or debris. If water flows out of the hose but the standpipe overflows, the clog is in the home's drain.</p>

      <h3 id="step-3">Step 3. Clean the coin trap or pump filter</h3>
      <p>If your washer has a pump filter or coin trap, turn the cap slowly, because more water will come out as the seal opens. Remove coins, lint, hair, fabric and buttons from the filter and its housing. Reinstall the filter fully so the seal seats, then try a drain cycle (RepairClinic). Many washer drain stoppages end here.</p>

      <h3 id="step-4">Step 4. Inspect the pump inlet and impeller</h3>
      <p>With the power off and the water contained, look into the pump opening and remove debris you can reach safely. RepairClinic says not to force or pry the impeller. If the pump stays unusually noisy or cannot move water after the filter and ports are clear, it may be damaged rather than clogged.</p>

      <h3 id="step-5">Step 5. Check the internal drain hose</h3>
      <p>A drain hose can clog with lint, hair, detergent residue or a small item. Disconnect it only as your model's service procedure allows. RepairClinic says to flush a removed hose with warm water, use a flexible brush for soft lint, and replace it if it is cracked, collapsed or permanently kinked. Do not force a stiff wire down a hose, because you could puncture it or push it off an internal fitting.</p>

      <h3 id="step-6">Step 6. Test and replace the drain pump</h3>
      <p>If the filter, hoses and pump inlet are all clear and the washer still will not drain, the pump or the controls are next. With the power off and the wires photographed, disconnect the pump and check its terminals with the multimeter. No continuity at all points to a failed motor, and your model's service sheet may list the expected reading. RepairClinic warns against replacing a pump based on symptoms alone, so match the part to the full model number. PartSelect lists 1/4 in. and 5/16 in. nut drivers, a flat-blade screwdriver and pliers for its example pump. Swap only the pump, put every hose on with the right clamp, and keep each hose routed as it was.</p>

      <h3 id="step-7">Step 7. Reassemble and test</h3>
      <p>Reconnect every hose and clamp, put the filter and panels back, and restore the water and power. Run a drain or spin cycle. Confirm the tub empties, water flows steadily into the standpipe, and nothing drips at the filter, pump or hose connections (RepairClinic).</p>

      <h2>Parts list</h2>
      <p>Always confirm the part against your full model number on the seller's lookup. Pump designs vary widely between brands and between top-load and front-load washers. We list names and numbers as plain text, with no links to parts sellers.</p>
      <table class="cost-table">
        <thead><tr><th>Part</th><th>Example part number</th><th>What we saw</th></tr></thead>
        <tbody>
          <tr><td>Drain pump (Whirlpool, Maytag, Kenmore, Inglis)</td><td>WPW10730972 (replaces AP6023956, 8540024, W10117829, W10190647, W10730972 and others)</td><td>$109.42 on PartSelect, listed in stock on December 6, 2026. This is one example, not a typical price for every washer. {x("pump", "PartSelect listing")}</td></tr>
          <tr><td>Drain hose and clamps</td><td>Varies by model</td><td>Look up with your model number. Replace if the hose is cracked, collapsed or permanently kinked.</td></tr>
          <tr><td>Pump filter or coin trap cap</td><td>Varies by model</td><td>Replace only if it is cracked or no longer seals.</td></tr>
        </tbody>
      </table>
      <p class="note">Prices change. These were seen on December 6, 2026 and are not quotes or a promise of the lowest price.</p>

      <h2>Keep it from happening again</h2>
      <ul>
        <li>Empty pockets before every load. Coins, paper clips, tissues and keys are common causes (RepairClinic).</li>
        <li>Clean the pump filter or coin trap at the interval your manufacturer recommends.</li>
        <li>Use the detergent type and amount your washer's maker specifies. Excess detergent residue can build up in hoses and filters (RepairClinic).</li>
        <li>Check the drain hose after you move the washer, and make sure it is not kinked or crushed against the wall.</li>
      </ul>

      <h2>When to call a professional</h2>
      <ul>
        <li>The pump runs, the hose and filter are clear, and nothing drains. That points to a control, pressure-switch or lid-lock fault.</li>
        <li>Water is leaking from the tub, you hear a bearing noise, or the tub looks cracked.</li>
        <li>It is a heavy front-loader and you cannot move or tilt it safely.</li>
        <li>You smell burning, see scorched wiring, or have an error code you cannot clear.</li>
        <li>The standpipe or house drain is clogged and the clog is not at the end of the hose. That is a plumber's job, especially if other drains are slow too.</li>
        <li>You are not sure the power is off, or you would need to test voltage on a live washer.</li>
      </ul>
      {diy_hire_html(page, "washer", "washer")}

      <h2>Frequently asked questions</h2>
      <h3>Why is my washer full of water and not draining?</h3>
      <p>The water is blocked on the way out. RepairClinic lists the coin trap or pump filter, the drain pump, the drain hose, and the home's standpipe or waste pipe as the usual places. A failed pump or a control problem is possible once the clog checks are clear.</p>
      <h3>Can I use drain cleaner in my washing machine?</h3>
      <p>No. RepairClinic says not to pour caustic drain cleaner into the washer, pump or hose. If the household standpipe is clogged, clear that plumbing on its own with a mechanical method, or call a plumber.</p>
      <h3>Is it worth replacing a washer drain pump?</h3>
      <p>It can be. We saw one OEM pump listed at $109.42 on PartSelect on December 6, 2026, and prices vary by model. Compare the cost of the part and your time against the age of the washer. See our <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair vs. replace guide</a>.</p>

      {diy_related_html(page, "washer-not-draining", ["dryer-not-heating", "dishwasher-not-draining"])}

      <h2>Sources</h2>
      <ul>
        <li>{x("rc", "RepairClinic: How Can You Unclog a Washing Machine Drain? Hose and Pump")}: where the blockage can be, safety rules, the filter, hose and pump steps, and the standpipe check</li>
        <li>{x("pump", "PartSelect: Whirlpool WPW10730972 washer drain pump")}: part number cross-references, tools listed, and price (December 6, 2026)</li>
      </ul>
      <p class="note">General information, not a diagnosis or professional advice. We wrote this from the sources above and have not had it reviewed by a licensed technician. Appliance work involves electricity and water, so if you are unsure, stop and call a pro. Back to <a href="{e(hub)}">all DIY guides</a>.</p>
    </article>
    """
    desc = fit_seo("Washer not draining? Clear the coin trap or pump filter, check the hose and standpipe, then test the drain pump. Safety steps, parts, tools, and when to call a pro.", 155)
    steps = [
        ("Unplug the washer and contain the water", "Unplug the washer and drain the tub in small batches through the emergency drain tube or into a bucket, with towels down."),
        ("Check the hose and the standpipe", "Straighten any kinked drain hose and check whether the standpipe, not the washer, is backing up."),
        ("Clean the coin trap or pump filter", "Open the filter slowly, remove coins, lint and fabric, and reseat it fully."),
        ("Inspect the pump inlet and impeller", "With power off, remove visible debris from the pump opening without forcing the impeller."),
        ("Check the internal drain hose", "Disconnect, flush and brush the hose only as your model's service procedure allows, and replace it if damaged."),
        ("Test and replace the drain pump", "If everything is clear, test the pump terminals with the power off and install a model-matched pump if it has failed."),
        ("Reassemble and test", "Reconnect every hose and clamp, run a drain or spin cycle, and check for steady drainage and no leaks."),
    ]
    faqs = [
        ("Why is my washer full of water and not draining?", "The water is blocked on the way out. Common places are the coin trap or pump filter, the drain pump, the drain hose, and the home's standpipe or waste pipe. A failed pump or a control problem is possible once the clog checks are clear."),
        ("Can I use drain cleaner in my washing machine?", "No. Do not pour caustic drain cleaner into the washer, pump or hose. If the household standpipe is clogged, clear it separately or call a plumber."),
        ("Is it worth replacing a washer drain pump?", "It can be. One OEM pump was listed at $109.42 on PartSelect on December 6, 2026, and prices vary by model. Compare the cost against the age of the washer."),
    ]
    diy_write_guide(page, DIY_WASHER_PATH, "Washer Not Draining? DIY Fix: Filter, Hose, Pump", "Washer not draining: clear the filter and hose, then check the pump", desc, body, steps,
                    ["Work gloves", "Headlamp", "Pliers", "Nut driver set", "Digital multimeter", "Flat-blade screwdriver", "Shallow pan, bucket and towels"],
                    ["Drain pump (for example WPW10730972, model-matched)", "Drain hose and clamps (if damaged)"], faqs,
                    "How to fix a washing machine that is not draining", "PT2H")


def page_diy_icemaker() -> None:
    page = "diy/ice-maker-not-working/index.html"
    hub = href(page, DIY_PATH)
    src = {
        "wp_ts": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Product_Info/Product_Assistance/Ice_Maker_Not_Working_-_Troubleshooting",
        "wp_blog": "https://www.whirlpool.com/blog/kitchen/ice-maker-troubleshooting.html",
        "wp_reset": "https://www.whirlpool.com/blog/kitchen/how-to-reset-an-ice-maker.html",
        "wp_arm": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Product_Info/Product_Assistance/How_to_Turn_the_Ice_Maker_On_and_Off",
        "wp_manual": "https://www.whirlpool.com/content/dam/global/documents/202111/installation-instructions-2181913-reve.pdf",
        "sears": "https://www.searspartsdirect.com/diy/article/how-to-diagnose-a-faulty-refrigerator-water-inlet-valve",
        "ps_blog": "https://www.partselect.com/blog/refrigerator-inlet-valve-guide/",
        "ifixit": "https://www.ifixit.com/Troubleshooting/Frigidaire_Refrigerator/Frigidaire+Ice+Maker+Not+Making+Ice/506989",
        "ifixit_lg": "https://www.ifixit.com/Guide/LG+Refrigerator+Water+Inlet+Valve+Assembly+Test+and+Replacement/167680",
        "valve": "https://www.partselect.com/PS11749668-Whirlpool-WPW10179146-Water-Inlet-Valve.htm",
        "fsis": "https://www.fsis.usda.gov/food-safety/safe-food-handling-and-preparation/food-safety-basics/refrigeration",
    }

    def x(key, label):
        return diy_x(src[key], label)

    fridge = href(page, DIY_FRIDGE_PATH)
    body = f"""
    <article class="prose hero">
      <p class="kicker">DIY guide · Refrigerator ice makers</p>
      <h1>Ice maker not making ice: free checks first, then the water inlet valve</h1>
      <p class="lede">The bin is empty and the dispenser has gone quiet. Many ice maker problems have nothing to do with a failed part. The ice maker was switched off, the filter is clogged, the fill tube froze, or the freezer is too warm. This guide takes the free checks first, then the water inlet valve, and tells you when to stop.</p>
      <p class="meta">Refrigerator ice makers (not built-in or stand-alone ice machines) · Easy to medium · about 30 minutes to 2 hours · Last updated {DIY_NEW_UPDATED_LABEL}</p>

      <h2>Safety first</h2>
      <ul>
        <li><strong>Unplug the refrigerator and shut off its water supply before you reach behind a panel or touch the water valve.</strong> The valve has electrical terminals and water connections side by side.</li>
        <li><strong>Keep the doors closed while the power is off.</strong> Sears PartsDirect says most food is fine for the short time it takes to check the valve. Use a thermometer if you are unsure, and see the <a href="{e(fridge)}">refrigerator not cooling guide</a> for food safety limits.</li>
        <li><strong>Do not chip frost or ice with a knife or ice pick, or use an electric heating device on it.</strong> USDA's defrosting guidance warns that these can damage the freezer's inner lining. Thaw a frozen fill tube with warm water or air, as Whirlpool describes below.</li>
        <li>Wear work gloves. Sheet metal behind the panels is sharp.</li>
        <li>Water and electricity do not mix. If you see water near the wiring, or the supply line is leaking, stop and call a pro.</li>
      </ul>

      <h2>Pre-repair checklist (the free checks)</h2>
      <ol>
        <li><strong>Is the ice maker on?</strong> On models with a wire bail arm, the arm rises to the OFF position when the bin is full, and lowering it turns the ice maker on ({x("wp_arm", "Whirlpool")}). Make sure the bin is seated and the arm is not stuck behind a clump of ice.</li>
        <li><strong>Try a reset.</strong> Whirlpool says to find the reset button on the ice maker (check your manual) and hold it for a few seconds. If there is no reset button, unplug the refrigerator for one minute, then plug it back in ({x("wp_ts", "Whirlpool")}).</li>
        <li><strong>Is the freezer cold enough?</strong> Whirlpool says to set it to 0°F, and one of its help pages gives 0 to 5°F. Check with an appliance thermometer instead of trusting the dial. An overpacked freezer or blocked interior vents can stop ice production ({x("wp_reset", "Whirlpool")}).</li>
        <li><strong>Does the dispenser give water?</strong> If neither water nor ice comes out, suspect the supply, the filter or the valve. If water works and ice does not, look closer at the fill tube and the ice maker itself. This is a clue, not a rule.</li>
        <li><strong>Check the supply valve.</strong> Behind the refrigerator, make sure the shut-off valve is fully open and the water line is not kinked or pinched. Whirlpool says not to push the refrigerator too far back against the wall, which can pinch the line.</li>
        <li><strong>Check the water filter.</strong> Whirlpool says a clogged or improperly installed filter can reduce water to the ice maker and recommends replacing it every 6 months. To check an install, take the filter out and try to dispense water. If water flows, the filter was not seated right ({x("wp_ts", "Whirlpool")}).</li>
        <li><strong>Look for jams and frost.</strong> Check the bin and chute for clumped ice, and the fill tube at the back of the ice maker for frost or ice ({x("wp_reset", "Whirlpool")}).</li>
        <li><strong>Find your model and serial number.</strong> It is usually on a label inside the refrigerator wall. Parts differ by model.</li>
        <li><strong>Be patient.</strong> One Whirlpool ice maker manual says the unit makes ice every 2 to 3 hours and takes 48 hours to fill the bucket ({x("wp_manual", "Whirlpool manual")}). Your model may differ, so check your manual.</li>
      </ol>

      <h2>Tools and supplies</h2>
      <p>Most of these are common household tools. The multimeter is the one you will likely need to buy if you get as far as testing the valve. The links below go to specific products we picked, so you can compare before buying.</p>
      <ul class="diy-tools">
        <li>{amazon_product_html("fridge-thermometer", "Shows what the freezer is really doing. Whirlpool's target is about 0°F.")}</li>
        <li>{amazon_product_html("multimeter", "Tests the water inlet valve's coils with the power off.")}</li>
        <li>{amazon_product_html("nut-driver", "Most rear panels and valve brackets use 1/4 in. or 5/16 in. hex screws.")}</li>
        <li>{amazon_product_html("headlamp", "Lights up the back of the refrigerator and the ice maker.")}</li>
        <li>{amazon_product_html("gloves")}</li>
        <li class="diy-plain">Phillips and flathead screwdrivers</li>
        <li class="diy-plain">Towels and a small bucket</li>
      </ul>

      <h2>Step-by-step</h2>
      <h3 id="step-1">Step 1. Switch, bin and reset</h3>
      <p>Make sure the ice maker is on (bail arm lowered, or the switch or setting turned on), the bin is seated, and nothing is jammed in the chute. Try the reset described above. If it was only switched off, give it time to make a batch.</p>

      <h3 id="step-2">Step 2. Temperature and airflow</h3>
      <p>Put a thermometer in the freezer and give it several hours. If the freezer is warm, the problem is bigger than the ice maker, so go to the <a href="{e(fridge)}">refrigerator not cooling guide</a>. If food is packed against the vents, rearrange it. Whirlpool says too much food and blocked vents can halt ice production, and it also says frequent door openings can warm the freezer enough to affect ice.</p>

      <h3 id="step-3">Step 3. The water path: supply, filter and fill tube</h3>
      <ul>
        <li>Straighten the supply line and open the shut-off valve fully.</li>
        <li>Reseat or replace the filter. Remember to check its age.</li>
        <li><strong>Frozen fill tube.</strong> Whirlpool says the tube sits behind the ice maker, so you usually have to remove the bin and the ice maker to reach it, and that you can thaw it with warm water or air. Whirlpool also says it is best left to a professional with the right tools. If the tube keeps freezing, stop and call a pro.</li>
      </ul>

      <h3 id="step-4">Step 4. Check the water supply flow and pressure</h3>
      <p>Whirlpool and iFixit both say the valve needs at least 20 psi to work, and a Whirlpool installation manual gives 20 to 120 psi. A simple flow check, from Sears PartsDirect: unplug the refrigerator and close the supply valve. Disconnect the supply line from the water inlet valve, hold its end over a bucket, then open the supply valve and watch the flow. A weak or sporadic flow means a supply problem, such as a kinked line, a clogged filter or a partly closed valve. A strong, steady flow means the valve may be restricted or clogged. Only do this if you are comfortable with the fitting. Otherwise, call a pro.</p>

      <h3 id="step-5">Step 5. Test the water inlet valve (power and water off)</h3>
      <p>Unplug the refrigerator and shut off the water. The valve is usually at the bottom rear of the cabinet (Sears PartsDirect). Photograph the wires, then pull them off the terminals. Each solenoid coil has two terminals, and some valves have more than one coil. Set the multimeter to a low ohms setting and touch one probe to each terminal of a coil. Test every coil. PartSelect's rule of thumb is that a working coil reads about 500 to 1,500 ohms, no reading means a burned-out coil, and a very low reading (under 100 ohms) means a shorted coil. The right number varies by model: iFixit gives 360 to 420 ohms for an LG valve, and the figure may be printed on the valve or in your manual. If a coil fails, replace the valve. If the valve screen looks clogged with mineral or sediment, replace the valve too.</p>

      <h3 id="step-6">Step 6. Replace the valve</h3>
      <p>Use the model-matched part (see the parts list below). Photograph the wires and water connections, release the supply and ice maker lines, take out the bracket screws, and fit the new valve in the same position. Push the water lines in fully and give each one a gentle tug. A loose push-in fitting is the most common leak. Reconnect the wires from your photos. Turn the water on slowly with the refrigerator still unplugged and check every fitting for drips before you plug it in and slide it back.</p>

      <h3 id="step-7">Step 7. Wait for the first batches</h3>
      <p>Restore power and let the refrigerator run. Give the ice maker time. One Whirlpool manual says it can take 48 hours for the bin to fill. If it still makes nothing after a full day, or you see water on the floor, switch it off and call a pro.</p>

      <h2>Parts list</h2>
      <p>Always confirm the part against your model number on the seller's lookup, because refrigerators that look alike use different valves. We list names and numbers as plain text, with no links to parts sellers.</p>
      <table class="cost-table">
        <thead><tr><th>Part</th><th>Example part number</th><th>What we saw</th></tr></thead>
        <tbody>
          <tr><td>Water inlet valve (Whirlpool, Maytag, Kenmore)</td><td>WPW10179146</td><td>$78.26 on PartSelect, listed in stock on December 6, 2026. It fits only certain models, so check the fit for yours. {x("valve", "PartSelect listing")}</td></tr>
          <tr><td>Water filter</td><td>By model. The number is on the filter or in your manual.</td><td>Whirlpool recommends replacing it about every 6 months.</td></tr>
          <tr><td>Ice maker assembly</td><td>Varies by model</td><td>Look up with your model number, and check whether your model sells the ice maker as a complete assembly or in separate parts.</td></tr>
        </tbody>
      </table>
      <p class="note">Prices change. These were seen on December 6, 2026 and are not quotes or a promise of the lowest price.</p>

      <h2>When to call a professional</h2>
      <ul>
        <li>Water is leaking inside or behind the refrigerator, or at a supply fitting you cannot fix.</li>
        <li>Water is near wiring or electrical connections.</li>
        <li>The fill tube keeps freezing. Whirlpool says to leave it to a pro.</li>
        <li>The ice maker overflows after you level the refrigerator. Whirlpool's manual says to shut off the water, raise the bail arm to OFF, and call service.</li>
        <li>You have a built-in or sealed-door model that needs disassembly.</li>
        <li>The valve, supply and filter all check out and there is still no ice. The ice maker module or control may have failed.</li>
        <li>The freezer itself is warm. That belongs with the <a href="{e(fridge)}">refrigerator not cooling guide</a> and may be a sealed-system problem.</li>
        <li>You cannot confirm the power is off, or you are not comfortable working with water lines.</li>
      </ul>
      {diy_hire_html(page, "ice-maker", "ice maker")}

      <h2>Frequently asked questions</h2>
      <h3>Why is my ice maker not making ice but I get water?</h3>
      <p>Whirlpool says a frozen fill tube can keep water from reaching the ice mold even when the supply valve is open. Other possibilities are a bail arm in the OFF position, a warm freezer, or a failed ice maker. The valve is less likely if the dispenser still gives water, but a coil failure can affect the ice maker line only.</p>
      <h3>How do I reset a refrigerator ice maker?</h3>
      <p>Whirlpool says to hold the ice maker's reset button for a few seconds. If your model has no reset button, unplug the refrigerator for one minute and plug it back in. Check your manual for the exact steps.</p>
      <h3>How long does it take for an ice maker to start working again?</h3>
      <p>One Whirlpool ice maker manual says the unit makes ice every 2 to 3 hours and takes about 48 hours to fill the bucket. Your model may differ.</p>

      {diy_related_html(page, "ice-maker-not-working", ["refrigerator-not-cooling", "dishwasher-not-draining"])}

      <h2>Sources</h2>
      <ul>
        <li>{x("wp_ts", "Whirlpool: Ice Maker Not Working - Troubleshooting")}: supply, freezer temperature, reset and filter checks</li>
        <li>{x("wp_blog", "Whirlpool: Ice Maker Troubleshooting")}: the 20 psi valve requirement, frozen inlet tube and control arm</li>
        <li>{x("wp_reset", "Whirlpool: How to Reset an Ice Maker")}: freezer at 0°F, blocked vents, filter and fill tube checks</li>
        <li>{x("wp_arm", "Whirlpool: How to Turn the Ice Maker On and Off")}: the bail arm</li>
        <li>{x("wp_manual", "Whirlpool installation instructions (ice maker)")}: water pressure range and ice production times</li>
        <li>{x("sears", "Sears PartsDirect: How to diagnose a faulty refrigerator water inlet valve")}: valve location, coil continuity test, and supply flow test</li>
        <li>{x("ps_blog", "PartSelect: How to test and replace the inlet valve")}: coil resistance rule of thumb</li>
        <li>{x("ifixit", "iFixit: Frigidaire Ice Maker Not Making Ice")}: 20 psi minimum and coil resistance range</li>
        <li>{x("ifixit_lg", "iFixit: LG water inlet valve test and replacement")}: example model-specific coil resistance</li>
        <li>{x("valve", "PartSelect: Whirlpool WPW10179146 water inlet valve")}: part description and price (December 6, 2026)</li>
        <li>{x("fsis", "USDA FSIS: Refrigeration and Food Safety")}: why not to use sharp objects or heating devices on frost</li>
      </ul>
      <p class="note">General information, not a diagnosis or professional advice. We wrote this from the sources above and have not had it reviewed by a licensed technician. Appliance work involves electricity and water, so if you are unsure, stop and call a pro. Back to <a href="{e(hub)}">all DIY guides</a>.</p>
    </article>
    """
    desc = fit_seo("Refrigerator ice maker not making ice? Do the free checks first, then test the water inlet valve. Safety steps, parts, tools, and when to call a pro.", 155)
    steps = [
        ("Switch, bin and reset", "Make sure the ice maker is on, the bin is seated and nothing is jammed, then try the reset."),
        ("Temperature and airflow", "Check the freezer with a thermometer. Whirlpool says to set it to 0°F, and blocked vents can halt ice production."),
        ("The water path: supply, filter and fill tube", "Straighten the supply line, open the shut-off valve, reseat or replace the filter, and thaw a frozen fill tube with warm water or air."),
        ("Check the water supply flow and pressure", "With the refrigerator unplugged and the supply closed, disconnect the line from the valve over a bucket and check for a strong, steady flow. The valve needs at least 20 psi."),
        ("Test the water inlet valve", "With power and water off, check each solenoid coil's resistance with a multimeter. No reading or a very low reading means replace the valve."),
        ("Replace the valve", "Install the model-matched valve, push water lines in fully, reconnect the wires, and check every fitting for leaks before plugging in."),
        ("Wait for the first batches", "Restore power and allow time for the ice maker to cycle. One Whirlpool manual says up to 48 hours to fill the bin."),
    ]
    faqs = [
        ("Why is my ice maker not making ice but I get water?", "A frozen fill tube can keep water from reaching the ice mold even when the supply valve is open. Other possibilities are the bail arm in the OFF position, a warm freezer, or a failed ice maker."),
        ("How do I reset a refrigerator ice maker?", "Hold the ice maker's reset button for a few seconds. If your model has no reset button, unplug the refrigerator for one minute and plug it back in. Check your manual for exact steps."),
        ("How long does it take for an ice maker to start working again?", "One Whirlpool ice maker manual says the unit makes ice every 2 to 3 hours and takes about 48 hours to fill the bucket. Your model may differ."),
    ]
    diy_write_guide(page, DIY_ICEMAKER_PATH, "Ice Maker Not Making Ice? DIY Fix: Checks and Water Valve", "Ice maker not making ice: free checks first, then the water inlet valve", desc, body, steps,
                    ["Refrigerator thermometer", "Digital multimeter", "Nut driver set", "Headlamp", "Work gloves", "Phillips and flathead screwdrivers", "Towels and small bucket"],
                    ["Water inlet valve (for example WPW10179146, model-matched)", "Water filter (if due)"], faqs,
                    "How to fix a refrigerator ice maker that is not making ice", "PT2H")


def page_diy_fridge() -> None:
    page = "diy/refrigerator-not-cooling/index.html"
    hub = href(page, DIY_PATH)
    src = {
        "wp_nc": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/All_Refrigerator/Operation/Temperature_Concerns/Not_Cooling",
        "wp_coil": "https://producthelp.whirlpool.com/Refrigeration/Full-Size_Refrigerators/Product_Info/Cleaning_and_Care/How_and_When_to_Safely_Clean_the_Condenser_Coils",
        "ge_coil": "https://products.geappliances.com/appliance/gea-support-search-content?contentId=16266",
        "doe": "https://www1.eere.energy.gov/buildings/appliance_standards/pdfs/26468.pdf",
        "es": "https://www.energystar.gov/products/refrigerators",
        "ge_seal": "https://repair.geappliances.com/resources/faq/article/how-do-i-tell-if-a-refrigerator-door-seal-is-bad",
        "basc": "https://basc.pnnl.gov/diy-guides/clean-refrigerator-condenser-coils",
        "rc": "https://www.repairclinic.com/RepairHelp/How-To-Fix-A-Refrigerator/58---/Refrigerator-Freezer-Is-Cold-But-Refrigerator-Is-Warm",
        "sears_fan": "https://www.searspartsdirect.com/diy/article/how-to-fix-your-evaporator-cooling-fan",
        "motor": "https://www.partselect.com/PS11749890-Whirlpool-WPW10189703-Refrigerator-Evaporator-Fan-Motor.htm",
        "fsis": "https://www.fsis.usda.gov/food-safety/safe-food-handling-and-preparation/food-safety-basics/refrigeration",
        "fs_gov": "https://www.foodsafety.gov/food-safety-charts/food-safety-during-power-outage",
        "epa608": DIY_COMMON_SRC["epa608"],
        "epasales": DIY_COMMON_SRC["epasales"],
    }

    def x(key, label):
        return diy_x(src[key], label)

    cv = href(page, FRIDGE_CV_PATH)
    ice = href(page, DIY_ICEMAKER_PATH)
    body = f"""
    <article class="prose hero">
      <p class="kicker">DIY guide · Refrigerators</p>
      <h1>Refrigerator not cooling: coils, airflow, fan, and where DIY stops</h1>
      <p class="lede">Food is warm and the fridge is not keeping up. Some causes are free to check: the setting, blocked vents, a worn door seal, dirty coils. If the freezer is cold but the fresh-food section is warm, a stopped evaporator fan is a common culprit. This guide covers those checks and that one repair, and it stops before the sealed system, which is a job for a licensed technician.</p>
      <p class="meta">Household refrigerators · Easy to medium · about 30 minutes to 2 hours · Last updated {DIY_NEW_UPDATED_LABEL}</p>

      <h2>Safety first</h2>
      <ul>
        <li><strong>Unplug the refrigerator before you clean the coils or open any panel.</strong> Whirlpool and GE both give this rule. Do not disturb the water lines for the ice maker or dispenser when you move the refrigerator.</li>
        <li><strong>Do not touch, bend or puncture the refrigerant lines, and do not try to open the sealed system.</strong> If a technician says it needs refrigerant, that is sealed-system work. Under Clean Air Act Section 608 rules, anyone who adds or removes refrigerant from a household refrigerator must hold EPA Section 608 certification, and refrigerant for this equipment can only be sold to certified technicians or their employers. {x("epa608", "EPA: Section 608 certification")}; {x("epasales", "EPA: refrigerant sales restriction")}.</li>
        <li><strong>Do not chip frost with a knife or ice pick, or use an electric heating device on it.</strong> USDA says this can damage the inner lining.</li>
        <li>Wear work gloves. Panels and coil fins are sharp. Avoid bending the coil fins or tubing.</li>
        <li><strong>Protect your food first.</strong> See the food safety box below before you spend hours on a repair.</li>
      </ul>

      <h2>Food safety first</h2>
      <p>USDA says a refrigerator set to 40°F or below protects most foods, and that foods held above 40°F for more than 2 hours should not be consumed ({x("fsis", "USDA FSIS")}). FoodSafety.gov says a refrigerator keeps food safe for up to 4 hours during a power outage and that you should never taste food to judge its safety: "When in doubt, throw it out" ({x("fs_gov", "FoodSafety.gov")}). A failing refrigerator is not a power outage, but those are the guides to use. Put an appliance thermometer on a shelf. If the temperature is above 40°F and has been for hours, move perishables to a cooler with ice and use the chart to decide what to keep.</p>

      <h2>Pre-repair checklist (before you buy anything)</h2>
      <ol>
        <li><strong>Which section is warm?</strong> If only the fresh-food section is warm and the freezer is still cold, the cause is usually airflow (a blocked vent, a frosted evaporator, or a stopped evaporator fan). If both are warm, check the coils and settings, then listen to the compressor. Warm in both sections with a running or clicking compressor is a call-a-pro situation (see below).</li>
        <li><strong>Check the controls.</strong> Whirlpool says the factory mid setting is right for most homes. If you adjust it, wait at least 24 hours between adjustments ({x("wp_nc", "Whirlpool")}).</li>
        <li><strong>Check the vents inside.</strong> Food packages pushed against the air vents restrict airflow ({x("wp_nc", "Whirlpool")}).</li>
        <li><strong>Check the door seal.</strong> Close the door on a dollar bill or paper strip and pull it out slowly. You should feel tension. If it slides out with little or none, the gasket may not seal at that spot. Test the whole length ({x("ge_seal", "GE Appliances")}).</li>
        <li><strong>Check the surroundings.</strong> Whirlpool's refrigerators are designed for rooms from 55°F to 110°F, and are not meant to sit next to an oven or other heat source, or behind a cabinet door with the base grille blocked ({x("wp_nc", "Whirlpool")}). A garage refrigerator in summer can sit outside that range.</li>
        <li><strong>Was it just installed, loaded or opened a lot?</strong> Whirlpool says to allow 24 hours for the freezer to reach proper temperatures after installation, and that a big load of warm food or frequent door openings warms the refrigerator for hours.</li>
        <li><strong>Listen.</strong> Is the compressor running? Do you hear a fan near the freezer back wall? A loud buzzing that stops when the fridge quits cooling suggests the fan blades hit frost (Sears PartsDirect).</li>
        <li><strong>Look for frost on the freezer back wall.</strong> Heavy frost points to a defrost problem, which is outside this guide.</li>
        <li><strong>Find your model and serial number.</strong> It is usually inside the refrigerator wall. Parts differ by model.</li>
      </ol>

      <h2>Tools and supplies</h2>
      <p>Most of these are common household tools. The thermometer and coil brush are the two worth owning. The links below go to specific products we picked, so you can compare before buying.</p>
      <ul class="diy-tools">
        <li>{amazon_product_html("fridge-thermometer", "USDA says an appliance thermometer is built to read accurately at cold temperatures. Aim for 40°F or below in the refrigerator and about 0°F in the freezer.")}</li>
        <li>{amazon_product_html("coil-brush", "Short hand brushes for the accessible front of the coils. Pair with a vacuum, and avoid bending the fins.")}</li>
        <li>{amazon_product_html("multimeter", "Tests the evaporator fan motor with the power off.")}</li>
        <li>{amazon_product_html("nut-driver", "PartSelect lists a 1/4 in. nut driver for the fan motor swap.")}</li>
        <li>{amazon_product_html("headlamp", "Lights up the coils under the cabinet and the freezer back wall.")}</li>
        <li>{amazon_product_html("gloves")}</li>
        <li class="diy-plain">A vacuum cleaner with a soft brush attachment (Whirlpool's coil-cleaning tool)</li>
        <li class="diy-plain">Needle-nose pliers, screwdrivers, a cooler and towels for defrost water</li>
      </ul>

      <h2>Step-by-step</h2>
      <h3 id="step-1">Step 1. Settings, vents and load</h3>
      <p>Check the temperature controls, then clear the vents of food packages and avoid cramming the shelves. Close the doors and give it time. After any adjustment, wait at least 24 hours before you change it again.</p>

      <h3 id="step-2">Step 2. Test the door gaskets</h3>
      <p>Run the paper or dollar-bill test around the whole refrigerator and freezer doors. Clean a dirty gasket with warm soapy water and a soft cloth, and open the folds to remove crumbs (GE Appliances). A cracked, split or warped gasket usually needs replacing.</p>

      <h3 id="step-3">Step 3. Clean the condenser coils</h3>
      <p>Check your owner's manual first. Some models do not need coil cleaning, and some can only be cleaned by a technician (Whirlpool). GE says most of its refrigerators made since 2001 have a "NeverClean" condenser. Where you can reach the coils, Whirlpool's steps are: unplug the refrigerator, remove the base grille, use a vacuum with a soft brush on the grille, the open areas behind it and the front of the condenser, put the grille back, then plug it in. Coils may be behind the base grille, on the back of the cabinet, or on top. A coil brush works too. The U.S. Department of Energy says cleaning the coils every six to twelve months can improve efficiency, and Whirlpool says homes with pets, dust or heavy traffic should check every 3 to 6 months. The Building America Solution Center advises finishing the job within about two hours so food does not spoil. GE says to be careful not to run over cords or tubing when you push the refrigerator back.</p>
      <p>Run the refrigerator again and check it with the thermometer. If it cools now, you are done.</p>

      <h3 id="step-4">Step 4. Listen and look for the evaporator fan</h3>
      <p>If the freezer is cold and the fresh-food section is warm, the evaporator fan is the first suspect. With the freezer door closed, listen near the back wall. A fan that is silent, scraping, buzzing or squealing needs a look. Move food to a cooler, unplug the refrigerator, and remove the freezer shelves and the back panel (usually held by a few screws). Look at the evaporator coils behind it.</p>
      <ul>
        <li><strong>Heavy frost on the coils or back wall.</strong> RepairClinic says frost clogging the evaporator usually points to a failed defrost system. Sears PartsDirect says you can unplug the refrigerator for about 8 hours to melt the frost and free the fan, but this is only a temporary fix when the automatic defrost system is broken, because frost builds back up in a day or two. Call a pro to find the defrost fault.</li>
        <li><strong>Clear coils, fan that does not turn.</strong> Spin the fan blade by hand. RepairClinic says if it does not turn freely or the motor is unusually noisy, replace the fan motor.</li>
        <li><strong>The fan spins freely but does not run.</strong> Disconnect the motor and test its windings with the multimeter. RepairClinic says if the windings have no continuity, replace the motor.</li>
      </ul>

      <h3 id="step-5">Step 5. Replace the evaporator fan motor</h3>
      <p>Use the model-matched part (see the parts list below). PartSelect says its example motor needs a 1/4 in. nut driver and needle-nose pliers, and that the motor uses two brackets sold separately. It rates the job "Easy, 30 to 60 minutes". Photograph the wiring and fan position before you remove anything. Never bypass the door switch or any other safety device.</p>

      <h3 id="step-6">Step 6. Reassemble and give it time</h3>
      <p>Put the back panel and shelves back, plug the refrigerator in, and return the food only after it is cold. Whirlpool says to allow 24 hours for the freezer to reach proper temperatures after installation, and to wait 24 hours between control adjustments, so give it a full day. Then check with the thermometer. USDA says to keep the refrigerator at 40°F or below, and ENERGY STAR suggests 35 to 38°F. Whirlpool says to set the freezer to 0°F. If it still is not holding temperature after a full day, stop and call a pro.</p>

      <h2>Parts list</h2>
      <p>Always confirm the part against your model number on the seller's lookup, because refrigerators that look alike use different parts. We list names and numbers as plain text, with no links to parts sellers.</p>
      <table class="cost-table">
        <thead><tr><th>Part</th><th>Example part number</th><th>What we saw</th></tr></thead>
        <tbody>
          <tr><td>Evaporator fan motor (Whirlpool, Kenmore, KitchenAid, Amana)</td><td>WPW10189703 (replaces AP6016598, 10449505, 2188848, W10189703 and others)</td><td>$53.20 on PartSelect, listed in stock on December 6, 2026. PartSelect says the motor uses 2 brackets sold separately. {x("motor", "PartSelect listing")}</td></tr>
          <tr><td>Door gasket</td><td>Varies by model</td><td>Look up with your model number. Replace only if it is cracked, split or warped.</td></tr>
          <tr><td>Condenser fan motor (models that have one)</td><td>Varies by model</td><td>Look up with your model number.</td></tr>
        </tbody>
      </table>
      <p class="note">Prices change. These were seen on December 6, 2026 and are not quotes or a promise of the lowest price.</p>

      <h2>When to call a professional</h2>
      <ul>
        <li>Both the refrigerator and the freezer are warm, and the compressor is running, clicking or humming. That can be a sealed-system or start-relay problem. We never advise opening the sealed system.</li>
        <li>Heavy frost builds up again. That points to a defrost-system fault.</li>
        <li>You see oil stains or smell a chemical odor near the lines, or any refrigerant line is damaged.</li>
        <li>A new fan motor does not fix it.</li>
        <li>Food was warm for hours. Do not wait on a DIY fix. Check the food safety chart and throw out what is unsafe.</li>
        <li>You cannot confirm the power is off, or you cannot move the refrigerator without straining the cord or water line.</li>
        <li>The refrigerator is built in, or you are not comfortable with the panels and wiring.</li>
      </ul>
      {diy_hire_html(page, "refrigerator", "refrigerator")}
      <p>In the Coachella Valley? Read <a href="{e(cv)}">what to do first when a fridge stops cooling</a>. If the problem is only ice, try our <a href="{e(ice)}">ice maker guide</a>.</p>

      <h2>Frequently asked questions</h2>
      <h3>Why is my freezer cold but my refrigerator warm?</h3>
      <p>RepairClinic lists a frosted-over evaporator (often from a failed defrost system), a dead or seized evaporator fan motor, and a door that does not close fully as the most likely causes. Blocked vents are another.</p>
      <h3>How often should I clean the refrigerator coils?</h3>
      <p>The U.S. Department of Energy says every six to twelve months. Whirlpool says homes with pets, dust or construction should check every 3 to 6 months. Check your manual, because some models do not need it.</p>
      <h3>Is it safe to keep food in a refrigerator that is not cooling?</h3>
      <p>Check the temperature with a thermometer. USDA says foods held above 40°F for more than 2 hours should not be consumed. FoodSafety.gov says never to taste food to judge its safety.</p>

      {diy_related_html(page, "refrigerator-not-cooling", ["ice-maker-not-working", "dryer-not-heating"])}

      <h2>Sources</h2>
      <ul>
        <li>{x("wp_nc", "Whirlpool: Not Cooling")}: settings, vents, installation, location and temperature range, coil cleaning steps</li>
        <li>{x("wp_coil", "Whirlpool: How and When to Safely Clean the Condenser Coils")}: coil cleaning interval and safety</li>
        <li>{x("ge_coil", "GE Appliances: Cleaning Condenser Coils")}: coil locations and the NeverClean note</li>
        <li>{x("doe", "U.S. Department of Energy: Energy-Efficient Appliances")}: coil cleaning every six to twelve months</li>
        <li>{x("basc", "Building America Solution Center: Clean Refrigerator Condenser Coils")}: coil cleaning steps and the two-hour food guideline</li>
        <li>{x("es", "ENERGY STAR: Refrigerators")}: temperature and coil tips</li>
        <li>{x("ge_seal", "GE Appliances: How do I tell if a refrigerator door seal is bad?")}: the dollar bill test</li>
        <li>{x("rc", "RepairClinic: Refrigerator Freezer Is Cold But Refrigerator Is Warm")}: frost, evaporator fan motor diagnosis</li>
        <li>{x("sears_fan", "Sears PartsDirect: How to fix your evaporator cooling fan")}: frost, fan noise and the temporary thaw</li>
        <li>{x("motor", "PartSelect: Whirlpool WPW10189703 evaporator fan motor")}: part description, tools, brackets, and price (December 6, 2026)</li>
        <li>{x("fsis", "USDA FSIS: Refrigeration and Food Safety")}: 40°F, 2 hours, and not chipping frost</li>
        <li>{x("fs_gov", "FoodSafety.gov: Food Safety During Power Outage")}: 4-hour guidance and what to discard</li>
        <li>{x("epa608", "U.S. EPA: Section 608 Technician Certification Requirements")} and {x("epasales", "Refrigerant Sales Restriction")}</li>
      </ul>
      <p class="note">General information, not a diagnosis or professional advice. We wrote this from the sources above and have not had it reviewed by a licensed technician. Appliance work involves electricity, and a refrigerator's sealed system is for licensed technicians only, so if you are unsure, stop and call a pro. Back to <a href="{e(hub)}">all DIY guides</a>.</p>
    </article>
    """
    desc = fit_seo("Refrigerator not cooling? Check settings, vents, door seals and coils, then the evaporator fan. Food safety, parts, tools, and when to call a pro.", 155)
    steps = [
        ("Settings, vents and load", "Check the temperature controls, clear blocked vents, and avoid overloading. Wait 24 hours between adjustments."),
        ("Test the door gaskets", "Close a dollar bill or paper in each door and pull it out. You should feel tension all around."),
        ("Clean the condenser coils", "Unplug the refrigerator, remove the base grille if needed, and vacuum or brush the coils without bending the fins."),
        ("Listen and look for the evaporator fan", "If the freezer is cold and the refrigerator warm, unplug it, open the freezer back panel, and look for frost and a stuck fan."),
        ("Replace the evaporator fan motor", "If the blade is stiff, the motor is noisy, or the windings have no continuity, install a model-matched motor."),
        ("Reassemble and give it time", "Plug in, allow about 24 hours, and check temperatures with a thermometer. Call a pro if it still does not hold."),
    ]
    faqs = [
        ("Why is my freezer cold but my refrigerator warm?", "Likely causes are a frosted-over evaporator from a failed defrost system, a dead or seized evaporator fan motor, a door that does not close fully, or blocked vents."),
        ("How often should I clean the refrigerator coils?", "The U.S. Department of Energy says every six to twelve months. Whirlpool says homes with pets, dust or construction should check every 3 to 6 months. Check your manual, because some models do not need it."),
        ("Is it safe to keep food in a refrigerator that is not cooling?", "Check the temperature with a thermometer. USDA says foods held above 40°F for more than 2 hours should not be consumed, and FoodSafety.gov says never to taste food to judge its safety."),
    ]
    diy_write_guide(page, DIY_FRIDGE_PATH, "Refrigerator Not Cooling? DIY Checks: Coils, Fan, Seal", "Refrigerator not cooling: coils, airflow, fan, and where DIY stops", desc, body, steps,
                    ["Refrigerator thermometer", "Coil cleaning brush", "Vacuum with soft brush attachment", "Digital multimeter", "Nut driver set", "Headlamp", "Work gloves", "Needle-nose pliers"],
                    ["Evaporator fan motor (for example WPW10189703, model-matched)", "Door gasket (if damaged)"], faqs,
                    "How to troubleshoot a refrigerator that is not cooling", "PT2H")


def page_404() -> None:
    page = "404.html"
    body = f"""
    <header class="hero">
      <p class="kicker">404</p>
      <h1>That page is not here</h1>
      <p class="lede">The link may be outdated, or the city page has not been built yet. Try a live directory or the homepage.</p>
      <div class="hero-actions">
        <a class="btn btn-primary" href="{e(href(page, "/phoenix/"))}">Phoenix directory</a>
        <a class="btn btn-ghost" href="{e(href(page, "/riverside-county/"))}">Riverside County directory</a>
        <a class="btn btn-ghost" href="{e(href(page, "/"))}">Home</a>
      </div>
    </header>
    """
    write_page(page, layout(page, "Page not found — Indie Appliance Repair", "That page does not exist on Indie Appliance Repair.", body, "home"))


SITEMAP_PATHS = []


def remember(page_file: str) -> None:
    if page_file == "index.html":
        SITEMAP_PATHS.append("/")
    elif page_file == "404.html":
        return
    else:
        SITEMAP_PATHS.append("/" + str(Path(page_file).parent).replace("\\", "/") + "/")



def page_diy_bake_igniter() -> None:
    page = "diy/oven-bake-igniter-replacement/index.html"
    hub = href(page, DIY_PATH)
    src = {
        "rc": "https://diy.repairclinic.com/determine-why-your-gas-oven-isnt-heating-up/",
        "ps": "https://www.partselect.com/blog/fix-igniter-problems-in-a-gas-oven/",
        "sears": "https://www.searspartsdirect.com/diy/repair-guide/how-to-replace-a-gas-range-oven-igniter",
        "part": "https://www.partselect.com/PS231280-GE-WB13K21-Flat-Style-Oven-Igniter-Kit.htm",
        "roch": "https://www.rochesterappliance.com/blog/most-replaced-appliance-parts",
        "scg": "https://www.socalgas.com/safety/safety-and-prevention/natural-gas-leak",
        "swg": "https://www.swgas.com/en/safety",
        "app": "https://www.appliancepartspros.com/b/how-to-replace-a-dryer-belt-when-your-drum-won-t-spin/",
    }

    def x(key, label):
        return diy_x(src[key], label)

    elec = href(page, DIY_BAKEELEMENT_PATH)
    body = f"""
    <article class="prose hero">
      <p class="kicker">DIY guide · Gas ovens and ranges</p>
      <h1>Gas oven not heating: test and replace the bake igniter</h1>
      <p class="lede">Your gas oven clicks or glows but never lights, or it takes many minutes to get hot. In most gas ovens the culprit is the bake igniter (often called the glow bar): it still glows, but it has weakened and no longer draws enough current to open the gas safety valve. This guide shows how to confirm that, and how to swap the part safely. It is written for glow-bar style igniters, and it is model specific, so match the part to your range. If you have an electric oven, read the <a href="{e(elec)}">electric oven not heating guide</a> instead.</p>
      <p class="meta">Gas ovens and ranges with a hot-surface (glow-bar) bake igniter · Easy to medium · about 30 to 60 minutes · Last updated {DIY_NEW2_LABEL}</p>

      <h2>Safety first</h2>
      <ul>
        <li><strong>If you smell gas, do not touch switches or try to fix anything.</strong> Get everyone outside and call from a safe place. SoCalGas (Riverside County) says to leave the area and call 1-800-427-2200, and to call 911 if there is damage or a leak that may endanger people ({x("scg", "SoCalGas")}). Southwest Gas (Phoenix area) says to call 911 and 877-860-6020 ({x("swg", "Southwest Gas")}).</li>
        <li><strong>Cut both the electricity and the gas before you open the oven.</strong> Sears PartsDirect says to shut off the oven's breaker (or unplug a freestanding range) and turn the gas shut-off valve to the off position. PartSelect says the valve is usually behind or beneath the oven.</li>
        <li><strong>This guide replaces the igniter only.</strong> Do not repair or remove the gas safety valve, burner, or gas line. Those are gas-system parts for a technician. Rochester Appliance, a repair shop that sells these parts, recommends a technician for igniter and gas valve work, so use your own judgment about whether this job is right for you.</li>
        <li><strong>Do not test voltage on a live oven.</strong> Some guides include a live voltage test with the oven powered. We leave that to a technician and stick to the tests that are done with the power off.</li>
        <li>Let the oven cool completely. Wear work gloves, because the sheet metal inside is sharp.</li>
        <li>Do not touch the new igniter's electrode with your fingers. Sears PartsDirect warns the oil from your skin can cause it to fail early.</li>
      </ul>

      <h2>Pre-repair checklist (before you buy anything)</h2>
      <ol>
        <li><strong>Watch it light.</strong> Remove any cover or shield over the igniter and burner tube, turn the oven on to bake, and watch. RepairClinic says that if the igniter glows but the burner has not lit after 90 seconds, there is a high probability the igniter has weakened and should be replaced. If it does not glow at all, test it.</li>
        <li><strong>Check the symptoms.</strong> PartSelect lists no glow, a delay between turning the oven on and a flame, uneven cooking, and clicking or popping during ignition as signs of a failing igniter. Visible cracks or heavy burnt-on buildup are also signs.</li>
        <li><strong>Check that gas is reaching the range.</strong> If the cooktop burners light normally, gas is getting to the range. If nothing in the kitchen lights, call your gas utility.</li>
        <li><strong>Does the broiler work?</strong> Many gas ranges have separate bake and broil igniters (RepairClinic refers to the bake or broil igniter). If the broiler lights but the oven will not bake, the bake igniter is the likely one.</li>
        <li><strong>Find your full model number</strong> (usually on a label inside the oven frame, a door frame or the back). Igniters differ by model in shape, bracket and plug, and a wrong part is the most common reason a repair fails.</li>
        <li><strong>Gather tools:</strong> a nut driver, work gloves, a flashlight, a phone to photograph the wiring, and a multimeter if you want to test the old igniter.</li>
      </ol>
      <p>For perspective, Rochester Appliance sorted 3,030 range failures from its 2014 to September 2026 service calls and found the igniter was the failed part in 33% of them, the most common of any range part. It describes the typical symptom as the oven glowing orange and then never lighting, or taking several minutes to start. That is one shop's data in one region, but it matches what the repair-parts sites describe ({x("roch", "Rochester Appliance")}).</p>

      <h2>Tools and supplies</h2>
      <p>Most of this is already in a toolbox. The links below go to specific products we picked, so you can compare before buying.</p>
      <ul class="diy-tools">
        <li>{amazon_product_html("gloves")}</li>
        <li>{amazon_product_html("nut-driver", "Sears PartsDirect lists a 1/4-inch nut driver for this job. Some models use a different size, so check yours.")}</li>
        <li>{amazon_product_html("headlamp", "Lights up the oven floor while both hands are busy.")}</li>
        <li>{amazon_product_html("multimeter", "Optional. Tests the old igniter for a complete circuit, with the power off.")}</li>
        <li>{amazon_product_html("compressed-air", "PartSelect says to clear food and grease off the igniter with compressed air or a soft brush. Never use water or liquid cleaner on it.")}</li>
        <li>{amazon_part_html("bake-igniter", "Example listing for the GE, Kenmore and Hotpoint flat-style igniter WB13K21. Igniters are model specific, so confirm the fit against your model number, or", "oven bake igniter gas range", "search Amazon for your model's bake igniter.")}</li>
        <li>{amazon_product_html("ceramic-wire-nuts", "Only if your new igniter's plug does not fit and you decide to splice (see Step 6). Sears PartsDirect says plastic wire nuts cannot take the heat.")}</li>
      </ul>

      <h2>Step-by-step</h2>
      <h3 id="step-1">Step 1. Cut the power and the gas</h3>
      <p>Switch off the oven's breaker, or unplug a freestanding range at the wall. Turn the gas shut-off valve for the range to the off position. Wear work gloves (Sears PartsDirect).</p>

      <h3 id="step-2">Step 2. Open the oven and reach the igniter</h3>
      <p>Take out the oven racks. Remove the screws at the back of the bottom oven panel, lift the back slightly and push it back to free it from its retaining lip, tip a front corner down, and work the panel out (Sears PartsDirect). If the door is in your way, your owner's manual shows how to remove it, and you may need a helper. Some models have a burner cover or flame spreader that has to come off first, so go by your manual. Photograph how the igniter, its wires and its bracket sit before you touch anything.</p>

      <h3 id="step-3">Step 3. Clean it and inspect it</h3>
      <p>PartSelect says to brush off food and grease gently with a soft brush or compressed air, and never to use water or liquid cleaner on the igniter. Clean the small hole beside it with a wooden toothpick. If the igniter is cracked or the buildup will not come off, replace it. If cleaning is all it needed, it should glow red-hot when you test it in Step 7.</p>

      <h3 id="step-4">Step 4. Test the old igniter (power off)</h3>
      <p>Disconnect the igniter's plug from the wire harness by pressing the locking tabs. Set a multimeter to its lowest ohms setting and touch one probe to each igniter terminal or wire. RepairClinic says a working igniter reads about 80 to 180 ohms. A reading that barely changes means a burned-out igniter. PartSelect says to compare the reading with your oven manual's specification if it has one.</p>
      <p class="note">A normal reading does not clear the igniter. A weak igniter can still show resistance and glow while drawing too little current to open the safety valve, which is why the 90-second watch test in the checklist matters. If it glows but never lights the burner, replacing it is the usual next step (RepairClinic). If a brand-new igniter behaves the same way, stop and call a technician.</p>

      <h3 id="step-5">Step 5. Remove the old igniter</h3>
      <p>Note how the igniter's electrode overlaps the holes in the burner. Remove the screws that hold the bracket to the burner (Sears PartsDirect says two hex-head screws, with a 1/4-inch nut driver, on its example). Pull the igniter out. On wall ovens and drop-in ovens, Sears PartsDirect says you may have to pull the oven out of the cabinet to reach the plug, and that you should have a helper. If that is your oven, consider hiring a pro.</p>

      <h3 id="step-6">Step 6. Install the new igniter</h3>
      <p>Hold the new igniter by its base and do not touch the electrode. Plug it into the harness, and line up its holes with the bracket so the electrode overlaps the burner holes the way the old one did. Tighten the screws firmly and push the wires down and away from the burner (Sears PartsDirect). The plug should match. Sears PartsDirect notes that if it does not, you can cut off both plugs and join the wires with ceramic wire nuts, because plastic ones cannot take the heat. We would rather you return the part and order one that fits your model. Photos from Step 2 show where each wire goes.</p>

      <h3 id="step-7">Step 7. Reassemble, restore, and test</h3>
      <p>Put the bottom panel and racks back. Open the gas shut-off valve and switch the breaker back on or plug the range in. Set the oven to bake and watch. PartSelect says the new igniter should begin to glow red-hot, and the burner should then light. If the burner has not lit after 90 seconds, or you smell gas at any point, turn the oven off, shut the gas valve, leave the area if you smell gas, and call a pro.</p>

      <h2>Parts list</h2>
      <p>Always confirm the part against your full model number on the seller's lookup. Igniters that look alike use different plugs and brackets. We list names and numbers as plain text, with no links to parts sellers.</p>
      <table class="cost-table">
        <thead><tr><th>Part</th><th>Example part number</th><th>What we saw</th></tr></thead>
        <tbody>
          <tr><td>Flat-style (glow bar) range bake igniter kit (General Electric, Kenmore, Hotpoint)</td><td>WB13K21 (replaces AP2020569, 2494)</td><td>$59.47 on PartSelect, listed in stock on December 13, 2026. PartSelect says the kit includes a mounting bracket and wire connector, and rates the repair easy at 30 to 60 minutes. This is one example, not a typical price for every range. {x("part", "PartSelect listing")}</td></tr>
          <tr><td>Other brands (GE, Frigidaire, Samsung, LG)</td><td>Varies by model</td><td>Look up with your model number. Some use a flat-style igniter kit rather than a bar.</td></tr>
        </tbody>
      </table>
      <p class="note">Prices change. This one was seen on December 13, 2026 and is not a quote or a promise of the lowest price.</p>

      <h2>Keep it from happening again</h2>
      <ul>
        <li>Wipe up spills and keep grease and baked-on food off the bottom of the oven, away from the igniter and burner holes.</li>
        <li>Use only a soft brush or compressed air on the igniter, never water or cleaner (PartSelect).</li>
        <li>Do not touch the igniter's electrode when you clean or replace it (Sears PartsDirect).</li>
      </ul>

      <h2>When to call a professional</h2>
      <ul>
        <li>You smell gas, or you are not comfortable shutting off and restoring the gas valve yourself.</li>
        <li>The new igniter glows but the burner still does not light. That points to the gas safety valve, a control or another part, which are technician jobs (RepairClinic).</li>
        <li>The igniter does not glow and a new one does not either, so the power to it is the problem (RepairClinic lists the thermal fuse, temperature sensor, thermostat or control board).</li>
        <li>The flame is yellow or flickering. AppliancePartsPros says that is a sign of incomplete combustion that should be fixed, not ignored ({x("app", "AppliancePartsPros")}).</li>
        <li>It is a wall or drop-in oven that has to be pulled out of the cabinet.</li>
        <li>The plug on the new igniter does not match, or any wire looks scorched or melted.</li>
        <li>The range is under warranty or you rent. A landlord should arrange the repair.</li>
      </ul>
      {diy_hire_html(page, "oven-range", "oven and range")}

      <h2>Frequently asked questions</h2>
      <h3>My gas oven glows but will not light. Is it the igniter?</h3>
      <p>Very often, yes. RepairClinic says an igniter that glows but has not lit the burner after 90 seconds has probably weakened, because it no longer draws enough current to open the safety valve. Rochester Appliance says the same pattern, and calls the igniter the most common failed part on gas ranges in its records.</p>
      <h3>Why does my oven take so long to heat?</h3>
      <p>PartSelect lists a delay between turning the oven on and a flame as a sign of a struggling igniter. Rochester Appliance describes igniters that take several minutes to start. A weak igniter is one cause, so also check the oven's temperature sensor and control if a new igniter does not fix it.</p>
      <h3>Can I replace a gas oven igniter myself?</h3>
      <p>Repair sites such as Sears PartsDirect and PartSelect publish this as a do-it-yourself repair taking under an hour, and the part is held on by two screws and a plug. It does involve a gas appliance, so shut off the gas and power first, leave the gas valve and gas line alone, and call a pro if you are unsure. Rochester Appliance recommends a technician for igniter work.</p>
      <h3>Are igniters universal?</h3>
      <p>No. Shape, bracket, plug and rating vary by model. Use your full model number, and buy an OEM or model-matched part.</p>

      {diy_related_html(page, "oven-bake-igniter-replacement", ["electric-oven-not-heating", "dryer-not-heating"])}

      <h2>Sources</h2>
      <ul>
        <li>{x("rc", "RepairClinic: Why Is My Gas Oven Not Heating Up?")}: how the igniter and safety valve work, the 90-second glow test, the 80 to 180 ohm continuity range</li>
        <li>{x("ps", "PartSelect: How to Fix Igniter Problems in Your Gas Oven")}: signs of a bad igniter, cleaning, testing and replacing, gas and power shutoff</li>
        <li>{x("sears", "Sears PartsDirect: How to replace a gas range oven igniter")}: tools, step-by-step, electrode warning, wall-oven note</li>
        <li>{x("part", "PartSelect: GE WB13K21 flat style oven igniter kit")}: example part number, what is in the kit, and price (December 13, 2026)</li>
        <li>{x("roch", "Rochester Appliance: the parts we replace most")}: igniter share of range failures and symptoms</li>
        <li>{x("scg", "SoCalGas: Natural Gas Leaks")} and {x("swg", "Southwest Gas: Home and Business Safety")}: what to do and who to call if you smell gas</li>
      </ul>
      <p class="note">General information, not a diagnosis or professional advice. We wrote this from the sources above and have not had it reviewed by a licensed technician. Appliance work involves electricity and gas, so if you are unsure, stop and call a pro. Back to <a href="{e(hub)}">all DIY guides</a>.</p>
    </article>
    """
    desc = fit_seo("Gas oven glows or clicks but won't light, or heats slowly? Test and replace the bake igniter (glow bar). Safety steps, tools, part cost example and when to call a pro.", 155)
    steps = [
        ("Cut the power and the gas", "Switch off the oven breaker or unplug the range, and turn the gas shut-off valve off."),
        ("Open the oven and reach the igniter", "Remove the racks and bottom panel, and photograph the igniter, wires and bracket."),
        ("Clean it and inspect it", "Brush off debris gently with a soft brush or compressed air. Never use water or cleaner on the igniter."),
        ("Test the old igniter with the power off", "Check the igniter's resistance with a multimeter and compare it with your manual or the 80 to 180 ohm range one repair site gives."),
        ("Remove the old igniter", "Unplug it from the wire harness and remove the bracket screws."),
        ("Install the new igniter", "Match the part to your model, do not touch the electrode, and line it up over the burner holes."),
        ("Reassemble, restore, and test", "Restore gas and power, set the oven to bake, and watch for a glow and a lit burner within about 90 seconds."),
    ]
    faqs = [
        ("My gas oven glows but will not light. Is it the igniter?", "Very often. An igniter that glows but has not lit the burner after 90 seconds has probably weakened, because it no longer draws enough current to open the gas safety valve."),
        ("Why does my oven take so long to heat?", "A delay between turning the oven on and a flame is a sign of a struggling igniter. If a new igniter does not fix it, the temperature sensor or control may be at fault."),
        ("Can I replace a gas oven igniter myself?", "Repair-parts sites publish it as a do-it-yourself job taking under an hour, but it involves a gas appliance. Shut off the gas and power first, leave the gas valve and line alone, and call a pro if you are unsure."),
        ("Are igniters universal?", "No. Shape, bracket, plug and rating vary by model, so use your full model number."),
    ]
    diy_write_guide(page, DIY_BAKEIGNITER_PATH, "Gas Oven Not Heating? DIY Fix: Replace the Bake Igniter", "Gas oven not heating: test and replace the bake igniter", desc, body, steps,
                    ["Work gloves", "Nut driver", "Headlamp", "Digital multimeter"],
                    ["Replacement bake igniter (for example WB13K21, model-matched)"], faqs,
                    "How to replace a gas oven bake igniter", "PT1H", updated=DIY_NEW2_UPDATED)


def page_diy_dryer_drum() -> None:
    page = "diy/dryer-drum-not-turning/index.html"
    hub = href(page, DIY_PATH)
    src = {
        "belt": "https://www.searspartsdirect.com/diy/repair-guide/how-to-replace-a-dryer-drive-belt",
        "idler": "https://www.searspartsdirect.com/diy/repair-guide/how-to-replace-a-dryer-idler-pulley",
        "app": "https://www.appliancepartspros.com/b/how-to-replace-a-dryer-belt-when-your-drum-won-t-spin/",
        "roch": "https://www.rochesterappliance.com/blog/most-replaced-appliance-parts",
        "pbelt": "https://www.partselect.com/Whirlpool-Dryer-Belts.htm",
        "pidler": "https://www.partselect.com/PS11743765-Whirlpool-WP691366-Dryer-Idler-Pulley-Assembly.htm",
        "proller": "https://www.partselect.com/PS11749648-Whirlpool-WPW10177428-Dryer-Drum-Support-Roller-w-Axle.htm",
    }

    def x(key, label):
        return diy_x(src[key], label)

    heat = href(page, DIY_DRYER_PATH)
    body = f"""
    <article class="prose hero">
      <p class="kicker">DIY guide · Dryers</p>
      <h1>Dryer drum not turning or squealing: replace the belt, idler pulley or rollers</h1>
      <p class="lede">The motor hums but the drum will not turn, or the dryer squeals, thumps or rumbles while it tumbles. These are wear parts: the drive belt, the spring-loaded idler pulley that keeps it tight, and the rollers the drum rides on. They are cheap, they come out in the same session, and the job is a good first dryer repair. If your dryer spins but does not get hot, see the <a href="{e(heat)}">dryer not heating guide</a> instead.</p>
      <p class="meta">Electric and gas dryers (belt-driven) · Easy to medium · about 1 to 2 hours · Last updated {DIY_NEW2_LABEL}</p>

      <h2>Safety first</h2>
      <ul>
        <li><strong>Unplug the dryer before you remove any panel.</strong> Sears PartsDirect also says to shut off the gas on a gas dryer.</li>
        <li><strong>Gas dryers: replacing a belt does not involve the gas parts, so leave them alone.</strong> Do not pull or kink the flexible gas line when you move the dryer. If you smell gas at any point, leave the home and call your gas utility or 911 from outside (AppliancePartsPros gives the same advice).</li>
        <li>Wear work gloves. The metal edges inside a dryer cabinet are sharp.</li>
        <li>The front panel is heavier than it looks. AppliancePartsPros says to support it as you take out the last screw.</li>
        <li>Never lubricate a noisy idler pulley. Sears PartsDirect says machine oil collects dust and makes it worse. Replace it.</li>
      </ul>

      <h2>Pre-repair checklist (before you buy anything)</h2>
      <ol>
        <li><strong>Match the symptom.</strong> AppliancePartsPros lists these signs of a failed belt: the motor runs but the drum will not turn, loud thumping or squealing before the drum stops, a drum that spins freely by hand, rubber fragments inside the cabinet, and a dryer that shuts off right after starting (some models have a belt switch that cuts power when the belt breaks).</li>
        <li><strong>Squealing or rumbling, but the drum still turns?</strong> That points to the idler pulley (squeals or squeaks, per Sears PartsDirect) or worn drum rollers. Rochester Appliance says to replace the pulley and rollers as a set.</li>
        <li><strong>Confirm the belt by looking.</strong> Sears PartsDirect says you can check for a broken belt by lifting the top and looking.</li>
        <li><strong>Find your full model number and check the access.</strong> Many dryers open at the top and front. AppliancePartsPros says some Samsung and LG dryers open from the rear instead. Belts are not universal: length, width and ribs vary by model.</li>
        <li><strong>Plan to clean it out.</strong> Both Sears PartsDirect and AppliancePartsPros say to vacuum the lint while the dryer is open, and AppliancePartsPros says to clean the vent connection while you are behind it. Our <a href="{e(heat)}">dryer not heating guide</a> covers vent cleaning.</li>
      </ol>
      <p>For context, Rochester Appliance sorted 5,585 dryer failures from its 2014 to September 2026 service calls. The drive belt was the failed part in 19%, the idler pulley in 12%, the drum rollers in 11% and the thermal fuse in 10%. That is one shop's data in one region, but it shows these wear parts are among the most common dryer repairs ({x("roch", "Rochester Appliance")}).</p>

      <h2>Tools and supplies</h2>
      <p>Most are common household tools. The links below go to specific products we picked, so you can compare before buying.</p>
      <ul class="diy-tools">
        <li>{amazon_product_html("gloves")}</li>
        <li>{amazon_product_html("nut-driver", "Repair guides for these dryers list 1/4 in. and 5/16 in. nut drivers.")}</li>
        <li>{amazon_product_html("putty-knife", "Releases the top panel clips on dryers that have them.")}</li>
        <li>{amazon_product_html("screwdriver-set", "Sears PartsDirect lists a Phillips screwdriver and a slot screwdriver for these dryers.")}</li>
        <li>{amazon_product_html("headlamp", "Lights up the cabinet while both hands are busy.")}</li>
        <li>{amazon_product_html("shop-vac", "Sears PartsDirect lists a vacuum or shop vac to clear the lint while the dryer is open.")}</li>
        <li>{amazon_part_html("dryer-belt", "Example listing for the Whirlpool 341241 belt, which PartSelect lists as a 92-1/4 in. Whirlpool multi-rib belt. Belts are model specific, so confirm the fit against your model number, or", "dryer drive belt", "search Amazon for your model's drive belt.")}</li>
        <li>{amazon_part_html("idler-pulley", "Example listing for the 691366 idler pulley (PartSelect's example is WP691366). Confirm the fit against your model number, or", "dryer idler pulley", "search Amazon for your model's idler pulley.")}</li>
        <li>{amazon_part_html("drum-roller", "Example listing for the WPW10177428 drum support roller (sold individually on PartSelect). Only if yours are worn, and confirm the fit against your model number, or", "dryer drum support roller", "search Amazon for your model's drum rollers.")}</li>
      </ul>

      <h2>Step-by-step</h2>
      <h3 id="step-1">Step 1. Unplug the dryer</h3>
      <p>Unplug the dryer, and shut off the gas on a gas dryer. Pull it out far enough to work comfortably, without stretching the cord or the gas line, and disconnect the vent duct from the back if you can reach it (AppliancePartsPros).</p>

      <h3 id="step-2">Step 2. Open the cabinet</h3>
      <p>On a typical top-lint-screen dryer, Sears PartsDirect says to pull out the lint screen, remove the two screws that hold the lint screen housing to the top, push a putty knife under the front corners to release the clips, and lift the top and prop it against the wall. Next, unplug the door switch's wire harness (release its locking tab with a slot screwdriver), remove the front panel's mounting screws, and lift the panel off its bottom hangers. Your model may differ, so use its manual or a model-specific video.</p>

      <h3 id="step-3">Step 3. Look at the belt, the idler pulley and the rollers</h3>
      <p>Take a photo of how the belt wraps around the motor pulley and idler pulley. Sears PartsDirect says to take that photo before you release anything. Check the belt for a break or heavy wear. Check the idler pulley for a rough or wobbling wheel, and spin each drum support roller by hand. AppliancePartsPros says rollers that are worn flat or do not spin freely should be replaced, because worn rollers put extra stress on a new belt.</p>

      <h3 id="step-4">Step 4. Remove the old parts</h3>
      <p>If the belt is intact, push the idler pulley toward the motor to release tension and slip the belt off. Lift the drum slightly and pull the belt out, along with any pieces of a broken one (AppliancePartsPros). To replace the idler pulley, push it aside to release the belt, then pull it out of its bracket (Sears PartsDirect). For the rollers, follow your model's guide, as the mounting differs by brand.</p>

      <h3 id="step-5">Step 5. Install the new belt, idler pulley and rollers</h3>
      <p>Seat any new rollers and the idler pulley first. Lay the new belt around the drum in the same orientation as the old one, sitting in the track the old belt wore, and set the drum back on its rollers. Lift the front of the drum, thread the belt through the idler pulley, push the pulley toward the motor to loosen it, and loop the belt over the motor pulley (Sears PartsDirect). Turn the drum by hand one full turn. The belt should track smoothly without riding off to one side (AppliancePartsPros). If it slips off or the routing differs from your photo, stop and check before you close it up.</p>

      <h3 id="step-6">Step 6. Vacuum and reassemble</h3>
      <p>Vacuum the lint out of the cabinet. Hang the front panel on its bottom hangers, replace its screws, plug the door switch harness back in until its tab locks, lower the top panel until it snaps, and replace the lint screen housing screws and the lint screen (Sears PartsDirect). Reconnect the vent and slide the dryer back without crushing the duct.</p>

      <h3 id="step-7">Step 7. Test</h3>
      <p>Restore the power (and the gas on a gas dryer). AppliancePartsPros suggests running a timed no-heat cycle for a couple of minutes and listening for a smooth motor and a steady drum with no squealing, thumping or rubbing. Then run a heated cycle with a few towels for about ten minutes and check that they are warm and tumbling. If the drum turns but the dryer does not heat, that is a separate problem.</p>

      <h2>Parts list</h2>
      <p>Always confirm the part against your full model number on the seller's lookup. Belts, pulleys and rollers are not interchangeable between models. We list names and numbers as plain text, with no links to parts sellers.</p>
      <table class="cost-table">
        <thead><tr><th>Part</th><th>Example part number</th><th>What we saw</th></tr></thead>
        <tbody>
          <tr><td>Drive belt (Whirlpool multi-rib, 92-1/4 in.)</td><td>Varies by model</td><td>$15.00 on PartSelect's Whirlpool dryer belt page, listed in stock on December 13, 2026. That page lists "drum not spinning" and "noisy" as what the belt fixes. One example belt, not every dryer. {x("pbelt", "PartSelect listing")}</td></tr>
          <tr><td>Idler pulley assembly (Kenmore, Whirlpool, KitchenAid, Roper)</td><td>WP691366</td><td>$16.07 on PartSelect, listed in stock on December 13, 2026. PartSelect says to consider replacing the belt at the same time. {x("pidler", "PartSelect listing")}</td></tr>
          <tr><td>Drum support roller with axle (Amana, Maytag, Samsung, Whirlpool)</td><td>WPW10177428 (replaces AP6016361, 35001136, DC97-07523A, W10177428)</td><td>$61.55 each, sold individually, on PartSelect, listed in stock on December 13, 2026. {x("proller", "PartSelect listing")}</td></tr>
        </tbody>
      </table>
      <p class="note">Prices change. These were seen on December 13, 2026 and are not quotes or a promise of the lowest price.</p>

      <h2>Keep it from happening again</h2>
      <ul>
        <li>Vacuum the lint out of the cabinet while it is open, and clean the vent connection while you are behind the dryer (Sears PartsDirect, AppliancePartsPros).</li>
        <li>Replace a worn idler pulley and worn rollers at the same time as the belt (Rochester Appliance, AppliancePartsPros).</li>
      </ul>

      <h2>When to call a professional</h2>
      <ul>
        <li>The drum still will not turn with a new belt, or the new belt slips or breaks again soon.</li>
        <li>You smell burning, see scorched wiring, or the motor hums but nothing moves even with the belt on correctly.</li>
        <li>Your dryer cabinet will not open the way the guides describe, or you cannot lift the drum safely. It is a heavy job for one person.</li>
        <li>It is a stacked washer-dryer or laundry center, where the guides differ and the unit is heavy.</li>
        <li>You smell gas, or the dryer is a gas dryer and you are not comfortable moving it without disturbing the gas line.</li>
        <li>It is under warranty or owned by your landlord.</li>
      </ul>
      {diy_hire_html(page, "dryer", "dryer")}

      <h2>Frequently asked questions</h2>
      <h3>Why does my dryer run but the drum will not turn?</h3>
      <p>A broken drive belt is the usual cause. The motor turns, but with no belt the drum has nothing driving it. Sears PartsDirect says you can confirm it by lifting the top and looking. Some models also shut off right away when the belt breaks.</p>
      <h3>Why is my dryer squealing or thumping?</h3>
      <p>Sears PartsDirect says a worn idler pulley squeals or squeaks while the dryer runs. AppliancePartsPros lists thumping or squealing as a sign of a failing belt, and worn drum rollers also make noise. Rochester Appliance says to replace pulleys and rollers as a set.</p>
      <h3>How long does a dryer belt last?</h3>
      <p>AppliancePartsPros says most dryer belts last somewhere between 5 and 12 years, depending on how heavily the dryer is used and how hot it runs.</p>
      <h3>Is it worth repairing an old dryer?</h3>
      <p>A $15 belt and a $16 pulley are cheap compared with a new dryer. If the repair needs several parts or the dryer is very old, compare the cost with a replacement. See our <a href="{e(href(page, "/guides/repair-vs-replace/"))}">repair vs. replace guide</a>.</p>

      {diy_related_html(page, "dryer-drum-not-turning", ["dryer-not-heating", "washer-not-draining"])}

      <h2>Sources</h2>
      <ul>
        <li>{x("belt", "Sears PartsDirect: How to replace a dryer drive belt")}: tools, step-by-step, how to check the belt</li>
        <li>{x("idler", "Sears PartsDirect: How to replace a dryer idler pulley")}: idler pulley symptoms, step-by-step, do not lubricate</li>
        <li>{x("app", "AppliancePartsPros: How to Replace a Dryer Belt When Your Drum Won't Spin")}: symptoms, rollers, belt life, test cycle, safety notes</li>
        <li>{x("roch", "Rochester Appliance: the parts we replace most")}: share of dryer failures by part</li>
        <li>{x("pbelt", "PartSelect: Whirlpool dryer belts")}, {x("pidler", "PartSelect: WP691366 idler pulley")} and {x("proller", "PartSelect: WPW10177428 drum support roller")}: example parts and prices (December 13, 2026)</li>
      </ul>
      <p class="note">General information, not a diagnosis or professional advice. We wrote this from the sources above and have not had it reviewed by a licensed technician. Appliance work involves electricity and sometimes gas, so if you are unsure, stop and call a pro. Back to <a href="{e(hub)}">all DIY guides</a>.</p>
    </article>
    """
    desc = fit_seo("Dryer drum not turning, squealing or thumping? Replace the drive belt, idler pulley or drum rollers. Safety steps, tools, example part prices and when to call a pro.", 155)
    steps = [
        ("Unplug the dryer", "Unplug the dryer, shut off the gas on a gas dryer, and pull it out far enough to work."),
        ("Open the cabinet", "Release the top panel clips, unplug the door switch harness and lift off the front panel (rear panel on some models)."),
        ("Look at the belt, idler pulley and rollers", "Photograph the belt path, then check the belt for breaks, the idler pulley for roughness, and the rollers for flat spots."),
        ("Remove the old parts", "Release belt tension at the idler pulley and remove the belt, and any worn pulley or rollers."),
        ("Install the new belt, idler pulley and rollers", "Seat the new parts, loop the belt over the motor pulley and idler pulley, and turn the drum by hand."),
        ("Vacuum and reassemble", "Vacuum the lint, then replace the front panel, door switch harness, top panel and lint screen."),
        ("Test", "Run a no-heat cycle, then a heated cycle with towels, and listen for smooth tumbling."),
    ]
    faqs = [
        ("Why does my dryer run but the drum will not turn?", "A broken drive belt is the usual cause. The motor turns, but nothing drives the drum. Lifting the top and looking confirms it."),
        ("Why is my dryer squealing or thumping?", "A worn idler pulley squeals or squeaks, a failing belt can thump or squeal, and worn drum rollers also make noise. Repair shops advise replacing pulleys and rollers as a set."),
        ("How long does a dryer belt last?", "One parts seller says most dryer belts last somewhere between 5 and 12 years, depending on use and how hot the dryer runs."),
        ("Is it worth repairing an old dryer?", "A belt and idler pulley cost roughly $15 and $16 in the examples we saw, which is cheap next to a new dryer. If several parts are needed or the dryer is very old, compare the cost with replacement."),
    ]
    diy_write_guide(page, DIY_DRYERDRUM_PATH, "Dryer Drum Not Turning? DIY Fix: Belt, Idler Pulley, Rollers", "Dryer drum not turning or squealing: replace the belt, idler pulley or rollers", desc, body, steps,
                    ["Work gloves", "Nut driver set", "Putty knife", "Headlamp", "Phillips and slot screwdrivers", "Vacuum"],
                    ["Dryer drive belt (model-matched)", "Idler pulley assembly (if worn, for example WP691366)", "Drum support rollers (if worn, for example WPW10177428)"], faqs,
                    "How to replace a dryer belt, idler pulley and drum rollers", "PT2H", updated=DIY_NEW2_UPDATED)


def page_diy_bake_element() -> None:
    page = "diy/electric-oven-not-heating/index.html"
    hub = href(page, DIY_PATH)
    src = {
        "ps": "https://www.partselect.com/blog/troubleshooting-oven-heating-issues/",
        "rc": "https://diy.repairclinic.com/can-i-replace-the-heating-element-in-my-oven/",
        "sears": "https://www.searspartsdirect.com/diy/repair-guide/how-to-replace-a-range-exposed-bake-element",
        "part": "https://www.partselect.com/PS438018-Frigidaire-316075103-Oven-Bake-Element.htm",
        "roch": "https://www.rochesterappliance.com/blog/most-replaced-appliance-parts",
    }

    def x(key, label):
        return diy_x(src[key], label)

    gas = href(page, DIY_BAKEIGNITER_PATH)
    body = f"""
    <article class="prose hero">
      <p class="kicker">DIY guide · Electric ovens and ranges</p>
      <h1>Electric oven not heating: test and replace the bake element</h1>
      <p class="lede">Your electric oven is on, the display works, but the oven stays cool or barely warms up. The bake element, the heating coil on the bottom of the oven, is the usual suspect. It is also one of the more approachable appliance repairs: it is held in by a couple of screws and two wires. This guide shows how to check it and replace it safely. If your oven is gas, read the <a href="{e(gas)}">gas oven bake igniter guide</a> instead.</p>
      <p class="meta">Electric ovens and ranges · Easy · about 15 to 60 minutes · Last updated {DIY_NEW2_LABEL}</p>

      <h2>Safety first</h2>
      <ul>
        <li><strong>Cut the power before you touch the element or its wires.</strong> Sears PartsDirect says to unplug the range or shut off its circuit breakers. Electric ranges are on two breakers that are often linked together. If they are not linked, turn both off, because a breaker left on can send power to the element even when the display is dead. Check that the display is dead before you start.</li>
        <li><strong>Do not test the element's voltage with the power on.</strong> We cover only the tests done with the power off. Voltage testing on a live range is for a trained technician.</li>
        <li>Let the oven cool completely before you reach in.</li>
        <li>Wear work gloves. The sheet metal inside the oven and behind the panels is sharp.</li>
        <li>If you pull a range out, put cardboard under it to protect the floor, and when you push it back make sure the rear leveling foot engages the anti-tip bracket so the range cannot tip forward (Sears PartsDirect).</li>
      </ul>

      <h2>Pre-repair checklist (before you buy anything)</h2>
      <ol>
        <li><strong>Make sure the range has power.</strong> PartSelect says the easiest check is to turn the surface burners to high. If they heat, the range is getting power. If they do not, check the breakers or fuses before you blame the oven.</li>
        <li><strong>Check each element.</strong> PartSelect says to set the oven to broil and feel for heat from the top element, then set it to bake and check the bottom element. A hidden bake element takes longer, but you should still feel heat from the oven floor.</li>
        <li><strong>Look at the element.</strong> RepairClinic says a visible break or blister means replacement. Sears PartsDirect adds that an element can look fine and still not heat.</li>
        <li><strong>Find the full model number</strong> and note whether your bake element is exposed or hidden under a panel on the oven floor. Parts and access differ.</li>
        <li><strong>Know the other causes.</strong> RepairClinic says a damaged element receptacle, a loose or burnt wire connection, or a defective element switch can also stop an element from heating. PartSelect adds the oven temperature sensor and the thermostat control.</li>
      </ol>
      <p>For context, Rochester Appliance says in its 3,030 range failures from 2014 to September 2026, the bake element was the failed part in 5%. It lists the element among the reasonable do-it-yourself repairs, along with belts, pulleys, rollers and thermal fuses, and says control boards, gas parts and sealed systems are jobs for a technician. That is one shop's data in one region ({x("roch", "Rochester Appliance")}).</p>

      <h2>Tools and supplies</h2>
      <p>Most are common household tools. The links below go to specific products we picked, so you can compare before buying.</p>
      <ul class="diy-tools">
        <li>{amazon_product_html("gloves")}</li>
        <li>{amazon_product_html("nut-driver", "PartSelect says the element's mounting screws take a quarter-inch nut driver or a Phillips screwdriver.")}</li>
        <li>{amazon_product_html("needle-pliers", "Sears PartsDirect lists pliers for pulling a stubborn wire terminal off the element.")}</li>
        <li>{amazon_product_html("multimeter", "Tells you whether the element has a complete circuit, with the power off.")}</li>
        <li>{amazon_product_html("headlamp", "Lights up the back of the oven while both hands are busy.")}</li>
        <li>{amazon_part_html("bake-element", "Example listing for the Frigidaire 316075103 bake element. Elements are model specific, so confirm the fit against your model number, or", "oven bake element electric range", "search Amazon for your model's bake element.")}</li>
      </ul>

      <h2>Step-by-step</h2>
      <h3 id="step-1">Step 1. Cut the power and let the oven cool</h3>
      <p>Unplug the range or switch off its breakers, and confirm the display is dead (Sears PartsDirect). Open the door and take out the racks.</p>

      <h3 id="step-2">Step 2. Inspect the element</h3>
      <p>Look for cracks, blisters or a melted spot. If you see one, replace the element. If it looks fine, test it in Step 4.</p>

      <h3 id="step-3">Step 3. Take out the element</h3>
      <p>On an exposed element, remove its mounting screws, pull it forward and disconnect the two wires. Do not let the wires slip back through the holes in the oven wall. If they do, you will have to pull the oven out and take off the back panel to retrieve them (Sears PartsDirect). On a hidden element, RepairClinic says to unscrew the bottom panel, lift it from the rear, then unscrew and pull the element forward. On some models the element comes out from the rear instead, which means removing rear access panels and moving the range. Photograph the wiring first.</p>

      <h3 id="step-4">Step 4. Test the element for continuity</h3>
      <p>With the element out and the power still off, set a multimeter to its lowest ohms setting and touch one probe to each terminal. RepairClinic says a reading between 0 and 50 ohms means it has continuity and should work, while a meter that does not change means a defective element. PartSelect describes a typical reading on a broil element as about 15 to 50 ohms. Your model's own specification, if you can find it, is the best guide. An element that passes this test is not your problem, so look at the wires, receptacle, switch or sensor instead.</p>

      <h3 id="step-5">Step 5. Install the new element</h3>
      <p>Connect the wires to the new element's terminals, then push the element ends through the holes in the back of the oven and replace the mounting screws (Sears PartsDirect). Put back any bottom panel you removed, aligning its front edge first (RepairClinic), and replace the racks.</p>

      <h3 id="step-6">Step 6. Restore power and test</h3>
      <p>Plug the range back in or switch the breakers on. Set the oven to bake and check for heat. PartSelect suggests the same final check. Let it run to temperature with an oven thermometer inside if you have one. If it still will not heat, leave it for a technician.</p>

      <h2>Parts list</h2>
      <p>Always confirm the part against your full model number on the seller's lookup. Bake elements vary in shape, wattage and terminals. We list names and numbers as plain text, with no links to parts sellers.</p>
      <table class="cost-table">
        <thead><tr><th>Part</th><th>Example part number</th><th>What we saw</th></tr></thead>
        <tbody>
          <tr><td>Oven bake element (Frigidaire, Tappan, Kenmore, Crosley electric ranges)</td><td>316075103 (replaces 316075100, 316075102, 316075104, AP2125026 and others)</td><td>$37.35 on PartSelect, listed in stock on December 13, 2026. Rated 240 V, 2600 W. PartSelect rates the repair really easy at 15 to 30 minutes. This is one example, not a typical price for every range. {x("part", "PartSelect listing")}</td></tr>
          <tr><td>Other brands (GE, Whirlpool, Samsung, LG)</td><td>Varies by model</td><td>Look up with your model number. Hidden elements are a different part from exposed ones.</td></tr>
        </tbody>
      </table>
      <p class="note">Prices change. This one was seen on December 13, 2026 and is not a quote or a promise of the lowest price.</p>

      <h2>Keep it from happening again</h2>
      <ul>
        <li>Do not keep using a damaged element. A visible break or blister means replace it (RepairClinic).</li>
        <li>If a new element fails quickly or the oven still will not heat, the cause is probably elsewhere: the receptacle, wiring, switch, sensor or control (RepairClinic, PartSelect).</li>
      </ul>

      <h2>When to call a professional</h2>
      <ul>
        <li>The element passes the continuity test but the oven still will not heat. The cause may be the temperature sensor, the thermostat control or the control board.</li>
        <li>You see scorched, melted or burnt wiring or a damaged receptacle, or a breaker keeps tripping.</li>
        <li>The surface burners do not heat either, which points to the range's power supply.</li>
        <li>The element's wires have slipped behind the oven wall and you cannot retrieve them.</li>
        <li>The element needs access from the rear, and the range is heavy or built in.</li>
        <li>You are not sure the power is off, or you would need to test voltage on a live range.</li>
        <li>The range is under warranty or you rent. A landlord should arrange the repair.</li>
      </ul>
      {diy_hire_html(page, "oven-range", "oven and range")}

      <h2>Frequently asked questions</h2>
      <h3>Why is my electric oven not heating?</h3>
      <p>The most common culprit is a burned-out bake or broil element, according to RepairClinic. Other causes include a damaged element receptacle, a loose or burnt wire, a defective element switch, the temperature sensor, the thermostat, or the control.</p>
      <h3>How do I know if the bake element is bad?</h3>
      <p>Look for a visible break or blister, then test it with the power off. No continuity on the multimeter means a defective element (RepairClinic). Sears PartsDirect warns that an element can look fine and still not heat.</p>
      <h3>Can I replace an oven element myself?</h3>
      <p>Sears PartsDirect rates an exposed bake element replacement at 15 minutes or less and lists a nut driver set, pliers and work gloves. The key is to switch off all the range's breakers (or unplug it) and confirm it is dead first.</p>
      <h3>The broiler works but the oven will not bake. What now?</h3>
      <p>That points toward the bake element or its wiring. Run the continuity test above, and if the element is good, check the connection and the oven's temperature sensor.</p>

      {diy_related_html(page, "electric-oven-not-heating", ["oven-bake-igniter-replacement", "dryer-drum-not-turning"])}

      <h2>Sources</h2>
      <ul>
        <li>{x("ps", "PartSelect: How to Troubleshoot Oven Heating Issues")}: checking power, testing the bake and broil elements, other components</li>
        <li>{x("rc", "RepairClinic: Why Isn't Your Electric Oven Heating?")}: the continuity test, replacing the element, other causes</li>
        <li>{x("sears", "Sears PartsDirect: How to replace a range exposed bake element")}: tools, breakers, step-by-step, anti-tip note</li>
        <li>{x("part", "PartSelect: Frigidaire 316075103 oven bake element")}: example part number, rating and price (December 13, 2026)</li>
        <li>{x("roch", "Rochester Appliance: the parts we replace most")}: share of range failures and which repairs are DIY-friendly</li>
      </ul>
      <p class="note">General information, not a diagnosis or professional advice. We wrote this from the sources above and have not had it reviewed by a licensed technician. Appliance work involves electricity, so if you are unsure, stop and call a pro. Back to <a href="{e(hub)}">all DIY guides</a>.</p>
    </article>
    """
    desc = fit_seo("Electric oven not heating? Check the range's power, inspect and test the bake element with a multimeter, then replace it. Safety steps, tools, example part cost, when to call a pro.", 155)
    steps = [
        ("Cut the power and let the oven cool", "Unplug the range or switch off both breakers, confirm the display is dead, and remove the racks."),
        ("Inspect the element", "Look for cracks, blisters or a melted spot."),
        ("Take out the element", "Remove the mounting screws, pull it forward and disconnect the two wires without letting them slip behind the wall."),
        ("Test the element for continuity", "With the power off, check the element's resistance with a multimeter. A meter that does not change means a defective element."),
        ("Install the new element", "Connect the wires, push the element through the holes and replace the screws."),
        ("Restore power and test", "Restore power, set the oven to bake and check that it heats."),
    ]
    faqs = [
        ("Why is my electric oven not heating?", "The most common culprit is a burned-out bake or broil element. Other causes include a damaged receptacle, a loose or burnt wire, a defective element switch, the temperature sensor, the thermostat or the control."),
        ("How do I know if the bake element is bad?", "Look for a visible break or blister, then test it with the power off. No continuity on a multimeter means a defective element, though an element can look fine and still not heat."),
        ("Can I replace an oven element myself?", "An exposed bake element is a short repair with a nut driver and pliers. Switch off all the range's breakers or unplug it, and confirm it is dead first."),
        ("The broiler works but the oven will not bake. What now?", "That points toward the bake element or its wiring. Test the element for continuity with the power off, and if it is good, check the connection and the oven's temperature sensor."),
    ]
    diy_write_guide(page, DIY_BAKEELEMENT_PATH, "Electric Oven Not Heating? DIY Fix: Replace the Bake Element", "Electric oven not heating: test and replace the bake element", desc, body, steps,
                    ["Work gloves", "Nut driver", "Pliers", "Digital multimeter", "Headlamp"],
                    ["Oven bake element (for example 316075103, model-matched)"], faqs,
                    "How to test and replace an electric oven bake element", "PT1H", updated=DIY_NEW2_UPDATED)


def write_robots_and_sitemap() -> None:
    origin = (site.get("canonicalOrigin") or "").rstrip("/")
    sitemap_ref = f"{origin}/sitemap.xml" if origin else "/sitemap.xml"
    (ROOT / "robots.txt").write_text(
        "User-agent: *\nAllow: /\n\n"
        f"Sitemap: {sitemap_ref}\n",
        encoding="utf-8",
    )
    urls = []
    for path in SITEMAP_PATHS:
        loc = f"{origin}{path}" if origin else path
        urls.append(f"  <url><loc>{escape(loc)}</loc><lastmod>{TODAY}</lastmod></url>")
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(urls)
        + "\n</urlset>\n"
    )
    (ROOT / "sitemap.xml").write_text(xml, encoding="utf-8")


def write_cname() -> None:
    """Write a GitHub Pages CNAME file when canonicalOrigin is a custom domain."""
    origin = (site.get("canonicalOrigin") or "").rstrip("/")
    if "://" not in origin:
        return
    host = origin.split("://", 1)[1].split("/")[0]
    if not host or host.endswith(".github.io"):
        return
    (ROOT / "CNAME").write_text(host + "\n", encoding="utf-8")


def main() -> None:
    # Keep research/planning files; regenerate HTML output dirs as needed.
    page_home(); remember("index.html")
    for metro in live_metros():
        page_metro(metro)
        remember(f"{metro['slug']}/index.html")
        for subcity in metro.get("cities") or []:
            page_subcity(metro, subcity)
            remember(f"{metro['slug']}/{subcity['slug']}/index.html")
        for app in appliances:
            if listings_for_appliance(app["slug"], metro["slug"]):
                page_appliance(metro, app)
                remember(f"{metro['slug']}/{app['pathSegment']}/index.html")
        for listing in listings_for_metro(metro["slug"]):
            page_profile(listing)
            remember(f"{metro['slug']}/techs/{listing['slug']}/index.html")
    page_guide(); remember("guides/repair-vs-replace/index.html")
    page_bhgs_guide(); remember("guides/check-california-bhgs-registration/index.html")
    page_roc_guide(); remember("guides/check-arizona-roc-license/index.html")
    page_rc_fees(); remember("riverside-county/service-call-fees/index.html")
    page_phx_fees(); remember("phoenix/service-call-fees/index.html")
    page_leadmill_guide(); remember("guides/spot-a-lead-mill-repair-site/index.html")
    page_fridge_cv_guide(); remember("guides/refrigerator-not-cooling-coachella-valley/index.html")
    page_hemet_fridge(); remember("riverside-county/hemet/refrigerator-repair/index.html")
    page_temecula_fridge(); remember("riverside-county/temecula/refrigerator-repair/index.html")
    page_corona_fridge(); remember("riverside-county/corona/refrigerator-repair/index.html")
    page_riverside_fridge(); remember("riverside-county/riverside/refrigerator-repair/index.html")
    page_murrieta_fridge(); remember("riverside-county/murrieta/refrigerator-repair/index.html")
    page_menifee_fridge(); remember("riverside-county/menifee/refrigerator-repair/index.html")
    page_riverside_laundry(); remember("riverside-county/riverside/washer-dryer-repair/index.html")
    page_corona_laundry(); remember("riverside-county/corona/washer-dryer-repair/index.html")
    page_temecula_laundry(); remember("riverside-county/temecula/washer-dryer-repair/index.html")
    page_murrieta_laundry(); remember("riverside-county/murrieta/washer-dryer-repair/index.html")
    page_menifee_laundry(); remember("riverside-county/menifee/washer-dryer-repair/index.html")
    page_murrieta_oven_range(); remember("riverside-county/murrieta/oven-range-repair/index.html")
    page_temecula_oven_range(); remember("riverside-county/temecula/oven-range-repair/index.html")
    page_mesa_fridge(); remember("phoenix/mesa/refrigerator-repair/index.html")
    page_scottsdale_fridge(); remember("phoenix/scottsdale/refrigerator-repair/index.html")
    page_scottsdale_laundry(); remember("phoenix/scottsdale/washer-dryer-repair/index.html")
    page_mesa_laundry(); remember("phoenix/mesa/washer-dryer-repair/index.html")
    page_chandler_fridge(); remember("phoenix/chandler/refrigerator-repair/index.html")
    page_chandler_laundry(); remember("phoenix/chandler/washer-dryer-repair/index.html")
    page_tempe_fridge(); remember("phoenix/tempe/refrigerator-repair/index.html")
    page_gilbert_fridge(); remember("phoenix/gilbert/refrigerator-repair/index.html")
    page_glendale_fridge(); remember("phoenix/glendale/refrigerator-repair/index.html")
    page_peoria_fridge(); remember("phoenix/peoria/refrigerator-repair/index.html")
    page_compare(); remember("compare/independent-vs-chains/index.html")
    page_subzero(); remember("best/sub-zero/index.html")
    page_rc_subzero(); remember("best/sub-zero/riverside-county/index.html")
    page_get_listed(); remember("get-listed/index.html")
    page_for_shops(); remember("for-shops/index.html")
    page_disclosure(); remember("disclosure/index.html")
    page_about(); remember("about/index.html")
    page_diy_hub(); remember("diy/index.html")
    page_diy_dryer(); remember("diy/dryer-not-heating/index.html")
    page_diy_dishwasher(); remember("diy/dishwasher-not-draining/index.html")
    page_diy_washer(); remember("diy/washer-not-draining/index.html")
    page_diy_icemaker(); remember("diy/ice-maker-not-working/index.html")
    page_diy_fridge(); remember("diy/refrigerator-not-cooling/index.html")
    page_diy_bake_igniter(); remember("diy/oven-bake-igniter-replacement/index.html")
    page_diy_dryer_drum(); remember("diy/dryer-drum-not-turning/index.html")
    page_diy_bake_element(); remember("diy/electric-oven-not-heating/index.html")
    page_404()
    write_robots_and_sitemap()
    write_cname()
    (ROOT / ".nojekyll").write_text("", encoding="utf-8")
    remove_do_not_list_profiles()
    print(f"Built {len(SITEMAP_PATHS)} indexable pages + 404. Listings: {len(LISTINGS)}")


def remove_do_not_list_profiles() -> None:
    """Delete leftover profile folders for shops that must stay off the site."""
    metros = [c["slug"] for c in cities]
    for entry in do_not_list:
        slug = (entry.get("slug") or entry.get("id") or "").strip()
        if not slug:
            continue
        city = (entry.get("citySlug") or "").strip()
        targets = [city] if city else metros
        for metro in targets:
            path = ROOT / metro / "techs" / slug
            if path.exists():
                shutil.rmtree(path)
                print(f"Removed do-not-list profile directory: {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
