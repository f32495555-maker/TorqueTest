from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import Date, DateTime, ForeignKey, Integer, Numeric, String, Text, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

from .domain.session import TestMetadata, TestSession


class Base(DeclarativeBase):
    """所有SQLAlchemy数据库表模型的公共基类。"""

    pass


class TestRecordRow(Base):
    """测试记录主表对象：一行代表一整份扭力扳手测试任务。"""

    __tablename__ = "test_records"
    __table_args__ = {"comment": "扭力扳手测试记录主表"}

    id: Mapped[str] = mapped_column(String(36), primary_key=True, comment="内部UUID主键")
    system_number: Mapped[str] = mapped_column(String(64), unique=True, index=True, comment="程序生成的唯一系统编号")
    company: Mapped[str] = mapped_column(String(200), default="", comment="委托单位")
    instrument_name: Mapped[str] = mapped_column(String(100), default="扭力扳手", comment="被测器具名称")
    model: Mapped[str] = mapped_column(String(100), default="", comment="型号")
    specifications: Mapped[str] = mapped_column(String(100), default="", comment="类型")
    factory_number: Mapped[str] = mapped_column(String(100), index=True, comment="出厂编号")
    manufacturer: Mapped[str] = mapped_column(String(200), default="", comment="制造单位")
    range_max: Mapped[Decimal] = mapped_column(Numeric(16, 6), comment="从量程文本提取的最大数值，单位N·m")
    resolution: Mapped[Decimal] = mapped_column(Numeric(16, 6), comment="分度值，单位N·m")
    accuracy_level: Mapped[Decimal] = mapped_column(Numeric(10, 4), comment="准确度限值，单位百分比")
    standard_name: Mapped[str] = mapped_column(String(200), default="", comment="标准器名称")
    standard_number: Mapped[str] = mapped_column(String(100), default="", comment="标准器编号")
    certificate_number: Mapped[str] = mapped_column(String(100), default="", comment="标准器证书编号")
    test_place: Mapped[str] = mapped_column(String(200), default="", comment="测试地点")
    temperature: Mapped[str] = mapped_column(String(50), default="", comment="环境温度，保留用户输入单位")
    humidity: Mapped[str] = mapped_column(String(50), default="", comment="相对湿度，保留用户输入单位")
    tester: Mapped[str] = mapped_column(String(50), default="", comment="测试员")
    verifier: Mapped[str] = mapped_column(String(50), default="", comment="核验人员")
    remarks: Mapped[str] = mapped_column(Text, default="", comment="备注")
    test_date: Mapped[date] = mapped_column(Date, comment="测试日期")
    result: Mapped[str] = mapped_column(String(20), comment="整份记录判定：待测试/合格/不合格")
    error_formula: Mapped[str] = mapped_column(String(30), comment="相对误差公式标识")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, comment="首次保存时间")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now, comment="最后更新时间")
    # ORM关系：读取record.points即可得到该记录的全部测试点；删除主记录时子记录一并删除。
    points: Mapped[list["TestPointRow"]] = relationship(
        back_populates="record", cascade="all, delete-orphan", order_by="TestPointRow.ordinal"
    )


class TestPointRow(Base):
    """测试点明细表对象：一行代表某方向下的一个标称测试点。"""

    __tablename__ = "test_points"
    __table_args__ = {"comment": "测试点计算结果明细表"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, comment="测试点自增主键")
    record_id: Mapped[str] = mapped_column(ForeignKey("test_records.id", ondelete="CASCADE"), index=True, comment="所属测试记录UUID")
    ordinal: Mapped[int] = mapped_column(Integer, comment="界面和报告中的显示顺序，从0开始")
    direction: Mapped[str] = mapped_column(String(30), comment="方向：clockwise或counterclockwise")
    nominal: Mapped[Decimal] = mapped_column(Numeric(16, 6), comment="用户设置的标称测试点，单位N·m")
    average: Mapped[Decimal | None] = mapped_column(Numeric(16, 6), nullable=True, comment="已有读数平均值，单位N·m")
    relative_error: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True, comment="示值相对误差，单位百分比")
    repeatability: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True, comment="重复性，单位百分比")
    result: Mapped[str] = mapped_column(String(20), comment="单点判定：待测试/合格/不合格")
    # record指向所属主记录；measurements包含该点的每一次原始测量。
    record: Mapped[TestRecordRow] = relationship(back_populates="points")
    measurements: Mapped[list["MeasurementRow"]] = relationship(
        back_populates="point", cascade="all, delete-orphan", order_by="MeasurementRow.sequence"
    )


class MeasurementRow(Base):
    """原始测量表对象：一行保存仪表输出的一次有效读数及通讯状态。"""

    __tablename__ = "measurements"
    __table_args__ = {"comment": "串口原始测量数据表"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, comment="测量数据自增主键")
    point_id: Mapped[int] = mapped_column(ForeignKey("test_points.id", ondelete="CASCADE"), index=True, comment="所属测试点主键")
    sequence: Mapped[int] = mapped_column(Integer, comment="该测试点内的第几次测量，从1开始")
    value_nm: Mapped[Decimal] = mapped_column(Numeric(16, 6), comment="统一换算后的测量值，单位N·m")
    raw_value: Mapped[Decimal] = mapped_column(Numeric(16, 6), comment="仪表报文中的原始数值")
    raw_unit: Mapped[str] = mapped_column(String(20), comment="仪表报文中的原始单位")
    raw_hex: Mapped[str] = mapped_column(String(80), comment="完整原始报文的十六进制文本")
    overload: Mapped[int] = mapped_column(Integer, default=0, comment="是否超载：0否，1是")
    peak_mode: Mapped[int] = mapped_column(Integer, default=0, comment="是否峰值模式：0跟踪，1峰值")
    range_code: Mapped[str] = mapped_column(String(10), default="", comment="仪表量程档：A/B/C/D/未知")
    captured_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, comment="读数保存时间")
    # point用于从一次测量反向访问所属测试点。
    point: Mapped[TestPointRow] = relationship(back_populates="measurements")


def create_session_factory(database_url: str) -> sessionmaker[Session]:
    """创建数据库会话工厂并自动创建不存在的表。

    参数database_url是完整SQLAlchemy连接地址；返回值用于产生独立数据库Session。
    pool_pre_ping会在借出连接前检查有效性，pool_recycle避免长期连接被MySQL断开。
    """
    engine = create_engine(database_url, pool_pre_ping=True, pool_recycle=1800)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


class TestRepository:
    """测试记录仓储对象，把业务对象转换成数据库行并执行事务。"""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        """参数session_factory是create_session_factory生成的数据库会话工厂。"""
        self.session_factory = session_factory

    def save(self, metadata: TestMetadata, test: TestSession) -> str:
        """把一份测试完整保存为主表、测试点和原始读数。

        metadata为界面基本资料，test为当前测试会话；返回新生成的系统编号。
        每次调用都新增历史记录，不按出厂编号覆盖；事务失败时全部回滚。
        """
        record_id = str(uuid4())
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        system_number = f"TL-{timestamp}-{record_id[:4].upper()}"
        record = TestRecordRow(
            id=record_id,
            system_number=system_number,
            company=metadata.company,
            instrument_name=metadata.instrument_name,
            model=metadata.model,
            specifications=metadata.specifications,
            factory_number=metadata.factory_number,
            manufacturer=metadata.manufacturer,
            range_max=Decimal(str(metadata.range_max)),
            resolution=Decimal(str(metadata.resolution)),
            accuracy_level=Decimal(str(metadata.accuracy_level)),
            standard_name=metadata.standard_name,
            standard_number=metadata.standard_number,
            certificate_number=metadata.certificate_number,
            test_place=metadata.test_place,
            temperature=metadata.temperature,
            humidity=metadata.humidity,
            tester=metadata.tester,
            verifier=metadata.verifier,
            remarks=metadata.remarks,
            test_date=metadata.test_date,
            result=test.overall_status(metadata.accuracy_level).value,
            error_formula=test.error_formula,
        )
        for ordinal, point in enumerate(test.points):
            # 只有采满三次才保存计算结果；未完成测试点只保存已有原始读数和“待测试”状态。
            complete = point.complete
            point_row = TestPointRow(
                ordinal=ordinal,
                direction=point.direction.value,
                nominal=Decimal(str(point.nominal)),
                average=_decimal_or_none(point.average if complete else None),
                relative_error=_decimal_or_none(point.relative_error(test.error_formula) if complete else None),
                repeatability=_decimal_or_none(point.repeatability if complete else None),
                result=point.status(metadata.accuracy_level, test.error_formula).value,
            )
            for sequence, item in enumerate(point.measurements, start=1):
                point_row.measurements.append(
                    MeasurementRow(
                        sequence=sequence,
                        value_nm=Decimal(str(item.value_nm)),
                        raw_value=Decimal(str(item.value)),
                        raw_unit=item.unit,
                        raw_hex=item.raw_hex,
                        overload=int(item.overload),
                        peak_mode=int(item.peak_mode),
                        range_code=item.range_code,
                    )
                )
            record.points.append(point_row)
        with self.session_factory.begin() as db:
            db.add(record)
        return system_number

    def recent(self, limit: int = 100, keyword: str = "") -> list[TestRecordRow]:
        """查询最近测试记录。

        limit限制最多返回多少条；keyword同时模糊匹配出厂编号和委托单位；
        返回值按创建时间从新到旧排列。
        """
        with self.session_factory() as db:
            statement = select(TestRecordRow).order_by(TestRecordRow.created_at.desc()).limit(limit)
            if keyword:
                statement = statement.where(
                    TestRecordRow.factory_number.contains(keyword) | TestRecordRow.company.contains(keyword)
                )
            return list(db.scalars(statement))


def _decimal_or_none(value: float | None) -> Decimal | None:
    """把浮点数安全转换成数据库Decimal；空值保持None。"""
    return Decimal(str(value)) if value is not None else None
