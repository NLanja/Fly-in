from .error import ParsingError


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
