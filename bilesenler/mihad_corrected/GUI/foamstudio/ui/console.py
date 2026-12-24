"""Text console with command input (OSCAR transcript window)."""
from __future__ import annotations

from collections import deque

from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtGui import QTextCursor, QFont, QTextCharFormat, QColor
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QPlainTextEdit, QLineEdit, QHBoxLayout,
                               QLabel, QToolButton)

from .icons import icon
from .widgets import PanelHeader


class Console(QWidget):
    command = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        head = QWidget()
        head.setObjectName("PanelHeader")
        hh = QHBoxLayout(head)
        hh.setContentsMargins(6, 1, 2, 1)
        lbl = QLabel("Console")
        lbl.setStyleSheet("font-weight:600; background:transparent;")
        hh.addWidget(lbl)
        hh.addStretch(1)
        self.raw_toggle = QToolButton()
        self.raw_toggle.setText("Solver output")
        self.raw_toggle.setCheckable(True)
        self.raw_toggle.setToolTip("Show the raw MiHAD CFD solver output instead of the "
                                   "MiHAD CFD iteration table")
        hh.addWidget(self.raw_toggle)
        clr = QToolButton()
        clr.setIcon(icon("clear"))
        clr.setToolTip("Clear console")
        clr.clicked.connect(self.clear)
        hh.addWidget(clr)
        v.addWidget(head)

        self.text = QPlainTextEdit()
        self.text.setObjectName("Console")
        self.text.setReadOnly(True)
        self.text.setMaximumBlockCount(20000)
        self.text.setLineWrapMode(QPlainTextEdit.NoWrap)
        v.addWidget(self.text, 1)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        prompt = QLabel(" > ")
        prompt.setStyleSheet("font-family: Consolas, 'DejaVu Sans Mono', monospace; "
                             "background:#ffffff; border-top:1px solid #d0d0d0;")
        row.addWidget(prompt)
        self.input = QLineEdit()
        self.input.setObjectName("ConsoleInput")
        self.input.setPlaceholderText("Type a command (help) or a MiHAD CFD utility, "
                                      "e.g. checkMesh -allGeometry")
        self.input.returnPressed.connect(self._enter)
        row.addWidget(self.input, 1)
        v.addLayout(row)
        self.history: list[str] = []
        self._hpos = 0
        self.input.installEventFilter(self)
        self._pending: list[tuple[str, str | None]] = []
        # Lines written since begin_session() (same cap as the text widget): the case
        # session file stores them so a reopened window shows the console as it was.
        self.lines: deque[tuple[str, str | None]] = deque(maxlen=20000)
        self.written = 0                    # lines written so far (session file: changed?)
        self._timer = QTimer(self)
        self._timer.setInterval(80)
        self._timer.timeout.connect(self._flush)
        self._timer.start()

    # ------------------------------------------------------------------ #
    def eventFilter(self, obj, ev):
        from PySide6.QtCore import QEvent
        if obj is self.input and ev.type() == QEvent.KeyPress and self.history:
            if ev.key() == Qt.Key_Up:
                self._hpos = max(0, self._hpos - 1)
                self.input.setText(self.history[self._hpos])
                return True
            if ev.key() == Qt.Key_Down:
                self._hpos = min(len(self.history), self._hpos + 1)
                self.input.setText(self.history[self._hpos] if self._hpos < len(self.history) else "")
                return True
        return super().eventFilter(obj, ev)

    def _enter(self):
        cmd = self.input.text().strip()
        self.input.clear()
        if not cmd:
            return
        self.history.append(cmd)
        self._hpos = len(self.history)
        self.write(f"> {cmd}", "#1a4f8b")
        self.command.emit(cmd)

    # ------------------------------------------------------------------ #
    def write(self, text: str, color: str | None = None):
        self._pending.append((text, color))
        self.lines.append((text, color))
        self.written += 1

    def begin_session(self):
        """Start recording a new case's console lines (the widget text is kept)."""
        self.lines.clear()

    def session_lines(self) -> list[list]:
        return [[t, c] for t, c in self.lines]

    def restore_lines(self, lines) -> int:
        """Write saved [text, color] lines back (invalid entries are skipped)."""
        n = 0
        for item in lines or []:
            if isinstance(item, (list, tuple)) and item and isinstance(item[0], str):
                color = item[1] if len(item) > 1 and isinstance(item[1], str) else None
                self.write(item[0], color)
                n += 1
        return n

    def error(self, text: str):
        self.write(text, "#b00020")

    def warn(self, text: str):
        self.write(text, "#9a5b00")

    def _flush(self):
        if not self._pending:
            return
        pending, self._pending = self._pending, []
        sb = self.text.verticalScrollBar()
        at_end = sb.value() >= sb.maximum() - 4
        cur = self.text.textCursor()
        cur.movePosition(QTextCursor.End)
        plain = QTextCharFormat()
        for text, color in pending:
            fmt = plain
            if color:
                fmt = QTextCharFormat()
                fmt.setForeground(QColor(color))
            cur.insertBlock() if not self.text.document().isEmpty() else None
            cur.insertText(text, fmt)
        if at_end:
            sb.setValue(sb.maximum())

    def clear(self):
        self._pending.clear()
        self.lines.clear()
        self.text.clear()
