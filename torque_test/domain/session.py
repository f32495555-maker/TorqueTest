from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from statistics import mean
from typing import Iterable

from .protocol import Direction, Measurement


class PointStatus(str, Enum):
    """单个测试点或整份测试的判定状态。"""

    PENDING = "待测试"
    QUALIFIED = "合格"
    UNQUALIFIED = "不合格"


@dataclass
class PointResult:
    """一个方向下某个标称测试点的全部测量结果。

    direction为顺/逆时针，nominal为用户设置的标称值（N·m），reading_limit为应采次数，
    measurements按采集顺序保存原始Measurement对象。
    """

    direction: Direction
    nominal: float
    reading_limit: int = 3
    measurements: list[Measurement] = field(default_factory=list)

    @property
    def readings(self) -> list[float]:
        """返回用于计算的N·m读数列表。"""
        return [item.value_nm for item in self.measurements]

    @property
    def complete(self) -> bool:
        """读数数量达到规定次数时返回True。"""
        return len(self.measurements) >= self.reading_limit

    @property
    def average(self) -> float | None:
        """返回已有读数的平均值；没有读数时返回None。"""
        return mean(self.readings) if self.readings else None

    def relative_error(self, formula: str = "legacy_average") -> float | None:
        """计算示值相对误差百分数。

        参数formula为legacy_average时使用平均值作分母；其他值使用标称值作分母。
        没有读数或分母为0时返回None。
        """
        average = self.average
        if average is None:
            return None
        denominator = average if formula == "legacy_average" else self.nominal
        if denominator == 0:
            return None
        return (self.nominal - average) / denominator * 100

    @property
    def maximum_error(self) -> float | None:
        """返回三次读数中最大绝对偏差占测试点的百分比，结果始终为正数。"""
        if not self.complete or self.nominal == 0:
            return None
        maximum_tolerance = max(abs(value - self.nominal) for value in self.readings)
        return maximum_tolerance / abs(self.nominal) * 100

    @property
    def repeatability(self) -> float | None:
        """计算重复性百分数；测试未完成或平均值为0时返回None。"""
        average = self.average
        if not self.complete or average in (None, 0):
            return None
        return (max(self.readings) - min(self.readings)) / average * 100

    def status(self, accuracy: float, formula: str = "legacy_average") -> PointStatus:
        """按准确度限值判定当前测试点。

        参数accuracy是允许的百分比限值，formula指定相对误差公式。
        相对误差绝对值和重复性绝对值都不超过限值才判为合格。
        """
        if not self.complete:
            return PointStatus.PENDING
        error = self.relative_error(formula)
        repeat = self.repeatability
        if error is None or repeat is None:
            return PointStatus.UNQUALIFIED
        return PointStatus.QUALIFIED if abs(error) <= accuracy and abs(repeat) <= accuracy else PointStatus.UNQUALIFIED

    def add(self, measurement: Measurement) -> None:
        """加入一次测量；方向不一致或测试点已完成时抛出ValueError。"""
        if self.complete:
            raise ValueError("当前测试点已采集完成")
        if measurement.direction is not self.direction:
            raise ValueError("测量方向与测试点方向不一致")
        self.measurements.append(measurement)

    def remove_last(self) -> None:
        """撤销最近一次读数；没有读数时不执行任何操作。"""
        if self.measurements:
            self.measurements.pop()


@dataclass
class TestMetadata:
    """一份测试记录的基本资料。

    包含委托单位、器具标识、量程/分度值/准确度、标准器、环境、人员和日期等，
    数值字段range_max和resolution的单位均为N·m，accuracy_level单位为百分比。
    """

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
    range_text: str = ""
    resolution_text: str = ""


class TestSession:
    """当前正在进行的整份测试，负责管理测试点、分配读数和总判定。"""

    def __init__(self, points: Iterable[PointResult], *, error_formula: str = "legacy_average") -> None:
        """参数points是全部测试点；error_formula指定全局相对误差公式。"""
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
        """根据用户输入的任意标称值创建测试会话。

        nominals为N·m测试点序列；reading_limit为每点读数次数；error_formula为误差公式；
        directions决定生成哪些方向，默认同时生成顺时针和逆时针。
        """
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
        """兼容旧逻辑：按量程20%、60%、100%创建三点会话。新界面不再固定使用它。"""
        nominals = [range_max * ratio for ratio in (0.2, 0.6, 1.0)]
        return cls.from_nominals(nominals, reading_limit=reading_limit, error_formula=error_formula)

    def route(self, measurement: Measurement, preferred_index: int | None = None) -> int:
        """把一次测量分配到方向匹配且未完成的测试点。

        preferred_index是界面当前选中行；若该行不可用，则自动寻找同方向下一未完成点。
        返回实际写入的行号；没有可用测试点时抛出ValueError。
        """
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
        """汇总全部顺逆时针测试点，返回整份记录的待测试、合格或不合格状态。"""
        if not self.points:
            return PointStatus.PENDING
        statuses = [point.status(accuracy, self.error_formula) for point in self.points]
        if PointStatus.PENDING in statuses:
            return PointStatus.PENDING
        if PointStatus.UNQUALIFIED in statuses:
            return PointStatus.UNQUALIFIED
        return PointStatus.QUALIFIED
