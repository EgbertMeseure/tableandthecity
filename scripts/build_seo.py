#!/usr/bin/env python3
"""Generate SEO artifacts for Table and the City (https://www.tableandthecity.com):
  - robots.txt
  - sitemap.xml (canonical URLs only, 5 active Belgian cities, exact live-place filter matching js/common.js)
  - Contained static crawlable sample pages:
      /be/gent/index.html
      /be/gent/<id>/index.html  (10 curated Gent places)

Idempotent and repeatable: run after any weekly city data update.
Never invents facts, never marks up third-party ratings as reviews,
and never emits openingHours in structured data where hours are known wrong.
"""
import html
import json
import re
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import escape as xml_escape

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://www.tableandthecity.com"

# Places whose openingHours in the repo are known wrong (e.g. awaiting correction) —
# never emit openingHours in structured data for these IDs.
WRONG_HOURS_IDS = {
    "osm-bassin-n7783901382",  # Bassin (Gent): reported wrong hours, pending update
}

# Contained static HTML sample: 1 city page (Gent) + 10 rich curated Gent places
STATIC_SAMPLE_CITY = "gent"
STATIC_SAMPLE_GENT_IDS = [
    "a-food-affair",
    "afsnis",
    "alberte",
    "arbane",
    "atelier-joost-arijs",
    "baba-jacquet",
    "bakker-klaas-wintercircus",
    "baptist",
    "bar-bassie",
    "bar-bidon",
]

CAT_TO_SCHEMA_TYPE = {
    "bakery": "Bakery",
    "patisserie": "Bakery",
    "coffee_bar": "CafeOrCoffeeShop",
    "coffee_house": "CafeOrCoffeeShop",
    "cafe": "CafeOrCoffeeShop",
    "cocktail_bar": "BarOrPub",
    "wine_bar": "BarOrPub",
    "brown_cafe": "BarOrPub",
    "dance_cafe": "BarOrPub",
    "irish_pub": "BarOrPub",
}

CAT_LABELS = {
    "fine dining": "Fine dining",
    "gastro-bistro": "Gastro-bistro",
    "bistro": "Bistro",
    "brasserie": "Brasserie",
    "casual": "Casual dining",
    "restaurant": "Restaurant",
    "bakery": "Artisan bakery",
    "patisserie": "Patisserie",
    "coffee_bar": "Specialty coffee bar",
    "coffee_house": "Coffee house",
    "cafe": "Café",
    "cocktail_bar": "Cocktail bar",
    "wine_bar": "Wine bar",
    "brown_cafe": "Brown café",
    "dance_cafe": "Dance café",
    "irish_pub": "Irish pub",
    "wine bistro": "Wine bistro",
}


def load_json(path: Path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def live_places_for_city(city_cfg: dict) -> list[dict]:
    """Match js/common.js load(city) exactly: curated (not unverified) + upcoming + osm (not closed)."""
    cid = city_cfg["id"]
    d = load_json(ROOT / city_cfg["data"], {"restaurants": []})
    rs = [dict(r, curated=True) for r in d.get("restaurants", []) if r.get("status") != "unverified"]
    ids = {r["id"] for r in rs}

    if city_cfg.get("upcoming"):
        up = load_json(ROOT / city_cfg["upcoming"], {"upcoming": []})
        for u in up.get("upcoming", []):
            if u.get("id") and u["id"] not in ids:
                rec = dict(u, curated=False, fromUpcoming=True)
                rs.append(rec)
                ids.add(u["id"])

    if city_cfg.get("osm"):
        om = load_json(ROOT / city_cfg["osm"], {"places": []})
        for o in om.get("places", []):
            if o.get("id") and o["id"] not in ids and o.get("status") != "closed":
                rec = dict(o, curated=False, fromOsm=True)
                rs.append(rec)
                ids.add(o["id"])

    return rs


def valid_date(val) -> str | None:
    if isinstance(val, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", val):
        return val
    return None


def schema_type_for(r: dict) -> str:
    cat = (r.get("category") or r.get("type") or "").strip().lower()
    return CAT_TO_SCHEMA_TYPE.get(cat, "Restaurant")


def can_publish_hours(r: dict) -> bool:
    if r.get("id") in WRONG_HOURS_IDS:
        return False
    conflict = str(r.get("dataConflict") or "").lower()
    if "hour" in conflict or "uur" in conflict or "uren" in conflict:
        return False
    hrs = r.get("openingHours")
    return bool(hrs and isinstance(hrs, str) and hrs.strip().lower() not in {"unknown", "onbekend", ""})


def build_place_description(r: dict, city_name: str) -> str:
    parts = [r["name"]]
    cat = CAT_LABELS.get((r.get("category") or r.get("type") or "").strip().lower(), "")
    cuisine = (r.get("cuisine") or "").strip()
    if cuisine and cuisine.lower() != cat.lower():
        parts.append(f"{cuisine} ({cat.lower()})" if cat else cuisine)
    elif cat:
        parts.append(cat)
    loc = f"{r['neighbourhood']}, {city_name}" if r.get("neighbourhood") else city_name
    parts.append(f"in {loc}")
    extras = []
    if r.get("priceLevel") and r["priceLevel"] not in {"unknown", ""}:
        extras.append(r["priceLevel"])
    dist = r.get("distinctions") or {}
    if dist.get("michelin"):
        extras.append(str(dist["michelin"]))
    if dist.get("gaultMillau"):
        extras.append(f"Gault&Millau {dist['gaultMillau']}/20")
    desc = " — ".join(parts[:2]) + " " + parts[2] if len(parts) >= 3 else " ".join(parts)
    if extras:
        desc += " · " + ", ".join(extras)
    desc += ". Address, details and practical info on Table and the City."
    return desc[:160]


def parse_street_address(addr: str, postal: str | None, city_name: str) -> dict:
    out = {"@type": "PostalAddress", "addressLocality": city_name, "addressCountry": "BE"}
    if addr:
        street = addr.split(",")[0].strip()
        if street:
            out["streetAddress"] = street
    if postal:
        out["postalCode"] = str(postal)
    return out


def build_place_jsonld(r: dict, city_cfg: dict, canon_url: str, city_url: str) -> list[dict]:
    city_name = city_cfg["name"]
    obj: dict = {
        "@context": "https://schema.org",
        "@type": schema_type_for(r),
        "name": r["name"],
        "url": canon_url,
        "address": parse_street_address(r.get("address") or "", r.get("postalCode"), city_name),
    }
    if r.get("lat") is not None and r.get("lng") is not None:
        obj["geo"] = {"@type": "GeoCoordinates", "latitude": r["lat"], "longitude": r["lng"]}
    cuisine = (r.get("cuisine") or "").strip()
    if cuisine and cuisine.lower() not in {"unknown", "restaurant"}:
        obj["servesCuisine"] = cuisine
    price = (r.get("priceLevel") or "").strip()
    if price and price.lower() != "unknown":
        obj["priceRange"] = price
    if r.get("phone"):
        obj["telephone"] = r["phone"]
    same_as = [u for u in (r.get("website"), r.get("instagram")) if isinstance(u, str) and u.startswith("http")]
    if same_as:
        obj["sameAs"] = same_as
    if r.get("reservation_url") and str(r["reservation_url"]).startswith("http"):
        obj["acceptsReservations"] = r["reservation_url"]
    if can_publish_hours(r):
        obj["openingHours"] = r["openingHours"]
    if r.get("summary"):
        obj["description"] = r["summary"][:300]

    breadcrumb = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Table and the City", "item": f"{BASE}/"},
            {"@type": "ListItem", "position": 2, "name": city_name, "item": city_url},
            {"@type": "ListItem", "position": 3, "name": r["name"], "item": canon_url},
        ],
    }
    return [obj, breadcrumb]


def write_robots():
    content = (
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /stats-3ig3xdi5.html\n"
        "Disallow: /offline.html\n"
        "Disallow: /promote-thanks.html\n"
        "Disallow: /world.html\n"
        "Disallow: /changes.html\n"
        "\n"
        f"Sitemap: {BASE}/sitemap.xml\n"
    )
    (ROOT / "robots.txt").write_text(content, encoding="utf-8")


STATIC_CSS = """
body{margin:0;background:#0b0b0b;color:#f4efe6;font-family:Montserrat,system-ui,-apple-system,sans-serif;line-height:1.6}
a{color:#e6d5b8}
.wrap{max-width:860px;margin:0 auto;padding:28px 20px 56px}
.top{display:flex;align-items:center;justify-content:space-between;gap:16px;padding-bottom:20px;border-bottom:1px solid rgba(255,255,255,.12);margin-bottom:28px}
.top img{height:34px;width:auto;display:block}
.crumb{font-size:13px;color:rgba(244,239,230,.7);margin:0 0 12px}
.crumb a{color:rgba(244,239,230,.85);text-decoration:none}
.crumb a:hover{text-decoration:underline}
h1{font-family:'Playfair Display',Georgia,serif;font-weight:500;font-size:clamp(30px,5vw,44px);line-height:1.15;margin:0 0 12px;color:#fff}
.sub{font-size:15px;color:rgba(244,239,230,.78);margin:0 0 22px}
.cta{display:inline-block;padding:11px 20px;border-radius:999px;background:#f4efe6;color:#0b0b0b;text-decoration:none;font-weight:600;font-size:14px;margin:4px 10px 16px 0}
.cta--ghost{background:transparent;color:#f4efe6;border:1px solid rgba(244,239,230,.35)}
.card{background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.1);border-radius:14px;padding:20px 22px;margin:18px 0}
.meta{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px 18px;margin:0;padding:0;list-style:none}
.meta li strong{display:block;font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:rgba(244,239,230,.6);margin-bottom:3px}
.list{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:12px;padding:0;list-style:none;margin:16px 0 0}
.list li{background:rgba(255,255,255,.035);border:1px solid rgba(255,255,255,.09);border-radius:10px;padding:12px 14px}
.list li a{text-decoration:none;font-weight:600;color:#fff;display:block;margin-bottom:3px}
.list li a:hover{text-decoration:underline}
.list li span{font-size:13px;color:rgba(244,239,230,.72)}
.foot{margin-top:36px;padding-top:18px;border-top:1px solid rgba(255,255,255,.12);font-size:13px;color:rgba(244,239,230,.65)}
"""


def render_static_place(r: dict, city_cfg: dict, sample_peers: list[dict]) -> str:
    cid = city_cfg["id"]
    city_name = city_cfg["name"]
    canon = f"{BASE}/be/{cid}/{quote(r['id'])}/"
    city_canon = f"{BASE}/be/{cid}/"
    interactive = f"/restaurant.html?country=be&city={cid}&id={quote(r['id'])}"
    guide_url = f"/guide.html?country=be&city={cid}"
    title = f"{r['name']} — {city_name} — Table and the City"
    desc = build_place_description(r, city_name)
    ld = build_place_jsonld(r, city_cfg, canon, city_canon)
    ld_scripts = "\n".join(
        f'<script type="application/ld+json">{json.dumps(item, ensure_ascii=False)}</script>'
        for item in ld
    )
    cat_label = CAT_LABELS.get((r.get("category") or r.get("type") or "").strip().lower(), "Place")
    facts = []
    if r.get("address"):
        facts.append(("Address", html.escape(r["address"])))
    if r.get("neighbourhood"):
        facts.append(("Neighbourhood", html.escape(r["neighbourhood"])))
    if r.get("cuisine") and r["cuisine"].lower() != "unknown":
        facts.append(("Cuisine", html.escape(r["cuisine"])))
    if r.get("chef") and str(r["chef"]).lower() != "unknown":
        facts.append(("Chef", html.escape(str(r["chef"]))))
    if r.get("priceLevel") and r["priceLevel"].lower() != "unknown":
        facts.append(("Price level", html.escape(r["priceLevel"])))
    dist = r.get("distinctions") or {}
    dist_parts = []
    if dist.get("michelin"):
        dist_parts.append(str(dist["michelin"]))
    if dist.get("gaultMillau"):
        dist_parts.append(f"Gault&Millau {dist['gaultMillau']}/20")
    if dist_parts:
        facts.append(("Distinctions", html.escape(" · ".join(dist_parts))))
    if can_publish_hours(r):
        facts.append(("Opening hours", html.escape(r["openingHours"])))
    if r.get("phone"):
        facts.append(("Phone", f'<a href="tel:{html.escape(r["phone"])}">{html.escape(r["phone"])}</a>'))
    if r.get("website"):
        facts.append(("Website", f'<a href="{html.escape(r["website"])}" rel="noopener" target="_blank">{html.escape(r["website"].replace("https://", "").replace("http://", "").rstrip("/"))}</a>'))
    if r.get("reservation_url"):
        facts.append(("Reservations", f'<a href="{html.escape(r["reservation_url"])}" rel="noopener" target="_blank">Book a table</a>'))

    facts_html = "".join(f"<li><strong>{k}</strong>{v}</li>" for k, v in facts)
    summary_html = ""
    if r.get("summary"):
        slang = r.get("summaryLang") or "en"
        lang_attr = f' lang="{html.escape(slang)}"' if slang != "en" else ""
        summary_html = f'<div class="card"><p{lang_attr} style="margin:0">{html.escape(r["summary"])}</p></div>'

    peers_html = "".join(
        f'<li><a href="/be/{cid}/{quote(p["id"])}/">{html.escape(p["name"])}</a><span>{html.escape(p.get("cuisine") or CAT_LABELS.get((p.get("category") or "").lower(), ""))}</span></li>'
        for p in sample_peers if p["id"] != r["id"]
    )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(desc)}">
<link rel="canonical" href="{html.escape(canon)}">
<link rel="icon" href="/favicon.ico" sizes="16x16 32x32 48x48">
<link rel="icon" href="/img/brand/favicon.svg" type="image/svg+xml">
<meta name="theme-color" content="#0b0b0b">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Table and the City">
<meta property="og:title" content="{html.escape(title)}">
<meta property="og:description" content="{html.escape(desc)}">
<meta property="og:url" content="{html.escape(canon)}">
<meta property="og:image" content="{BASE}/img/share-card.jpg">
<meta name="twitter:card" content="summary_large_image">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Playfair+Display:wght@500;600&family=Montserrat:wght@400;500;600&display=swap" rel="stylesheet">
<style>{STATIC_CSS}</style>
{ld_scripts}
</head>
<body>
<div class="wrap">
  <header class="top">
    <a href="/"><img src="/img/brand/lockup-horizontal-white.svg" alt="Table and the City" width="162" height="34"></a>
    <a href="{html.escape(guide_url)}">{html.escape(city_name)} guide</a>
  </header>
  <main>
    <p class="crumb"><a href="/">Home</a> · <a href="/be/{cid}/">{html.escape(city_name)}</a> · {html.escape(r["name"])}</p>
    <h1>{html.escape(r["name"])}</h1>
    <p class="sub">{html.escape(cat_label)}{(" · " + html.escape(r["cuisine"])) if r.get("cuisine") and r["cuisine"].lower() != cat_label.lower() else ""} in {html.escape(city_name)}, Belgium</p>
    <p>
      <a class="cta" href="{html.escape(interactive)}">Open full interactive page (photos, map &amp; menu)</a>
      <a class="cta cta--ghost" href="{html.escape(guide_url)}#explore">Explore all places in {html.escape(city_name)}</a>
    </p>
    {summary_html}
    <div class="card"><ul class="meta">{facts_html}</ul></div>
    <section aria-labelledby="more-h">
      <h2 id="more-h" style="font-family:'Playfair Display',Georgia,serif;font-weight:500;font-size:22px;margin:28px 0 8px">More curated places in {html.escape(city_name)}</h2>
      <ul class="list">{peers_html}</ul>
    </section>
  </main>
  <footer class="foot">
    Table and the City · <a href="{html.escape(guide_url)}">{html.escape(city_name)} interactive guide</a> · <a href="/about.html?country=be&amp;city={cid}">About the data</a> · <a href="/privacy.html">Privacy</a>
  </footer>
</div>
</body>
</html>
"""


def render_static_city(city_cfg: dict, all_places: list[dict], sample_places: list[dict]) -> str:
    cid = city_cfg["id"]
    city_name = city_cfg["name"]
    canon = f"{BASE}/be/{cid}/"
    guide_url = f"/guide.html?country=be&city={cid}"
    title = f"Table and the City — {city_name}: restaurants, cafés, coffee & bakeries"
    desc = (
        f"Curated guide to {city_name} ({len(all_places)} places): restaurants, bistros, cafés, "
        f"specialty coffee and artisan bakeries on Table and the City."
    )
    sample_ids = {p["id"] for p in sample_places}
    curated = [r for r in all_places if r.get("curated")]
    ld = [
        {
            "@context": "https://schema.org",
            "@type": "CollectionPage",
            "name": title,
            "description": desc,
            "url": canon,
            "isPartOf": {"@type": "WebSite", "name": "Table and the City", "url": f"{BASE}/"},
            "mainEntity": {
                "@type": "ItemList",
                "numberOfItems": len(curated),
                "itemListElement": [
                    {
                        "@type": "ListItem",
                        "position": idx + 1,
                        "name": r["name"],
                        "url": f"{BASE}/be/{cid}/{quote(r['id'])}/" if r["id"] in sample_ids else f"{BASE}/restaurant.html?country=be&city={cid}&id={quote(r['id'])}",
                    }
                    for idx, r in enumerate(curated[:50])
                ],
            },
        },
        {
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Table and the City", "item": f"{BASE}/"},
                {"@type": "ListItem", "position": 2, "name": city_name, "item": canon},
            ],
        },
    ]
    ld_scripts = "\n".join(
        f'<script type="application/ld+json">{json.dumps(item, ensure_ascii=False)}</script>'
        for item in ld
    )
    sample_items = "".join(
        f'<li><a href="/be/{cid}/{quote(r["id"])}/">{html.escape(r["name"])}</a><span>{html.escape((r.get("cuisine") or CAT_LABELS.get((r.get("category") or "").lower(), "")) + (" · " + r["neighbourhood"] if r.get("neighbourhood") else ""))}</span></li>'
        for r in sample_places
    )
    more_curated = "".join(
        f'<li><a href="/restaurant.html?country=be&amp;city={cid}&amp;id={quote(r["id"])}">{html.escape(r["name"])}</a><span>{html.escape(r.get("cuisine") or CAT_LABELS.get((r.get("category") or "").lower(), ""))}</span></li>'
        for r in curated if r["id"] not in sample_ids
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(desc)}">
<link rel="canonical" href="{html.escape(canon)}">
<link rel="icon" href="/favicon.ico" sizes="16x16 32x32 48x48">
<link rel="icon" href="/img/brand/favicon.svg" type="image/svg+xml">
<meta name="theme-color" content="#0b0b0b">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Table and the City">
<meta property="og:title" content="{html.escape(title)}">
<meta property="og:description" content="{html.escape(desc)}">
<meta property="og:url" content="{html.escape(canon)}">
<meta property="og:image" content="{BASE}/img/share-card.jpg">
<meta name="twitter:card" content="summary_large_image">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Playfair+Display:wght@500;600&family=Montserrat:wght@400;500;600&display=swap" rel="stylesheet">
<style>{STATIC_CSS}</style>
{ld_scripts}
</head>
<body>
<div class="wrap">
  <header class="top">
    <a href="/"><img src="/img/brand/lockup-horizontal-white.svg" alt="Table and the City" width="162" height="34"></a>
    <a href="{html.escape(guide_url)}">Interactive {html.escape(city_name)} map &amp; filters</a>
  </header>
  <main>
    <p class="crumb"><a href="/">Home</a> · {html.escape(city_name)}</p>
    <h1>{html.escape(city_name)} — restaurants, cafés, coffee &amp; bakeries</h1>
    <p class="sub">{len(all_places)} live places in {html.escape(city_name)} ({len(curated)} hand-curated), including fine dining, bistros, brown cafés, specialty coffee and artisan bakeries.</p>
    <p>
      <a class="cta" href="{html.escape(guide_url)}">Open interactive {html.escape(city_name)} guide</a>
      <a class="cta cta--ghost" href="/privatechef.html?country=be&amp;city={cid}">Private chefs in {html.escape(city_name)}</a>
    </p>
    <section aria-labelledby="feat-h">
      <h2 id="feat-h" style="font-family:'Playfair Display',Georgia,serif;font-weight:500;font-size:22px;margin:24px 0 8px">Featured places in {html.escape(city_name)}</h2>
      <ul class="list">{sample_items}</ul>
    </section>
    <section aria-labelledby="all-h">
      <h2 id="all-h" style="font-family:'Playfair Display',Georgia,serif;font-weight:500;font-size:22px;margin:28px 0 8px">All curated places in {html.escape(city_name)} ({len(curated)})</h2>
      <ul class="list">{more_curated}</ul>
    </section>
  </main>
  <footer class="foot">
    Table and the City · Other cities: <a href="/guide.html?country=be&amp;city=antwerpen">Antwerp</a> · <a href="/guide.html?country=be&amp;city=brussel">Brussels</a> · <a href="/guide.html?country=be&amp;city=brugge">Bruges</a> · <a href="/guide.html?country=be&amp;city=oostende">Ostend</a> · <a href="/privacy.html">Privacy</a>
  </footer>
</div>
</body>
</html>
"""


def main():
    cfg = load_json(ROOT / "data" / "cities.json", {})
    be = next(co for co in cfg.get("countries", []) if co.get("code") == "BE")
    active_cities = [c for c in be.get("cities", []) if c.get("active")]

    write_robots()

    urls: list[tuple[str, str | None]] = [(f"{BASE}/", None)]
    sample_id_set = set(STATIC_SAMPLE_GENT_IDS)
    counts = {}

    for city in active_cities:
        cid = city["id"]
        places = live_places_for_city(city)
        counts[cid] = len(places)

        # City guide canonical URL (Gent uses static sample /be/gent/, others use guide.html?country=be&city=...)
        if cid == STATIC_SAMPLE_CITY:
            urls.append((f"{BASE}/be/{cid}/", None))
            sample_places = [r for r in places if r["id"] in sample_id_set]
            sample_places.sort(key=lambda r: STATIC_SAMPLE_GENT_IDS.index(r["id"]))
            city_dir = ROOT / "be" / cid
            city_dir.mkdir(parents=True, exist_ok=True)
            (city_dir / "index.html").write_text(
                render_static_city(city, places, sample_places), encoding="utf-8"
            )
            for r in sample_places:
                pdir = city_dir / r["id"]
                pdir.mkdir(parents=True, exist_ok=True)
                (pdir / "index.html").write_text(
                    render_static_place(r, city, sample_places), encoding="utf-8"
                )
        else:
            urls.append((f"{BASE}/guide.html?country=be&city={cid}", None))

        # Per-city secondary indexable pages
        urls.append((f"{BASE}/about.html?country=be&city={cid}", None))
        urls.append((f"{BASE}/privatechef.html?country=be&city={cid}", None))

        # All live places in this city (canonical URLs only, zero duplicates)
        for r in places:
            lm = valid_date(r.get("lastChanged")) or valid_date(r.get("dateChecked"))
            if cid == STATIC_SAMPLE_CITY and r["id"] in sample_id_set:
                urls.append((f"{BASE}/be/{cid}/{quote(r['id'])}/", lm))
            else:
                urls.append((f"{BASE}/restaurant.html?country=be&city={cid}&id={quote(r['id'])}", lm))

    # Build valid sitemap.xml
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    seen = set()
    for loc, lm in urls:
        if loc in seen:
            continue
        seen.add(loc)
        lm_tag = f"<lastmod>{lm}</lastmod>" if lm else ""
        lines.append(f"  <url><loc>{xml_escape(loc)}</loc>{lm_tag}</url>")
    lines.append("</urlset>\n")
    (ROOT / "sitemap.xml").write_text("\n".join(lines), encoding="utf-8")

    print(f"robots.txt written")
    print(f"sitemap.xml written: {len(seen)} canonical URLs across {len(active_cities)} cities {counts}")
    print(f"static sample written: /be/{STATIC_SAMPLE_CITY}/ + {len(STATIC_SAMPLE_GENT_IDS)} Gent places")


if __name__ == "__main__":
    main()
