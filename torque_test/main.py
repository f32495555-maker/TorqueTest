from __future__ import annotations

import shutil
import sys

from PySide6.QtWidgets import QApplication

from .config import load_config
from .ui.main_window import MainWindow


def main() -> int:
    """程序入口：读取配置、准备目录、创建Qt应用和主窗口，并进入事件循环。"""
    config = load_config()
    example = config.resource_dir / "config.example.toml"
    target = config.base_dir / "config.toml"
    if not target.exists() and example.exists():
        shutil.copy2(example, target)
        config = load_config(target)
    config.paths.report_dir.mkdir(parents=True, exist_ok=True)
    application = QApplication(sys.argv)
    application.setApplicationName("TorqueTest")
    application.setOrganizationName("TorqueTest")
    window = MainWindow(config)
    window.show()
    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())
