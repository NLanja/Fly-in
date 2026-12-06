*This project has been created as part of the 42 curriculum by lanasain.*

---

# Fly-ing

---

## Description

**Fly-ing** is a project designed to route a fleet of drones from a starting zone to a destination zone through a network of connected zones, while **minimizing the total number of simulation turns**.

The program follows four main stages:

1. **Analysis**: reads and parses a map file containing zones, connections, capacities, and zone types. Any parsing error is reported with its corresponding line number.
2. **Planning**: calculates each drone's movements using a space-time pathfinding algorithm (*Space-Time Pathfinding*), taking into account zone capacities, connection capacities, and movement costs.
3. **Simulation**: executes the planned movements turn by turn and independently validates all movement and capacity constraints.
4. **Output**: displays drone movements in the format required by the project and optionally provides an animated graphical visualization of the simulation.

### Implemented Movement Rules

| Zone Type | Entry Cost | Behavior |
|---|---:|---|
| `normal` | 1 turn | Standard behavior. |
| `priority` | 1 turn | Given preference when multiple paths have the same cost. |
| `restricted` | 2 turns | The drone occupies the connection for one turn and must reach the destination zone on the following turn. |
| `blocked` | — | Inaccessible zone: drones cannot enter or pass through it. |

**Capacity and Movement Management:**

- Each zone can accommodate a maximum of `max_drones` drones simultaneously (1 by default). The starting and destination zones have unlimited capacity.
- Each connection can accommodate a maximum of `max_link_capacity` drones simultaneously (1 by default). A drone travelling towards a `restricted` zone occupies the connection for the entire duration of its movement.
- When a drone leaves a zone, its released capacity becomes immediately available to another drone within the same simulation turn.


## Instructions

### Prerequisites

Before running the project, make sure the following tools are installed:

- **Python 3.11 or later**
- **uv** – Python package and project manager

### Installation

Install the project dependencies:

```bash
make install
```

This command runs `uv sync` to install the dependencies defined in the project configuration.

### Execution

Run the program using a map file:

```bash
make run MAP=maps/easy/01_linear_path.txt
```

The map path is optional. If no map is specified, the program automatically uses `01_linear_path.txt` as the default map:

```bash
make run
```

### Visualization

To launch the program with its graphical visualization:

```bash
make visualize MAP=maps/easy/01_linear_path.txt
```

The default map is also used if no map path is provided:

```bash
make visualize
```

### Debugging

To run the program using Python's interactive debugger (`pdb`):

```bash
make debug MAP=maps/easy/01_linear_path.txt
```

### Code Quality

Two commands are available to check code quality and type annotations.

**Standard checks:**

```bash
make lint
```

Runs Flake8 for code style checking and Mypy with the project's configured type-checking options.

**Strict checks:**

```bash
make lint-strict
```

Runs Flake8 and Mypy in strict mode.

### Cleaning

To remove Python cache files and directories:

```bash
make clean
```

## Usage Examples

### Map File Format

The program uses a text-based map format to define the simulation environment. A map contains the number of drones, zones, and connections between them.

Example:

```text
nb_drones: 5

start_hub: hub 0 0 [color=green]
end_hub: goal 10 10 [color=yellow]
hub: roof1 3 4 [zone=restricted color=red]
hub: corridorA 4 3 [zone=priority color=green max_drones=2]
hub: obstacleX 5 5 [zone=blocked color=gray]
connection: hub-roof1
connection: corridorA-goal [max_link_capacity=2]
```

#### Map Validation Rules

The parser validates the map before starting the simulation. If an error is detected, the program stops and displays an error message with the corresponding line number:

```text
Error: Line N: <cause>
```

The following rules must be respected:

- **Drone count:** `nb_drones` must be the first declaration, excluding comments and empty lines. Its value must be a positive integer.
- **Start and end zones:** Exactly one `start_hub` and one `end_hub` must be defined.
- **Zone names:** Names must be unique and cannot contain spaces or hyphens.
- **Coordinates:** Coordinates must be integers.
- **Zone types:** Supported types are `normal`, `blocked`, `restricted`, and `priority`. Any other value is rejected.
- **Capacity:** `max_drones` and `max_link_capacity` must be positive integers. The `max_drones` attribute is ignored for start and end zones.
- **Connections:** Both zones must already be defined. A connection cannot link a zone to itself or be declared more than once. The connections `A-B` and `B-A` are considered identical.
- **Metadata:** Optional attributes must follow the `[key=value ...]` format. Duplicate or unknown keys are rejected.

### Simulation Output

The simulation output is displayed as one line per turn. Each element represents a drone's position or movement:

- `D<ID>-<zone>`: The drone is located in the specified zone.
- `D<ID>-<zoneA>-<zoneB>`: The drone is in transit between two zones, specifically when travelling towards a restricted zone.

Drones that do not move during a turn are omitted from the output.

#### Example 1: Standard Movement

Input map: `maps/easy/02_simple_fork.txt`

Number of drones: 4

Expected simulation output:

```text
D1-junction D2-junction
D1-path_a D2-path_b D3-junction D4-junction
D1-goal D2-goal D3-path_a D4-path_b
D3-goal D4-goal
```

The total number of turns is displayed on the standard error output (`stderr`):

```text
Total turns: 4
```

#### Example 2: Restricted Zone Movement

Input map: `maps/medium/03_priority_puzzle.txt`

When a drone travels towards a restricted zone, its movement is represented by both the departure and destination zones.

For example:

```text
D3-start-slow_path1
```

This indicates that drone `D3` is travelling from `start` towards the restricted zone `slow_path1`. The drone completes its movement and appears in the destination zone on the following turn:

```text
D3-slow_path1
```

This representation makes it possible to distinguish drones travelling through restricted zones from those moving directly between regular zones.


## Algorithm and Implementation

### SpaceTimePathfinder: Dijkstra in Space-Time

A traditional shortest-path algorithm is not sufficient for this project because zone and connection capacities can change over time. A zone that is available now may become full on the next turn.

To solve this problem, `SpaceTimePathfinder` uses a modified version of Dijkstra's algorithm. Instead of exploring only zones, it explores states represented by a pair: `(zone, turn)`.

From each state, the algorithm considers two possible actions:

- **Wait:** The drone stays in its current zone for one turn, provided that the zone has enough available capacity on the next turn.
- **Move:** The drone moves to a connected zone. Normal, priority, and other passable zones take one turn to reach, while restricted zones require two turns.

A move is allowed only if the destination zone has enough capacity at the arrival turn and the connection has enough available capacity during every turn of the movement.

The main objective is to find the earliest possible arrival time. A secondary score is used to choose between routes that arrive at the same turn. It includes:

- A bonus for entering priority zones.
- A small penalty for waiting outside the starting zone.
- A movement cost proportional to the movement duration.
- A small random value during optimization trials to explore different routes.

Blocked zones are never considered as possible destinations.

The algorithm uses a priority queue to explore states. Each entry is ordered by arrival turn first, then by secondary score, and finally by an insertion counter to ensure deterministic ordering when the previous values are equal.

The `is_reachable()` method uses a Depth-First Search (DFS) to check whether the destination can be reached. The `shortest_turns()` method uses the same pathfinding algorithm with empty reservations to calculate the shortest travel time for a single drone without capacity conflicts.

### Scheduler: Sequential Planning and Optimization

The `Scheduler` coordinates the planning of all drones using `SpaceTimePathfinder`.

Before planning, it checks that the starting zone is passable and that the destination is reachable. It also calculates the shortest travel time for a single drone.

The scheduler then plans the drones one by one:

1. It starts with empty reservations.
2. It finds a route for the first drone.
3. It commits the route to the reservation system, recording zone occupancy and connection usage for each turn.
4. It repeats the process for the remaining drones.

Because each route is committed before planning the next drone, later drones automatically avoid capacity conflicts. They may wait or choose another route when necessary.

After creating the initial plan, the scheduler tries to improve it through randomized trials. It performs up to 200 attempts within a time limit of 5 seconds. During each attempt, it changes the weights used by the pathfinder, including the priority-zone bonus, waiting penalty, and random noise.

Each attempt starts with empty reservations and plans the drones again in the same order. Only plans that strictly reduce the total number of turns are kept.

Finally, the best plan is replayed in the `Simulation`. This final step checks that all movements follow the project rules, including zone and connection capacities, blocked zones, and restricted-zone travel. If an invalid movement is detected, a `SchedulingError` is raised.

This approach is a heuristic: it does not guarantee a globally optimal solution. However, sequential planning combined with randomized trials allows the scheduler to explore different route combinations and improve the initial result.

### Complexity Analysis

Let:

- \(Z\) be the number of zones.
- \(E\) be the number of connections.
- \(D\) be the number of drones.
- \(H\) be the time horizon.
- \(A\) be the maximum number of optimization attempts.

The time complexity of one pathfinding search is:

\[
O(H \cdot (Z + E) \cdot \log(H \cdot Z))
\]

Planning all drones requires \(D\) pathfinding searches. The scheduler performs one initial planning phase followed by up to \(A\) optimization attempts, subject to the time limit.

The space complexity of one search is:

\[
O(H \cdot Z)
\]

Additional memory is required for reservations and the planned routes of all drones.

The map parser processes the input file in linear time relative to its size.

### Benchmark Results

The following results were obtained using the project's independent validator, which checks drone movements, capacity constraints, and successful delivery.

| Map | Drones | Turns | Target |
|---|---:|---:|---:|
| Easy / Linear Path | 2 | 4 | ≤ 6 |
| Easy / Simple Fork | 4 | 4 | ≤ 8 |
| Easy / Basic Capacity | 4 | 4 | ≤ 6 |
| Medium / Dead End Trap | 5 | 8 | ≤ 12 |
| Medium / Circular Loop | 6 | 15 | ≤ 15 |
| Medium / Priority Puzzle | 5 | 7 | ≤ 12 |
| Hard / Maze Nightmare | 8 | 13 | ≤ 30 |
| Hard / Capacity Hell | 12 | 16 | ≤ 35 |
| Hard / Ultimate Challenge | 15 | 26 | ≤ 45 |
| Challenger / The Impossible Dream | 25 | 43 | Record: 45 |

The visualizer also displays additional performance metrics, such as the number of drone movements per turn and the average number of turns per drone.

## Visualization

The `--visualize` option (or the `make visualize` command) opens a Pygame window to replay the simulation graphically.

### Graphical Representation

- **Zones:** Represented as circular planets positioned according to their coordinates on the map. Their color is first defined by the `color=` metadata, when it is present and valid. Otherwise, a default color is applied based on their role (`START` in green, `END` in red) or zone type (`NORMAL` in light blue, `PRIORITY` in cyan, `RESTRICTED` in red, `BLOCKED` in dark gray). `BLOCKED` zones always keep their gray appearance.
- **`RESTRICTED` zones:** Distinguished from other zones by a circular dashed outline.
- **Names and statuses:** Each zone displays its name in uppercase below its planet, with underscores replaced by spaces. A status line may also be displayed (for example, `CAP 1/2`). Text labels are positioned to avoid overlapping other planets or labels as much as possible. `START` and `END` zones are placed first, followed by normal zones. When there is not enough space, the status line is hidden before the zone name. When zooming in, planets move apart faster than the text size increases, making more zone names visible.
- **Connections:** Represented by lines linking the different zones.
- **Drones:** Animated along connections while moving. A specific sprite is used to identify drones travelling towards a `RESTRICTED` zone.

### Dashboard

A heads-up display (HUD) shows the main simulation information:

- The current turn.
- The number of delivered drones.
- The number of movements made during the current turn.
- The total number of simulation turns.
- The average number of turns per drone.

### Controls and Interactions

The visualizer provides several controls to manage the simulation:

| Key / Action | Function |
|---|---|
| `SPACE` | Play / Pause |
| `LEFT` / `RIGHT` | Move one turn backward / forward |
| `UP` / `DOWN` | Increase / Decrease speed |
| `MOUSE WHEEL` | Zoom in / Zoom out |
| `MOUSE DRAG` | Move the view |
| `F` | Fit the entire map into the view |
| `R` | Restart the simulation |
| `ESC` | Close the visualizer |

The on-screen buttons also allow users to control playback, restart the simulation, and adjust its speed using the mouse.

### Benefits of Visualization

The graphical representation makes it easier to understand how the simulation works. It helps users observe zone and connection capacity usage, drone waiting times, and traffic distribution across different branches of the map.

It also serves as a debugging tool, making it easier to identify problems related to map configuration or movement planning.

If the visualizer cannot start, for example, in an environment without a graphical interface, the simulation results are still available in text format.


## Ressources

### Documentation et références

- [Python Documentation](https://docs.python.org/3/) — Documentation officielle de Python, notamment les fonctions intégrées et les modules standards.
- [W3Schools - Python](https://www.w3schools.com/python/) — Tutoriels et exemples pratiques sur les bases de Python.
- [GeeksforGeeks](https://www.geeksforgeeks.org/) — Explications et exemples sur les algorithmes, les graphes et les structures de données.
- [Dijkstra's Algorithm - NetworkX](https://networkx.org/documentation/stable/reference/algorithms/shortest_paths/dijkstra.html) — Référence pour comprendre l'algorithme de Dijkstra et la recherche de plus courts chemins.
- [Time-Dependent Shortest Paths](https://algorithm.tamnd.com/time-dependent-shortest-paths/) — Ressource sur les chemins dépendant du temps et les graphes espace-temps.
- [Python `heapq`](https://docs.python.org/3/library/heapq.html) — Documentation du module utilisé pour gérer la file de priorité.
- [Pygame Documentation](https://www.pygame.org/docs/) — Documentation officielle pour le rendu graphique, les animations et la gestion des événements.

### Utilisation de l'intelligence artificielle

ChatGPT et Gemini ont été utilisés comme outils d'assistance pendant le développement pour :

- Comprendre certains concepts de programmation, algorithmes et structures de données.
- Analyser et déboguer des problèmes rencontrés pendant le développement.
- Explorer des approches pour la planification des déplacements et la représentation graphique.
- Améliorer les docstrings et la documentation du projet.

Les suggestions générées ont été vérifiées, testées et adaptées avant leur intégration. La conception, l'implémentation et la validation finales restent sous la responsabilité du développeur.
