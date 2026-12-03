"""Model factory: the one file that changes to switch providers (docs/PLAN.md, Agent).

Roles: `routine` (cheap, most turns), `planning` (stronger, planning-style messages) and
an optional `fallback` from another provider for when the routine model is rate limited.
"""

from dataclasses import dataclass

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

from app.config import Settings
from app.core.errors import AppError
from app.core.fake_llm import KeywordFakeModel

MAX_RETRIES = 4


class ModelNotConfigured(AppError):
    status_code = 503
    code = "model_not_configured"


@dataclass(frozen=True)
class NamedModel:
    name: str  # as configured, e.g. "gemini-3.5-flash-lite"; logged in agent.run_completed
    model: BaseChatModel


@dataclass(frozen=True)
class ModelSet:
    routine: NamedModel
    planning: NamedModel
    fallback: NamedModel | None = None


def _gemini(name: str, settings: Settings) -> NamedModel:
    from langchain_google_genai import ChatGoogleGenerativeAI

    assert settings.gemini_api_key is not None
    # temperature=None: newer Gemini models reject custom sampling settings.
    model = ChatGoogleGenerativeAI(
        model=name,
        google_api_key=settings.gemini_api_key,
        temperature=None,
        max_retries=MAX_RETRIES,
    )
    return NamedModel(name, model)


def build_models(settings: Settings) -> ModelSet:
    if settings.agent_fake_model:
        fake = KeywordFakeModel()
        return ModelSet(NamedModel("fake-routine", fake), NamedModel("fake-planning", fake))
    if settings.gemini_api_key is None:
        raise ModelNotConfigured("GEMINI_API_KEY is not set in .env, so the assistant is off.")
    fallback = None
    if settings.llm_fallback:
        model = init_chat_model(settings.llm_fallback, temperature=None, max_retries=MAX_RETRIES)
        fallback = NamedModel(settings.llm_fallback, model)
    return ModelSet(
        routine=_gemini(settings.llm_routine_model, settings),
        planning=_gemini(settings.llm_planning_model, settings),
        fallback=fallback,
    )
