"""Tasks feature: projects, tasks, dependencies, quick add, the Today view and the agent's
task tools (MCP server at /mcp/tasks/)."""

from app.core.features import Feature
from app.features.tasks.api import router
from app.features.tasks.rules import RULES
from app.features.tasks.tools import describe_action, mcp

PROMPT_SNIPPET = """Tasks:
- For "what should I do first / next?", call suggest_next_tasks and use its order and
  reasons. For "in what order?", call dependency_order. For "what's on today?", call
  today_summary. Don't rank, order or count tasks yourself.
- To find a task by its words, call list_tasks with query.
- When adding a task, the title is a few words saying what to do; the rest of what the owner
  said (context, details, names, links) goes in notes, without losing or inventing anything."""

feature = Feature(
    name="tasks",
    router=router,
    mcp=mcp,
    requires_approval=frozenset({"delete_task"}),
    prompt_snippet=PROMPT_SNIPPET,
    describe_action=describe_action,
    rules=RULES,
)
