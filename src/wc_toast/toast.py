"""一个不依赖 pyqttoast 的 PySide6 弱提示组件。

最简单的用法::

    Toast.success("保存成功", "配置已经写入本地")

也支持链式配置::

    toast = Toast()
    toast.setTitle("提示")
    toast.setText("这是一条自定义消息")
    toast.setPosition(ToastPosition.TOP_RIGHT)
    toast.show()
"""

from __future__ import annotations

import sys
import time
from enum import Enum
from typing import Callable, ClassVar

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    QRect,
    QTimer,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


class ToastPosition(Enum):
    """Toast 的七个预设位置。"""

    TOP_LEFT = "top_left"
    TOP_MIDDLE = "top_middle"
    TOP_CENTER = "top_middle"
    TOP_RIGHT = "top_right"
    MIDDLE_LOWER = "middle_lower"
    CENTER_LOWER = "middle_lower"
    BOTTOM_LEFT = "bottom_left"
    BOTTOM_MIDDLE = "bottom_middle"
    BOTTOM_CENTER = "bottom_middle"
    BOTTOM_RIGHT = "bottom_right"


class ToastPreset(Enum):
    DEFAULT = "default"
    SUCCESS = "success"
    INFORMATION = "information"
    INFO = "information"
    WARNING = "warning"
    ERROR = "error"


class ToastIcon(Enum):
    NONE = "none"
    SUCCESS = "success"
    INFORMATION = "information"
    INFO = "information"
    WARNING = "warning"
    ERROR = "error"


class ToastButtonAlignment(Enum):
    LEFT = "left"
    CENTER = "center"
    RIGHT = "right"


_THEMES = {
    ToastPreset.DEFAULT: ("#8B5CF6", "#A78BFA", "✦"),
    ToastPreset.SUCCESS: ("#10B981", "#34D399", "✓"),
    ToastPreset.INFORMATION: ("#3B82F6", "#60A5FA", "i"),
    ToastPreset.WARNING: ("#F59E0B", "#FBBF24", "!"),
    ToastPreset.ERROR: ("#EF4444", "#FB7185", "×"),
}


class _ToastManager:
    """保存活动提示并计算堆叠位置，避免多条消息互相遮挡。"""

    active: ClassVar[list["Toast"]] = []
    margin = 22
    spacing = 12

    @classmethod
    def add(cls, toast: "Toast") -> None:
        if toast not in cls.active:
            cls.active.append(toast)
        cls.reflow(toast.position)

    @classmethod
    def remove(cls, toast: "Toast") -> None:
        if toast in cls.active:
            position = toast.position
            cls.active.remove(toast)
            cls.reflow(position)

    @classmethod
    def reflow(cls, position: ToastPosition) -> None:
        items = [item for item in cls.active if item.position == position]
        offset = cls.margin
        for item in items:
            target = item._target_geometry(offset)
            item._move_to(target)
            offset += item.height() + cls.spacing


class Toast(QWidget):
    """圆角、堆叠、带进度条和进出场动画的弱提示。"""

    closed = Signal()
    actionTriggered = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.duration = 3000
        self.title = "提示"
        self.text = ""
        self.position = ToastPosition.TOP_RIGHT
        self.preset = ToastPreset.DEFAULT
        self.button_alignment = ToastButtonAlignment.RIGHT
        self._action_text = ""
        self._action_callback: Callable[[], None] | None = None
        self._created_at = 0.0
        self._closing = False
        self._move_animation: QPropertyAnimation | None = None
        self._opacity_animation: QPropertyAnimation | None = None

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedWidth(390)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Minimum)

        self._icon = QLabel("✦")
        self._icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon.setFixedSize(42, 42)
        self._title_label = QLabel(self.title)
        self._title_label.setFont(QFont("PingFang SC", 14, QFont.Weight.DemiBold))
        self._text_label = QLabel()
        self._text_label.setWordWrap(True)
        self._text_label.setFont(QFont("PingFang SC", 11))
        self._text_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self._close_button = QPushButton("×")
        self._close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close_button.setFixedSize(28, 28)
        self._close_button.clicked.connect(self.closeToast)

        self._action_button = QPushButton()
        self._action_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._action_button.hide()
        self._action_button.clicked.connect(self._trigger_action)

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(8)
        title_row.addWidget(self._title_label, 1)
        title_row.addWidget(self._close_button)

        content = QVBoxLayout()
        content.setContentsMargins(0, 1, 0, 3)
        content.setSpacing(5)
        content.addLayout(title_row)
        content.addWidget(self._text_label)
        content.addWidget(self._action_button, 0, Qt.AlignmentFlag.AlignRight)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 17, 16, 19)
        layout.setSpacing(14)
        layout.addWidget(self._icon, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(content, 1)

        self._life_timer = QTimer(self)
        self._life_timer.setInterval(16)
        self._life_timer.timeout.connect(self._tick)
        self._apply_theme()

    # 以下 setter 保持简单直观，也方便替换已有 toast 调用。
    def setDuration(self, duration: int) -> None:
        self.duration = max(0, int(duration))

    def setTitle(self, title: str) -> None:
        self.title = str(title)
        self._title_label.setText(self.title)

    def setText(self, text: str) -> None:
        self.text = str(text)
        self._text_label.setText(self.text)

    def setPosition(self, position: ToastPosition) -> None:
        self.position = position

    def setPreset(self, preset: ToastPreset) -> None:
        self.preset = preset
        self._apply_theme()

    def setIcon(self, icon: ToastIcon) -> None:
        if icon == ToastIcon.NONE:
            self._icon.hide()
            return
        self._icon.show()
        preset = ToastPreset(icon.value)
        self._icon.setText(_THEMES[preset][2])

    def setButtonAlignment(self, alignment: ToastButtonAlignment) -> None:
        self.button_alignment = alignment
        flags = {
            ToastButtonAlignment.LEFT: Qt.AlignmentFlag.AlignLeft,
            ToastButtonAlignment.CENTER: Qt.AlignmentFlag.AlignHCenter,
            ToastButtonAlignment.RIGHT: Qt.AlignmentFlag.AlignRight,
        }
        self.layout().itemAt(1).layout().setAlignment(self._action_button, flags[alignment])

    def setAction(self, text: str, callback: Callable[[], None] | None = None) -> None:
        self._action_text = text
        self._action_callback = callback
        self._action_button.setText(text)
        self._action_button.setVisible(bool(text))

    def _apply_theme(self) -> None:
        primary, secondary, symbol = _THEMES[self.preset]
        self._icon.setText(symbol)
        self.setStyleSheet(
            f"""
            Toast {{ background: transparent; }}
            QLabel {{ color: #25262A; background: transparent; }}
            QLabel#muted {{ color: #4B4D52; }}
            QPushButton {{ border: none; color: #70747B; background: rgba(120,125,135,18);
                           border-radius: 8px; font-size: 17px; }}
            QPushButton:hover {{ color: #202124; background: rgba(100,105,115,35); }}
            """
        )
        self._text_label.setObjectName("muted")
        self._icon.setStyleSheet(
            f"color: white; font-size: 21px; font-weight: 700;"
            f"background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {primary},stop:1 {secondary});"
            "border: 1px solid rgba(255,255,255,150); border-radius: 13px;"
        )
        self._action_button.setStyleSheet(
            f"QPushButton {{ color: {primary}; background: rgba(255,255,255,135);"
            "border: 1px solid rgba(120,125,135,60); padding: 5px 12px;"
            "font-size: 12px; font-weight: 600; border-radius: 9px; }"
            f"QPushButton:hover {{ color: white; border-color: {primary}; background: {primary}; }}"
        )

    def show(self) -> None:  # type: ignore[override]
        self.adjustSize()
        self.setFixedHeight(max(82, self.sizeHint().height()))
        _ToastManager.add(self)
        target = self._target_geometry(self._stack_offset())
        start = QRect(target)
        dx, dy = self._animation_offset(entering=True)
        start.translate(dx, dy)
        self.setGeometry(start)
        self.setWindowOpacity(0.0)
        super().show()
        self.raise_()

        self._created_at = time.monotonic()
        self._life_timer.start()
        self._animate_geometry(start, target, 440, QEasingCurve.Type.OutBack)
        self._animate_opacity(0.0, 1.0, 230)

    def closeToast(self) -> None:
        if self._closing:
            return
        self._closing = True
        self._life_timer.stop()
        start = self.geometry()
        end = QRect(start)
        dx, dy = self._animation_offset(entering=False)
        end.translate(dx, dy)
        self._animate_geometry(start, end, 230, QEasingCurve.Type.InCubic)
        animation = self._animate_opacity(self.windowOpacity(), 0.0, 220)
        animation.finished.connect(self._finish_close)

    def _finish_close(self) -> None:
        _ToastManager.remove(self)
        self.closed.emit()
        super().close()
        self.deleteLater()

    def _trigger_action(self) -> None:
        self.actionTriggered.emit()
        if self._action_callback:
            self._action_callback()
        self.closeToast()

    def _tick(self) -> None:
        self.update()
        if self.duration and (time.monotonic() - self._created_at) * 1000 >= self.duration:
            self.closeToast()

    def _screen_geometry(self) -> QRect:
        app = QApplication.instance()
        screen = self.screen() or (app.primaryScreen() if app else None)
        return screen.availableGeometry() if screen else QRect(0, 0, 1280, 800)

    def _stack_offset(self) -> int:
        offset = _ToastManager.margin
        for item in _ToastManager.active:
            if item is self:
                break
            if item.position == self.position:
                offset += item.height() + _ToastManager.spacing
        return offset

    def _target_geometry(self, offset: int) -> QRect:
        area = self._screen_geometry()
        width, height = self.width(), self.height()
        if self.position in (ToastPosition.TOP_LEFT, ToastPosition.BOTTOM_LEFT):
            x = area.left() + _ToastManager.margin
        elif self.position in (
            ToastPosition.TOP_MIDDLE,
            ToastPosition.MIDDLE_LOWER,
            ToastPosition.BOTTOM_MIDDLE,
        ):
            x = area.center().x() - width // 2
        else:
            x = area.right() - width - _ToastManager.margin + 1
        if self.position in (ToastPosition.BOTTOM_LEFT, ToastPosition.BOTTOM_MIDDLE, ToastPosition.BOTTOM_RIGHT):
            y = area.bottom() - offset - height + 1
        elif self.position == ToastPosition.MIDDLE_LOWER:
            # 屏幕高度约 62% 的位置：比正中心略靠下，又不会贴近底部。
            base_y = area.top() + int(area.height() * 0.62) - height // 2
            y = base_y + offset - _ToastManager.margin
        else:
            y = area.top() + offset
        return QRect(x, y, width, height)

    def _animation_offset(self, entering: bool) -> tuple[int, int]:
        """不同落点从对应屏幕边缘进入，退出时沿原方向离开。"""
        distance = 36 if entering else 25
        if self.position == ToastPosition.TOP_LEFT:
            return -distance, -distance // 2
        if self.position == ToastPosition.TOP_RIGHT:
            return distance, -distance // 2
        if self.position == ToastPosition.TOP_MIDDLE:
            return 0, -distance
        if self.position == ToastPosition.BOTTOM_LEFT:
            return -distance, distance // 2
        if self.position == ToastPosition.BOTTOM_RIGHT:
            return distance, distance // 2
        if self.position == ToastPosition.BOTTOM_MIDDLE:
            return 0, distance
        return 0, distance

    def _move_to(self, target: QRect) -> None:
        if self.isVisible() and self.geometry() != target:
            self._animate_geometry(self.geometry(), target, 260, QEasingCurve.Type.OutCubic)

    def _animate_geometry(self, start: QRect, end: QRect, duration: int, easing: QEasingCurve.Type) -> None:
        animation = QPropertyAnimation(self, b"geometry", self)
        animation.setDuration(duration)
        animation.setStartValue(start)
        animation.setEndValue(end)
        animation.setEasingCurve(easing)
        self._move_animation = animation
        animation.start()

    def _animate_opacity(self, start: float, end: float, duration: int) -> QPropertyAnimation:
        animation = QPropertyAnimation(self, b"windowOpacity", self)
        animation.setDuration(duration)
        animation.setStartValue(start)
        animation.setEndValue(end)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._opacity_animation = animation
        animation.start()
        return animation

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        primary, secondary, _ = _THEMES[self.preset]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # 用自绘的浅色半透明卡片模拟 macOS 通知，避免透明顶层窗口配合
        # QGraphicsDropShadowEffect 时在部分 macOS/Qt 版本中出现文字重影。
        card = self.rect().adjusted(7, 5, -7, -8)
        for spread, alpha in ((6, 10), (4, 15), (2, 22)):
            glow_rect = card.adjusted(-spread, -spread, spread, spread)
            painter.setPen(QPen(QColor(40, 44, 52, alpha), 1.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(glow_rect, 19 + spread, 19 + spread)

        background = QLinearGradient(card.topLeft(), card.bottomRight())
        background.setColorAt(0.0, QColor(255, 255, 255, 248))
        background.setColorAt(0.55, QColor(247, 247, 249, 246))
        background.setColorAt(1.0, QColor(235, 236, 240, 245))
        painter.setBrush(background)
        painter.setPen(QPen(QColor(255, 255, 255, 235), 1.35))
        painter.drawRoundedRect(card, 17, 17)

        # 顶部的一道高光让卡片更接近系统通知的玻璃质感。
        painter.setPen(QPen(QColor(255, 255, 255, 170), 1.0))
        painter.drawLine(card.left() + 20, card.top() + 1, card.right() - 20, card.top() + 1)

    @classmethod
    def _quick(cls, preset: ToastPreset, title: str, text: str = "", duration: int = 3000,
               position: ToastPosition = ToastPosition.TOP_RIGHT) -> "Toast":
        toast = cls()
        toast.setPreset(preset)
        toast.setTitle(title)
        toast.setText(text)
        toast.setDuration(duration)
        toast.setPosition(position)
        toast.show()
        return toast

    @classmethod
    def success(cls, title: str, text: str = "", duration: int = 3000,
                position: ToastPosition = ToastPosition.TOP_RIGHT) -> "Toast":
        return cls._quick(ToastPreset.SUCCESS, title, text, duration, position)

    @classmethod
    def info(cls, title: str, text: str = "", duration: int = 3000,
             position: ToastPosition = ToastPosition.TOP_RIGHT) -> "Toast":
        return cls._quick(ToastPreset.INFORMATION, title, text, duration, position)

    @classmethod
    def warning(cls, title: str, text: str = "", duration: int = 3500,
                position: ToastPosition = ToastPosition.TOP_RIGHT) -> "Toast":
        return cls._quick(ToastPreset.WARNING, title, text, duration, position)

    @classmethod
    def error(cls, title: str, text: str = "", duration: int = 4500,
              position: ToastPosition = ToastPosition.TOP_RIGHT) -> "Toast":
        return cls._quick(ToastPreset.ERROR, title, text, duration, position)


def _demo() -> None:
    app = QApplication.instance() or QApplication(sys.argv)
    window = QWidget()
    window.setWindowTitle("My Toast - PySide6 演示")
    window.resize(520, 300)
    window.setStyleSheet("QWidget { background: #0B1020; } QPushButton { padding: 10px 18px; }")
    layout = QVBoxLayout(window)
    layout.setContentsMargins(70, 50, 70, 50)
    for label, callback in (
        ("成功提示", lambda: Toast.success("保存成功", "数据已经安全保存到本地。")),
        ("信息提示", lambda: Toast.info("后台任务", "文件正在处理中，你可以继续操作。")),
        ("警告提示", lambda: Toast.warning("请注意", "当前配置可能影响下次启动。")),
        ("错误提示", lambda: Toast.error("连接失败", "无法连接服务器，请检查网络后重试。")),
    ):
        button = QPushButton(label)
        button.clicked.connect(callback)
        layout.addWidget(button)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    _demo()
