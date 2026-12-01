"""Parses and validates the drone map configuration file.

This module handles the parsing of configuration data, including drone
count, zone definitions, connections, and their metadata. It validates
the input and builds the corresponding graph while reporting parsing
errors with their line numbers.
"""

from pathlib import Path

from graph import Graph, Connection, ZoneRole, ZoneType, Zone


class ParsingError(Exception):
    """Represent an error encountered while parsing the configuration file.

    Attributes:
        line_number: The line number where the parsing error occurred,
            or None if the error is not associated with a specific line.
        message: A description of the parsing error.
    """

    def __init__(self, line_number: int | None, message: str) -> None:
        """Initialize a parsing error with its location and description.

        Args:
            line_number: The line number where the error occurred.
            message: A description of the error.
        """
        self.line_number = line_number
        self.message = message
        prefix = "" if line_number is None else f"Line {line_number}: "
        super().__init__(prefix + message)


class MapParser:
    """Parse a configuration file to build a drone map graph.

    The parser reads the configuration file, extracts zone and connection
    information, and constructs the corresponding graph.

    Attributes:
        ZONE_KEYS: The allowed attributes for zone definitions.
        CONNECTION_KEYS: The allowed attributes for connection definitions.
        MAX_DRONES: Safety limit on nb_drones.
    """

    ZONE_KEYS = frozenset({"zone", "color", "max_drones"})
    CONNECTION_KEYS = frozenset({"max_link_capacity"})
    MAX_DRONES = 1_000

    def __init__(self) -> None:
        """Initialize the map parser with an empty state."""
        self._reset()

    def _reset(self) -> None:
        """Reset the parser state before reading a new file."""
        self._graph = Graph()
        self._nb_drones_set = False
        self._coordinates: dict[tuple[int, int], str] = {}

    def parse(self, filepath: str) -> Graph:
        """Parse a configuration file and build the corresponding graph.

        Args:
            filepath: The path to the configuration file.

        Returns:
            The graph constructed from the configuration file.

        Raises:
            ParsingError: If the content of the file is invalid.
            OSError: If the file cannot be read.
        """
        self._reset()
        path = Path(filepath)

        try:
            with path.open("r", encoding="utf-8-sig") as handle:
                for line_number, raw_line in enumerate(handle, start=1):
                    self._parse_line(raw_line, line_number)
        except UnicodeDecodeError as e:
            raise ParsingError(None, "File is not valid UTF-8 text") from e

        self._validate_graph()
        return self._graph

    def _parse_line(self, raw_line: str, line_number: int) -> None:
        """Parse a single line of the map file.

        Args:
            raw_line: The line to parse.
            line_number: The line number.

        Raises:
            ParsingError: If line is invalid.
        """
        line = raw_line.split("#", 1)[0].strip()

        if not line:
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
        """Parse and validate the number of drones.

        Args:
            line: The configuration line.
            line_number: The line number.

        Raises:
            ParsingError: If the value is invalid, above MAX_DRONES
                or already defined.
        """
        if self._nb_drones_set:
            raise ParsingError(line_number, "nb_drones defined more than once")

        _, _, value = line.partition(":")
        value = value.strip()
        too_large = ParsingError(
            line_number,
            f"nb_drones is too large (maximum is {self.MAX_DRONES})"
        )

        if (
            value.isascii() and value.isdigit()
            and len(value.lstrip("0")) > len(str(self.MAX_DRONES))
        ):
            raise too_large

        if not self._is_positive_int(value):
            raise ParsingError(
                line_number,
                f"Invalid nb_drones value: '{value}'"
            )

        if int(value) > self.MAX_DRONES:
            raise too_large

        self._graph.nb_drones = int(value)
        self._nb_drones_set = True

    def _parse_zone_line(
        self,
        line: str,
        line_number: int,
        role: ZoneRole
    ) -> None:
        """Parse and validate a zone definition.

        Args:
            line: The configuration line to parse.
            line_number: The line number.
            role: The role of the zone.

        Raises:
            ParsingError: If the zone definition is invalid, or if its
                coordinates are already used by another zone.
        """
        metadata = self._extract_metadata(
            line, line_number, self.ZONE_KEYS)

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

        coordinates = (int(x_str), int(y_str))
        zone_type = self._parse_zone_type(metadata, line_number)
        color = metadata.get("color")
        max_drones = self._parse_max_drones(metadata, line_number, role)

        if role == ZoneRole.START and self._graph.start is not None:
            raise ParsingError(line_number, "Multiple start_hub zones defined")

        if role == ZoneRole.END and self._graph.end is not None:
            raise ParsingError(line_number, "Multiple end_hub zones defined")

        if coordinates in self._coordinates:
            raise ParsingError(
                line_number,
                f"Zone '{name}' has the same coordinates {coordinates} "
                f"as zone '{self._coordinates[coordinates]}'"
            )

        zone = Zone(
            name=name,
            x=coordinates[0],
            y=coordinates[1],
            zone_type=zone_type,
            role=role,
            color=color,
            max_drones=max_drones,
        )

        try:
            self._graph.add_zone(zone)
        except ValueError as e:
            raise ParsingError(line_number, str(e)) from e

        self._coordinates[coordinates] = name

        if role == ZoneRole.START:
            self._graph.start = zone
        elif role == ZoneRole.END:
            self._graph.end = zone

    def _parse_connection_line(self, line: str, line_number: int) -> None:
        """Parse and validate a connection line between two zones.

        Args:
            line: The configuration line to parse.
            line_number: The line number.

        Raises:
            ParsingError: If the connection syntax, zone,
                or capacity are invalid.
        """
        metadata = self._extract_metadata(
            line, line_number, self.CONNECTION_KEYS)

        _, _, rest = line.partition(":")
        header = rest.split("[")[0].strip()

        if header.count("-") != 1:
            raise ParsingError(
                line_number,
                f"Invalid connection syntax: '{header}' "
                "(expected '<zone1>-<zone2>')"
            )

        name_a, _, name_b = header.partition("-")
        name_a, name_b = name_a.strip(), name_b.strip()

        if not name_a or not name_b:
            raise ParsingError(
                line_number,
                f"Invalid connection syntax: '{header}'"
            )

        if name_a == name_b:
            raise ParsingError(
                line_number,
                f"A zone cannot be connected to itself: '{name_a}'"
            )

        zone_a = self._get_zone_or_error(name_a, line_number)
        zone_b = self._get_zone_or_error(name_b, line_number)

        capacity_str = metadata.get("max_link_capacity", "1")

        if not self._is_positive_int(capacity_str):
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
            raise ParsingError(line_number, str(e)) from e

    def _get_zone_or_error(self, name: str, line_number: int) -> Zone:
        """Retrieve an existing zone or raise a ParsingError if not found.

        Args:
            name: The name of the zone to retrieve.
            line_number: The line number where the reference occurs.

        Returns:
            The requested Zone object.

        Raises:
            ParsingError: If the zone does not exist in the graph.
        """
        try:
            return self._graph.get_zone(name)
        except ValueError as e:
            raise ParsingError(
                line_number,
                f"Unknown zone referenced: '{name}'"
            ) from e

    def _parse_zone_type(
        self, metadata: dict[str, str], line_number: int
    ) -> ZoneType:
        """Parse and validate the zone type from metadata.

        Args:
            metadata: The extracted line metadata dictionary.
            line_number: The line number.

        Returns:
            The corresponding ZoneType enum member.

        Raises:
            ParsingError: If the zone type is invalid.
        """
        type_str = metadata.get("zone", "normal")

        try:
            return ZoneType(type_str)
        except ValueError as e:
            raise ParsingError(
                line_number, f"Invalid zone type: '{type_str}'"
            ) from e

    def _parse_max_drones(
        self, metadata: dict[str, str], line_number: int, role: ZoneRole
    ) -> int:
        """Parse and validate the maximum number of drones allowed in a zone.

        Args:
            metadata: The extracted line metadata dictionary.
            line_number: The line number.
            role: The role of the zone.

        Returns:
            The maximum number of drones as an integer (always 1 for
            the start and end zones).

        Raises:
            ParsingError: If the max_drones value is invalid.
        """
        value = metadata.get("max_drones", "1")

        if not self._is_positive_int(value):
            raise ParsingError(
                line_number,
                f"Invalid max_drones value: '{value}'"
            )

        if role in (ZoneRole.START, ZoneRole.END):
            return 1

        return int(value)

    @staticmethod
    def _extract_metadata(
            line: str, line_number: int, allowed_keys: frozenset[str]
            ) -> dict[str, str]:
        """Extract and validate metadata key-value pairs from a config line.

        Args:
            line: The raw configuration line containing a metadata block.
            line_number: The line number.
            allowed_keys: A set of permitted metadata keys.

        Returns:
            A dictionary containing the parsed metadata key-value pairs.

        Raises:
            ParsingError: If metadata syntax is malformed, contains duplicate
                keys, unknown keys, or nested brackets.
        """
        bracket_start = line.find("[")
        before = line if bracket_start == -1 else line[:bracket_start]

        if "]" in before:
            raise ParsingError(
                line_number, "Unexpected ']' without matching '['")

        if bracket_start == -1:
            return {}

        bracket_end = line.find("]", bracket_start)

        if bracket_end == -1:
            raise ParsingError(
                line_number, "Metadata block is missing closing ']'")

        if line[bracket_end + 1:].strip():
            raise ParsingError(
                line_number, "Unexpected text after metadata block")

        content = line[bracket_start + 1: bracket_end].strip()

        if "[" in content:
            raise ParsingError(line_number, "Nested '[' in metadata block")

        metadata: dict[str, str] = {}

        for token in content.split():
            key, sep, value = token.partition("=")

            if not sep or not key or not value or "=" in value:
                raise ParsingError(
                    line_number, f"Invalid metadata token: '{token}'")

            if key not in allowed_keys:
                raise ParsingError(
                    line_number, f"Unknown metadata key: '{key}'")

            if key in metadata:
                raise ParsingError(
                    line_number, f"Duplicate metadata key: '{key}'")

            metadata[key] = value

        return metadata

    @staticmethod
    def _is_positive_int(value: str) -> bool:
        """Check if a string represents a strictly positive integer (>= 1).

        Args:
            value: The string to check.

        Returns:
            True if the string represents a positive integer, False otherwise.
        """
        if not (value.isascii() and value.isdigit()):
            return False

        try:
            return int(value) >= 1
        except ValueError:
            return False

    @staticmethod
    def _is_integer(value: str) -> bool:
        """Check if a string represents a valid integer.

        Args:
            value: The string to check.

        Returns:
            True if the string represents an integer, False otherwise.
        """
        digits = value[1:] if value.startswith("-") else value

        if not (digits.isascii() and digits.isdigit()):
            return False

        try:
            int(value)
        except ValueError:
            return False

        return True

    @staticmethod
    def _validate_zone_name(name: str, line_number: int) -> None:
        """Validate that a zone name does not contain forbidden characters.

        Args:
            name: The zone name to validate.
            line_number: The line number.

        Raises:
            ParsingError: If the name is empty or contains hyphens or spaces.
        """
        if not name or "-" in name or " " in name:
            raise ParsingError(line_number, f"Invalid zone name: '{name}'")

    def _validate_graph(self) -> None:
        """Validate that the parsed graph contains all required elements.

        Raises:
            ParsingError: If nb_drones was not defined, or if start_hub/end_hub
                zones are missing.
        """
        if not self._nb_drones_set:
            raise ParsingError(None, "nb_drones was never defined")

        if self._graph.start is None:
            raise ParsingError(None, "No start_hub zone defined")

        if self._graph.end is None:
            raise ParsingError(None, "No end_hub zone defined")
