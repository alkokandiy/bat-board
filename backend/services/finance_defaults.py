"""The starter set of categories, and planting it.

Why this exists: until now the only way to get a category was to import one,
so a new ledger opened with an empty dropdown and no hint of what to put in
it. Worse, the set that arrived with an import is whatever the old app had —
which is why "lunch" was nowhere to be found.

How the set was chosen. The top level is the shape every personal-finance
app converges on, because it is the shape of a household's outgoings rather
than of anyone's taste: food, getting about, the roof, things bought, health,
learning, time off, people you support, the cost of money itself. The second
level only goes as deep as a question someone actually asks. "How much on
food" is a question; so is "how much of that was eating out rather than
groceries" — the two answers lead to different decisions. "How much on
Tuesdays" is not, and no amount of subcategories would answer it.

Two rules held throughout, both learned the hard way in this project:

- **One level deep.** Food > Lunch, never Food > Out > Lunch > Drinks. A
  deeper tree is a filing problem wearing the costume of a feature, and the
  cost lands every single time something is recorded.
- **Nothing here is binding.** Every line can be renamed, re-emojied, moved
  or put away, and putting one away leaves every past record still reading
  its name. A starter set that cannot be edited is just somebody else's
  opinion about your money.

Meals are split out deliberately. Breakfast, lunch and dinner are the rows a
person actually types several times a day, and the rhythm of them is the one
spending pattern most people can change the week they see it.
"""

# (name, icon, [(subcategory, icon), ...])
EXPENSE_DEFAULTS = [
    ("Food", "🍜", [
        ("Breakfast", "🥐"), ("Lunch", "🍛"), ("Dinner", "🍲"),
        ("Snacks", "🍫"), ("Coffee", "☕"), ("Groceries", "🛒"),
        ("Delivery", "🛵"), ("Eating out", "🍽️"),
    ]),
    ("Transport", "🚕", [
        ("Taxi", "🚖"), ("Fuel", "⛽"), ("Public transport", "🚌"),
        ("Parking", "🅿️"), ("Repairs", "🔧"), ("Car payment", "🚗"),
    ]),
    ("Home", "🏠", [
        ("Rent", "🔑"), ("Electricity", "💡"), ("Water", "🚿"),
        ("Gas", "🔥"), ("Internet", "🌐"), ("Phone", "📱"),
        ("Repairs", "🛠️"), ("Furniture", "🛋️"),
    ]),
    ("Shopping", "🛍️", [
        ("Clothes", "👕"), ("Shoes", "👟"), ("Electronics", "💻"),
        ("Household", "🧻"), ("Gifts", "🎁"), ("Beauty", "💈"),
    ]),
    ("Health", "💊", [
        ("Pharmacy", "💉"), ("Doctor", "🩺"), ("Dentist", "🦷"),
        ("Gym", "🏋️"), ("Insurance", "🛡️"),
    ]),
    ("Learning", "🎓", [
        ("Courses", "📚"), ("Books", "📖"), ("Tuition", "🏫"),
        ("Software", "🧰"),
    ]),
    ("Leisure", "🎬", [
        ("Cinema", "🍿"), ("Games", "🎮"), ("Hobbies", "🎸"),
        ("Travel", "✈️"), ("Events", "🎟️"), ("Subscriptions", "📺"),
    ]),
    ("People", "👨‍👩‍👧", [
        ("Family", "❤️"), ("Children", "🧸"), ("Pets", "🐾"),
        ("Charity", "🤲"),
    ]),
    # The cost of money itself. It is spending, and hiding it inside "other"
    # is how a fee nobody looks at runs for a year.
    ("Money", "🏦", [
        ("Fees", "🧾"), ("Interest", "📉"), ("Tax", "🏛️"),
    ]),
    ("Other", "❓", []),
]

INCOME_DEFAULTS = [
    ("Salary", "💼", []),
    ("Bonus", "🎯", []),
    ("Freelance", "💻", []),
    ("Business", "🏪", []),
    ("Investment", "📈", []),
    ("Gift", "🎁", []),
    ("Refund", "↩️", []),
    ("Other", "❓", []),
]


def plant(db, user, finance_service) -> int:
    """Create whatever of the starter set this person does not already have.

    Matched by name within a kind, case-insensitively, so running it on a
    ledger that already came in from an import adds the missing meals rather
    than a second "Food" beside the first. Safe to run repeatedly — it is
    called on first use and can be offered again later.
    """
    import models

    existing = {}
    for cat in db.query(models.FinanceCategory).filter(
            models.FinanceCategory.owner_id == user.id).all():
        existing[(cat.kind, cat.parent_id, cat.name.strip().lower())] = cat

    created = 0
    for kind, tree in (("expense", EXPENSE_DEFAULTS), ("income", INCOME_DEFAULTS)):
        for name, icon, kids in tree:
            parent = existing.get((kind, None, name.lower()))
            if parent is None:
                parent = finance_service.create_category(db, user, name, kind, icon)
                existing[(kind, None, name.lower())] = parent
                created += 1
            for kid_name, kid_icon in kids:
                if existing.get((kind, parent.id, kid_name.lower())) is None:
                    kid = finance_service.create_category(
                        db, user, kid_name, kind, kid_icon, parent.id)
                    existing[(kind, parent.id, kid_name.lower())] = kid
                    created += 1
    return created
