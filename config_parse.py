from pathlib import Path

from graph import Graph, Connection, ZoneRole, ZoneType, Zone


class ParsingError(Exception):
    def __init__(self, line_number: int, message: str) -> None:
        self.line_number = line_number
        self.message = message
        super().__init__(f"Line {line_number}: {message}")


def extract_metadata(line: str, line_number: int) -> dict[str, str]:
    bracket_start = line.find("[")

    if bracket_start == -1:
        return {}

    stripped = line.rstrip()
    if not stripped.endswith("]"):
        raise ParsingError(
            line_number, "Metadata block is missing closing ']'")

    bracket_end = stripped.rfind("]")
    content = stripped[bracket_start + 1: bracket_end].strip()

    if not content:
        return {}

    metadata: dict[str, str] = {}

    for token in content.split():
        if "=" not in token:
            raise ParsingError(
                line_number, f"Invalid metadata token: '{token}'")

        key, _, value = token.partition("=")

        if not key or not value:
            raise ParsingError(
                line_number, f"Invalid metadata token: '{token}'")

        if key in metadata:
            raise ParsingError(
                line_number, f"Duplicate metadata key: '{key}'")

        metadata[key] = value

    return metadata


class MapParser:
    def __init__(self) -> None:
        self._graph = Graph()
        self._nb_drones_set = False

    def parse(self, filepath: str) -> Graph:
        path = Path(filepath)

        with path.open("r", encoding="utf-8") as handle:
            for line_number, raw_line in enumerate(handle, start=1):
                self._parse_line(raw_line, line_number)

        self._validate_graph()
        return self._graph

    def _parse_line(self, raw_line: str, line_number: int) -> None:
        line = raw_line.strip()

        if not line or line.startswith("#"):
            return

        if line.startswith("nb_drones:"):
            self._parse_nb_drones(line, line_number)
            return

        if not self._nb_drones_set:
            raise ParsingError(
                line_number,
                "nb_drones must be defined before any other content"
            )

        if line.startswith("start_hub:"):
            self._parse_zone_line(line, line_number, ZoneRole.START)
        elif line.startswith("end_hub:"):
            self._parse_zone_line(line, line_number, ZoneRole.END)
        elif line.startswith("hub:"):
            self._parse_zone_line(line, line_number, ZoneRole.REGULAR)
        elif line.startswith("connection:"):
            self._parse_connection_line(line, line_number)
        else:
            raise ParsingError(line_number, f"Unrecognized line: '{line}'")

    def _parse_nb_drones(self, line: str, line_number: int) -> None:
        if self._nb_drones_set:
            raise ParsingError(line_number, "nb_drones defined more than once")

        _, _, value = line.partition(":")
        value = value.strip()

        if not value.isdigit() or int(value) < 1:
            raise ParsingError(
                line_number,
                f"Invalid nb_drones value: '{value}'"
            )

        self._graph.nb_drones = int(value)
        self._nb_drones_set = True

    def _parse_zone_line(
        self,
        line: str,
        line_number: int,
        role: ZoneRole
    ) -> None:
        metadata = extract_metadata(line, line_number)

        _, _, rest = line.partition(":")
        header = rest.split("[")[0].strip()
        tokens = header.split()

        if len(tokens) != 3:
            raise ParsingError(
                line_number, f"Expected '<name> <x> <y>', got: '{header}'"
            )

        name, x_str, y_str = tokens
        self._validate_zone_name(name, line_number)

        if not self._is_integer(x_str) or not self._is_integer(y_str):
            raise ParsingError(
                line_number,
                f"Invalid coordinates: '{x_str} {y_str}'"
            )

        zone_type = self._parse_zone_type(metadata, line_number)
        color = metadata.get("color")
        max_drones = self._parse_max_drones(metadata, line_number, role)

        zone = Zone(
            name=name,
            x=int(x_str),
            y=int(y_str),
            zone_type=zone_type,
            role=role,
            color=color,
            max_drones=max_drones,
        )

        try:
            self._graph.add_zone(zone)
        except ValueError as e:
            raise ParsingError(line_number, str(e))

        if role == ZoneRole.START:
            if self._graph.start is not None:
                raise ParsingError(
                    line_number,
                    "Multiple start_hub zones defined"
                )
            self._graph.start = zone
        elif role == ZoneRole.END:
            if self._graph.end is not None:
                raise ParsingError(
                    line_number,
                    "Multiple end_hub zones defined"
                )
            self._graph.end = zone

    def _parse_connection_line(self, line: str, line_number: int) -> None:
        metadata = extract_metadata(line, line_number)

        _, _, rest = line.partition(":")
        header = rest.split("[")[0].strip()

        if "-" not in header:
            raise ParsingError(
                line_number,
                f"Invalid connection syntax: '{header}'"
            )

        name_a, _, name_b = header.partition("-")
        name_a, name_b = name_a.strip(), name_b.strip()

        if not name_a or not name_b:
            raise ParsingError(
                line_number,
                f"Invalid connection syntax: '{header}'"
            )

        zone_a = self._get_zone_or_error(name_a, line_number)
        zone_b = self._get_zone_or_error(name_b, line_number)

        capacity_str = metadata.get("max_link_capacity", "1")

        if not capacity_str.isdigit() or int(capacity_str) < 1:
            raise ParsingError(
                line_number,
                f"Invalid max_link_capacity value: '{capacity_str}'"
            )

        connection = Connection(
            zone_a=zone_a, zone_b=zone_b, max_link_capacity=int(capacity_str)
        )

        try:
            self._graph.add_connection(connection)
        except ValueError as e:
            raise ParsingError(line_number, str(e))

    def _get_zone_or_error(self, name: str, line_number: int) -> Zone:
        try:
            return self._graph.get_zone(name)
        except ValueError:
            raise ParsingError(
                line_number,
                f"Unknown zone referenced: '{name}'"
            )

    def _parse_zone_type(
        self, metadata: dict[str, str], line_number: int
    ) -> ZoneType:
        type_str = metadata.get("zone", "normal")

        try:
            return ZoneType(type_str)
        except ValueError:
            raise ParsingError(line_number, f"Invalid zone type: '{type_str}'")

    def _parse_max_drones(
        self, metadata: dict[str, str], line_number: int, role: ZoneRole
    ) -> int:
        if role in (ZoneRole.START, ZoneRole.END):
            return 1

        value = metadata.get("max_drones", "1")

        if not value.isdigit() or int(value) < 1:
            raise ParsingError(
                line_number,
                f"Invalid max_drones value: '{value}'"
            )

        return int(value)

    @staticmethod
    def _is_integer(value: str) -> bool:
        if value.startswith("-"):
            return value[1:].isdigit()
        return value.isdigit()

    @staticmethod
    def _validate_zone_name(name: str, line_number: int) -> None:
        if not name or "-" in name or " " in name:
            raise ParsingError(line_number, f"Invalid zone name: '{name}'")

    def _validate_graph(self) -> None:
        if not self._nb_drones_set:
            raise ParsingError(0, "nb_drones was never defined")

        if self._graph.start is None:
            raise ParsingError(0, "No start_hub zone defined")

        if self._graph.end is None:
            raise ParsingError(0, "No end_hub zone defined")
