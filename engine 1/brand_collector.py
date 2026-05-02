"""
Engine 1 — Brand Collector (Zero-Effort Onboarding)
Scrapes a brand's website using Playwright (handles JS-rendered pages)
and auto-builds a BrandProfile.

Cost-aware:
- Website scrape: 0 units (Playwright)
- Optional social enrichment: ~3u IG (info, no posts) + 1u TT (info)
  Set enrich_socials=False to skip API entirely.
- Full enrichment with posts: ~11u total (down from ~50u in v1)
"""
import re
import sys
import os
from collections import Counter
from datetime import datetime
from urllib.parse import urljoin

from playwright.sync_api import sync_playwright
from bs4 import BeautifulSoup

from .config import SCRAPE_TIMEOUT_MS, JS_RENDER_WAIT_MS, log
from .utils import (
    INDUSTRY_KEYWORDS, TONE_KEYWORDS,
    extract_handle_from_url, tld_to_country, infer_audience,
)

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from models import BrandProfile


# ─────────────────────────────────────────────
# KEYWORD DETECTION
# ─────────────────────────────────────────────

def _detect_category(text: str, keyword_map: dict) -> str:
    """Return the BEST matching category (most keyword hits)."""
    text_lower = text.lower()
    best_cat, best_count = "", 0
    for category, words in keyword_map.items():
        count = sum(1 for word in words if word in text_lower)
        if count > best_count:
            best_cat, best_count = category, count
    return best_cat


def _detect_all_categories(text: str, keyword_map: dict) -> list[str]:
    """Return matching categories with at least 2 keyword hits, sorted by relevance."""
    text_lower = text.lower()
    scored = []
    for category, words in keyword_map.items():
        count = sum(1 for word in words if word in text_lower)
        if count >= 2:
            scored.append((category, count))
    scored.sort(key=lambda x: x[1], reverse=True)
    return [cat for cat, _ in scored]


# ─────────────────────────────────────────────
# WEBSITE SCRAPER
# ─────────────────────────────────────────────

def scrape_website(url: str) -> dict:
    """
    Scrape a website using Playwright (headless Chromium).
    Extracts brand name, description, social links, industry, tone, keywords,
    logo, and locale signals (html lang, og:locale).
    """
    if not url.startswith("http"):
        url = "https://" + url

    data = {
        "brand_name": "",
        "description": "",
        "logo_url": "",
        "industry": "",
        "brand_tone": "",
        "keywords": [],
        "content_categories": [],
        "instagram_handle": "",
        "tiktok_handle": "",
        "youtube_handle": "",
        "facebook_url": "",
        "linkedin_url": "",
        "html_lang": "",
        "og_locale": "",
    }

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                )
            )
            page.goto(url, wait_until="domcontentloaded", timeout=SCRAPE_TIMEOUT_MS)
            page.wait_for_timeout(JS_RENDER_WAIT_MS)
            html = page.content()
            browser.close()

        soup = BeautifulSoup(html, "html.parser")

        # ── Brand name (priority: og:site_name > og:title > <title>) ──
        if soup.title and soup.title.string:
            data["brand_name"] = soup.title.string.strip()

        for prop in ["og:site_name", "og:title"]:
            tag = soup.find("meta", property=prop)
            if tag and tag.get("content", "").strip():
                data["brand_name"] = tag["content"].strip()
                break

        for sep in [" | ", " - ", " — ", " – ", " :: "]:
            if sep in data["brand_name"]:
                data["brand_name"] = data["brand_name"].split(sep)[0].strip()
                break

        # ── Description ──
        for selector in [
            ("meta", {"attrs": {"name": "description"}}),
            ("meta", {"attrs": {"name": "Description"}}),
            ("meta", {"property": "og:description"}),
            ("meta", {"attrs": {"name": "twitter:description"}}),
        ]:
            tag = soup.find(selector[0], **selector[1])
            if tag and tag.get("content", "").strip():
                data["description"] = tag["content"].strip()
                break

        # ── Logo URL ──
        for selector in [
            ("meta", {"property": "og:image"}),
            ("link", {"attrs": {"rel": "icon"}}),
            ("link", {"attrs": {"rel": "shortcut icon"}}),
            ("link", {"attrs": {"rel": "apple-touch-icon"}}),
        ]:
            tag = soup.find(selector[0], **selector[1])
            if tag:
                logo = tag.get("content") or tag.get("href")
                if logo:
                    data["logo_url"] = urljoin(url, logo)
                    break

        if not data["logo_url"]:
            for img in soup.find_all("img", src=True):
                src = img.get("src", "").lower()
                alt = img.get("alt", "").lower()
                cls = " ".join(img.get("class", [])).lower()
                if any(kw in src + alt + cls for kw in ["logo", "brand", "marque"]):
                    data["logo_url"] = urljoin(url, img["src"])
                    break

        # ── Keywords from meta tag ──
        for name in ["keywords", "Keywords"]:
            kw_tag = soup.find("meta", attrs={"name": name})
            if kw_tag and kw_tag.get("content"):
                data["keywords"] = [
                    k.strip() for k in kw_tag["content"].split(",") if k.strip()
                ]
                break

        # ── Locale signals ──
        html_tag = soup.find("html")
        if html_tag and html_tag.get("lang"):
            data["html_lang"] = html_tag["lang"].strip()

        og_loc = soup.find("meta", property="og:locale")
        if og_loc and og_loc.get("content"):
            data["og_locale"] = og_loc["content"].strip()

        # ── Body text for industry/tone detection ──
        elements = soup.find_all(["p", "h1", "h2", "h3", "h4", "span", "li", "a"])
        body_text = " ".join(el.get_text(strip=True) for el in elements[:40])

        full_text = " ".join([
            data["brand_name"],
            data["description"],
            " ".join(data["keywords"]),
            body_text,
        ])

        data["industry"] = _detect_category(full_text, INDUSTRY_KEYWORDS)
        data["brand_tone"] = _detect_category(full_text, TONE_KEYWORDS)
        data["content_categories"] = _detect_all_categories(full_text, INDUSTRY_KEYWORDS)

        # ── Social links ──
        for a_tag in soup.find_all("a", href=True):
            href = a_tag["href"]

            if "instagram.com" in href and not data["instagram_handle"]:
                data["instagram_handle"] = extract_handle_from_url(href, "instagram.com")

            elif "tiktok.com" in href and not data["tiktok_handle"]:
                match = re.search(r"tiktok\.com/@([^/?]+)", href)
                if match:
                    data["tiktok_handle"] = match.group(1)

            elif "youtube.com" in href and not data["youtube_handle"]:
                data["youtube_handle"] = extract_handle_from_url(href, "youtube.com")

            elif "facebook.com" in href and not data["facebook_url"]:
                clean = href.split("?")[0].strip("/")
                if "facebook.com" in clean and len(clean) > len("https://www.facebook.com"):
                    data["facebook_url"] = clean

            elif "linkedin.com" in href and not data["linkedin_url"]:
                data["linkedin_url"] = href.split("?")[0].strip("/")

        log.info(
            f"Scraped {url}: name='{data['brand_name']}', "
            f"industry='{data['industry']}', tone='{data['brand_tone']}', "
            f"socials: IG={bool(data['instagram_handle'])}, "
            f"TT={bool(data['tiktok_handle'])}, FB={bool(data['facebook_url'])}, "
            f"YT={bool(data['youtube_handle'])}, LI={bool(data['linkedin_url'])}"
        )

    except Exception as e:
        log.error(f"Scrape failed for {url}: {e}")

    return data


# ─────────────────────────────────────────────
# COUNTRY DETECTION
# ─────────────────────────────────────────────

LOCALE_COUNTRY_MAP = {
    "ar_tn": "TN", "fr_tn": "TN",
    "ar_ma": "MA", "fr_ma": "MA",
    "ar_dz": "DZ", "fr_dz": "DZ",
    "ar_ly": "LY",
    "fr_fr": "FR",
}


def _infer_country(url: str, html_lang: str, og_locale: str) -> str:
    """Combine TLD + html lang + og:locale into a best-guess country code."""
    # 1. TLD is the most reliable for North-Africa ccTLDs
    c = tld_to_country(url)
    if c:
        return c
    # 2. og:locale (e.g., "fr_TN")
    if og_locale:
        c = LOCALE_COUNTRY_MAP.get(og_locale.lower().replace("-", "_"))
        if c:
            return c
        # extract trailing region code if present
        m = re.search(r"[_-]([A-Z]{2})$", og_locale)
        if m:
            return m.group(1).upper()
    # 3. html lang sometimes carries region too
    if html_lang:
        m = re.search(r"[_-]([A-Z]{2})", html_lang)
        if m:
            return m.group(1).upper()
    return ""


# ─────────────────────────────────────────────
# POSTING-FREQUENCY HELPER
# ─────────────────────────────────────────────

def _posting_frequency(post_dates: list[str]) -> float:
    """Posts per week, computed from real first/last post dates. 0 if <2 posts."""
    parsed = []
    for d in post_dates:
        if not d:
            continue
        try:
            parsed.append(datetime.fromisoformat(d))
        except (ValueError, TypeError):
            continue
    if len(parsed) < 2:
        return 0.0
    span_days = (max(parsed) - min(parsed)).days
    if span_days <= 0:
        return float(len(parsed))  # all on same day → at least N posts/week
    weeks = span_days / 7.0
    return round(len(parsed) / weeks, 2)


# ─────────────────────────────────────────────
# FACEBOOK & YOUTUBE PUBLIC PAGE SCRAPING (free, Playwright)
# ─────────────────────────────────────────────

def _scrape_with_playwright(url: str) -> str:
    """Quick Playwright page load → return full HTML. Reused by FB/YT scrapers."""
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                )
            )
            page.goto(url, wait_until="domcontentloaded", timeout=SCRAPE_TIMEOUT_MS)
            page.wait_for_timeout(JS_RENDER_WAIT_MS)
            html = page.content()
            browser.close()
            return html
    except Exception as e:
        log.warning(f"Playwright scrape failed for {url}: {e}")
        return ""


def scrape_facebook(facebook_url: str) -> dict:
    """
    Scrape a public Facebook page for about text and follower count.
    Returns {"about": ..., "followers": ..., "category": ...}
    """
    result = {"about": "", "followers": 0, "category": ""}
    if not facebook_url:
        return result

    html = _scrape_with_playwright(facebook_url)
    if not html:
        return result

    soup = BeautifulSoup(html, "html.parser")

    # Facebook meta tags often have good info
    og_desc = soup.find("meta", property="og:description")
    if og_desc and og_desc.get("content"):
        result["about"] = og_desc["content"].strip()

    # Try to find follower count from text
    text = soup.get_text(" ", strip=True)
    import re as _re
    for pattern in [
        r"([\d,\.]+[KMkm]?)\s*(?:followers|abonnés|likes|personnes aiment)",
        r"(?:followers|abonnés|likes)\s*[:\s]*([\d,\.]+[KMkm]?)",
    ]:
        m = _re.search(pattern, text, _re.I)
        if m:
            raw = m.group(1).replace(",", "").replace(".", "")
            raw = raw.upper()
            if raw.endswith("K"):
                result["followers"] = int(float(raw[:-1]) * 1_000)
            elif raw.endswith("M"):
                result["followers"] = int(float(raw[:-1]) * 1_000_000)
            else:
                try:
                    result["followers"] = int(raw)
                except ValueError:
                    pass
            break

    log.info(f"Facebook scraped: about={bool(result['about'])}, followers={result['followers']}")
    return result


def scrape_youtube(youtube_url: str) -> dict:
    """
    Scrape a public YouTube channel for description and subscriber count.
    Returns {"about": ..., "subscribers": ...}
    """
    result = {"about": "", "subscribers": 0}
    if not youtube_url:
        return result

    # Normalize to channel URL
    url = youtube_url
    if not url.startswith("http"):
        url = "https://www.youtube.com/" + url

    html = _scrape_with_playwright(url)
    if not html:
        return result

    soup = BeautifulSoup(html, "html.parser")

    # YouTube meta description
    og_desc = soup.find("meta", property="og:description")
    if og_desc and og_desc.get("content"):
        result["about"] = og_desc["content"].strip()

    # YouTube embeds subscriber count in page text
    text = soup.get_text(" ", strip=True)
    import re as _re
    for pattern in [
        r"([\d,\.]+[KMkm]?)\s*(?:subscribers|abonnés)",
        r"(?:subscribers|abonnés)\s*([\d,\.]+[KMkm]?)",
    ]:
        m = _re.search(pattern, text, _re.I)
        if m:
            raw = m.group(1).replace(",", "").replace(".", "")
            raw = raw.upper()
            if raw.endswith("K"):
                result["subscribers"] = int(float(raw[:-1]) * 1_000)
            elif raw.endswith("M"):
                result["subscribers"] = int(float(raw[:-1]) * 1_000_000)
            else:
                try:
                    result["subscribers"] = int(raw)
                except ValueError:
                    pass
            break

    log.info(f"YouTube scraped: about={bool(result['about'])}, subscribers={result['subscribers']}")
    return result


# ─────────────────────────────────────────────
# SOCIAL PROFILE ENRICHMENT
# ─────────────────────────────────────────────

def _enrich_from_socials(
    profile: BrandProfile,
    fetch_posts: bool = True,
) -> BrandProfile:
    """
    Fill posting_frequency, avg_engagement_rate, social_followers,
    content_style from connected socials.

    Always passes fetch_comments=False — comment text is not used for brand
    profiling, so paying for comments is pure waste.

    Cost (typical): ~3u IG (info+5 posts) + 1u TT info-only with fetch_posts=False,
    or ~11u IG+TT with fetch_posts=True.
    """
    total_followers = 0
    all_post_dates: list[str] = []
    all_hashtags: list[str] = []
    all_media_types: list[str] = []
    all_bios: list[str] = []
    engagement_rates: list[float] = []
    all_mentions: list[str] = []

    # ── Instagram ──
    if profile.instagram_handle:
        try:
            from .instagram_collector import collect_instagram
            log.info(f"Enriching from Instagram @{profile.instagram_handle}...")
            ig_profile = collect_instagram(
                profile.instagram_handle,
                fetch_comments=False,
                chunk_size=5 if fetch_posts else 1,
                max_posts=5 if fetch_posts else 0,
            )
            if ig_profile:
                total_followers += ig_profile.followers
                if ig_profile.engagement_rate > 0:
                    engagement_rates.append(ig_profile.engagement_rate)
                if ig_profile.bio:
                    all_bios.append(ig_profile.bio)
                for post in ig_profile.posts:
                    all_post_dates.append(post.date)
                    all_hashtags.extend(post.hashtags)
                    all_media_types.append(post.media_type)
                all_mentions.extend(ig_profile.brand_collaborations)
        except Exception as e:
            log.warning(f"IG enrichment failed for @{profile.instagram_handle}: {e}")

    # ── TikTok ──
    if profile.tiktok_handle:
        try:
            from .tiktok_collector import collect_tiktok
            log.info(f"Enriching from TikTok @{profile.tiktok_handle}...")
            tt_profile = collect_tiktok(
                profile.tiktok_handle,
                fetch_comments=False,
                depth=1 if fetch_posts else 1,  # depth=0 not supported; min cost 1u
                max_posts=10 if fetch_posts else 0,
            )
            if tt_profile:
                total_followers += tt_profile.followers
                if tt_profile.engagement_rate > 0:
                    engagement_rates.append(tt_profile.engagement_rate)
                if tt_profile.bio:
                    all_bios.append(tt_profile.bio)
                for post in tt_profile.posts:
                    all_post_dates.append(post.date)
                    all_hashtags.extend(post.hashtags)
                    all_media_types.append(post.media_type)
                all_mentions.extend(tt_profile.brand_collaborations)
        except Exception as e:
            log.warning(f"TT enrichment failed for @{profile.tiktok_handle}: {e}")

    # ── Facebook (Playwright, free) ──
    if profile.facebook_url:
        fb_data = scrape_facebook(profile.facebook_url)
        if fb_data["followers"] > 0:
            total_followers += fb_data["followers"]
        if fb_data["about"]:
            all_bios.append(fb_data["about"])

    # ── YouTube (Playwright, free) ──
    if profile.youtube_handle:
        yt_url = profile.youtube_handle
        if not yt_url.startswith("http"):
            yt_url = f"https://www.youtube.com/{yt_url}"
        yt_data = scrape_youtube(yt_url)
        if yt_data["subscribers"] > 0:
            total_followers += yt_data["subscribers"]
        if yt_data["about"]:
            all_bios.append(yt_data["about"])

    # ── Fill BrandProfile fields ──
    profile.social_followers = total_followers

    if engagement_rates:
        profile.avg_engagement_rate = round(
            sum(engagement_rates) / len(engagement_rates), 4
        )

    profile.posting_frequency = _posting_frequency(all_post_dates)

    # Content style: top hashtags + media-type mix
    style_parts: list[str] = []
    if all_hashtags:
        top_tags = Counter(all_hashtags).most_common(5)
        style_parts.append(", ".join(f"#{tag}" for tag, _ in top_tags))
    if all_media_types:
        mix = Counter(all_media_types)
        total = sum(mix.values())
        mix_str = ", ".join(
            f"{m}={round(c/total*100)}%" for m, c in mix.most_common()
        )
        style_parts.append(f"media: {mix_str}")
    profile.content_style = " | ".join(style_parts)

    # Hashtag-driven industry refinement (social signal > website guess)
    if all_hashtags:
        hashtag_text = " ".join(all_hashtags)
        social_industry = _detect_category(hashtag_text, INDUSTRY_KEYWORDS)
        if social_industry:
            profile.industry = social_industry
        social_categories = _detect_all_categories(hashtag_text, INDUSTRY_KEYWORDS)
        if social_categories:
            combined = list(dict.fromkeys(social_categories + profile.content_categories))
            profile.content_categories = combined

    # ── Fill keywords from hashtags (if still empty) ──
    if not profile.keywords and all_hashtags:
        top_kw = Counter(all_hashtags).most_common(10)
        profile.keywords = [tag for tag, _ in top_kw]

    # ── Fill description from IG/TT bio (if still empty) ──
    if not profile.description:
        for bio in all_bios:
            if bio and len(bio) > 10:
                profile.description = bio
                break

    # ── Audience inference ──
    active_platforms = []
    if profile.instagram_handle:
        active_platforms.append("instagram")
    if profile.tiktok_handle:
        active_platforms.append("tiktok")
    if profile.facebook_url:
        active_platforms.append("facebook")
    if profile.youtube_handle:
        active_platforms.append("youtube")
    if profile.linkedin_url:
        active_platforms.append("linkedin")

    audience = infer_audience(all_hashtags, active_platforms, profile.industry)
    if not profile.target_audience_age:
        profile.target_audience_age = audience["age"]
    if not profile.target_audience_gender:
        profile.target_audience_gender = audience["gender"]

    log.info(
        f"Social enrichment done: {total_followers} followers, "
        f"engagement={profile.avg_engagement_rate}%, "
        f"posting_freq={profile.posting_frequency}/wk, "
        f"audience={audience['age']} {audience['gender']} (conf={audience['confidence']}), "
        f"style='{profile.content_style[:60]}'"
    )
    return profile


# ─────────────────────────────────────────────
# MAIN COLLECTOR
# ─────────────────────────────────────────────

def collect_brand(
    url: str,
    instagram: str = "",
    tiktok: str = "",
    facebook: str = "",
    youtube: str = "",
    linkedin: str = "",
    enrich_socials: bool = True,
    fetch_posts: bool = True,
) -> BrandProfile:
    """
    Full brand auto-detection pipeline:
    1. Scrape website (Playwright, free) → name, description, industry, social links, locale
    2. Scrape Facebook + YouTube pages (Playwright, free) → about text, followers
    3. Enrich from IG + TikTok (EnsembleData API) → engagement, posting freq, style
    4. Infer audience age/gender from hashtag signals + platform mix
    5. Smart-merge: fill description, keywords from best available source

    The user provides ALL their URLs. The system fills every field it can.
    """
    web_data = scrape_website(url)

    profile = BrandProfile(
        brand_name=web_data["brand_name"] or url,
        website_url=url,
        instagram_handle=instagram or web_data["instagram_handle"],
        tiktok_handle=tiktok or web_data["tiktok_handle"],
        youtube_handle=youtube or web_data["youtube_handle"],
        facebook_url=facebook or web_data["facebook_url"],
        linkedin_url=linkedin or web_data["linkedin_url"],
        description=web_data["description"],
        logo_url=web_data["logo_url"],
        industry=web_data["industry"],
        brand_tone=web_data["brand_tone"],
        keywords=web_data["keywords"],
        content_categories=web_data["content_categories"],
        target_country=_infer_country(
            url, web_data["html_lang"], web_data["og_locale"]
        ),
        auto_detected=True,
    )

    # Enrich from all available social sources
    has_any_social = (
        profile.instagram_handle or profile.tiktok_handle
        or profile.facebook_url or profile.youtube_handle
    )
    if enrich_socials and has_any_social:
        profile = _enrich_from_socials(profile, fetch_posts=fetch_posts)

    return profile
