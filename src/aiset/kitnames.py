"""Which skill and connector names may go into an agent file (kit.py checks them, sync_names writes them).

Own module so that kit (which calls sync_names) and sync_names (which writes the names) don't import each other.
"""
import re

# Skill and connector names go into the agent file's YAML frontmatter (`tools:`) and, with their why, into its body.
# The CLI's input may come from the PM, which reads repo docs, so it is untrusted: a newline there could add a
# frontmatter key such as `hooks:`, which Claude Code runs. MCP server names may also hold spaces, as
# `claude mcp list` shows "claude.ai Claude Docs". Use with fullmatch: with match, `$` would accept a trailing newline.
KIT_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.:@/-]{0,99}$")
MCP_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.:@/ -]{0,99}$")
MCP_TOOL = re.compile(r"^mcp__[A-Za-z0-9_-]{1,95}$")
UNSAFE = re.compile(r'["\\\x00-\x1f\x7f]')  # breaks a YAML line or a double-quoted value (quote, escape, newline)


def safe_name(name, mcp=False):
    """True when a skill (or, with mcp, a connector) name can go into an agent file as it is."""
    if not isinstance(name, str):
        return False
    if mcp:
        return bool(MCP_TOOL.fullmatch(name) if name.startswith("mcp__") else MCP_NAME.fullmatch(name))
    return bool(KIT_NAME.fullmatch(name))


def safe_why(why):
    """True when a why can go into an agent file: one line, and no HTML comment marks. sync_names finds its section by
    the comments around it, so an end marker inside a why would cut the section short and leave the rest for good."""
    return isinstance(why, str) and not UNSAFE.search(why) and "<!--" not in why and "-->" not in why


def mcp_prefix(server):
    """The `tools:` entry that allows every tool of an MCP server: mcp__<name with other characters as _>.
    An mcp__ name is kept as given (one tool, or a server's prefix), with the same characters replaced."""
    if server.startswith("mcp__"):
        server = server[len("mcp__"):]
    return "mcp__" + re.sub(r"[^A-Za-z0-9_-]", "_", server)
