from dataclasses import dataclass

from .zone import Zone


@dataclass
class Connection:
    zone_a: Zone
    zone_b: Zone
    max_link_capacity: int = 1

    def involves(self, zone: Zone) -> bool:
        return zone == self.zone_a or zone == self.zone_b

    def other_end(self, zone: Zone) -> Zone:
        if zone == self.zone_a:
            return self.zone_b

        if zone == self.zone_b:
            return self.zone_a

        raise ValueError("Zone is not part of this connection.")
