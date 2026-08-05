from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from statistics import mean
from typing import Iterable

from .protocol import Direction, Measurement


class PointStatus(str, Enum):
    PENDING = "待测试"
    QUALIFIED = "合格"
    UNQUALIFIED = "不合格"


@dataclass
class PointResult:
    direction: Direction
    nominal: float
    reading_limit: int = 3
    measurements: list[Measurement] = field(default_factory=list)

    @property
    def readings(self) -> list[float]:
        return [item.value_nm for item in self.measurements]

    @property
    def complete(self) -> bool:
        return len(self.measurements) >= self.reading_limit

    @property
    def average(self) -> float | None:
        return mean(self.readings) if self.readings else None

    def relative_error(self, formula: str = "legacy_average") -> float | None:
        average = self.average
        if average is None:
            return None
        denominator = average if formula == "legacy_average" else self.nominal
        if denominator == 0:
            return None
        return (self.nominal - average) / denominator * 100

    @property
    def repeatability(self) -> float | None:
        average = self.average
        if not self.complete or average in (None, 0):
            return None
        return (max(self.readings) - min(self.readings)) / average * 100

    def status(self, accuracy: float, formula: str = "legacy_average") -> PointStatus:
        if not self.complete:
            return PointStatus.PENDING
        error = self.relative_error(formula)
        repeat = self.repeatability
        if error is None or repeat is None:
            return PointStatus.UNQUALIFIED
        return PointStatus.QUALIFIED if abs(error) <= accuracy and abs(repeat) <= accuracy else PointStatus.UNQUALIFIED

    def add(self, measurement: Measurement) -> None:
        if self.complete:
            raise ValueError("当前测试点已采集完成")
        if measurement.direction is not self.direction:
            raise ValueError("测量方向与测试点方向不一致")
        self.measurements.append(measurement)

    def remove_last(self) -> None:
        if self.measurements:
            self.measurements.pop()


@dataclass
class TestMetadata:
    company: str = ""
    instrument_name: str = "扭力扳手"
    model: str = ""
    specifications: str = ""
    factory_number: str = ""
    manufacturer: str = ""
    range_max: float = 100.0
    resolution: float = 0.01
    accuracy_level: float = 1.0
    standard_name: str = ""
    standard_number: str = ""
    certificate_number: str = ""
    test_place: str = ""
    temperature: str = ""
    humidity: str = ""
    tester: str = ""
    verifier: str = ""
    remarks: str = ""
    test_date: date = field(default_factory=date.today)


class TestSession:
    def __init__(self, points: Iterable[PointResult], *, error_formula: str = "legacy_average") -> None:
        self.points = list(points)
        self.error_formula = error_formula

    @classmethod
    def from_nominals(
        cls,
        nominals: Iterable[float],
        *,
        reading_limit: int = 3,
        error_formula: str = "legacy_average",
        directions: Iterable[Direction] = (Direction.CLOCKWISE, Direction.COUNTERCLOCKWISE),
    ) -> "TestSession":
        values = [float(value) for value in nominals]
        if not values:
            raise ValueError("至少需要设置一个测试点")
        if any(value <= 0 for value in values):
            raise ValueError("测试点必须大于0")
        if len(set(values)) != len(values):
            raise ValueError("测试点不能重复")
        points = [PointResult(direction, nominal, reading_limit) for direction in directions for nominal in values]
        return cls(points, error_formula=error_formula)

    @classmethod
    def three_point(
        cls, range_max: float, *, reading_limit: int = 3, error_formula: str = "legacy_average"
    ) -> "TestSession":
        nominals = [range_max * ratio for ratio in (0.2, 0.6, 1.0)]
        return cls.from_nominals(nominals, reading_limit=reading_limit, error_formula=error_formula)

    def route(self, measurement: Measurement, preferred_index: int | None = None) -> int:
        if preferred_index is not None and 0 <= preferred_index < len(self.points):
            preferred = self.points[preferred_index]
            if preferred.direction is measurement.direction and not preferred.complete:
                preferred.add(measurement)
                return preferred_index
        for index, point in enumerate(self.points):
            if point.direction is measurement.direction and not point.complete:
                point.add(measurement)
                return index
        raise ValueError(f"{measurement.direction.label}测试点均已采集完成")

    def overall_status(self, accuracy: float) -> PointStatus:
        if not self.points:
            return PointStatus.PENDING
        statuses = [point.status(accuracy, self.error_formula) for point in self.points]
        if PointStatus.PENDING in statuses:
            return PointStatus.PENDING
        if PointStatus.UNQUALIFIED in statuses:
            return PointStatus.UNQUALIFIED
        return PointStatus.QUALIFIED
