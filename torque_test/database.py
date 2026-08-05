from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import Date, DateTime, ForeignKey, Integer, Numeric, String, Text, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

from .domain.session import TestMetadata, TestSession


class Base(DeclarativeBase):
    pass


class TestRecordRow(Base):
    __tablename__ = "test_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    system_number: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    company: Mapped[str] = mapped_column(String(200), default="")
    instrument_name: Mapped[str] = mapped_column(String(100), default="扭力扳手")
    model: Mapped[str] = mapped_column(String(100), default="")
    specifications: Mapped[str] = mapped_column(String(100), default="")
    factory_number: Mapped[str] = mapped_column(String(100), index=True)
    manufacturer: Mapped[str] = mapped_column(String(200), default="")
    range_max: Mapped[Decimal] = mapped_column(Numeric(16, 6))
    resolution: Mapped[Decimal] = mapped_column(Numeric(16, 6))
    accuracy_level: Mapped[Decimal] = mapped_column(Numeric(10, 4))
    standard_name: Mapped[str] = mapped_column(String(200), default="")
    standard_number: Mapped[str] = mapped_column(String(100), default="")
    certificate_number: Mapped[str] = mapped_column(String(100), default="")
    test_place: Mapped[str] = mapped_column(String(200), default="")
    temperature: Mapped[str] = mapped_column(String(50), default="")
    humidity: Mapped[str] = mapped_column(String(50), default="")
    tester: Mapped[str] = mapped_column(String(50), default="")
    verifier: Mapped[str] = mapped_column(String(50), default="")
    remarks: Mapped[str] = mapped_column(Text, default="")
    test_date: Mapped[date] = mapped_column(Date)
    result: Mapped[str] = mapped_column(String(20))
    error_formula: Mapped[str] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)
    points: Mapped[list["TestPointRow"]] = relationship(
        back_populates="record", cascade="all, delete-orphan", order_by="TestPointRow.ordinal"
    )


class TestPointRow(Base):
    __tablename__ = "test_points"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    record_id: Mapped[str] = mapped_column(ForeignKey("test_records.id", ondelete="CASCADE"), index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    direction: Mapped[str] = mapped_column(String(30))
    nominal: Mapped[Decimal] = mapped_column(Numeric(16, 6))
    average: Mapped[Decimal | None] = mapped_column(Numeric(16, 6), nullable=True)
    relative_error: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)
    repeatability: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)
    result: Mapped[str] = mapped_column(String(20))
    record: Mapped[TestRecordRow] = relationship(back_populates="points")
    measurements: Mapped[list["MeasurementRow"]] = relationship(
        back_populates="point", cascade="all, delete-orphan", order_by="MeasurementRow.sequence"
    )


class MeasurementRow(Base):
    __tablename__ = "measurements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    point_id: Mapped[int] = mapped_column(ForeignKey("test_points.id", ondelete="CASCADE"), index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    value_nm: Mapped[Decimal] = mapped_column(Numeric(16, 6))
    raw_value: Mapped[Decimal] = mapped_column(Numeric(16, 6))
    raw_unit: Mapped[str] = mapped_column(String(20))
    raw_hex: Mapped[str] = mapped_column(String(80))
    overload: Mapped[int] = mapped_column(Integer, default=0)
    peak_mode: Mapped[int] = mapped_column(Integer, default=0)
    range_code: Mapped[str] = mapped_column(String(10), default="")
    captured_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    point: Mapped[TestPointRow] = relationship(back_populates="measurements")


def create_session_factory(database_url: str) -> sessionmaker[Session]:
    engine = create_engine(database_url, pool_pre_ping=True, pool_recycle=1800)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


class TestRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self.session_factory = session_factory

    def save(self, metadata: TestMetadata, test: TestSession) -> str:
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
            point_row = TestPointRow(
                ordinal=ordinal,
                direction=point.direction.value,
                nominal=Decimal(str(point.nominal)),
                average=_decimal_or_none(point.average),
                relative_error=_decimal_or_none(point.relative_error(test.error_formula)),
                repeatability=_decimal_or_none(point.repeatability),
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
        with self.session_factory() as db:
            statement = select(TestRecordRow).order_by(TestRecordRow.created_at.desc()).limit(limit)
            if keyword:
                statement = statement.where(
                    TestRecordRow.factory_number.contains(keyword) | TestRecordRow.company.contains(keyword)
                )
            return list(db.scalars(statement))


def _decimal_or_none(value: float | None) -> Decimal | None:
    return Decimal(str(value)) if value is not None else None

