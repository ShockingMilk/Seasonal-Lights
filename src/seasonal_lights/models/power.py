from dataclasses import dataclass

@dataclass(frozen=True)
class LedProfile:
    """Electrical characteristics of an LED type."""

    profile_id: str
    name: str
    nominal_voltage: float
    max_watts_per_pixel: float

    def __post_init__(self) -> None:
        if self.nominal_voltage <= 0:
            raise ValueError("LED voltage must be positive.")

        if self.max_watts_per_pixel <= 0:
            raise ValueError("Maximum watts per pixel must be positive.")


@dataclass(frozen=True)
class PowerSupply:
    """Represents an available DC power supply."""

    supply_id: str
    name: str
    voltage: float
    max_current_amps: float
    max_load_percent: float = 80.0

    def __post_init__(self) -> None:
        if self.voltage <= 0:
            raise ValueError("Supply voltage must be positive.")

        if self.max_current_amps <= 0:
            raise ValueError("Supply current capacity must be positive.")

        if not 0 < self.max_load_percent <= 100:
            raise ValueError("Maximum load percentage must be greater than 0 and no greater than 100.")

    @property
    def maximum_watts(self) -> float:
        return self.voltage * self.max_current_amps

    @property
    def usable_current_amps(self) -> float:
        return (self.max_current_amps * self.max_load_percent / 100)

    @property
    def usable_watts(self) -> float:
        return self.voltage * self.usable_current_amps

@dataclass(frozen=True)
class ZonePowerEstimate:
    """Calculated electrical load for one logical zone."""

    zone_id: str
    zone_name: str
    supply_id: str
    profile_id: str
    pixel_count: int
    brightness: float
    maximum_watts: float
    maximum_current_amps: float
    estimated_watts: float
    estimated_current_amps: float

@dataclass(frozen=True)
class PowerSupplyReport:
    """Combined load and capacity report for one supply."""

    supply_id: str
    supply_name: str
    voltage: float
    maximum_current_amps: float
    usable_current_amps: float
    maximum_watts: float
    usable_watts: float
    maximum_load_watts: float
    maximum_load_current_amps: float
    estimated_load_watts: float
    estimated_load_current_amps: float
    zone_count: int
    status: str

    @property
    def remaining_usable_watts(self) -> float:
        return self.usable_watts - self.maximum_load_watts

    @property
    def remaining_usable_amps(self) -> float:
        return (self.usable_current_amps - self.maximum_load_current_amps)

@dataclass(frozen=True)
class PowerAnalysisReport:
    """Complete power analysis."""

    zones: tuple[ZonePowerEstimate, ...]
    supplies: tuple[PowerSupplyReport, ...]
    warnings: tuple[str, ...]