import os
import time

from seasonal_lights.devices.base import LightingDevice
from seasonal_lights.models.color import Color


class PioDevice(LightingDevice):
    """Raspberry Pi 5 WS2811 output using the ws2812-pio driver."""

    BYTES_PER_PIXEL = 4
    MAX_BRIGHTNESS = 255

    def __init__(
        self,
        name: str,
        outputs: int,
        pixels_per_output: int,
        device_path: str = "/dev/leds0",
        brightness: int = 8,
        startup_delay: float = 5.0,
    ) -> None:
        if outputs != 1:
            raise ValueError(
                "PioDevice currently supports exactly one output."
            )

        if pixels_per_output < 1:
            raise ValueError("Pixel count must be positive.")

        if not device_path:
            raise ValueError("A PIO device path is required.")

        if not 0 <= brightness <= self.MAX_BRIGHTNESS:
            raise ValueError(
                "Hardware brightness must be between 0 and 255."
            )

        if startup_delay < 0:
            raise ValueError("Startup delay cannot be negative.")

        self.name = name
        self.outputs = outputs
        self.pixels_per_output = pixels_per_output
        self.device_path = device_path
        self.brightness = brightness
        self.startup_delay = startup_delay

        self.initialized = False

    def initialize(self) -> None:
        """Initialize the PIO output and set hardware brightness."""

        if self.initialized:
            return

        if self.startup_delay:
            time.sleep(self.startup_delay)

        self._write_payload(bytes([self.brightness]))
        self.initialized = True

        print(
            f"[PIO] Initialized: {self.name} "
            f"({self.pixels_per_output} pixels, "
            f"brightness {self.brightness})"
        )

    def set_pixels(
        self,
        output: int,
        pixels: list[Color],
    ) -> None:
        """Write a complete RGBW-format frame to the PIO device."""

        self._validate_output(output)

        if not self.initialized:
            raise RuntimeError("PIO device has not been initialized.")

        if len(pixels) != self.pixels_per_output:
            raise ValueError(
                f"Expected {self.pixels_per_output} pixels; "
                f"received {len(pixels)}."
            )

        frame = bytearray()

        for color in pixels:
            # The tested ws2812-pio driver expects the first two
            # input channels in green/red order. The fourth byte
            # is zero for this RGB strand.
            frame.extend(
                (
                    color.green,
                    color.red,
                    color.blue,
                    0,
                )
            )

        expected_bytes = (
            self.pixels_per_output * self.BYTES_PER_PIXEL
        )

        if len(frame) != expected_bytes:
            raise RuntimeError("Generated PIO frame has an invalid size.")

        self._write_payload(bytes(frame))

    def clear(self, output: int) -> None:
        """Send an all-off frame to the output."""

        self._validate_output(output)

        if not self.initialized:
            raise RuntimeError("PIO device has not been initialized.")

        frame = bytes(
            self.pixels_per_output * self.BYTES_PER_PIXEL
        )

        self._write_payload(frame)

    def shutdown(self) -> None:
        """Turn off the LEDs and mark the device as shut down."""

        if not self.initialized:
            return

        try:
            self.clear(0)
        finally:
            self.initialized = False

        print(f"[PIO] Shutdown: {self.name}")

    def _write_payload(self, payload: bytes) -> None:
        """Write one payload using a fresh device file descriptor.

        The PIO character device requires a new file descriptor for
        each operation. Do not reuse a descriptor between frames.
        """

        descriptor = os.open(self.device_path, os.O_WRONLY)

        try:
            written = os.write(descriptor, payload)

            if written != len(payload):
                raise OSError(
                    f"Incomplete PIO write: expected {len(payload)} "
                    f"bytes, wrote {written}."
                )
        finally:
            os.close(descriptor)

    def _validate_output(self, output: int) -> None:
        if output != 0:
            raise ValueError(f"Invalid PIO output: {output}")
