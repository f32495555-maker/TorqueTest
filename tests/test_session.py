from torque_test.domain.protocol import Direction, Measurement
from torque_test.domain.session import PointResult, PointStatus, TestSession as TorqueSession


def measurement(value: float, direction: Direction) -> Measurement:
    return Measurement(
        value=value,
        value_nm=value,
        unit="N·m",
        direction=direction,
        overload=False,
        peak_mode=True,
        range_code="D",
        decimals=2,
        raw=b"test",
    )


def test_point_calculations_match_legacy_application() -> None:
    point = PointResult(Direction.CLOCKWISE, 100.0)
    for value in (99.8, 100.0, 100.2):
        point.add(measurement(value, Direction.CLOCKWISE))
    assert point.average == 100.0
    assert point.relative_error("legacy_average") == 0.0
    assert round(point.maximum_error or 0, 6) == 0.2
    assert round(point.repeatability or 0, 6) == 0.4
    assert point.status(1.0) is PointStatus.QUALIFIED


def test_maximum_error_uses_largest_absolute_tolerance_and_is_positive() -> None:
    point = PointResult(Direction.CLOCKWISE, 6.0)
    for value in (5.98, 5.97, 5.98):
        point.add(measurement(value, Direction.CLOCKWISE))
    assert round(point.maximum_error or 0, 6) == 0.5


def test_maximum_error_waits_for_all_three_readings() -> None:
    point = PointResult(Direction.CLOCKWISE, 10.0)
    point.add(measurement(10.1, Direction.CLOCKWISE))
    assert point.maximum_error is None


def test_both_directions_participate_in_overall_result() -> None:
    session = TorqueSession([
        PointResult(Direction.CLOCKWISE, 10.0),
        PointResult(Direction.COUNTERCLOCKWISE, 10.0),
    ])
    for value in (10.0, 10.0, 10.0):
        session.route(measurement(value, Direction.CLOCKWISE))
    for value in (8.0, 8.0, 8.0):
        session.route(measurement(value, Direction.COUNTERCLOCKWISE))
    assert session.points[0].status(1.0) is PointStatus.QUALIFIED
    assert session.points[1].status(1.0) is PointStatus.UNQUALIFIED
    assert session.overall_status(1.0) is PointStatus.UNQUALIFIED


def test_route_falls_forward_to_next_incomplete_point() -> None:
    session = TorqueSession.three_point(100.0)
    for _ in range(3):
        assert session.route(measurement(20.0, Direction.CLOCKWISE), 0) == 0
    assert session.route(measurement(60.0, Direction.CLOCKWISE), 0) == 1


def test_custom_nominals_are_not_tied_to_range_percentages() -> None:
    session = TorqueSession.from_nominals([12.5, 37, 88.8])
    assert [point.nominal for point in session.points] == [12.5, 37.0, 88.8, 12.5, 37.0, 88.8]


def test_custom_nominals_reject_duplicates() -> None:
    try:
        TorqueSession.from_nominals([10, 10])
    except ValueError as exc:
        assert "不能重复" in str(exc)
    else:
        raise AssertionError("duplicate nominal points must be rejected")
