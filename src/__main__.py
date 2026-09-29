import sys

from .parser.config_parse import MapParser
from .parser.errors import ParsingError

DEFAULT_MAP = "maps/easy/02_simple_fork.txt"


def main() -> None:
    map_path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_MAP

    try:
        graph = MapParser().parse(map_path)
    except FileNotFoundError:
        print(f"Fichier introuvable : {map_path}")
        sys.exit(1)
    except ParsingError as exc:
        print(f"Erreur de parsing : {exc}")
        sys.exit(1)

    assert graph.start is not None and graph.end is not None

    print(f"Map    : {map_path}")
    print(f"Drones : {graph.nb_drones}")
    print(f"Start  : {graph.start.name}")
    print(f"End    : {graph.end.name}")

    print(f"\nZones ({len(graph.zones)}) :")
    for z in graph.zones.values():
        print(
            f"  {z.name:16} ({z.x:>2},{z.y:>2})  {z.role.value:8} "
            f"{z.zone_type.value:11} max_drones={z.max_drones}  "
            f"color={z.color}"
        )

    print(f"\nConnexions ({len(graph.connections)}) :")
    for c in graph.connections:
        print(
            f"  {c.zone_a.name} <-> {c.zone_b.name}  "
            f"(capacite={c.max_link_capacity})"
        )

    print("\nVoisins :")
    for z in graph.zones.values():
        names = [n.name for n in graph.neighbors(z)]
        print(f"  {z.name:16} -> {', '.join(names)}")


if __name__ == "__main__":
    main()