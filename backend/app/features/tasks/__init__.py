"""Tasks feature: projects, tasks, dependencies, quick add and the Today view."""

from app.core.features import Feature
from app.features.tasks.api import router

feature = Feature(name="tasks", router=router)
