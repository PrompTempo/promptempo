"""Adapter registry. Order sets each tool's color slot in charts, so keep it stable."""
from __future__ import annotations

from .adapters.aider import Aider
from .adapters.amp import Amp
from .adapters.antigravity import Antigravity
from .adapters.claude_code import ClaudeCode
from .adapters.cline import adapters as cline_family
from .adapters.codex import Codex
from .adapters.continue_dev import Continue
from .adapters.copilot_cli import CopilotCLI
from .adapters.crush import Crush
from .adapters.cursor import Cursor
from .adapters.droid import Droid
from .adapters.gemini_cli import GeminiCLI
from .adapters.goose import Goose
from .adapters.kimi import Kimi
from .adapters.opencode import OpenCode
from .adapters.pi import OpenClaw, Pi
from .adapters.qwen import Qwen
from .adapters.vscode_chat import VSCodeCopilot
from .adapters.windsurf import Windsurf
from .adapters.zed import Zed
from .base import Adapter


def all_adapters() -> list[Adapter]:
    return [ClaudeCode(), Antigravity(), Codex(), Cursor(), GeminiCLI(), VSCodeCopilot(), Windsurf(), OpenCode(), *cline_family(),
            CopilotCLI(), Qwen(), Amp(), Droid(), Goose(), Crush(), Kimi(), Pi(), OpenClaw(), Aider(), Continue(), Zed()]


def tool_names() -> dict[str, str]:
    return {a.id: a.name for a in all_adapters()}
