"""V4 format-aware creative briefs for Reels, photo posts, and Stories.

This layer turns format-specific performance profiles into structured briefs.
It does not render assets, call Meta, schedule, or publish anything.
"""
from __future__ import annotations

from datetime import datetime, timezone

import performance_intelligence as pi


CREATIVE_OPTIONS = {
    "reel": [
        {
            "topic": "self_control",
            "creative_angle": "private_decisions",
            "hook_family": "mirror",
            "hook": "Your private decisions are setting your public standard.",
            "visual": "cinematic close-up; quiet workspace; deliberate movement",
            "visual_search_query": "cinematic man focused at desk, moody natural light",
            "payoff": "Self-trust grows when your actions match your words.",
            "cta": "Keep one promise to yourself today.",
        },
        {
            "topic": "consistency",
            "creative_angle": "small_repetitions",
            "hook_family": "consequence",
            "hook": "The small habit you keep excusing is becoming your routine.",
            "visual": "repeated daily action; changing light; restrained camera movement",
            "visual_search_query": "man training alone at dawn, cinematic realistic photography",
            "payoff": "A standard is built by the action you repeat.",
            "cta": "Repeat the right action before the day ends.",
        },
        {
            "topic": "attention",
            "creative_angle": "protecting_focus",
            "hook_family": "contrast",
            "hook": "Your attention cannot build two different lives at once.",
            "visual": "phone placed aside; focused hands; uncluttered frame",
            "visual_search_query": "close up hands putting phone away on wooden desk, cinematic photo",
            "payoff": "What receives your attention receives your effort.",
            "cta": "Protect one uninterrupted block of time.",
        },
    ],
    "photo": [
        {
            "topic": "ownership",
            "creative_angle": "honest_self_review",
            "hook_family": "direct_statement",
            "hook": "STOP EXPLAINING. START OWNING.",
            "visual": "single black-and-red brutalist portrait graphic; strong negative space",
            "visual_search_query": "Black man standing alone in dramatic urban architecture, cinematic low-key portrait",
            "payoff": "Progress starts when responsibility replaces explanation.",
            "cta": "Name one thing you will take responsibility for today.",
        },
        {
            "topic": "patience",
            "creative_angle": "long_term_construction",
            "hook_family": "reframe",
            "hook": "BUILD WHAT TIME CANNOT TAKE.",
            "visual": "minimal cinematic silhouette; architectural lines; restrained typography",
            "visual_search_query": "Black man against monumental concrete architecture, dark cinematic photo",
            "payoff": "Slow progress is still progress when the work is consistent.",
            "cta": "Stay with the work that matters.",
        },
        {
            "topic": "boundaries",
            "creative_angle": "self_respect",
            "hook_family": "standard",
            "hook": "NOT EVERY DEMAND DESERVES ACCESS.",
            "visual": "solitary figure at a threshold; high contrast; uncluttered composition",
            "visual_search_query": "Black man standing in doorway with dramatic low-key light, realistic photography",
            "payoff": "A clear boundary protects the priorities you chose.",
            "cta": "Protect one boundary without overexplaining.",
        },
    ],
    "story": [
        {
            "topic": "accountability",
            "creative_angle": "daily_check",
            "hook_family": "question",
            "hook": "DAILY CHECK: DID YOU DO WHAT YOU SAID?",
            "visual": "journal and checklist; close framing; one clear focal point",
            "visual_search_query": "Black man journaling at desk, dark cinematic portrait, low-key light",
            "payoff": "Your answer is evidence. Use it to choose the next action.",
            "cta": "Choose one promise and complete it today.",
        },
        {
            "topic": "emotional_control",
            "creative_angle": "pause_before_reaction",
            "hook_family": "challenge",
            "hook": "READ THIS TWICE: YOU DO NOT HAVE TO REACT.",
            "visual": "quiet mirror scene; restrained lighting; calm negative space",
            "visual_search_query": "Black man looking into mirror, contemplative dark cinematic portrait",
            "payoff": "A pause gives your standards time to lead.",
            "cta": "Pause before your next difficult reply.",
        },
        {
            "topic": "habits",
            "creative_angle": "small_commitment",
            "hook_family": "commitment",
            "hook": "ONE SMALL STANDARD. NO NEGOTIATION.",
            "visual": "dark cinematic concrete interior; neutral black clothing; controlled low-key lighting; no fashion patterns, bright walls, towels, or sports-promotion framing",
            "visual_search_query": "Black man in dark cinematic workspace completing a deliberate task, low-key lighting, deep shadows, black and charcoal palette",
            "story_visual_queries": [
                "African man seated in dark concrete room, black clothing, dark cinematic portrait",
                "African male hooded portrait, dark low-key cinematic lighting",
                "African male training alone in dark cinematic gym, focused workout, low-key lighting",
            ],
            "avoid_visual_tags": [
                "notebook", "paper", "pen", "writing", "journal", "pray", "prayer", "worship",
                "joker", "clown", "halloween", "horror", "devil", "demon", "vampire", "gothic", "scary",
            ],
            "story_avoid_visual_tags": {
                "hook": [
                    "teal", "turquoise", "yellow", "pattern", "fabric", "fashion", "runway",
                    "style", "culture", "bold", "colorful", "colourful",
                ],
                "action": [
                    "boxing", "boxer", "kickboxer", "kickboxing", "fight", "fighter",
                    "ufc", "mma", "towel", "towels", "gloves",
                ],
            },
            "payoff": "A small completed action is stronger than a large unkept promise.",
            "cta": "Commit to one action before tonight.",
        },
    ],
}


def _choose_option(format_name, profile):
    options = CREATIVE_OPTIONS[format_name]
    ranked = []
    for option in options:
        tags = {key: option[key] for key in pi.GENERATION_DIMENSIONS if key in option}
        ranked.append((pi.candidate_adjustment(tags, profile), option))
    # The Story exploration default is the current dark-cinematic action concept.
    # Keep the first authored option as the default for other formats.
    if profile.get("mode") != "evidence_based":
        return options[-1] if format_name == "story" else options[0]
    ranked.sort(key=lambda item: (-item[0], item[1]["topic"]))
    return ranked[0][1]


def build_creative_briefs(store, *, min_sample=pi.DEFAULT_MIN_SAMPLE, selected_options=None):
    """Return one independently scored creative brief per format.

    Each format uses its own profile and outcome metric. Reel, photo, and Story
    observations are never pooled or used to rank another format.
    """
    briefs = {}
    for format_name in ("reel", "photo", "story"):
        profile = pi.build_generation_profile(
            store, format_name=format_name, min_sample=min_sample
        )
        selected = (selected_options or {}).get(format_name)
        if selected is not None and not isinstance(selected, dict):
            raise ValueError(f"Selected creative option for {format_name} must be a dictionary")
        option = dict(selected) if selected is not None else _choose_option(format_name, profile)
        if format_name == "reel":
            structure = {
                "hook": option["hook"],
                "progression": [
                    "Mirror the viewer's current behaviour.",
                    "Name the tension between intention and action.",
                    "Expose the quiet cost of repeating the pattern.",
                    "Show the consequence if nothing changes.",
                    "Introduce a practical point of control.",
                    "Demonstrate the smallest credible action.",
                    "Land the standard and invite commitment.",
                ],
                "payoff": option["payoff"],
                "cta": option["cta"],
            }
        elif format_name == "photo":
            structure = {
                "image_text": option["hook"],
                "caption": (
                    f"{option['payoff']} "
                    "Do not measure the day only by what went wrong. "
                    "Measure it by the responsibility you accepted and the action you completed."
                ),
                "payoff": option["payoff"],
                "cta": option["cta"],
            }
        else:
            story_queries = option.get("story_visual_queries", [
                "Black man journaling at desk, dark cinematic portrait, low-key light",
                "Black man looking into mirror, contemplative dark cinematic portrait",
                "Black man writing in journal at desk, close-up dark cinematic photography",
            ])
            avoid_visual_tags = option.get("avoid_visual_tags", [])
            role_avoid_tags = option.get("story_avoid_visual_tags", {})
            def _frame_avoid_tags(role):
                return list(dict.fromkeys([
                    *avoid_visual_tags, *role_avoid_tags.get(role, [])
                ]))
            structure = {
                "frames": [
                    {"role": "hook", "text": option["hook"],
                     "visual_direction": option["visual"],
                     "visual_search_query": story_queries[0],
                     "avoid_visual_tags": _frame_avoid_tags("hook"),
                     "require_visual_tags_any": ["african", "africa", "black"]},
                    {"role": "reflection", "text": option["payoff"],
                     "visual_direction": option["visual"],
                     "visual_search_query": story_queries[1],
                     "avoid_visual_tags": _frame_avoid_tags("reflection"),
                     "require_visual_tags_any": ["african", "africa", "black"]},
                    {"role": "action", "text": option["cta"],
                     "visual_direction": option["visual"],
                     "visual_search_query": story_queries[2],
                     "avoid_visual_tags": _frame_avoid_tags("action"),
                     # Stock-image metadata often omits race tags; the query
                     # targets the intended identity and the source must still
                     # prove a male subject before human visual review.
                     "require_visual_tags_any": ["african", "africa", "black", "male", "man", "men"]},
                ],
                "interaction": "Use a poll or question sticker only when it directly matches the story prompt.",
                "payoff": option["payoff"],
                "cta": option["cta"],
            }

        briefs[format_name] = {
            "format": format_name,
            "mode": profile["mode"],
            "performance_profile": profile,
            "topic": option["topic"],
            "emotional_angle": option["creative_angle"],
            "hook_family": option["hook_family"],
            "visual_direction": option["visual"],
            "visual_search_query": option.get("visual_search_query", ""),
            "structure": structure,
            "rendered": False,
            "published": False,
        }

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "schema_version": 1,
        "publishing_enabled": False,
        "briefs": briefs,
        "guardrails": [
            "Use only format-specific performance evidence.",
            "Insufficient evidence means exploration, not a declared winner.",
            "Originality, quality, and visual-safe-area checks remain mandatory.",
            "Brief generation does not render or publish content.",
        ],
    }
