from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from seasonal_lights.models.power import (
    LedProfile,
    PowerAnalysisReport,
    PowerSupply,
    PowerSupplyReport,
    ZonePowerEstimate,
)


@dataclass(frozen=True)
class _SupplyTotals:
    """Internal totals for zones assigned to one power supply."""

    maximum_watts: float = 0.0
    maximum_current_amps: float = 0.0
    estimated_watts: float = 0.0
    estimated_current_amps: float = 0.0
    zone_count: int = 0


class PowerAnalyzer:
    """Analyze estimated LED power requirements by power supply.

    Maximum-load calculations assume every pixel is at full white.
    Brightness-scaled calculations are planning estimates only. They
    do not replace manufacturer specifications or electrical testing.
    """

    VOLTAGE_MISMATCH_TOLERANCE = 0.01

    def __init__(
        self,
        led_profiles: Mapping[str, LedProfile],
        power_supplies: Mapping[str, PowerSupply],
        default_led_profile: str | None = None,
        default_power_supply: str | None = None,
    ) -> None:
        self.led_profiles = dict(led_profiles)
        self.power_supplies = dict(power_supplies)
        self.default_profile_id = default_led_profile
        self.default_supply_id = default_power_supply

    @classmethod
    def from_config(cls, config: dict[str, Any]) -> PowerAnalyzer:
        """Create an analyzer from the power.yaml configuration."""

        led_profiles: dict[str, LedProfile] = {}

        for profile_id, data in config.get("led_profiles", {}).items():
            led_profiles[profile_id] = LedProfile(
                profile_id=profile_id,
                name=data["name"],
                nominal_voltage=float(data["voltage"]),
                max_watts_per_pixel=float(data["max_watts_per_pixel"]),
            )

        power_supplies: dict[str, PowerSupply] = {}

        for supply_id, data in config.get("power_supplies", {}).items():
            power_supplies[supply_id] = PowerSupply(
                supply_id=supply_id,
                name=data["name"],
                voltage=float(data["voltage"]),
                max_current_amps=float(data["max_current_amps"]),
                max_load_percent=float(
                    data.get("max_load_percent", 80.0)
                ),
            )

        defaults = config.get("defaults", {})

        return cls(
            led_profiles=led_profiles,
            power_supplies=power_supplies,
            default_led_profile=defaults.get("led_profile"),
            default_power_supply=defaults.get("power_supply"),
        )

    def analyze(
        self,
        zones: Iterable[Any],
        effects: Mapping[str, Any],
    ) -> PowerAnalysisReport:
        """Calculate power estimates for zones and their assigned supplies."""

        zone_reports: list[ZonePowerEstimate] = []
        warnings: list[str] = []

        totals: dict[str, _SupplyTotals] = {
            supply_id: _SupplyTotals()
            for supply_id in self.power_supplies
        }

        voltage_mismatches: set[str] = set()

        # Accept either a dictionary of zones or an iterable of Zone objects.
        zone_items = (
            zones.values()
            if isinstance(zones, Mapping)
            else zones
        )

        for zone in zone_items:
            profile_id = (
                zone.led_profile_id or self.default_profile_id
            )
            supply_id = (
                zone.power_supply_id or self.default_supply_id
            )

            if not profile_id:
                warnings.append(
                    f"Zone '{zone.name}' has no LED profile assigned."
                )
                continue

            if profile_id not in self.led_profiles:
                warnings.append(
                    f"Zone '{zone.name}' references unknown LED "
                    f"profile '{profile_id}'."
                )
                continue

            if not supply_id:
                warnings.append(
                    f"Zone '{zone.name}' has no power supply assigned."
                )
                continue

            if supply_id not in self.power_supplies:
                warnings.append(
                    f"Zone '{zone.name}' references unknown power "
                    f"supply '{supply_id}'."
                )
                continue

            profile = self.led_profiles[profile_id]
            supply = self.power_supplies[supply_id]

            voltage_difference = abs(
                supply.voltage - profile.nominal_voltage
            ) / profile.nominal_voltage

            if voltage_difference > self.VOLTAGE_MISMATCH_TOLERANCE:
                voltage_mismatches.add(supply_id)
                warnings.append(
                    f"Voltage mismatch: power supply '{supply.name}' "
                    f"is rated at {supply.voltage:.2f}V, but LED "
                    f"profile '{profile.name}' specifies "
                    f"{profile.nominal_voltage:.2f}V. Verify the "
                    f"actual LED hardware voltage tolerance before "
                    f"connecting it."
                )

            effect = effects.get(zone.zone_id)
            brightness = float(
                getattr(effect, "brightness", 1.0)
            )

            # Maximum-load estimate assumes every pixel is full white.
            maximum_watts = (
                zone.pixel_count * profile.max_watts_per_pixel
            )
            maximum_current_amps = (
                maximum_watts / profile.nominal_voltage
            )

            # This is an illustrative estimate, not a guaranteed
            # measurement of the effect's actual current draw.
            estimated_watts = maximum_watts * brightness
            estimated_current_amps = (
                estimated_watts / profile.nominal_voltage
            )

            zone_reports.append(
                ZonePowerEstimate(
                    zone_id=zone.zone_id,
                    zone_name=zone.name,
                    supply_id=supply_id,
                    profile_id=profile_id,
                    pixel_count=zone.pixel_count,
                    brightness=brightness,
                    maximum_watts=maximum_watts,
                    maximum_current_amps=maximum_current_amps,
                    estimated_watts=estimated_watts,
                    estimated_current_amps=estimated_current_amps,
                )
            )

            previous = totals[supply_id]

            totals[supply_id] = _SupplyTotals(
                maximum_watts=(
                    previous.maximum_watts + maximum_watts
                ),
                maximum_current_amps=(
                    previous.maximum_current_amps
                    + maximum_current_amps
                ),
                estimated_watts=(
                    previous.estimated_watts + estimated_watts
                ),
                estimated_current_amps=(
                    previous.estimated_current_amps
                    + estimated_current_amps
                ),
                zone_count=previous.zone_count + 1,
            )

        supply_reports: list[PowerSupplyReport] = []

        for supply_id, supply in self.power_supplies.items():
            supply_totals = totals[supply_id]

            usable_current_amps = supply.usable_current_amps
            usable_watts = supply.usable_watts

            maximum_load_watts = supply_totals.maximum_watts
            maximum_load_current_amps = (
                supply_totals.maximum_current_amps
            )

            # Overload takes precedence. A voltage mismatch is also
            # blocking, even if the calculated load is within capacity.
            if maximum_load_current_amps > supply.max_current_amps:
                status = "OVERLOAD"

                warnings.append(
                    f"Power supply '{supply.name}' is overloaded. "
                    f"Calculated maximum load is "
                    f"{maximum_load_current_amps:.2f}A, exceeding "
                    f"its rated capacity of "
                    f"{supply.max_current_amps:.2f}A."
                )
            elif supply_id in voltage_mismatches:
                status = "VOLTAGE_MISMATCH"
            elif maximum_load_current_amps > usable_current_amps:
                status = "WARNING"

                warnings.append(
                    f"Power supply '{supply.name}' exceeds its "
                    f"configured planning capacity. Calculated "
                    f"maximum load is "
                    f"{maximum_load_current_amps:.2f}A, compared "
                    f"with the planning limit of "
                    f"{usable_current_amps:.2f}A."
                )
            else:
                status = "OK"

            supply_reports.append(
                PowerSupplyReport(
                    supply_id=supply_id,
                    supply_name=supply.name,
                    voltage=supply.voltage,
                    maximum_current_amps=supply.max_current_amps,
                    usable_current_amps=usable_current_amps,
                    maximum_watts=supply.maximum_watts,
                    usable_watts=usable_watts,
                    maximum_load_watts=maximum_load_watts,
                    maximum_load_current_amps=maximum_load_current_amps,
                    estimated_load_watts=supply_totals.estimated_watts,
                    estimated_load_current_amps=(
                        supply_totals.estimated_current_amps
                    ),
                    zone_count=supply_totals.zone_count,
                    status=status,
                )
            )

        return PowerAnalysisReport(
            zones=tuple(zone_reports),
            supplies=tuple(supply_reports),
            warnings=tuple(warnings),
        )

    @staticmethod
    def format_report(report: PowerAnalysisReport) -> str:
        """Return a readable summary of the power analysis."""

        lines = [
            "",
            "========================================",
            "         POWER ANALYSIS REPORT",
            "========================================",
            "",
            "ZONE ESTIMATES",
            "----------------------------------------",
        ]

        if not report.zones:
            lines.append("No zones could be analyzed.")

        for zone in report.zones:
            lines.extend(
                [
                    f"Zone: {zone.zone_name}",
                    f"  Pixels: {zone.pixel_count}",
                    f"  Brightness setting: {zone.brightness:.2f}",
                    (
                        f"  Maximum load: {zone.maximum_watts:.2f}W "
                        f"({zone.maximum_current_amps:.2f}A)"
                    ),
                    (
                        f"  Brightness-scaled estimate: "
                        f"{zone.estimated_watts:.2f}W "
                        f"({zone.estimated_current_amps:.2f}A)"
                    ),
                    "",
                ]
            )

        lines.extend(
            [
                "POWER SUPPLIES",
                "----------------------------------------",
            ]
        )

        for supply in report.supplies:
            lines.extend(
                [
                    f"Supply: {supply.supply_name}",
                    f"  Voltage: {supply.voltage:.2f}V",
                    (
                        f"  Rated capacity: "
                        f"{supply.maximum_current_amps:.2f}A "
                        f"({supply.maximum_watts:.2f}W)"
                    ),
                    (
                        f"  Planning capacity: "
                        f"{supply.usable_current_amps:.2f}A "
                        f"({supply.usable_watts:.2f}W)"
                    ),
                    (
                        f"  Maximum assigned load: "
                        f"{supply.maximum_load_current_amps:.2f}A "
                        f"({supply.maximum_load_watts:.2f}W)"
                    ),
                    (
                        f"  Brightness-scaled estimate: "
                        f"{supply.estimated_load_current_amps:.2f}A "
                        f"({supply.estimated_load_watts:.2f}W)"
                    ),
                    (
                        f"  Remaining planning capacity: "
                        f"{supply.remaining_usable_amps:.2f}A "
                        f"({supply.remaining_usable_watts:.2f}W)"
                    ),
                    f"  Assigned zones: {supply.zone_count}",
                    f"  Status: {supply.status}",
                    "",
                ]
            )

        if report.warnings:
            lines.extend(
                [
                    "WARNINGS",
                    "----------------------------------------",
                ]
            )

            for warning in report.warnings:
                lines.append(f"- {warning}")

            lines.append("")

        lines.extend(
            [
                "NOTES",
                "----------------------------------------",
                "- Maximum load assumes all pixels are full white.",
                (
                    "- Brightness-scaled figures are estimates, "
                    "not measured current draw."
                ),
                (
                    "- The planning capacity is based on the "
                    "configured max_load_percent."
                ),
                (
                    "- Verify LED voltage limits, supply ratings, "
                    "wiring, fusing, and power injection before "
                    "connecting physical hardware."
                ),
                "",
                "========================================",
            ]
        )

        return "\n".join(lines)