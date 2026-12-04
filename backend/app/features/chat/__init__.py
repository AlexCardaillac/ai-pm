"""Chat feature: threads, the streaming chat endpoint, approvals and usage totals.

The agent itself is core (app.core.agent); its tools come from the other features' MCP
servers, so this feature has no MCP server of its own.
"""

from app.core.features import Feature
from app.features.chat.api import router
from app.features.chat.rules import RULES

feature = Feature(name="chat", router=router, rules=RULES)
