import pytest

from seasonal_lights.core.power_analyzer import PowerAnalyzer
from seasonal_lights.models.power import LedProfile, PowerSupply
from seasonal_lights.models.zone import Zone

class FakeEffect:
    def __init__(self, brightness):
        self.brightness = brightness

@pytest.fixture
def analyzer():
    return PowerAnalyzer(
        led_profiles={
            "ws2811": LedProfile(
                profile_id="ws2811",
                name="WS2811",
                nominal_voltage=5.0,
                max_watts_per_pixel=0.3,
            )
        },
        power_supplies={
            "supply": PowerSupply(
                supply_id="supply",
                name="Test Supply",
                voltage=5.0,
                max_current_amps=3.0,
                max_load_percent=80.0,
            )
        },
        default_led_profile="ws2811",
        default_power_supply="supply",
    )

def make_zone(zone_id="test", pixel_count=30):
    return Zone(
        zone_id=zone_id,
        name=zone_id.title(),
        device_id="simulator",
        output=0,
        pixel_count=pixel_count,
    )

def test_calculates_zone_maximum_load(analyzer):
    report = analyzer.analyze(
        zones={"test": make_zone()},
        effects={"test": FakeEffect(0.35)},
    )

    zone = report.zones[0]

    assert zone.maximum_watts == pytest.approx(9.0)
    assert zone.maximum_current_amps == pytest.approx(1.8)

def test_calculates_brightness_scaled_estimate(analyzer):
    report = analyzer.analyze(
        zones={"test": make_zone()},
        effects={"test": FakeEffect(0.35)},
    )

    zone = report.zones[0]

    assert zone.estimated_watts == pytest.approx(3.15)
    assert zone.estimated_current_amps == pytest.approx(0.63)

def test_combines_multiple_zones_on_same_supply(analyzer):
    zones = {
        "porch": make_zone("porch", 20),
        "window": make_zone("window", 30),
    }

    effects = {
        "porch": FakeEffect(0.25),
        "window": FakeEffect(0.35),
    }

    report = analyzer.analyze(
        zones=zones,
        effects=effects,
    )

    supply = report.supplies[0]

    assert supply.zone_count == 2
    assert supply.maximum_load_watts == pytest.approx(15.0)
    assert supply.maximum_load_current_amps == pytest.approx(3.0)

def test_detects_load_above_usable_capacity(analyzer):
    report = analyzer.analyze(
        zones={"test": make_zone(pixel_count=45)},
        effects={"test": FakeEffect(0.35)},
    )

    assert report.supplies[0].status == "WARNING"

def test_detects_absolute_supply_overload(analyzer):
    report = analyzer.analyze(
        zones={"test": make_zone(pixel_count=60)},
        effects={"test": FakeEffect(0.35)},
    )

    assert report.supplies[0].status == "OVERLOAD"
    assert report.warnings

def test_detects_unassigned_zone():
    analyzer = PowerAnalyzer(
        led_profiles={},
        power_supplies={},
    )

    report = analyzer.analyze(
        zones={"test": make_zone()},
        effects={"test": FakeEffect(0.35)},
    )

    assert not report.zones
    assert any("no LED profile" in warning for warning in report.warnings)


def test_detects_voltage_mismatch():
    analyzer = PowerAnalyzer(
        led_profiles={
            "ws2811": LedProfile(
                profile_id="ws2811",
                name="WS2811",
                nominal_voltage=5.0,
                max_watts_per_pixel=0.3,
            )
        },
        power_supplies={
            "supply": PowerSupply(
                supply_id="supply",
                name="Wrong Voltage Supply",
                voltage=12.0,
                max_current_amps=3.0,
            )
        },
        default_led_profile="ws2811",
        default_power_supply="supply",
    )

    report = analyzer.analyze(
        zones={"test": make_zone()},
        effects={"test": FakeEffect(0.35)},
    )

    assert any("Voltage mismatch" in warning for warning in report.warnings)


def test_rejects_invalid_supply_capacity():
    with pytest.raises(ValueError):
        PowerSupply(
            supply_id="bad",
            name="Invalid Supply",
            voltage=5.0,
            max_current_amps=3.0,
            max_load_percent=0,
        )


def test_loads_configuration():
    analyzer = PowerAnalyzer.from_config(
        {
            "led_profiles": {
                "ws2811": {
                    "name": "WS2811",
                    "voltage": 5.0,
                    "max_watts_per_pixel": 0.3,
                }
            },
            "power_supplies": {
                "supply": {
                    "name": "Test Supply",
                    "voltage": 5.0,
                    "max_current_amps": 3.0,
                }
            },
            "defaults": {
                "led_profile": "ws2811",
                "power_supply": "supply",
            },
        }
    )

    assert "ws2811" in analyzer.led_profiles
    assert "supply" in analyzer.power_supplies