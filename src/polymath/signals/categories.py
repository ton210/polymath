"""Keyword classification of a market into a broad category, pre-research.

Gamma exposes no reliable market-level category, so we bucket from the question
(and slug) text. Order matters: specific categories are tested before broad ones
(sports keys on generic words like 'win'/'vs'), so e.g. an election market lands
in politics, not sports.
"""
from __future__ import annotations

import re

_ORDERED = [
    ("weather", r"temperature|°\s*[cf]\b|celsius|fahrenheit|highest temp|lowest temp|rainfall|snowfall"),
    ("crypto", r"\bbitcoin\b|\bethereum\b|\bsolana\b|\bdogecoin\b|\bxrp\b|\bcrypto\b|up or down"),
    ("economics", r"\bfed\b|federal reserve|interest rate|rate cut|rate hike|\bcpi\b|inflation|"
                  r"\bgdp\b|jobs report|unemployment|recession|jerome powell|\bfomc\b"),
    ("geopolitics", r"ceasefire|invasion|invade|missile|sanction|treaty|\bnato\b|\bgaza\b|"
                    r"\bukraine\b|\brussia\b|\bisrael\b|\biran\b|hostage|nuclear|air ?strike"),
    ("politics", r"\belection\b|nominee|nomination|primary|\bsenate\b|\bgovernor\b|\bpresident\b|"
                 r"congress|democrat|republican|\bgop\b|parliament|prime minister|impeach|"
                 r"ballot|referendum|confirm(ed|ation)?\b"),
    ("culture", r"\balbum\b|box office|grammy|oscar|billboard|spotify|netflix|gta|"
                r"rotten tomatoes|celebrity|\bmovie\b"),
    ("sports", r"\bwin\b|\bvs\.?\b|\bfc\b|\bcup\b|league|\bmatch\b|leading at|both teams|"
               r"to score|\bnba\b|\bnfl\b|\bmlb\b|\bufc\b|\bf1\b|playoff|championship|halftime"),
]
_COMPILED = [(name, re.compile(pat, re.I)) for name, pat in _ORDERED]


def classify_category(question: str, slug: str = "") -> str:
    text = f"{question} {slug}"
    for name, rx in _COMPILED:
        if rx.search(text):
            return name
    return "other"
