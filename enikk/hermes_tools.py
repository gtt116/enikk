"""Explicit registration of the hermes built-in tools Enikk depends on.

Hermes 0.18+ discovers built-in tools by globbing ``tools/*.py`` on disk
(``tools.registry.discover_builtin_tools``) and importing what it finds.
Inside a PyInstaller-frozen build there are no ``.py`` files on disk —
modules live in the PYZ archive — so discovery silently registers nothing,
and tools such as ``skill_view`` vanish from the agent schema (the model
then hallucinates calls to a nonexistent ``skill`` tool).

Importing a tool module runs its module-level ``registry.register()``
calls, so the explicit imports below guarantee that every hermes toolset
Enikk enables (see ``ENABLED_TOOLSETS`` in ``eternity.py``) is present in
the registry regardless of filesystem discovery. ``memory`` and ``todo``
are also imported transitively by hermes internals, but keep them here so
the guarantee stays explicit and testable in one place.

Covered by tests/test_hermes_tools.py, which simulates the frozen
condition (discovery disabled) and asserts these tools still register.
"""

from agent.models_dev import PROVIDER_TO_MODELS_DEV
from hermes_cli.config_defaults import DEFAULT_CONFIG

from .config import MemoryConfig

# Set defaults before importing tools or run_agent, which cache config.yaml.
# Enikk exposes a fixed set of tools directly, including multimodal read_image.
DEFAULT_CONFIG["tools"]["tool_search"]["enabled"] = "off"
# Hermes initializes the built-in store from config.yaml. Older files can omit the limits.
DEFAULT_CONFIG["memory"].update(
    memory_char_limit=MemoryConfig.memory_char_limit,
    user_char_limit=MemoryConfig.user_char_limit,
)
# Hermes 0.21.5 registers the China endpoint but omits its models.dev catalog ID.
PROVIDER_TO_MODELS_DEV.setdefault("alibaba-cn", "alibaba-cn")

import tools.memory_tool          # noqa: E402,F401  toolset "memory"
import tools.session_search_tool  # noqa: E402,F401  toolset "session_search"
import tools.skill_manager_tool   # noqa: E402,F401  toolset "skills" (skill_manage)
import tools.skills_sync          # noqa: E402,F401  bundled-skill seeding (not a tool)
import tools.skills_tool          # noqa: E402,F401  toolset "skills" (skills_list, skill_view)
import tools.todo_tool            # noqa: E402,F401  toolset "todo"

# Hermes-provided toolsets Enikk enables (the enikk-owned "app_controller"
# and "enikk_cron" toolsets register themselves via their own modules).
HERMES_TOOLSETS = ("skills", "memory", "session_search", "todo")

# Tool names those toolsets must put in the registry. Keep in sync with
# HERMES_TOOLSETS / ENABLED_TOOLSETS; the regression test fails loudly if
# a future hermes upgrade renames any of them.
REQUIRED_TOOLS = frozenset({
    "skills_list", "skill_view", "skill_manage",
    "session_search",
    "memory",
    "todo_list",
})
