"""
Engine 1 — Data Collection
Scrapes influencer profiles (Instagram, TikTok) and brand websites
for the zero-effort onboarding auto-detection feature.
"""

# Lazy imports to avoid crashing when ensembledata is not installed.
# brand_collector works without ensembledata (only needs playwright).

def collect_brand(url, instagram="", tiktok=""):
    from .brand_collector import collect_brand as _collect_brand
    return _collect_brand(url, instagram, tiktok)

def collect_instagram(username):
    from .instagram_collector import collect_instagram as _collect_instagram
    return _collect_instagram(username)

def collect_tiktok(username):
    from .tiktok_collector import collect_tiktok as _collect_tiktok
    return _collect_tiktok(username)

def collect_influencer(username, platform):
    from .collector import collect_influencer as _collect_influencer
    return _collect_influencer(username, platform)

def collect_brand_profile(url, instagram="", tiktok="", facebook="", youtube="", linkedin=""):
    from .collector import collect_brand_profile as _collect_brand_profile
    return _collect_brand_profile(
        url, instagram=instagram, tiktok=tiktok,
        facebook=facebook, youtube=youtube, linkedin=linkedin,
    )

def collect_batch(items):
    from .collector import collect_batch as _collect_batch
    return _collect_batch(items)
