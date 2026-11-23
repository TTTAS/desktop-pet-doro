"""Doro's speech bubble as its own small top-level window.

The bubble used to be painted inside ``DoroWindow``, which then had to grow from
character size to make room for it and shrink back afterwards. Every resize was
"resize → move back under the foot", and Windows could paint between the two
steps, so Doro flickered elsewhere for a frame. Now the main window never
changes size for speech; this window floats next to the character instead.

Layout is pure (``measure_bubble`` / ``bubble_geometry``) so it can be tested
without showing anything.
"""

from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets

from ...constants import COLOR_ALPHA_MAX
from ..rendering.design_tokens import tokens

BUBBLE_MIN_WIDTH = 120
BUBBLE_MAX_WIDTH = 280
# Gap between the top (or bottom) of the visible character and the bubble.
BUBBLE_SPRITE_GAP = 8
# Keep the bubble this far inside the monitor's work area.
BUBBLE_SCREEN_MARGIN = 4
# Transparent room around the panel for its shadow and outline pen.
BUBBLE_CANVAS_MARGINS = QtCore.QMargins(4, 14, 4, 14)

_PANEL_FONT: QtGui.QFont | None = None


def bubble_font() -> QtGui.QFont:
    global _PANEL_FONT
    if _PANEL_FONT is None:
        font = QtGui.QFont()
        font.setPointSizeF(12.0)
        font.setWeight(QtGui.QFont.Weight.DemiBold)
        _PANEL_FONT = font
    return _PANEL_FONT


def _text_option() -> QtGui.QTextOption:
    option = QtGui.QTextOption(QtCore.Qt.AlignmentFlag.AlignLeft)
    option.setWrapMode(QtGui.QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    return option


def _wrapped_text_height(text: str, font: QtGui.QFont, width: float) -> float:
    """Height of *text* wrapped exactly the way the painter wraps it."""
    metrics = QtGui.QFontMetricsF(font)
    height = 0.0
    for paragraph in text.split("\n"):
        layout = QtGui.QTextLayout(paragraph, font)
        layout.setTextOption(_text_option())
        layout.beginLayout()
        while True:
            line = layout.createLine()
            if not line.isValid():
                break
            line.setLineWidth(width)
            height += metrics.lineSpacing()
        layout.endLayout()
    return max(height, metrics.lineSpacing())


def measure_bubble(text: str, font: QtGui.QFont | None = None) -> QtCore.QSize:
    """Panel size for *text*: as wide as the text needs, 120–280 px, then wrap."""
    font = font or bubble_font()
    text = text.strip()
    pad_x = tokens.spacing.bubble_inner_x
    pad_y = tokens.spacing.bubble_inner_y
    metrics = QtGui.QFontMetricsF(font)
    natural = max((metrics.horizontalAdvance(line) for line in text.split("\n")), default=0.0)
    width = round(min(BUBBLE_MAX_WIDTH, max(BUBBLE_MIN_WIDTH, natural + 2 * pad_x + 2)))
    text_height = _wrapped_text_height(text, font, width - 2 * pad_x)
    return QtCore.QSize(width, round(text_height + 2 * pad_y))


def bubble_geometry(
    sprite_rect: QtCore.QRect,
    panel_size: QtCore.QSize,
    work_area: QtCore.QRect,
) -> tuple[QtCore.QRect, bool]:
    """Where the panel goes on screen, and whether it sits above the character.

    Above the character by default, centred horizontally. Below only when the
    space above cannot hold it and below has more room. Always kept inside the
    work area of the monitor the character stands on.
    """
    area = work_area.marginsRemoved(
        QtCore.QMargins(
            BUBBLE_SCREEN_MARGIN,
            BUBBLE_SCREEN_MARGIN,
            BUBBLE_SCREEN_MARGIN,
            BUBBLE_SCREEN_MARGIN,
        )
    )
    w = min(panel_size.width(), max(1, area.width()))
    h = min(panel_size.height(), max(1, area.height()))
    room_above = sprite_rect.top() - BUBBLE_SPRITE_GAP - area.top()
    room_below = area.bottom() - (sprite_rect.bottom() + BUBBLE_SPRITE_GAP)
    above = room_above >= h or room_above >= room_below

    if above:
        y = sprite_rect.top() - BUBBLE_SPRITE_GAP - h
    else:
        y = sprite_rect.bottom() + BUBBLE_SPRITE_GAP + 1
    x = sprite_rect.left() + (sprite_rect.width() - w) // 2

    x = max(area.left(), min(x, area.right() + 1 - w))
    y = max(area.top(), min(y, area.bottom() + 1 - h))
    return QtCore.QRect(x, y, w, h), above


def paint_bubble(
    painter: QtGui.QPainter,
    panel_rect: QtCore.QRectF,
    text: str,
    alpha: int,
    *,
    above: bool,
    font: QtGui.QFont | None = None,
) -> None:
    """Draw the rounded speech panel (same look as the old in-window bubble)."""
    font = font or bubble_font()
    pad_x = tokens.spacing.bubble_inner_x
    pad_y = tokens.spacing.bubble_inner_y
    place_below = not above

    shadow_rect = panel_rect.adjusted(
        0.0,
        tokens.spacing.shadow_offset_below if place_below else tokens.spacing.shadow_offset_above,
        0.0,
        tokens.spacing.shadow_extend_below if place_below else tokens.spacing.shadow_extend_above,
    )
    corner_radius = tokens.radius.bubble

    base_alpha = max(tokens.opacity.min_base_alpha, min(tokens.opacity.max_base_alpha, alpha))
    outline_alpha = tokens.calculate_outline_alpha(base_alpha)
    fill_alpha = tokens.calculate_fill_alpha(base_alpha)

    fill_gradient = QtGui.QLinearGradient(panel_rect.topLeft(), panel_rect.bottomLeft())
    fill_gradient.setColorAt(0.0, QtGui.QColor(255, 255, 255, fill_alpha))
    fill_gradient.setColorAt(1.0, QtGui.QColor(236, 240, 255, fill_alpha))

    outline_gradient = QtGui.QLinearGradient(panel_rect.topLeft(), panel_rect.bottomRight())
    outline_gradient.setColorAt(0.0, QtGui.QColor(134, 180, 255, outline_alpha))
    outline_gradient.setColorAt(1.0, QtGui.QColor(255, 255, 255, outline_alpha))

    sheen_clip = QtGui.QPainterPath()
    sheen_clip.addRoundedRect(
        panel_rect.adjusted(12.0, 12.0, -12.0, -panel_rect.height() * 0.55),
        corner_radius - 6.0,
        corner_radius - 6.0,
    )
    sheen_gradient = QtGui.QLinearGradient(panel_rect.topLeft(), panel_rect.topRight())
    sheen_gradient.setColorAt(0.0, QtGui.QColor(255, 255, 255, int(base_alpha * 0.28)))
    sheen_gradient.setColorAt(0.6, QtGui.QColor(255, 255, 255, int(base_alpha * 0.12)))
    sheen_gradient.setColorAt(1.0, QtGui.QColor(255, 255, 255, 0))

    painter.save()
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)

    shadow_path = QtGui.QPainterPath()
    shadow_path.addRoundedRect(shadow_rect, corner_radius, corner_radius)
    painter.fillPath(shadow_path, QtGui.QColor(4, 8, 20, int(base_alpha * 0.4)))

    panel_path = QtGui.QPainterPath()
    panel_path.addRoundedRect(panel_rect, corner_radius, corner_radius)
    painter.setBrush(QtGui.QBrush(fill_gradient))
    outline_pen = QtGui.QPen(QtGui.QBrush(outline_gradient), 2.6)
    outline_pen.setJoinStyle(QtCore.Qt.PenJoinStyle.RoundJoin)
    painter.setPen(outline_pen)
    painter.drawPath(panel_path)

    sheen_shape = panel_path.intersected(sheen_clip)
    if not sheen_shape.isEmpty():
        painter.setBrush(QtGui.QBrush(sheen_gradient))
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.drawPath(sheen_shape)

    text_rect = panel_rect.adjusted(pad_x, pad_y, -pad_x, -pad_y)
    painter.setFont(font)
    painter.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0, 255)))
    painter.drawText(text_rect, text, _text_option())
    painter.restore()


class SpeechBubbleWindow(QtWidgets.QWidget):
    """Frameless, click-through, always-on-top window holding only the bubble.

    ``sync()`` decides from the bubble controller and the state's bubble
    settings whether anything should show; ``follow()`` places it next to the
    character. Neither ever touches the main window.
    """

    def __init__(
        self,
        bubble_controller,
        view_model,
        parent: QtWidgets.QWidget | None = None,
        *,
        stays_on_top: bool = True,
    ) -> None:
        super().__init__(parent)
        flags = (
            QtCore.Qt.WindowType.Tool
            | QtCore.Qt.WindowType.FramelessWindowHint
            | QtCore.Qt.WindowType.WindowTransparentForInput
            | QtCore.Qt.WindowType.WindowDoesNotAcceptFocus
        )
        if stays_on_top:
            flags |= QtCore.Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.setWindowTitle("Doro · 泡泡")

        self._bubble = bubble_controller
        self._view_model = view_model
        self._text = ""
        self._alpha = 0
        self._panel_size = QtCore.QSize()
        self._above = True
        self._suppressed = False
        self._sprite_rect: QtCore.QRect | None = None
        self._work_area: QtCore.QRect | None = None

    # ------------------------------------------------------------------ state
    @property
    def text(self) -> str:
        return self._text

    @property
    def above(self) -> bool:
        return self._above

    def panel_rect_on_screen(self) -> QtCore.QRect:
        """The visible rounded panel (without shadow margins), in screen pixels."""
        return self.geometry().marginsRemoved(BUBBLE_CANVAS_MARGINS)

    def set_suppressed(self, suppressed: bool) -> None:
        """Hide while the chat history is expanded; restore afterwards."""
        self._suppressed = bool(suppressed)
        self.sync()

    def _wanted_text(self) -> str:
        text = (self._bubble.text or "").strip()
        if not text or self._suppressed:
            return ""
        shown = self._view_model.bubble_visible or self._bubble.text_show_override
        if not shown or self._view_model.bubble_alpha <= 0:
            return ""
        return text

    def sync(self) -> None:
        """Re-read the bubble's text and visibility; show, update or hide."""
        text = self._wanted_text()
        alpha = min(max(int(self._view_model.bubble_alpha), 0), COLOR_ALPHA_MAX)
        if not text:
            self._text = ""
            if self.isVisible():
                self.hide()
            return
        changed = text != self._text
        self._text = text
        if alpha != self._alpha:
            self._alpha = alpha
            self.update()
        if changed:
            self._panel_size = measure_bubble(text)
            self._place()
            self.update()
        if not self.isVisible():
            self._place()
            self.show()
            self.raise_()

    def follow(self, sprite_rect: QtCore.QRect, work_area: QtCore.QRect) -> None:
        """The character moved (walk, drag, pose change): move with it."""
        self._sprite_rect = QtCore.QRect(sprite_rect)
        self._work_area = QtCore.QRect(work_area)
        if self._text:
            self._place()

    def _place(self) -> None:
        if self._sprite_rect is None or self._work_area is None or self._panel_size.isEmpty():
            return
        # Margins are transparent, so the panel itself is what must fit on screen.
        panel, above = bubble_geometry(self._sprite_rect, self._panel_size, self._work_area)
        if above != self._above:
            self._above = above
            self.update()
        target = panel.marginsAdded(BUBBLE_CANVAS_MARGINS)
        if self.geometry() != target:
            self.setGeometry(target)

    # ------------------------------------------------------------------ paint
    def paintEvent(self, _event) -> None:
        if not self._text:
            return
        painter = QtGui.QPainter(self)
        panel = QtCore.QRectF(self.rect().marginsRemoved(BUBBLE_CANVAS_MARGINS))
        paint_bubble(painter, panel, self._text, self._alpha, above=self._above)
        painter.end()
