from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os
import sys
import tomllib


@dataclass(frozen=True)
class DatabaseConfig:
    host: str = "127.0.0.1"
    port: int = 3306
    name: str = "torque_test"
    user: str = "torque_app"
    password: str = ""
    charset: str = "utf8mb4"

    @property
    def url(self) -> str:
        from urllib.parse import quote_plus

        return (
            f"mysql+pymysql://{quote_plus(self.user)}:{quote_plus(self.password)}"
            f"@{self.host}:{self.port}/{self.name}?charset={self.charset}"
        )


@dataclass(frozen=True)
class SerialConfig:
    protocol: str = "V1"
    baudrate: int = 9600
    bytesize: int = 8
    stopbits: int = 1
    parity: str = "N"
    command_mode: bool = True


@dataclass(frozen=True)
class TestConfig:
    reading_count: int = 3
    error_formula: str = "legacy_average"
    direction_inverted: bool = False
    reject_overload: bool = True


@dataclass(frozen=True)
class PathConfig:
    template_dir: Path
    report_dir: Path


@dataclass(frozen=True)
class AppConfig:
    database: DatabaseConfig
    serial: SerialConfig
    test: TestConfig
    paths: PathConfig
    base_dir: Path
    resource_dir: Path


def load_config(path: Path | None = None) -> AppConfig:
    frozen = bool(getattr(sys, "frozen", False))
    base_dir = Path(sys.executable).resolve().parent if frozen else Path(__file__).resolve().parent.parent
    resource_dir = Path(getattr(sys, "_MEIPASS", base_dir)) if frozen else base_dir
    config_path = path or Path(os.getenv("TORQUE_CONFIG", base_dir / "config.toml"))
    raw: dict = {}
    if config_path.exists():
        with config_path.open("rb") as handle:
            raw = tomllib.load(handle)

    db = dict(raw.get("database", {}))
    env_map = {
        "host": "TORQUE_DB_HOST",
        "port": "TORQUE_DB_PORT",
        "name": "TORQUE_DB_NAME",
        "user": "TORQUE_DB_USER",
        "password": "TORQUE_DB_PASSWORD",
    }
    for key, env_name in env_map.items():
        value = os.getenv(env_name)
        if value is not None:
            db[key] = int(value) if key == "port" else value

    serial = raw.get("serial", {})
    test = raw.get("test", {})
    paths = raw.get("paths", {})
    template_dir = Path(paths.get("template_dir", "templates"))
    report_dir = Path(paths.get("report_dir", "reports"))
    if not template_dir.is_absolute():
        template_dir = resource_dir / template_dir
    if not report_dir.is_absolute():
        report_dir = base_dir / report_dir

    return AppConfig(
        database=DatabaseConfig(**db),
        serial=SerialConfig(**serial),
        test=TestConfig(**test),
        paths=PathConfig(template_dir=template_dir, report_dir=report_dir),
        base_dir=base_dir,
        resource_dir=resource_dir,
    )
