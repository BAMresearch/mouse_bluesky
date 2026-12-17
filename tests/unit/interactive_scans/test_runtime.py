from __future__ import annotations

import pytest

from mouse_bluesky.interactive.runtime import coerce_uid, resolve_detector_field


class DummyDetector:
    def __init__(self, *fields: str, hinted: tuple[str, ...] = ()) -> None:
        self.name = "eiger"
        self.hints = {"fields": list(hinted)}
        self._fields = fields

    def describe(self) -> dict[str, dict]:
        return {field: {} for field in self._fields}


def test_coerce_uid_from_singleton_tuple() -> None:
    assert coerce_uid(("abc",)) == "abc"


def test_resolve_detector_field_uses_the_hinted_field() -> None:
    det = DummyDetector("eiger_total", "eiger_net", hinted=("eiger_total",))
    assert resolve_detector_field([det], None) == "eiger_total"


def test_resolve_detector_field_accepts_a_recorded_field() -> None:
    det = DummyDetector("eiger_total", "eiger_net", hinted=("eiger_total",))
    assert resolve_detector_field([det], "eiger_net") == "eiger_net"


def test_resolve_detector_field_refuses_a_field_that_is_not_recorded() -> None:
    with pytest.raises(ValueError, match="'eiger' is not recorded"):
        resolve_detector_field([DummyDetector("eiger_total", hinted=("eiger_total",))], "eiger")


def test_resolve_detector_field_uses_the_only_field_without_a_hint() -> None:
    det = DummyDetector("eiger")
    assert resolve_detector_field([det], None) == "eiger"
    del det.hints  # optional in Bluesky
    assert resolve_detector_field([det], None) == "eiger"


@pytest.mark.parametrize("hinted", [(), ("a", "b")])
def test_resolve_detector_field_refuses_an_ambiguous_default(hinted) -> None:
    with pytest.raises(ValueError, match="must be provided"):
        resolve_detector_field([DummyDetector("a", "b", hinted=hinted)], None)
