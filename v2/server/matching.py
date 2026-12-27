"""Finds which text a learner's words belong to, by the words they share.

A word counts for more when few of the texts use it (inverse document frequency). This finds
"Ashoka" or "camels" at once, and it stops the language model from crediting an idea that the
learner never spoke about.
"""

from __future__ import annotations

from math import log
import re

FILLER = set("""a about also am an and another are as at be because been but by can could dad did different do does doing done don else for from get
give go going had has have he help her here him his how i if in into is it its just know learn learning lesson let like ll look lot make maybe me more my need no
not now of oh ok okay on one or other our out over part please question re really say see she should show so some something still study subject
take talk teach tell than thank that the their them then there these they thing think this those to today too topic try uh um up us use very wait want was way we well were
what when where which who whole why will with would yes yet you your called means mean each every all many first new two""".split())


def stem(word: str) -> str:
    for ending, least in (("ies", 5), ("ing", 6), ("ed", 5), ("es", 5), ("s", 4)):
        if word.endswith(ending) and len(word) >= least and not word.endswith("ss"):
            return word[: -len(ending)] + ("y" if ending == "ies" else "")
    return word


def content(text: str) -> set[str]:
    return {stem(word).rstrip("e") for word in re.findall(r"[a-z]+", text.lower()) if word not in FILLER and len(word) > 1}


def scores(heard: str, texts: list[str]) -> list[float]:
    """For each text, the summed rarity of the words it shares with what was heard."""
    said, sets = content(heard), [content(text) for text in texts]
    rarity = {word: log(1 + len(texts) / count) for word in said if (count := sum(word in words for words in sets))}
    return [sum(rarity[word] for word in said & words) for words in sets]
