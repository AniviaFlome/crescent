"""Built-in LLM context and glossary presets for common games and genres."""
from __future__ import annotations

CONTEXT_PRESETS: tuple[dict[str, str], ...] = (
    {
        "id": "ace_attorney",
        "name": "Ace Attorney",
        "context": (
            "Courtroom mystery visual novel (Ace Attorney / Gyakuten Saiban). "
            "Keep courtroom drama punchy, witty, and natural; preserve puns, "
            "exclamations, and character speech quirks."
        ),
        "glossary": (
            "成歩堂 龍一 = Phoenix Wright\n"
            "成歩堂 = Wright\n"
            "綾里 真宵 = Maya Fey\n"
            "綾里 千尋 = Mia Fey\n"
            "綾里 春美 = Pearl Fey\n"
            "御剣 怜侍 = Miles Edgeworth\n"
            "御剣 = Edgeworth\n"
            "糸鋸 圭介 = Dick Gumshoe\n"
            "狩魔 豪 = Manfred von Karma\n"
            "狩魔 冥 = Franziska von Karma\n"
            "ゴドー = Godot\n"
            "王泥喜 法介 = Apollo Justice\n"
            "希月 心音 = Athena Cykes\n"
            "異議あり！ = Objection!\n"
            "待った！ = Hold it!\n"
            "くらえ！ = Take that!\n"
            "法廷記録 = Court Record\n"
            "弁護人 = Defense\n"
            "検事 = Prosecutor\n"
            "裁判長 = Judge\n"
            "証人 = Witness\n"
            "尋問 = Cross-Examination"
        ),
    },
    {
        "id": "visual_novel",
        "name": "Visual Novel",
        "context": (
            "Visual novel dialogue. Translate naturally in character, preserving "
            "tone, emotional nuance, and speaker quirks. Keep lines concise for "
            "subtitle readability."
        ),
        "glossary": "",
    },
    {
        "id": "jrpg",
        "name": "JRPG / Fantasy",
        "context": (
            "Fantasy RPG game. Keep item names, skill names, party banter, and "
            "lore terms consistent. Match concise UI phrasing for menus and combat."
        ),
        "glossary": (
            "魔力 = MP\n"
            "体力 = HP\n"
            "経験値 = EXP\n"
            "ギルド = Guild\n"
            "魔王 = Demon Lord\n"
            "勇者 = Hero"
        ),
    },
    {
        "id": "mystery",
        "name": "Mystery / Detective",
        "context": (
            "Mystery / detective adventure game. Keep clues, alibis, timelines, "
            "and logical deductions accurate and unambiguous. Preserve suspense."
        ),
        "glossary": (
            "証拠 = Evidence\n"
            "証言 = Testimony\n"
            "容疑者 = Suspect\n"
            "アリバイ = Alibi\n"
            "推理 = Deduction"
        ),
    },
    {
        "id": "action_ui",
        "name": "Action / Roguelike UI",
        "context": (
            "Action / roguelike game. Translate terse UI labels, tooltips, "
            "status effects, and item descriptions crisply and idiomatically."
        ),
        "glossary": (
            "攻撃力 = Attack\n"
            "防御力 = Defense\n"
            "会心率 = Crit Rate\n"
            "状態異常 = Status Effect\n"
            "クールダウン = Cooldown"
        ),
    },
    {
        "id": "manga",
        "name": "Manga / Comic",
        "context": (
            "Manga / comic speech bubbles. Keep dialogue punchy, conversational, "
            "and natural for tight bubbles; translate sound effects concisely."
        ),
        "glossary": "",
    },
)


def list_context_presets() -> list[dict[str, str]]:
    """Return a copy of all built-in context & glossary presets."""
    return [dict(p) for p in CONTEXT_PRESETS]


def get_context_preset(preset_id: str) -> dict[str, str] | None:
    """Look up a preset by id (case-insensitive)."""
    key = (preset_id or "").strip().lower()
    for p in CONTEXT_PRESETS:
        if p["id"] == key:
            return dict(p)
    return None
