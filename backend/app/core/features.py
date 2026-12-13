"""Feature manifest and registry.

Each package under `app/features/` exposes `feature = Feature(...)` in its `__init__.py`.
`FEATURES` in `.env` decides which load. Fields are added as milestones need them:
`mcp`, `requires_approval`, `prompt_snippet` and `describe_action` arrived with the agent
(M3), `rules` with notifications (M4), `public_router` with Google (M5). See
docs/DECISIONS.md.
"""

import importlib
import pkgutil
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from fastapi import APIRouter
from fastmcp import FastMCP
from pydantic import BaseModel

from app.core.events import EventHandler, Subscription
from app.core.notifications import Rule

FEATURES_PACKAGE = "app.features"


class FeatureError(RuntimeError):
    """A feature can't be loaded. Raised at startup with a message for the owner."""


# One line for the approval card and notification, e.g. 'Delete "Make figures" (task 12)'.
# Returns None to fall back to the tool name and arguments.
type ActionDescriber = Callable[[str, Mapping[str, Any]], Awaitable[str | None]]


def _no_subscribers() -> dict[str, tuple[EventHandler, ...]]:
    return {}


@dataclass(frozen=True)
class Feature:
    name: str
    depends_on: tuple[str, ...] = ()
    router: APIRouter | None = None  # mounted under /api, behind the session cookie
    # Mounted under /api with no session check, for redirects from other sites (an OAuth
    # callback can't carry the SameSite=Strict cookie). Each route must check its own input.
    public_router: APIRouter | None = None
    subscribers: Mapping[str, tuple[EventHandler, ...]] = field(default_factory=_no_subscribers)
    settings_model: type[BaseModel] | None = None
    mcp: FastMCP | None = None  # mounted at /mcp/<name>/; its tools are given to the agent
    requires_approval: frozenset[str] = frozenset()  # tool names the owner must approve
    prompt_snippet: str | None = None  # appended to the agent's system prompt
    describe_action: ActionDescriber | None = None  # for this feature's gated tools
    rules: tuple[Rule, ...] = ()  # notification rules (app.core.notifications)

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


def all_rules(features: Sequence[Feature]) -> list[Rule]:
    """Every enabled feature's notification rules. Rule names must be unique."""
    rules: list[Rule] = []
    seen: set[str] = set()
    for feature in features:
        for rule in feature.rules:
            if rule.name in seen:
                raise FeatureError(f"Two notification rules are named {rule.name!r}")
            seen.add(rule.name)
            rules.append(rule)
    return rules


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
