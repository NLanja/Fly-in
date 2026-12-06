"""Application entry point for parsing, scheduling and simulation."""

import os
import sys
import argparse
from pathlib import Path

from map_parser import ParsingError, MapParser
from graph import Graph
from scheduler import Scheduler, SchedulingError
from simulation import Simulation


class Application:
    """Manages the application execution."""

    DEFAULT_MAP = "01_linear_path.txt"

    def __init__(self, argv: list[str]) -> None:
        """Initialize the application arguments.

        Args:
            argv: Command-line arguments.
        """
        parser = argparse.ArgumentParser(description="Run a map simulation.")
        parser.add_argument("map_path", nargs="?", default=self.DEFAULT_MAP)
        parser.add_argument("--visualize", action="store_true")
        args = parser.parse_args(argv[1:])
        self._map_path: str = args.map_path
        self.visualize_enabled: bool = args.visualize

    def run(self) -> int:
        """Run the map parsing, scheduling and simulation.

        Returns:
            The application exit code.
        """
        try:
            graph = MapParser().parse(self._map_path)
        except FileNotFoundError:
            return self._fail(f"File not found: {self._map_path}")
        except OSError as e:
            return self._fail(f"Cannot read '{self._map_path}': {e.strerror}")
        except ParsingError as e:
            return self._fail(str(e))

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
        """Run the simulation visualizer.

        Args:
            graph: The parsed map.
            simulation: The scheduled simulation.

        Returns:
            The application exit code.
        """
        os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
        try:
            from visual_utils import VisualError
            from replay import Replay, ReplayError
            from visualizer import Visualizer
        except ImportError as e:
            return self._fail(f"Cannot load the visualizer: {e}")

        print("\nVisualizer running...\n", file=sys.stderr)

        try:
            replay = Replay(graph, simulation.history)
            Visualizer(graph, replay, Path(self._map_path).stem).run()
        except (VisualError, ReplayError) as e:
            return self._fail(str(e))

        return 0

    @staticmethod
    def _fail(message: str) -> int:
        """Display an error message.

        Args:
            message: The error to display.

        Returns:
            The error exit code.
        """
        print(f"Error: {message}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    try:
        sys.exit(Application(sys.argv).run())
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        sys.exit(130)
