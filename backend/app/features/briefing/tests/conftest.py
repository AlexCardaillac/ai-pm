"""Briefing test helpers: scripted models for the writer (never a real one)."""

from collections.abc import Iterator
from dataclasses import dataclass, field

import pytest

from app.core.fake_llm import ScriptedChatModel, ScriptStep
from app.core.llm import ModelSet, NamedModel
from app.features.briefing.writer import use_models


@dataclass
class Models:
    planning: list[ScriptStep] = field(default_factory=list[ScriptStep])
    routine: list[ScriptStep] = field(default_factory=list[ScriptStep])
    set: ModelSet | None = None

    def scripted(self, role: str) -> ScriptedChatModel:
        assert self.set is not None
        model = getattr(self.set, role).model
        assert isinstance(model, ScriptedChatModel)
        return model


@pytest.fixture
def models() -> Iterator[Models]:
    """`models.planning` / `models.routine`: steps the two models will take, in order."""
    scripts = Models()
    planning = ScriptedChatModel(steps=[])
    routine = ScriptedChatModel(steps=[])
    planning.steps = scripts.planning  # share the lists, so steps added later are seen
    routine.steps = scripts.routine
    scripts.set = ModelSet(
        routine=NamedModel("routine-m", routine), planning=NamedModel("planning-m", planning)
    )
    with use_models(scripts.set):
        yield scripts
