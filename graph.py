"""Defines the graph data structures used to represent the drone map.

This module provides the structures needed to model zones, connections,
and drones, as well as the operations required to manage and navigate
the graph.
"""

from enum import Enum
from dataclasses import dataclass, field


class ZoneRole(Enum):
    """Defines the role of a zone in the map.

    Attributes:
        REGULAR: Represents a regular zone.
        START: Represents the starting zone.
        END: Represents the ending zone.
    """

    REGULAR = "regular"
    START = "start"
    END = "end"


class ZoneType(Enum):
    """Defines the type of a zone.

    Attributes:
        NORMAL: Represents a normal zone.
        BLOCKED: Represents an inaccessible zone.
        RESTRICTED: Represents a zone with restricted access.
        PRIORITY: Represents a priority zone.
    """

    NORMAL = "normal"
    BLOCKED = "blocked"
    RESTRICTED = "restricted"
    PRIORITY = "priority"


class DroneStatus(Enum):
    """Represents the current state of a drone.

    Attributes:
        WAITING: The drone is waiting for instructions.
        MOVING: The drone is currently moving.
        RESTRICTED: The drone has reached its destination.
    """

    WAITING = "waiting"
    MOVING = "moving"
    ARRIVED = "arrived"


@dataclass(eq=False)
class Zone:
    """Represents a zone on the map with its position and properties.

    Attributes:
        name: The name identifying the zone.
        x: The horizontal coordinate of the zone.
        y: The vertical coordinate of the zone.
        zone_type: The type of zone, determining its accessibility.
        role: The role of the zone (regular, start, or end).
        color: The optional color used to represent the zone.
        max_drones: The maximum number of drones allowed in the zone.
    """

    name: str
    x: int
    y: int
    zone_type: ZoneType = ZoneType.NORMAL
    role: ZoneRole = ZoneRole.REGULAR
    color: str | None = None
    max_drones: int = 1

    def is_passable(self) -> bool:
        """Check whether the zone can be crossed.

        Returns:
            True if the zone is not blocked, False otherwise.
        """
        return self.zone_type != ZoneType.BLOCKED

    def movement_cost(self) -> int:
        """Return the movement cost required to enter the zone.

        returns:
            2 if the zone is restricted, otherwise 1.
        """
        if self.zone_type == ZoneType.RESTRICTED:
            return 2

        return 1

    def has_capacity(self, current_occupants: int) -> bool:
        """Check whether the zone can accommodate another drone.

        Args:
            current_occupants: The current number of drones in the zone.

        Returns:
            True if the zone has available capacity or is a start/end zone,
            False otherwise.
        """
        if self.role in (ZoneRole.START, ZoneRole.END):
            return True

        return current_occupants < self.max_drones


@dataclass(eq=False)
class Connection:
    """Represents a connection between two zones on the map.

    Attributes:
        zone_a: The first zone connected by this connection.
        zone_b: The second zone connected by this connection.
        max_link_capacity: The maximum number of drones allowed
            to use this connection simultaneously.
    """

    zone_a: Zone
    zone_b: Zone
    max_link_capacity: int = 1

    def involves(self, zone: Zone) -> bool:
        """Check whether a zone is part of this connection.

        Args:
            zone: The zone to check.

        Returns:
            True if the zone is one of the connection endpoints,
            False otherwise.
        """
        return zone == self.zone_a or zone == self.zone_b

    def other_end(self, zone: Zone) -> Zone:
        """Return the opposite endpoint of this connection.

        Args:
            zone: One of the two zones connected by this connection.

        Returns:
            The other zone connected to the given zone.

        Raises:
            ValueError: If the given zone is not part of this connection.
        """
        if zone == self.zone_a:
            return self.zone_b

        if zone == self.zone_b:
            return self.zone_a

        raise ValueError("Zone is not part of this connection.")


@dataclass
class Drone:
    """Represents a drone moving between zones on the map.

    Attributes:
        id: The unique identifier of the drone.
        position: The current zone occupied by the drone.
        path: The sequence of zones the drone must visit.
        status: The current operational status of the drone.
        current_connection: The connection currently used by the drone,
            or None if it is not in transit.
        turns_remaining: The number of turns remaining before reaching
            the next zone.
    """

    id: int
    position: Zone
    path: list[Zone] = field(default_factory=list)
    status: DroneStatus = DroneStatus.WAITING
    current_connection: Connection | None = None
    turns_remaining: int = 0

    def is_in_transit(self) -> bool:
        """Check whether the drone is currently moving between zones.

        Returns:
            True if the drone is using a connection, False otherwise.
        """
        return self.current_connection is not None

    def start_transit(self, connection: Connection, turns: int) -> None:
        """Start the drone's movement along a connection.

        Args:
            connection: The connection the drone will use.
            turns: The number of turns required to reach the next zone.
        """
        self.current_connection = connection
        self.turns_remaining = turns
        self.status = DroneStatus.MOVING

    def advance_transit(self) -> bool:
        """Advances the drone's transit by one turn.

        Returns:
            True if the drone has completed its transit, False otherwise.

        Raises:
            ValuesError: If the drone is not currently in transit.
        """
        if not self.is_in_transit():
            raise ValueError(f"Drone {self.id} is not in transit.")

        self.turns_remaining -= 1
        return self.turns_remaining <= 0

    def land(self, zone: Zone) -> None:
        """Completes the drone's transit and updates its position.

        Args:
            zone: The destination zone where the drone lands.
        """
        self.position = zone
        self.current_connection = None
        self.turns_remaining = 0
        self.status = (
            DroneStatus.ARRIVED
            if zone.role == ZoneRole.END
            else DroneStatus.WAITING
        )

    @property
    def arrived(self) -> bool:
        """Checks whether the drone has reached its final destination.

        Returns:
            True if the drone's status is ARRIVED, False otherwise.
        """
        return self.status == DroneStatus.ARRIVED


class Graph:
    """Represents a graph of zones connected by links.

    The graph stores zones and connections between them, allowing
    navigation through neighboring zones.

    Attributes:
        zones: A dictionary mapping zone names to their Zone objects.
        connections: The list of connections between zones.
        start: The starting sone of the graph, or None if not defined.
        end: The destination zone of the graph, or None if not defined.
        nb_drones: The total number of drones in the graph.
    """

    def __init__(self) -> None:
        """Initialize an empty graph."""
        self.zones: dict[str, Zone] = {}
        self.connections: list[Connection] = []
        self._adjacency: dict[Zone, list[Connection]] = {}
        self.start: Zone | None = None
        self.end: Zone | None = None
        self.nb_drones: int = 0

    def add_zone(self, zone: Zone) -> None:
        """Add a new zone to the graph.

        Args:
            zone: The zone to add.

        Raises:
            ValueError: If a zone with the same name already exists.
        """
        if zone.name in self.zones:
            raise ValueError(f"Duplicate zone name: {zone.name}")

        self.zones[zone.name] = zone
        self._adjacency[zone] = []

    def get_zone(self, name: str) -> Zone:
        """Retrieve a zone by its name.

        Args:
            name: The name of the zone to retrieve.

        Returns:
            The Zone object matching the given name.

        Raises:
            ValueError: If no zone with the given name exists.
        """
        try:
            return self.zones[name]
        except KeyError:
            raise ValueError(f"Unknown zone: {name}")

    def add_connection(self, connection: Connection) -> None:
        """Add a connection between two zones.

        Args:
            connection: The connection to add to the graph.

        Raises:
            ValueError: If a connection between the same two zones
                already exists.
        """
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
        self._adjacency[connection.zone_a].append(connection)
        self._adjacency[connection.zone_b].append(connection)

    def connections_of(self, zone: Zone) -> list[Connection]:
        """Return all connections attached to given zone.

        Args:
            zone: The zone whose connections must be retrieved.

        Returns:
            The list of connections touching the zone.
        """
        return self._adjacency[zone]

    def get_connection(self, zone_a: Zone, zone_b: Zone) -> Connection:
        """Return the connection linking two zones.

        Args:
            zone_a: The first zone.
            zone_b: The second zone.
        
        Returns:
            The connection between the two zones.
        
        Raises:
            ValueError: If the two zones are not directly connected.
        """
        for connection in self._adjacency[zone_a]:
            if connection.other_end(zone_a) is zone_b:
                return connection
        
        raise ValueError(f"No connection between {zone_a.name} "
                         f"and {zone_b.name}")

    def neighbors(self, zone: Zone) -> list[Zone]:
        """Return all zones directly connected to the given zone.

        Args:
            zone: The zone whose neighbors must be retrieved.

        Returns:
            A list of zones directly connected to the given zone.
        """
        return [c.other_end(zone) for c in self._adjacency[zone]]
