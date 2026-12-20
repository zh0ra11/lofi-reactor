"""Native Qt interface for Lofi Reactor.

The whole UI is custom painted: translucent glass panels over an animated
aurora, a rotating vinyl / spectrum visualiser, neon sliders and a live
generated drum pattern.  No HTML, no WebView, no browser.
"""

from __future__ import annotations

import math
import random
import sys
import threading
import time
import traceback

import numpy as np
from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QConicalGradient,
    QFont,
    QFontDatabase,
    QFontMetricsF,
    QIcon,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .engine import LofiEngine
from .settings import SettingsStore
from .synth import RenderedTrack, render_track
from .theory import STYLE_NAMES, TrackSpec, make_spec

# ---------------------------------------------------------------------------
# palette / type

INK = QColor("#07080d")
INK_2 = QColor("#0b0d14")
TEXT = QColor("#edf1f8")
MUTED = QColor("#8a94a8")
FAINT = QColor("#5d6678")
AMBER = QColor("#ffb86b")
PINK = QColor("#ff6fae")
CYAN = QColor("#6be7ff")
VIOLET = QColor("#b18cff")
LIME = QColor("#b7ff6b")
RED = QColor("#ff7b7b")

_DISPLAY = "Bahnschrift"
_BODY = "Segoe UI"
_MONO = "Consolas"

STYLE_HINTS = {
    "Standard": "Warm dusty boom-bap — the classic Lofi Reactor sound",
    "Jazz": "Late-night seventh chords, walking bass and brushed drums",
    "Rainy": "Slow pads, soft rim, rain and extra tape hiss",
    "Neon": "Bright synth arpeggios, four-on-the-floor and shimmer",
    "Soul": "Dusty soul groove — reed keys, plucked guitar and tambourine",
}


def _init_fonts() -> None:
    global _DISPLAY, _BODY, _MONO
    try:
        families = set(QFontDatabase().families())
    except Exception:
        try:
            families = set(QFontDatabase.families())
        except Exception:
            families = set()
    if "Bahnschrift SemiBold" in families:
        _DISPLAY = "Bahnschrift SemiBold"
    elif "Bahnschrift" in families:
        _DISPLAY = "Bahnschrift"
    elif "Segoe UI Variable Display" in families:
        _DISPLAY = "Segoe UI Variable Display"
    else:
        _DISPLAY = "Segoe UI"
    if "Segoe UI Variable Text" in families:
        _BODY = "Segoe UI Variable Text"
    else:
        _BODY = "Segoe UI"
    if "Cascadia Mono" in families:
        _MONO = "Cascadia Mono"
    elif "Cascadia Code" in families:
        _MONO = "Cascadia Code"
    else:
        _MONO = "Consolas"


def _font(px: float, weight: QFont.Weight = QFont.Weight.Normal,
          family: str | None = None, spacing: float = 0.0,
          italic: bool = False) -> QFont:
    f = QFont(family or _BODY)
    f.setPixelSize(max(1, int(round(px))))
    f.setWeight(weight)
    f.setItalic(italic)
    if spacing:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return f


def _with_alpha(color: QColor, alpha: int) -> QColor:
    c = QColor(color)
    c.setAlpha(alpha)
    return c


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(
        int(a.red() + (b.red() - a.red()) * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue() + (b.blue() - a.blue()) * t),
        int(a.alpha() + (b.alpha() - a.alpha()) * t),
    )


# ---------------------------------------------------------------------------
# small widgets


class LogoMark(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(40, 40)

    def paintEvent(self, event) -> None:  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(1.5, 1.5, 37, 37)
        glow = QRadialGradient(rect.center(), 21)
        glow.setColorAt(0.0, _with_alpha(AMBER, 65))
        glow.setColorAt(1.0, _with_alpha(AMBER, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(rect.center(), 21, 21)

        conic = QConicalGradient(rect.center(), -40)
        conic.setColorAt(0.0, AMBER)
        conic.setColorAt(0.45, PINK)
        conic.setColorAt(0.75, CYAN)
        conic.setColorAt(1.0, AMBER)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(conic, 1.6))
        p.drawEllipse(rect.adjusted(2, 2, -2, -2))
        p.setPen(QPen(_with_alpha(TEXT, 45), 1.0))
        p.drawEllipse(rect.adjusted(8, 8, -8, -8))

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(TEXT)
        path = QPainterPath()
        path.moveTo(rect.center().x() - 4.2, rect.center().y() - 5.4)
        path.lineTo(rect.center().x() + 5.8, rect.center().y())
        path.lineTo(rect.center().x() - 4.2, rect.center().y() + 5.4)
        path.closeSubpath()
        p.drawPath(path)


class BrandWidget(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(300, 44)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, event) -> None:  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        f = _font(18, QFont.Weight.Bold, _DISPLAY, 3.1)
        p.setFont(f)
        fm = QFontMetricsF(f)
        x = 0.0
        y = 19.0
        p.setPen(TEXT)
        p.drawText(QPointF(x, y), "LOFI")
        x += fm.horizontalAdvance("LOFI") + 7.0
        p.setPen(AMBER)
        p.drawText(QPointF(x, y), "REACTOR")
        p.setFont(_font(7.5, QFont.Weight.DemiBold, _BODY, 2.2))
        p.setPen(_with_alpha(MUTED, 210))
        p.drawText(QPointF(1.0, 35.0), "GENERATIVE TAPE MACHINE")
        p.setPen(QPen(_with_alpha(AMBER, 150), 1.0))
        p.drawLine(QPointF(1.0, 39.5), QPointF(64.0, 39.5))


class StatusChip(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._text = "STANDBY"
        self._accent = MUTED
        self.setFixedHeight(26)
        self.setMinimumWidth(122)

    def set_state(self, text: str, accent: QColor) -> None:
        if text != self._text or accent != self._accent:
            self._text = text
            self._accent = QColor(accent)
            self.updateGeometry()
            self.update()

    def sizeHint(self) -> QSize:
        fm = QFontMetricsF(_font(8.5, QFont.Weight.DemiBold, _MONO, 1.4))
        return QSize(int(fm.horizontalAdvance(self._text)) + 34, 26)

    def paintEvent(self, event) -> None:  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setPen(QPen(_with_alpha(self._accent, 65), 1.0))
        p.setBrush(_with_alpha(self._accent, 15))
        p.drawRoundedRect(r, 13, 13)

        dot = QPointF(14.0, self.height() / 2.0)
        glow = QRadialGradient(dot, 8)
        glow.setColorAt(0.0, _with_alpha(self._accent, 150))
        glow.setColorAt(1.0, _with_alpha(self._accent, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(dot, 8, 8)
        p.setBrush(self._accent)
        p.drawEllipse(dot, 3.0, 3.0)

        p.setFont(_font(8.5, QFont.Weight.DemiBold, _MONO, 1.4))
        p.setPen(_with_alpha(self._accent, 235))
        p.drawText(
            QRectF(24.0, 0.0, self.width() - 28.0, self.height()),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self._text,
        )


class BusyBar(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(3)
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._step)
        self.hide()

    def _step(self) -> None:
        self._phase = (self._phase + 0.045) % 1.0
        self.update()

    def start(self) -> None:
        self.show()
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
        self.hide()

    def paintEvent(self, event) -> None:  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = float(self.width())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_with_alpha(TEXT, 12))
        p.drawRoundedRect(QRectF(0, 0, w, 3), 1.5, 1.5)
        span = max(70.0, w * 0.28)
        x = -span + (w + span * 2.0) * self._phase
        grad = QLinearGradient(x, 0, x + span, 0)
        grad.setColorAt(0.0, _with_alpha(AMBER, 0))
        grad.setColorAt(0.4, AMBER)
        grad.setColorAt(0.7, PINK)
        grad.setColorAt(1.0, _with_alpha(PINK, 0))
        p.setBrush(grad)
        p.drawRoundedRect(QRectF(x, 0, span, 3), 1.5, 1.5)


class NeonSlider(QWidget):
    valueChanged = Signal(float)

    def __init__(self, label: str, minimum: float, maximum: float, value: float,
                 suffix: str = "", decimals: int = 0, step: float = 1.0,
                 accent: QColor = CYAN, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._label = label
        self._min = float(minimum)
        self._max = float(maximum)
        self._value = 0.0
        self._suffix = suffix
        self._decimals = int(decimals)
        self._step = float(step)
        self._accent = QColor(accent)
        self._dragging = False
        self._hover = False
        self.setMinimumHeight(50)
        self.setMaximumHeight(54)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(label)
        self.setToolTip(label)
        self.setValue(value, emit=False)

    def value(self) -> float:
        return self._value

    def _fmt(self) -> str:
        return f"{self._value:.{self._decimals}f}{self._suffix}"

    def setValue(self, value: float, emit: bool = True) -> None:
        value = float(np.clip(value, self._min, self._max))
        if self._step > 0:
            steps = round((value - self._min) / self._step)
            value = self._min + steps * self._step
        value = round(value, self._decimals)
        value = float(np.clip(value, self._min, self._max))
        if abs(value - self._value) < 1e-9:
            return
        self._value = value
        self.setToolTip(f"{self._label}: {self._fmt()}")
        self.update()
        if emit:
            self.valueChanged.emit(value)

    def setEnabled(self, enabled: bool) -> None:  # noqa: N802
        super().setEnabled(enabled)
        self.update()

    def _value_at(self, x: float) -> float:
        if self.width() <= 2:
            return self._min
        t = (x - 8.0) / max(1.0, self.width() - 16.0)
        t = max(0.0, min(1.0, t))
        return self._min + t * (self._max - self._min)

    def _handle_x(self) -> float:
        if self._max <= self._min:
            return 8.0
        t = (self._value - self._min) / (self._max - self._min)
        return 8.0 + t * max(1.0, self.width() - 16.0)

    def mousePressEvent(self, event) -> None:  # noqa: ANN001
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self._dragging = True
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self.setValue(self._value_at(event.position().x()))
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: ANN001
        if self._dragging and self.isEnabled():
            self.setValue(self._value_at(event.position().x()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: ANN001
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self.update()
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event) -> None:  # noqa: ANN001
        if not self.isEnabled():
            return
        direction = 1.0 if event.angleDelta().y() > 0 else -1.0
        self.setValue(self._value + direction * self._step * 2.0)
        event.accept()

    def keyPressEvent(self, event) -> None:  # noqa: ANN001
        key = event.key()
        delta = self._step
        if key in (Qt.Key.Key_Right, Qt.Key.Key_Up):
            self.setValue(self._value + delta)
            event.accept()
        elif key in (Qt.Key.Key_Left, Qt.Key.Key_Down):
            self.setValue(self._value - delta)
            event.accept()
        elif key == Qt.Key.Key_PageUp:
            self.setValue(self._value + delta * 10)
            event.accept()
        elif key == Qt.Key.Key_PageDown:
            self.setValue(self._value - delta * 10)
            event.accept()
        elif key == Qt.Key.Key_Home:
            self.setValue(self._min)
            event.accept()
        elif key == Qt.Key.Key_End:
            self.setValue(self._max)
            event.accept()
        else:
            super().keyPressEvent(event)

    def enterEvent(self, event) -> None:  # noqa: ANN001
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: ANN001
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = float(self.width())
        enabled = self.isEnabled()
        accent = self._accent if enabled else _with_alpha(self._accent, 80)

        p.setFont(_font(8.5, QFont.Weight.DemiBold, _BODY, 1.5))
        p.setPen(_with_alpha(MUTED if enabled else FAINT, 235))
        p.drawText(
            QRectF(0, 0, w * 0.7, 16),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self._label.upper(),
        )
        p.setFont(_font(11.5, QFont.Weight.DemiBold, _MONO, 0.3))
        p.setPen(accent if enabled else _with_alpha(FAINT, 200))
        p.drawText(
            QRectF(w * 0.3, 0, w * 0.7, 16),
            int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
            self._fmt(),
        )

        y = 34.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_with_alpha(TEXT if enabled else FAINT, 16))
        p.drawRoundedRect(QRectF(8, y - 2.5, w - 16, 5), 2.5, 2.5)

        hx = self._handle_x()
        if hx > 8.5:
            fill = QLinearGradient(8, 0, max(9.0, hx), 0)
            fill.setColorAt(0.0, _with_alpha(accent, 115))
            fill.setColorAt(1.0, accent)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(fill)
            p.drawRoundedRect(QRectF(8, y - 2.5, max(5.0, hx - 8), 5), 2.5, 2.5)
            p.setPen(QPen(_with_alpha(accent, 30 if enabled else 8), 12))
            p.drawLine(QPointF(8, y), QPointF(max(8.0, hx), y))

        p.setPen(QPen(_with_alpha(TEXT if enabled else FAINT, 28), 1.0))
        for i in range(5):
            tx = 8 + (w - 16) * i / 4.0
            p.drawLine(QPointF(tx, y + 7), QPointF(tx, y + 10))

        glow = QRadialGradient(QPointF(hx, y), 15)
        glow.setColorAt(0.0, _with_alpha(accent, 85 if enabled else 20))
        glow.setColorAt(1.0, _with_alpha(accent, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(hx, y), 15, 15)

        ring = 9.0 if (self._hover or self._dragging) else 7.6
        p.setBrush(QColor("#f6f8fc") if enabled else QColor("#6b7280"))
        p.setPen(QPen(accent, 2.0 if enabled else 1.0))
        p.drawEllipse(QPointF(hx, y), ring, ring)
        if enabled:
            p.setBrush(accent)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(hx, y), 2.6, 2.6)


class ToggleSwitch(QAbstractButton):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(46, 24)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._position = 0.0
        self._hover = False
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim)
        self.toggled.connect(self._animate)

    def _on_anim(self, value) -> None:  # noqa: ANN001
        self._position = float(value)
        self.update()

    def _animate(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._position)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def setChecked(self, checked: bool) -> None:  # noqa: N802
        super().setChecked(checked)
        self._position = 1.0 if checked else 0.0
        self.update()

    def enterEvent(self, event) -> None:  # noqa: ANN001
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: ANN001
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        on = self.isChecked()
        accent = AMBER if on else _with_alpha(MUTED, 100)
        p.setPen(QPen(_with_alpha(accent, 125 if self._hover else 75), 1.0))
        p.setBrush(_with_alpha(accent, 50 if on else 18))
        p.drawRoundedRect(r, 12, 12)
        if on:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_with_alpha(AMBER, 65))
            p.drawRoundedRect(QRectF(3, 3, max(9.0, 3.0 + self._position * 22.0), 18), 9, 9)
        x = 3.0 + self._position * (self.width() - 24.0)
        if on:
            glow = QRadialGradient(QPointF(x + 9, 12), 15)
            glow.setColorAt(0.0, _with_alpha(accent, 85))
            glow.setColorAt(1.0, _with_alpha(accent, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(glow)
            p.drawEllipse(QPointF(x + 9, 12), 15, 15)
        p.setPen(QPen(_with_alpha(TEXT, 55), 1.0))
        p.setBrush(QColor("#f8fafc") if on else QColor("#8c97aa"))
        p.drawEllipse(QPointF(x + 9, 12), 8.0, 8.0)


class PlayButton(QAbstractButton):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(84, 84)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Play / pause (Space)")
        self.setAccessibleName("Play or pause")
        self._hover = False
        self._epoch = time.monotonic()

    def enterEvent(self, event) -> None:  # noqa: ANN001
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: ANN001
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        center = QPointF(self.width() / 2.0, self.height() / 2.0)
        playing = self.isChecked()
        t = time.monotonic() - self._epoch
        pulse = 0.5 + 0.5 * math.sin(t * 2.4)

        glow = QRadialGradient(center, 42)
        glow.setColorAt(0.0, _with_alpha(AMBER if not playing else CYAN, 50 + int(pulse * 35)))
        glow.setColorAt(1.0, _with_alpha(AMBER if not playing else CYAN, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(center, 42, 42)

        conic = QConicalGradient(center, t * 20.0)
        conic.setColorAt(0.0, AMBER)
        conic.setColorAt(0.42, PINK)
        conic.setColorAt(0.72, CYAN)
        conic.setColorAt(1.0, AMBER)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(conic, 1.6 + (0.6 if self._hover else 0.0)))
        p.drawEllipse(center, 34.5, 34.5)

        disc = QRadialGradient(center - QPointF(7, 9), 34)
        disc.setColorAt(0.0, QColor("#222735"))
        disc.setColorAt(1.0, QColor("#0a0c12"))
        p.setPen(QPen(_with_alpha(TEXT, 32), 1.0))
        p.setBrush(disc)
        p.drawEllipse(center, 30.0, 30.0)

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#f6f2e8") if not playing else CYAN)
        if playing:
            p.drawRoundedRect(QRectF(center.x() - 7.5, center.y() - 9.5, 5.2, 19), 2.0, 2.0)
            p.drawRoundedRect(QRectF(center.x() + 2.3, center.y() - 9.5, 5.2, 19), 2.0, 2.0)
        else:
            path = QPainterPath()
            path.moveTo(center.x() - 5.5, center.y() - 9.5)
            path.lineTo(center.x() + 10.8, center.y())
            path.lineTo(center.x() - 5.5, center.y() + 9.5)
            path.closeSubpath()
            p.drawPath(path)


# ---------------------------------------------------------------------------
# style picker


class StylePill(QAbstractButton):
    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setText(text)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMinimumHeight(28)
        self._hover = False

    def enterEvent(self, event) -> None:  # noqa: ANN001
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: ANN001
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        rect = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        on = self.isChecked()
        if on:
            border, fill, text = AMBER, _with_alpha(AMBER, 38), QColor("#ffd9a8")
        elif self._hover:
            border, fill, text = _with_alpha(CYAN, 120), _with_alpha(CYAN, 20), TEXT
        else:
            border, fill, text = _with_alpha(TEXT, 28), _with_alpha(TEXT, 8), MUTED
        p.setPen(QPen(border, 1.0))
        p.setBrush(fill)
        p.drawRoundedRect(rect, 8, 8)
        if on:
            glow = QRadialGradient(rect.center(), rect.width() * 0.65)
            glow.setColorAt(0.0, _with_alpha(AMBER, 22))
            glow.setColorAt(1.0, _with_alpha(AMBER, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(glow)
            p.drawRoundedRect(rect, 8, 8)
        p.setFont(_font(7.6, QFont.Weight.DemiBold, _BODY, 1.4))
        p.setPen(text)
        p.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), self.text())


class StylePicker(QWidget):
    styleChanged = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._style = STYLE_NAMES[0]
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)
        columns = 6                       # up to three pills per row
        for column in range(columns):
            grid.setColumnStretch(column, 1)
        self._buttons: dict[str, StylePill] = {}
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        per_row = 3
        for index, name in enumerate(STYLE_NAMES):
            button = StylePill(name.upper())
            button.setToolTip(STYLE_HINTS.get(name, name))
            button.clicked.connect(lambda checked=False, n=name: self._choose(n))
            self._group.addButton(button)
            row = index // per_row
            in_row = index % per_row
            row_count = min(per_row, len(STYLE_NAMES) - row * per_row)
            # Center a shorter final row: two pills start one half-column in.
            offset = per_row - row_count
            grid.addWidget(button, row, offset + in_row * 2, 1, 2)
            self._buttons[name] = button
        self.set_style(self._style)

    def style(self) -> str:
        return self._style

    def _choose(self, name: str) -> None:
        self.set_style(name, emit=True)

    def set_style(self, name: str, emit: bool = False) -> None:
        if name not in self._buttons:
            name = STYLE_NAMES[0]
        changed = name != self._style
        self._style = name
        for key, button in self._buttons.items():
            button.setChecked(key == name)
        if emit and changed:
            self.styleChanged.emit(name)


# ---------------------------------------------------------------------------
# mini decks


COMPACT_QSS = """
    QWidget#miniRoot { background-color: #080a11; }
    QLabel#miniBrand {
        color: #ffb86b; background: transparent;
    }
    QLabel#miniTitle {
        color: #f3eee4; background: transparent;
    }
    QLabel#miniStatus {
        color: #8a94a8; background: transparent;
    }
    QLabel#miniVol {
        color: #8a94a8; background: transparent;
    }
    QPushButton#miniBtn {
        background-color: rgba(255, 255, 255, 10);
        border: 1px solid rgba(255, 255, 255, 34);
        border-radius: 9px;
        color: #e7edf8;
        padding: 4px 8px;
    }
    QPushButton#miniBtn:hover {
        background-color: rgba(107, 231, 255, 24);
        border-color: rgba(107, 231, 255, 130);
    }
    QPushButton#miniBtn:pressed {
        background-color: rgba(255, 184, 107, 30);
    }
    QPushButton#miniBtn:checked {
        background-color: rgba(255, 184, 107, 40);
        border-color: rgba(255, 184, 107, 180);
        color: #ffd9a8;
    }
    QPushButton#miniPlay {
        background-color: rgba(255, 184, 107, 30);
        border: 1px solid rgba(255, 184, 107, 165);
        border-radius: 10px;
        color: #ffe1ba;
        font-size: 15px;
    }
    QPushButton#miniPlay:hover {
        background-color: rgba(255, 184, 107, 55);
    }
    QSlider::groove:horizontal {
        height: 5px;
        background: rgba(255, 255, 255, 22);
        border-radius: 2px;
    }
    QSlider::sub-page:horizontal {
        background: #b7ff6b;
        border-radius: 2px;
    }
    QSlider::handle:horizontal {
        width: 12px;
        margin: -4px 0;
        border-radius: 6px;
        background: #f6f8fc;
        border: 1px solid #b7ff6b;
    }
"""


class MiniDeck(QWidget):
    """Compact, completely static window: no animation timers at all."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("miniRoot")
        self.setStyleSheet(COMPACT_QSS)

        root = QHBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(12)

        logo = LogoMark()
        root.addWidget(logo, 0, Qt.AlignmentFlag.AlignTop)

        info = QVBoxLayout()
        info.setContentsMargins(0, 1, 0, 0)
        info.setSpacing(2)
        brand = QLabel("LOFI REACTOR")
        brand.setObjectName("miniBrand")
        brand.setFont(_font(8.0, QFont.Weight.Bold, _DISPLAY, 2.6))
        info.addWidget(brand)
        self.title = QLabel("Waiting for signal")
        self.title.setObjectName("miniTitle")
        self.title.setFont(_font(18, QFont.Weight.DemiBold, _DISPLAY, 0.3))
        info.addWidget(self.title)
        self.status = QLabel("STOPPED  ·  STANDARD")
        self.status.setObjectName("miniStatus")
        self.status.setFont(_font(8.0, QFont.Weight.DemiBold, _MONO, 0.8))
        info.addWidget(self.status)
        root.addLayout(info, 1)

        side = QVBoxLayout()
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(8)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(6)
        self.play_button = QPushButton("▶")
        self.play_button.setObjectName("miniPlay")
        self.play_button.setFixedSize(44, 34)
        self.play_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.play_button.setToolTip("Play / pause (Space)")
        buttons.addWidget(self.play_button)

        self.stop_button = QPushButton("■")
        self.stop_button.setObjectName("miniBtn")
        self.stop_button.setFixedSize(34, 34)
        self.stop_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.stop_button.setToolTip("Stop (S)")
        buttons.addWidget(self.stop_button)

        self.new_button = QPushButton("✦")
        self.new_button.setObjectName("miniBtn")
        self.new_button.setFixedSize(34, 34)
        self.new_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.new_button.setToolTip("New track (N)")
        buttons.addWidget(self.new_button)

        self.style_button = QPushButton("STANDARD")
        self.style_button.setObjectName("miniBtn")
        self.style_button.setFixedHeight(34)
        self.style_button.setMinimumWidth(84)
        self.style_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.style_button.setToolTip("Cycle music style")
        buttons.addWidget(self.style_button)

        self.auto_button = QPushButton("AUTO")
        self.auto_button.setObjectName("miniBtn")
        self.auto_button.setCheckable(True)
        self.auto_button.setFixedHeight(34)
        self.auto_button.setMinimumWidth(56)
        self.auto_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.auto_button.setToolTip("Auto evolve")
        buttons.addWidget(self.auto_button)

        self.micro_button = QPushButton("▭")
        self.micro_button.setObjectName("miniBtn")
        self.micro_button.setFixedSize(34, 34)
        self.micro_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.micro_button.setToolTip("Micro mode — just transport and volume")
        buttons.addWidget(self.micro_button)

        self.full_button = QPushButton("⤢")
        self.full_button.setObjectName("miniBtn")
        self.full_button.setFixedSize(34, 34)
        self.full_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.full_button.setToolTip("Full mode (M)")
        buttons.addWidget(self.full_button)
        side.addLayout(buttons)

        volume_row = QHBoxLayout()
        volume_row.setContentsMargins(43, 0, 0, 0)
        volume_row.setSpacing(8)
        volume_label = QLabel("VOL")
        volume_label.setObjectName("miniVol")
        volume_label.setFont(_font(7.0, QFont.Weight.DemiBold, _MONO, 1.0))
        volume_row.addWidget(volume_label)
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(72)
        self.volume.setFixedHeight(18)
        self.volume.setMinimumWidth(130)
        self.volume.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.volume.setToolTip("Volume")
        volume_row.addWidget(self.volume, 1)
        self.volume_value = QLabel("72%")
        self.volume_value.setObjectName("miniVol")
        self.volume_value.setFixedWidth(34)
        self.volume_value.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.volume_value.setFont(_font(7.5, QFont.Weight.DemiBold, _MONO, 0.4))
        volume_row.addWidget(self.volume_value)
        side.addLayout(volume_row)
        root.addLayout(side, 0)

    def set_playing(self, playing: bool) -> None:
        self.play_button.setText("❚❚" if playing else "▶")

    def set_volume(self, value: float) -> None:
        ivalue = int(round(value))
        self.volume.blockSignals(True)
        self.volume.setValue(ivalue)
        self.volume.blockSignals(False)
        self.volume_value.setText(f"{ivalue}%")

    def set_style(self, style: str) -> None:
        self.style_button.setText(style.upper())
        self.style_button.setToolTip(f"{style}: {STYLE_HINTS.get(style, '')}  ·  click to cycle")

    def set_auto(self, enabled: bool) -> None:
        self.auto_button.blockSignals(True)
        self.auto_button.setChecked(bool(enabled))
        self.auto_button.blockSignals(False)


class MicroDeck(QWidget):
    """The smallest deck: transport buttons and volume only."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("miniRoot")
        self.setStyleSheet(COMPACT_QSS)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 9, 12, 9)
        root.setSpacing(8)
        root.addStretch(1)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(6)
        self.play_button = QPushButton("▶")
        self.play_button.setObjectName("miniPlay")
        self.play_button.setFixedSize(44, 34)
        self.play_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.play_button.setToolTip("Play / pause (Space)")
        buttons.addWidget(self.play_button)

        self.stop_button = QPushButton("■")
        self.stop_button.setObjectName("miniBtn")
        self.stop_button.setFixedSize(32, 34)
        self.stop_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.stop_button.setToolTip("Stop (S)")
        buttons.addWidget(self.stop_button)

        self.new_button = QPushButton("✦")
        self.new_button.setObjectName("miniBtn")
        self.new_button.setFixedSize(32, 34)
        self.new_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.new_button.setToolTip("New track (N)")
        buttons.addWidget(self.new_button)

        self.style_button = QPushButton("STANDARD")
        self.style_button.setObjectName("miniBtn")
        self.style_button.setFixedHeight(34)
        self.style_button.setMinimumWidth(76)
        self.style_button.setSizePolicy(QSizePolicy.Policy.Expanding,
                                        QSizePolicy.Policy.Fixed)
        self.style_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.style_button.setToolTip("Cycle music style")
        buttons.addWidget(self.style_button, 1)

        self.auto_button = QPushButton("AUTO")
        self.auto_button.setObjectName("miniBtn")
        self.auto_button.setCheckable(True)
        self.auto_button.setFixedHeight(34)
        self.auto_button.setFixedWidth(52)
        self.auto_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.auto_button.setToolTip("Auto evolve")
        buttons.addWidget(self.auto_button)

        self.mini_button = QPushButton("MINI")
        self.mini_button.setObjectName("miniBtn")
        self.mini_button.setFixedSize(46, 34)
        self.mini_button.setFont(_font(7.0, QFont.Weight.DemiBold, _BODY, 0.6))
        self.mini_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.mini_button.setToolTip("Mini mode — track info and controls")
        buttons.addWidget(self.mini_button)

        self.full_button = QPushButton("FULL")
        self.full_button.setObjectName("miniBtn")
        self.full_button.setFixedSize(44, 34)
        self.full_button.setFont(_font(7.0, QFont.Weight.DemiBold, _BODY, 0.6))
        self.full_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.full_button.setToolTip("Full mode (M)")
        buttons.addWidget(self.full_button)
        root.addLayout(buttons)

        volume_row = QHBoxLayout()
        volume_row.setContentsMargins(2, 0, 0, 0)
        volume_row.setSpacing(8)
        volume_label = QLabel("VOL")
        volume_label.setObjectName("miniVol")
        volume_label.setFixedWidth(26)
        volume_label.setFont(_font(7.0, QFont.Weight.DemiBold, _MONO, 1.0))
        volume_row.addWidget(volume_label)
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(72)
        self.volume.setFixedHeight(18)
        self.volume.setMinimumWidth(150)
        self.volume.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.volume.setToolTip("Volume")
        volume_row.addWidget(self.volume, 1)
        self.volume_value = QLabel("72%")
        self.volume_value.setObjectName("miniVol")
        self.volume_value.setFixedWidth(34)
        self.volume_value.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.volume_value.setFont(_font(7.5, QFont.Weight.DemiBold, _MONO, 0.4))
        volume_row.addWidget(self.volume_value)
        root.addLayout(volume_row)
        root.addStretch(1)

    def set_playing(self, playing: bool) -> None:
        self.play_button.setText("❚❚" if playing else "▶")

    def set_volume(self, value: float) -> None:
        ivalue = int(round(value))
        self.volume.blockSignals(True)
        self.volume.setValue(ivalue)
        self.volume.blockSignals(False)
        self.volume_value.setText(f"{ivalue}%")

    def set_style(self, style: str) -> None:
        self.style_button.setText(style.upper())
        self.style_button.setToolTip(
            f"{style}: {STYLE_HINTS.get(style, '')}  ·  click to cycle"
        )

    def set_auto(self, enabled: bool) -> None:
        self.auto_button.blockSignals(True)
        self.auto_button.setChecked(bool(enabled))
        self.auto_button.blockSignals(False)


# ---------------------------------------------------------------------------
# background


class AuroraStage(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self._phase = 0.0
        self._frame = 0
        rng = random.Random(7719)
        self._grain = [
            (rng.random(), rng.random(), rng.choice((8, 10, 12, 16)))
            for _ in range(340)
        ]
        self._active = True
        self._timer = QTimer(self)
        self._timer.setInterval(125)
        self._timer.timeout.connect(self._step)
        self._timer.start()

    def set_active(self, active: bool) -> None:
        active = bool(active)
        if active == self._active:
            return
        self._active = active
        if active:
            self._timer.start()
        else:
            self._timer.stop()
            self.update()

    def _step(self) -> None:
        if not self._active:
            return
        self._phase += 0.043
        self._frame += 1
        self.update()

    def paintEvent(self, event) -> None:  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = float(self.width())
        h = float(self.height())

        bg = QLinearGradient(0, 0, 0, h)
        bg.setColorAt(0.0, QColor("#080910"))
        bg.setColorAt(0.48, QColor("#0b0a12"))
        bg.setColorAt(1.0, QColor("#06070b"))
        p.fillRect(self.rect(), bg)

        t = self._phase
        blobs = (
            (0.18 + 0.05 * math.sin(t * 0.7), 0.18 + 0.04 * math.cos(t * 0.53),
             0.48, QColor(255, 138, 61, 46)),
            (0.78 + 0.06 * math.cos(t * 0.61), 0.24 + 0.05 * math.sin(t * 0.47),
             0.43, QColor(255, 79, 154, 42)),
            (0.58 + 0.05 * math.sin(t * 0.43), 0.86 + 0.04 * math.cos(t * 0.67),
             0.5, QColor(79, 215, 255, 28)),
            (0.05 + 0.04 * math.cos(t * 0.71), 0.82 + 0.03 * math.sin(t * 0.59),
             0.38, QColor(107, 77, 255, 30)),
        )
        p.setPen(Qt.PenStyle.NoPen)
        for bx, by, br, color in blobs:
            radius = br * min(w, h)
            grad = QRadialGradient(QPointF(bx * w, by * h), radius)
            grad.setColorAt(0.0, color)
            grad.setColorAt(0.55, _with_alpha(color, int(color.alpha() * 0.35)))
            grad.setColorAt(1.0, _with_alpha(color, 0))
            p.setBrush(grad)
            p.drawEllipse(QPointF(bx * w, by * h), radius, radius)

        p.setPen(QPen(_with_alpha(TEXT, 5), 1.0))
        for x in range(0, int(w), 72):
            p.drawLine(x, 0, x, int(h))
        for y in range(0, int(h), 72):
            p.drawLine(0, y, int(w), y)

        top = QLinearGradient(0, 0, w, 0)
        top.setColorAt(0.0, _with_alpha(CYAN, 0))
        top.setColorAt(0.25, _with_alpha(CYAN, 45))
        top.setColorAt(0.5, _with_alpha(PINK, 65))
        top.setColorAt(0.75, _with_alpha(AMBER, 35))
        top.setColorAt(1.0, _with_alpha(AMBER, 0))
        p.setPen(QPen(top, 1.0))
        p.drawLine(0, 1, int(w), 1)

        # subtle film grain
        for i, (gx, gy, alpha) in enumerate(self._grain):
            if (i + self._frame) % 3:
                continue
            px = (gx * w + math.sin(t * 3.0 + i) * 2.0) % w
            py = (gy * h + math.cos(t * 2.2 + i * 0.7) * 2.0) % h
            p.setPen(QPen(_with_alpha(TEXT, alpha), 1.0))
            p.drawPoint(QPointF(px, py))

        vignette = QRadialGradient(QPointF(w * 0.5, h * 0.46), max(w, h) * 0.72)
        vignette.setColorAt(0.0, QColor(0, 0, 0, 0))
        vignette.setColorAt(0.62, QColor(0, 0, 0, 38))
        vignette.setColorAt(1.0, QColor(0, 0, 0, 155))
        p.setBrush(vignette)
        p.drawRect(self.rect())


# ---------------------------------------------------------------------------
# visualiser


class VisualizerWidget(QWidget):
    def __init__(self, engine: LofiEngine, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.setMinimumSize(360, 300)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._levels = np.zeros(64, dtype=np.float32)
        self._t = 0.0
        self._last = time.monotonic()
        self._frame = 0
        self._spec_key: tuple[int, int] | None = None
        self._spec_window = np.hanning(2048)
        self._band_starts = np.zeros(64, dtype=np.int64)
        self._band_ends = np.zeros(64, dtype=np.int64)
        self._band_nonempty = np.zeros(64, dtype=bool)
        rng = random.Random(4127)
        self._dust = [
            (rng.random() * math.tau, rng.uniform(0.15, 0.95), rng.uniform(0.6, 2.2),
             rng.uniform(0.0, 1.0))
            for _ in range(44)
        ]

    def tick(self) -> None:
        now = time.monotonic()
        dt = min(0.1, max(0.001, now - self._last))
        self._last = now
        self._t += dt
        self._frame += 1
        track = self.engine.track
        if track is not None and self.engine.playing:
            if self._frame % 2 == 0:
                samples = self.engine.snapshot(2048).astype(np.float64)
                if samples.size:
                    key = (samples.size, int(track.sample_rate))
                    if key != self._spec_key:
                        freqs = np.fft.rfftfreq(samples.size, 1.0 / track.sample_rate)
                        edges = np.geomspace(38.0, 14500.0, self._levels.size + 1)
                        self._band_starts = np.searchsorted(freqs, edges[:-1], side="left")
                        self._band_ends = np.searchsorted(freqs, edges[1:], side="left")
                        self._band_nonempty = self._band_ends > self._band_starts
                        self._spec_window = np.hanning(samples.size)
                        self._spec_key = key
                    mag = np.abs(np.fft.rfft(samples * self._spec_window))
                    power = mag * mag
                    new = np.zeros_like(self._levels)
                    for i in range(self._levels.size):
                        if self._band_nonempty[i]:
                            band = float(np.sqrt(power[
                                self._band_starts[i]:self._band_ends[i]
                            ].mean()))
                            new[i] = min(1.0, np.log1p(band) / 6.4)
                    self._levels *= 0.55
                    self._levels += new.astype(np.float32) * 0.45
        else:
            self._levels *= 0.9
        self.update()

    def reset(self) -> None:
        """Drop the spectrum to silence and repaint once (no timer)."""
        self._levels.fill(0.0)
        self._last = time.monotonic()
        self.update()

    def paintEvent(self, event) -> None:  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        w = float(self.width())
        h = float(self.height())
        cx = w / 2.0
        cy = h / 2.0 + 2.0
        limit = min(w, h) / 2.0 - 6.0
        radius = min(w, h) * 0.28
        spec_base = radius + 16.0
        spec_len = min(46.0, max(16.0, limit - spec_base - 46.0))
        wave_r = spec_base + spec_len + 14.0
        progress_r = wave_r + 13.0

        track = self.engine.track
        frac = self.engine.position_fraction() if track else 0.0
        playing = self.engine.playing

        # soft halo
        p.setPen(Qt.PenStyle.NoPen)
        halo = QRadialGradient(QPointF(cx, cy), radius * 1.9)
        halo.setColorAt(0.0, _with_alpha(AMBER, 26 if playing else 13))
        halo.setColorAt(0.5, _with_alpha(PINK, 10 if playing else 5))
        halo.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setBrush(halo)
        p.drawEllipse(QPointF(cx, cy), radius * 1.9, radius * 1.9)

        # spectrum petals
        for i, level in enumerate(self._levels):
            ang = -math.pi / 2.0 + (i / self._levels.size) * math.tau
            length = 2.0 + float(level) * spec_len
            x0 = cx + math.cos(ang) * spec_base
            y0 = cy + math.sin(ang) * spec_base
            x1 = cx + math.cos(ang) * (spec_base + length)
            y1 = cy + math.sin(ang) * (spec_base + length)
            color = _mix(CYAN, PINK, i / max(1, self._levels.size - 1))
            if i % 3 == 0:
                color = _mix(color, AMBER, 0.35)
            p.setPen(QPen(_with_alpha(color, 24), 6.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(x0, y0), QPointF(x1, y1))
            p.setPen(QPen(_with_alpha(color, 205), 2.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(x0, y0), QPointF(x1, y1))

        # loop waveform halo (thin radial ticks, no giant filled path)
        if track is not None and track.peaks.size:
            peaks = track.peaks
            smooth = np.convolve(peaks, np.ones(7, dtype=np.float32) / 7.0, mode="same")
            count = smooth.size
            p.setPen(QPen(_with_alpha(CYAN, 30), 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), wave_r, wave_r)
            for i in range(0, count, 2):
                ang = -math.pi / 2.0 + (i / count) * math.tau
                amp = 1.0 + float(smooth[i]) * 10.0
                color = _mix(CYAN, PINK, i / max(1, count - 1))
                p.setPen(QPen(_with_alpha(color, 95), 1.2,
                              Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(
                    QPointF(cx + math.cos(ang) * (wave_r + 1.0),
                            cy + math.sin(ang) * (wave_r + 1.0)),
                    QPointF(cx + math.cos(ang) * (wave_r + amp),
                            cy + math.sin(ang) * (wave_r + amp)),
                )

            # radial tick marks around the loop
            p.setPen(QPen(_with_alpha(TEXT, 16), 1.0))
            for i in range(0, count, 16):
                ang = -math.pi / 2.0 + (i / count) * math.tau
                p.drawLine(
                    QPointF(cx + math.cos(ang) * (wave_r + 14),
                            cy + math.sin(ang) * (wave_r + 14)),
                    QPointF(cx + math.cos(ang) * (wave_r + 19),
                            cy + math.sin(ang) * (wave_r + 19)),
                )

            ang = -math.pi / 2.0 + frac * math.tau
            p.setPen(Qt.PenStyle.NoPen)
            glow = QRadialGradient(
                QPointF(cx + math.cos(ang) * wave_r, cy + math.sin(ang) * wave_r), 14
            )
            glow.setColorAt(0.0, _with_alpha(AMBER, 150))
            glow.setColorAt(1.0, _with_alpha(AMBER, 0))
            p.setBrush(glow)
            p.drawEllipse(QPointF(cx + math.cos(ang) * wave_r,
                                  cy + math.sin(ang) * wave_r), 14, 14)
            p.setBrush(AMBER)
            p.drawEllipse(QPointF(cx + math.cos(ang) * wave_r,
                                  cy + math.sin(ang) * wave_r), 3.2, 3.2)

            p.setPen(QPen(_with_alpha(AMBER, 85), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(
                QRectF(cx - progress_r, cy - progress_r, progress_r * 2, progress_r * 2),
                int(90 * 16), int(-frac * 360 * 16),
            )

        # tonearm
        pivot = QPointF(cx + radius * 1.42, cy - radius * 1.06)
        head = QPointF(cx + radius * 0.44, cy - radius * 0.14)
        p.setPen(QPen(_with_alpha(TEXT, 38), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(pivot, head)
        p.setPen(QPen(_with_alpha(AMBER, 80), 1.0))
        p.drawLine(pivot, head)
        p.setPen(QPen(_with_alpha(TEXT, 55), 1.0))
        p.setBrush(_with_alpha(INK, 210))
        p.drawEllipse(pivot, 7.0, 7.0)
        p.setBrush(_with_alpha(AMBER, 120))
        p.setPen(QPen(_with_alpha(AMBER, 140), 1.0))
        p.drawEllipse(pivot, 3.0, 3.0)
        p.setPen(QPen(_with_alpha(TEXT, 55), 1.2))
        p.setBrush(_with_alpha(TEXT, 22))
        p.drawEllipse(head, 4.2, 4.2)

        # vinyl
        shadow = QRectF(cx - radius + 5, cy - radius + 9, radius * 2, radius * 2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 80))
        p.drawEllipse(shadow)
        disc = QRadialGradient(QPointF(cx - radius * 0.35, cy - radius * 0.4), radius * 1.45)
        disc.setColorAt(0.0, QColor("#20232e"))
        disc.setColorAt(0.55, QColor("#0d0f16"))
        disc.setColorAt(1.0, QColor("#05060a"))
        p.setBrush(disc)
        p.setPen(QPen(_with_alpha(TEXT, 24), 1.0))
        p.drawEllipse(QPointF(cx, cy), radius, radius)

        for i in range(1, 20):
            rr = radius * (0.36 + 0.64 * i / 20.0)
            p.setPen(QPen(_with_alpha(TEXT, 7 + (i % 3) * 3), 0.8))
            p.drawEllipse(QPointF(cx, cy), rr, rr)

        # rotating specular grooves
        rot = self._t * (34.0 if playing else 4.0)
        for k in range(4):
            ang = math.radians(rot + k * 91.0)
            p.setPen(QPen(_with_alpha(TEXT, 20), 1.0))
            p.drawArc(
                QRectF(cx - radius * 0.78, cy - radius * 0.78,
                       radius * 1.56, radius * 1.56),
                int(ang * 16), int(34 * 16),
            )

        label_r = radius * 0.355
        label_grad = QLinearGradient(cx - label_r, cy - label_r, cx + label_r, cy + label_r)
        label_grad.setColorAt(0.0, AMBER)
        label_grad.setColorAt(0.55, QColor("#ff9a72"))
        label_grad.setColorAt(1.0, PINK)
        p.setPen(QPen(_with_alpha(INK, 90), 2.0))
        p.setBrush(label_grad)
        p.drawEllipse(QPointF(cx, cy), label_r, label_r)
        p.setPen(QPen(_with_alpha(INK, 45), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(cx, cy), label_r * 0.82, label_r * 0.82)

        # label notch rotates with the record
        notch_ang = math.radians(self._t * (70.0 if playing else 8.0))
        nx = cx + math.cos(notch_ang) * label_r * 0.9
        ny = cy + math.sin(notch_ang) * label_r * 0.9
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_with_alpha(INK, 125))
        p.drawEllipse(QPointF(nx, ny), 2.0, 2.0)

        bpm_text = str(track.spec.bpm) if track else "--"
        bpm_font = _font(max(15.0, label_r * 0.5), QFont.Weight.Bold, _DISPLAY, 0.5)
        p.setFont(bpm_font)
        p.setPen(_with_alpha(INK, 225))
        p.drawText(
            QRectF(cx - label_r, cy - label_r * 0.46, label_r * 2, label_r * 0.72),
            int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
            bpm_text,
        )
        p.setFont(_font(max(6.5, label_r * 0.17), QFont.Weight.DemiBold, _BODY, 1.6))
        p.setPen(_with_alpha(INK, 175))
        p.drawText(
            QRectF(cx - label_r, cy + label_r * 0.16, label_r * 2, label_r * 0.28),
            int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
            "BPM",
        )
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_with_alpha(INK, 170))
        p.drawEllipse(QPointF(cx, cy), 2.5, 2.5)

        # dust motes
        for j, (ang0, rr, size, phase) in enumerate(self._dust):
            ang = ang0 + self._t * (0.02 + 0.008 * (j % 5)) * (1 if playing else 0.2)
            rad = radius * rr * (1.35 + 0.1 * math.sin(self._t * 0.5 + phase * 6))
            dx = cx + math.cos(ang) * rad
            dy = cy + math.sin(ang) * rad * 0.72
            alpha = int(14 + 24 * (0.5 + 0.5 * math.sin(self._t + j)))
            p.setBrush(_with_alpha(AMBER if j % 3 == 0 else CYAN, alpha))
            p.drawEllipse(QPointF(dx, dy), size, size)

        if track is None:
            p.setFont(_font(8.0, QFont.Weight.DemiBold, _MONO, 2.0))
            p.setPen(_with_alpha(MUTED, 150))
            p.drawText(
                QRectF(0, h - 24, w, 16),
                int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
                "WAITING FOR THE FIRST TAKE",
            )


# ---------------------------------------------------------------------------
# track info / step grid


class TrackInfoWidget(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(88)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 4, 2, 0)
        layout.setSpacing(2)

        self.title = QLabel("Waiting for signal")
        self.title.setStyleSheet("background: transparent; color: #f3eee4;")
        self.title.setFont(_font(25, QFont.Weight.DemiBold, _DISPLAY, 0.6))
        layout.addWidget(self.title)

        meta_row = QHBoxLayout()
        meta_row.setContentsMargins(0, 0, 0, 0)
        meta_row.setSpacing(8)
        self.meta = QLabel("GENERATIVE LO-FI ENGINE")
        self.meta.setStyleSheet("background: transparent; color: #8a94a8;")
        self.meta.setFont(_font(8.5, QFont.Weight.DemiBold, _MONO, 1.15))
        meta_row.addWidget(self.meta)
        meta_row.addStretch(1)
        self.seed = QLabel("")
        self.seed.setStyleSheet("background: transparent; color: #5d6678;")
        self.seed.setFont(_font(7.5, QFont.Weight.DemiBold, _MONO, 1.0))
        meta_row.addWidget(self.seed)
        layout.addLayout(meta_row)

        self.chords = QLabel("—")
        self.chords.setStyleSheet("background: transparent; color: #ff9fc8;")
        self.chords.setFont(_font(9.5, QFont.Weight.DemiBold, _MONO, 1.1))
        layout.addWidget(self.chords)
        layout.addStretch(1)

    def set_track(self, spec: TrackSpec, speed: float) -> None:
        self.title.setText(spec.title)
        self.meta.setText(
            f"{spec.key_name} {spec.scale_name.upper()}   ·   {spec.bpm} BPM"
        )
        self.chords.setText("   ·   ".join(spec.chord_names))
        self.seed.setText(f"SEED {spec.seed_hex}")
        self.set_speed(speed)

    def set_speed(self, speed: float) -> None:
        current = self.meta.text()
        base = current.split("   ·   TAPE")[0]
        self.meta.setText(f"{base}   ·   TAPE {speed:.2f}×")


class StepGridWidget(QWidget):
    COLORS = {
        "kick": AMBER,
        "snare": PINK,
        "hat": CYAN,
        "open": VIOLET,
        "perc": LIME,
    }
    LABELS = {
        "kick": "KICK",
        "snare": "SNARE",
        "hat": "HAT",
        "open": "OPEN",
        "perc": "PERC",
    }

    def __init__(self, engine: LofiEngine, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.engine = engine
        self._last_step = -1
        self.setFixedHeight(150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def reset(self) -> None:
        self._last_step = -1
        self.update()

    def tick(self) -> None:
        track = self.engine.track
        if track is None:
            return
        frac = self.engine.position_fraction()
        step = int(frac * track.spec.total_steps)
        if step != self._last_step:
            self._last_step = step
            self.update()

    def paintEvent(self, event) -> None:  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        w = float(self.width())
        h = float(self.height())
        r = QRectF(0.5, 0.5, w - 1, h - 1)
        p.setPen(QPen(_with_alpha(TEXT, 18), 1.0))
        p.setBrush(_with_alpha(QColor("#0d1018"), 175))
        p.drawRoundedRect(r, 18, 18)

        p.setFont(_font(8.0, QFont.Weight.DemiBold, _BODY, 1.8))
        p.setPen(_with_alpha(MUTED, 220))
        p.drawText(QRectF(20, 10, 260, 14),
                   int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                   "GENERATED PATTERN")

        track = self.engine.track
        if track is None:
            p.setFont(_font(8.5, QFont.Weight.DemiBold, _MONO, 1.2))
            p.setPen(_with_alpha(FAINT, 180))
            p.drawText(
                QRectF(0, 52, w, 24),
                int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
                "THE MACHINE IS LISTENING…",
            )
            return

        frac = self.engine.position_fraction()
        total_steps = track.spec.total_steps
        step_float = frac * total_steps
        bar = min(track.spec.bars, int(step_float // 16))
        step = int(step_float) % 16
        if bar == track.spec.bars:
            bar = track.spec.bars - 1
        p.setFont(_font(8.5, QFont.Weight.DemiBold, _MONO, 1.05))
        p.setPen(_with_alpha(MUTED, 225))
        p.drawText(
            QRectF(w - 250, 10, 230, 14),
            int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
            f"BAR {bar + 1:02d} / {track.spec.bars:02d}     STEP {step + 1:02d} / 16",
        )

        left = 72.0
        right = 18.0
        gap = 4.0
        cell_w = (w - left - right - gap * 15) / 16.0
        row_h = 15.0
        row_gap = 4.0
        y0 = 34.0
        rows = ("kick", "snare", "hat", "open", "perc")
        base = bar * 16
        pulse = 0.55 + 0.45 * math.sin(time.monotonic() * 7.0)

        for ri, row in enumerate(rows):
            y = y0 + ri * (row_h + row_gap)
            color = self.COLORS[row]
            p.setFont(_font(7.5, QFont.Weight.DemiBold, _MONO, 1.0))
            p.setPen(_with_alpha(color, 190))
            p.drawText(
                QRectF(18, y, 48, row_h),
                int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                self.LABELS[row],
            )
            for col in range(16):
                x = left + col * (cell_w + gap)
                cell = QRectF(x, y, cell_w, row_h)
                velocity = float(track.spec.drums[row][base + col])
                is_now = col == step
                if velocity > 0.0:
                    alpha = int(38 + min(1.0, velocity) * 155)
                    p.setPen(QPen(_with_alpha(color, 80 if not is_now else 190), 1.0))
                    p.setBrush(_with_alpha(color, alpha))
                    p.drawRoundedRect(cell, 3.5, 3.5)
                    if is_now:
                        p.setPen(QPen(_with_alpha(color, int(90 * pulse)), 2.0))
                        p.setBrush(Qt.BrushStyle.NoBrush)
                        p.drawRoundedRect(cell.adjusted(-1.5, -1.5, 1.5, 1.5), 4.5, 4.5)
                else:
                    p.setPen(QPen(_with_alpha(TEXT, 8), 1.0))
                    p.setBrush(_with_alpha(TEXT, 7 if not is_now else 16))
                    p.drawRoundedRect(cell, 3.5, 3.5)

            if ri < len(rows) - 1:
                p.setPen(QPen(_with_alpha(TEXT, 5), 1.0))
                p.drawLine(QPointF(18, y + row_h + row_gap / 2),
                           QPointF(w - 18, y + row_h + row_gap / 2))

        # beat group separators and playhead
        for beat in (4, 8, 12):
            x = left + beat * (cell_w + gap) - gap / 2.0
            p.setPen(QPen(_with_alpha(TEXT, 18), 1.0))
            p.drawLine(QPointF(x, y0 - 3), QPointF(x, y0 + 5 * row_h + 4 * row_gap))

        x = left + step * (cell_w + gap) + cell_w / 2.0
        p.setPen(QPen(_with_alpha(AMBER, int(35 + 35 * pulse)), 1.0))
        p.drawLine(QPointF(x, y0 - 2), QPointF(x, y0 + 5 * row_h + 4 * row_gap + 2))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_with_alpha(AMBER, 230))
        path = QPainterPath()
        path.moveTo(x - 3.5, y0 - 7)
        path.lineTo(x + 3.5, y0 - 7)
        path.lineTo(x, y0 - 2)
        path.closeSubpath()
        p.drawPath(path)


# ---------------------------------------------------------------------------
# rendering worker


class RenderService(QObject):
    started = Signal(int)
    finished = Signal(int, object)
    failed = Signal(int, str)
    busyChanged = Signal(bool)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._busy = False
        self._pending: tuple[int, TrackSpec] | None = None
        self._seq = 0
        self.finished.connect(self._advance)
        self.failed.connect(self._advance)

    @property
    def busy(self) -> bool:
        return self._busy

    def request(self, spec: TrackSpec) -> int:
        self._seq += 1
        seq = self._seq
        if self._busy:
            self._pending = (seq, spec)
        else:
            self._start(seq, spec)
        return seq

    def _start(self, seq: int, spec: TrackSpec) -> None:
        self._busy = True
        self.busyChanged.emit(True)
        self.started.emit(seq)
        thread = threading.Thread(
            target=self._run,
            args=(seq, spec),
            name=f"lofi-render-{seq}",
            daemon=True,
        )
        thread.start()

    def _run(self, seq: int, spec: TrackSpec) -> None:
        try:
            track = render_track(spec)
        except Exception:
            self.failed.emit(seq, traceback.format_exc())
        else:
            self.finished.emit(seq, track)

    def _advance(self, *args) -> None:  # noqa: ANN002
        if self._pending is not None:
            seq, spec = self._pending
            self._pending = None
            self._start(seq, spec)
        else:
            self._busy = False
            self.busyChanged.emit(False)


# ---------------------------------------------------------------------------
# main window


class MainWindow(QMainWindow):
    def __init__(self, *, autoplay: bool = False, mute: bool = False,
                 no_audio: bool = False, smoke: bool = False,
                 mode: str | None = None) -> None:
        super().__init__()
        _init_fonts()
        self.setWindowTitle("Lofi Reactor")
        self.setMinimumSize(1040, 700)
        self.resize(1280, 860)

        self._autoplay_pending = autoplay
        self._mute = mute
        self._no_audio = no_audio
        self._smoke = smoke
        self._seed = random.SystemRandom().randint(1, 0xFFFFFFFF)
        self._latest_seq = 0
        self._loaded_seq = 0
        self._auto_guard = False
        self._play_when_ready = autoplay
        self._toast_token = 0
        self._toast_text = ""
        self._settings = SettingsStore()
        values = self._settings.load()
        self._mode = "full"
        self._full_size = QSize(1280, 860)
        self._full_maximized = False
        self._minimized = False
        self._full_ready = False
        self._micro_size = QSize(int(values["micro_w"]), int(values["micro_h"]))
        self._animations = bool(values["animations"])
        self._saved_mode = str(values["mode"])
        self._status = "STANDBY"
        self._status_color = MUTED

        # Authoritative control state.  In MICRO the FULL sliders do not
        # exist yet, so every setting lives here and the FULL deck is
        # initialised from these values when it is first built.
        self._tempo = int(values["tempo"])
        self._swing = int(values["swing"])
        self._randomness = int(values["randomness"])
        self._speed = float(values["speed"])
        self._volume = int(values["volume"])
        self._interval = int(values["interval"])
        self._style_name = str(values["style"])
        self._auto_enabled = bool(values["auto"])
        self._auto_remaining = self._interval * 60

        self.engine = LofiEngine()
        self.engine.set_speed(self._speed)

        self._render_service = RenderService(self)
        self._render_service.busyChanged.connect(self._on_busy_changed)
        self._render_service.finished.connect(self._on_render_finished)
        self._render_service.failed.connect(self._on_render_failed)

        self._build_ui()
        self.engine.set_volume(0.0 if mute else float(self._volume) / 100.0)
        self._apply_dark_titlebar()

        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(650)
        self._render_timer.timeout.connect(self._request_render)

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(700)
        self._save_timer.timeout.connect(self._save_settings)

        self._ui_timer = QTimer(self)
        self._ui_timer.setInterval(66)
        self._ui_timer.timeout.connect(self._ui_tick)

        self._auto_timer = QTimer(self)
        self._auto_timer.setInterval(1000)
        self._auto_timer.timeout.connect(self._auto_tick)

        self._shortcuts = []
        for sequence, callback in (
            (QKeySequence(Qt.Key.Key_Space), self._toggle_play),
            (QKeySequence(Qt.Key.Key_S), self._stop_playback),
            (QKeySequence(Qt.Key.Key_N), self._new_track),
            (QKeySequence(Qt.Key.Key_M), self._cycle_mode),
            (QKeySequence(Qt.Key.Key_A), self._toggle_animations),
            (QKeySequence(Qt.Key.Key_Escape), self.close),
        ):
            shortcut = QShortcut(sequence, self)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.activated.connect(callback)
            self._shortcuts.append(shortcut)

        self._update_auto_ui()
        target_mode = mode if mode in ("micro", "mini", "full") else self._saved_mode
        self._apply_mode(target_mode, initial=True)
        QTimer.singleShot(120, self._request_render)

    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        self.setStyleSheet("""
            QToolTip {
                background-color: #121620;
                color: #e8eef9;
                border: 1px solid #293140;
                padding: 6px 8px;
            }
            QFrame#panel {
                background-color: rgba(13, 16, 24, 208);
                border: 1px solid rgba(255, 255, 255, 20);
                border-radius: 22px;
            }
            QPushButton#ghost {
                background-color: rgba(255, 255, 255, 8);
                border: 1px solid rgba(255, 255, 255, 28);
                border-radius: 12px;
                color: #e7edf8;
                padding: 9px 14px;
            }
            QPushButton#ghost:hover {
                background-color: rgba(107, 231, 255, 22);
                border-color: rgba(107, 231, 255, 120);
            }
            QPushButton#ghost:pressed {
                background-color: rgba(255, 184, 107, 26);
                border-color: rgba(255, 184, 107, 130);
            }
            QPushButton#ghost:disabled {
                color: rgba(138, 148, 168, 120);
                border-color: rgba(255, 255, 255, 12);
            }
            QScrollArea { background: transparent; border: none; }
            QScrollArea > QWidget > QWidget { background: transparent; }
            QScrollBar:vertical {
                background: transparent;
                width: 5px;
                margin: 4px 0 4px 0;
            }
            QScrollBar::handle:vertical {
                background: rgba(255, 255, 255, 38);
                border-radius: 2px;
                min-height: 28px;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0px;
            }
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
                background: transparent;
            }
        """)

        self.stack = QStackedWidget(self)
        self.stack.setStyleSheet("background: #080a11; border: none;")
        self.setCentralWidget(self.stack)

        # Only the compact decks exist at startup.  The full deck (aurora,
        # vinyl visualiser, step grid, control panel) is built by
        # _ensure_full_ui() the first time the user switches to FULL.
        self.mini = MiniDeck()
        self.stack.addWidget(self.mini)
        self.mini.play_button.clicked.connect(self._toggle_play)
        self.mini.stop_button.clicked.connect(self._stop_playback)
        self.mini.new_button.clicked.connect(self._new_track)
        self.mini.micro_button.clicked.connect(lambda: self._apply_mode("micro"))
        self.mini.full_button.clicked.connect(lambda: self._apply_mode("full"))
        self.mini.auto_button.toggled.connect(self._set_auto)
        self.mini.style_button.clicked.connect(self._cycle_style)
        self.mini.volume.valueChanged.connect(self._on_mini_volume)
        self.mini.set_volume(float(self._volume))
        self.mini.set_style(self._style_name)
        self.mini.set_auto(self._auto_enabled)

        self.micro = MicroDeck()
        self.stack.addWidget(self.micro)
        self.micro.play_button.clicked.connect(self._toggle_play)
        self.micro.stop_button.clicked.connect(self._stop_playback)
        self.micro.new_button.clicked.connect(self._new_track)
        self.micro.mini_button.clicked.connect(lambda: self._apply_mode("mini"))
        self.micro.full_button.clicked.connect(lambda: self._apply_mode("full"))
        self.micro.auto_button.toggled.connect(self._set_auto)
        self.micro.style_button.clicked.connect(self._cycle_style)
        self.micro.volume.valueChanged.connect(self._on_mini_volume)
        self.micro.set_volume(float(self._volume))
        self.micro.set_style(self._style_name)
        self.micro.set_auto(self._auto_enabled)

    def _ensure_full_ui(self) -> None:
        """Build the heavy FULL deck on first use, keeping MICRO lean."""
        if self._full_ready:
            return
        values = {
            "tempo": self._tempo,
            "swing": self._swing,
            "randomness": self._randomness,
            "speed": self._speed,
            "volume": self._volume,
            "auto": self._auto_enabled,
            "interval": self._interval,
            "style": self._style_name,
        }

        stage = AuroraStage()
        self.stage = stage
        self.stack.addWidget(stage)
        root = QVBoxLayout(stage)
        root.setContentsMargins(26, 18, 26, 12)
        root.setSpacing(10)

        # header ---------------------------------------------------------
        header = QHBoxLayout()
        header.setContentsMargins(2, 0, 2, 0)
        header.setSpacing(12)
        header.addWidget(LogoMark())
        header.addWidget(BrandWidget())
        header.addStretch(1)
        self.countdown_label = QLabel("")
        self.countdown_label.setTextFormat(Qt.TextFormat.RichText)
        self.countdown_label.setStyleSheet("background: transparent;")
        self.countdown_label.setFont(_font(8.5, QFont.Weight.DemiBold, _MONO, 1.1))
        self.countdown_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.countdown_label.setFixedWidth(176)
        header.addWidget(self.countdown_label)
        self.anim_button = QPushButton("◉  ANIM: ON")
        self.anim_button.setObjectName("ghost")
        self.anim_button.setFont(_font(8.0, QFont.Weight.DemiBold, _BODY, 0.8))
        self.anim_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.anim_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.anim_button.setFixedHeight(32)
        self.anim_button.setToolTip(
            "Disable aurora, vinyl, spectrum and step-grid animation (A). Music keeps playing."
        )
        self.anim_button.clicked.connect(self._toggle_animations)
        header.addWidget(self.anim_button)
        self.micro_button = QPushButton("▭  MICRO")
        self.micro_button.setObjectName("ghost")
        self.micro_button.setFont(_font(8.0, QFont.Weight.DemiBold, _BODY, 0.8))
        self.micro_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.micro_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.micro_button.setFixedHeight(32)
        self.micro_button.setToolTip("Micro mode — transport and volume only")
        self.micro_button.clicked.connect(lambda: self._apply_mode("micro"))
        header.addWidget(self.micro_button)
        self.mini_button = QPushButton("⤡  MINI")
        self.mini_button.setObjectName("ghost")
        self.mini_button.setFont(_font(8.0, QFont.Weight.DemiBold, _BODY, 0.8))
        self.mini_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mini_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.mini_button.setFixedHeight(32)
        self.mini_button.setToolTip("Mini mode — track info and controls")
        self.mini_button.clicked.connect(lambda: self._apply_mode("mini"))
        header.addWidget(self.mini_button)
        self.status_chip = StatusChip()
        header.addWidget(self.status_chip)
        root.addLayout(header)

        # middle ---------------------------------------------------------
        middle = QHBoxLayout()
        middle.setContentsMargins(0, 0, 0, 0)
        middle.setSpacing(14)

        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(0)
        self.visualizer = VisualizerWidget(self.engine)
        left.addWidget(self.visualizer, 1)
        self.track_info = TrackInfoWidget()
        left.addWidget(self.track_info)
        middle.addLayout(left, 1)

        self.controls = self._build_controls(values)
        middle.addWidget(self.controls)
        root.addLayout(middle, 1)

        # step grid ------------------------------------------------------
        self.step_grid = StepGridWidget(self.engine)
        root.addWidget(self.step_grid)

        # footer ---------------------------------------------------------
        footer = QHBoxLayout()
        footer.setContentsMargins(4, 0, 4, 0)
        hint = QLabel("SPACE  PLAY/PAUSE   S  STOP   N  NEW   M  MODE   A  ANIM   ESC  EXIT")
        hint.setStyleSheet("background: transparent; color: rgba(138,148,168,150);")
        hint.setFont(_font(7.5, QFont.Weight.DemiBold, _MONO, 1.05))
        footer.addWidget(hint)
        footer.addStretch(1)
        version = QLabel(f"PORTABLE  ·  v{__version__}")
        version.setStyleSheet("background: transparent; color: rgba(93,102,120,180);")
        version.setFont(_font(7.5, QFont.Weight.DemiBold, _MONO, 1.1))
        footer.addWidget(version)
        root.addLayout(footer)

        self._full_ready = True
        self._sync_full()

    def _sync_full(self) -> None:
        """Push current engine/status state into a freshly built FULL deck."""
        if not self._full_ready:
            return
        self.play_button.setChecked(self.engine.playing or self._play_when_ready)
        self.status_chip.set_state(self._status, self._status_color)
        self._update_anim_button()
        self._update_auto_ui()
        track = self.engine.track
        if track is not None:
            self.track_info.set_track(track.spec, self.engine.speed)
        self.step_grid.reset()
        if self._render_service.busy and self._mode == "full":
            self.busy_bar.start()
        else:
            self.busy_bar.stop()

    def _build_controls(self, values: dict[str, object]) -> QFrame:
        panel = QFrame()
        panel.setObjectName("panel")
        panel.setFixedWidth(362)
        panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        outer = QVBoxLayout(panel)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.viewport().setAutoFillBackground(False)
        scroll.viewport().setStyleSheet("background: transparent;")
        outer.addWidget(scroll)

        content = QWidget()
        content.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        lay = QVBoxLayout(content)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(5)
        scroll.setWidget(content)

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title = QLabel("CONTROL DECK")
        title.setStyleSheet("background: transparent; color: rgba(138,148,168,235);")
        title.setFont(_font(8.0, QFont.Weight.DemiBold, _BODY, 2.0))
        title_row.addWidget(title)
        title_row.addStretch(1)
        live = QLabel("ANALOG / DIGITAL")
        live.setStyleSheet("background: transparent; color: rgba(93,102,120,190);")
        live.setFont(_font(6.5, QFont.Weight.DemiBold, _MONO, 1.1))
        title_row.addWidget(live)
        lay.addLayout(title_row)

        transport = QHBoxLayout()
        transport.setContentsMargins(0, 2, 0, 2)
        transport.setSpacing(14)
        self.play_button = PlayButton()
        self.play_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.play_button.clicked.connect(self._toggle_play)
        transport.addWidget(self.play_button, 0, Qt.AlignmentFlag.AlignVCenter)

        transport_right = QVBoxLayout()
        transport_right.setContentsMargins(0, 0, 0, 0)
        transport_right.setSpacing(7)
        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 0, 0, 0)
        action_row.setSpacing(6)
        self.new_track_button = QPushButton("✦  NEW")
        self.new_track_button.setObjectName("ghost")
        self.new_track_button.setFont(_font(8.8, QFont.Weight.DemiBold, _BODY, 1.1))
        self.new_track_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_track_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.new_track_button.setMinimumHeight(40)
        self.new_track_button.clicked.connect(self._new_track)
        action_row.addWidget(self.new_track_button, 1)

        self.stop_button = QPushButton("■  STOP")
        self.stop_button.setObjectName("ghost")
        self.stop_button.setFont(_font(8.8, QFont.Weight.DemiBold, _BODY, 1.1))
        self.stop_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.stop_button.setMinimumHeight(40)
        self.stop_button.setFixedWidth(88)
        self.stop_button.setToolTip("Stop playback and free the audio stream (S)")
        self.stop_button.clicked.connect(self._stop_playback)
        action_row.addWidget(self.stop_button)
        transport_right.addLayout(action_row)

        auto_row = QHBoxLayout()
        auto_row.setContentsMargins(2, 0, 0, 0)
        auto_row.setSpacing(8)
        auto_label = QLabel("AUTO EVOLVE")
        auto_label.setStyleSheet("background: transparent; color: rgba(138,148,168,235);")
        auto_label.setFont(_font(7.5, QFont.Weight.DemiBold, _MONO, 1.1))
        auto_row.addWidget(auto_label)
        auto_row.addStretch(1)
        self.auto_toggle = ToggleSwitch()
        self.auto_toggle.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.auto_toggle.setToolTip("Automatically generate a new track")
        auto_row.addWidget(self.auto_toggle)
        transport_right.addLayout(auto_row)
        transport.addLayout(transport_right, 1)
        lay.addLayout(transport)

        self.busy_bar = BusyBar()
        lay.addWidget(self.busy_bar)

        self.tempo_slider = NeonSlider(
            "Tempo", 50, 110, float(values["tempo"]), " BPM", 0, 1, AMBER
        )
        self.swing_slider = NeonSlider(
            "Swing", 0, 60, float(values["swing"]), "%", 0, 1, PINK
        )
        self.randomness_slider = NeonSlider(
            "Randomness", 0, 100, float(values["randomness"]), "%", 0, 1, CYAN
        )
        self.speed_slider = NeonSlider(
            "Tape speed", 0.85, 1.15, float(values["speed"]), "×", 2, 0.01, VIOLET
        )
        self.volume_slider = NeonSlider(
            "Volume", 0, 100, float(values["volume"]), "%", 0, 1, LIME
        )
        for slider in (
            self.tempo_slider,
            self.swing_slider,
            self.randomness_slider,
            self.speed_slider,
            self.volume_slider,
        ):
            lay.addWidget(slider)

        style_row = QHBoxLayout()
        style_row.setContentsMargins(0, 5, 0, 1)
        style_label = QLabel("MUSIC STYLE")
        style_label.setStyleSheet("background: transparent; color: rgba(138,148,168,235);")
        style_label.setFont(_font(7.8, QFont.Weight.DemiBold, _BODY, 1.8))
        style_row.addWidget(style_label)
        style_row.addStretch(1)
        self.style_state = QLabel(str(values["style"]).upper())
        self.style_state.setStyleSheet("background: transparent; color: #ffb86b;")
        self.style_state.setFont(_font(7.5, QFont.Weight.DemiBold, _MONO, 1.2))
        style_row.addWidget(self.style_state)
        lay.addLayout(style_row)

        self.style_picker = StylePicker()
        self.style_picker.set_style(str(values["style"]))
        self._style_name = str(values["style"])
        lay.addWidget(self.style_picker)

        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet("background: rgba(255,255,255,14); border: none;")
        lay.addWidget(divider)

        evo_row = QHBoxLayout()
        evo_row.setContentsMargins(0, 3, 0, 0)
        evo = QLabel("EVOLUTION")
        evo.setStyleSheet("background: transparent; color: rgba(138,148,168,235);")
        evo.setFont(_font(7.8, QFont.Weight.DemiBold, _BODY, 1.8))
        evo_row.addWidget(evo)
        evo_row.addStretch(1)
        self.auto_state = QLabel("ON")
        self.auto_state.setStyleSheet("background: transparent; color: #ffb86b;")
        self.auto_state.setFont(_font(7.5, QFont.Weight.DemiBold, _MONO, 1.2))
        evo_row.addWidget(self.auto_state)
        lay.addLayout(evo_row)

        self.interval_slider = NeonSlider(
            "New track every", 1, 30, float(values["interval"]), " MIN", 0, 1, AMBER
        )
        lay.addWidget(self.interval_slider)

        self.auto_countdown = QLabel("")
        self.auto_countdown.setStyleSheet("background: transparent; color: rgba(138,148,168,210);")
        self.auto_countdown.setFont(_font(8.0, QFont.Weight.DemiBold, _MONO, 1.05))
        lay.addWidget(self.auto_countdown)

        self.note_label = QLabel("")
        self.note_label.setWordWrap(True)
        self.note_label.setStyleSheet("background: transparent; color: rgba(255,123,123,220);")
        self.note_label.setFont(_font(7.5, QFont.Weight.DemiBold, _BODY, 0.2))
        self.note_label.setMinimumHeight(14)
        lay.addWidget(self.note_label)
        lay.addStretch(1)

        foot_line = QFrame()
        foot_line.setFixedHeight(1)
        foot_line.setStyleSheet("background: rgba(255,255,255,10); border: none;")
        lay.addWidget(foot_line)
        foot = QLabel("44.1 kHz   ·   STEREO   ·   TAPE DECK")
        foot.setStyleSheet("background: transparent; color: rgba(93,102,120,190);")
        foot.setFont(_font(6.5, QFont.Weight.DemiBold, _MONO, 1.2))
        lay.addWidget(foot)

        # values / wiring ------------------------------------------------
        self.auto_toggle.setChecked(bool(values["auto"]))
        self._auto_enabled = bool(values["auto"])
        self.interval_slider.setEnabled(self._auto_enabled)

        self.tempo_slider.valueChanged.connect(self._on_sound_param)
        self.swing_slider.valueChanged.connect(self._on_sound_param)
        self.randomness_slider.valueChanged.connect(self._on_sound_param)
        self.speed_slider.valueChanged.connect(self._on_speed)
        self.volume_slider.valueChanged.connect(self._on_volume)
        self.interval_slider.valueChanged.connect(self._on_interval)
        self.auto_toggle.toggled.connect(self._set_auto)
        self.style_picker.styleChanged.connect(self._set_style)
        return panel

    # ------------------------------------------------------------------
    # state helpers

    def _set_status(self, text: str, color: QColor) -> None:
        self._status = text
        self._status_color = QColor(color)
        if self._full_ready:
            self.status_chip.set_state(text, color)

    def _toast(self, text: str, error: bool = True) -> None:
        self._toast_token += 1
        self._toast_text = text
        token = self._toast_token
        if self._full_ready:
            self.note_label.setText(text)
            self.note_label.setStyleSheet(
                f"background: transparent; color: {'rgba(255,123,123,225)' if error else 'rgba(138,148,168,220)'};"
            )
        QTimer.singleShot(7000, lambda: self._clear_toast(token))
        self._sync_compact()

    def _clear_toast(self, token: int) -> None:
        if token == self._toast_token:
            self._toast_text = ""
            if self._full_ready:
                self.note_label.setText("")
            self._sync_compact()

    def _collect_settings(self) -> dict[str, object]:
        return {
            "tempo": self._tempo,
            "swing": self._swing,
            "randomness": self._randomness,
            "speed": round(self._speed, 2),
            "volume": self._volume,
            "auto": bool(self._auto_enabled),
            "interval": self._interval,
            "style": self._style_name,
            "mode": self._mode,
            "animations": bool(self._animations),
            "micro_w": int(self._micro_size.width()),
            "micro_h": int(self._micro_size.height()),
        }

    def _save_settings(self) -> None:
        self._settings.save(self._collect_settings())

    def _schedule_save(self) -> None:
        self._save_timer.start()

    # ------------------------------------------------------------------
    # rendering

    def _spec_from_controls(self) -> TrackSpec:
        return make_spec(
            seed=self._seed,
            bpm=int(self._tempo),
            swing=float(self._swing) / 100.0,
            randomness=float(self._randomness) / 100.0,
            style=self._style_name,
        )

    def _request_render(self) -> None:
        spec = self._spec_from_controls()
        self._latest_seq = self._render_service.request(spec)
        self._set_status("FORGING", AMBER)
        self._sync_compact()
        if self._full_ready and self.engine.track is None:
            self.track_info.title.setText("Forging a new take…")
            self.track_info.meta.setText(
                f"{spec.key_name} {spec.scale_name.upper()}   ·   {spec.bpm} BPM"
            )
            self.track_info.chords.setText("—")
            self.track_info.seed.setText(f"SEED {spec.seed_hex}")
        self._update_timers()

    def _on_busy_changed(self, busy: bool) -> None:
        if self._full_ready:
            if busy and self._mode == "full":
                self.busy_bar.start()
            else:
                self.busy_bar.stop()
        self._sync_compact()
        self._update_timers()

    def _on_render_finished(self, seq: int, track: object) -> None:
        if seq != self._latest_seq:
            return
        if not isinstance(track, RenderedTrack):
            return
        self._loaded_seq = seq
        self.engine.set_track(track)
        if self._full_ready:
            self.track_info.set_track(track.spec, self.engine.speed)
            self.step_grid.reset()
        if self.engine.playing:
            self._set_status("LIVE", CYAN)
        elif self._status == "PAUSED":
            self._set_status("PAUSED", MUTED)
        elif self._status == "STOPPED":
            self._set_status("STOPPED", MUTED)
        else:
            self._set_status("READY", MUTED)
        self._reset_auto_clock()
        self._sync_compact()
        if self._play_when_ready:
            self._play_when_ready = False
            self._start_playback()
        if self._mute:
            self.engine.set_volume(0.0)
        if self._smoke and self._full_ready:
            self.note_label.setText(
                f"Rendered in {track.render_seconds:.2f}s  ·  "
                f"{track.duration:.1f}s loop  ·  {track.loop_frames * 2 * 4 // 1024} KB"
            )
            self.note_label.setStyleSheet(
                "background: transparent; color: rgba(138,148,168,210);"
            )
        self._update_timers()

    def _on_render_failed(self, seq: int, message: str) -> None:
        if seq != self._latest_seq:
            return
        last = message.strip().splitlines()[-1] if message.strip() else "unknown error"
        self._set_status("ERROR", RED)
        self._toast(f"Render failed: {last}")
        self._play_when_ready = False
        self._sync_compact()
        try:
            log_path = self._settings.path.parent / "LofiReactor.error.log" if self._settings.path else None
            if log_path:
                log_path.write_text(message, encoding="utf-8")
        except Exception:
            pass
        self._update_timers()

    # ------------------------------------------------------------------
    # transport

    def _set_play_button(self, checked: bool) -> None:
        if self._full_ready:
            self.play_button.setChecked(checked)
        self.mini.set_playing(checked)
        self.micro.set_playing(checked)

    def _start_playback(self) -> None:
        if self._no_audio:
            self._toast("Audio is disabled in this test session.")
            self._set_play_button(False)
            return
        try:
            self.engine.play()
        except Exception as exc:
            self._toast(str(exc))
            self._set_status("AUDIO ERROR", RED)
            self._set_play_button(False)
            return
        self._set_play_button(True)
        if self._auto_remaining <= 0:
            self._reset_auto_clock()
        self._set_status("LIVE", CYAN)
        self._sync_compact()
        self._update_auto_ui()
        self._update_timers()

    def _pause_playback(self) -> None:
        self._play_when_ready = False
        self.engine.pause()
        self._set_play_button(False)
        self._set_status("PAUSED", MUTED)
        if self._full_ready:
            self.visualizer.reset()
            self.step_grid.reset()
            self.play_button.update()
        self._sync_compact()
        self._update_auto_ui()
        self._update_timers()

    def _stop_playback(self) -> None:
        self._play_when_ready = False
        self.engine.stop()
        self._set_play_button(False)
        self._auto_remaining = max(1, int(self._interval)) * 60
        self._set_status("STOPPED", MUTED)
        if self._full_ready:
            self.visualizer.reset()
            self.step_grid.reset()
            self.play_button.update()
        self._sync_compact()
        self._update_auto_ui()
        self._update_timers()

    def _toggle_play(self) -> None:
        if self.engine.playing:
            self._pause_playback()
            return
        if self.engine.track is None:
            if self._play_when_ready:
                self._play_when_ready = False
                self._set_play_button(False)
                self._set_status("STOPPED", MUTED)
                self._sync_compact()
                return
            self._play_when_ready = True
            if not self._render_service.busy:
                self._request_render()
            self._set_play_button(True)
            self._set_status("FORGING", AMBER)
            self._sync_compact()
            return
        self._start_playback()

    def _new_track(self) -> None:
        self._seed = random.SystemRandom().randint(1, 0xFFFFFFFF)
        self._reset_auto_clock()
        self._request_render()

    def _sync_compact(self) -> None:
        track = self.engine.track
        for deck in (self.mini, self.micro):
            deck.set_playing(self.engine.playing)
            deck.set_auto(self._auto_enabled)
            deck.set_style(self._style_name)
            deck.set_volume(float(self._volume))
        if track is None:
            self.mini.title.setText("Forging the first take…" if self._render_service.busy
                                    else "Waiting for signal")
            self.mini.status.setText(self._status)
            tooltip = f"{self._status}  ·  play / pause (Space)"
            if self._toast_text:
                tooltip = f"{self._toast_text}  ·  {tooltip}"
            self.micro.play_button.setToolTip(tooltip)
            self.setWindowTitle("Lofi Reactor")
            return
        line = f"{self._status}   ·   {track.spec.style.upper()}   ·   {track.spec.bpm} BPM"
        if self._auto_enabled and self.engine.playing:
            seconds = max(0, int(self._auto_remaining))
            minutes, secs = divmod(seconds, 60)
            line += f"   ·   NEXT {minutes:02d}:{secs:02d}"
        self.mini.title.setText(track.spec.title)
        self.mini.status.setText(line)
        tooltip = f"{line}   ·   {track.spec.title}  ·  play / pause (Space)"
        if self._toast_text:
            tooltip = f"{self._toast_text}  ·  {tooltip}"
        self.micro.play_button.setToolTip(tooltip)
        if self._mode == "micro":
            self.setWindowTitle(f"Lofi Reactor — {track.spec.title}")
        else:
            self.setWindowTitle("Lofi Reactor")

    # ------------------------------------------------------------------
    # mode

    def _cycle_mode(self) -> None:
        order = {"micro": "mini", "mini": "full", "full": "micro"}
        self._apply_mode(order.get(self._mode, "micro"))

    def restore_micro_size(self, size: QSize) -> None:
        """Re-apply the compact size if the window manager snapped it."""
        if (self._mode != "micro" or self.isMaximized()
                or self.isMinimized()):
            return
        self._micro_size = QSize(size)
        self.resize(size)

    def _apply_mode(self, mode: str, initial: bool = False) -> None:
        if mode not in ("micro", "mini", "full"):
            mode = "micro"
        if not initial and mode == self._mode:
            return
        if self._mode == "full" and not initial:
            self._full_maximized = self.isMaximized()
            self._full_size = (self.normalGeometry().size()
                               if self._full_maximized else self.size())
        if self._mode == "micro" and not initial:
            self._micro_size = (self.normalGeometry().size()
                                if self.isMaximized() else self.size())
        if self.isMaximized() and mode != "full":
            self.showNormal()
        if mode == "mini":
            self._mode = "mini"
            self.stack.setCurrentWidget(self.mini)
            self.setMinimumSize(0, 0)
            self.setMaximumSize(16777215, 16777215)
            self.setFixedSize(690, 154)
        elif mode == "micro":
            self._mode = "micro"
            self.stack.setCurrentWidget(self.micro)
            self.setMinimumSize(0, 0)
            self.setMaximumSize(16777215, 16777215)
            self.setMinimumSize(400, 78)
            self.resize(self._micro_size)
        else:
            self._mode = "full"
            self._ensure_full_ui()
            self.stack.setCurrentWidget(self.stage)
            self.setMinimumSize(0, 0)
            self.setMaximumSize(16777215, 16777215)
            self.setMinimumSize(1040, 700)
            self.resize(self._full_size)
            if self._full_maximized:
                self.showMaximized()
        self._sync_compact()
        self._update_auto_ui()
        self._update_timers()
        if not initial:
            self._save_settings()

    # ------------------------------------------------------------------
    # control callbacks

    def _on_sound_param(self, value: float) -> None:
        if self._full_ready:
            self._tempo = int(round(self.tempo_slider.value()))
            self._swing = int(round(self.swing_slider.value()))
            self._randomness = int(round(self.randomness_slider.value()))
        self._schedule_save()
        self._render_timer.start()

    def _on_speed(self, value: float) -> None:
        self._speed = float(value)
        self.engine.set_speed(float(value))
        if self._full_ready:
            self.track_info.set_speed(float(value))
        self._schedule_save()

    def _on_volume(self, value: float) -> None:
        self._volume = int(round(value))
        if not self._mute:
            self.engine.set_volume(float(value) / 100.0)
        self.mini.set_volume(float(value))
        self.micro.set_volume(float(value))
        self._schedule_save()

    def _on_mini_volume(self, value: int) -> None:
        self._volume = int(value)
        if not self._mute:
            self.engine.set_volume(float(value) / 100.0)
        if self._full_ready:
            self.volume_slider.setValue(float(value), emit=False)
        self.mini.set_volume(float(value))
        self.micro.set_volume(float(value))
        self._schedule_save()

    def _set_style(self, style: str) -> None:
        if style not in STYLE_NAMES:
            return
        changed = style != self._style_name
        self._style_name = style
        if self._full_ready:
            self.style_picker.set_style(style)
            self.style_state.setText(style.upper())
        self.mini.set_style(style)
        self.micro.set_style(style)
        self._schedule_save()
        if changed:
            self._request_render()

    def _cycle_style(self) -> None:
        index = STYLE_NAMES.index(self._style_name)
        self._set_style(STYLE_NAMES[(index + 1) % len(STYLE_NAMES)])

    def _on_interval(self, value: float) -> None:
        self._interval = max(1, int(round(value)))
        self._auto_remaining = self._interval * 60
        self._update_auto_ui()
        self._schedule_save()

    def _set_auto(self, checked: bool) -> None:
        if self._auto_guard:
            return
        enabled = bool(checked)
        changed = enabled != self._auto_enabled
        self._auto_enabled = enabled
        if self._full_ready:
            self._auto_guard = True
            self.auto_toggle.setChecked(enabled)
            self._auto_guard = False
            self.interval_slider.setEnabled(enabled)
        self.mini.set_auto(enabled)
        self.micro.set_auto(enabled)
        if changed:
            self._reset_auto_clock()
            self._schedule_save()
        self._update_auto_ui()
        self._update_timers()

    def _reset_auto_clock(self) -> None:
        self._auto_remaining = max(1, int(self._interval)) * 60
        self._update_auto_ui()

    def _update_auto_ui(self) -> None:
        if not self._full_ready:
            return
        self.auto_state.setText("ON" if self._auto_enabled else "OFF")
        self.auto_state.setStyleSheet(
            "background: transparent; color: #ffb86b;" if self._auto_enabled
            else "background: transparent; color: rgba(138,148,168,180);"
        )
        if not self._auto_enabled:
            self.countdown_label.setText(
                "<span style='color:#5d6678'>AUTO EVOLVE OFF</span>"
            )
            self.auto_countdown.setText("Manual mode  ·  press N for a new take")
            return
        if not self.engine.playing:
            state = "PAUSED" if self._status == "PAUSED" else "IDLE"
            self.countdown_label.setText(
                f"<span style='color:#5d6678'>AUTO EVOLVE {state}</span>"
            )
            self.auto_countdown.setText(
                f"Next take starts with playback  ·  every "
                f"{int(self._interval)} min"
            )
            return
        seconds = max(0, int(self._auto_remaining))
        minutes, secs = divmod(seconds, 60)
        self.countdown_label.setText(
            f"<span style='color:#8a94a8'>NEXT IN</span>  "
            f"<span style='color:#ffb86b'>{minutes:02d}:{secs:02d}</span>"
        )
        self.auto_countdown.setText(
            f"Next take in {minutes:02d}:{secs:02d}  ·  every "
            f"{int(self._interval)} min"
        )

    def _auto_tick(self) -> None:
        if not self._auto_enabled or not self.engine.playing:
            return
        if self._auto_remaining > 0:
            self._auto_remaining -= 1
        if self._auto_remaining <= 0:
            if self._render_service.busy:
                self._auto_remaining = 2
            else:
                self._seed = random.SystemRandom().randint(1, 0xFFFFFFFF)
                self._request_render()
                self._auto_remaining = max(1, int(self._interval)) * 60
        self._update_auto_ui()
        self._sync_compact()

    def _update_anim_button(self) -> None:
        if not self._full_ready:
            return
        if self._animations:
            self.anim_button.setText("◉  ANIM: ON")
            self.anim_button.setToolTip(
                "Disable aurora, vinyl, spectrum and step-grid animation (A). Music keeps playing."
            )
        else:
            self.anim_button.setText("○  ANIM: OFF")
            self.anim_button.setToolTip(
                "Enable aurora, vinyl, spectrum and step-grid animation (A). Music is playing normally either way."
            )

    def _toggle_animations(self) -> None:
        self._animations = not self._animations
        self._update_anim_button()
        self._schedule_save()
        if self._full_ready and not self._animations:
            self.visualizer.reset()
            self.step_grid.reset()
            self.play_button.update()
        self._update_timers()

    def _update_timers(self) -> None:
        playing = self.engine.playing
        busy = self._render_service.busy
        visual = (self._mode == "full" and self._full_ready
                  and not self._minimized and self._animations)
        if visual and playing:
            if not self._ui_timer.isActive():
                self._ui_timer.start()
        else:
            self._ui_timer.stop()
        if self._full_ready:
            self.stage.set_active(visual and (playing or busy))
            if busy and visual:
                self.busy_bar.start()
            else:
                self.busy_bar.stop()
        if playing and self._auto_enabled:
            if not self._auto_timer.isActive():
                self._auto_timer.start()
        else:
            self._auto_timer.stop()

    # ------------------------------------------------------------------
    # animation / lifecycle

    def _ui_tick(self) -> None:
        if not self._full_ready or not self.engine.playing:
            return
        self.visualizer.tick()
        self.step_grid.tick()
        self.play_button.update()
        if self._render_service.busy:
            self._set_status("FORGING", AMBER)

    def _apply_dark_titlebar(self) -> None:
        if sys.platform != "win32":
            return
        try:
            import ctypes
            hwnd = int(self.winId())
            value = ctypes.c_int(1)
            for attribute in (20, 19):
                result = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value)
                )
                if result == 0:
                    break
        except Exception:
            pass

    def showEvent(self, event) -> None:  # noqa: ANN001
        super().showEvent(event)
        self._apply_dark_titlebar()

    def changeEvent(self, event) -> None:  # noqa: ANN001
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            minimized = self.isMinimized()
            if minimized != self._minimized:
                self._minimized = minimized
                self._update_timers()

    def resizeEvent(self, event) -> None:  # noqa: ANN001
        super().resizeEvent(event)
        if (self._mode == "micro" and not self.isMaximized()
                and not self.isMinimized() and self.isVisible()):
            self._micro_size = self.size()
            if hasattr(self, "_save_timer"):
                self._schedule_save()

    def closeEvent(self, event) -> None:  # noqa: ANN001
        try:
            self._save_settings()
        finally:
            self.engine.close()
            super().closeEvent(event)


def run_window(*, autoplay: bool = False, mute: bool = False,
               no_audio: bool = False, smoke: bool = False,
               screenshot: str | None = None,
               icon_path: str | None = None,
               mode: str | None = None) -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Lofi Reactor")
    app.setOrganizationName("Lofi Reactor")
    app.setStyle("Fusion")
    _init_fonts()
    app.setFont(_font(10.0, QFont.Weight.Normal, _BODY))
    if icon_path:
        icon = QIcon(icon_path)
        if not icon.isNull():
            app.setWindowIcon(icon)

    if screenshot and mode is None:
        mode = "full"
    window = MainWindow(
        autoplay=autoplay, mute=mute, no_audio=no_audio, smoke=smoke, mode=mode
    )
    if icon_path:
        icon = QIcon(icon_path)
        if not icon.isNull():
            window.setWindowIcon(icon)
    screen = app.primaryScreen()
    if screen is not None:
        available = screen.availableGeometry()
        size = window.size().boundedTo(
            QSize(int(available.width() * 0.94), int(available.height() * 0.94))
        )
        window.resize(size)
        if window._mode == "full":
            window._full_size = QSize(size)
        window.move(
            available.x() + (available.width() - window.width()) // 2,
            available.y() + (available.height() - window.height()) // 2,
        )
    window.show()

    # Some window managers (for example PowerToys FancyZones) snap a new
    # window to a remembered zone.  Micro is meant to stay tiny, so put the
    # saved compact size back a few times while the window is settling.
    if window._mode == "micro":
        startup_micro = QSize(window._micro_size)
        for delay in (180, 600, 1400):
            QTimer.singleShot(
                delay,
                lambda size=startup_micro: window.restore_micro_size(size),
            )

    if screenshot:
        def save_grab() -> None:
            from pathlib import Path
            path = Path(screenshot)
            path.parent.mkdir(parents=True, exist_ok=True)
            ok = window.grab().save(str(path))
            out = getattr(sys, "stdout", None)
            if out is not None:
                print(f"screenshot: {path} ({'ok' if ok else 'failed'})", flush=True)
            app.quit()

        QTimer.singleShot(6500, save_grab)
    if smoke:
        QTimer.singleShot(8000, app.quit)
    return app.exec()
