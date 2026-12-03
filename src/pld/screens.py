"""Modal dialogs: the playlist picker and a yes/no confirmation.

While a dialog is open the app's own shortcuts are disabled (see PldApp.check_action),
so the dialog owns the keyboard.
"""

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Input, OptionList, Static
from textual.widgets.option_list import Option

from . import playlists


class PlaylistPicker(ModalScreen[str | None]):
    """Choose a playlist, or type a new name. Dismisses with the name, or None if cancelled."""

    BINDINGS = [
        Binding("escape", "cancel", priority=True),
        Binding("down", "move(1)", priority=True),
        Binding("up", "move(-1)", priority=True),
    ]

    def __init__(self, names: list[str], last: str | None) -> None:
        super().__init__()
        self.names = names
        self.last = last  # last used playlist: listed first, so "P" then Enter repeats it
        self.shown: list[tuple[str, bool]] = []  # (name, is_new) for each option

    def compose(self) -> ComposeResult:
        with Vertical(id="picker"):
            yield Static("Add to playlist", id="picker-title")
            yield Input(placeholder="Type to filter, or a new name to create", id="picker-input")
            yield OptionList(id="picker-list")

    def on_mount(self) -> None:
        self.query_one(OptionList).can_focus = False  # the keyboard stays in the input
        self.query_one(Input).focus()
        self.refresh_options("")

    def refresh_options(self, typed: str) -> None:
        self.shown = playlists.choices(self.names, self.last, typed)
        option_list = self.query_one(OptionList)
        option_list.clear_options()
        option_list.add_options(
            [Option(Text(f"+ Create '{name}'" if is_new else name)) for name, is_new in self.shown]
        )
        option_list.highlighted = 0 if self.shown else None

    @on(Input.Changed)
    def text_changed(self, event: Input.Changed) -> None:
        self.refresh_options(event.value)

    @on(Input.Submitted)
    def text_submitted(self) -> None:
        index = self.query_one(OptionList).highlighted
        if index is not None and 0 <= index < len(self.shown):
            self.dismiss(self.shown[index][0])

    def action_move(self, delta: int) -> None:
        if not self.shown:
            return
        option_list = self.query_one(OptionList)
        if delta > 0:
            option_list.action_cursor_down()
        else:
            option_list.action_cursor_up()

    def action_cancel(self) -> None:
        self.dismiss(None)


class ConfirmScreen(ModalScreen[bool]):
    """A yes/no question. y confirms; n, Esc and Enter cancel."""

    BINDINGS = [
        Binding("y", "answer(True)"),
        Binding("n,escape,enter", "answer(False)"),
    ]

    def __init__(self, question: str) -> None:
        super().__init__()
        self.question = question

    def compose(self) -> ComposeResult:
        with Vertical(id="confirm"):
            yield Static(Text(self.question), id="confirm-question")
            yield Static("y: yes     n / Esc: no", id="confirm-hint")

    def action_answer(self, yes: bool) -> None:
        self.dismiss(yes)
