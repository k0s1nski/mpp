"""Which tools a caller gets, and running one (ADR 0028): read tools for everyone, action tools that only
propose for members and admins."""

from __future__ import annotations

from typing import Any

from auth.dependency import AccountScope
from services.assistant.actions import action_tools
from services.assistant.tools import READ_TOOLS, Tool, ToolContext, ToolError


def tools_for(scope: AccountScope) -> tuple[Tool, ...]:
    return READ_TOOLS + action_tools(scope)


def run_tool(ctx: ToolContext, name: str, raw_args: Any) -> Any:
    """Validate the model's arguments and run the tool; any refusal is a ToolError."""
    tool = next((item for item in tools_for(ctx.scope) if item.name == name), None)
    if tool is None:
        raise ToolError(f"Outil inconnu : {name}.")
    try:
        args = tool.args.model_validate(raw_args or {})
    except ValueError as error:
        raise ToolError(f"Paramètres invalides pour {name} : {error}") from None
    return tool.run(ctx, args)
