import pytest

from seasonal_lights.devices.pio import PioDevice
from seasonal_lights.models.color import Color


@pytest.fixture
def device():
    return PioDevice(
        name="Test PIO",
        outputs=1,
        pixels_per_output=3,
        device_path="/dev/test-leds",
        brightness=8,
        startup_delay=0,
    )


def test_initialization_sets_brightness(device, monkeypatch):
    writes = []
    closed = []

    monkeypatch.setattr(
        "seasonal_lights.devices.pio.time.sleep",
        lambda _: None,
    )
    monkeypatch.setattr(
        "seasonal_lights.devices.pio.os.open",
        lambda path, flags: 10,
    )
    monkeypatch.setattr(
        "seasonal_lights.devices.pio.os.write",
        lambda fd, payload: writes.append((fd, payload)) or len(payload),
    )
    monkeypatch.setattr(
        "seasonal_lights.devices.pio.os.close",
        lambda fd: closed.append(fd),
    )

    device.initialize()

    assert device.initialized
    assert writes == [(10, bytes([8]))]
    assert closed == [10]


def test_frame_encoding_uses_expected_channel_order(
    device,
    monkeypatch,
):
    writes = []
    descriptors = iter([10, 11])

    monkeypatch.setattr(
        "seasonal_lights.devices.pio.os.open",
        lambda path, flags: next(descriptors),
    )
    monkeypatch.setattr(
        "seasonal_lights.devices.pio.os.write",
        lambda fd, payload: writes.append((fd, payload)) or len(payload),
    )
    monkeypatch.setattr(
        "seasonal_lights.devices.pio.os.close",
        lambda fd: None,
    )

    device.initialized = True

    pixels = [
        Color(255, 0, 0),
        Color(0, 255, 0),
        Color(0, 0, 255),
    ]

    device.set_pixels(0, pixels)

    expected = bytes(
        [
            0, 255, 0, 0,
            255, 0, 0, 0,
            0, 0, 255, 0,
        ]
    )

    assert writes == [(10, expected)]
    assert len(writes[0][1]) == 12


def test_each_write_uses_a_fresh_descriptor(
    device,
    monkeypatch,
):
    opened = []
    closed = []
    descriptors = iter([10, 11])

    monkeypatch.setattr(
        "seasonal_lights.devices.pio.os.open",
        lambda path, flags: (
            opened.append(next(descriptors)) or opened[-1]
        ),
    )
    monkeypatch.setattr(
        "seasonal_lights.devices.pio.os.write",
        lambda fd, payload: len(payload),
    )
    monkeypatch.setattr(
        "seasonal_lights.devices.pio.os.close",
        lambda fd: closed.append(fd),
    )

    device.initialized = True

    device.clear(0)
    device.clear(0)

    assert opened == [10, 11]
    assert closed == [10, 11]


def test_clear_writes_an_all_off_frame(device, monkeypatch):
    writes = []

    monkeypatch.setattr(
        "seasonal_lights.devices.pio.os.open",
        lambda path, flags: 10,
    )
    monkeypatch.setattr(
        "seasonal_lights.devices.pio.os.write",
        lambda fd, payload: writes.append(payload) or len(payload),
    )
    monkeypatch.setattr(
        "seasonal_lights.devices.pio.os.close",
        lambda fd: None,
    )

    device.initialized = True
    device.clear(0)

    assert writes == [bytes(12)]


def test_shutdown_clears_and_marks_device_uninitialized(
    device,
    monkeypatch,
):
    monkeypatch.setattr(
        device,
        "clear",
        lambda output: None,
    )

    device.initialized = True
    device.shutdown()

    assert not device.initialized


def test_rejects_wrong_pixel_count(device):
    device.initialized = True

    with pytest.raises(ValueError):
        device.set_pixels(0, [Color(255, 0, 0)])


def test_rejects_invalid_output(device):
    device.initialized = True

    with pytest.raises(ValueError):
        device.clear(1)


def test_rejects_write_before_initialization(device):
    with pytest.raises(RuntimeError):
        device.set_pixels(
            0,
            [Color.black(), Color.black(), Color.black()],
        )


def test_rejects_multiple_outputs():
    with pytest.raises(ValueError):
        PioDevice(
            name="Invalid PIO",
            outputs=2,
            pixels_per_output=50,
            startup_delay=0,
        )


def test_closes_descriptor_after_write_failure(
    device,
    monkeypatch,
):
    closed = []

    monkeypatch.setattr(
        "seasonal_lights.devices.pio.os.open",
        lambda path, flags: 10,
    )
    monkeypatch.setattr(
        "seasonal_lights.devices.pio.os.write",
        lambda fd, payload: (_ for _ in ()).throw(
            OSError("Simulated write failure")
        ),
    )
    monkeypatch.setattr(
        "seasonal_lights.devices.pio.os.close",
        lambda fd: closed.append(fd),
    )

    with pytest.raises(OSError):
        device._write_payload(b"\x00")

    assert closed == [10]


def test_rejects_partial_write(device, monkeypatch):
    closed = []

    monkeypatch.setattr(
        "seasonal_lights.devices.pio.os.open",
        lambda path, flags: 10,
    )
    monkeypatch.setattr(
        "seasonal_lights.devices.pio.os.write",
        lambda fd, payload: len(payload) - 1,
    )
    monkeypatch.setattr(
        "seasonal_lights.devices.pio.os.close",
        lambda fd: closed.append(fd),
    )

    with pytest.raises(OSError, match="Incomplete PIO write"):
        device._write_payload(b"\x00\x01")

    assert closed == [10]
