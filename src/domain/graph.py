from .connection import Connection
from .zone import Zone


class Graph:
    def __init__(self) -> None:
        self.zones: dict[str, Zone] = {}
        self.connections: list[Connection] = []
        self.start: Zone | None = None
        self.end: Zone | None = None
        self.nb_drones: int = 0


    def add_zone(self, zone: Zone) -> None:
        if zone.name in self.zones:
            raise ValueError(f"Duplicate zone name: {zone.name}")

        self.zones[zone.name] = zone


    def get_zone(self, name: str) -> Zone:
        try:
            return self.zones[name]
        except KeyError:
            raise ValueError(f"Unknown zone: {name}")


    def add_connection(self, connection: Connection) -> None:
        for existing in self.connections:
            if {existing.zone_a.name, existing.zone_b.name} == {
                connection.zone_a.name,
                connection.zone_b.name,
                }:
                    raise ValueError(
                        "Duplicate connection between "
                        f"{connection.zone_a.name} and {connection.zone_b.name}"
                    )
        self.connections.append(connection)


    def neighbors(self, zone: Zone) -> list[Zone]:
        result = []

        for connection in self.connections:
            if connection.involves(zone):
                result.append(connection.other_end(zone))
        
        return result
