import pytest

from supermoon import ephemeris


@pytest.fixture(autouse=True)
def _reset_ephemeris():
    """each test starts from the default ephemeris choice"""
    ephemeris._active = None
    yield
    ephemeris._active = None


@pytest.fixture
def only_de421(monkeypatch):
    """pretend DE421 is the only ephemeris, to reach its limits without downloads"""
    de421 = ephemeris.EPHEMERIDES[0]
    assert de421.filename == "de421.bsp"
    monkeypatch.setattr(ephemeris, "EPHEMERIDES", (de421,))
    return de421
