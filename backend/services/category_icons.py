"""An emoji for every category, so no line of the ledger is ever blank.

A category made by hand or brought in by an import often has none, and a list
where half the rows have a picture and half have a gap is slower to read than
one with no pictures at all.

What the person chose always wins and is never written over: this only decides
what to SHOW. The stored icon stays empty, so choosing one later, or taking it
off again, still means what it meant.
"""
import re
from typing import Optional

from services.finance_defaults import EXPENSE_DEFAULTS, INCOME_DEFAULTS

FALLBACK = "🏷️"

# Everyday words the starter set has no line for. Whole words only: "car" is
# not in "care" and "bus" is not in "business".
_WORDS = {
    "🍽️": "restaurant cafe dining", "🛒": "grocery supermarket market bazaar",
    "🍜": "meal meals eating", "🥤": "drink drinks water juice", "🍞": "bread bakery",
    "🍎": "fruit fruits vegetables", "🍖": "meat",
    "🚌": "bus metro subway train transportation", "🚗": "car auto vehicle", "⛽": "petrol benzin",
    "✈️": "trip flight flights vacation holiday", "🏨": "hotel",
    "🏠": "house household apartment housing", "🔌": "utilities utility bills bill",
    "📱": "mobile phone sim", "🌐": "wifi",
    "👕": "clothing apparel", "💻": "tech laptop computer gadgets", "💄": "cosmetics makeup",
    "✂️": "haircut barber", "💊": "medicine medical healthcare", "🏋️": "sport sports fitness",
    "🎓": "education school university study exam exams", "📖": "book",
    "🎬": "entertainment movies movie", "🎵": "music", "🎮": "game", "🎉": "party fun",
    "👥": "friends social", "❤️": "wife husband", "👨‍👩‍👧": "parents mother father mom dad",
    "👶": "baby kids", "🤲": "donation donations sadaqah zakat", "🎁": "present presents",
    "💼": "work job wage wages", "💵": "cash allowance pocket", "🏦": "bank savings",
    "🤝": "loan debt lent borrowed", "📈": "investments stocks dividend dividends crypto",
    "🧾": "fee commission", "🏛️": "taxes", "❓": "unknown misc miscellaneous others",
}


def _build() -> dict:
    out = {word: icon for icon, words in _WORDS.items() for word in words.split()}
    # The starter set last, so a name it uses looks the same whether the
    # category was planted or typed. Parents after children: "Gifts" is a
    # line under Shopping, "Food" is a line of its own.
    for tree in (INCOME_DEFAULTS, EXPENSE_DEFAULTS):
        for _, _, kids in tree:
            out.update({kid.lower(): icon for kid, icon in kids})
        out.update({name.lower(): icon for name, icon, _ in tree})
    return out


_KNOWN = _build()


def guess(name: Optional[str]) -> Optional[str]:
    """The whole name first, then the first word in it that means something."""
    text = (name or "").strip().lower()
    if text in _KNOWN:
        return _KNOWN[text]
    return next((_KNOWN[w] for w in re.findall(r"\w+", text) if w in _KNOWN), None)


def shown(category) -> str:
    """Theirs, or one that fits the name, or its parent's, or a plain tag."""
    if category is None:
        return FALLBACK
    return (category.icon or guess(category.name)
            or (shown(category.parent) if category.parent_id and category.parent else FALLBACK))
