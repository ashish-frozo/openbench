import pytest

from openbench.adapters.siglent import observed_preview


class Instrument:
    def __init__(
        self,
        *,
        config='"VOLT +2.00000000E-01"',
        identity="Siglent,SDM3055,redacted,1.0",
        reading="-4.79221344E-04 VDC",
    ):
        self.answers = {"*IDN?": identity, "CONF?": config, "DATA:LAST?": reading}
        self.queries = []

    def query(self, command):
        self.queries.append(command)
        return self.answers[command]


def test_preview_reads_one_stored_value():
    meter = Instrument()
    assert observed_preview(meter, lambda limit: limit == 0.2) == pytest.approx(-0.000479221344)
    assert meter.queries == ["*IDN?", "CONF?", "DATA:LAST?"]


@pytest.mark.parametrize(
    "options",
    [
        {"identity": "Siglent,SDM3065X,id,v1"},
        {"config": '"VOLT:AC 20"'},
        {"reading": "9.91000000E37 VDC"},
        {"reading": "14 VAC"},
        {"reading": "NaN VDC"},
    ],
)
def test_preview_refuses_wrong_profile_or_invalid_reading(options):
    with pytest.raises(ValueError):
        observed_preview(Instrument(**options), lambda _: True)


def test_declining_prevents_read():
    meter = Instrument()
    with pytest.raises(ValueError, match="canceled"):
        observed_preview(meter, lambda _: False)
    assert meter.queries == ["*IDN?", "CONF?"]
