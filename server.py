from mcp.server import MCPServer
import subprocess
from pynvim import attach

nvim = attach('tcp', address="127.0.0.1", port=6666)

mcp = MCPServer("DEMO")

@mcp.tool()
def getBuffer():
    return "".join([i + "\n" for i in nvim.current.buffer])

@mcp.tool()
def getCursor():
    return nvim.current.window.cursor

@mcp.tool()
def bufferName():
    return nvim.current.buffer.name

@mcp.tool()
def current_file() -> str:
    """Get the path of the file open in Neovim."""
    result = subprocess.run(
        ["nvim", "--server", "127.0.0.1:6666",
         "--remote-expr", "expand('%:p')"],
        capture_output=True, text=True, stdin=subprocess.DEVNULL,
    )
    return result.stdout or result.stderr

@mcp.tool()
def help():
    return subprocess.run(["nvim" "--api-info"])

@mcp.tool()
def addhighlight(hl_group: str, line: int, col_start: int = 0, col_end: int = -1, src_id: int = -1):
    """ Add a highlight to the buffer"""
    return nvim.current.buffer.add_highlight(hl_group, line, col_start, col_end, src_id)
