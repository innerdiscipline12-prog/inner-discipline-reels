"""Isolated V4 generation validation; never imports or runs the publisher.

This exercises the same originality selector and V4 candidate-adjustment
function used by generate.py. It is a selection-harness test, not a render test.
"""
from __future__ import annotations

import random
from pathlib import Path

from originality import assert_novel, concept, retention_hook_score, select_novel_candidate
import performance_intelligence as pi

ROOT = Path(__file__).resolve().parent
RUNS = 20
CANDIDATES = [
    "Why your calendar keeps exposing the promises you break | Your plans reveal what your priorities avoid | A protected hour beats another ambitious list | Put the first task on the clock",
    "The quiet damage of unopened letters | Small responsibilities grow heavier when ignored | Answer the message before inventing another excuse | Close one open loop today",
    "Your spending habits are voting on your freedom | Convenience purchases quietly narrow future choices | Track every avoidable expense for seven days | Give your money a job before it disappears",
    "When your workspace trains you to drift | Clutter adds friction to every serious decision | Remove the object that keeps stealing your attention | Reset the space before starting",
    "Why unfinished conversations keep draining your focus | Avoidance leaves decisions running in the background | Say the honest sentence with respect | Resolve one conversation you keep postponing",
    "The cost of treating sleep like spare time | Exhaustion makes weak decisions feel reasonable | Protect recovery as part of the work | Set a consistent shutdown time",
    "Your phone is shaping the first hour of your day | Notifications choose your priorities before you do | Keep the screen outside the morning routine | Own the first thirty minutes",
    "A promise becomes character when nobody checks | Private follow-through builds self-trust | Complete the task without announcing it | Keep one promise today",
    "Why your training log matters more than your mood | Recorded effort exposes patterns that feelings hide | Measure consistency instead of chasing intensity | Write down the session",
    "The hidden price of saying yes too quickly | Unchosen commitments consume your best hours | Pause before accepting another demand | Protect one important boundary",
    "Your reading pile reveals the gap between interest and practice | Collecting advice can become another form of delay | Apply one idea before searching for ten more | Turn a note into an action",
    "When the same mistake keeps changing its excuse | A new explanation does not create a new result | Identify the trigger that starts the pattern | Interrupt it at the first signal",
    "Why your weekly review should include uncomfortable numbers | Honest measurement makes vague intentions harder to defend | Compare actions with the standard you set | Review the evidence every Sunday",
    "The room you return to can either support or sabotage you | Environment quietly repeats its instructions | Make the useful action easier to begin | Change one part of the setup",
    "Your calendar cannot show priorities you never schedule | Important work loses to urgent noise without protection | Reserve time before the week fills up | Put the priority in writing",
    "When frustration starts choosing your words | A fast reaction can create a longer repair | Delay the reply until your thinking settles | Respond after you regain control",
    "Why small repairs prevent expensive breakdowns | Neglected details rarely stay small | Fix the loose hinge before the door fails | Handle one overdue repair",
    "Your goals need a visible next action | Big outcomes become excuses when the first step stays vague | Reduce the task until it can start now | Complete the first step",
    "The difference between being busy and being reliable | Activity is not proof that the right work is finished | Define what done means before starting | Finish the commitment you made",
    "Why your environment needs fewer escape routes | Easy distractions compete with deliberate effort | Add friction to the habit you want to reduce | Remove one shortcut to avoidance",
    "A budget is a decision made before temptation arrives | Unplanned spending lets the moment set the rules | Decide the limit before entering the shop | Follow the number you chose",
    "Your attention gets weaker when every silence is filled | Constant input leaves no room to think clearly | Take a short walk without a screen | Practice deliberate quiet",
    "When feedback feels personal, progress becomes expensive | Defensiveness blocks useful information | Separate the correction from your identity | Apply one piece of feedback",
    "Why consistency needs a fallback plan | A disrupted day should not become a lost week | Define the smallest version of the habit | Keep the chain alive with a reduced action",
]

def _profile(mode):
    return {
        "mode": mode,
        "boosts": {
            "topic": {"discipline": 0.2, "money": 0.1, "attention": 0.15},
            "hook_family": {"mirror": 0.1},
        },
    }


def run_validation(runs=RUNS):
    if runs != RUNS:
        raise ValueError(f"This validation is fixed at exactly {RUNS} runs.")
    source = (ROOT / "generate.py").read_text(encoding="utf-8")
    required_wiring = (
        "select_novel_candidate(",
        "retention_candidate_score(",
        "performance_intelligence_v4.candidate_adjustment(",
        "V33 SCRIPT RETENTION/ORIGINALITY BLOCKED GENERATION",
        "V33 SCRIPT QUALITY PREFLIGHT FAILED",
    )
    missing = [marker for marker in required_wiring if marker not in source]
    if missing:
        raise AssertionError(f"Generator safeguards or V4 wiring missing: {missing}")

    random.seed(20261209)
    profile = _profile("evidence_based")
    neutral_profile = _profile("exploration")
    if pi.candidate_adjustment({"topic": "discipline"}, neutral_profile) != 0.0:
        raise AssertionError("Exploration mode must produce a neutral V4 adjustment.")

    recent = []
    concepts = []
    selected = []
    for _ in range(runs):
        candidate, topic, score, _ = select_novel_candidate(
            CANDIDATES,
            recent_scripts=recent,
            recent_concepts=concepts,
            max_similarity_threshold=0.42,
            concept_window=3,
            quality_fn=lambda value: (
                retention_hook_score(value)
                + pi.candidate_adjustment(
                    {"topic": concept(value), "hook_family": "mirror"}, profile
                )
            ),
        )
        assert_novel(candidate, recent, label="V4 validation candidate", threshold=0.42)
        if candidate in selected:
            raise AssertionError("Duplicate candidate selected during 20-run validation.")
        selected.append(candidate)
        recent.insert(0, candidate)
        concepts.insert(0, topic)

    if len(selected) != RUNS:
        raise AssertionError(f"Expected {RUNS} unique selections, received {len(selected)}.")
    return {
        "runs": runs,
        "unique_candidates": len(set(selected)),
        "originality_threshold": 0.42,
        "exploration_adjustment": 0.0,
        "v33_wiring": "present",
        "publisher_invoked": False,
        "rendering_performed": False,
        "selected": selected,
    }


if __name__ == "__main__":
    import json
    print(json.dumps(run_validation(), indent=2))
