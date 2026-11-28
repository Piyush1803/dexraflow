"""The "/" palette of the guided terminal, like the prompt of a coding assistant.

The input line sits at the bottom. Typing "/" opens the list of commands just under it;
typing filters the list, up and down move, Enter runs the selected command (or the first
match), Tab completes, Esc closes the list. A command that is not ready here is shown greyed
out with the exact fix beside it. The result prints above the input line, into the normal
scrollback, and the input line comes back; long output is not paged.

When the window is resized, the input line and the list follow the new width, and while only
the header shows it is redrawn at the new width so the plane bar and the mark stay whole.
Under 60 columns the numbered menu takes over (home.py), and comes back at 60 or more.

The colours are the brand tokens (theme.py): teal for the prompt and the selected row, ink on
the raised surface for the rest, ink-muted for what is not ready. There is no amber in the
list: the screen's one signal stays the logo's node.

prompt_toolkit is imported only here, and only by the guided terminal; no other command
imports this module.
"""
from __future__ import annotations

import importlib.util
import sys
from typing import Any

from . import __version__, banner, commands, theme, ui

MIN_COLUMNS = 60
HINT = "Type / to see the commands, or ? for help."
NOT_INSTALLED = ('The "/" command list needs prompt_toolkit: pip install "dexraflow[terminal]". '
                 "The numbered menu works without it.")
REDRAW = "\x1b[H\x1b[2J"                   # clear the visible screen only; the scrollback stays
PROMPT = "› "


class Resized(str):
    """What `read` returns when the window changed size: the text typed so far."""


def terminal_ok() -> bool:
    """A real terminal on both ends, with colour (not --plain, not NO_COLOR)."""
    try:
        streams = sys.stdin.isatty() and sys.stdout.isatty()
    except (AttributeError, ValueError):
        streams = False
    return streams and ui.on_terminal() and ui.colour_on()


def style_rules(palette: dict[str, theme.RGB] | None = None) -> dict[str, str]:
    """prompt_toolkit style rules from the brand tokens."""
    p = palette or theme.palette()
    hx = {k: "#%02x%02x%02x" % v for k, v in p.items()}
    plain = f"bg:{hx['surface-raised']} fg:{hx['ink']}"
    current = f"noreverse bg:{hx['brand']} fg:{hx['on-brand']}"   # prompt_toolkit reverses the current row by default
    return {
        "prompt": f"fg:{hx['brand']} bold",
        "completion-menu": plain,
        "completion-menu.completion": plain,
        "completion-menu.completion.current": current,
        "completion-menu.meta.completion": f"bg:{hx['surface-raised']} fg:{hx['ink-muted']}",
        "completion-menu.meta.completion.current": current,
        "not-ready": f"bg:{hx['surface-raised']} fg:{hx['ink-muted']}",
        "scrollbar.background": f"bg:{hx['surface-raised']}",
        "scrollbar.button": f"bg:{hx['ink-muted']}",
        "question": f"fg:{hx['brand']}",
    }


def rows(text: str) -> list[tuple[commands.Command, str]]:
    """The list for what was typed so far: (command, what shows beside it). Empty once the
    name is complete and arguments are being typed."""
    if not text.startswith("/"):
        return []
    typed = text[1:]
    if any(typed.lower().startswith(c.name + " ") for c in commands.COMMANDS):
        return []
    out = []
    for c in commands.matching(typed):
        fix = c.fix()
        out.append((c, fix if fix else c.description))
    return out


class Palette:
    REDRAW = REDRAW

    def __init__(self) -> None:
        self._session: Any = None
        self._pending = ""
        self._width = 0

    # ------------------------------------------------------------ can it be used now?
    @staticmethod
    def installed() -> bool:
        return importlib.util.find_spec("prompt_toolkit") is not None

    def usable(self) -> bool:
        return self.installed() and terminal_ok() and banner.width() >= MIN_COLUMNS

    def header(self, status: str) -> list[str]:
        """The banner (or, with --no-banner, the name and status) and the palette's hint."""
        columns = banner.width()
        if banner.wanted():
            return banner.lines(status, columns, hint=HINT)
        title = ui.paint("Dexraflow", ui.INFO, bold=True) + " " + ui.dim(__version__)
        return [title, *banner.fit_status(status, columns - 1), banner.cut(HINT, columns - 1)]

    @staticmethod
    def resized(value: str) -> bool:
        return isinstance(value, Resized)

    # ------------------------------------------------------------ reading
    def _make(self) -> Any:
        from prompt_toolkit import PromptSession
        from prompt_toolkit.completion import Completer, Completion
        from prompt_toolkit.key_binding import KeyBindings
        from prompt_toolkit.output.color_depth import ColorDepth
        from prompt_toolkit.shortcuts import CompleteStyle
        from prompt_toolkit.styles import Style

        class Slash(Completer):
            def get_completions(self, document: Any, complete_event: Any) -> Any:
                text = document.text_before_cursor
                for command, beside in rows(text):
                    ready = command.fix() is None
                    yield Completion("/" + command.name, start_position=-len(text), display="/" + command.name,
                                     display_meta=beside if ready else f"not ready: {beside}",
                                     style="" if ready else "class:not-ready")

        keys = KeyBindings()

        @keys.add("escape", eager=True)
        def _close(event: Any) -> None:               # Esc closes the list and keeps what was typed
            buffer = event.current_buffer
            if buffer.complete_state:
                buffer.cancel_completion()

        @keys.add("enter", eager=True)
        def _enter(event: Any) -> None:               # Enter runs the selected row, or what was typed
            buffer = event.current_buffer
            state = buffer.complete_state
            if state and state.current_completion:
                buffer.apply_completion(state.current_completion)
            buffer.validate_and_handle()

        depth = {"truecolor": ColorDepth.DEPTH_24_BIT, "256": ColorDepth.DEPTH_8_BIT}.get(theme.depth(), ColorDepth.DEPTH_4_BIT)
        return PromptSession(completer=Slash(), complete_while_typing=True, complete_style=CompleteStyle.COLUMN,
                             reserve_space_for_menu=8, key_bindings=keys, style=Style.from_dict(style_rules()),
                             color_depth=depth, erase_when_done=True)

    def read(self) -> str:
        """One command line. Returns a `Resized` with the text so far when the window changed size."""
        if self._session is None:
            self._session = self._make()
        session = self._session
        app = session.app
        self._width = banner.width()

        original = app._on_resize                     # what prompt_toolkit calls on SIGWINCH, or when its size poll sees a change

        def on_resize() -> None:
            original()                                 # the input line and the list follow the new width
            try:
                columns = app.output.get_size().columns
            except Exception:                          # noqa: BLE001  (no size to read)
                return
            if columns != self._width and app.is_running and not app.is_done:
                app.exit(result=Resized(app.current_buffer.text))
        app._on_resize = on_resize
        try:
            pending, self._pending = self._pending, ""
            value = session.prompt([("class:prompt", PROMPT)], default=pending)
        finally:
            del app._on_resize                         # back to the class's own
        if isinstance(value, Resized):
            self._pending = str(value)
        return value

    def ask(self, question: str) -> str:
        """One answer, on the input line, with no list."""
        from prompt_toolkit import prompt
        from prompt_toolkit.styles import Style
        return prompt([("class:question", question)], style=Style.from_dict(style_rules()))
