import os
import sys
from pathlib import Path

from config_parse import ParsingError, MapParser
from graph import Graph
from scheduler import Scheduler, SchedulingError
from simulation import Simulation


class Application:
    DEFAULT_MAP = "maps/easy/01_linear_path.txt"

    def __init__(self, argv: list[str]) -> None:
        args = [a for a in argv[1:] if not a.startswith("--")]
        self._map_path = args[0] if args else self.DEFAULT_MAP
        self._show_info = "--info" in argv
        self.visualize_enabled = "--visualize" in argv

    def run(self) -> int:
        try:
            graph = MapParser().parse(self._map_path)
        except FileNotFoundError:
            return self._fail(f"File not found: {self._map_path}")
        except OSError as e:
            return self._fail(f"Cannot read '{self._map_path}': {e.strerror}")
        except ParsingError as e:
            return self._fail(str(e))

        if self._show_info:
            self._print_summary(graph)

        try:
            simulation = Scheduler(graph).solve()
        except SchedulingError as e:
            return self._fail(str(e))

        for line in simulation.history:
            print(line)

        print(f"Total turns: {simulation.turn}", file=sys.stderr)

        if self.visualize_enabled:
            return self._run_visualizer(graph, simulation)

        return 0

    def _run_visualizer(self, graph: Graph, simulation: Simulation) -> int:
        os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
        try:
            from visual_utils import VisualError
            from replay import Replay, ReplayError
            from visualizer import Visualizer
        except ImportError as e:
            return self._report_error(f"Cannot load the visualizer: {error}")

        print("Visualizer running...", file=sys.stderr)

        try:
            replay = Replay(graph, simulation.history)
            Visualizer(graph, replay, Path(self._map_path).stem).run()
        except (VisualError, ReplayError) as e:
            return self._fail(str(e))

        return 0

    @staticmethod
    def _fail(message: str) -> int:
        print(f"Error: {message}", file=sys.stderr)
        return 1

    def _print_summary(self, graph: Graph) -> None:
        assert graph.start is not None and graph.end is not None

        print(f"Map    : {self._map_path}")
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
    sys.exit(Application(sys.argv).run())
