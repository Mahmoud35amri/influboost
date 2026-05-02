"""
Engine 1 — Unified Entry Point
CLI interface for collecting influencer profiles and brand data.
"""
import argparse
import os
import re
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from models import to_json, to_json_list

from .config import OUTPUT_DIR, log


_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slugify_brand(name: str) -> str:
    """Mirror backend.services._slugify so engine 1 saves under the same
    filename the backend looks up. Uses the FULL brand name, not just the
    first word, so e.g. 'Glovo: whatever you order, in minutes!' becomes
    'glovo_whatever_you_order_in_minutes' — same on both sides."""
    s = _SLUG_RE.sub("_", (name or "").strip().lower()).strip("_")
    return s or "brand"


# ─────────────────────────────────────────────
# INFLUENCER COLLECTION
# ─────────────────────────────────────────────

def collect_influencer(username: str, platform: str):
    """Collect a single influencer profile and save to JSON."""
    log.info(f"Collecting {platform} data for @{username}...")

    if platform.lower() == "instagram":
        from .instagram_collector import collect_instagram
        profile = collect_instagram(username)
    elif platform.lower() == "tiktok":
        from .tiktok_collector import collect_tiktok
        profile = collect_tiktok(username)
    else:
        log.error(f"Unsupported platform: {platform}")
        return None

    if profile:
        filepath = os.path.join(OUTPUT_DIR, f"{username}_{platform}.json")
        to_json(profile, filepath)
        log.info(f"Saved → {filepath}")
    else:
        log.error(f"Failed to collect data for @{username}")
    return profile


# ─────────────────────────────────────────────
# BRAND COLLECTION
# ─────────────────────────────────────────────

def collect_brand_profile(
    url: str, instagram: str = "", tiktok: str = "",
    facebook: str = "", youtube: str = "", linkedin: str = "",
):
    """Collect brand data from website + all social sources and save to JSON."""
    from .brand_collector import collect_brand

    log.info(f"Collecting brand data for {url}...")
    profile = collect_brand(
        url, instagram=instagram, tiktok=tiktok,
        facebook=facebook, youtube=youtube, linkedin=linkedin,
    )

    # Use the same slug logic as backend.services so the file the backend
    # looks up (brand_<slug>.json) actually exists.
    safe_name = _slugify_brand(profile.brand_name)
    filepath = os.path.join(OUTPUT_DIR, f"brand_{safe_name}.json")
    to_json(profile, filepath)
    log.info(f"Saved → {filepath}")
    return profile


# ─────────────────────────────────────────────
# BATCH COLLECTION
# ─────────────────────────────────────────────

def collect_batch(items: list[dict]):
    """
    Process a batch of collection tasks.
    Each item is a dict with:
      - type: "influencer" or "brand"
      - For influencer: username, platform
      - For brand: url, instagram (optional), tiktok (optional)

    Example:
        collect_batch([
            {"type": "influencer", "username": "hamdi", "platform": "instagram"},
            {"type": "brand", "url": "https://ooredoo.tn"},
        ])
    """
    results = []
    for i, item in enumerate(items, 1):
        item_type = item.get("type", "")
        log.info(f"Batch [{i}/{len(items)}] — {item_type}")

        try:
            if item_type == "influencer":
                result = collect_influencer(item["username"], item["platform"])
            elif item_type == "brand":
                result = collect_brand_profile(
                    item["url"],
                    item.get("instagram", ""),
                    item.get("tiktok", ""),
                )
            else:
                log.warning(f"Unknown type '{item_type}', skipping")
                result = None
            results.append(result)
        except Exception as e:
            log.error(f"Batch item {i} failed: {e}")
            results.append(None)

    successes = sum(1 for r in results if r is not None)
    log.info(f"Batch complete: {successes}/{len(items)} succeeded")
    return results


# ─────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Engine 1: Data Collection — Influencer & Brand Scraper"
    )
    subparsers = parser.add_subparsers(dest="mode", required=True)

    # Influencer mode
    inf_parser = subparsers.add_parser("influencer", help="Collect influencer profile")
    inf_parser.add_argument("--username", required=True, help="Social media username")
    inf_parser.add_argument(
        "--platform", required=True, choices=["instagram", "tiktok"],
        help="Platform to scrape"
    )

    # Brand mode
    brand_parser = subparsers.add_parser("brand", help="Auto-detect brand profile")
    brand_parser.add_argument("--url", required=True, help="Brand website URL")
    brand_parser.add_argument("--instagram", default="", help="Instagram handle")
    brand_parser.add_argument("--tiktok", default="", help="TikTok handle")
    brand_parser.add_argument("--facebook", default="", help="Facebook page URL")
    brand_parser.add_argument("--youtube", default="", help="YouTube channel URL")
    brand_parser.add_argument("--linkedin", default="", help="LinkedIn company URL")

    args = parser.parse_args()

    if args.mode == "influencer":
        collect_influencer(args.username, args.platform)
    elif args.mode == "brand":
        collect_brand_profile(
            args.url, args.instagram, args.tiktok,
            args.facebook, args.youtube, args.linkedin,
        )
