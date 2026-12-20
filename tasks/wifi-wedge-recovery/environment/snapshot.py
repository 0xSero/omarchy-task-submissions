from dataclasses import dataclass


@dataclass(frozen=True)
class Device:
    phy: str
    info: str | None
    link: str | None
    blocked: bool = False
