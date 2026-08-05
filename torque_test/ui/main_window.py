from __future__ import annotations

from datetime import date
from pathlib import Path
import random
import re

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDateEdit,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..config import AppConfig
from ..database import TestRepository, create_session_factory
from ..domain.protocol import Direction, Measurement
from ..domain.session import PointStatus, TestMetadata, TestSession
from ..services.reporting import (
    build_certificate_replacements,
    build_raw_record_replacements,
    export_record_workbook,
    replace_docx_placeholders,
    safe_report_name,
)
from ..services.serial_worker import SerialReader, available_ports


class UiBridge(QObject):
    """把串口后台线程事件安全转发到Qt主界面线程。"""

    # measurement携带Measurement对象；serial_error携带错误文本；serial_state携带连接布尔值。
    measurement = Signal(object)
    serial_error = Signal(str)
    serial_state = Signal(bool)


class MainWindow(QMainWindow):
    """扭力计测试工具主窗口，组织资料录入、串口采集、计算、保存和报告导出。"""

    # 测试结果表的固定列定义；测试点行数由用户输入动态决定。
    COLUMNS = ["方向", "测试点\n(N·m)", "第1次", "第2次", "第3次", "平均值", "相对误差\n(%)", "重复性\n(%)", "判定"]

    def __init__(self, config: AppConfig) -> None:
        """创建主窗口。

        参数config为已经解析的程序总配置；构造过程只准备界面和内存会话，
        MySQL连接会延迟到首次保存或查询时建立。
        """
        super().__init__()
        # 全局配置和当前测试会话。
        self.config = config
        self.session = TestSession.from_nominals(
            (20, 60, 100), reading_limit=config.test.reading_count, error_formula=config.test.error_formula
        )
        self.serial_reader: SerialReader | None = None  # 当前串口后台读取器，未连接时为None。
        self.repository: TestRepository | None = None  # 延迟创建的MySQL仓储对象。
        self.last_system_number = ""  # 最近一次成功保存后取得的系统编号。
        self.bridge = UiBridge()
        self.bridge.measurement.connect(self._accept_measurement)
        self.bridge.serial_error.connect(self._show_serial_error)
        self.bridge.serial_state.connect(self._set_serial_state)

        self.setWindowTitle("扭力计测试工具  V0.1")
        self.resize(1440, 900)
        self._build_ui()
        self._apply_style()
        self._refresh_ports()
        self._refresh_table()

    def _build_ui(self) -> None:
        """创建主标签页和底部状态栏。"""
        tabs = QTabWidget()
        tabs.addTab(self._build_test_tab(), "测试采集")
        tabs.addTab(self._build_history_tab(), "历史记录")
        self.setCentralWidget(tabs)
        self.statusBar().showMessage("就绪 · 推荐仪表使用命令输出方式")

    def _build_test_tab(self) -> QWidget:
        """创建“测试采集”页并返回其根控件。"""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        title_row = QHBoxLayout()
        title = QLabel("扭力扳手测试")
        title.setObjectName("pageTitle")
        subtitle = QLabel("LN2000 · RS232 · 本地数据管理")
        subtitle.setObjectName("subtitle")
        title_row.addWidget(title)
        title_row.addWidget(subtitle)
        title_row.addStretch()
        self.overall_label = QLabel("待测试")
        self.overall_label.setObjectName("statusPending")
        title_row.addWidget(self.overall_label)
        layout.addLayout(title_row)

        upper = QHBoxLayout()
        upper.addWidget(self._build_metadata_group(), 3)
        upper.addWidget(self._build_serial_group(), 2)
        layout.addLayout(upper)

        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(self.COLUMNS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(8, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.table, 1)

        actions = QHBoxLayout()
        self.rebuild_button = QPushButton("应用自定义测试点")
        self.rebuild_button.clicked.connect(self._rebuild_session)
        demo_button = QPushButton("模拟一次读数")
        demo_button.clicked.connect(self._simulate_measurement)
        undo_button = QPushButton("撤销当前点末次数据")
        undo_button.clicked.connect(self._undo_reading)
        save_button = QPushButton("保存到 MySQL")
        save_button.setObjectName("primaryButton")
        save_button.clicked.connect(self._save_record)
        certificate_button = QPushButton("生成证书 Word")
        certificate_button.clicked.connect(self._export_certificate)
        raw_record_button = QPushButton("生成原始记录 Word")
        raw_record_button.clicked.connect(self._export_raw_record)
        excel_button = QPushButton("导出测试记录 Excel")
        excel_button.clicked.connect(self._export_excel)
        for button in (self.rebuild_button, demo_button, undo_button):
            actions.addWidget(button)
        actions.addStretch()
        actions.addWidget(raw_record_button)
        actions.addWidget(certificate_button)
        actions.addWidget(excel_button)
        actions.addWidget(save_button)
        layout.addLayout(actions)
        return page

    def _build_metadata_group(self) -> QGroupBox:
        """创建被测器具、标准器、环境和自定义测试点输入区域。"""
        box = QGroupBox("被测器具与环境信息")
        grid = QGridLayout(box)
        # fields用英文键定位输入框，保存时再转换成TestMetadata中文业务含义。
        self.fields: dict[str, QLineEdit] = {}
        definitions = [
            ("company", "委托单位"), ("factory_number", "出厂编号"),
            ("model", "型号"), ("specifications", "规格"),
            ("manufacturer", "制造单位"), ("standard_name", "标准器名称"),
            ("standard_number", "标准器编号"), ("certificate_number", "证书编号"),
            ("test_place", "测试地点"), ("tester", "检定员"),
            ("temperature", "温度"), ("humidity", "湿度"),
        ]
        for index, (name, label) in enumerate(definitions):
            row = index // 3
            column = (index % 3) * 2
            widget = QLineEdit()
            widget.setPlaceholderText(label)
            self.fields[name] = widget
            grid.addWidget(QLabel(label), row, column)
            grid.addWidget(widget, row, column + 1)

        row = 4
        self.range_spin = QDoubleSpinBox()
        self.range_spin.setRange(0.001, 1_000_000)
        self.range_spin.setValue(100)
        self.range_spin.setSuffix(" N·m")
        self.range_spin.setDecimals(3)
        self.resolution_spin = QDoubleSpinBox()
        self.resolution_spin.setRange(0.000001, 1000)
        self.resolution_spin.setValue(0.01)
        self.resolution_spin.setDecimals(6)
        self.accuracy_spin = QDoubleSpinBox()
        self.accuracy_spin.setRange(0.001, 100)
        self.accuracy_spin.setValue(1.0)
        self.accuracy_spin.setSuffix(" %")
        self.accuracy_spin.setDecimals(3)
        grid.addWidget(QLabel("测量上限"), row, 0)
        grid.addWidget(self.range_spin, row, 1)
        grid.addWidget(QLabel("分度值"), row, 2)
        grid.addWidget(self.resolution_spin, row, 3)
        grid.addWidget(QLabel("准确度等级"), row, 4)
        grid.addWidget(self.accuracy_spin, row, 5)
        row += 1
        self.test_points_edit = QLineEdit("20, 60, 100")
        self.test_points_edit.setPlaceholderText("例如：10, 25, 50, 75, 100")
        grid.addWidget(QLabel("测试点(N·m)"), row, 0)
        grid.addWidget(self.test_points_edit, row, 1, 1, 4)
        hint = QLabel("逗号/空格分隔，按输入顺序生成双方向测试行")
        hint.setObjectName("subtitle")
        grid.addWidget(hint, row, 5)
        return box

    def _build_serial_group(self) -> QGroupBox:
        """创建串口选择、连接按钮和实时测量值显示区域。"""
        box = QGroupBox("串口与实时数据")
        layout = QVBoxLayout(box)
        connection = QHBoxLayout()
        self.port_combo = QComboBox()
        refresh = QPushButton("刷新")
        refresh.clicked.connect(self._refresh_ports)
        self.connect_button = QPushButton("连接")
        self.connect_button.clicked.connect(self._toggle_serial)
        connection.addWidget(QLabel("串口"))
        connection.addWidget(self.port_combo, 1)
        connection.addWidget(QLabel("9600 8N1"))
        connection.addWidget(refresh)
        connection.addWidget(self.connect_button)
        layout.addLayout(connection)

        self.live_value = QLabel("— — —")
        self.live_value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.live_value.setObjectName("liveValue")
        self.live_meta = QLabel("串口未连接 · 推荐命令方式")
        self.live_meta.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.live_meta.setObjectName("subtitle")
        layout.addWidget(self.live_value, 1)
        layout.addWidget(self.live_meta)
        return box

    def _build_history_tab(self) -> QWidget:
        """创建按出厂编号或委托单位查询MySQL历史记录的页面。"""
        page = QWidget()
        layout = QVBoxLayout(page)
        search_row = QHBoxLayout()
        self.history_keyword = QLineEdit()
        self.history_keyword.setPlaceholderText("输入出厂编号或委托单位")
        button = QPushButton("从 MySQL 查询")
        button.clicked.connect(self._load_history)
        search_row.addWidget(self.history_keyword, 1)
        search_row.addWidget(button)
        layout.addLayout(search_row)
        self.history_table = QTableWidget(0, 7)
        self.history_table.setHorizontalHeaderLabels(["系统编号", "委托单位", "出厂编号", "型号", "日期", "判定", "创建时间"])
        self.history_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.history_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.history_table)
        return page

    def _apply_style(self) -> None:
        """读取QSS样式文件并应用到整个主窗口。"""
        style_path = Path(__file__).resolve().parent.parent / "assets" / "style.qss"
        if style_path.exists():
            self.setStyleSheet(style_path.read_text(encoding="utf-8"))

    def _refresh_ports(self) -> None:
        """重新扫描系统串口，并尽量保留用户此前选中的端口。"""
        current = self.port_combo.currentText()
        ports = available_ports()
        self.port_combo.clear()
        self.port_combo.addItems(ports)
        if current in ports:
            self.port_combo.setCurrentText(current)
        if not ports:
            self.port_combo.addItem("未发现串口")

    def _toggle_serial(self) -> None:
        """根据当前状态连接或断开串口。"""
        if self.serial_reader:
            self.serial_reader.stop()
            self.serial_reader = None
            return
        port = self.port_combo.currentText()
        if not port or port == "未发现串口":
            QMessageBox.warning(self, "串口", "没有可用串口，请检查USB转RS232设备。")
            return
        self.serial_reader = SerialReader(
            port, self.config.serial.baudrate,
            invert_direction=self.config.test.direction_inverted,
            on_measurement=self.bridge.measurement.emit,
            on_error=self.bridge.serial_error.emit,
            on_state=self.bridge.serial_state.emit,
        )
        self.serial_reader.start()

    def _set_serial_state(self, connected: bool) -> None:
        """接收后台连接状态并更新按钮和提示文字；connected表示是否已连接。"""
        self.connect_button.setText("断开" if connected else "连接")
        if not connected:
            self.live_meta.setText("串口未连接 · 推荐命令方式")
            if self.serial_reader and not self.serial_reader._thread.is_alive():
                self.serial_reader = None

    def _show_serial_error(self, message: str) -> None:
        """显示串口异常；message是底层串口库返回的错误信息。"""
        QMessageBox.critical(self, "串口异常", message)
        self.statusBar().showMessage(f"串口异常：{message}")

    def _accept_measurement(self, measurement: Measurement) -> None:
        """处理一条已解析的仪表测量值。

        参数measurement包含N·m值、方向、原始单位和状态；本方法负责实时显示、
        拒绝超载数据，并把有效读数分配到当前或下一同方向测试点。
        """
        self.live_value.setText(f"{measurement.value_nm:.3f} N·m")
        mode = "峰值" if measurement.peak_mode else "跟踪"
        self.live_meta.setText(f"{measurement.direction.label} · 原始 {measurement.value:g} {measurement.unit} · {mode} · {measurement.range_code}档")
        if measurement.overload and self.config.test.reject_overload:
            QMessageBox.warning(self, "超载数据", "仪表报告超载，本次数据未计入测试结果。")
            return
        selected = self.table.currentRow()
        try:
            row = self.session.route(measurement, selected if selected >= 0 else None)
        except ValueError as exc:
            self.statusBar().showMessage(str(exc))
            return
        self.table.selectRow(row)
        self._refresh_table()

    def _simulate_measurement(self) -> None:
        """生成接近标称值的模拟读数，供没有真实仪表时演示和调试。"""
        selected = self.table.currentRow()
        candidates = [
            (index, point) for index, point in enumerate(self.session.points)
            if not point.complete and (selected < 0 or index == selected)
        ]
        if not candidates:
            candidates = [(index, point) for index, point in enumerate(self.session.points) if not point.complete]
        if not candidates:
            QMessageBox.information(self, "模拟", "全部测试点已经完成。")
            return
        index, point = candidates[0]
        value = point.nominal * (1 + random.uniform(-0.003, 0.003))
        measurement = Measurement(
            value=value, value_nm=value, unit="N·m", direction=point.direction,
            overload=False, peak_mode=True, range_code="D", decimals=3, raw=b"SIMULATE",
        )
        self.table.selectRow(index)
        self._accept_measurement(measurement)

    def _rebuild_session(self) -> None:
        """解析用户输入的测试点并重新创建双方向测试会话。"""
        if any(point.measurements for point in self.session.points):
            answer = QMessageBox.question(self, "重建测试点", "重建会清空当前测量数据，是否继续？")
            if answer != QMessageBox.StandardButton.Yes:
                return
        try:
            values = self._parse_test_points()
            if any(value > self.range_spin.value() for value in values):
                answer = QMessageBox.question(
                    self,
                    "测试点超过量程",
                    "存在大于当前测量上限的测试点，仍然应用吗？",
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return
            new_session = TestSession.from_nominals(
                values,
                reading_limit=self.config.test.reading_count,
                error_formula=self.config.test.error_formula,
            )
        except ValueError as exc:
            QMessageBox.warning(self, "测试点设置", str(exc))
            return
        self.session = new_session
        self.last_system_number = ""
        self._refresh_table()

    def _parse_test_points(self) -> list[float]:
        """把测试点文本解析成浮点数列表。

        支持中文/英文逗号、分号和空格；格式错误时抛出带中文提示的ValueError。
        """
        parts = [part for part in re.split(r"[，,;；\s]+", self.test_points_edit.text().strip()) if part]
        if not parts:
            raise ValueError("请输入至少一个测试点，例如：20, 60, 100")
        try:
            return [float(part) for part in parts]
        except ValueError as exc:
            raise ValueError("测试点只能填写数字，并用逗号或空格分隔") from exc

    def _undo_reading(self) -> None:
        """删除当前选中测试点最近一次采集值。"""
        row = self.table.currentRow()
        if row >= 0:
            self.session.points[row].remove_last()
            self._refresh_table()

    def _refresh_table(self) -> None:
        """根据内存中的TestSession重绘读数、计算结果、颜色和总判定。"""
        self.table.setRowCount(len(self.session.points))
        accuracy = self.accuracy_spin.value() if hasattr(self, "accuracy_spin") else 1.0
        for row, point in enumerate(self.session.points):
            error = point.relative_error(self.session.error_formula)
            values = [
                point.direction.label, self._format(point.nominal),
                *[self._format(value) for value in point.readings],
            ]
            values += [""] * (5 - len(values))
            status = point.status(accuracy, self.session.error_formula)
            values.extend([
                self._format(point.average), self._format(error), self._format(point.repeatability), status.value,
            ])
            for column, value in enumerate(values[: len(self.COLUMNS)]):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if column == 8:
                    color = {PointStatus.QUALIFIED: "#D9EAD3", PointStatus.UNQUALIFIED: "#F4CCCC", PointStatus.PENDING: "#FFF2CC"}[status]
                    item.setBackground(QColor(color))
                self.table.setItem(row, column, item)
        overall = self.session.overall_status(accuracy)
        self.overall_label.setText(overall.value)
        self.overall_label.setObjectName({PointStatus.QUALIFIED: "statusGood", PointStatus.UNQUALIFIED: "statusBad", PointStatus.PENDING: "statusPending"}[overall])
        self.overall_label.style().unpolish(self.overall_label)
        self.overall_label.style().polish(self.overall_label)

    def _metadata(self) -> TestMetadata:
        """读取界面输入框并组装成可保存和导出的TestMetadata对象。"""
        return TestMetadata(
            company=self.fields["company"].text().strip(),
            model=self.fields["model"].text().strip(),
            specifications=self.fields["specifications"].text().strip(),
            factory_number=self.fields["factory_number"].text().strip(),
            manufacturer=self.fields["manufacturer"].text().strip(),
            range_max=self.range_spin.value(), resolution=self.resolution_spin.value(),
            accuracy_level=self.accuracy_spin.value(),
            standard_name=self.fields["standard_name"].text().strip(),
            standard_number=self.fields["standard_number"].text().strip(),
            certificate_number=self.fields["certificate_number"].text().strip(),
            test_place=self.fields["test_place"].text().strip(),
            temperature=self.fields["temperature"].text().strip(),
            humidity=self.fields["humidity"].text().strip(),
            tester=self.fields["tester"].text().strip(),
            test_date=date.today(),
        )

    def _repository(self) -> TestRepository:
        """按需连接MySQL并返回可复用的仓储对象；首次调用时自动建表。"""
        if self.repository is None:
            self.repository = TestRepository(create_session_factory(self.config.database.url))
        return self.repository

    def _save_record(self) -> None:
        """响应“保存到MySQL”按钮。

        先校验出厂编号和测试点；未采满时询问是否保存为待测试；
        然后调用仓储事务新增完整历史记录，成功后保存系统编号，失败时显示真实错误。
        """
        metadata = self._metadata()
        if not metadata.factory_number:
            QMessageBox.warning(self, "保存", "请填写出厂编号。")
            return
        if not self.session.points:
            QMessageBox.warning(self, "保存", "尚未设置测试点。")
            return
        if any(not point.complete for point in self.session.points):
            answer = QMessageBox.question(
                self,
                "测试尚未完成",
                "部分测试点还没有采集满规定次数。是否仍按“待测试”记录保存？",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        try:
            self.last_system_number = self._repository().save(metadata, self.session)
        except Exception as exc:
            QMessageBox.critical(self, "MySQL保存失败", f"无法保存到MySQL：\n{exc}\n\n请检查 config.toml 和数据库服务。")
            return
        QMessageBox.information(self, "保存成功", f"系统编号：{self.last_system_number}")

    def _load_history(self) -> None:
        """按搜索词查询最近100条MySQL记录并填充历史表格。"""
        try:
            records = self._repository().recent(keyword=self.history_keyword.text().strip())
        except Exception as exc:
            QMessageBox.critical(self, "MySQL查询失败", str(exc))
            return
        self.history_table.setRowCount(len(records))
        for row, record in enumerate(records):
            values = [record.system_number, record.company, record.factory_number, record.model, str(record.test_date), record.result, str(record.created_at)]
            for column, value in enumerate(values):
                self.history_table.setItem(row, column, QTableWidgetItem(value))

    def _export_certificate(self) -> None:
        """选择保存路径，用证书Word模板生成新文件。"""
        template = self.config.paths.template_dir / "证书模板.docx"
        if not template.exists():
            QMessageBox.warning(self, "模板缺失", f"未找到：{template}")
            return
        metadata = self._metadata()
        system_number = self.last_system_number or "未保存"
        default = self.config.paths.report_dir / safe_report_name("证书", metadata.factory_number, ".docx")
        filename, _ = QFileDialog.getSaveFileName(self, "保存证书", str(default), "Word文档 (*.docx)")
        if not filename:
            return
        replace_docx_placeholders(template, Path(filename), build_certificate_replacements(metadata, self.session, system_number))
        QMessageBox.information(self, "导出完成", filename)

    def _export_raw_record(self) -> None:
        """选择保存路径，用原始记录Word模板生成新文件。"""
        template = self.config.paths.template_dir / "原始记录模板.docx"
        if not template.exists():
            QMessageBox.warning(self, "模板缺失", f"未找到：{template}")
            return
        metadata = self._metadata()
        system_number = self.last_system_number or "未保存"
        default = self.config.paths.report_dir / safe_report_name("原始记录", metadata.factory_number, ".docx")
        filename, _ = QFileDialog.getSaveFileName(self, "保存原始记录", str(default), "Word文档 (*.docx)")
        if not filename:
            return
        replace_docx_placeholders(template, Path(filename), build_raw_record_replacements(metadata, self.session, system_number))
        QMessageBox.information(self, "导出完成", filename)

    def _export_excel(self) -> None:
        """选择保存路径，把当前测试点明细导出为xlsx工作簿。"""
        metadata = self._metadata()
        system_number = self.last_system_number or "未保存"
        default = self.config.paths.report_dir / safe_report_name("测试记录", metadata.factory_number, ".xlsx")
        filename, _ = QFileDialog.getSaveFileName(self, "保存测试记录", str(default), "Excel工作簿 (*.xlsx)")
        if not filename:
            return
        export_record_workbook(Path(filename), metadata, self.session, system_number)
        QMessageBox.information(self, "导出完成", filename)

    @staticmethod
    def _format(value: float | None) -> str:
        """将表格数值格式化为最多3位小数；None显示为空字符串。"""
        return "" if value is None else f"{value:.3f}".rstrip("0").rstrip(".")

    def closeEvent(self, event) -> None:
        """窗口关闭事件：先停止串口后台线程，再允许Qt退出。"""
        if self.serial_reader:
            self.serial_reader.stop()
        event.accept()
