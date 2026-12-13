"""Briefing feature: the weekday morning briefing (the tutorial's part2/briefing.py as a
notification rule), its card on Today and its time in Settings."""

from app.core.features import Feature
from app.features.briefing.api import router
from app.features.briefing.rules import RULES

feature = Feature(name="briefing", depends_on=("tasks", "chat"), router=router, rules=RULES)
