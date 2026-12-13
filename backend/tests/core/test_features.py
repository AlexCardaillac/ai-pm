import pytest
from fastapi import APIRouter

from app.core.features import Feature, FeatureError, discover_feature_names, load_features


def _resolver(*features: Feature):
    by_name = {feature.name: feature for feature in features}

    def resolve(name: str) -> Feature:
        if name not in by_name:
            raise FeatureError(f"Unknown feature {name!r}")
        return by_name[name]

    return resolve


def test_loads_features_in_the_given_order() -> None:
    tasks = Feature(name="tasks", router=APIRouter())
    briefing = Feature(name="briefing", depends_on=("tasks",))

    loaded = load_features(["tasks", "briefing"], resolve=_resolver(tasks, briefing))

    assert [f.name for f in loaded] == ["tasks", "briefing"]


def test_missing_dependency_is_a_clear_startup_error() -> None:
    briefing = Feature(name="briefing", depends_on=("tasks",))

    with pytest.raises(FeatureError, match=r"'briefing' depends on 'tasks'.*FEATURES"):
        load_features(["briefing"], resolve=_resolver(briefing))


def test_unknown_feature_is_an_error() -> None:
    with pytest.raises(FeatureError, match="Unknown feature 'nope'"):
        load_features(["nope"], resolve=_resolver())


def test_duplicate_feature_is_an_error() -> None:
    tasks = Feature(name="tasks")
    with pytest.raises(FeatureError, match="more than once"):
        load_features(["tasks", "tasks"], resolve=_resolver(tasks))


def test_manifest_name_must_match_package() -> None:
    def resolve(_: str) -> Feature:
        return Feature(name="other")

    with pytest.raises(FeatureError, match="declares name 'other'"):
        load_features(["tasks"], resolve=resolve)


def test_real_registry_finds_the_tasks_package() -> None:
    assert "tasks" in discover_feature_names()
    [tasks] = load_features(["tasks"])
    assert tasks.name == "tasks"
    assert tasks.router is not None


def test_real_registry_reports_unknown_package() -> None:
    with pytest.raises(FeatureError, match=r"no package app\.features\.does_not_exist"):
        load_features(["does_not_exist"])
