# ================================================================
# INNER DISCIPLINE V32.0 â€” ORIGINALITY + SCENE MATCHING UPGRADE
# Preserve the proven visual/rendering engine; reduce idea-level repetition.
# ================================================================
import os
import glob
import random
import asyncio
import json
import shutil
import math
import time
import uuid
import subprocess
import copy
from datetime import datetime
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from moviepy.editor import VideoFileClip, AudioFileClip, CompositeAudioClip, VideoClip
from moviepy.audio.fx import all as afx
from moviepy.video.fx import all as vfx

import edge_tts

from originality import (
    assert_novel, retention_hook_score, select_novel_candidate,
    concept as originality_concept, similarity as originality_similarity,
)
from v4_experiment_execution import build_hook_family_variant
from v4_v33_experiment_integration import (
    actual_v33_combination,
    candidate_hooks_for_family,
    find_matching_planned_experiment,
    record_generated_experiment,
)
from v4_runtime_seed_planner import plan_runtime_seed
from external_footage import acquire_external_footage
from cover_quality import select_cover
from cover_intro import embed_cover_intro
from background_validation import filter_decodable_videos
from cinematic_engine import inspect_frames, apply_cinematic_grade as cinematic_grade
from retention_engine import (
    build_performance_profile,
    hook_family,
    is_swipe_risk_hook,
    opening_score,
    OPENING_SCORE_MIN,
    retention_candidate_score,
)

import performance_intelligence as performance_intelligence_v4
import v4_creative_intelligence
from v4_creative_provenance import build_actual_creative_provenance
from v4_experiment_artifact_reconciliation import reconcile_creative_brief
from v4_integration_policy import v4_generation_enabled


# ================================================================
# INNER DISCIPLINE Ã¢â‚¬â€ SMART COMPLETION ENGINE v31.2
#
# Clean rebuild. No patch stacking.
#
# Includes:
# - cinematic dark grading
# - lower-center text
# - emerging-from-darkness text animation
# - sequential series_state.json
# - rotation_state.json for lines/covers/backgrounds
# - ebook screenshot bait overlays
# - member/manual/accountability reels
# - background round-robin
# - audio ducking / silence control
# - cover export
# ================================================================


# ================================================================
# PATHS
# ================================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

OUTPUT_DIR = os.path.join(BASE_DIR, "outputs")
TEMP_DIR = os.path.join(BASE_DIR, "temp_segments")
BG_ROOT = os.path.join(BASE_DIR, "backgrounds")
EBOOK_ROOT = os.path.join(BASE_DIR, "ebook_screenshots")

FONT_PATH = os.path.join(BASE_DIR, "Anton-Regular.ttf")
LOGO_PATH = os.path.join(BASE_DIR, "logo.png")
MUSIC_PATH = os.path.join(BASE_DIR, "music.mp3")

USED_LINES_FILE = os.path.join(BASE_DIR, "used_lines_v3.json")
STATE_FILE = os.path.join(BASE_DIR, "engine_state_v3.json")
SERIES_STATE_FILE = os.path.join(BASE_DIR, "series_state.json")
ROTATION_STATE_FILE = os.path.join(BASE_DIR, "rotation_state.json")
HOOK_STATE_FILE = os.path.join(BASE_DIR, "hook_state.json")
PERFORMANCE_HISTORY_FILE = os.path.join(BASE_DIR, "performance_history_v33.json")
EXTERNAL_FOOTAGE_CACHE_FILE = os.path.join(BASE_DIR, "external_footage_cache.json")
EXTERNAL_FOOTAGE_HISTORY_FILE = os.path.join(BASE_DIR, "external_footage_history.json")

os.makedirs(OUTPUT_DIR, exist_ok=True)
os.makedirs(TEMP_DIR, exist_ok=True)


# ================================================================
# RANDOM
# ================================================================

RUN_ID = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"
random.seed(f"{RUN_ID}_{time.time_ns()}")


# ================================================================
# SETTINGS
# ================================================================

W, H = 1080, 1920
FPS = 30
RETENTION_REEL_MODE = True
RETENTION_MIN_SECONDS = 12.0
RETENTION_MAX_SECONDS = 15.0
RETENTION_LINE_COUNT_MIN = 3
RETENTION_LINE_COUNT_MAX = 5

IDENTITY_ENGINE_MODE = True
IDENTITY_DOMINANCE_ENGINE_MODE = True
COMPLETION_ENGINE_MODE = True
MIRROR_ENGINE_MODE = True
FULLSCREEN_RETENTION_MODE = True
COMPLETION_ENGINE_V31_MODE = True
V31_WEIGHTING = "50_mirror_30_two_stage_20_consequence"
V31_PRIMARY_GOAL = "completion_rate"
V31_TARGET_LENGTH = "12_to_15_seconds"
V31_VISUAL_RULE = "fullscreen_no_borders_no_panels"

NO_BORDERED_VIDEO = True
NO_BLACK_PANELS = True
TARGET_REEL_SECONDS_MIN = 12.0
TARGET_REEL_SECONDS_MAX = 15.0
TEXT_SCREEN_COVERAGE_TARGET = 0.40
ONE_LINE_AT_A_TIME = True

V30_STRUCTURE = "hook_curiosity_resolution"
V30_PRIMARY_GOAL = "make_viewer_feel_personally_addressed"

V30_WEIGHTING = "70_mirror_15_identity_10_consequence_5_standards"
V30_GOAL = "increase_completion_with_self_confrontation"

OPEN_LOOP_SCRIPTING = True
WATCH_TIME_TARGET_SECONDS = 10.0
V28_IDENTITY_WEIGHT_TARGET = 0.70
PUBLIC_REELS_ONLY = True
DISABLE_DAY_SEQUENCE_PUBLIC = True
IDENTITY_ENGINE_VERSION = "v30"


META_MONETIZATION_MIN_SECONDS = 10.0
META_RETENTION_TARGET_SECONDS = 12.0
MAX_HASHTAGS_V26 = 7
WATERMARK_SCALE_V26 = 0.72
WATERMARK_OPACITY_V26 = 0.58


BANNED_COVERS_V24 = [
    "THIS CHANGES",
    "WATCH THIS",
    "HIDDEN COST",
    "READ THIS",
]


CAPTION_BANK_V26 = {
    "identity": [
        "Your routine tells the truth before your results do.",
        "Discipline is built privately before it shows publicly.",
        "Standards are not what you say. They are what you repeat.",
        "Your habits are building a version of you. Choose carefully.",
    ],
    "consequence": [
        "Weak habits feel small until they compound.",
        "Comfort is never free. The cost just arrives later.",
        "Excuses feel harmless until they become identity.",
        "The bill for avoided discipline always arrives.",
    ],
    "regret": [
        "Time moves whether you build yourself or not.",
        "Potential means nothing without proof.",
        "Regret starts quietly. Usually as a repeated routine.",
        "Later becomes expensive when habits do not change.",
    ],
    "structure": [
        "Structure beats motivation when feelings change.",
        "Rules protect you from your weakest mood.",
        "Decide once. Repeat daily.",
        "Discipline becomes easier when negotiation ends.",
    ],
    "community": [
        "Quiet discipline. Clear standards. No negotiation.",
        "Private standards. Public results.",
        "Control yourself quietly. Let the results speak.",
        "Do what you said when the mood changes.",
    ],
}

HASHTAG_PACKS_V26 = [
    "#discipline #selfdiscipline #consistency #innerdiscipline #mentalstrength",
    "#discipline #habits #standards #selfcontrol #growth",
    "#discipline #routine #focus #mindset #selfrespect",
    "#innerdiscipline #consistency #selfmastery #habits #growthmindset",
    "#discipline #accountability #mentalcontrol #standards #focus",
    "#selfcontrol #discipline #mensmindset #consistency #growth",
]


CAPTION_BANK_V25 = {
    "reflection": [
        "Most people lose discipline long before they lose results.\n\nResults simply reveal what habits already decided.",
        "The routine always speaks first.\n\nThe result only arrives later.",
        "Discipline does not disappear loudly.\n\nIt fades through small decisions repeated too often.",
        "You do not need a new life first.\n\nYou need a new standard repeated long enough.",
    ],
    "identity": [
        "Discipline is not something you do once.\n\nEventually, it becomes who you are.",
        "Your identity is being trained daily.\n\nBy what you repeat when nobody is watching.",
        "A man becomes what he keeps allowing.\n\nStandards are not private forever.",
        "Your habits are voting for a version of you.\n\nMake sure you respect who they are building.",
    ],
    "accountability": [
        "Be honest.\n\nWhat excuse have you repeated so many times it now feels true?",
        "Look at the pattern.\n\nNot the intention. The pattern.",
        "The question is not what you want.\n\nThe question is what you keep proving.",
        "Accountability begins when the excuse stops sounding reasonable.",
    ],
    "consequence": [
        "The cost of weak habits is rarely immediate.\n\nThat is why most people keep paying it.",
        "Small compromises do not look dangerous at first.\n\nThat is what makes them dangerous.",
        "Weak routines charge interest.\n\nEventually, the bill becomes visible.",
        "Comfort feels cheap in the moment.\n\nThe long-term price is always higher.",
    ],
    "regret": [
        "Years pass whether you build yourself or not.\n\nTime is moving either way.",
        "Regret rarely starts as a disaster.\n\nIt starts as a routine you refused to fix.",
        "One day, potential stops sounding impressive.\n\nOnly proof remains.",
        "You are not too late.\n\nBut you are too old to keep pretending time is free.",
    ],
    "structure": [
        "Motivation is unstable.\n\nStructure is what keeps moving when feelings change.",
        "Rules protect you from your weakest mood.",
        "Discipline becomes easier when decisions stop reopening every day.",
        "A serious life requires serious systems.\n\nNot better moods.",
    ],
    "community": [
        "Quiet work.\n\nClear standards.\n\nNo negotiation.",
        "Private discipline first.\n\nPublic results later.",
        "The standard is simple.\n\nDo what you said when the mood changes.",
        "Control yourself quietly.\n\nLet the results speak later.",
    ],
    "soft_promo": [
        "Accountability changes behavior.\n\nStructure beats motivation.",
        "Some people do not need more advice.\n\nThey need a standard they cannot hide from.",
        "A serious room changes how you move.\n\nExcuses get exposed faster.",
        "Private promises break easily.\n\nVisible standards hit different.",
    ],
}

HASHTAG_PACKS_V25 = [
    "#discipline #selfdiscipline #consistency #mindset #growth",
    "#discipline #habits #accountability #selfcontrol #standards",
    "#mentalstrength #discipline #focus #routine #success",
    "#innerdiscipline #consistency #dailyhabits #selfmastery #growthmindset",
    "#disciplinechallenge #discipline #accountability #mentalcontrol #habits",
    "#selfcontrol #discipline #mensmindset #standards #growth",
    "#disciplineovermotivation #habits #mindsetshift #consistency #focus",
    "#mentalcontrol #discipline #routine #selfrespect #innerdiscipline",
]


REEL_SECONDS = 15.0

VOICE = "en-US-GuyNeural"
VOLUME = "+0%"

ORANGE = (255, 126, 0)
WHITE = (255, 255, 255)
RED = (255, 42, 42)
BLACK = (0, 0, 0)

TEXT_MAX_WIDTH = 900
TEXT_CENTER_Y = 0.585
TEXT_HOOK_Y = 0.535

LOGO_OPACITY = 0.38
LOGO_SIZE = 48
LOGO_BOTTOM_MARGIN = 100

COVER_LOGO_SIZE = 48
COVER_DARKEN = 0.36
COVER_BLUR_RADIUS = 18

ZOOM_STRENGTH = 0.088
SHAKE_STRENGTH = 2

CINEMATIC_CONTRAST = 1.18
CINEMATIC_BRIGHTNESS = -12
CINEMATIC_SATURATION = 0.90
CINEMATIC_HIGHLIGHT_CAP = 238
CINEMATIC_SHADOW_LIFT = -10

TEXT_BAND_STRENGTH = 0.66
TEXT_BAND_TOP = 0.40
TEXT_BAND_BOTTOM = 0.73

MUSIC_BASE_VOLUME = 0.14
MUSIC_DUCK_VOLUME = 0.055

EBOOK_BAIT_PROBABILITY = 0.14
MEMBER_REEL_PROBABILITY = 0.16
SERIES_REEL_PROBABILITY = 0.18

SERIES_PRIORITY_MODE = True
GLOBAL_BACKGROUND_ROTATION = True
BACKGROUND_RUN_NUMBER_ROTATION = True
SCENE_MATCHING_ENABLED = True

SCENE_KEYWORDS = {
    "broken": [
        "avoid", "alone", "thoughts", "truth", "excuse", "excuses", "prison",
        "disgusts", "journal", "mirror", "conversation", "weak", "weakness",
        "lost", "drift", "wasted", "regret", "disappear", "years", "excuses", "failure", "cost", "damage",
    ],
    "morning": [
        "wake", "alarm", "snooze", "morning", "first hour", "early",
        "before the day", "start the day", "tomorrow", "night",
    ],
    "dangerous": [
        "train", "training", "pressure", "hard", "body", "stairs",
        "conditioning", "complaining", "standard", "standards", "respect",
        "control", "craving", "move", "brutal", "standard", "private proof", "self control",
    ],
    "rebuild": [
        "bed", "room", "space", "clean", "fix", "reset", "prepare",
        "deep work", "work", "undistracted", "build", "structure",
        "goal", "environment", "future", "phone", "inputs", "attention", "system", "routine",
    ],
    "challenge": [
        "day", "challenge", "done", "accountability", "report back",
        "30", "thirty", "finish", "complete", "task",
    ],
}
RECENT_BACKGROUND_BLOCK = 8
RECENT_LINE_BLOCK = 70

SERIES_START_DAY = 2
SERIES_FAIL_IF_STATE_PUSH_BLOCKED = False
DAY7_REEL_PROBABILITY = 0.18

SILENCE_GAP_MIN = 0.15
SILENCE_GAP_MAX = 0.45

FIRST_FRAME_CONTRAST_BOOST = 1.25
FIRST_FRAME_BRIGHTNESS_MULT = 0.90
FIRST_FRAME_ORANGE_BOOST = 1.10

MIN_RETENTION_SCORE = 7

SAVE_SIGNAL_PROBABILITY = 0.42
SHARE_SIGNAL_PROBABILITY = 0.35

CORE_TOPICS = [
    "discipline", "drifting", "pressure", "weak habits", "self-respect",
    "consistency", "mental control", "routine collapse", "structure",
    "comfort addiction", "standards", "inputs", "identity", "control",
    "silent decay", "wasted years", "regret", "private habits",
    "attention", "environment", "routine", "consequence",
]

BANNED_PHRASES = [
    "never give up",
    "keep pushing",
    "stay motivated",
    "you got this",
    "believe in yourself",
    "greatness",
    "success mindset",
    "dream big",
    "hustle harder",
]

RETENTION_ENDING_LINES = [
    "The routine always tells the truth.",
    "Weak habits always collect consequences.",
    "Your standards decide your future.",
    "Pressure exposes every weak routine.",
    "Comfort slowly destroys structure.",
    "Discipline is built in silence.",
    "Your future reflects your standards.",
    "Control returns when negotiation ends.",
    "Structure decides who stays consistent.",
    "Private standards create public results.",
    "Nothing changes until the routine changes.",
    "A weak standard always becomes visible.",
    "Discipline dies quietly first.",
    "Time exposes every repeated compromise.",
    "Your private habits are not private forever.",
]

DEFAULT_SERIES_DAY = 2
AUTO_COMMIT_STATE = os.getenv("INNER_DISCIPLINE_AUTO_COMMIT_STATE", "true").strip().lower() in {"1", "true", "yes", "on"}

# v21:
# If this cannot save state back to GitHub, the next run has no memory.
# So the script fails loudly instead of silently repeating Day 2 / same background.
STRICT_STATE_SEQUENCE = os.getenv("INNER_DISCIPLINE_STRICT_STATE_SEQUENCE", "true").strip().lower() in {"1", "true", "yes", "on"}

# V33 RETENTION ENGINE
RETENTION_V33_ENABLED = True
RETENTION_SCORE_MIN = 4.0
# Keep a margin under the existing 15s hard ceiling while allowing
# natural controlled narration to breathe.
RETENTION_TTS_PREFLIGHT_MAX_SECONDS = 15.0
RETENTION_TTS_PREFLIGHT_MAX_ATTEMPTS = 5
# Script selection has several independent hard gates (opening, originality,
# retention and narration pacing). Give the selector enough fresh candidates
# to satisfy all gates without weakening any threshold. TTS keeps its own
# smaller retry budget because each attempt synthesizes audio.
RETENTION_SCRIPT_QUALITY_MAX_ATTEMPTS = 20
# No hard per-line audio cap: deliberate INNER Discipline pacing can contain
# one longer sentence. The total Reel duration is the authoritative retention gate.
RETENTION_MAX_LINE_AUDIO_SECONDS = None


# ================================================================
# STATE
# ================================================================

def safe_load_json(path, default):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, type(default)):
                return data
        except Exception:
            pass
    return default


used_lines = safe_load_json(USED_LINES_FILE, [])
state = safe_load_json(STATE_FILE, {"category_step": 0})

if not isinstance(state.get("category_step"), int):
    state["category_step"] = 0


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def save_state():
    save_json(USED_LINES_FILE, used_lines)
    save_json(STATE_FILE, state)


def infer_next_series_day_from_outputs():
    """
    Reads generated metadata in outputs/ to infer the next challenge day.
    This is a backup only. Primary source is series_state.json.
    """
    import re

    if not os.path.isdir(OUTPUT_DIR):
        return None

    found_days = []

    patterns = [
        os.path.join(OUTPUT_DIR, "*_title.txt"),
        os.path.join(OUTPUT_DIR, "*_caption.txt"),
        os.path.join(OUTPUT_DIR, "*_script.txt"),
    ]

    for pattern in patterns:
        for path in glob.glob(pattern):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    text = f.read()
                matches = re.findall(r"\bDAY\s+(\d{1,2})\b|\bDay\s+(\d{1,2})\b", text)
                for a, b in matches:
                    value = a or b
                    if value:
                        day = int(value)
                        if 1 <= day <= 30:
                            found_days.append(day)
            except Exception:
                pass

    if not found_days:
        return None

    last_day = max(found_days)
    next_day = last_day + 1
    if next_day > 30:
        next_day = 1

    return next_day


def load_series_state():
    """
    v21 clean state logic.

    No run-number day guessing.
    If series_state.json exists, use it.
    If it does not exist, start at Day 2.
    After generation, auto_commit_state_files() must push Day 3 back to GitHub.
    """
    state_exists = os.path.exists(SERIES_STATE_FILE)

    data = safe_load_json(
        SERIES_STATE_FILE,
        {"next_day": SERIES_START_DAY, "initialized": False}
    )

    try:
        next_day = int(data.get("next_day", SERIES_START_DAY))
    except Exception:
        next_day = SERIES_START_DAY

    if next_day < 1 or next_day > 30:
        next_day = SERIES_START_DAY

    return {
        "next_day": next_day,
        "initialized": bool(data.get("initialized", False)),
        "source": "series_state_json" if state_exists else "default_day_2_no_state_file",
    }


def save_series_state(next_day):
    if next_day < 1 or next_day > 30:
        next_day = 1

    data = {
        "next_day": next_day,
        "initialized": True,
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "note": "Auto-updated by generate.py so challenge reels stay sequential."
    }

    save_json(SERIES_STATE_FILE, data)
    return data


def advance_series_day(current_day):
    next_day = current_day + 1
    if next_day > 30:
        next_day = 1
    save_series_state(next_day)


def load_rotation_state():
    default = {
        "recent_line_keys": [],
        "recent_covers": [],
        "recent_categories": [],
        "recent_backgrounds": [],
        "background_cursor": {},
        "updated_at": ""
    }
    data = safe_load_json(ROTATION_STATE_FILE, default)
    for k, v in default.items():
        data.setdefault(k, v)
    return data


def save_rotation_state(data):
    data["updated_at"] = datetime.now().isoformat(timespec="seconds")
    save_json(ROTATION_STATE_FILE, data)


PERFORMANCE_PROFILE_V33 = build_performance_profile(
    safe_load_json(PERFORMANCE_HISTORY_FILE, [])
)

# V4 provides ranking guidance and may execute a registered, one-dimension
# hook-family experiment only after exact actual-V33 seed matching and all
# existing V33 quality/TTS gates. It never publishes or calls Meta.
PERFORMANCE_STORE_V4_FILE = os.path.join(BASE_DIR, "performance_store_v4.json")
V4_REEL_HOOK_EVIDENCE_FILE = os.path.join(BASE_DIR, "v4_reel_hook_evidence.json")
V4_EXPERIMENT_REGISTRY_FILE = os.path.join(
    OUTPUT_DIR, "v4_experiments", "experiment_registry.json"
)
V4_GENERATION_ENABLED = v4_generation_enabled()
if V4_GENERATION_ENABLED:
    _v4_generation_store = safe_load_json(
        PERFORMANCE_STORE_V4_FILE, {"schema_version": 1, "observations": []}
    )
    PERFORMANCE_PROFILE_V4 = performance_intelligence_v4.build_generation_profile(
        _v4_generation_store, format_name="reel",
    )
    V4_CREATIVE_BUNDLE = v4_creative_intelligence.build_creative_briefs(
        _v4_generation_store
    )
    V4_REEL_BRIEF = V4_CREATIVE_BUNDLE["briefs"]["reel"]
else:
    # Production V33 remains on its established scoring and creative inputs.
    PERFORMANCE_PROFILE_V4 = {"mode": "disabled", "boosts": {}}
    V4_CREATIVE_BUNDLE = {"briefs": {"reel": {}}}
    V4_REEL_BRIEF = {}
print(
    "V4 GENERATION GUIDANCE:",
    PERFORMANCE_PROFILE_V4.get("mode", "exploration"),
    "(enabled)" if V4_GENERATION_ENABLED else "(disabled; V33-only mode)",
)


def auto_commit_state_files():
    """
    Commits state memory files back to GitHub.

    If this fails, the next workflow run cannot know the next day or next background.
    """
    if not AUTO_COMMIT_STATE:
        print("STATE COMMIT DISABLED.")
        return False

    # PR builds are validation runs. Do not mutate the source branch with
    # generated state, otherwise the state commit moves the PR head after
    # checks finish and leaves the PR with stale/missing checks.
    if os.getenv("GITHUB_EVENT_NAME", "").strip() == "pull_request":
        print("STATE COMMIT SKIPPED: pull request validation run.")
        return True

    files = [
        "series_state.json",
        "rotation_state.json",
        "used_lines_v3.json",
        "engine_state_v3.json",
        "hook_state.json",
        "performance_history_v33.json",
        "external_footage_cache.json",
        "external_footage_history.json",
    ]

    existing = [f for f in files if os.path.exists(os.path.join(BASE_DIR, f))]
    if not existing:
        print("STATE COMMIT: no state files found.")
        return False

    try:
        subprocess.run(["git", "config", "user.name", "github-actions[bot]"], cwd=BASE_DIR, check=False)
        subprocess.run(["git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"], cwd=BASE_DIR, check=False)

        add = subprocess.run(
            ["git", "add"] + existing,
            cwd=BASE_DIR,
            text=True,
            capture_output=True,
            check=False,
        )
        print("STATE ADD:", add.stdout.strip() or add.stderr.strip() or "ok")

        status = subprocess.run(
            ["git", "status", "--porcelain"] + existing,
            cwd=BASE_DIR,
            text=True,
            capture_output=True,
            check=False,
        )

        if not status.stdout.strip():
            print("STATE COMMIT: no changes.")
            return True

        commit = subprocess.run(
            ["git", "commit", "-m", "Update generator state"],
            cwd=BASE_DIR,
            text=True,
            capture_output=True,
            check=False,
        )
        print("STATE COMMIT:", commit.stdout.strip() or commit.stderr.strip())

        if commit.returncode != 0:
            print("STATE ERROR: commit failed.")
            return False

        # GitHub Actions checks out pull requests in detached-HEAD mode unless
        # the workflow explicitly checks out the source branch. Push state to
        # that named branch so rotation/originality history survives the next run.
        target_ref = os.getenv("GITHUB_HEAD_REF", "").strip() or os.getenv("GITHUB_REF_NAME", "").strip()
        if not target_ref:
            print("STATE ERROR: no target branch is available for persistence.")
            return False

        # A concurrent repository update may advance the branch after checkout.
        # Rebase the state commit and retry instead of failing on a non-fast-forward push.
        for attempt in range(1, 4):
            pull = subprocess.run(
                ["git", "pull", "--rebase", "origin", target_ref],
                cwd=BASE_DIR,
                text=True,
                capture_output=True,
                check=False,
            )
            print(f"STATE REBASE ATTEMPT {attempt}:", pull.stdout.strip() or pull.stderr.strip() or "ok")
            if pull.returncode != 0:
                subprocess.run(["git", "rebase", "--abort"], cwd=BASE_DIR, check=False)
                if attempt == 3:
                    print("STATE ERROR: could not rebase generator state after three attempts.")
                    return False
                time.sleep(2)
                continue

            push = subprocess.run(
                ["git", "push", "origin", f"HEAD:refs/heads/{target_ref}"],
                cwd=BASE_DIR,
                text=True,
                capture_output=True,
                check=False,
            )
            print("STATE PUSH:", push.stdout.strip() or push.stderr.strip())
            print("STATE PUSH RETURN CODE:", push.returncode)
            if push.returncode == 0:
                return True
            if attempt < 3:
                time.sleep(2)

        print("STATE ERROR: GitHub did not save series_state.json or rotation_state.json.")
        print("FIX: Check workflow write permissions, branch protection, and concurrent updates.")
        return False

    except Exception as e:
        print(f"STATE AUTO-COMMIT FAILED: {e}")
        return False


# ================================================================
# PACING
# ================================================================

PACING = {
    "controlled": {
        "line_pause": 0.18,
        "sentence_pause": 0.28,
        "voice_speed": 1.02,
        "min_line_duration": 1.35,
        "max_line_duration": 2.45,
        "subtitle_hold": 0.12,
    },

    "attack": {"rate": "-4%", "pitch": "-35Hz", "chunk_size": 2, "gap": 0.16},
    "story": {"rate": "-11%", "pitch": "-40Hz", "chunk_size": 3, "gap": 0.22},
    "cold": {"rate": "-15%", "pitch": "-45Hz", "chunk_size": 3, "gap": 0.25},
    # Short-form narration uses a deliberately slower, more controlled delivery.
    # Calm, deliberate delivery: shorter scripts plus real pauses between lines.
    "smart_cold": {"rate": "-18%", "pitch": "-45Hz", "chunk_size": 2, "gap": 0.32},
}


# ================================================================
# CONTENT
# ================================================================

HOOK_FORMULAS = {
    "silent_decay": [
        "Most men decay quietly.",
        "Nobody notices when discipline dies.",
        "Weak habits look harmless at first.",
        "You did not fall apart. You drifted.",
        "This is how men waste years.",
        "Your standards are disappearing slowly.",
        "You stopped leading yourself.",
        "The dangerous part is how normal this feels.",
        "You are not failing loudly. You are fading quietly.",
        "Weakness becomes normal before it becomes visible.",
        "Your life is not stuck. Your discipline is leaking.",
        "You are losing years in small compromises.",
    ],
    "identity_exposure": [
        "Your habits are telling the truth about you.",
        "Your routine exposed your real standard.",
        "Your private life is building your public result.",
        "You became reliable at breaking your own word.",
        "You are becoming the man your habits repeat.",
        "Your discipline disappeared before your results did.",
        "Your standards are lower than your goals.",
        "The man you are becoming is being built in private.",
        "Your excuses are starting to sound like identity.",
        "Your future is watching your routine.",
    ],
    "older_male_regret": [
        "A man can waste years and still call it waiting.",
        "You are old enough to know better now.",
        "At some point, excuses become embarrassing.",
        "The years do not warn you before they disappear.",
        "Most men wake up late to their own life.",
        "The cost of weak habits gets heavier with age.",
        "You cannot keep living like time is unlimited.",
        "One day, potential stops sounding impressive.",
        "You are not young enough to keep restarting forever.",
        "Regret starts as a routine you refused to fix.",
    ],
    "control_and_inputs": [
        "Your inputs are controlling your discipline.",
        "Your phone is training your weakness.",
        "Your attention is being spent before your day begins.",
        "You cannot build control while feeding distraction.",
        "Your routine is stronger than your intention.",
        "Your environment keeps voting against your future.",
        "Your discipline is only as strong as your system.",
        "Your mind follows what you keep consuming.",
        "Your distractions are shaping your identity.",
        "Your habits are not random. Your inputs built them.",
    ],
    "day7_pressure": [
        "Day 7 is where most people disappear.",
        "This is the part most people quit.",
        "The first week exposes the lie.",
        "By Day 7, your real routine shows up.",
        "Consistency does not fail loudly.",
        "Most people lose the standard before the challenge ends.",
        "Day 7 does not break people. It reveals them.",
        "This is where motivation stops protecting you.",
        "The routine always wins after the mood fades.",
        "Your structure gets tested when comfort returns.",
    ],
    "structure_truth": [
        "Discipline is not emotion. It is structure.",
        "Consistency is designed before it is repeated.",
        "Rules protect you when feelings change.",
        "A serious life requires serious systems.",
        "Structure does what motivation cannot.",
        "Your standard must survive your mood.",
        "Control returns when negotiation ends.",
        "Discipline is built before pressure arrives.",
        "Your future reflects your repeated systems.",
        "Private structure creates public change.",
    ],
}


CONTENT = {
    "wasted_potential": {
        "mood": "broken",
        "cover": ["YOU DRIFT", "STILL WEAK", "WASTED TIME", "NO STANDARD", "QUIET FAILURE", "WEAK HABITS", "SAME PATTERN", "COMFORT WON"],
        "problem": [
            "You wake up with plans and repeat the same private weakness.",
            "You know what to do, but you keep choosing the easiest option.",
            "You lowered your standards so many times they no longer feel low.",
            "Your life is not falling apart loudly. It is fading through small compromises.",
        ],
        "mirror": [
            "And the worst part is, you can feel it.",
            "Nobody has to tell you. You already know.",
            "That shame is your standard trying to come back.",
            "Deep down, you know this version of you is not enough.",
        ],
        "consequence": [
            "If you keep moving like this, five years will disappear and nothing will change.",
            "Comfort is collecting interest from your future every day.",
            "Every weak decision becomes a vote for the man you hate becoming.",
            "You are not just wasting time. You are becoming easier to control.",
        ],
        "cta": [
            "Today, kill one excuse. Comment DISCIPLINE.",
            "No speech. One action today. Comment LOCKED.",
            "Restart now. Not Monday. Comment RESET.",
            "Follow if you are done restarting.",
        ],
    },
    "morning_discipline": {
        "mood": "morning",
        "cover": ["OWN MORNING", "WAKE UP", "FIRST BATTLE", "NO SNOOZE", "WIN EARLY", "PHONE FIRST", "WEAK MORNING", "FIRST HOUR"],
        "problem": [
            "You wake up late, rush everything, and call the day stressful.",
            "You give your best energy to comfort, then give leftovers to your goals.",
            "Your phone gets your first attention. Your future gets the leftovers.",
            "You do not need a better life first. You need a better first hour.",
        ],
        "mirror": [
            "Every morning tells the truth before your mouth can lie.",
            "Nobody claps for the morning win. That is why it matters.",
            "The man you become is built before anyone sees the result.",
            "Discipline is decided when nobody is watching.",
        ],
        "consequence": [
            "Win the first hour and the rest of the day has to respect you.",
            "Lose the morning long enough and weakness starts feeling normal.",
            "You cannot build a hard life with soft mornings.",
            "Your future is waiting for structure, not motivation.",
        ],
        "cta": [
            "Tomorrow, no snooze. Comment 5AM.",
            "Win the first hour. Comment LOCKED.",
            "Set the alarm now. Comment DISCIPLINE.",
            "Follow for the 30 day discipline build.",
        ],
    },
    "masculine_standard": {
        "mood": "dangerous",
        "cover": ["BE THE MAN", "RAISE STANDARD", "LOWER STANDARDS", "LEAD YOURSELF", "REAL MAN", "LOW STANDARD", "CONTROL YOURSELF", "PRIVATE PROOF"],
        "problem": [
            "You say you want to lead, but you cannot keep a promise to yourself.",
            "You confuse anger with strength and comfort with peace.",
            "You are physically present but mentally absent where it matters.",
            "You want the respect of a man without the private discipline of one.",
        ],
        "mirror": [
            "Your actions are your real reputation.",
            "A standard is not what you post. It is what you refuse to break.",
            "Your word to yourself is either building you or destroying you.",
            "Every man is measured by what he does when it is inconvenient.",
        ],
        "consequence": [
            "If you cannot govern yourself, the world will govern you.",
            "A weak standard never stays private. It leaks into everything.",
            "Discipline is the price of being trusted.",
            "You rise by living cleaner, not by talking harder.",
        ],
        "cta": [
            "Raise one standard today. Comment STANDARD.",
            "Lead yourself first. Comment DISCIPLINE.",
            "No more fake standards. Comment LOCKED.",
            "Follow if you are rebuilding the man.",
        ],
    },
    "accountability_challenge": {
        "mood": "challenge",
        "cover": ["STOP ALONE", "30 DAYS", "JOIN NOW", "NO HIDING", "REAL ACCOUNTABILITY", "NO CONSEQUENCE", "PRIVATE PROMISES", "VISIBLE STANDARD"],
        "problem": [
            "You start strong, disappear quietly, then promise yourself next week will be different.",
            "You keep relying on willpower, and willpower keeps running out.",
            "Your environment accepts your excuses, so your standard never rises.",
            "Alone, you negotiate. Around disciplined people, you execute.",
        ],
        "mirror": [
            "That is why structure matters.",
            "That is why the right room changes behavior.",
            "Accountability exposes the excuses you hide from yourself.",
            "People show up differently when the standard is visible.",
        ],
        "consequence": [
            "Thirty days of daily check-ins can do what private promises could not.",
            "The group gives you one thing comfort never will: consequence.",
            "You either build with people who push you or stay alone with excuses.",
            "Your next level needs structure, not another motivational video.",
        ],
        "cta": [
            "Join the Inner Discipline Challenge. Link in bio.",
            "Thirty days. Daily check-ins. Link in bio.",
            "Stop doing it alone. Link in bio.",
            "The group is open. Link in bio.",
        ],
    },
}

CATEGORY_ORDER = list(CONTENT.keys())

MEMBER_CONTENT = {
    "member_accountability": {
        "mood": "challenge",
        "cover": ["MEMBERS ONLY", "NO HIDING", "REAL PRESSURE", "JOIN THE ROOM", "STOP ALONE"],
        "lines": [
            [
                "Nobody notices when you disappear.",
                "That is why most people stay weak.",
                "Inside the challenge, the standard stays visible.",
                "Daily check-ins. Real accountability. No private hiding.",
                "Members unlock the Discipline Manual inside the group.",
            ],
            [
                "You keep restarting because there is no consequence.",
                "Private promises are too easy to break.",
                "The challenge gives you pressure before motivation dies.",
                "The manual is inside the group. The work starts after you join.",
                "Join the Inner Discipline Challenge. Link in bio.",
            ],
        ],
    },
    "ebook_bait": {
        "mood": "rebuild",
        "cover": ["THE MANUAL", "PRIVATE MANUAL", "INSIDE ONLY", "DISCIPLINE MANUAL"],
        "lines": [
            [
                "This is not extra content.",
                "It is the first weapon inside the group.",
                "The Discipline Manual gives you the rules.",
                "The group gives you the pressure.",
                "Members unlock it after joining.",
            ],
            [
                "The public reels expose the problem.",
                "The group creates accountability.",
                "The manual gives the structure.",
                "That is the system.",
                "Members get access inside.",
            ],
        ],
    },
}


DAY7_CONTENT = {
    "day7_consistency": {
        "mood": "challenge",
        "cover": [
            "DAY 7",
            "QUIET FAILURE",
            "QUIET DRIFT",
            "WEAK ROUTINE",
            "STOP RESETTING",
            "MOOD FADED",
            "SYSTEMS STAY",
            "STANDARD TEST",
        ],
        "scripts": [
            ["Day 7 is where most people disappear.", "The goal did not change.", "Their structure did.", "That is the truth."],
            ["You keep restarting your life every Monday.", "By Day 7, the pattern returns.", "Same habits.", "Same result."],
            ["Day 7 does not break people.", "It reveals the routine.", "Weak structure collapses.", "Strong standards stay."],
            ["Most people do not quit loudly.", "They miss one day.", "Then they stop correcting themselves.", "That is how discipline dies."],
            ["Motivation fades first.", "Then your system gets tested.", "If there is no structure.", "Comfort takes control."],
            ["The first week exposes your standard.", "Not your goals.", "Not your plans.", "Your real standard."],
            ["You are not tired.", "You are overstimulated.", "Your attention is scattered.", "Your discipline follows."],
            ["The weak version waits for Day 7.", "Then it asks for one exception.", "One exception becomes identity.", "That is the cost."],
            ["Your future is not waiting for motivation.", "It is waiting for proof.", "Repeated proof.", "Daily proof."],
            ["If discipline disappears by Day 7.", "Do not blame pressure.", "Look at your habits.", "They were never aligned."],
        ],
    }
}

SERIES_TASK_INTROS = [
    "Your task is simple.",
    "TodayÃ¢â‚¬â„¢s rule is simple.",
    "The work is simple.",
    "Your standard today is simple.",
    "Do this without negotiation.",
]

SERIES_STANDARD_LINES = [
    "Do not negotiate with the weak version of you.",
    "Do not let comfort rewrite the rule.",
    "Keep the standard when the mood changes.",
    "The task is small. The standard is not.",
    "This is where discipline becomes identity.",
]

SERIES_DONE_LINES = [
    "Comment DONE when you finish it.",
    "Comment DONE when the task is complete.",
    "Finish it, then comment DONE.",
    "Complete the task before you speak.",
    "Let the action come first.",
]

VIRAL_RETENTION_BANK = {
    "mirror": {
        "mood": "dangerous",
        "cover_style": "mirror",
        "covers": [
            "YOU KNOW THIS ALREADY", "YOU FELT THE WARNING", "YOU KEEP NEGOTIATING",
            "YOU'RE NOT CONFUSED", "YOU KNOW WHAT TO DO", "THE STANDARD SLIPPED",
            "YOU WATCHED IT HAPPEN", "YOU CALLED IT TOMORROW", "YOU SAW IT COMING",
            "YOU KEEP EXPLAINING", "YOU FELT THAT DROP", "YOU BROKE IT QUIETLY",
            "YOU LET IT SLIDE", "YOU KNOW THE PATTERN", "YOU'RE AVOIDING IT",
            "YOU SAID TOMORROW", "YOU KEEP MOVING IT", "YOU KNEW EARLIER",
            "STOP CALLING IT CONFUSION", "THE EXCUSE IS FAMILIAR", "YOU KNOW THE TRADE",
            "YOUR PATTERN IS SHOWING", "WHO BENEFITS FROM DELAY", "THE PROMISE YOU BROKE",
            "YOU SAW THE SLIDE", "NO ONE HAD TO TELL YOU", "THE TRUTH GOT QUIET",
            "YOU MADE ROOM FOR IT", "THE CHOICE WAS YOURS", "YOUR ROUTINE ANSWERED",
            "YOU KEEP PROTECTING IT", "THE WARNING WAS ENOUGH", "YOU ALREADY CHOSE",
            "WHAT ARE YOU DEFENDING", "THE LIE SOUNDS BETTER", "YOU KNOW THE PRICE",
            "YOU LEFT THE DOOR OPEN", "YOU MADE IT NORMAL"
        ],
        "scripts": [
            ["YOU KNOW WHAT THIS IS.", "The problem is not information.", "You already saw the habit.", "You already felt the warning.", "You already knew the cost.", "The part you avoid is obedience.", "Especially when comfort gets loud.", "That is where discipline begins."],
            ["YOU FELT THE SHIFT.", "Before the result changed.", "Before anyone noticed.", "Before the habit looked serious.", "Something in you already knew.", "That was not random.", "That was the first signal.", "Most people ignore it."],
            ["YOU KEEP LOWERING IT.", "With the same standard.", "You already decided.", "Then the mood changed.", "Then the excuse sounded reasonable.", "Then the standard moved again.", "That is why the result looks familiar.", "Nothing changed at the root."],
            ["YOU'RE NOT CONFUSED.", "You know what needs to change.", "You know what keeps costing you.", "The hard part is not knowing.", "It is obeying the truth.", "When comfort argues back.", "That moment decides everything.", "Not the speech."],
            ["YOU KNOW WHAT TO DO.", "That is why it bothers you.", "Not because life is unclear.", "Not because the answer is hidden.", "Because the standard is obvious.", "And you keep letting mood vote.", "That is the weakness.", "Correct it."],
            ["THE STANDARD SLIPPED.", "Not in one big failure.", "Not where people could see it.", "It slipped in small private choices.", "One exception became two.", "Two became normal.", "Normal became identity.", "That is how it happens."],
            ["YOU WATCHED IT HAPPEN.", "The routine got weaker.", "The excuses got easier.", "The standard moved lower.", "You noticed it early.", "Then you called it temporary.", "Temporary became normal.", "That is how drift wins."],
            ["YOU CALLED IT TOMORROW.", "Again.", "Then again.", "Then tomorrow became a pattern.", "Then the pattern became proof.", "The problem is not time.", "It is the standard.", "That keeps moving."],
            ["YOU SAW IT COMING.", "The warning was there.", "The drop was there.", "The old habit was there.", "You did not lack clarity.", "You delayed the truth.", "Then the result spoke.", "That is the lesson."],
            ["YOU KEEP EXPLAINING.", "The same pattern.", "With better words.", "You can make the excuse sound intelligent.", "You can make delay sound strategic.", "But the routine still knows.", "What really happened.", "So do you."],
            ["YOU FELT THAT DROP.", "That small loss of respect.", "After you broke your word.", "After you chose comfort.", "After you said tomorrow again.", "That feeling was feedback.", "Not weakness.", "Listen to it."],
            ["YOU BROKE IT QUIETLY.", "Not your life.", "Not all at once.", "You broke your word first.", "Then the standard moved.", "Then trust got weaker.", "Then discipline felt harder.", "That is the cost."],
            ["YOU LET IT SLIDE.", "Once.", "Then again.", "Then it stopped feeling wrong.", "Then the habit got stronger.", "Then the standard got weaker.", "Then the result made sense.", "That is how it happens."],
            ["YOU KNOW THE PATTERN.", "Strong start.", "Private compromise.", "Silent guilt.", "Another explanation.", "Another restart.", "Same routine.", "Different week."],
            ["YOU'RE AVOIDING IT.", "Not because it is impossible.", "Because it demands proof.", "And proof removes excuses.", "That is why it feels heavy.", "But that is also why it works.", "Start with the truth.", "Then repeat it."],
            ["YOU SAID TOMORROW.", "Again.", "Then again.", "The problem is not time.", "The problem is not knowledge.", "The problem is the standard.", "That keeps moving.", "Stop moving it."],
            ["YOU KEEP MOVING IT.", "The line.", "The rule.", "The standard.", "Every time the mood changes.", "Then you wonder why discipline feels unstable.", "It is unstable because you made it negotiable.", "Decide again."],
            ["YOU KNEW EARLIER.", "Before the fall.", "Before the result.", "Before the excuse became normal.", "You knew when the first standard slipped.", "That is the place to return to.", "That is where you rebuild.", "Quietly."]
        ]
    },
    "two_stage_payoff": {
        "mood": "broken",
        "cover_style": "two_stage",
        "covers": [
            "THE HARDEST PART", "THE REAL PROBLEM", "THIS IS WHY",
            "THIS IS THE PART", "THE PART YOU AVOID", "WHERE IT BREAKS",
            "THE QUIET TRUTH", "THE FIRST CRACK", "THE REAL TEST",
            "THE MOMENT YOU STOP", "WHAT MOST PEOPLE MISS", "THE PART THAT MATTERS",
            "AFTER THE MOTIVATION", "WHEN THE NOVELTY DIES", "THE SECOND DECISION",
            "WHAT HAPPENS NEXT", "THE TEST COMES LATER", "PROVE IT ON TUESDAY",
            "WHEN NOBODY CHECKS", "THE ROUTINE REVEALS YOU", "THE QUIET SECOND HALF",
            "THE WORK AFTER YES", "WHEN IT STOPS FEELING NEW", "THE MOMENT AFTER COMMITMENT",
            "THE UNSEEN REPETITION", "THE PART AFTER PROMISES", "CONSISTENCY HAS A SOUND",
            "THE DAY YOU DON'T FEEL IT", "WHAT REMAINS AFTER EXCITEMENT",
            "WHEN THE FIRST WIN FADES", "THE BORING PART COUNTS"
        ],
        "scripts": [
            ["THE HARD PART STARTS HERE.", "Is not starting.", "Starting feels good.", "Starting gives you hope.", "Starting makes you feel changed.", "The hardest part is continuing.", "When nobody is watching.", "And no mood is helping."],
            ["THE REAL PROBLEM IS QUIETER.", "Is not motivation.", "Motivation comes and goes.", "The real problem is the routine.", "You keep protecting.", "With excuses.", "That sound reasonable.", "But still cost you."],
            ["THIS IS WHAT HAPPENS.", "You keep restarting.", "The emotion returns.", "The plan looks new.", "The promise sounds serious.", "But the system stays the same.", "So the pattern returns.", "Every time."],
            ["THIS IS THE PART.", "Most people avoid.", "They want the result.", "They want the identity.", "They want the respect.", "But not the standard.", "That creates all of it.", "That is the trade."],
            ["THE PART YOU AVOID.", "Is the part that changes you.", "Not the plan.", "Not the quote.", "Not the announcement.", "The proof.", "Repeated quietly.", "When nobody claps."],
            ["WHERE IT BREAKS.", "Is not the goal.", "It is the private choice.", "After the emotion fades.", "After comfort speaks.", "After nobody is watching.", "That moment reveals the standard.", "Every time."],
            ["THE QUIET TRUTH.", "Nobody has to see it.", "For it to matter.", "Nobody has to clap.", "For it to count.", "Your future still records it.", "Your identity still feels it.", "Every time."],
            ["THE FIRST CRACK.", "Is not failure.", "It is permission.", "One excuse.", "One lowered standard.", "One compromise.", "You stop challenging.", "Then it gets normal."],
            ["THE REAL TEST.", "Is not the beginning.", "It is the repetition.", "After the mood fades.", "After comfort speaks.", "After nobody is watching.", "That is where identity forms.", "Not before."],
            ["THE MOMENT YOU STOP.", "Lying to yourself.", "Is the moment things change.", "Not because life gets easier.", "But because the excuse loses power.", "And the standard becomes visible.", "That is where control begins.", "For real."],
            ["WHAT MOST PEOPLE MISS.", "Is the first warning.", "Not the final failure.", "Not the public result.", "The small private slip.", "That stopped bothering them.", "That is where the damage starts."],
            ["THE PART THAT MATTERS.", "Is not what you say.", "It is what you repeat.", "When pressure returns.", "When comfort calls.", "When nobody checks.", "That is the real standard.", "That is the proof."]
        ]
    },
    "consequence": {
        "mood": "broken",
        "cover_style": "consequence",
        "covers": [
            "LATER GETS EXPENSIVE", "WEAKNESS COMPOUNDS", "THE BILL ARRIVES",
            "YEARS DISAPPEAR", "THE DAMAGE GROWS", "NOTHING STAYS SMALL",
            "EXCUSES HAVE INTEREST", "TIME DOES NOT WAIT", "COMFORT HAS A COST",
            "THE COST FINDS YOU",
            "DELAY TAKES OPTIONS", "SMALL COSTS STACK UP", "THE PRICE OF LATER",
            "YOUR FUTURE PAYS", "COMFORT SENDS A BILL", "THE INTEREST IS REAL",
            "TIME COLLECTS QUIETLY", "ONE MORE EXCEPTION", "THE LOSS IS SLOW",
            "REGRET STARTS HERE", "THE DAMAGE IS QUIET", "YOUR HABITS LEAVE RECEIPTS",
            "THE COST KEEPS GROWING", "NO DEBT DISAPPEARS", "THE YEARS KEEP MOVING",
            "YOU PAY IN TIME", "THE PRICE IS HIDDEN", "THE EXIT GETS NARROWER",
            "EASY CHOICES ADD UP", "WHAT DELAY TAKES"
        ],
        "scripts": [
            ["DELAY GETS EXPENSIVE.", "Most people miss the cost.", "Because it does not arrive immediately.", "It arrives as a pattern.", "Then as a result.", "Then as a life.", "That delay is dangerous.", "That is why today matters."],
            ["SMALL WEAKNESS COMPOUNDS.", "First in private.", "Then in routine.", "Then in identity.", "Then in results.", "Then in regret.", "That is the sequence.", "Stop it early."],
            ["THE COST EVENTUALLY ARRIVES.", "For every habit you ignored.", "For every standard you lowered.", "For every promise you delayed.", "Nothing stays free.", "Not even comfort.", "Not forever.", "The bill always comes."],
            ["YEARS DISAPPEAR.", "Not all at once.", "One repeated excuse.", "One delayed decision.", "One weak routine.", "One lowered standard.", "Until normal becomes regret.", "That is how time goes."],
            ["THE DAMAGE GROWS.", "When you keep excusing it.", "Small habits become normal.", "Normal becomes identity.", "Identity becomes results.", "Then you call it life.", "That is the danger.", "Correct it early."],
            ["NOTHING STAYS SMALL.", "Not the excuse.", "Not the delay.", "Not the habit.", "Not the compromise.", "If you keep feeding it.", "It grows.", "Quietly."],
            ["EXCUSES HAVE INTEREST.", "They feel harmless now.", "Then they charge your future.", "One repeated delay.", "One weak decision.", "One comfortable lie.", "At a time.", "That is the trap."],
            ["TIME DOES NOT WAIT.", "Your mood can change tomorrow.", "Your plan can improve tomorrow.", "But today still counts.", "So does every excuse.", "So does every choice.", "That is the truth.", "Act like it."],
            ["COMFORT HAS A COST.", "It feels safe now.", "It feels easy now.", "It feels harmless now.", "But repeated comfort becomes weakness.", "Repeated weakness becomes regret.", "That is the price.", "Pay attention."],
            ["THE COST FINDS YOU.", "Even when nobody sees the choice.", "Even when the excuse sounds valid.", "Even when you call it temporary.", "The pattern still records it.", "The result still follows.", "That is why discipline matters.", "Before it hurts."]
        ]
    }
}

# V33 compact retention reserve: pre-compressed candidates that preserve a
# complete psychological arc. These prevent the long-form source bank from
# collapsing into repeated three-line endings during consecutive generation.
V33_COMPACT_RETENTION_ADDONS = {
    "mirror": [
        ["YOU KNOW THE COST.", "The habit keeps asking.", "You keep saying later.", "Later is becoming your life."],
        ["YOUR STANDARD MOVED.", "Nobody forced the change.", "Comfort made the argument.", "You accepted it."],
        ["YOU FELT THE WARNING.", "The pattern was visible.", "You delayed the correction.", "Now the habit feels normal."],
        ["YOU KEEP PROTECTING IT.", "The excuse sounds reasonable.", "The result keeps exposing it.", "That is the pattern."],
        ["YOU SAW THE SLIDE.", "One exception became easier.", "Then another followed.", "That is how standards fall."],
        ["YOU KNOW THE ROUTINE.", "The same choice returns.", "The same result follows.", "Nothing changes without interruption."],
        ["YOUR EXCUSE GOT BETTER.", "Your discipline did not.", "The words became convincing.", "The pattern stayed the same."],
        ["YOU MADE ROOM FOR IT.", "First it was temporary.", "Then it became familiar.", "Familiar can still destroy standards."],
        ["YOU BROKE YOUR WORD.", "Nobody else needed to know.", "You still recorded the choice.", "Trust starts there."],
        ["YOU KNEW EARLIER.", "The first compromise was small.", "The second felt easier.", "That is what repetition does."],
    ],
    "two_stage_payoff": [
        ["THE REAL TEST COMES LATER.", "Starting creates emotion.", "Repetition removes it.", "That is where proof begins."],
        ["THE BORING PART COUNTS.", "Excitement cannot carry you.", "Systems have to.", "That is what discipline proves."],
        ["THE SECOND DECISION MATTERS.", "The first one feels powerful.", "The next one feels ordinary.", "Ordinary is where standards live."],
        ["WHEN NOBODY CHECKS.", "Your standard becomes visible.", "No applause can hide it.", "The choice still counts."],
        ["THE FIRST WIN FADES.", "The routine remains.", "That is the real test.", "Keep the standard anyway."],
        ["THE NOVELTY DIES.", "The goal is still there.", "The feeling is not.", "Now the work becomes real."],
        ["THE PART AFTER YES.", "Promises feel powerful.", "Repetition makes them expensive.", "Proof is what remains."],
        ["THE MOMENT AFTER COMMITMENT.", "Comfort starts negotiating.", "The standard must answer.", "That decision shapes identity."],
        ["WHAT REMAINS AFTER EXCITEMENT.", "Your system.", "Your choices.", "Your repeated standard."],
        ["THE DAY YOU DON'T FEEL IT.", "Nothing is wrong.", "The mood simply left.", "Discipline continues anyway."],
    ],
    "consequence": [
        ["DELAY TAKES OPTIONS.", "One day feels harmless.", "Repeated delay narrows choices.", "That is the hidden cost."],
        ["COMFORT LEAVES A BILL.", "The payment is delayed.", "The habit still charges you.", "Eventually you notice."],
        ["REGRET STARTS SMALL.", "One avoided decision.", "One repeated excuse.", "Then the years look different."],
        ["TIME COLLECTS QUIETLY.", "You can ignore the pattern.", "You cannot stop the clock.", "Choose accordingly."],
        ["THE COST KEEPS GROWING.", "Small compromises stack.", "Stacked compromises become routine.", "Routine becomes direction."],
        ["YOUR FUTURE PAYS.", "Every repeated delay borrows.", "Eventually the debt returns.", "Usually with fewer options."],
        ["NOTHING STAYS HIDDEN.", "The habit leaves evidence.", "The result reveals it.", "Time makes the pattern obvious."],
        ["EASY CHOICES ADD UP.", "One is rarely the danger.", "Repetition is.", "That is where weakness compounds."],
        ["THE LOSS IS SLOW.", "That makes it easy to dismiss.", "But slow damage still accumulates.", "Notice the pattern early."],
        ["WHAT DELAY TAKES.", "It takes time first.", "Then options.", "Eventually it takes trust."],
    ],
}

for _category, _scripts in V33_COMPACT_RETENTION_ADDONS.items():
    VIRAL_RETENTION_BANK[_category]["scripts"].extend(_scripts)



SERIES_NAME = "30 DAYS OF INNER DISCIPLINE"

SERIES_EPISODES = [
    {"day": 1, "title": "NO SNOOZE", "mood": "morning", "task": "Wake up on the first alarm.", "pain": "The snooze button trains betrayal."},
    {"day": 2, "title": "NO PHONE", "mood": "morning", "task": "No phone for the first hour.", "pain": "Your attention is stolen before your day begins."},
    {"day": 3, "title": "MAKE THE BED", "mood": "rebuild", "task": "Make your bed before anything else.", "pain": "A chaotic room creates a chaotic mind."},
    {"day": 4, "title": "WALK ALONE", "mood": "broken", "task": "Take a 20 minute walk without music.", "pain": "You keep avoiding your own thoughts."},
    {"day": 5, "title": "TRAIN TIRED", "mood": "dangerous", "task": "Train for 20 minutes even if you feel weak.", "pain": "You only respect discipline when it is convenient."},
    {"day": 6, "title": "CLEAN YOUR SPACE", "mood": "rebuild", "task": "Clean one area you have been ignoring.", "pain": "Your environment is exposing your standard."},
    {"day": 7, "title": "WRITE THE TRUTH", "mood": "broken", "task": "Journal one honest page.", "pain": "You cannot fix what you refuse to face."},
    {"day": 8, "title": "COLD START", "mood": "morning", "task": "Start the day with discomfort.", "pain": "Comfort has been making your decisions."},
    {"day": 9, "title": "ONE HARD THING", "mood": "dangerous", "task": "Do the hardest task first.", "pain": "You keep giving your best energy to easy things."},
    {"day": 10, "title": "LOWER STANDARDS", "mood": "challenge", "task": "Complete today with zero excuses.", "pain": "Your excuses are shrinking you."},
    {"day": 11, "title": "SILENT WORK", "mood": "rebuild", "task": "Work for 45 minutes without announcing it.", "pain": "You keep wanting credit before the result."},
    {"day": 12, "title": "FACE THE MIRROR", "mood": "broken", "task": "Say the truth out loud to yourself.", "pain": "The mirror knows when you are lying."},
    {"day": 13, "title": "RUN THE STAIRS", "mood": "dangerous", "task": "Do a short brutal conditioning session.", "pain": "Your mind keeps quitting before your body needs to."},
    {"day": 14, "title": "RESET NIGHT", "mood": "rebuild", "task": "Prepare tomorrow before sleeping.", "pain": "A weak night creates a weak morning."},
    {"day": 15, "title": "HALF WAY", "mood": "challenge", "task": "Review what changed and what still disgusts you.", "pain": "Progress without honesty becomes ego."},
    {"day": 16, "title": "DEEP WORK", "mood": "rebuild", "task": "Give one goal 60 undistracted minutes.", "pain": "Your future is losing to notifications."},
    {"day": 17, "title": "NO COMFORT FOOD", "mood": "dangerous", "task": "Eat like someone who respects his body.", "pain": "Every craving asks who is in control."},
    {"day": 18, "title": "CALL YOURSELF OUT", "mood": "broken", "task": "Write down your top three excuses.", "pain": "Your favorite excuse is your prison."},
    {"day": 19, "title": "TRAIN EARLY", "mood": "morning", "task": "Move your body before the day owns you.", "pain": "If you wait for energy, weakness wins."},
    {"day": 20, "title": "NO COMPLAINING", "mood": "dangerous", "task": "Go one day without complaining.", "pain": "Complaining makes weakness feel justified."},
    {"day": 21, "title": "FIX ONE THING", "mood": "rebuild", "task": "Fix one neglected part of your life.", "pain": "Neglect compounds quietly."},
    {"day": 22, "title": "BE UNREACHABLE", "mood": "rebuild", "task": "Block two hours for your future.", "pain": "Everyone has access to you except your goals."},
    {"day": 23, "title": "SHOW UP ANYWAY", "mood": "dangerous", "task": "Do the work even if the mood is gone.", "pain": "Mood-based discipline is fake discipline."},
    {"day": 24, "title": "CUT THE NOISE", "mood": "broken", "task": "Remove one distraction for 24 hours.", "pain": "Noise is how you avoid the truth."},
    {"day": 25, "title": "BUILD QUIETLY", "mood": "rebuild", "task": "Do one thing today without posting it.", "pain": "Public identity is worthless without private proof."},
    {"day": 26, "title": "PRESSURE DAY", "mood": "challenge", "task": "Tell someone your task and report back.", "pain": "Private promises are too easy to break."},
    {"day": 27, "title": "HARD CONVERSATION", "mood": "broken", "task": "Have the conversation you keep avoiding.", "pain": "Avoidance is costing your respect."},
    {"day": 28, "title": "STANDARD CHECK", "mood": "dangerous", "task": "Raise one standard and obey it today.", "pain": "A man becomes what he tolerates."},
    {"day": 29, "title": "FINAL PUSH", "mood": "challenge", "task": "Do not coast because the finish is close.", "pain": "Most people quit mentally before they quit physically."},
    {"day": 30, "title": "NEW IDENTITY", "mood": "rebuild", "task": "Choose the standard you will carry forward.", "pain": "Thirty days means nothing if you return to the old version."},
]


@dataclass
class Script:
    mode: str
    category: str
    mood: str
    cover: str
    title: str
    pacing: str
    lines: list
    day: int = 0
    task: str = ""
    ebook_image: str = ""


# ================================================================
# HOOK STATE + RETENTION SCORING
# ================================================================

def load_hook_state():
    default = {"recent_hooks": [], "winning_hook_types": {}, "updated_at": ""}
    data = safe_load_json(HOOK_STATE_FILE, default)
    for k, v in default.items():
        data.setdefault(k, v)
    return data


def save_hook_state(data):
    data["updated_at"] = datetime.now().isoformat(timespec="seconds")
    save_json(HOOK_STATE_FILE, data)


def remember_hook(hook):
    data = load_hook_state()
    items = data.get("recent_hooks", [])
    key = line_key(hook)
    if key in items:
        items.remove(key)
    items.insert(0, key)
    data["recent_hooks"] = items[:40]
    save_hook_state(data)


def hook_available(pool):
    recent = set(load_hook_state().get("recent_hooks", [])[:12])
    candidates = [h for h in pool if line_key(h) not in recent]
    return candidates if candidates else pool[:]


def contains_banned_phrase(text):
    low = text.lower()
    return any(bad in low for bad in BANNED_PHRASES)


def tension_word_count(text):
    words = [
        "weak", "weakness", "stuck", "quit", "control", "pressure", "drift",
        "standards", "habits", "routine", "comfort", "discipline", "exposing",
        "identity", "lost", "consistent", "consequence", "structure",
        "negotiation", "future", "private", "truth",
    ]
    low = text.lower()
    return sum(1 for w in words if w in low)


def core_topic_count(text):
    low = text.lower()
    return sum(1 for topic in CORE_TOPICS if topic in low)


def score_script(script):
    joined = " ".join(script.lines)
    hook = script.lines[0] if script.lines else ""
    score = 0

    hook_words = len(hook.split())
    if hook_words <= 8:
        score += 2
    if tension_word_count(hook) >= 1:
        score += 2
    if any(x in hook.lower() for x in ["you", "your", "most people", "most men", "this is why"]):
        score += 2

    if tension_word_count(joined) >= 4:
        score += 2
    if core_topic_count(joined) >= 2:
        score += 2

    # older_male_regret_score_boost
    if any(x in joined.lower() for x in ["years", "regret", "private", "quietly", "silence", "standard"]):
        score += 2

    if any(x in joined.lower() for x in ["remember this", "come back", "most men understand"]):
        score += 1

    lengths = [len(x.split()) for x in script.lines]
    if lengths and min(lengths) <= 4 and max(lengths) >= 7:
        score += 1
    if len(script.lines) in [4, 5]:
        score += 1

    final_line = script.lines[-1] if script.lines else ""
    if tension_word_count(final_line) >= 1 or core_topic_count(final_line) >= 1:
        score += 1

    if any(contains_banned_phrase(x) for x in script.lines):
        score -= 5
    if hook_words > 12:
        score -= 2
    if len(set(line_key(x) for x in script.lines)) != len(script.lines):
        score -= 2

    return score


def apply_retention_ending(lines):
    if random.random() < 0.55:
        lines = list(lines)
        lines[-1] = pick_unique_rotated(RETENTION_ENDING_LINES)
    return lines


def rhythm_refine(lines):
    refined = [clean_text(x) for x in lines if clean_text(x)]
    if len(refined) > 5:
        refined = refined[:5]
    refined = [x for x in refined if not contains_banned_phrase(x)]
    if refined and len(refined[-1].split()) > 12:
        refined[-1] = pick_unique_rotated(RETENTION_ENDING_LINES)
    return refined


def maybe_add_save_share_signal(script):
    """
    Adds subtle save/share psychology without sounding needy.
    No spoken CTA. Lines are built to feel worth saving or sending.
    """
    if script.mode not in ["regular", "day7"]:
        return script

    save_lines = [
        "Remember this when the mood disappears.",
        "This is the line most people ignore.",
        "Save the standard before the feeling fades.",
        "This is the part your routine keeps exposing.",
        "Come back to this when comfort starts talking.",
    ]

    share_lines = [
        "Some men need to hear this quietly.",
        "This is the truth most people avoid.",
        "Someone is drifting and calling it patience.",
        "Most men understand this too late.",
        "This is why discipline dies in silence.",
    ]

    lines = list(script.lines)

    if random.random() < SAVE_SIGNAL_PROBABILITY and len(lines) >= 4:
        lines[-1] = pick_unique_rotated(save_lines)

    if random.random() < SHARE_SIGNAL_PROBABILITY and len(lines) >= 4:
        lines[-2] = pick_unique_rotated(share_lines)

    script.lines = rhythm_refine(lines)
    return script


def enforce_retention_quality(script, max_attempts=8):
    best = script
    best_score = score_script(script)

    for _ in range(max_attempts):
        if best_score >= MIN_RETENTION_SCORE:
            break

        candidate = build_regular_script_raw()
        candidate_score = score_script(candidate)
        if candidate_score > best_score:
            best = candidate
            best_score = candidate_score

    print("RETENTION SCORE:", best_score)
    if best_score < MIN_RETENTION_SCORE:
        print("RETENTION WARNING: accepted best available script, but score is below target.")
    return best


# ================================================================
# TEXT UTILS / ROTATION
# ================================================================

def clean_text(text):
    for old, new in {
        "\u2014": "-",
        "\u2013": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2026": "...",
    }.items():
        text = text.replace(old, new)
    return text.strip()


def line_key(text):
    return clean_text(text).lower().strip()


def remember_rotation_item(key, value, max_items=80):
    data = load_rotation_state()
    items = data.get(key, [])
    if value in items:
        items.remove(value)
    items.insert(0, value)
    data[key] = items[:max_items]
    save_rotation_state(data)


def pick_unique_rotated(pool, memory_key="recent_line_keys", max_recent=RECENT_LINE_BLOCK):
    data = load_rotation_state()
    recent = set(data.get(memory_key, [])[:max_recent])

    candidates = [x for x in pool if line_key(x) not in recent]
    if not candidates:
        candidates = pool[:]

    choice = random.choice(candidates)
    remember_rotation_item(memory_key, line_key(choice), max_recent)
    return choice


def pick_cover_rotated(pool):
    data = load_rotation_state()
    recent = set(data.get("recent_covers", [])[:20])
    candidates = [x for x in pool if x not in recent]
    if not candidates:
        candidates = pool[:]
    choice = random.choice(candidates)
    remember_rotation_item("recent_covers", choice, 30)
    return choice


def pick_category_rotated():
    data = load_rotation_state()
    recent = data.get("recent_categories", [])[:3]
    weights = []
    for cat in CATEGORY_ORDER:
        if recent and cat == recent[0]:
            weights.append(0.05)
        elif cat in recent:
            weights.append(0.25)
        else:
            weights.append(1.0)
    choice = random.choices(CATEGORY_ORDER, weights=weights, k=1)[0]
    remember_rotation_item("recent_categories", choice, 20)
    return choice


def pick_hook():
    """
    v14 Next Evolution hook engine.
    Built from analytics: older male audience, non-follower reach, comment-heavy response.
    Prioritizes silent decay, identity exposure, wasted years, and structure.
    """
    keys = list(HOOK_FORMULAS.keys())
    weights = [0.24, 0.20, 0.18, 0.14, 0.12, 0.12]
    hook_type = random.choices(keys, weights=weights, k=1)[0]
    pool = hook_available(HOOK_FORMULAS[hook_type])
    hook = pick_unique_rotated(pool)
    remember_hook(hook)
    print("HOOK TYPE:", hook_type)
    print("HOOK:", hook)
    return hook

def get_recent_generated_categories(limit=20):
    return load_rotation_state().get("recent_categories", [])[:limit]


# ================================================================
# SCRIPT BUILDERS
# ================================================================

def build_regular_script_raw():
    category = pick_category_rotated()
    bank = CONTENT[category]
    pacing = random.choices(["attack", "story", "cold"], weights=[0.60, 0.28, 0.12], k=1)[0]

    lines = [
        pick_hook(),
        pick_unique_rotated(bank["problem"]),
        pick_unique_rotated(bank["mirror"]),
        pick_unique_rotated(bank["consequence"]),
        pick_unique_rotated(bank["cta"]),
    ]

    lines = apply_retention_ending(lines)
    lines = rhythm_refine(lines)

    cover = pick_cover_rotated(bank["cover"])

    return Script(
        mode="regular",
        category=category,
        mood=bank["mood"],
        cover=cover,
        title=f"{cover} | INNER DISCIPLINE",
        pacing=pacing,
        lines=lines,
    )


def build_regular_script():
    script = build_regular_script_raw()
    return enforce_retention_quality(script)


def build_member_script():
    key = random.choice(list(MEMBER_CONTENT.keys()))
    bank = MEMBER_CONTENT[key]

    options = bank["lines"]
    full_options = [" | ".join(x) for x in options]
    selected_key = pick_unique_rotated(full_options)
    selected_index = full_options.index(selected_key) if selected_key in full_options else 0
    lines = list(options[selected_index])

    cover = pick_cover_rotated(bank["cover"])

    return Script(
        mode="member",
        category=key,
        mood=bank["mood"],
        cover=cover,
        title=f"{cover} | INNER DISCIPLINE",
        pacing=random.choice(["attack", "story"]),
        lines=lines,
    )


def build_day7_script():
    """
    Calm, serious Day 7 Challenge lane.
    Short 7-9 second style scripts.
    No spoken CTA. No hype.
    """
    bank = DAY7_CONTENT["day7_consistency"]

    script_options = bank["scripts"]
    full_options = [" | ".join(x) for x in script_options]
    selected_key = pick_unique_rotated(full_options)
    selected_index = full_options.index(selected_key) if selected_key in full_options else 0
    lines = list(script_options[selected_index])

    cover = pick_cover_rotated(bank["cover"])

    remember_rotation_item("recent_categories", "day7_consistency", 20)

    return Script(
        mode="day7",
        category="day7_consistency",
        mood=bank["mood"],
        cover=cover,
        title=f"{cover} | INNER DISCIPLINE DAY 7 CHALLENGE",
        pacing="cold",
        lines=lines,
    )


# ================================================================
# V31.2 SMART EXECUTION HELPERS
# ================================================================
SMART_COMPLETION_ENGINE_V31_2_MODE = True
V31_2_UPGRADES = "scene_tags_auto_pacing_hook_variation_clean_subtitle_timing"

SCENE_TAG_KEYWORDS_V31_2 = {
    "mirror": ["mirror", "face", "closeup", "dark", "alone", "room", "night", "shadow", "reflection", "eyes", "pressure"],
    "two_stage_payoff": ["walking", "rain", "street", "road", "stairs", "city", "night", "alone", "silhouette", "slow"],
    "consequence": ["broken", "empty", "dark", "rain", "road", "lonely", "damage", "shadow", "fog", "drift"],
}
SCRIPT_SCENE_TRIGGERS_V31_2 = {
    "mirror": ["you", "warning", "confused", "explaining", "felt", "saw", "knew", "pattern"],
    "road": ["tomorrow", "later", "time", "years", "cost", "arrives", "future"],
    "gym": ["proof", "standard", "discipline", "routine", "repeat", "pressure", "control"],
    "broken": ["crack", "damage", "weakness", "excuse", "regret", "loss", "drift"],
    "rain": ["hard", "nobody", "watching", "comfort", "quiet", "alone"],
}
MIRROR_HOOK_VARIANTS_V31_2 = {
    "YOU KNOW WHAT THIS IS.": ["YOU KNOW WHAT THIS IS.", "YOU SAW THIS COMING.", "YOU KNEW BEFORE IT HURT."],
    "YOU FELT THE SHIFT.": ["YOU FELT THE SHIFT.", "YOU NOTICED IT EARLY.", "THE SIGNAL WAS THERE."],
    "YOU KEEP LOWERING IT.": ["YOU KEEP LOWERING IT.", "YOU MADE THE STANDARD OPTIONAL."],
    "THE HARD PART STARTS HERE.": ["THE HARD PART STARTS HERE.", "THIS PART REVEALS YOU.", "THIS IS WHERE PEOPLE DRIFT."],
    "THE REAL PROBLEM IS QUIETER.": ["THE REAL PROBLEM IS QUIETER.", "THE REAL ISSUE IS QUIETER.", "THE PATTERN GOES DEEPER."],
    "THIS IS WHAT HAPPENS.": ["THIS IS WHAT HAPPENS.", "HERE IS WHAT CHANGED.", "THIS IS THE PATTERN."],
    "DELAY GETS EXPENSIVE.": ["DELAY GETS EXPENSIVE.", "WAITING COSTS MORE."],
    "SMALL WEAKNESS COMPOUNDS.": ["SMALL WEAKNESS COMPOUNDS.", "SMALL CHOICES ADD UP.", "WEAKNESS DOES NOT STAY SMALL."],
    "THE COST EVENTUALLY ARRIVES.": ["THE COST EVENTUALLY ARRIVES.", "THE RESULT CATCHES UP.", "THE PRICE SHOWS UP LATER."],
}

def scene_signature_v31_2(script):
    category=str(getattr(script,'category','')).lower(); cover=str(getattr(script,'cover','')).lower(); text=(category+' '+cover+' '+' '.join(getattr(script,'lines',[]))).lower()
    tags=set(SCENE_TAG_KEYWORDS_V31_2.get(category,[]))
    for tag,triggers in SCRIPT_SCENE_TRIGGERS_V31_2.items():
        if any(t in text for t in triggers): tags.add(tag)
    if any(x in text for x in ['tomorrow','later','time','cost']): tags.update(['road','walking','future'])
    if any(x in text for x in ['warning','felt','knew']): tags.update(['closeup','mirror','reflection','face'])
    if any(x in text for x in ['standard','proof','discipline']): tags.update(['gym','training','routine'])
    if any(x in text for x in ['nobody','watching','quiet']): tags.update(['alone','night','silhouette','rain'])
    if any(x in text for x in ['crack','damage','weakness']): tags.update(['broken','dark','empty','shadow'])
    return sorted(tags)

def score_background_v31_2(path, script):
    p=str(path).lower().replace('\\\\','/'); tags=scene_signature_v31_2(script); score=sum(5 for tag in tags if tag in p)
    category=str(getattr(script,'category','')).lower(); mood=str(getattr(script,'mood','')).lower()
    if mood and f'/{mood}/' in p: score += 12
    if category=='mirror':
        if '/dangerous/' in p: score += 8
        if '/broken/' in p: score += 5
    elif category=='two_stage_payoff':
        if '/broken/' in p: score += 10
        if '/dangerous/' in p: score += 4
    elif category=='consequence':
        if '/broken/' in p: score += 12
        if '/dangerous/' in p: score += 5
        if '/morning/' in p: score -= 3
    recent=load_state().get('recent_backgrounds_v31_2',[])
    if str(path) in recent[-6:]: score -= 50
    elif str(path) in recent[-14:]: score -= 18
    return score

def pick_best_background_v31_2(candidates, script):
    if not candidates: return None
    scored=sorted([(score_background_v31_2(p,script),p) for p in candidates], key=lambda x:x[0], reverse=True)
    best=scored[0][0]; shortlist=[p for s,p in scored if s>=best-4][:5] or [scored[0][1]]
    chosen=pick_unique_rotated([str(x) for x in shortlist], memory_key='recent_backgrounds_v31_2', max_recent=50)
    print('V31.2 SCENE TAGS:', scene_signature_v31_2(script)); print('V31.2 BACKGROUND CHOSEN:', chosen)
    return chosen

def vary_hook_v31_2(lines):
    if not lines: return lines
    first=str(lines[0]).strip(); variants=list(dict.fromkeys(MIRROR_HOOK_VARIANTS_V31_2.get(first, [])))
    if not variants: return lines
    out=list(lines); out[0]=pick_unique_rotated(variants, memory_key='recent_hook_variants_v31_2', max_recent=160)
    print('V31.2 HOOK VARIANT:', first, '=>', out[0])
    return out

def line_weight_v31_2(line):
    words=len(str(line).replace('.','').split()); return max(1.0,min(3.0,0.55+words*0.23))

def build_line_timings_v31_2(lines, min_total=12.0, max_total=15.0):
    clean = [str(x).strip() for x in lines if str(x).strip()]
    if not clean:
        return [], min_total
    weights = [line_weight_v31_2(x) for x in clean]
    weights[0] *= 1.20
    weights[-1] *= 1.30
    target = min(max_total, max(min_total, 13.5))
    total_weight = sum(weights)
    timings = []
    cursor = 0.0
    for line, weight in zip(clean, weights):
        dur = target * (weight / total_weight)
        start = cursor
        cursor += dur
        timings.append({
            "line": line,
            "start": round(start, 3),
            "end": round(cursor, 3),
            "duration": round(dur, 3),
        })
    if timings:
        timings[-1]["end"] = round(target, 3)
        timings[-1]["duration"] = round(target - timings[-1]["start"], 3)
    print("V31.2 LINE TIMINGS:", timings)
    print("V31.2 TARGET DURATION:", target)
    return timings, target

def apply_smart_pacing_v31_2(script):
    timings,total=build_line_timings_v31_2(getattr(script,'lines',[]), RETENTION_MIN_SECONDS, RETENTION_MAX_SECONDS)
    try:
        script.line_timings=timings; script.smart_duration=total; script.duration=total
    except Exception: pass
    return script

def active_line_v31_2(script,t):
    timings=getattr(script,'line_timings',None)
    if not timings:
        lines=getattr(script,'lines',[])
        if not lines: return ''
        idx=min(len(lines)-1,int((t/max(1,getattr(script,'smart_duration',RETENTION_MIN_SECONDS)))*len(lines)))
        return lines[idx]
    for item in timings:
        if item['start'] <= t < item['end']: return item['line']
    return timings[-1]['line'] if timings else ''

def subtitle_opacity_v31_2(script,t):
    timings=getattr(script,'line_timings',None)
    if not timings: return 1.0
    for item in timings:
        if item['start'] <= t < item['end']:
            local=t-item['start']; rem=item['end']-t; fade=0.22
            return max(0.0,min(1.0,local/fade,rem/fade))
    return 0.0

def merge_trailing_payoff_fragment(lines):
    """Join short dangling tails to the payoff sentence before them."""
    if len(lines) < 2:
        return lines
    tail = str(lines[-1]).strip()
    normalized_tail = clean_text(tail).lower().strip(" .!?")
    fragments = {
        "every time", "quietly", "for real", "not forever", "before it hurts",
        "at a time", "not before", "until it hurts", "then again",
    }
    if normalized_tail in fragments:
        previous = str(lines[-2]).strip().rstrip(".!?")
        if previous:
            tail = tail[:1].lower() + tail[1:]
            lines[-2] = previous + " " + tail
            lines.pop()
    return lines


def cohere_retention_script(lines):
    """Repair known dependent fragments before adapting a longer script to 12–15s."""
    source = [clean_text(line) for line in lines if clean_text(line)]
    result = []
    i = 0
    paired_repairs = {
        ("THE HARD PART STARTS HERE.", "Is not starting."): "THE HARD PART IS NOT STARTING.",
        ("THE REAL PROBLEM IS QUIETER.", "Is not motivation."): "THE REAL PROBLEM IS NOT MOTIVATION.",
        ("WHERE IT BREAKS.", "Is not the goal."): "WHERE IT BREAKS IS NOT AT THE GOAL.",
        ("THE PART YOU AVOID.", "Is the part that changes you."): "THE PART YOU AVOID IS THE PART THAT CHANGES YOU.",
        ("THE FIRST CRACK.", "Is not failure."): "THE FIRST CRACK IS NOT FAILURE.",
    }
    while i < len(source):
        if i + 1 < len(source):
            pair = (source[i], source[i + 1])
            if pair in paired_repairs:
                result.append(paired_repairs[pair])
                i += 2
                continue
        line = source[i]
        if line == "You keep protecting." and i + 1 < len(source) and source[i + 1] == "With excuses.":
            result.append("You keep protecting the routine with excuses.")
            i += 2
            continue
        if line == "Nobody has to see it." and i + 1 < len(source) and source[i + 1] == "For it to matter.":
            result.append("Nobody has to see it for it to matter.")
            i += 2
            continue
        if line == "Nobody has to clap." and i + 1 < len(source) and source[i + 1] == "For it to count.":
            result.append("Nobody has to clap for it to count.")
            i += 2
            continue
        if line == "The hardest part is continuing." and i + 1 < len(source) and source[i + 1] == "When nobody is watching.":
            merged = "The hardest part is continuing when nobody is watching."
            if i + 2 < len(source) and source[i + 2] == "And no mood is helping.":
                merged = "The hardest part is continuing when nobody is watching and no mood is helping."
                i += 1
            result.append(merged)
            i += 2
            continue
        if line == "YOU KEEP LOWERING IT." and i + 1 < len(source) and source[i + 1] == "With the same standard.":
            result.append("YOU KEEP LOWERING THE STANDARD.")
            i += 2
            continue
        if line == "One weak decision." and i + 1 < len(source) and source[i + 1] == "At a time.":
            result.append("One weak decision at a time.")
            i += 2
            continue
        if line == "At a time." and result:
            # Attach this dependent phrase to the immediately preceding thought,
            # including cases such as "One comfortable lie. At a time."
            previous = result.pop().strip().rstrip(".!?")
            result.append(previous + " at a time.")
            i += 1
            continue
        if line == "Most people avoid.":
            result.append("Most people avoid the standard.")
            i += 1
            continue
        if line == "That sound reasonable.":
            result.append("Those excuses sound reasonable.")
            i += 1
            continue
        if line == "But still cost you.":
            result.append("But they still cost you.")
            i += 1
            continue
        if line == "That creates all of it.":
            result.append("The standard creates all of it.")
            i += 1
            continue
        result.append(line)
        i += 1
    # Attach dependent clauses to the sentence that completes their meaning.
    dependent_prefixes = (
        "after ", "before ", "when ", "because ", "especially ",
        "for it ", "until ", "while ", "without ", "and no mood ",
    )
    i = 0
    while i < len(result) - 1:
        normalized = clean_text(result[i]).lower().strip(" .!?")
        if normalized.startswith(dependent_prefixes):
            left = result[i].strip().rstrip(".!?")
            right = result[i + 1].strip().rstrip(".!?")
            if right:
                result[i] = left + ", " + right[:1].lower() + right[1:] + "."
                result.pop(i + 1)
                continue
        i += 1

    # Fold short dangling tails into the sentence that gives them meaning.
    if len(result) >= 2 and clean_text(result[-1]).lower().strip(" .!?") in {
        "every time", "quietly", "for real", "not forever", "before it hurts",
        "at a time", "not before", "until it hurts", "then again",
    }:
        tail = result.pop().strip().rstrip(".!?").lower()
        result[-1] = result[-1].rstrip(".!?") + " " + tail + "."
    return result


def fit_inner_discipline_voice_lines(lines, max_words=21, max_lines=4, max_line_words=11):
    """Compress a retention script without collapsing every candidate into the same three lines.

    The old implementation repeatedly kept the hook plus the final two lines.
    That made different source candidates converge on identical spoken scripts,
    which then correctly triggered the originality gate. This selector keeps the
    hook and payoff but chooses the most informative middle lines under the
    narration budget.
    """
    selected = [str(line).strip() for line in lines if str(line).strip()]
    if len(selected) > max_lines:
        selected = [selected[0]] + selected[-(max_lines - 1):]

    if len(selected) < 3:
        raise ValueError("VOICE PACING REJECTED: script needs at least three complete lines.")

    hook = selected[0]
    payoff = selected[-1]
    middle = selected[1:-1]

    # Prefer complete, substantive middle thoughts. Short fragments are useful
    # only when they carry a clear tension word or concrete meaning.
    tension_terms = {
        "cost", "warning", "standard", "comfort", "habit", "routine", "identity",
        "pressure", "discipline", "truth", "proof", "result", "regret", "choice",
        "excuse", "delay", "control", "future", "consequence", "respect", "drift",
    }

    def middle_score(line):
        words = line.split()
        low = line.lower()
        score = 0.0
        if len(words) >= 4:
            score += 2.0
        if len(words) >= 6:
            score += 1.0
        score += min(3.0, sum(1.0 for term in tension_terms if term in low))
        # Reward language that adds information not already repeated by the hook
        # or payoff.
        anchor = set(clean_text(hook).lower().split()) | set(clean_text(payoff).lower().split())
        unique = [w for w in words if w.lower().strip(".,!?") not in anchor]
        score += min(2.0, len(unique) * 0.25)
        return score

    # Evaluate one- and two-middle-line combinations. This preserves more of
    # the source's psychological arc than blindly dropping the second line.
    candidates = []
    for i, line in enumerate(middle):
        combo = [hook, line, payoff]
        candidates.append(combo)
        for j in range(i + 1, len(middle)):
            combo4 = [hook, line, middle[j], payoff]
            candidates.append(combo4)

    valid = []
    for combo in candidates:
        word_count = sum(len(line.split()) for line in combo)
        if word_count > max_words or any(len(line.split()) > max_line_words for line in combo):
            continue
        # Reject standalone fragments that cannot carry the psychological arc.
        if any(len(line.split()) <= 2 for line in combo[1:-1]):
            continue
        score = sum(middle_score(line) for line in combo[1:-1])
        # Reward a four-line arc when it still fits the budget.
        if len(combo) == 4:
            score += 0.75
        valid.append((score, word_count, combo))

    if not valid:
        # Fall back to the strongest three-line candidate, but still enforce
        # the hard pacing limits.
        best_middle = max(middle, key=middle_score)
        combo = [hook, best_middle, payoff]
        if sum(len(line.split()) for line in combo) > max_words:
            raise ValueError(
                f"VOICE PACING REJECTED: no complete 3-line form fits the {max_words}-word limit."
            )
        if any(len(line.split()) > max_line_words for line in combo):
            raise ValueError(
                f"VOICE PACING REJECTED: a narration line exceeds {max_line_words} words."
            )
        valid = [(middle_score(best_middle), sum(len(line.split()) for line in combo), combo)]

    # Prefer the richest arc, then the version that uses more of the budget
    # without exceeding it. This avoids systematically producing the shortest
    # and most similar-looking scripts.
    valid.sort(key=lambda item: (item[0], item[1]), reverse=True)
    result = valid[0][2]

    if len(result) < 3 or len(result) > max_lines:
        raise ValueError("VOICE PACING REJECTED: invalid narration line count.")
    if any(len(line.split()) > max_line_words for line in result):
        raise ValueError(
            f"VOICE PACING REJECTED: a narration line exceeds {max_line_words} words."
        )
    word_count = sum(len(line.split()) for line in result)
    if word_count > max_words:
        raise ValueError(
            f"VOICE PACING REJECTED: {word_count} words exceeds the {max_words}-word limit."
        )
    return result


def build_retention_reel_script():
    """
    v31.2 SMART COMPLETION ENGINE.

    Same V31 strategy, smarter execution:
    - 50% Mirror
    - 30% Two-stage payoff
    - 20% Consequence
    - scene-tag background matching support
    - script-length-aware pacing
    - hook variation
    - clean subtitle timing support
    """
    categories = list(VIRAL_RETENTION_BANK.keys())
    weights_by_category = {"mirror": 0.50, "two_stage_payoff": 0.30, "consequence": 0.20}
    weights = [weights_by_category.get(c, 0.0) for c in categories]
    if sum(weights) <= 0:
        weights = [1 for _ in categories]
    preferred_category = random.choices(categories, weights=weights, k=1)[0]
    # Try the weighted category first, then other categories. A category running
    # short must not force a duplicate while fresh ideas exist elsewhere.
    remaining_categories = [c for c in categories if c != preferred_category]
    random.shuffle(remaining_categories)
    category_order = [preferred_category] + remaining_categories
    rotation = load_rotation_state()
    # Keep source-candidate and final spoken-script histories separate.
    # Comparing a long source against its shortened spoken form creates
    # false near-duplicate hits from containment scoring and prematurely
    # exhausts the candidate bank during consecutive generation.
    recent_scripts = rotation.get("recent_smart_scripts_v32", [])[:30]
    selected_key = None
    concept = "general"
    novelty_score = 1.0
    originality_error = None
    bank = None
    script_options = []
    for candidate_category in category_order:
        candidate_bank = VIRAL_RETENTION_BANK[candidate_category]
        candidate_options = candidate_bank["scripts"]
        candidate_keys = [
            " | ".join(x)
            for x in candidate_options
            if x and not is_swipe_risk_hook(x[0])
        ]
        if not candidate_keys:
            continue
        try:
            selected_key, concept, novelty_score, _ = select_novel_candidate(
                candidate_keys,
                recent_scripts=recent_scripts,
                recent_concepts=rotation.get("recent_smart_concepts_v32", [])[:4],
                max_similarity_threshold=0.42,
                concept_window=3,
                quality_fn=lambda candidate: (
                    retention_candidate_score(
                        candidate,
                        candidate_category,
                        PERFORMANCE_PROFILE_V33,
                    )
                    + (
                        performance_intelligence_v4.candidate_adjustment(
                            {
                                "topic": candidate_category,
                                "hook_family": hook_family(str(candidate).split("|")[0]),
                                "creative_angle": V4_REEL_BRIEF.get("emotional_angle"),
                                "visual": V4_REEL_BRIEF.get("visual_direction"),
                                "cta": V4_REEL_BRIEF.get("structure", {}).get("cta"),
                            },
                            PERFORMANCE_PROFILE_V4,
                        )
                        if V4_GENERATION_ENABLED else 0.0
                    )
                ),
            )
            category = candidate_category
            bank = candidate_bank
            script_options = candidate_options
            break
        except ValueError as exc:
            originality_error = exc
    if selected_key is None:
        raise ValueError(f"V33 SCRIPT RETENTION/ORIGINALITY BLOCKED GENERATION: {originality_error}")
    selected_index = script_keys_index = [" | ".join(x) for x in script_options].index(selected_key)
    print("V32 SCRIPT NOVELTY:", round(novelty_score, 3), "CATEGORY:", category)
    # Keep the complete source script until we have selected the short cut.
    # rhythm_refine() truncates to five lines and can discard the original payoff.
    lines = [
        clean_text(line) for line in script_options[selected_index]
        if clean_text(line) and not contains_banned_phrase(line)
    ]
    lines = cohere_retention_script(lines)
    source_payoff = lines[-1] if lines else ""
    lines = vary_hook_v31_2(lines)

    # Preserve the hook and a contiguous closing arc, but keep narration concise.
    # Four short lines / 21 words leave room for a deliberate voice and pauses.
    original_lines = [str(line).strip() for line in lines if str(line).strip()]
    try:
        lines = fit_inner_discipline_voice_lines(original_lines)
    except ValueError:
        # Mark this candidate within the current run so a bounded retry explores
        # a different script instead of selecting the same overlong candidate.
        remember_rotation_item("recent_smart_scripts_v32", line_key(selected_key), 30)
        raise

    v33_score = retention_candidate_score(lines, category, PERFORMANCE_PROFILE_V33)
    v33_hook_family = hook_family(lines[0] if lines else "")
    v4_generation_adjustment = (
        performance_intelligence_v4.candidate_adjustment(
            {
                "topic": category,
                "hook_family": v33_hook_family,
                "creative_angle": V4_REEL_BRIEF.get("emotional_angle"),
                "visual": V4_REEL_BRIEF.get("visual_direction"),
                "cta": V4_REEL_BRIEF.get("structure", {}).get("cta"),
            },
            PERFORMANCE_PROFILE_V4,
        )
        if V4_GENERATION_ENABLED else 0.0
    )
    print("V4 GENERATION ADJUSTMENT:", round(v4_generation_adjustment, 3))
    v33_opening_score = opening_score(lines)
    print("V33 RETENTION SCORE:", round(v33_score, 3))
    print("V33 OPENING SCORE:", round(v33_opening_score, 3))
    print("V33 HOOK FAMILY:", v33_hook_family)
    if v33_opening_score < OPENING_SCORE_MIN:
        remember_rotation_item("recent_smart_scripts_v32", line_key(selected_key), 30)
        raise ValueError(
            f"V33 OPENING SCORE TOO LOW: {v33_opening_score:.2f} < "
            f"{OPENING_SCORE_MIN:.2f}"
        )
    if v33_score < RETENTION_SCORE_MIN:
        # Remember this rejected source candidate in the in-run rotation state.
        # The next bounded retry must explore a different candidate instead of
        # selecting the same low-scoring script repeatedly. State is persisted
        # to GitHub only if a complete Reel is successfully generated.
        remember_rotation_item("recent_smart_scripts_v32", line_key(selected_key), 30)
        raise ValueError(
            f"V33 RETENTION SCORE TOO LOW: {v33_score:.2f} < "
            f"{RETENTION_SCORE_MIN:.2f}"
        )

    # Strict cover gate: prefer category-matched covers, then search the whole
    # approved pool. Never use the old rotation helper's duplicate fallback.
    rotation = load_rotation_state()
    recent_covers = rotation.get("recent_smart_covers_v32", [])[:28]
    final_script_text = " | ".join(lines)
    rotation = load_rotation_state()
    # Record the selected source candidate before validating its shortened,
    # spoken form. If the final form is rejected as a near-duplicate, the next
    # quality retry must not select this same source candidate again.
    remember_rotation_item("recent_smart_scripts_v32", line_key(selected_key), 30)
    assert_novel(
        final_script_text,
        rotation.get("recent_smart_final_scripts_v32", [])[:30],
        label="spoken script",
        threshold=0.42,
    )
    remember_rotation_item("recent_smart_final_scripts_v32", line_key(final_script_text), 30)
    if concept and concept != "general":
        remember_rotation_item("recent_smart_concepts_v32", concept, 12)
    cover = None
    cover_error = None
    for cover_pool in (bank["covers"], [
        item for cat in categories for item in VIRAL_RETENTION_BANK[cat]["covers"]
    ]):
        try:
            cover, cover_concept, cover_score, _ = select_novel_candidate(
                cover_pool,
                recent_scripts=recent_covers,
                max_similarity_threshold=0.35,
                concept_window=0,
            )
            break
        except ValueError as exc:
            cover_error = exc
    if cover is None:
        raise ValueError(f"V32 COVER ORIGINALITY BLOCKED GENERATION: {cover_error}")
    remember_rotation_item("recent_smart_covers_v32", line_key(cover), 28)
    remember_rotation_item("recent_categories", category, 220)
    print("V32.0 CATEGORY:", category)
    print("V32.0 COVER STYLE:", bank.get("cover_style", "default"))
    print("V32.0 COVER:", cover)
    print("V32.0 SCRIPT:", " | ".join(lines))
    script = Script(mode="smart_completion_engine_v31_2", category=category, mood=bank["mood"], cover=cover, title=f"{cover} | INNER DISCIPLINE", pacing="smart_cold", lines=lines)
    script.source_payoff = source_payoff
    script.v33_retention_score = v33_score
    script.v33_opening_score = v33_opening_score
    script.v33_hook_family = v33_hook_family
    script.v33_performance_samples = PERFORMANCE_PROFILE_V33.get("samples", 0)
    if not script.lines or script.lines[-1] != source_payoff:
        raise ValueError("V32 PAYOFF PRESERVATION FAILED: shortened script lost its original ending.")
    return apply_smart_pacing_v31_2(script)


def build_series_script():
    """
    v19 clean sequential challenge generator.
    No random jumps.
    No mixed reels.
    Uses series_state.json first.
    Starts at Day 2 only if no real state exists.
    """
    series_data = load_series_state()
    print("SERIES STATE SOURCE:", series_data.get("source", "unknown"))

    day = int(series_data.get("next_day", SERIES_START_DAY))

    if day < 1 or day > 30:
        day = SERIES_START_DAY

    episode = SERIES_EPISODES[day - 1]

    intro = pick_unique_rotated(SERIES_TASK_INTROS, memory_key="recent_series_intros", max_recent=10)
    standard_line = pick_unique_rotated(SERIES_STANDARD_LINES, memory_key="recent_series_standards", max_recent=10)
    done_line = pick_unique_rotated(SERIES_DONE_LINES, memory_key="recent_series_done_lines", max_recent=10)

    lines = [
        f"Day {episode['day']} of 30. {episode['title']}.",
        episode["pain"],
        f"{intro} {episode['task']}",
        standard_line,
        done_line,
    ]

    script = Script(
        mode="series",
        category="series",
        mood=episode["mood"],
        cover=f"DAY {episode['day']}",
        title=f"DAY {episode['day']}: {episode['title']} | INNER DISCIPLINE",
        pacing="attack",
        lines=lines,
        day=episode["day"],
        task=episode["task"],
    )

    advance_series_day(day)

    print("SERIES DAY SELECTED:", day)
    print("SERIES NEXT DAY SAVED:", load_series_state().get("next_day"))

    return script


def should_make_series():
    """
    v31: public reels do not use the Day system.
    """
    return False


def build_script():
    """
    v31.2 SMART COMPLETION ENGINE.

    Same V31 strategy, smarter execution:
    - scene-tag background matching
    - script-length-aware pacing
    - hook variation
    - clean subtitle timing
    - fullscreen no-border reels
    """
    return build_retention_reel_script()


def build_script_with_quality_retries(max_attempts=None):
    """
    Retry fresh script selection when post-processing causes a candidate to
    fall below the retention/originality gates. Failed candidates are not
    rendered and do not advance persisted rotation state.
    """
    attempts = max_attempts or RETENTION_SCRIPT_QUALITY_MAX_ATTEMPTS
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            candidate = build_script()
            print(f"V33 SCRIPT QUALITY PREFLIGHT PASSED (attempt {attempt}/{attempts})")
            return candidate
        except ValueError as exc:
            last_error = exc
            print(f"V33 SCRIPT CANDIDATE REJECTED (attempt {attempt}/{attempts}): {exc}")
    raise RuntimeError(
        "V33 SCRIPT QUALITY PREFLIGHT FAILED: no candidate survived "
        f"retention/originality checks after {attempts} attempts. Last error: {last_error}"
    )



def apply_v4_experiment_variant(script, background_path):
    """Apply one planned hook-family experiment only after actual V33 seed match.

    The control Reel has already passed the ordinary V33 script and TTS gates.
    This function independently re-runs originality, opening, retention,
    voice-pacing, and actual TTS gates on the proposed variant. A failed
    experiment falls back to the already-qualified control script.
    """
    if not V4_GENERATION_ENABLED:
        print("V4 EXPERIMENTS DISABLED: preserving ordinary V33 generation.")
        return script

    registry = safe_load_json(
        V4_EXPERIMENT_REGISTRY_FILE, {"schema_version": 1, "experiments": []}
    )

    try:
        actual = actual_v33_combination(
            getattr(script, "lines", []), background_path,
            classify_hook=hook_family,
            angle_from_script=originality_concept,
        )
    except ValueError as exc:
        print("V4 EXPERIMENT SKIPPED: actual V33 provenance incomplete:", exc)
        return script

    experiment = find_matching_planned_experiment(registry, actual, platform="facebook")
    if experiment is None:
        evidence = safe_load_json(V4_REEL_HOOK_EVIDENCE_FILE, {})
        registry, planned, plan_reason = plan_runtime_seed(
            registry, actual, evidence, run_id=str(RUN_ID), platform="facebook",
        )
        if planned is not None:
            experiment = find_matching_planned_experiment(
                registry, actual, platform="facebook"
            )
            print(
                "V4 RUNTIME SEED PLANNED FROM VERIFIED REEL EVIDENCE:",
                planned["experiment_id"],
                "hypothesis_family", planned["variant_value"],
                "control_family", actual["hook_family"],
            )
        else:
            print("V4 RUNTIME SEED NOT CREATED:", plan_reason)
    if experiment is None:
        print("V4 EXPERIMENT SKIPPED: no evidence-backed planned Reel experiment matches this actual V33 control.")
        return script

    current_lines = [str(line).strip() for line in script.lines]
    current_hook = current_lines[0]
    target_family = experiment.get("variant_value")
    if not target_family or target_family == actual["hook_family"]:
        print("V4 EXPERIMENT SKIPPED: planned hook-family target is invalid or unchanged.")
        return script
    tried = 0

    for target_family in (target_family,):
        hooks = candidate_hooks_for_family(
            VIRAL_RETENTION_BANK, target_family,
            classify_hook=hook_family,
            reject_hook=is_swipe_risk_hook,
            current_hook=current_hook,
            similarity_fn=originality_similarity,
        )
        for candidate_hook in hooks:
            if tried >= 3:
                break
            tried += 1
            registered = dict(experiment, variant_value=target_family)
            try:
                execution = build_hook_family_variant(
                    experiment=registered,
                    seed_combination=experiment["seed_combination"],
                    actual_combination=actual,
                    script_lines=current_lines,
                    candidate_hook=candidate_hook,
                    classify_hook=hook_family,
                )
                variant_lines = execution["variant_script_lines"]
                if is_swipe_risk_hook(variant_lines[0]):
                    raise ValueError("Variant hook failed V33 swipe-risk gate")
                if fit_inner_discipline_voice_lines(variant_lines) != variant_lines:
                    raise ValueError("Variant changed under V33 voice-pacing constraints")
                opening = opening_score(variant_lines)
                retention = retention_candidate_score(
                    variant_lines, getattr(script, "category", "general"),
                    PERFORMANCE_PROFILE_V33,
                )
                if opening < OPENING_SCORE_MIN:
                    raise ValueError(
                        f"V33 opening gate failed: {opening:.2f} < {OPENING_SCORE_MIN:.2f}"
                    )
                if retention < RETENTION_SCORE_MIN:
                    raise ValueError(
                        f"V33 retention gate failed: {retention:.2f} < {RETENTION_SCORE_MIN:.2f}"
                    )
                if originality_similarity(current_hook, candidate_hook) >= 0.42:
                    raise ValueError("Variant hook is too similar to the control hook")

                rotation = load_rotation_state()
                recent_scripts = list(rotation.get("recent_smart_final_scripts_v32", [])[:30])
                control_key = line_key(" | ".join(current_lines))
                recent_scripts = [item for item in recent_scripts if item != control_key]
                assert_novel(
                    " | ".join(variant_lines), recent_scripts,
                    label="V4 experiment variant script", threshold=0.42,
                )

                variant_angle = originality_concept(" | ".join(variant_lines))
                if variant_angle != actual["creative_angle"]:
                    raise ValueError(
                        "Variant changed the actual creative-angle dimension: "
                        f"{actual['creative_angle']} -> {variant_angle}"
                    )

                variant_script = copy.copy(script)
                variant_script.lines = list(variant_lines)
                variant_script.v33_hook_family = hook_family(variant_lines[0])
                variant_script.v33_opening_score = opening
                variant_script.v33_retention_score = retention
                variant_script.v33_creative_angle = variant_angle
                apply_smart_pacing_v31_2(variant_script)

                # The final gate is actual Edge TTS timing for the variant.
                temp_files = []
                cursor = 0.20
                gap = PACING.get(variant_script.pacing, {}).get("gap", 0.12)
                try:
                    for index, line in enumerate(variant_script.lines):
                        voice_path = os.path.join(
                            TEMP_DIR,
                            f"experiment_preflight_{RUN_ID}_{index}_{random.randint(1000,9999)}.mp3",
                        )
                        temp_files.append(voice_path)
                        generate_voice(line, voice_path, variant_script.pacing)
                        probe = AudioFileClip(voice_path)
                        duration = float(probe.duration)
                        probe.close()
                        cursor += duration + (gap if index < len(variant_script.lines) - 1 else 0.08)
                    if cursor > RETENTION_TTS_PREFLIGHT_MAX_SECONDS:
                        raise ValueError(
                            f"Variant actual TTS duration {cursor:.2f}s exceeds "
                            f"{RETENTION_TTS_PREFLIGHT_MAX_SECONDS:.2f}s"
                        )
                finally:
                    for voice_path in temp_files:
                        try:
                            if os.path.exists(voice_path):
                                os.remove(voice_path)
                        except OSError:
                            pass

                execution.update({
                    "status": "generated_quality_gates_passed",
                    "quality_gates_passed": True,
                    "eligible_for_publication": False,
                    "generation_mode": "local_only_not_published",
                    "quality_gate_evidence": {
                        "originality_passed": True,
                        "hook_family": variant_script.v33_hook_family,
                        "opening_score": opening,
                        "opening_threshold": OPENING_SCORE_MIN,
                        "retention_score": retention,
                        "retention_threshold": RETENTION_SCORE_MIN,
                        "voice_pacing_passed": True,
                        "actual_tts_duration_seconds": round(cursor, 3),
                        "actual_tts_limit_seconds": RETENTION_TTS_PREFLIGHT_MAX_SECONDS,
                        "background_asset": actual["visual"],
                        "actual_creative_angle": variant_angle,
                        "actual_spoken_cta": actual["cta"],
                    },
                    "actual_control_combination": dict(actual),
                    "actual_variant_combination": {
                        **dict(actual), "hook_family": variant_script.v33_hook_family,
                        "creative_angle": variant_angle,
                    },
                })
                variant_script.v4_experiment_execution = execution
                variant_script.v4_experiment_registry_snapshot = registry
                print(
                    "V4 CONTROLLED EXPERIMENT PASSED:",
                    experiment["experiment_id"],
                    "hook_family", actual["hook_family"], "->", target_family,
                )
                return variant_script
            except Exception as exc:
                # Experiment failure must never block a control Reel that has
                # already passed the ordinary V33 gates.
                print("V4 EXPERIMENT VARIANT REJECTED:", target_family, exc)
                continue
        if tried >= 3:
            break

    print("V4 EXPERIMENT SKIPPED: no candidate hook passed all V33 quality and TTS gates.")
    return script


# ================================================================
# BACKGROUNDS
# ================================================================

VIDEO_EXTENSIONS = ["*.mp4", "*.MP4", "*.mov", "*.MOV"]


def scan_video_files(folder):
    files = []
    for ext in VIDEO_EXTENSIONS:
        files.extend(glob.glob(os.path.join(folder, ext)))
    return sorted(list(set(files)))


def root_bg_files():
    files = []
    for pattern in ["bg*.mp4", "bg*.MP4", "bg*.mov", "bg*.MOV"]:
        files.extend(glob.glob(os.path.join(BASE_DIR, pattern)))
    return sorted(list(set(files)))


def get_background_pool(mood=None):
    """
    v15 global background pool.
    Scans every background folder so the engine rotates all 15-20 clips,
    instead of getting trapped inside one mood folder.
    """
    pool = []

    if os.path.isdir(BG_ROOT):
        for folder, _, _ in os.walk(BG_ROOT):
            pool.extend(scan_video_files(folder))

    pool.extend(root_bg_files())

    return sorted(list(set(pool)))


def folder_video_pool(folder_name):
    folder = os.path.join(BG_ROOT, folder_name)
    if not os.path.isdir(folder):
        return []
    return scan_video_files(folder)


def score_scene_folder(script, folder_name):
    """
    Scores how strongly the script matches a background folder.
    Higher score = better visual meaning match.
    """
    text = " ".join([
        str(script.mode),
        str(script.category),
        str(script.mood),
        str(script.cover),
        str(script.title),
        " ".join(script.lines),
        str(script.task),
    ]).lower()

    score = 0

    # Mood from the episode is the strongest signal.
    if script.mood == folder_name:
        score += 12

    # Series task/title keywords.
    for kw in SCENE_KEYWORDS.get(folder_name, []):
        if kw in text:
            score += 3

    # Extra specific rules for the 30-day sequence.
    if script.mode == "series":
        if any(x in text for x in ["snooze", "phone", "first hour", "wake", "alarm"]):
            if folder_name == "morning":
                score += 10

        if any(x in text for x in ["train", "stairs", "conditioning", "pressure", "craving", "body"]):
            if folder_name == "dangerous":
                score += 10

        if any(x in text for x in ["clean", "bed", "space", "reset", "fix", "work", "prepare"]):
            if folder_name == "rebuild":
                score += 10

        if any(x in text for x in ["journal", "truth", "mirror", "alone", "conversation", "avoid"]):
            if folder_name == "broken":
                score += 10

        if any(x in text for x in ["done", "challenge", "report back", "day "]):
            if folder_name == "challenge":
                score += 4

    return score


def choose_scene_folder(script):
    """
    Chooses the best folder based on what is being said.
    Not random. Meaning first, rotation second.
    """
    available_folders = []
    for folder in ["broken", "morning", "dangerous", "rebuild", "challenge", "generic"]:
        if folder_video_pool(folder):
            available_folders.append(folder)

    if not available_folders:
        return None, []

    scored = []
    for folder in available_folders:
        scored.append((score_scene_folder(script, folder), folder))

    scored.sort(reverse=True)
    best_score, best_folder = scored[0]

    if best_score <= 0 and "generic" in available_folders:
        best_folder = "generic"

    # Fallback chain keeps meaning close before going fully global.
    fallback_order = [best_folder]
    for folder in [script.mood, "challenge", "generic", "broken", "rebuild", "dangerous", "morning"]:
        if folder in available_folders and folder not in fallback_order:
            fallback_order.append(folder)

    print("SCENE FOLDER SCORES:", scored)
    print("SCENE SELECTED FOLDER:", best_folder)

    return best_folder, fallback_order


def choose_background_from_pool(pool, rotation_key):
    """
    Rotates inside the selected scene folder.

    Meaning match stays intact.
    The clip changes only inside the matching folder.
    """
    if not pool:
        return None

    pool_sorted = filter_decodable_videos(pool)
    if not pool_sorted:
        print("NO DECODABLE BACKGROUNDS IN ROTATION POOL:", rotation_key)
        return None
    data = load_rotation_state()
    cursor = data.get("background_cursor", {})
    recent_bg = data.get("recent_backgrounds", [])[:RECENT_BACKGROUND_BLOCK]

    start_index = int(cursor.get(rotation_key, 0)) % len(pool_sorted)
    chosen = None
    chosen_index = start_index

    for offset in range(len(pool_sorted)):
        idx = (start_index + offset) % len(pool_sorted)
        candidate = pool_sorted[idx]
        if candidate not in recent_bg:
            chosen = candidate
            chosen_index = idx
            break

    if chosen is None:
        chosen = pool_sorted[start_index]
        chosen_index = start_index

    cursor[rotation_key] = (chosen_index + 1) % len(pool_sorted)
    data["background_cursor"] = cursor

    if chosen in recent_bg:
        recent_bg.remove(chosen)
    recent_bg.insert(0, chosen)
    data["recent_backgrounds"] = recent_bg[:max(RECENT_BACKGROUND_BLOCK, 20)]

    save_rotation_state(data)

    print("BACKGROUND ROTATION KEY:", rotation_key)
    print("BACKGROUND ROTATION INDEX:", chosen_index)
    print("SELECTED BACKGROUND:", chosen)

    return chosen


def choose_background_for_script(script):
    """
    Scene-matched background selector.

    Step 1: read the script meaning.
    Step 2: choose the best matching folder.
    Step 3: rotate inside that folder.
    Step 4: only fallback if that folder is empty.

    This replaces blind/random background choice.
    """
    if not SCENE_MATCHING_ENABLED:
        return choose_background_rotated(script.mood)

    selected_folder, fallback_order = choose_scene_folder(script)

    print("REQUESTED MOOD:", script.mood)
    print("BACKGROUND FALLBACK ORDER:", fallback_order)

    for folder in fallback_order:
        pool = folder_video_pool(folder)
        if pool:
            print("BACKGROUND MATCHED FOLDER:", folder)
            print("MATCHED FOLDER POOL:", pool)
            chosen = choose_background_from_pool(pool, f"scene_{folder}")
            if chosen:
                return chosen

    # Last emergency fallback: all backgrounds.
    pool = get_background_pool(script.mood)
    print("BACKGROUND EMERGENCY GLOBAL POOL:", pool)
    chosen = choose_background_from_pool(pool, "scene_global")
    if chosen:
        return chosen

    raise Exception("No background videos found.")

def choose_background_rotated(mood=None):
    """
    v19 true background rotation.

    Uses the full background library across all folders.
    If GitHub state does not persist, GITHUB_RUN_NUMBER still rotates backgrounds.
    This prevents the engine from getting stuck on only 2 clips.
    """
    pool = filter_decodable_videos(get_background_pool(mood))

    print("BASE DIR:", BASE_DIR)
    print("BG ROOT:", BG_ROOT)
    print("REQUESTED MOOD:", mood)
    print("TOTAL BACKGROUNDS FOUND:", len(pool))
    print("BACKGROUND POOL FOUND:", pool)

    if not pool:
        raise Exception("No background videos found.")

    pool_sorted = sorted(pool)
    data = load_rotation_state()
    cursor = data.get("background_cursor", {})
    key = "global" if GLOBAL_BACKGROUND_ROTATION else (mood or "all")
    recent_bg = data.get("recent_backgrounds", [])[:RECENT_BACKGROUND_BLOCK]

    run_number_raw = os.getenv("GITHUB_RUN_NUMBER", "").strip()

    if BACKGROUND_RUN_NUMBER_ROTATION and run_number_raw.isdigit():
        source = "github_run_number"
        start_index = int(run_number_raw) % len(pool_sorted)
    else:
        source = "rotation_state_cursor"
        start_index = int(cursor.get(key, 0)) % len(pool_sorted)

    chosen = None
    chosen_index = start_index

    for offset in range(len(pool_sorted)):
        idx = (start_index + offset) % len(pool_sorted)
        candidate = pool_sorted[idx]
        if candidate not in recent_bg:
            chosen = candidate
            chosen_index = idx
            break

    if chosen is None:
        chosen = pool_sorted[start_index]
        chosen_index = start_index

    cursor[key] = (chosen_index + 1) % len(pool_sorted)
    data["background_cursor"] = cursor

    if chosen in recent_bg:
        recent_bg.remove(chosen)
    recent_bg.insert(0, chosen)
    data["recent_backgrounds"] = recent_bg[:max(RECENT_BACKGROUND_BLOCK, 20)]

    save_rotation_state(data)

    print("BACKGROUND ROTATION SOURCE:", source)
    print("BACKGROUND ROTATION KEY:", key)
    print("BACKGROUND ROTATION INDEX:", chosen_index)
    print("SELECTED BACKGROUND:", chosen)

    return chosen


# ================================================================
# EBOOK SCREENSHOTS
# ================================================================

IMAGE_EXTENSIONS = ["*.png", "*.jpg", "*.jpeg", "*.webp", "*.PNG", "*.JPG", "*.JPEG", "*.WEBP"]


def scan_image_files(folder):
    files = []
    for ext in IMAGE_EXTENSIONS:
        files.extend(glob.glob(os.path.join(folder, ext)))
    return sorted(list(set(files)))


def get_ebook_screenshot_pool():
    pool = []
    if os.path.isdir(EBOOK_ROOT):
        for sub in ["quotes", "trackers", "rules", "phases", "generic"]:
            folder = os.path.join(EBOOK_ROOT, sub)
            if os.path.isdir(folder):
                pool.extend(scan_image_files(folder))
        if not pool:
            for folder, _, _ in os.walk(EBOOK_ROOT):
                pool.extend(scan_image_files(folder))
    return sorted(list(set(pool)))


def choose_ebook_screenshot():
    pool = get_ebook_screenshot_pool()
    return random.choice(pool) if pool else None


def should_use_ebook_bait(script):
    """
    v31: no ebook overlays in public growth reels.
    """
    return False


def prepare_ebook_overlay(image_path):
    if not image_path or not os.path.exists(image_path):
        return None

    try:
        img = Image.open(image_path).convert("RGB")
        max_w = int(W * 0.72)
        max_h = int(H * 0.52)
        ratio = img.width / max(1, img.height)

        if ratio > max_w / max_h:
            new_w = max_w
            new_h = int(max_w / ratio)
        else:
            new_h = max_h
            new_w = int(max_h * ratio)

        img = img.resize((new_w, new_h), Image.LANCZOS)
        img_rgba = img.convert("RGBA").rotate(-3, expand=True, resample=Image.BICUBIC)

        canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        shadow = Image.new("RGBA", img_rgba.size, (0, 0, 0, 135))

        x = (W - img_rgba.width) // 2
        y = int(H * 0.19)
        canvas.paste(shadow, (x + 18, y + 18), shadow)
        canvas.paste(img_rgba, (x, y), img_rgba)

        draw = ImageDraw.Draw(canvas)
        label_font = load_font(48)
        label = "MEMBERS ONLY"
        tw = draw.textlength(label, font=label_font)
        lx = int((W - tw) / 2)
        ly = int(H * 0.735)
        draw.text((lx + 3, ly + 4), label, font=label_font, fill=(0, 0, 0, 220))
        draw.text((lx, ly), label, font=label_font, fill=ORANGE + (255,), stroke_width=4, stroke_fill=(0, 0, 0, 255))

        return np.array(canvas.convert("RGB"))
    except Exception as e:
        print(f"Ebook overlay failed: {e}")
        return None


# ================================================================
# TTS
# ================================================================

async def tts_async(text, filename, rate, pitch):
    communicate = edge_tts.Communicate(clean_text(text), VOICE, rate=rate, pitch=pitch, volume=VOLUME)
    await communicate.save(filename)


def generate_voice(text, filename, pacing):
    """Use the configured male Edge voice, then a male Edge fallback voice."""
    mode = PACING.get(pacing, PACING.get('cold', list(PACING.values())[0]))
    last_error = None
    voices_to_try = [VOICE]
    # Keep the INNER Discipline narration masculine even when the primary
    # Edge voice endpoint temporarily fails. Google gTTS has no voice selector
    # and may return a female-sounding voice, so it is intentionally not used.
    male_fallback = "en-US-ChristopherNeural"
    if male_fallback.lower() != VOICE.lower():
        voices_to_try.append(male_fallback)

    for voice_index, voice_name in enumerate(voices_to_try):
        for attempt in range(2):
            try:
                if os.path.exists(filename):
                    os.remove(filename)
                communicate = edge_tts.Communicate(
                    clean_text(text), voice_name,
                    rate=mode["rate"], pitch=mode["pitch"], volume=VOLUME
                )
                asyncio.run(communicate.save(filename))
                if os.path.isfile(filename) and os.path.getsize(filename) > 0:
                    print(f"VOICE SUCCESS: {voice_name}")
                    return
                raise RuntimeError("Edge TTS did not create a non-empty audio file")
            except Exception as exc:
                last_error = exc
                print(
                    f"EDGE TTS voice {voice_name}, attempt {attempt + 1}/2 "
                    f"failed: {exc}"
                )
                try:
                    if os.path.exists(filename):
                        os.remove(filename)
                except OSError:
                    pass
                if attempt == 0:
                    time.sleep(1.5)

    raise RuntimeError(
        f"Male voice generation failed for all configured Edge TTS voices. "
        f"Last error: {last_error}"
    )

# ================================================================
# TEXT RENDERING
# ================================================================

HOT_WORDS = {
    "WEAK", "WEAKNESS", "DISCIPLINE", "STANDARD", "STANDARDS", "RESET", "LOCKED",
    "ALONE", "QUIT", "DRIFT", "MAN", "MORNING", "SNOOZE", "NOW", "TODAY",
    "DONE", "DAY", "NO", "STOP", "HARD", "COMFORT", "CONTROL", "ACCOUNTABILITY",
    "CONSEQUENCE", "FUTURE", "MEMBERS", "MANUAL", "PRIVATE", "JOIN",
}

DANGER_WORDS = {
    "WEAK", "WEAKNESS", "FAIL", "FAILED", "QUIT", "QUITTING", "EXCUSE", "EXCUSES",
    "WASTING", "DRIFT", "COMFORT", "BETRAYAL",
}


def load_font(size):
    if not os.path.exists(FONT_PATH):
        raise FileNotFoundError("Missing Anton-Regular.ttf in repo root.")
    return ImageFont.truetype(FONT_PATH, size)


def wrap_words(draw, text, font, max_width):
    words = clean_text(text).upper().split()
    lines = []
    current = []
    for word in words:
        test = " ".join(current + [word])
        if draw.textlength(test, font=font) <= max_width:
            current.append(word)
        else:
            if current:
                lines.append(current)
            current = [word]
    if current:
        lines.append(current)
    return lines


def draw_multiline(draw, lines, font, center_y, style="normal"):
    line_gap = int(font.size * 0.20)
    total_h = len(lines) * font.size + max(0, len(lines) - 1) * line_gap
    y0 = int(center_y - total_h / 2)
    first_word_done = False

    for li, words in enumerate(lines):
        widths = [draw.textlength(w, font=font) for w in words]
        space = draw.textlength(" ", font=font)
        line_w = sum(widths) + max(0, len(words) - 1) * space
        x = int((W - line_w) / 2)
        y = y0 + li * (font.size + line_gap)

        for wi, word in enumerate(words):
            raw = word.strip(".,?!:;\"'").upper()

            if style == "cover":
                color = ORANGE if wi == 0 else WHITE
            elif raw in DANGER_WORDS:
                color = RED
            elif raw in HOT_WORDS:
                color = ORANGE
            elif not first_word_done:
                color = ORANGE
                first_word_done = True
            else:
                color = WHITE

            draw.text((x + 5, y + 6), word, font=font, fill=(0, 0, 0), stroke_width=8, stroke_fill=(0, 0, 0))
            draw.text((x, y), word, font=font, fill=color, stroke_width=7, stroke_fill=BLACK)
            x += int(widths[wi] + space)


def make_text_frame(text, level="normal"):
    img = Image.new("RGB", (W, H), BLACK)
    draw = ImageDraw.Draw(img)
    wc = len(clean_text(text).split())

    if level == "cover":
        font_size = 170 if wc <= 2 else 132
        y = H * 0.53
    elif level == "hook":
        font_size = 132 if wc <= 5 else 108
        y = H * TEXT_HOOK_Y
    elif wc <= 2:
        font_size = 140
        y = H * TEXT_CENTER_Y
    elif wc <= 5:
        font_size = 110
        y = H * TEXT_CENTER_Y
    else:
        font_size = 88
        y = H * TEXT_CENTER_Y

    font = load_font(font_size)
    lines = wrap_words(draw, text, font, TEXT_MAX_WIDTH)
    draw_multiline(draw, lines, font, y, style="cover" if level == "cover" else "normal")
    return np.array(img)


def make_logo_frame():
    if not os.path.exists(LOGO_PATH):
        return None

    logo = Image.open(LOGO_PATH).convert("RGBA")
    aspect = logo.height / max(1, logo.width)
    new_w = LOGO_SIZE
    new_h = int(LOGO_SIZE * aspect)
    logo = logo.resize((new_w, new_h), Image.LANCZOS)

    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    x = (W - new_w) // 2
    y = H - new_h - LOGO_BOTTOM_MARGIN
    canvas.paste(logo, (x, y), logo)

    bg = Image.new("RGB", (W, H), BLACK)
    bg.paste(canvas.convert("RGB"), (0, 0), canvas.split()[3])
    return np.array(bg)


# ================================================================
# VISUAL FX
# ================================================================

def prepare_background(video_path, duration):
    bg = VideoFileClip(video_path)
    # CINEMATIC ENGINE V1: inspect real source frames before any crop, grade or render.
    # A failed source is rejected; the publishing pipeline must never receive it.
    try:
        sample_times = np.linspace(0.08, max(0.08, bg.duration - 0.08), 5)
        source_frames = [
            bg.get_frame(float(min(max(t, 0.0), max(0.0, bg.duration - 0.01))))
            for t in sample_times
        ]
        inspection = inspect_frames(source_frames)
        print(
            "CINEMATIC SOURCE GATE:",
            "PASS" if inspection["passed"] else "REJECT",
            "SCORE:", inspection["score"],
            "SAMPLES:", inspection["sample_count"],
            "REASON:", inspection["reason"],
        )
        if not inspection["passed"]:
            raise RuntimeError(
                "CINEMATIC SOURCE GATE FAILED: refusing to render or publish "
                "footage that does not meet the technical visual-quality floor."
            )
    except Exception:
        bg.close()
        raise

    ratio = bg.w / bg.h
    target = W / H

    if ratio > target:
        bg = bg.resize(height=H)
    else:
        bg = bg.resize(width=W)

    bg = bg.crop(x_center=bg.w / 2, y_center=bg.h / 2, width=W, height=H)

    if bg.duration < duration:
        bg = vfx.loop(bg, duration=duration)

    max_start = max(0, bg.duration - duration - 0.1)
    start = random.uniform(0, max_start) if max_start > 1 else 0
    return bg.subclip(start, start + duration)


def make_vignette():
    y = np.linspace(0, 1, H).reshape(H, 1)
    x = np.linspace(-1, 1, W).reshape(1, W)
    radial = 1 - 0.42 * np.clip((x ** 2 + (y - 0.45) ** 2), 0, 1)
    top = np.ones((H, W), dtype=np.float32)
    top[: int(H * 0.40), :] *= np.linspace(0.44, 1.0, int(H * 0.40)).reshape(-1, 1)
    bottom = np.ones((H, W), dtype=np.float32)
    bottom[int(H * 0.76):, :] *= np.linspace(1.0, 0.70, H - int(H * 0.76)).reshape(-1, 1)
    return np.clip(radial * top * bottom, 0.32, 1.0).astype(np.float32)


def apply_cinematic_grade(frame):
    # One consistent INNER Discipline film treatment on every rendered frame.
    return cinematic_grade(
        frame,
        contrast=CINEMATIC_CONTRAST,
        brightness=CINEMATIC_BRIGHTNESS,
        saturation=CINEMATIC_SATURATION,
        highlight_cap=CINEMATIC_HIGHLIGHT_CAP,
        shadow_lift=CINEMATIC_SHADOW_LIFT,
    )


def add_film_grain(frame, t):
    rng = np.random.default_rng(int(t * 1000) % 100000)
    grain = rng.normal(0, 2.1, frame.shape).astype(np.float32)
    return np.clip(frame.astype(np.float32) + grain, 0, 255).astype(np.uint8)


def composite_rgb(base, overlay, opacity=1.0, offset_y=0, scale=1.0):
    if scale != 1.0:
        pil = Image.fromarray(overlay)
        nw = max(1, int(W * scale))
        nh = max(1, int(H * scale))
        pil = pil.resize((nw, nh), Image.LANCZOS)
        canvas = Image.new("RGB", (W, H), BLACK)
        x = (W - nw) // 2
        y = (H - nh) // 2 + int(offset_y)
        canvas.paste(pil, (x, y))
        overlay = np.array(canvas)
    elif offset_y != 0:
        overlay = np.roll(overlay, int(offset_y), axis=0)

    mask = np.any(overlay > 18, axis=2)
    if not np.any(mask):
        return base

    b = base.astype(np.float32)
    o = overlay.astype(np.float32)
    b[mask] = b[mask] * (1 - opacity) + o[mask] * opacity
    return np.clip(b, 0, 255).astype(np.uint8)


def subtitle_animation_values(t, start, end, event_type):
    local = t - start
    fd_in = 0.18 if event_type in ["cover", "impact"] else 0.16
    fd_out = 0.10

    if local < fd_in:
        alpha = local / fd_in
    elif end - t < fd_out:
        alpha = (end - t) / fd_out
    else:
        alpha = 1.0

    alpha = float(np.clip(alpha, 0.0, 1.0))
    scale = 1.0 + (0.025 * (1 - local / 0.18)) if local < 0.18 else 1.0
    offset_y = 10 * (1 - local / 0.22) if local < 0.22 else 0
    return alpha, offset_y, scale


# ================================================================
# TIMELINE
# ================================================================

def split_chunks(text, chunk_size):
    words = clean_text(text).split()
    chunks = []
    for i in range(0, len(words), chunk_size):
        chunk = " ".join(words[i:i + chunk_size]).strip()
        if chunk:
            chunks.append(chunk)
    return chunks if chunks else [text]


def make_text_events(script, voice_data, duration):
    events = []
    cover_end = min(0.78, duration)

    events.append({
        "frame": make_text_frame(script.cover, "cover"),
        "start": 0.01,
        "end": cover_end,
        "type": "cover",
    })

    last_end = cover_end + 0.08
    gap_between_texts = 0.035
    fade_tail = 0.055

    for i, item in enumerate(voice_data):
        chunks = split_chunks(item["line"], item["chunk_size"])
        chunk_dur = item["duration"] / max(1, len(chunks))

        for j, chunk in enumerate(chunks):
            natural_start = item["start"] + j * chunk_dur
            natural_end = item["start"] + (j + 1) * chunk_dur + fade_tail
            start = max(natural_start, last_end + gap_between_texts)
            end = min(natural_end, duration)

            if end - start < 0.16:
                continue

            raw = chunk.upper()
            event_type = "impact" if any(w in raw for w in ["WEAK", "FAIL", "NO ", "STOP", "KILL", "QUIT", "DAY", "JOIN"]) else "text"
            level = "hook" if i == 0 and j == 0 else "normal"

            events.append({
                "frame": make_text_frame(chunk, level),
                "start": start,
                "end": end,
                "type": event_type,
            })
            last_end = end

    return events


# ================================================================
# AUDIO DUCKING
# ================================================================

def build_music_duck_segments(duration, voice_data):
    duck_windows = []

    for item in voice_data:
        line = item.get("line", "")
        start = float(item.get("start", 0))
        end = start + float(item.get("duration", 0))
        raw = line.upper()

        is_impact = any(word in raw for word in [
            "WEAK", "WEAKNESS", "QUIT", "LOWER STANDARDS", "DONE", "LINK IN BIO",
            "COMMENT", "STANDARD", "DISCIPLINE", "DAY ", "STOP", "KILL",
            "JOIN", "MEMBERS", "MANUAL", "ACCOUNTABILITY"
        ])

        if is_impact:
            duck_windows.append((max(0, start - 0.05), min(duration, end + 0.08)))

    if not duck_windows:
        return [(0, duration, MUSIC_BASE_VOLUME)]

    duck_windows.sort()
    merged = []
    for s, e in duck_windows:
        if not merged or s > merged[-1][1]:
            merged.append([s, e])
        else:
            merged[-1][1] = max(merged[-1][1], e)

    segments = []
    cursor = 0.0
    for s, e in merged:
        if s > cursor:
            segments.append((cursor, s, MUSIC_BASE_VOLUME))
        segments.append((s, e, MUSIC_DUCK_VOLUME))
        cursor = e

    if cursor < duration:
        segments.append((cursor, duration, MUSIC_BASE_VOLUME))

    return segments


def build_ducked_music(music_path, duration, voice_data):
    music = AudioFileClip(music_path)
    music = afx.audio_loop(music, duration=duration)
    music = music.audio_fadein(0.55).audio_fadeout(0.75)

    clips = []
    for s, e, vol in build_music_duck_segments(duration, voice_data):
        if e <= s:
            continue
        clips.append(music.subclip(s, e).volumex(vol).set_start(s))

    return CompositeAudioClip(clips)


# ================================================================
# COVER
# ================================================================

def make_cinematic_cover_background(bg_path):
    try:
        clip = VideoFileClip(bg_path)
        t = min(max(0.15, clip.duration * 0.28), max(0, clip.duration - 0.10))
        frame = clip.get_frame(t).astype(np.uint8)
        clip.close()

        img = Image.fromarray(frame).convert("RGB")
        ratio = img.width / img.height
        target = W / H

        if ratio > target:
            img = img.resize((int(H * ratio), H), Image.LANCZOS)
        else:
            img = img.resize((W, int(W / ratio)), Image.LANCZOS)

        left = (img.width - W) // 2
        top = (img.height - H) // 2
        img = img.crop((left, top, left + W, top + H))

        small = img.resize((max(1, W // COVER_BLUR_RADIUS), max(1, H // COVER_BLUR_RADIUS)), Image.BILINEAR)
        img = small.resize((W, H), Image.BICUBIC)

        arr = np.array(img).astype(np.float32)
        arr = (arr - 128) * 1.12 + 128
        arr *= COVER_DARKEN
        arr = np.clip(arr, 0, 255).astype(np.uint8)

        return Image.fromarray(arr).convert("RGB")
    except Exception as e:
        print(f"Cover background failed, using black fallback: {e}")
        return Image.new("RGB", (W, H), BLACK)


def draw_cover_text_on_image(img, cover_text):
    img_rgba = img.convert("RGBA")
    band = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    band_draw = ImageDraw.Draw(band)
    band_draw.rectangle((0, int(H * 0.34), W, int(H * 0.70)), fill=(0, 0, 0, 92))
    img_rgba.alpha_composite(band)

    draw = ImageDraw.Draw(img_rgba)
    wc = len(clean_text(cover_text).split())
    font = load_font(178 if wc <= 2 else 136)
    lines = wrap_words(draw, cover_text, font, 940)

    line_gap = int(font.size * 0.20)
    total_h = len(lines) * font.size + max(0, len(lines) - 1) * line_gap
    y0 = int(H * 0.53 - total_h / 2)

    for li, words in enumerate(lines):
        widths = [draw.textlength(w, font=font) for w in words]
        space = draw.textlength(" ", font=font)
        line_w = sum(widths) + max(0, len(words) - 1) * space
        x = int((W - line_w) / 2)
        y = y0 + li * (font.size + line_gap)

        for wi, word in enumerate(words):
            raw = word.strip(".,?!:;\"'").upper()
            color = RED if raw in DANGER_WORDS else (ORANGE if wi == 0 else WHITE)

            draw.text((x + 5, y + 6), word, font=font, fill=(0, 0, 0, 210))
            draw.text((x, y), word, font=font, fill=color + (255,), stroke_width=8, stroke_fill=(0, 0, 0, 255))
            x += int(widths[wi] + space)

    if os.path.exists(LOGO_PATH):
        logo = Image.open(LOGO_PATH).convert("RGBA")
        aspect = logo.height / max(1, logo.width)
        new_w = COVER_LOGO_SIZE
        new_h = int(COVER_LOGO_SIZE * aspect)
        logo = logo.resize((new_w, new_h), Image.LANCZOS)
        logo.putalpha(150)
        img_rgba.paste(logo, ((W - new_w) // 2, H - new_h - LOGO_BOTTOM_MARGIN), logo)

    return img_rgba.convert("RGB")


def export_cover(script, out_path, bg_path=None):
    base = os.path.splitext(out_path)[0]
    out = f"{base}_cover.png"
    img = make_cinematic_cover_background(bg_path) if bg_path else Image.new("RGB", (W, H), BLACK)
    img = draw_cover_text_on_image(img, script.cover)
    img.save(out, quality=95)
    return out


# ================================================================
# METADATA
# ================================================================

def choose_caption_type_v25(script):
    category = str(getattr(script, "category", "")).lower()
    cover = str(getattr(script, "cover", "")).lower()
    joined = " ".join(getattr(script, "lines", [])).lower()
    text = " ".join([category, cover, joined])

    if "promo" in category or "accountability" in text or "room" in text:
        return "soft_promo"
    if any(x in text for x in ["years", "time", "potential", "regret", "old enough"]):
        return "regret"
    if any(x in text for x in ["cost", "damage", "charge", "interest", "consequence", "worse"]):
        return "consequence"
    if any(x in text for x in ["standard", "identity", "private", "habit", "routine"]):
        return "identity"
    if any(x in text for x in ["structure", "rules", "systems", "negotiation", "motivation"]):
        return "structure"
    if any(x in text for x in ["be honest", "you know", "this is you", "stop lying"]):
        return "accountability"
    return random.choice(["reflection", "identity", "consequence", "structure", "community"])


def build_caption_v25(script):
    caption_type = choose_caption_type_v25(script)
    caption_pool = CAPTION_BANK_V25.get(caption_type, CAPTION_BANK_V25["reflection"])

    caption = pick_unique_rotated(caption_pool, memory_key="recent_captions_v25", max_recent=80)
    hashtags = pick_unique_rotated(HASHTAG_PACKS_V25, memory_key="recent_hashtags_v25", max_recent=20)

    print("CAPTION TYPE:", caption_type)
    print("CAPTION:", caption.replace("\n", " / "))
    print("HASHTAGS:", hashtags)

    return caption + "\n\n" + hashtags


def choose_caption_type_v26(script):
    text = " ".join([
        str(getattr(script, "category", "")),
        str(getattr(script, "cover", "")),
        " ".join(getattr(script, "lines", [])),
    ]).lower()

    if any(x in text for x in ["cost", "price", "bill", "interest", "excuse", "comfort", "compound"]):
        return "consequence"
    if any(x in text for x in ["years", "time", "potential", "regret", "later"]):
        return "regret"
    if any(x in text for x in ["structure", "rules", "systems", "negotiate", "motivation", "mood"]):
        return "structure"
    if any(x in text for x in ["discipline", "standard", "routine", "habits", "identity", "proof"]):
        return "identity"
    return random.choice(["identity", "consequence", "structure", "community"])


def build_caption_v26(script):
    """
    Meta-aligned caption engine:
    short, relevant, no engagement bait, under 10 hashtags.
    """
    caption_type = choose_caption_type_v26(script)
    caption_pool = CAPTION_BANK_V26.get(caption_type, CAPTION_BANK_V26["identity"])

    caption = pick_unique_rotated(
        caption_pool,
        memory_key="recent_captions_v26",
        max_recent=100,
    )

    hashtags = pick_unique_rotated(
        HASHTAG_PACKS_V26,
        memory_key="recent_hashtags_v26",
        max_recent=30,
    )

    print("CAPTION TYPE V26:", caption_type)
    print("CAPTION V26:", caption)
    print("HASHTAGS V26:", hashtags)

    return caption + "\n\n" + hashtags


CAPTION_BANK_V27 = {
    "identity": [
        "Identity is built in private before it is seen in public.",
        "Your standards are not what you say. They are what you repeat.",
        "The routine tells the truth before the result arrives.",
        "Discipline is not a mood. It is a standard.",
    ],
    "consequence": [
        "Weak choices feel small until they compound.",
        "Comfort is never free. The cost arrives later.",
        "The bill for avoided discipline always comes.",
        "Small excuses become expensive when repeated.",
    ],
    "standards": [
        "Raise the standard before you chase the result.",
        "A standard that changes with mood is not a standard.",
        "Rules protect you from your weakest mood.",
        "No negotiation. Decide once. Repeat daily.",
    ],
    "accountability": [
        "Look at the pattern. That is where the truth is.",
        "Accountability begins where the excuse ends.",
        "Your private habits eventually become public results.",
        "Stop explaining the pattern. Correct it.",
    ],
    "self_control": [
        "Control starts with the first small choice.",
        "The urge passes. The choice remains.",
        "Protect your attention. It is training your life.",
        "Self-control is quiet proof.",
    ],
    "habits": [
        "Habits vote daily. Your future counts them.",
        "What you repeat becomes what you trust.",
        "The routine wins when the standard is weak.",
        "Small habits decide more than big speeches.",
    ],
    "masculinity": [
        "Keep your word. Especially to yourself.",
        "Be reliable when pressure arrives.",
        "Quiet strength does not need applause.",
        "A serious man protects his standard.",
    ],
}

HASHTAG_PACKS_V27 = [
    "#discipline #selfdiscipline #consistency #innerdiscipline #mentalstrength",
    "#discipline #habits #standards #selfcontrol #growth",
    "#discipline #routine #focus #mindset #selfrespect",
    "#innerdiscipline #consistency #selfmastery #habits #growthmindset",
    "#discipline #accountability #mentalcontrol #standards #focus",
    "#selfcontrol #discipline #mensmindset #consistency #growth",
]

def choose_caption_type_v27(script):
    category = str(getattr(script, "category", "")).lower()
    text = " ".join([
        category,
        str(getattr(script, "cover", "")),
        " ".join(getattr(script, "lines", [])),
    ]).lower()

    if category in CAPTION_BANK_V27:
        return category
    if any(x in text for x in ["cost", "bill", "interest", "comfort", "damage", "years"]):
        return "consequence"
    if any(x in text for x in ["standard", "rules", "negotiation", "structure"]):
        return "standards"
    if any(x in text for x in ["pattern", "honest", "excuse", "accountability"]):
        return "accountability"
    if any(x in text for x in ["control", "urge", "attention", "inputs"]):
        return "self_control"
    if any(x in text for x in ["habit", "routine", "repeat"]):
        return "habits"
    if any(x in text for x in ["man", "men", "word", "reliable"]):
        return "masculinity"
    return "identity"


def build_caption_v27(script):
    caption_type = choose_caption_type_v27(script)
    caption_pool = CAPTION_BANK_V27.get(caption_type, CAPTION_BANK_V27["identity"])
    caption = pick_unique_rotated(caption_pool, memory_key="recent_captions_v27", max_recent=120)
    hashtags = pick_unique_rotated(HASHTAG_PACKS_V27, memory_key="recent_hashtags_v27", max_recent=40)

    print("CAPTION TYPE V27:", caption_type)
    print("CAPTION V27:", caption)
    print("HASHTAGS V27:", hashtags)

    return caption + "\n\n" + hashtags


CAPTION_BANK_V28 = {
    "identity": ["The pattern tells the truth.", "Your routine is already voting.", "Identity is built when nobody is watching.", "What you repeat becomes proof.", "Private choices become public results."],
    "identity_open_loop": ["The drift starts quietly.", "The promise was not the hard part.", "The old pattern always leaves clues.", "The routine tells you before the result does.", "You usually notice it before anyone else does."],
    "consequence": ["Nothing stays small when repeated.", "The cost usually arrives later.", "Weak choices compound quietly.", "Time keeps score."],
    "standards": ["Standards create outcomes.", "A moving standard cannot build a stable life.", "Decide once. Repeat daily.", "Your mood cannot own your standard."],
    "accountability": ["Look at the pattern.", "Excuses lose power when the pattern is exposed.", "Correct the routine before it becomes identity.", "Accountability begins where hiding ends."],
    "habits": ["Habits vote daily.", "The routine wins when the standard is weak.", "What you repeat becomes what you trust."],
    "self_control": ["The urge passes. The choice stays.", "Protect your attention.", "Control begins before the result."],
    "masculinity": ["Keep your word. Especially to yourself.", "Quiet strength does not need applause.", "A serious man protects his standard."],
}

HASHTAG_PACKS_V28 = [
    "#discipline #selfdiscipline #consistency #innerdiscipline #mentalstrength",
    "#discipline #habits #standards #selfcontrol #growth",
    "#discipline #routine #focus #mindset #selfrespect",
    "#innerdiscipline #consistency #selfmastery #habits #growthmindset",
    "#discipline #accountability #mentalcontrol #standards #focus",
]

def choose_caption_type_v28(script):
    category = str(getattr(script, "category", "")).lower()
    if category in CAPTION_BANK_V28:
        return category
    text = " ".join([category, str(getattr(script, "cover", "")), " ".join(getattr(script, "lines", []))]).lower()
    if "cost" in text or "bill" in text or "years" in text or "damage" in text:
        return "consequence"
    if "standard" in text or "rules" in text:
        return "standards"
    if "pattern" in text or "honest" in text or "accountability" in text:
        return "accountability"
    if "habit" in text or "routine" in text:
        return "habits"
    return "identity"


def build_caption_v28(script):
    caption_type = choose_caption_type_v28(script)
    caption_pool = CAPTION_BANK_V28.get(caption_type, CAPTION_BANK_V28["identity"])
    caption = pick_unique_rotated(caption_pool, memory_key="recent_captions_v28", max_recent=160)
    hashtags = pick_unique_rotated(HASHTAG_PACKS_V28, memory_key="recent_hashtags_v28", max_recent=50)
    print("CAPTION TYPE V28:", caption_type)
    print("CAPTION V28:", caption)
    print("HASHTAGS V28:", hashtags)
    return caption + "\n\n" + hashtags


CAPTION_BANK_V29 = {
    "identity": [
        "You usually know the problem before the result appears. The question is whether you correct it or keep explaining it away.",
        "Your routine tells the truth before your results do. Listen to the pattern.",
        "Identity is built in private. The public result only reveals what was repeated.",
        "The promise is not the hard part. Keeping it when the mood changes is.",
    ],
    "open_loop_identity": [
        "The first warning usually comes before the failure. Most people ignore it because nothing has collapsed yet.",
        "The drift starts quietly. One small excuse becomes a routine if you stop correcting it.",
        "You often feel the standard dropping before anyone else sees the result.",
        "The old pattern always leaves clues. The question is whether you correct them early.",
    ],
    "consequence": [
        "Weak choices feel small until they compound. That is why the small decisions matter.",
        "The cost usually arrives later. That delay is what makes weak habits dangerous.",
        "Nothing stays small when repeated. Not excuses. Not comfort. Not avoidance.",
        "Time keeps score even when nobody else is watching.",
    ],
    "standards": [
        "A standard that changes with mood cannot build a stable life.",
        "Raise the standard before you chase the result.",
        "The more you negotiate with the standard, the weaker it becomes.",
        "Structure protects you when motivation disappears.",
    ],
}

HASHTAG_PACKS_V29 = [
    "#discipline #selfdiscipline #consistency #innerdiscipline #mentalstrength",
    "#discipline #habits #standards #selfcontrol #growth",
    "#discipline #routine #focus #mindset #selfrespect",
    "#innerdiscipline #consistency #selfmastery #habits #growthmindset",
    "#discipline #accountability #mentalcontrol #standards #focus",
]

def choose_caption_type_v29(script):
    category = str(getattr(script, "category", "")).lower()
    if category in CAPTION_BANK_V29:
        return category

    text = " ".join([
        category,
        str(getattr(script, "cover", "")),
        " ".join(getattr(script, "lines", [])),
    ]).lower()

    if "open" in category or "felt" in text or "warning" in text or "drift" in text:
        return "open_loop_identity"
    if "cost" in text or "bill" in text or "years" in text or "damage" in text:
        return "consequence"
    if "standard" in text or "rules" in text or "structure" in text:
        return "standards"
    return "identity"


def build_caption_v29(script):
    caption_type = choose_caption_type_v29(script)
    caption_pool = CAPTION_BANK_V29.get(caption_type, CAPTION_BANK_V29["identity"])

    caption = pick_unique_rotated(
        caption_pool,
        memory_key="recent_captions_v29",
        max_recent=180,
    )

    hashtags = pick_unique_rotated(
        HASHTAG_PACKS_V29,
        memory_key="recent_hashtags_v29",
        max_recent=60,
    )

    print("CAPTION TYPE V29:", caption_type)
    print("CAPTION V29:", caption)
    print("HASHTAGS V29:", hashtags)

    return caption + "\n\n" + hashtags


CAPTION_BANK_V30 = {
    "mirror": [
        "You usually feel the warning before the result changes. The question is whether you correct it early or explain it away.",
        "Most patterns do not surprise you. You saw the first sign. You just waited too long to act.",
        "The standard rarely disappears loudly. It slips through small private choices.",
        "You are not lacking information. You are avoiding the moment that demands proof.",
    ],
    "mirror_two_stage": [
        "The hardest part is rarely starting. It is continuing when there is no emotion left.",
        "Change begins when the explanation stops protecting the pattern.",
        "The real test is not the beginning. It is the repetition after the mood fades.",
        "Most people do not lose discipline suddenly. They lose it quietly, then call it temporary.",
    ],
    "identity": [
        "Identity is built in private before it is seen in public.",
        "Your routine tells the truth before your results do.",
        "The promise is not the hard part. Keeping it when the mood changes is.",
        "Private choices become public results.",
    ],
    "consequence": [
        "Nothing stays small when repeated. Not excuses. Not comfort. Not avoidance.",
        "The cost usually arrives later. That delay is what makes weak habits dangerous.",
        "Weak choices feel small until they compound.",
        "Time keeps score even when nobody else is watching.",
    ],
    "standards": [
        "A standard that changes with mood cannot build a stable life.",
        "The more you negotiate with the standard, the weaker it becomes.",
        "Structure protects you when motivation disappears.",
        "Raise the standard before you chase the result.",
    ],
}

HASHTAG_PACKS_V30 = [
    "#discipline #selfdiscipline #consistency #innerdiscipline #mentalstrength",
    "#discipline #habits #standards #selfcontrol #growth",
    "#discipline #routine #focus #mindset #selfrespect",
    "#innerdiscipline #consistency #selfmastery #habits #growthmindset",
    "#discipline #accountability #mentalcontrol #standards #focus",
]

def choose_caption_type_v30(script):
    category = str(getattr(script, "category", "")).lower()
    if category in CAPTION_BANK_V30:
        return category

    text = " ".join([
        category,
        str(getattr(script, "cover", "")),
        " ".join(getattr(script, "lines", [])),
    ]).lower()

    if "mirror" in category or "warning" in text or "felt" in text or "tomorrow" in text:
        return "mirror"
    if "hardest" in text or "moment" in text or "part" in text:
        return "mirror_two_stage"
    if "cost" in text or "bill" in text or "years" in text or "damage" in text:
        return "consequence"
    if "standard" in text or "rules" in text or "structure" in text:
        return "standards"
    return "identity"


def build_caption_v30(script):
    caption_type = choose_caption_type_v30(script)
    caption_pool = CAPTION_BANK_V30.get(caption_type, CAPTION_BANK_V30["mirror"])

    caption = pick_unique_rotated(
        caption_pool,
        memory_key="recent_captions_v30",
        max_recent=200,
    )

    hashtags = pick_unique_rotated(
        HASHTAG_PACKS_V30,
        memory_key="recent_hashtags_v30",
        max_recent=60,
    )

    print("CAPTION TYPE V30:", caption_type)
    print("CAPTION V30:", caption)
    print("HASHTAGS V30:", hashtags)

    return caption + "\n\n" + hashtags


CAPTION_BANK_V30_1 = {
    "mirror": [
        "You usually feel the warning before the result changes. The question is whether you correct it early or explain it away.",
        "Most patterns do not surprise you. You saw the first sign. You just waited too long to act.",
        "The standard rarely disappears loudly. It slips through small private choices.",
        "You are not lacking information. You are avoiding the moment that demands proof.",
    ],
    "mirror_two_stage": [
        "The hardest part is rarely starting. It is continuing when there is no emotion left.",
        "Change begins when the explanation stops protecting the pattern.",
        "The real test is not the beginning. It is the repetition after the mood fades.",
        "Most people do not lose discipline suddenly. They lose it quietly, then call it temporary.",
    ],
    "identity": [
        "Identity is built in private before it is seen in public.",
        "Your routine tells the truth before your results do.",
        "The promise is not the hard part. Keeping it when the mood changes is.",
        "Private choices become public results.",
    ],
    "consequence": [
        "Nothing stays small when repeated. Not excuses. Not comfort. Not avoidance.",
        "The cost usually arrives later. That delay is what makes weak habits dangerous.",
        "Weak choices feel small until they compound.",
        "Time keeps score even when nobody else is watching.",
    ],
    "standards": [
        "A standard that changes with mood cannot build a stable life.",
        "The more you negotiate with the standard, the weaker it becomes.",
        "Structure protects you when motivation disappears.",
        "Raise the standard before you chase the result.",
    ],
}

HASHTAG_PACKS_V30_1 = [
    "#discipline #selfdiscipline #consistency #innerdiscipline #mentalstrength",
    "#discipline #habits #standards #selfcontrol #growth",
    "#discipline #routine #focus #mindset #selfrespect",
    "#innerdiscipline #consistency #selfmastery #habits #growthmindset",
    "#discipline #accountability #mentalcontrol #standards #focus",
]

def choose_caption_type_v30_1(script):
    category = str(getattr(script, "category", "")).lower()
    if category in CAPTION_BANK_V30_1:
        return category

    text = " ".join([
        category,
        str(getattr(script, "cover", "")),
        " ".join(getattr(script, "lines", [])),
    ]).lower()

    if "mirror" in category or "warning" in text or "felt" in text or "tomorrow" in text:
        return "mirror"
    if "hardest" in text or "moment" in text or "part" in text:
        return "mirror_two_stage"
    if "cost" in text or "bill" in text or "years" in text or "damage" in text:
        return "consequence"
    if "standard" in text or "rules" in text or "structure" in text:
        return "standards"
    return "mirror"


def build_caption_v30_1(script):
    caption_type = choose_caption_type_v30_1(script)
    caption_pool = CAPTION_BANK_V30_1.get(caption_type, CAPTION_BANK_V30_1["mirror"])

    caption = pick_unique_rotated(
        caption_pool,
        memory_key="recent_captions_v30_1",
        max_recent=220,
    )

    hashtags = pick_unique_rotated(
        HASHTAG_PACKS_V30_1,
        memory_key="recent_hashtags_v30_1",
        max_recent=80,
    )

    print("CAPTION TYPE V30.1:", caption_type)
    print("CAPTION V30.1:", caption)
    print("HASHTAGS V30.1:", hashtags)

    return caption + "\n\n" + hashtags


CAPTION_BANK_V31 = {
    "mirror": [
        "You usually feel the warning before the result changes. The real question is whether you correct it early or explain it away.",
        "Most patterns do not surprise you. You saw the first sign. You just waited too long to act.",
        "The standard rarely disappears loudly. It slips through small private choices until weakness feels normal.",
        "You are not lacking information. You are avoiding the moment that demands proof.",
        "Discipline starts where the explanation stops protecting the pattern.",
    ],
    "two_stage_payoff": [
        "The hardest part is rarely starting. It is continuing when there is no emotion left.",
        "The real test is not the beginning. It is the repetition after the mood fades.",
        "Most people do not lose discipline suddenly. They lose it quietly, then call it temporary.",
        "The part that changes you is not the plan. It is the proof repeated quietly.",
        "The first crack is usually one excuse you stop challenging.",
    ],
    "consequence": [
        "Nothing stays small when repeated. Not excuses. Not comfort. Not avoidance.",
        "The cost usually arrives later. That delay is what makes weak habits dangerous.",
        "Weak choices feel small until they compound into a life you did not mean to build.",
        "Time keeps score even when nobody else is watching.",
        "Comfort feels harmless until it becomes the standard.",
    ],
}

HASHTAG_PACKS_V31 = [
    "#discipline #selfdiscipline #consistency #innerdiscipline #mentalstrength",
    "#discipline #habits #standards #selfcontrol #growth",
    "#discipline #routine #focus #mindset #selfrespect",
    "#innerdiscipline #consistency #selfmastery #habits #growthmindset",
    "#discipline #accountability #mentalcontrol #standards #focus",
]

def choose_caption_type_v31(script):
    category = str(getattr(script, "category", "")).lower()
    if category in CAPTION_BANK_V31:
        return category

    text = " ".join([
        category,
        str(getattr(script, "cover", "")),
        " ".join(getattr(script, "lines", [])),
    ]).lower()

    if "consequence" in category or "cost" in text or "bill" in text or "damage" in text or "compound" in text:
        return "consequence"
    if "stage" in category or "hardest" in text or "real problem" in text or "this is why" in text:
        return "two_stage_payoff"
    return "mirror"


def build_caption_v31(script):
    caption_type = choose_caption_type_v31(script)
    caption_pool = CAPTION_BANK_V31.get(caption_type, CAPTION_BANK_V31["mirror"])

    caption = pick_unique_rotated(
        caption_pool,
        memory_key="recent_captions_v31",
        max_recent=260,
    )

    hashtags = pick_unique_rotated(
        HASHTAG_PACKS_V31,
        memory_key="recent_hashtags_v31",
        max_recent=100,
    )

    print("CAPTION TYPE V31:", caption_type)
    print("CAPTION V31:", caption)
    print("HASHTAGS V31:", hashtags)

    return caption + "\\n\\n" + hashtags


def build_caption(script):
    """Retention-minded caption with strict cross-run near-duplicate rejection."""
    category = str(getattr(script, "category", "mirror")).lower()
    bank = {
        "mirror": [
            "You usually notice the warning before the consequences arrive. The difficult part is acting while the correction is still small.",
            "You do not always need another lesson. Sometimes you need to stop ignoring the one your own routine keeps teaching you.",
            "A pattern becomes dangerous when you can explain it without feeling responsible for changing it.",
            "Private choices reveal the truth before public results do. Pay attention to what you keep allowing when nobody checks.",
            "Clarity is not the same as change. You can understand the problem perfectly and still protect the habit that causes it.",
            "The first compromise rarely looks serious. Its power comes from making the next compromise easier to accept.",
            "If the same problem keeps returning, look beyond the latest mistake. Study the decision that keeps giving it permission.",
            "Self-respect is built in moments that offer no applause. Keep the promise when breaking it would be easier.",
            "The truth is often obvious before it is comfortable. Stop waiting for discomfort to disappear before you act.",
            "You can make an excuse sound intelligent without making it useful. Judge the explanation by what it allows you to repeat.",
            "A weak routine does not need a dramatic failure to expose itself. Repeated small choices are already telling the story.",
            "The question is not whether you know your pattern. It is whether you are willing to interrupt it today.",
            "What you keep tolerating slowly becomes familiar. Familiarity can make a damaging habit feel normal.",
            "Your standards are visible in the exceptions you keep making. Watch the rules you abandon whenever your mood changes.",
            "Stop measuring your intentions. Look at the behaviour that survives a difficult day.",
            "The moment you notice yourself negotiating is a chance to choose differently. Do not waste it explaining the negotiation.",
        ],
        "two_stage_payoff": [
            "Starting can feel powerful because the decision is new. Discipline is proven later, when the same task stops feeling special.",
            "A strong beginning creates momentum, but repetition creates evidence. Keep going after the excitement has done its part.",
            "The real test arrives after the promise. That is when your routine must carry the weight your motivation cannot.",
            "You do not become consistent by making a bigger declaration. You become consistent by repeating a smaller action.",
            "Progress is often quiet enough to be mistaken for nothing. Keep the practice long enough for the evidence to accumulate.",
            "The plan is only the opening move. The result depends on what you do when the plan becomes ordinary.",
            "Anyone can feel committed on a good day. Build a standard that still works when the day gives you no help.",
            "The difference is rarely a secret technique. It is the decision to return to the work without needing a fresh emotional start.",
            "The first repetition proves you can begin. The next ones show whether you are building a system or chasing a feeling.",
            "Do not confuse intensity with reliability. A sustainable standard outlasts a dramatic burst of effort.",
            "You may not feel different after one disciplined choice. Keep collecting proof until your behaviour becomes harder to deny.",
            "The work becomes meaningful when it no longer needs to feel exciting. That is where consistency starts to separate itself.",
            "A new plan can make you feel changed before anything has changed. Let repeated action earn that conclusion.",
            "The routine matters most when it feels ordinary. Keep the commitment after the novelty has left.",
            "Do not wait for the perfect mood to return. Build a process that can carry you without it.",
            "A promise is a starting point, not proof. The proof is what you repeat after nobody is asking about it.",
        ],
        "consequence": [
            "Small decisions rarely announce their long-term cost. They become expensive when repetition turns them into a way of life.",
            "Avoidance can feel like relief in the moment. The pressure you postpone often returns with fewer options attached.",
            "Every repeated choice is building something, even when the result is not visible yet. Make sure it is a future you actually want.",
            "Comfort is not free when it repeatedly takes the place of necessary effort. Notice what the easy choice keeps costing you.",
            "Regret often begins as a series of decisions that seemed too small to matter. Take the small decisions seriously.",
            "Delay borrows from the future. Eventually the work, the opportunity, or the consequence still asks to be paid.",
            "The cost of a habit is not only what it takes today. It is also what it prevents you from becoming over time.",
            "A single excuse may change little. A routine built from excuses can quietly change the direction of your life.",
            "What feels harmless in isolation can become expensive through repetition. Interrupt the pattern before it starts choosing for you.",
            "The future is shaped by ordinary actions, not only major turning points. Treat today's choices like they count because they do.",
            "Every time you avoid a necessary action, you train avoidance to feel more natural. Repeated practice works in both directions.",
            "You do not need to fear every mistake. You do need to notice when the same mistake is becoming your preferred response.",
            "The damage is often gradual, which makes it easy to dismiss. Measure the pattern, not just the latest incident.",
            "Easy choices can carry difficult consequences when they become automatic. Choose with the longer view in mind.",
            "The price of inconsistency is often paid in lost trust, lost time, and unfinished work. Stop treating repetition as harmless.",
            "What you postpone does not always disappear. Sometimes it grows while you are busy convincing yourself there is still time.",
        ],
    }

    # V34 caption reserve: the original 48-caption bank can be fully consumed by
    # the persistent 60-item originality window. Keep a substantially larger,
    # content-led reserve so strict novelty remains enabled without exhausting
    # the generator after several consecutive days.
    bank["mirror"].extend([
        "A decision becomes a standard when you keep making it after the reason disappears.",
        "Your private routine has a voice. It speaks through what you repeat without witnesses.",
        "The habit you defend today may be the limit you regret tomorrow.",
        "You do not need more pressure. You need fewer agreements with the version of you that keeps delaying.",
        "Discipline gets clearer when you stop asking whether the task deserves your effort.",
        "The strongest correction is often the one nobody sees because you made it before the mistake grew.",
        "A private exception can become a public pattern if you keep granting it permission.",
        "Your routine is not neutral. Every repeated choice is teaching you what to expect from yourself.",
        "The easiest promise to break is the one you make when nobody can hold you accountable.",
        "You learn your real standard by watching what survives inconvenience.",
        "The habit does not need your approval once repetition has made it automatic.",
        "Self-respect grows when your actions stop requiring an audience.",
        "The choice that feels insignificant can become the rule your future has to live with.",
        "You cannot outthink a pattern you keep rehearsing.",
        "A stronger identity is built by removing the exits you always use when things get uncomfortable.",
        "Your excuses may explain the moment, but your routine explains the direction.",
        "The gap between knowing and changing is usually filled with one uncomfortable decision.",
        "When the same weakness keeps getting another chance, the pattern is no longer accidental.",
        "The quietest discipline is often the most important because nobody is there to reward it.",
        "What you practice in private eventually becomes the behavior people recognize in public.",
        "A standard earns its name when convenience stops deciding whether you keep it.",
        "The person you become is shaped by the choices you repeat after the excitement is gone.",
        "If you keep making room for the same weakness, eventually it will take the room.",
        "Your future does not need another promise. It needs evidence from today's behavior.",
    ])
    bank["two_stage_payoff"].extend([
        "The beginning gives you momentum. The ordinary days decide whether that momentum becomes character.",
        "A plan feels powerful before it is tested. Repetition is where the plan becomes part of you.",
        "The first week can prove intention. The weeks nobody celebrates prove commitment.",
        "Motivation can open the door. A repeatable system is what keeps you walking through it.",
        "The work changes when you stop needing each session to feel meaningful.",
        "Consistency is built after the novelty disappears and the task becomes ordinary.",
        "A decision creates direction. Repetition turns that direction into a life.",
        "The goal matters, but the routine carrying you toward it matters every morning.",
        "Progress becomes real when the action survives a day that gives you every reason to skip it.",
        "You do not need a perfect streak. You need a reliable return to the standard.",
        "The system earns trust when it works on the days your mood does not.",
        "A disciplined life is less about dramatic effort and more about dependable returns.",
        "The first result can excite you. The next repetition has to teach you who you are.",
        "The work becomes durable when you can perform it without negotiating with yourself first.",
        "A fresh start feels powerful. A boring continuation is what creates evidence.",
        "Your process should not depend on feeling inspired enough to respect it.",
        "The real upgrade is not doing more once. It is needing less persuasion to do what matters again.",
        "When the action becomes ordinary, the identity behind it becomes stronger.",
        "A standard becomes useful when it removes the daily debate over whether you will follow it.",
        "Progress compounds when the behavior is simple enough to survive real life.",
        "The promise gets you moving. The routine decides whether you arrive.",
        "Reliable effort looks unimpressive in the moment and powerful in retrospect.",
        "The strongest routine is the one you can repeat when nobody is impressed.",
        "Keep the process alive long enough for your results to catch up with your discipline.",
    ])
    bank["consequence"].extend([
        "A delayed decision does not stay still. Time keeps changing the price of what you avoid.",
        "The cost of a weak routine is rarely paid in one dramatic moment. It accumulates quietly.",
        "Repeated permission becomes a pattern, and patterns eventually become consequences.",
        "What you ignore today can become the constraint you complain about tomorrow.",
        "A small habit can redirect a life because repetition gives ordinary choices unusual power.",
        "Avoiding discomfort has a cost when the avoided work keeps returning with less flexibility.",
        "The longer you protect a bad pattern, the more normal it begins to feel.",
        "A missed opportunity rarely arrives with a warning label. Sometimes it looks like another ordinary delay.",
        "Comfort can hide the bill because the payment is spread across weeks, months, and years.",
        "The result you dislike may be the accumulated answer to choices you stopped questioning.",
        "Every shortcut teaches you something about what you are willing to trade for convenience.",
        "The consequence of inconsistency is often invisible until someone else depends on your reliability.",
        "A weak boundary becomes expensive when other people learn they can always negotiate it.",
        "The longer a habit runs unchecked, the harder it becomes to remember that it was ever optional.",
        "You can postpone the work, but you cannot postpone the effect of postponing it.",
        "Some losses are created by what you repeatedly refuse to address.",
        "A pattern becomes costly when it starts taking opportunities instead of merely taking time.",
        "The future does not punish one imperfect day. It responds to the direction repeated days create.",
        "What feels like a harmless exception can become the evidence your next decision uses.",
        "The price of avoiding one hard conversation can be years of managing the same problem.",
        "Small neglect is dangerous because it rarely demands attention until the damage is larger.",
        "The habit you leave unchallenged gets stronger through practice, not permission.",
        "Time makes repeated choices heavier because it gives them more chances to shape the outcome.",
        "A consequence can arrive long after the decision that created it, but the connection is still there.",
    ])
    if category not in bank:
        category = "mirror"
    rotation = load_rotation_state()
    recent_captions = rotation.get("recent_captions_v32", [])[:60]
    candidates = bank[category][:]
    # If the current theme is exhausted, search the other theme banks before
    # refusing generation. This remains content-led; it does not recycle a caption.
    category_order = [category] + [c for c in bank if c != category]
    cap = None
    caption_concept = "general"
    caption_score = 1.0
    caption_error = None
    for candidate_category in category_order:
        try:
            cap, caption_concept, caption_score, _ = select_novel_candidate(
                bank[candidate_category],
                recent_scripts=recent_captions,
                recent_concepts=rotation.get("recent_caption_concepts_v32", [])[:4],
                max_similarity_threshold=0.42,
                concept_window=3,
            )
            break
        except ValueError as exc:
            caption_error = exc
    if cap is None:
        raise ValueError(f"V32 CAPTION ORIGINALITY BLOCKED GENERATION: {caption_error}")
    remember_rotation_item("recent_captions_v32", line_key(cap), 60)
    if caption_concept and caption_concept != "general":
        remember_rotation_item("recent_caption_concepts_v32", caption_concept, 12)
    print("V32 CAPTION CONCEPT:", caption_concept, "SIMILARITY:", round(caption_score, 3))
    # Facebook recommends keeping captions to 2–3 relevant hashtags.
    # Use exactly three during this 10-Reel test so the experiment is consistent.
    tags = pick_unique_rotated([
        "#innerdiscipline #selfdiscipline #consistency",
        "#innerdiscipline #discipline #selfcontrol",
        "#innerdiscipline #consistency #mentalstrength",
        "#innerdiscipline #selfmastery #habits",
    ], memory_key="recent_hashtags_v31_2", max_recent=4)
    print("CAPTION TYPE:", category)
    print("CAPTION:", cap)
    print("HASHTAGS:", tags)
    return cap + "\n\n" + tags


def write_metadata(script, out_path, bg_path=None):
    base = os.path.splitext(out_path)[0]

    with open(f"{base}_title.txt", "w", encoding="utf-8") as f:
        f.write(script.title)

    with open(f"{base}_caption.txt", "w", encoding="utf-8") as f:
        f.write(build_caption(script))

    with open(f"{base}_script.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(script.lines))

    retention_meta = {
        "version": "V33",
        "run_id": RUN_ID,
        "category": getattr(script, "category", ""),
        "hook_family": getattr(script, "v33_hook_family", hook_family(getattr(script, "lines", [""])[0])),
        "retention_score": getattr(script, "v33_retention_score", None),
        "predicted_duration": getattr(script, "smart_duration", None),
        "actual_creative_provenance": build_actual_creative_provenance(script, bg_path),
        "experiment_id": getattr(script, "v4_experiment_execution", {}).get("experiment_id"),
        "experiment_execution": getattr(script, "v4_experiment_execution", None),
        "performance_samples": getattr(script, "v33_performance_samples", 0),
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    with open(f"{base}_retention.json", "w", encoding="utf-8") as f:
        json.dump(retention_meta, f, ensure_ascii=False, indent=2)

    return export_cover(script, out_path, bg_path)


# ================================================================
# VIDEO BUILDER
# ================================================================

def build_video(script, bg_path, out_path, cover_path=None):
    voice_files = []
    audio_clips = []
    bg_clip = None

    try:
        print(f"Mode: {script.mode.upper()}")
        print(f"Mood: {script.mood.upper()}")
        print(f"Pacing: {script.pacing.upper()}")
        print(f"Background: {bg_path}")
        print(f"Cover: {script.cover}")

        voice_data = []
        short_retention_mode = getattr(script, "mode", "") == "smart_completion_engine_v31_2"
        # Keep short-form voiceover safely inside the 12–15s window. TTS
        # duration varies slightly by line, so use compact but audible pauses
        # rather than relying on the visual timing estimate alone.
        cursor = 0.20 if short_retention_mode else 0.95
        gap = (
            PACING.get(script.pacing, {}).get("gap", 0.32)
            if short_retention_mode
            else random.uniform(SILENCE_GAP_MIN, SILENCE_GAP_MAX)
        )

        print("Generating voice lines...")
        for i, line in enumerate(script.lines):
            vf = os.path.join(TEMP_DIR, f"voice_{datetime.now().strftime('%H%M%S')}_{i}_{random.randint(1000,9999)}.mp3")
            voice_files.append(vf)

            generate_voice(line, vf, script.pacing)

            audio_probe = AudioFileClip(vf)
            dur = float(audio_probe.duration)
            audio_probe.close()

            voice_data.append({
                "file": vf,
                "line": line,
                "duration": dur,
                "start": cursor,
                "chunk_size": PACING.get(script.pacing, PACING.get('cold', list(PACING.values())[0]))["chunk_size"],
            })

            cursor += dur + (gap if i < len(script.lines) - 1 else (0.08 if short_retention_mode else 0.24))

        # Never truncate speech to satisfy a target duration. A too-long voiceover
        # must fail visibly so the script can be corrected instead of clipping audio.
        if short_retention_mode and cursor > RETENTION_MAX_SECONDS:
            raise RuntimeError(
                f"Short-form voiceover is {cursor:.2f}s, exceeding the "
                f"{RETENTION_MAX_SECONDS:.0f}s limit. Shorten the script; audio will not be clipped."
            )
        duration = max(RETENTION_MIN_SECONDS, cursor) if short_retention_mode else min(cursor, REEL_SECONDS)
        if not short_retention_mode:
            duration = min(RETENTION_MAX_SECONDS, max(RETENTION_MIN_SECONDS, duration))
        print(f"Video duration: {duration:.2f}s")

        for item in voice_data:
            if item["start"] < duration:
                audio_clips.append(AudioFileClip(item["file"]).set_start(item["start"]))

        text_events = make_text_events(script, voice_data, duration)
        logo_frame = make_logo_frame()
        vignette = make_vignette()

        ebook_overlay = prepare_ebook_overlay(script.ebook_image) if script.ebook_image else None
        ebook_start = max(2.2, duration * 0.26)
        ebook_end = min(duration - 2.0, ebook_start + 3.2)

        bg_clip = prepare_background(bg_path, duration)

        reel_zoom_strength = random.uniform(0.055, 0.095)

        def make_frame(t):
            frame = bg_clip.get_frame(t).astype(np.uint8)

            zoom = 1.0 + reel_zoom_strength * (t / max(duration, 0.001))
            if zoom > 1.001:
                new_w = int(W / zoom)
                new_h = int(H / zoom)
                x1 = (W - new_w) // 2
                y1 = (H - new_h) // 2
                pil = Image.fromarray(frame)
                pil = pil.crop((x1, y1, x1 + new_w, y1 + new_h)).resize((W, H), Image.LANCZOS)
                frame = np.array(pil)

            if t < 0.65:
                dx = int(math.sin(t * 70) * SHAKE_STRENGTH)
                dy = int(math.cos(t * 60) * SHAKE_STRENGTH)
                frame = np.roll(frame, shift=(dy, dx), axis=(0, 1))

            frame = apply_cinematic_grade(frame)

            # First-frame pressure boost: first 0.55 sec must feel visually heavier.
            if t < 0.55:
                ff = frame.astype(np.float32)
                ff = (ff - 128) * FIRST_FRAME_CONTRAST_BOOST + 128
                ff *= FIRST_FRAME_BRIGHTNESS_MULT
                ff[:, :, 0] *= FIRST_FRAME_ORANGE_BOOST
                frame = np.clip(ff, 0, 255).astype(np.uint8)

            f = frame.astype(np.float32)
            f[:, :, 0] *= vignette
            f[:, :, 1] *= vignette
            f[:, :, 2] *= vignette
            frame = np.clip(f, 0, 255).astype(np.uint8)

            band = frame.astype(np.float32)
            y1 = int(H * TEXT_BAND_TOP)
            y2 = int(H * TEXT_BAND_BOTTOM)
            band[y1:y2, :, :] *= TEXT_BAND_STRENGTH
            frame = np.clip(band, 0, 255).astype(np.uint8)

            frame = add_film_grain(frame, t)

            if ebook_overlay is not None and ebook_start <= t < ebook_end:
                local = t - ebook_start
                if local < 0.18:
                    ebook_alpha = local / 0.18
                elif ebook_end - t < 0.18:
                    ebook_alpha = (ebook_end - t) / 0.18
                else:
                    ebook_alpha = 1.0
                ebook_alpha = float(np.clip(ebook_alpha, 0.0, 1.0))
                ebook_scale = 1.0 + 0.018 * math.sin(local * 2.6)
                frame = composite_rgb(frame, ebook_overlay, opacity=ebook_alpha * 0.92, scale=ebook_scale)

            for ev in text_events:
                if ev["start"] <= t < ev["end"]:
                    alpha, offset_y, scale = subtitle_animation_values(t, ev["start"], ev["end"], ev["type"])
                    frame = composite_rgb(frame, ev["frame"], opacity=alpha, offset_y=offset_y, scale=scale)

            if logo_frame is not None:
                frame = composite_rgb(frame, logo_frame, opacity=LOGO_OPACITY)

            return frame

        final_video = VideoClip(make_frame, duration=duration).set_fps(FPS)
        final_voice = CompositeAudioClip(audio_clips)

        if os.path.exists(MUSIC_PATH):
            music = build_ducked_music(MUSIC_PATH, duration, voice_data)
            final_audio = CompositeAudioClip([music, final_voice.volumex(1.24)])
        else:
            final_audio = final_voice

        final = final_video.set_audio(final_audio).fadeout(0.22)

        print(f"Rendering: {out_path}")
        final.write_videofile(
            out_path,
            fps=FPS,
            codec="libx264",
            audio_codec="aac",
            threads=4,
            preset="fast",
            logger=None,
        )

        final.close()
        final_video.close()
        final_audio.close()

        if bg_clip:
            bg_clip.close()

        if not cover_path:
            raise RuntimeError("Generated cover path is required to embed the Reel opening frame.")
        embed_cover_intro(out_path, cover_path, fps=FPS, width=W, height=H)

        return True

    except Exception as e:
        import traceback
        print(f"FAILED: {e}")
        traceback.print_exc()
        return False

    finally:
        for clip in audio_clips:
            try:
                clip.close()
            except Exception:
                pass

        if bg_clip:
            try:
                bg_clip.close()
            except Exception:
                pass

        for vf in voice_files:
            if os.path.exists(vf):
                try:
                    os.remove(vf)
                except Exception:
                    pass



def write_visual_source_metadata(bg_path, out_path):
    """Write a source/creator/license sidecar for externally acquired footage."""
    if not os.path.basename(str(bg_path)).startswith("external_"):
        return None

    provider_id = os.path.splitext(os.path.basename(str(bg_path)))[0]
    history = safe_load_json(EXTERNAL_FOOTAGE_HISTORY_FILE, {"items": []})
    match = None
    for item in reversed(history.get("items", [])):
        expected = "external_{}_{}.mp4".format(item.get("provider"), item.get("id"))
        if expected == os.path.basename(str(bg_path)):
            match = item
            break

    if not match:
        print("V35 SOURCE METADATA WARNING: external clip has no matching usage-ledger entry.")
        return None

    source_path = os.path.splitext(out_path)[0] + "_visual_source.txt"
    lines = [
        "INNER Discipline — Visual source record",
        "Provider: {}".format(match.get("provider", "")),
        "Source: {}".format(match.get("source_url", "")),
        "Creator: {}".format(match.get("creator", "")),
        "Creator profile: {}".format(match.get("creator_url", "")),
        "License: {}".format(match.get("license", "")),
        "Search query: {}".format(match.get("query", "")),
        "Source dimensions: {}x{}".format(match.get("width", 0), match.get("height", 0)),
        "Source duration: {} seconds".format(match.get("duration", 0)),
        "SHA-256: {}".format(match.get("sha256", "")),
    ]
    with open(source_path, "w", encoding="utf-8") as source_file:
        source_file.write("\n".join(lines))
    print("V35 VISUAL SOURCE RECORD:", source_path)
    return source_path


# ================================================================
# MAIN
# ================================================================

def main():
    print("\nINNER DISCIPLINE — SMART COMPLETION ENGINE v33 RETENTION ENGINE")
    print("=" * 64)
    print("RUN ID:", RUN_ID)
    print("SERIES STATE FILE:", SERIES_STATE_FILE)
    print("SERIES STATE LOADED:", load_series_state())
    print("SERIES NEXT DAY:", load_series_state().get("next_day"))
    print("ROTATION STATE FILE:", ROTATION_STATE_FILE)
    print("HOOK STATE FILE:", HOOK_STATE_FILE)
    print("RECENT ROTATION CATEGORIES:", load_rotation_state().get("recent_categories", [])[:5])
    print("RECENT ROTATION BACKGROUNDS:", load_rotation_state().get("recent_backgrounds", [])[:5])
    print("EBOOK ROOT:", EBOOK_ROOT)
    print("EBOOK SCREENSHOTS FOUND:", get_ebook_screenshot_pool())

    script = None

    # V33.1: actual Edge TTS is the timing source of truth before rendering.
    # Reject overlong candidates and ask the generator for a fresh original one.
    # Never speed up, clip, or remove deliberate pacing.
    for attempt in range(1, RETENTION_TTS_PREFLIGHT_MAX_ATTEMPTS + 1):
        candidate = build_script_with_quality_retries()
        candidate_files = []
        try:
            if getattr(candidate, "mode", "") == "smart_completion_engine_v31_2":
                cursor = 0.20
                gap = PACING.get(candidate.pacing, {}).get("gap", 0.12)
                for i, line in enumerate(candidate.lines):
                    vf = os.path.join(
                        TEMP_DIR,
                        f"preflight_{datetime.now().strftime('%H%M%S')}_"
                        f"{i}_{random.randint(1000,9999)}.mp3"
                    )
                    candidate_files.append(vf)
                    generate_voice(line, vf, candidate.pacing)
                    probe = AudioFileClip(vf)
                    dur = float(probe.duration)
                    probe.close()
                    if RETENTION_MAX_LINE_AUDIO_SECONDS is not None and dur > RETENTION_MAX_LINE_AUDIO_SECONDS:
                        raise RuntimeError(
                            f"line {i + 1} actual TTS is {dur:.2f}s; "
                            f"line limit is {RETENTION_MAX_LINE_AUDIO_SECONDS:.2f}s"
                        )
                    cursor += dur + (gap if i < len(candidate.lines) - 1 else 0.08)

                print(
                    f"V33 ACTUAL TTS PREFLIGHT: {cursor:.2f}s "
                    f"(attempt {attempt}/{RETENTION_TTS_PREFLIGHT_MAX_ATTEMPTS})"
                )
                if cursor > RETENTION_TTS_PREFLIGHT_MAX_SECONDS:
                    raise RuntimeError(
                        f"actual TTS duration {cursor:.2f}s exceeds the "
                        f"{RETENTION_TTS_PREFLIGHT_MAX_SECONDS:.2f}s safety target"
                    )

            script = candidate
            break
        except RuntimeError as exc:
            print(f"V33 TTS CANDIDATE REJECTED: {exc}")
            if attempt == RETENTION_TTS_PREFLIGHT_MAX_ATTEMPTS:
                raise RuntimeError(
                    "V33 TTS PREFLIGHT FAILED: no candidate fit the "
                    f"{RETENTION_TTS_PREFLIGHT_MAX_SECONDS:.2f}s safety target "
                    f"after {RETENTION_TTS_PREFLIGHT_MAX_ATTEMPTS} attempts."
                )
            continue
        finally:
            for vf in candidate_files:
                try:
                    if os.path.exists(vf):
                        os.remove(vf)
                except OSError:
                    pass

    if script is None:
        raise RuntimeError("V33 generation failed: no script survived retention/TTS preflight.")

    # V1 cover gate: select concise, script-relevant 2–3 word cover copy.
    cover_candidates = []
    for cover_bank in (CONTENT, MEMBER_CONTENT, DAY7_CONTENT, VIRAL_RETENTION_BANK):
        for cover_entry in cover_bank.values():
            for cover_key in ("cover", "covers"):
                values = cover_entry.get(cover_key, [])
                if isinstance(values, list):
                    cover_candidates.extend(str(value) for value in values)
    cover_context = " ".join([
        str(getattr(script, "category", "")),
        str(getattr(script, "mood", "")),
        str(getattr(script, "title", "")),
        " ".join(getattr(script, "lines", [])),
    ])
    recent_cover_phrases = load_rotation_state().get("recent_cover_quality_v1", [])[:28]
    selected_cover, cover_score = select_cover(
        str(getattr(script, "cover", "")),
        cover_candidates,
        context=cover_context,
        recent=recent_cover_phrases,
    )
    script.cover = selected_cover
    remember_rotation_item("recent_cover_quality_v1", selected_cover, 40)
    print("COVER QUALITY GATE: PASS")
    print("COVER WORD COUNT:", len(selected_cover.split()))
    print("COVER QUALITY SCORE:", round(cover_score, 1))
    print("COVER SELECTED:", selected_cover)

    print("SELECTED MODE:", script.mode)
    print("SELECTED CATEGORY:", script.category)
    print("SELECTED MOOD:", script.mood)
    print("V33 RETENTION SCORE:", getattr(script, "v33_retention_score", None))
    print("V33 HOOK FAMILY:", getattr(script, "v33_hook_family", None))

    # V35: try a script-matched external stock clip first.
    # Provider/download failures safely fall back to the existing GitHub library.
    bg = acquire_external_footage(
        script,
        TEMP_DIR,
        EXTERNAL_FOOTAGE_CACHE_FILE,
        EXTERNAL_FOOTAGE_HISTORY_FILE,
    )
    if not bg:
        bg = choose_background_for_script(script)
    else:
        print("V35 BACKGROUND SOURCE: external stock footage")

    # V4 may alter only the hook family, and only when the actual V33 topic,
    # hook, visual asset and spoken CTA exactly match a registered seed.
    # The control has already passed V33 script and TTS preflight.
    if V4_GENERATION_ENABLED:
        script = apply_v4_experiment_variant(script, bg)
    else:
        print("V4 EXPERIMENT EXECUTION DISABLED: V33 control retained.")

    date_str = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = os.path.join(OUTPUT_DIR, f"reel_v33_{script.mode}_{script.category}_{date_str}_{RUN_ID}.mp4")

    # Export the cover before rendering so it can become the Reel's opening frame.
    cover = write_metadata(script, out_path, bg)
    ok = build_video(script, bg, out_path, cover)

    # Never report success or commit rotation state when rendering failed.
    if not ok or not os.path.isfile(out_path) or os.path.getsize(out_path) == 0:
        raise RuntimeError(
            "REEL GENERATION FAILED: no valid MP4 was created. "
            "Check the voice-generation/rendering errors above."
        )

    execution = getattr(script, "v4_experiment_execution", None)
    if execution:
        os.makedirs(os.path.dirname(V4_EXPERIMENT_REGISTRY_FILE), exist_ok=True)
        updated_registry = record_generated_experiment(
            getattr(script, "v4_experiment_registry_snapshot", {}),
            execution["experiment_id"],
            execution,
            run_id=RUN_ID,
            local_asset_name=os.path.basename(out_path),
            generated_at=datetime.now().isoformat(timespec="seconds"),
        )
        save_json(V4_EXPERIMENT_REGISTRY_FILE, updated_registry)
        print("V4 EXPERIMENT RECORDED AS GENERATED (NOT PUBLISHED):", execution["experiment_id"])

    if ok:
        write_visual_source_metadata(bg, out_path)
        # V33 retains control of the spoken script and rendering. V4 supplies
        # the creative direction and stores the exact brief for audit/review.
        brief_path = os.path.splitext(out_path)[0] + "_creative_brief.json"
        retention_path = os.path.splitext(out_path)[0] + "_retention.json"
        with open(retention_path, "r", encoding="utf-8") as retention_file:
            rendered_retention = json.load(retention_file)
        reconciled_brief = reconcile_creative_brief(
            {
                "format": "reel",
                "v4_brief": V4_REEL_BRIEF,
                "rendered_by": "existing_v33_reel_pipeline",
                "publishing_enabled": False,
            },
            rendered_retention,
            out_path,
            list(getattr(script, "lines", []) or []),
            rendered_at=datetime.now().isoformat(timespec="seconds"),
        )
        save_json(brief_path, reconciled_brief)
        print("V4 CREATIVE BRIEF:", brief_path)
        print("\nOUTPUTS")
        print(f"Video:   {out_path}")
        print(f"Title:   {os.path.splitext(out_path)[0]}_title.txt")
        print(f"Caption: {os.path.splitext(out_path)[0]}_caption.txt")
        print(f"Script:  {os.path.splitext(out_path)[0]}_script.txt")
        print(f"Cover:   {cover}")

    save_state()
    state_saved_ok = auto_commit_state_files()
    if STRICT_STATE_SEQUENCE and not state_saved_ok:
        raise RuntimeError('STATE PERSISTENCE FAILED: the generated reel exists locally, but GitHub did not save the updated rotation/originality history. Check workflow write permissions, branch checkout, and branch protection before generating another reel.')

    if os.path.exists(TEMP_DIR):
        shutil.rmtree(TEMP_DIR)
    os.makedirs(TEMP_DIR, exist_ok=True)

    print("=" * 64)
    print("COMPLETE")


if __name__ == "__main__":
    main()