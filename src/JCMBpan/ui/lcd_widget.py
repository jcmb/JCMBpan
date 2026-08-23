"""LCD grid widget with cursor overlay and aligned softkey targets."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QGridLayout, QPushButton, QWidget

from JCMBpan.protocol.scrdump import SCREEN_COLS, SCREEN_ROWS, ScreenDump


def _monospace_font(point_size: int) -> QFont:
    font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    font.setPointSize(point_size)
    font.setStyleHint(QFont.StyleHint.Monospace)
    return font


class LcdWidget(QWidget):
    BG_COLOR = QColor(20, 48, 20)
    FG_COLOR = QColor(120, 255, 120)
    CURSOR_BG = QColor(120, 255, 120)
    CURSOR_FG = QColor(20, 48, 20)

    MARGIN = 8

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._screen: ScreenDump | None = None
        self._char_w = 8
        self._char_h = 16
        self.setMinimumSize(520, 120)
        self.setFont(_monospace_font(12))
        self._update_font_metrics()

    def set_screen(self, screen: ScreenDump | None) -> None:
        self._screen = screen
        self.update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_font_metrics()
        self.update()

    def _update_font_metrics(self) -> None:
        margin = self.MARGIN
        avail_w = max(1, self.width() - 2 * margin)
        avail_h = max(1, self.height() - 2 * margin)

        best_font = self.font()
        best_w, best_h = self._char_w, self._char_h

        for pt in range(48, 6, -1):
            font = _monospace_font(pt)
            fm = QFontMetrics(font)
            char_w = max(fm.horizontalAdvance("M"), fm.horizontalAdvance("W"), 1)
            char_h = fm.height()
            if char_w * SCREEN_COLS <= avail_w and char_h * SCREEN_ROWS <= avail_h:
                best_font = font
                best_w, best_h = char_w, char_h
                break

        self.setFont(best_font)
        self._char_w = best_w
        self._char_h = best_h

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.BG_COLOR)

        if not self._screen:
            painter.setPen(self.FG_COLOR)
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Not connected")
            return

        char_w = self._char_w
        char_h = self._char_h
        fm = painter.fontMetrics()
        total_w = char_w * SCREEN_COLS
        total_h = char_h * SCREEN_ROWS
        margin_x = max(self.MARGIN, (self.width() - total_w) // 2)
        margin_y = max(self.MARGIN, (self.height() - total_h) // 2)

        for row in range(SCREEN_ROWS):
            y = margin_y + row * char_h + fm.ascent()
            x = margin_x
            for col in range(SCREEN_COLS):
                ch = self._screen.char_at(row, col)
                if (
                    self._screen.has_cursor
                    and self._screen.cursor_row == row
                    and self._screen.cursor_col == col
                ):
                    rect_x = x - 1
                    rect_y = y - fm.ascent()
                    painter.fillRect(rect_x, rect_y, char_w + 2, char_h, self.CURSOR_BG)
                    painter.setPen(self.CURSOR_FG)
                else:
                    painter.setPen(self.FG_COLOR)
                painter.drawText(x, y, ch)
                x += char_w

        if self._screen.has_cursor:
            pen = QPen(QColor(255, 200, 60))
            pen.setWidth(1)
            painter.setPen(pen)
            cx = margin_x + self._screen.cursor_col * char_w - 1
            cy = margin_y + self._screen.cursor_row * char_h
            painter.drawRect(cx, cy, char_w + 2, char_h)


class DisplayPanel(QWidget):
    """LCD with blank softkey tap targets aligned to each display row."""

    softkey_clicked = Signal(int)

    SOFTKEY_WIDTH = 52

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(0)

        self.lcd = LcdWidget()
        grid.addWidget(self.lcd, 0, 0, SCREEN_ROWS, 1)

        self._softkeys: list[QPushButton] = []
        for row in range(SCREEN_ROWS):
            btn = QPushButton("")
            btn.setFixedWidth(self.SOFTKEY_WIDTH)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.clicked.connect(lambda _checked=False, index=row: self.softkey_clicked.emit(index))
            self._softkeys.append(btn)
            grid.addWidget(btn, row, 1, Qt.AlignmentFlag.AlignVCenter)

        grid.setColumnStretch(0, 1)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        row_h = max(28, self.lcd.height() // SCREEN_ROWS)
        for btn in self._softkeys:
            btn.setFixedHeight(row_h)
