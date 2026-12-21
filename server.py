import asyncio
import functools
from concurrent.futures import ThreadPoolExecutor

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pynvim import NvimError, attach

nvim = attach('tcp', address="127.0.0.1", port=6666)

mcp = MCPServer("DEMO")

# Our highlights get their own namespace, so clearing them never touches
# highlights that belong to Neovim or other plugins.
HIGHLIGHTS = nvim.api.create_namespace("nvimMCP")

# pynvim isn't thread-safe, and MCP runs tools on several threads, so
# everything that touches nvim runs on this one thread instead.
executor = ThreadPoolExecutor(max_workers=1)


def tool(fn):
    """Use instead of @mcp.tool() for anything that touches nvim."""
    @functools.wraps(fn)
    async def wrapper(*args, **kwargs):
        job = functools.partial(fn, *args, **kwargs)
        try:
            return await asyncio.get_running_loop().run_in_executor(executor, job)
        # MCP hides other exceptions' messages, so turn them into ToolErrors
        except NvimError as e:
            raise ToolError(str(e)) from e
        except (OSError, EOFError) as e:
            raise ToolError(
                "Lost the connection to Neovim. Start it with "
                "`nvim --listen 127.0.0.1:6666`, then restart Claude."
            ) from e
    mcp.tool()(wrapper)
    return fn


# ---------- helpers ----------
# Every tool counts lines from 1, like Neovim's line numbers and getCursor.
# The buffer itself counts from 0, so line N is buffer[N - 1].

def check_line(line: int, lowest: int = 1):
    total = len(nvim.current.buffer)
    if not lowest <= line <= total:
        raise ToolError(f"Line {line} is out of range. Use {lowest} to {total}.")


def numbered(start: int, end: int, cursor: int | None = None) -> str:
    """Lines start to end (inclusive) with line numbers, and > on the cursor's line."""
    lines = nvim.current.buffer[start - 1:end]
    return "\n".join(
        f"{'>' if n == cursor else ' '}{n:5}| {text}"
        for n, text in enumerate(lines, start)
    )


# ---------- reading ----------

@tool
def getContext(around: int = 10) -> str:
    """See what the user is looking at in Neovim: the file, the cursor and the nearby code.

    Use this first for questions like "what's wrong here?" or "explain this line".
    Includes unsaved changes. Lines are numbered from 1, and > marks the cursor's line.
    `around` is how many lines to include above and below the cursor.
    """
    around = max(around, 0)
    buffer = nvim.current.buffer
    row, col = nvim.current.window.cursor
    total = len(buffer)
    start = max(row - around, 1)
    end = min(row + around, total)
    unsaved = " (unsaved changes)" if buffer.options["modified"] else ""
    return (
        f"File: {buffer.name or '[no name]'}{unsaved}\n"
        f"Cursor: line {row} of {total}, column {col + 1}\n\n"
        f"{numbered(start, end, cursor=row)}"
    )

@tool
def getBuffer(start: int = 1, end: int | None = None) -> str:
    """Read the file open in Neovim, including unsaved changes.

    Lines are numbered from 1, and `start` and `end` are both included.
    Leave both out for the whole file, but prefer a range (or getContext) for long files.
    The line numbers are added for reference and are not part of the file.
    """
    check_line(start)
    total = len(nvim.current.buffer)
    end = total if end is None else min(end, total)
    if end < start:
        raise ToolError(f"end ({end}) is before start ({start}).")
    return numbered(start, end)

@tool
def getCursor() -> str:
    """Get only the cursor's position in Neovim. Lines and columns count from 1."""
    row, col = nvim.current.window.cursor
    return f"line {row}, column {col + 1}"

@tool
def bufferName() -> str:
    """Get only the full path of the file open in Neovim."""
    return nvim.current.buffer.name or "[no name]"


# ---------- highlighting ----------
# async_=False makes pynvim wait for a reply. Without it, errors are lost.

@tool
def addhighlight(line: int, hl_group: str = "Search") -> str:
    """Highlight one line in Neovim to point it out to the user.

    `line` counts from 1. `hl_group` is a Neovim highlight group, such as
    "Search", "Visual", "ErrorMsg" or "DiffAdd". Doesn't change the file.
    Earlier highlights stay; use updatehighlight to replace them.
    """
    check_line(line)
    nvim.current.buffer.add_highlight(
        hl_group, line - 1, src_id=HIGHLIGHTS, async_=False)
    return f"Highlighted line {line}"

@tool
def updatehighlight(lines: list[int], hl_group: str = "Search") -> str:
    """Clear this server's highlights in the current file, then highlight these lines.

    Lines count from 1. Use this to point at several lines at once, or to move
    on to new ones. Doesn't change the file.
    """
    for line in lines:
        check_line(line)
    buffer = nvim.current.buffer
    buffer.clear_highlight(HIGHLIGHTS, async_=False)
    for line in lines:
        buffer.add_highlight(hl_group, line - 1, src_id=HIGHLIGHTS, async_=False)
    return f"Highlighted lines {lines}"

@tool
def removehighlight() -> str:
    """Remove every highlight this server added to the current file."""
    nvim.current.buffer.clear_highlight(HIGHLIGHTS, async_=False)
    return "Highlights removed"


# ---------- editing ----------

@tool
def appendString(text: str, after_line: int | None = None) -> str:
    """Insert text as new lines in the file open in Neovim. This edits the user's buffer.

    The text goes below `after_line`, counting from 1. Use 0 for the top of the
    file, or leave it out for the end. Existing lines aren't replaced, and nothing
    is saved to disk: the user can undo with `u` or save with `:w`.
    """
    buffer = nvim.current.buffer
    if after_line is None:
        after_line = len(buffer)
    check_line(after_line, lowest=0)
    lines = text.removesuffix("\n").split("\n")
    buffer.append(lines, after_line)
    return f"Added {len(lines)} line(s) below line {after_line}"
