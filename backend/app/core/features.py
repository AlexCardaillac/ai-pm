"""Feature manifest and registry.

Each package under `app/features/` exposes `feature = Feature(...)` in its `__init__.py`.
`FEATURES` in `.env` decides which load. Fields are added as milestones need them:
`mcp`, `requires_approval` and `prompt_snippet` arrive with the agent (M3), `rules` with
notifications (M4). See docs/DECISIONS.md.
"""

import importlib
import pkgutil
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.events import EventHandler, Subscription

FEATURES_PACKAGE = "app.features"


class FeatureError(RuntimeError):
    """A feature can't be loaded. Raised at startup with a message for the owner."""


def _no_subscribers() -> dict[str, tuple[EventHandler, ...]]:
    return {}


@dataclass(frozen=True)
class Feature:
    name: str
    depends_on: tuple[str, ...] = ()
    router: APIRouter | None = None  # mounted under /api, behind the session cookie
    subscribers: Mapping[str, tuple[EventHandler, ...]] = field(default_factory=_no_subscribers)
    settings_model: type[BaseModel] | None = None

    def subscriptions(self) -> list[Subscription]:
        """One durable subscription (with its own cursor) per event type and handler."""
        return [
            Subscription(
                name=f"{self.name}:{event_type}:{handler.__module__}.{handler.__qualname__}",
                event_types=frozenset({event_type}),
                handler=handler,
            )
            for event_type, handlers in self.subscribers.items()
            for handler in handlers
        ]


def import_feature(name: str) -> Feature:
    module_name = f"{FEATURES_PACKAGE}.{name}"
    try:
        module = importlib.import_module(module_name)
    except ModuleNotFoundError as exc:
        if exc.name == module_name:
            raise FeatureError(f"Unknown feature {name!r}: no package {module_name}") from exc
        raise
    feature: object = getattr(module, "feature", None)
    if not isinstance(feature, Feature):
        raise FeatureError(f"{module_name} must define `feature = Feature(...)`")
    return feature


def discover_feature_names() -> list[str]:
    """Every feature package, enabled or not (Alembic needs all of their models)."""
    package = importlib.import_module(FEATURES_PACKAGE)
    return sorted(info.name for info in pkgutil.iter_modules(package.__path__) if info.ispkg)


def load_features(
    names: Sequence[str], *, resolve: Callable[[str], Feature] = import_feature
) -> list[Feature]:
    """Load features in the given order and check that their dependencies are enabled."""
    loaded: list[Feature] = []
    seen: set[str] = set()
    for name in names:
        if name in seen:
            raise FeatureError(f"Feature {name!r} is listed more than once in FEATURES")
        seen.add(name)
        feature = resolve(name)
        if feature.name != name:
            raise FeatureError(f"Package {name!r} declares name {feature.name!r}")
        loaded.append(feature)
    for feature in loaded:
        for dependency in feature.depends_on:
            if dependency not in seen:
                raise FeatureError(
                    f"Feature {feature.name!r} depends on {dependency!r}, which is not "
                    f"enabled. Add it to FEATURES in .env."
                )
    return loaded
