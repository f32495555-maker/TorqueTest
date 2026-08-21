import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QGroupBox, QLabel, QPushButton

from torque_test.config import load_config
from torque_test.ui.main_window import MainWindow


def test_range_text_uses_the_largest_number_as_upper_limit() -> None:
    assert MainWindow._numeric_from_text("1-100Nm") == 100
    assert MainWindow._numeric_from_text("1～100 N·m") == 100
    assert MainWindow._numeric_from_text("1—100N·m") == 100


def test_resolution_text_uses_the_first_number() -> None:
    assert MainWindow._numeric_from_text("0.01 N·m", prefer_max=False) == 0.01


def test_maximum_error_column_follows_relative_error_column() -> None:
    relative_index = MainWindow.COLUMNS.index("相对误差\n(%)")
    assert MainWindow.COLUMNS[relative_index + 1] == "最大误差\n(%)"


def test_user_interface_hides_implementation_terms_and_uses_business_labels() -> None:
    app = QApplication.instance() or QApplication([])
    window = MainWindow(load_config())
    visible_texts = [label.text() for label in window.findChildren(QLabel)]
    visible_texts += [button.text() for button in window.findChildren(QPushButton)]
    visible_texts += [group.title() for group in window.findChildren(QGroupBox)]
    combined = "\n".join(visible_texts)

    for expected in ("仪器精度", "校准仪器名称", "校准仪器编号", "保存", "查询"):
        assert expected in visible_texts
    for hidden in ("被测器具与环境信息", "LN2000", "RS232", "本地数据管理", "9600", "8N1", "MySQL"):
        assert hidden not in combined

    window.close()
    app.processEvents()
