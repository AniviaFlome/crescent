"""Built-in LLM context presets for games and genres (context-only, no bundled glossaries)."""
from __future__ import annotations

CONTEXT_PRESETS: tuple[dict[str, str], ...] = (
    {
        "id": "ace_attorney",
        "name": "Ace Attorney",
        "context": (
            "Game: Ace Attorney / Gyakuten Saiban courtroom mystery adventure series.\n"
            "Scenes: Alternates between lighthearted investigation banter, dry inner monologues "
            "(often in parentheses), formal witness testimonies, evidence/profile descriptions, "
            "and high-stakes courtroom cross-examinations and witness breakdowns.\n"
            "Puzzle Accuracy: Witness testimonies, timelines, locations, and evidence details are "
            "gameplay-critical—preserve exact facts, phrasing, slips of the tongue, and logical "
            "contradictions faithfully; never smooth over or correct suspicious statements.\n"
            "Courtroom Register: Distinguish polite/formal courtroom address (Judge, Defense, "
            "Prosecutor, Witness) from casual sidekick banter, snarky internal thoughts, and "
            "sudden emotional outbursts or panicked stutters.\n"
            "Style & Wordplay: Keep dialogue punchy, theatrical, and witty; translate iconic "
            "courtroom interjections and character catchphrases with dramatic impact, and adapt "
            "puns naturally into the target language without adding translator notes.\n"
            "Formatting: Keep lines concise for overlay readability, preserve speaker prefixes "
            "and parenthetical thoughts, and output only the translation."
        ),
    },
    {
        "id": "visual_novel",
        "name": "Visual Novel",
        "context": (
            "Medium: Narrative visual novel.\n"
            "Voice & Register: Translate dialogue naturally in character, preserving emotional "
            "subtext, speech quirks, hesitation, and formality shifts between speakers.\n"
            "Narration vs. Speech: Distinguish descriptive narration and inner monologue from "
            "spoken lines; keep pacing natural and expressive.\n"
            "Honorifics & Idioms: Reflect social distance and relationships naturally in the "
            "target language; adapt idioms without literal awkwardness or translator notes.\n"
            "Formatting: Keep lines concise for subtitle readability, preserve speaker tags "
            "and line breaks, and output only the translation."
        ),
    },
    {
        "id": "jrpg",
        "name": "JRPG / Fantasy",
        "context": (
            "Medium: Fantasy / Japanese RPG.\n"
            "Tone: Balance lively party banter with dramatic story cutscenes and formal or "
            "archaic lore/worldbuilding text.\n"
            "Mechanics & UI: Keep skill names, item descriptions, status effects, and quest "
            "objectives clear, concise, and mechanically accurate (preserve numbers and stats).\n"
            "Consistency: Keep recurring factions, places, and magic/ability terminology "
            "consistent across dialogue and menus.\n"
            "Formatting: Match terse UI phrasing for menus/combat and output only the translation."
        ),
    },
    {
        "id": "mystery",
        "name": "Mystery / Detective",
        "context": (
            "Medium: Mystery / detective adventure game.\n"
            "Accuracy: Clues, alibis, timestamps, physical evidence, and witness accounts are "
            "puzzle-critical—preserve exact wording, ambiguity, and potential contradictions "
            "without over-explaining or spoiling deductions.\n"
            "Tone: Maintain a grounded, investigative, suspenseful tone; reflect evasive, "
            "nervous, or guarded speech accurately.\n"
            "Formatting: Keep lines clear and concise for overlay reading and output only the translation."
        ),
    },
    {
        "id": "action_ui",
        "name": "Action / Roguelike UI",
        "context": (
            "Medium: Action / roguelike game UI and combat dialogue.\n"
            "Clarity: Translate tooltips, weapon/relic effects, buffs, debuffs, and tutorial "
            "prompts crisply and idiomatically; preserve percentages, durations, and numeric stats verbatim.\n"
            "Tone: Keep combat callouts and short NPC remarks punchy and high-energy.\n"
            "Formatting: Favor short, scannable UI phrasing and output only the translation."
        ),
    },
    {
        "id": "manga",
        "name": "Manga / Comic",
        "context": (
            "Medium: Manga / comic speech bubbles and narration boxes.\n"
            "Cadence: Keep dialogue conversational, punchy, and compact to fit tight speech "
            "bubbles; match expressive shifts in emotion, humor, and emphasis.\n"
            "Sound Effects: Translate onomatopoeia and SFX concisely when present without "
            "adding explanations or translator notes.\n"
            "Formatting: Output only the translation."
        ),
    },
)


def list_context_presets() -> list[dict[str, str]]:
    """Return a copy of all built-in context presets."""
    return [dict(p) for p in CONTEXT_PRESETS]


def get_context_preset(preset_id: str) -> dict[str, str] | None:
    """Look up a preset by id (case-insensitive)."""
    key = (preset_id or "").strip().lower()
    for p in CONTEXT_PRESETS:
        if p["id"] == key:
            return dict(p)
    return None
