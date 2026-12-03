from __future__ import annotations


class Color:
    """ANSI colors for professional terminal output without extra dependencies."""

    BLUE = "\033[94m"
    CYAN = "\033[96m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    RED = "\033[91m"
    BOLD = "\033[1m"
    RESET = "\033[0m"


def colored(text: str, color: str) -> str:
    """Wrap text in ANSI color codes."""
    return f"{color}{text}{Color.RESET}"


def print_status(message: str, color: str = Color.CYAN) -> None:
    """Print a colored status line for CLI users."""
    print(colored(message, color))
