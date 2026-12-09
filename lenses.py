"""Optic's four Context Lenses, regional cultural calibration, and Stage-2 export guides.

Content and evaluation rubrics are aligned with ``src/content/lenses.ts`` and
``docs/prd-phase-1.md`` in the Optic platform.
"""

from __future__ import annotations

from typing import Any, Dict, List

LENSES: Dict[str, Dict[str, Any]] = {
    "career": {
        "id": "career",
        "display_name": "Career",
        "reviewer": "a recruiter or AI hiring system",
        "tagline": "Check your dates, focus, and proof of work before a recruiter does.",
        "notices": [
            "Dates and titles that disagree between resume, LinkedIn, and public bios",
            "A blurry focus when pinned work and bios point different ways",
            "Posts about past employers or teams that travel badly out of context",
            "Too little public proof of execution (47% of employers penalize invisible profiles)",
        ],
        "recommended_sources": [
            "Resume or CV (compared against LinkedIn)",
            "LinkedIn profile text or exported archive",
            "Public handles (GitHub, X, portfolio, Reddit)",
            "Platform exports (LinkedIn, X, Reddit, Instagram)",
        ],
        "rubric": (
            "Evaluate from the perspective of a hiring manager, technical recruiter, or automated "
            "ATS/social screening pipeline. Flag factual timeline/title contradictions, confidential "
            "employer leaks, disparagement of past employers, AND positive visibility gaps (unclear "
            "positioning, buried proof of execution). Never advise wiping all public history."
        ),
        "boundary": "Not hiring advice — Optic shows what a reviewer may infer, not what an employer will decide.",
        "example_signals": [
            "A focused distributed-systems engineer with a clear track record.",
            "A senior product designer who ships high-craft B2B workflows.",
            "An early-career ML engineer with concrete deployed projects.",
        ],
    },
    "founder": {
        "id": "founder",
        "display_name": "Founder",
        "reviewer": "an investor or enterprise buyer doing diligence",
        "tagline": "Find where your story drifts before diligence does.",
        "notices": [
            "One-line pitch drift across X, LinkedIn, GitHub, and product pages",
            "Thin proof of execution compared to commentary or hype",
            "Bio, exit, title, and credential inconsistencies across profiles",
            "Old heated threads or unclosed pivots that distract from the current company",
        ],
        "recommended_sources": [
            "Investor bio or pitch deck summary",
            "LinkedIn profile text or export",
            "Public handles (X, GitHub, personal site, Substack)",
            "Platform exports (X, LinkedIn, Reddit, Instagram)",
        ],
        "rubric": (
            "Evaluate from the perspective of a seed/Series A investor or enterprise buyer running "
            "diligence. Focus on narrative coherence vs. drift, concrete customer/shipping proof vs. "
            "commentary, credential/timeline accuracy, and old contentious threads that create friction."
        ),
        "boundary": "No outcome predictions — Optic shows how your footprint may read, not whether anyone will invest.",
        "example_signals": [
            "A disciplined B2B software founder building in one clear market.",
            "A technical founder with strong execution proof and customer traction.",
            "A domain-expert advisor trusted by enterprise security teams.",
        ],
    },
    "visa": {
        "id": "visa",
        "display_name": "Visa",
        "reviewer": "a consular or mobility screener reviewing public traces",
        "tagline": "Organize five years of handles and check they match your application.",
        "notices": [
            "Five-year handle inventory completeness, including dormant accounts",
            "Dates, employers, schools, and titles compared with application history",
            "Posts mentioning work, study, or travel timelines that disagree with records",
            "Jokes, college banter, or regional slang that could lose context to an outsider",
        ],
        "recommended_sources": [
            "Five-year handle checklist (DS-160 listed + Other platforms)",
            "Application employment/education history compared with LinkedIn",
            "Public profiles viewed logged out",
            "Platform exports (LinkedIn, X, Reddit, Instagram)",
        ],
        "rubric": (
            "Evaluate strictly for factual consistency, five-year handle completeness, and contextual "
            "clarity. Mark benign cultural humor/slang clearly as 'Keep / Safe'. NEVER predict visa "
            "approval odds, NEVER advise omitting handles or facts on DS-160 or any application, "
            "NEVER recommend overnight mass-deletion, and ALWAYS assign 'Escalate to Licensed Professional' "
            "to any severe legal or immigration ambiguity."
        ),
        "boundary": (
            "Informational only, not legal or immigration advice. Optic never predicts approval odds "
            "or advises on disclosure; consult a licensed immigration attorney for serious questions."
        ),
        "example_signals": [
            "An F-1 graduate applicant whose public profiles match my application.",
            "An H-1B software engineer with consistent employment dates across platforms.",
            "A business visitor (B1/B2) with an organized five-year handle inventory.",
        ],
    },
    "shadow": {
        "id": "shadow",
        "display_name": "Privacy (Digital Shadow)",
        "reviewer": "a stranger, data broker, or algorithm searching your name",
        "tagline": "Find forgotten accounts and personal details a stranger could piece together.",
        "notices": [
            "Exposed personal emails, phone numbers, or addresses on old profiles",
            "Reused usernames linking anonymous forums to your real identity",
            "Location clues, recurring neighborhoods, or workplace check-ins",
            "Forgotten dormant accounts that remain publicly indexed",
        ],
        "recommended_sources": [
            "Handles you remember (active and dormant)",
            "Your name or email checked logged out for forgotten profiles",
            "Platform exports (LinkedIn, X, Reddit, Instagram)",
        ],
        "rubric": (
            "Evaluate from the perspective of an outsider or social-engineering threat model trying "
            "to correlate accounts or extract personal identifiers. Highlight PII exposure, cross-site "
            "username linkage, recurring location metadata, and forgotten public surfaces."
        ),
        "boundary": "First-party self-audit only — using Optic to look up someone else violates Optic's principles and terms.",
        "example_signals": [
            "A private individual with minimal exposed personal details online.",
            "A professional whose work identity is cleanly separated from personal accounts.",
            "Someone stepping into a public role after cleaning up old forum residue.",
        ],
    },
}

REGION_CALIBRATION: Dict[str, str] = {
    "india": (
        "Calibrate carefully for Indian English and Hinglish idioms, IPL/cricket banter, "
        "Bollywood/cinema references, college hostel/campus humor, and benign domestic "
        "commentary. Do NOT misflag benign cultural slang or banter as policy risk — mark "
        "such items 'Keep / Safe' with a clear culturalCalibrationNote."
    ),
    "us": (
        "Calibrate for U.S. internet sarcasm, sports/pop-culture idioms, and self-deprecating "
        "tech/startup humor. Distinguish genuine reputational or factual risk from harmless "
        "idiomatic banter and mark benign items 'Keep / Safe' with a culturalCalibrationNote."
    ),
    "global": (
        "Calibrate for cross-border English, regional slang, and internet sarcasm across "
        "international audiences (India, U.S., UK, EU). Clearly distinguish benign cultural "
        "expression ('Keep / Safe') from genuine factual or reputational exposure."
    ),
}

# Standard DS-160 5-year social media platform checklist (Visa lens)
DS160_PLATFORMS: List[str] = [
    "LinkedIn",
    "X (Twitter)",
    "Instagram",
    "Facebook",
    "Reddit",
    "YouTube",
    "TikTok",
    "Pinterest",
    "Tumblr",
    "Flickr",
    "Ask.fm",
    "Douban",
    "QQ",
    "QZone",
    "Sina Weibo",
    "Tencent Weibo",
    "Twoo",
    "Vine (archived)",
    "VKontakte (VK)",
    "Youku",
]

OTHER_PLATFORMS: List[str] = [
    "GitHub",
    "Threads",
    "Discord",
    "Quora",
    "Substack",
    "Medium",
    "Hacker News",
    "Bluesky",
    "ShareChat",
    "Moj",
]

# Stage-2 Guided Asynchronous Export Orchestrator cards
EXPORT_GUIDES: Dict[str, Dict[str, Any]] = {
    "instagram": {
        "platform": "Instagram",
        "estimated_wait": "15 mins – 4 days (Meta download links expire after 4 days)",
        "recommended_format": "JSON + Low Media Quality",
        "deep_link": "https://accountscenter.instagram.com/info_and_permissions/dyi/",
        "steps": [
            "Open Meta Accounts Center -> Your information and permissions -> Download your information.",
            "Choose 'Some of your information' (Posts, Comments, Profile info — skip Messages/DMs to keep the file small).",
            "Select Format: JSON and Media Quality: Low, then submit and download before the 4-day link expiry.",
        ],
        "privacy_note": "Optic's local scrubber automatically discards any DMs and video files before analysis.",
    },
    "x": {
        "platform": "X (Twitter)",
        "estimated_wait": "24 – 48 hours",
        "recommended_format": "Standard ZIP archive (contains data/tweets.js & profile.js)",
        "deep_link": "https://x.com/settings/download_your_data",
        "steps": [
            "Go to Settings and privacy -> Your account -> Download an archive of your data.",
            "Verify your password and 2FA code, then click 'Request archive'.",
            "Download the ZIP when X emails you and pass its local path to optic_scrub_archive.",
        ],
        "privacy_note": "Optic parses data/tweets.js, data/like.js, and data/profile.js locally and skips direct-messages*.js.",
    },
    "linkedin": {
        "platform": "LinkedIn",
        "estimated_wait": "10 mins – 24 hours",
        "recommended_format": "Larger data archive (CSV files) or Save-to-PDF profile",
        "deep_link": "https://www.linkedin.com/mypreferences/d/download-my-data",
        "steps": [
            "Go to Settings & Privacy -> Data privacy -> Get a copy of your data.",
            "Select 'Download larger data archive' (or pick Positions, Education, Profile, Shares, Comments).",
            "Download the ZIP once emailed, or export your profile PDF for quick Stage-1 consistency checks.",
        ],
        "privacy_note": "Optic ignores messages.csv locally and only inspects public profile/positions/posts.",
    },
    "reddit": {
        "platform": "Reddit",
        "estimated_wait": "1 – 14 days",
        "recommended_format": "GDPR / General Data Request ZIP (CSV files)",
        "deep_link": "https://www.reddit.com/settings/data-request",
        "steps": [
            "Open Reddit's Data Request form while logged into each active or dormant handle.",
            "Select 'Other / General' and 'Full lifetime of the account'.",
            "Download the ZIP from the private message link Reddit sends you.",
        ],
        "privacy_note": "Optic reads comments.csv and posts.csv locally and discards messages.csv / chat_history.csv.",
    },
    "facebook": {
        "platform": "Facebook",
        "estimated_wait": "15 mins – 4 days (links expire after 4 days)",
        "recommended_format": "JSON + Low Media Quality",
        "deep_link": "https://accountscenter.facebook.com/info_and_permissions/dyi/",
        "steps": [
            "Open Meta Accounts Center -> Your information and permissions -> Download your information.",
            "Select Posts, Comments, and Profile Information (skip Messages).",
            "Choose Format: JSON and Media Quality: Low.",
        ],
        "privacy_note": "Optic discards private messages and raw media locally.",
    },
}
