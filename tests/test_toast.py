import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from wc_toast import Toast, ToastPosition, ToastPreset


def test_public_api_and_all_positions():
    app = QApplication.instance() or QApplication([])
    positions = [
        ToastPosition.TOP_LEFT,
        ToastPosition.TOP_MIDDLE,
        ToastPosition.TOP_RIGHT,
        ToastPosition.MIDDLE_LOWER,
        ToastPosition.BOTTOM_LEFT,
        ToastPosition.BOTTOM_MIDDLE,
        ToastPosition.BOTTOM_RIGHT,
    ]

    geometries = set()
    for position in positions:
        toast = Toast()
        toast.setPreset(ToastPreset.SUCCESS)
        toast.setTitle("测试")
        toast.setText(position.value)
        toast.setPosition(position)
        toast.adjustSize()
        toast.setFixedHeight(max(82, toast.sizeHint().height()))
        geometry = toast._target_geometry(22)
        geometries.add((geometry.x(), geometry.y()))

    assert app is not None
    assert len(geometries) == 7
