"""Draws the drone network: zones, connections and animated drones.

The decor (background, connections, planets, names) never changes while
the camera stays still, so it is drawn once into a cached layer. Only
what depends on the current turn is drawn on every frame. Zones with the
animated ``rainbow`` color are the exception: they are left out of the
cached decor and redrawn on every frame.
"""


import math
from dataclasses import dataclass
import pygame

from graph import Connection, Graph, Zone, ZoneRole, ZoneType
from visual_utils import (
    TEXT_BRIGHT, TEXT_DIM, WHITE, AssetLibrary, Color, ColorTools,
    TextRenderer, Viewport, ZonePalette,
)
from replay import Replay


@dataclass(frozen=True)
class Frame:
    """What must be shown at one instant of the replay.

    Attributes:
        base: The state being left (0 is the situation before turn 1).
        progress: How far the drones are toward state ``base + 1``,
            from 0 (not started) to 1 (arrived), already eased.
        clock: Seconds since the window opened, for idle animations.
        last: The last state of the replay.
    """

    base: int
    progress: float
    clock: float
    last: int

    @property
    def next(self) -> int:
        """Return the state the drones are heading to.

        Returns:
            ``base + 1``, or ``base`` after the last turn.
        """
        return min(self.base + 1, self.last)

    @property
    def shown(self) -> int:
        """Return the turn whose numbers are displayed.

        Returns:
            The next state once the animation is half done, otherwise
            the base state.
        """
        return self.next if self.progress >= 0.5 else self.base

    @property
    def animating(self) -> bool:
        """Tell whether drones are moving right now.

        Returns:
            True if the animation toward the next state has started.
        """
        return self.progress > 0 and self.next != self.base


@dataclass(frozen=True)
class _Pose:
    """Where and how a drone is drawn.

    Attributes:
        pos: The screen position of the drone center.
        size: The sprite width in pixels.
        flying: Whether the drone is on a connection.
        color: The tint of the drone.
    """

    pos: pygame.Vector2
    size: float
    flying: bool
    color: Color


@dataclass(frozen=True)
class _LinkGeometry:
    """Screen geometry of a connection.

    Attributes:
        start: Where the connection leaves the first planet.
        end: Where the connection reaches the second planet.
        direction: The unit vector from the first to the second zone.
        width: The thickness of the band in pixels.
    """

    start: pygame.Vector2
    end: pygame.Vector2
    direction: pygame.Vector2
    width: float

    @property
    def middle(self) -> pygame.Vector2:
        """Return the center of the band.

        Returns:
            The screen position halfway along the connection.
        """
        return (self.start + self.end) / 2

    @property
    def normal(self) -> pygame.Vector2:
        """Return the unit vector perpendicular to the connection.

        Returns:
            A vector pointing toward the top of the screen.
        """
        side = pygame.Vector2(-self.direction.y, self.direction.x)
        return side if side.y <= 0 else -side

    def corners(self, grow: float = 0.0) -> list[pygame.Vector2]:
        """Return the four corners of the band.

        Args:
            grow: Extra pixels added around the band.

        Returns:
            The corners, in drawing order.
        """
        side = pygame.Vector2(-self.direction.y, self.direction.x)
        half = side * (self.width / 2 + grow)
        return [self.start + half, self.end + half,
                self.end - half, self.start - half]


class SceneRenderer:
    """Draws the map and the drones for a given frame."""

    _BAND: Color = (190, 222, 244)
    _ACTIVE: Color = (120, 214, 255)
    _SLOT_LIMIT = 61

    def __init__(
        self, graph: Graph, replay: Replay,
        assets: AssetLibrary, text: TextRenderer,
    ) -> None:
        """Prepare the renderer.

        Args:
            graph: The map to draw.
            replay: The timeline of the simulation.
            assets: The loaded images.
            text: The text renderer.
        """
        self.viewport = Viewport()
        self._graph = graph
        self._replay = replay
        self._assets = assets
        self._text = text
        self._palette = ZonePalette()
        self._zones = list(graph.zones.values())
        self._animated = [
            z for z in self._zones if self._palette.is_animated(z)
        ]
        self._directions = replay.main_directions()
        self._centers: dict[Zone, pygame.Vector2] = {}
        self._links: dict[Connection, _LinkGeometry] = {}
        self._radius = 40.0
        self._static: pygame.Surface | None = None
        self._layer: pygame.Surface | None = None
        self._poses: dict[int, dict[int, _Pose]] = {}
        self._labelled: set[Zone] = set()
        self._status_zones: set[Zone] = set()
        self._slot_cache: dict[
            tuple[int, int], list[tuple[pygame.Vector2, float]]
        ] = {}

    def fit(self, size: tuple[int, int]) -> None:
        """Place the camera so the whole map is visible.

        Args:
            size: The window size in pixels.
        """
        width, height = size
        side = round(min(width * 0.2, 260) / 2)
        top = round(height * 0.13)
        bottom = round(height * 0.29)
        area = pygame.Rect(
            side, top, max(1, width - 2 * side),
            max(1, height - top - bottom))
        self.viewport.fit(self._zones, area)
        self.refresh()

    def refresh(self) -> None:
        """Recompute positions after camera moved or zoomed."""
        vp = self.viewport
        self._centers = {z: vp.to_screen(z.x, z.y) for z in self._zones}
        self._radius = max(12.0, min(80.0, 0.3 * self._closest_pair()))
        self._links = {
            c: self._link_geometry(c) for c in self._graph.connections
        }
        self._labelled, self._status_zones = self._choose_labels()
        self._static = None
        self._poses.clear()

    def draw(self, surface: pygame.Surface, frame: Frame) -> None:
        """Draw one frame.

        Args:
            surface: The surface to draw on.
            frame: The instant to draw.
        """
        size = surface.get_size()

        if self._static is None or self._static.get_size() != size:
            self._static = self._render_static(size)

        surface.blit(self._static, (0, 0))

        for zone in self._animated:
            self._draw_planet(surface, zone, frame.clock)

            if zone in self._labelled:
                self._draw_name(surface, zone)

        layer = self._clear_layer(size)

        for zone in self._animated:
            self._draw_rings(layer, zone, frame.clock)

        self._draw_active_links(layer, frame)
        surface.blit(layer, (0, 0))
        self._draw_link_labels(surface, frame)
        self._draw_zone_status(surface, frame)
        self._draw_drones(surface, frame)

    def _closest_pair(self) -> float:
        """Measure the smallest distance between two linked planets.

        Returns:
            The distance in pixels, a default value if the map has
            fewer than two zones.
        """
        pairs = [(c.zone_a, c.zone_b) for c in self._graph.connections]

        if not pairs:
            pairs = [
                (a, b) for i, a in enumerate(self._zones)
                for b in self._zones[i + 1:]
            ]

        gaps = [
            self._centers[a].distance_to(self._centers[b])
            for a, b in pairs
        ]
        gaps = [g for g in gaps if g > 0]
        return min(gaps) if gaps else 200.0

    def _choose_labels(self) -> tuple[set[Zone], set[Zone]]:
        """Pick the zones whose name can be written without overlap.

        Start and end zones come first, then the others in map order.
        Zooming in makes room for more names.

        Returns:
            The zones that get a label.
        """
        ordered = sorted(
            self._zones, key=lambda z: z.role == ZoneRole.REGULAR)
        planets = {z: self._planet_box(z) for z in self._zones}
        placed: list[pygame.Rect] = []
        names: set[Zone] = set()
        statuses: set[Zone] = set()

        for zone in ordered:
            others = [r for z, r in planets.items() if z is not zone]

            for with_status in (True, False):
                box = self._label_box(zone, with_status)

                if box.collidelist(placed + others) == -1:
                    placed.append(box)
                    names.add(zone)

                    if with_status:
                        statuses.add(zone)

                    break

        return names, statuses

    def _planet_box(self, zone: Zone) -> pygame.Rect:
        center = self._centers[zone]
        half = round(self._zone_radius(zone) * 0.85)
        return pygame.Rect(
            round(center.x) - half, round(center.y) - half,
            2 * half, 2 * half)

    def _label_box(self, zone: Zone, with_status: bool) -> pygame.Rect:
        name_size = self._label_size()
        status_size = self._status_size()
        name = self._text.render(
            self._zone_title(zone), name_size, TEXT_BRIGHT, 2.0)
        width = name.get_width()
        height = name_size + 2

        if with_status:
            count = (zone.max_drones if zone.role == ZoneRole.REGULAR
                     else self._graph.nb_drones)
            status = self._text.render(
                self._status_text(zone, count), status_size, TEXT_DIM, 1.4)
            width = max(width, status.get_width())
            height = name_size + status_size + 6

        box = pygame.Rect(0, 0, width + 8, height)
        center = self._centers[zone]
        box.midtop = (
            round(center.x),
            round(center.y + self._zone_radius(zone) * 1.22))
        return box

    @staticmethod
    def _zone_title(zone: Zone) -> str:
        """Format the name of a zone for display.

        Args:
            zone: The zone.

        Returns:
            The name in uppercase, underscores replaced by spaces.
        """
        return zone.name.replace("_", " ").upper()

    def _zone_radius(self, zone: Zone) -> float:
        """Return the planet radius of a zone.

        Args:
            zone: The zone to measure.

        Returns:
            The radius in pixels: start and end are bigger, blocked
            zones are smaller.
        """
        if zone.role != ZoneRole.REGULAR:
            return self._radius * 1.25

        if zone.zone_type == ZoneType.BLOCKED:
            return self._radius * 0.85

        return self._radius

    def _link_geometry(self, link: Connection) -> _LinkGeometry:
        """Compute where a connection is drawn.

        Args:
            link: The connection.

        Returns:
            Its screen geometry, trimmed so it stops at the planets.
        """
        a, b = link.zone_a, link.zone_b
        origin, target = self._centers[a], self._centers[b]
        offset = target - origin
        direction = (
            offset.normalize() if offset.length() > 0
            else pygame.Vector2(1, 0)
        )
        gap = 1.03
        start = origin + direction * self._zone_radius(a) * gap
        end = target - direction * self._zone_radius(b) * gap
        width = max(8.0, self._radius * 0.5)
        return _LinkGeometry(start, end, direction, width)

    def _render_static(self, size: tuple[int, int]) -> pygame.Surface:
        """Draw everything that does not depend on the turn.

        Rainbow zones are skipped here: they are drawn on every frame.

        Args:
            size: The window size in pixels.

        Returns:
            The finished decor.
        """
        decor = self._assets.background(size).copy()
        under = pygame.Surface(size, pygame.SRCALPHA)
        self._draw_radar(under)

        for link, geometry in self._links.items():
            self._draw_band(under, geometry)

        decor.blit(under, (0, 0))

        for zone in self._zones:
            if not self._palette.is_animated(zone):
                self._draw_planet(decor, zone)

        rings = pygame.Surface(size, pygame.SRCALPHA)

        for zone in self._zones:
            if not self._palette.is_animated(zone):
                self._draw_rings(rings, zone)

        decor.blit(rings, (0, 0))

        for zone in self._zones:
            if zone in self._labelled and not self._palette.is_animated(zone):
                self._draw_name(decor, zone)

        return decor

    def _draw_radar(self, layer: pygame.Surface) -> None:
        """Draw the faint cross lines and rings around start and end.

        Args:
            layer: A transparent layer.
        """
        width, height = layer.get_size()
        line: tuple[int, int, int, int] = (150, 190, 220, 22)

        for zone in self._zones:
            if zone.role == ZoneRole.REGULAR:
                continue

            cx, cy = self._centers[zone]
            radius = self._zone_radius(zone)
            pygame.draw.line(layer, line, (0, cy), (width, cy))
            pygame.draw.line(layer, line, (cx, 0), (cx, height))

            for factor in (1.55, 2.2, 3.1):
                pygame.draw.circle(layer, line, (cx, cy), radius * factor, 1)

    def _draw_band(
        self, layer: pygame.Surface, geometry: _LinkGeometry
    ) -> None:
        """Draw the translucent tube of one connection.

        Args:
            layer: A transparent layer.
            geometry: The connection geometry.
        """
        if geometry.start.distance_to(geometry.end) < 2:
            return

        corners = geometry.corners()
        pygame.draw.polygon(layer, (*self._BAND, 34), corners)
        edge = (*self._BAND, 105)
        pygame.draw.line(layer, edge, corners[0], corners[1], 2)
        pygame.draw.line(layer, edge, corners[3], corners[2], 2)

    def _draw_planet(
        self, surface: pygame.Surface, zone: Zone, clock: float = 0.0
    ) -> None:
        """Draw the halo and the tinted sphere of a zone.

        Args:
            surface: The surface to draw on.
            zone: The zone to draw.
            clock: Seconds since the window opened (rainbow color).
        """
        center = self._centers[zone]
        radius = self._zone_radius(zone)
        color = self._palette.color_of(zone, clock)
        blocked = zone.zone_type == ZoneType.BLOCKED
        halo = self._assets.glow(color, round(radius * 1.9),
                                 60 if blocked else 130)
        surface.blit(halo, halo.get_rect(center=center))
        tone = ColorTools.scale_color(
            ColorTools.mix(color, (150, 150, 162), 0.3),
            0.4 if blocked else 0.62)
        sphere = self._assets.tinted("planet", tone, round(radius * 1.76))
        surface.blit(sphere, sphere.get_rect(center=center))

    def _draw_rings(
        self, layer: pygame.Surface, zone: Zone, clock: float = 0.0
    ) -> None:
        """Draw the colored rings that give each zone its identity.

        Args:
            layer: A transparent layer.
            zone: The zone to draw.
            clock: Seconds since the window opened (rainbow color).
        """
        center = self._centers[zone]
        radius = self._zone_radius(zone)
        color = self._palette.color_of(zone, clock)
        thick = max(2, round(radius / 22))
        pygame.draw.circle(layer, (*color, 255), center, radius, thick)
        pygame.draw.circle(
            layer, (*color, 170), center, radius * 0.9, max(1, thick - 1))

        if zone.zone_type == ZoneType.PRIORITY:
            gold = (255, 226, 120, 220)
            pygame.draw.circle(layer, gold, center, radius * 1.13, 2)

        if zone.zone_type == ZoneType.RESTRICTED:
            self._dashed_circle(layer, center, radius * 1.14,
                                (255, 160, 90, 230))

        if zone.zone_type == ZoneType.BLOCKED:
            reach = radius * 0.62
            cross = (232, 84, 84, 235)

            for sign in (1, -1):
                pygame.draw.line(
                    layer, cross,
                    center + pygame.Vector2(-reach, -reach * sign),
                    center + pygame.Vector2(reach, reach * sign),
                    max(3, thick + 1))

    @staticmethod
    def _dashed_circle(
        layer: pygame.Surface, center: pygame.Vector2, radius: float,
        color: tuple[int, int, int, int],
    ) -> None:
        """Draw a circle made of short arcs.

        Args:
            layer: A transparent layer.
            center: The circle center.
            radius: The circle radius.
            color: The RGBA color.
        """
        box = pygame.Rect(0, 0, radius * 2, radius * 2)
        box.center = (round(center.x), round(center.y))
        dashes = 18

        for i in range(dashes):
            start = 2 * math.pi * i / dashes
            pygame.draw.arc(
                layer, color, box, start, start + math.pi / dashes, 3)

    def _draw_name(self, surface: pygame.Surface, zone: Zone) -> None:
        label = self._text.render(
            self._zone_title(zone), self._label_size(), TEXT_BRIGHT, 2.0)
        center = self._centers[zone]
        top = center.y + self._zone_radius(zone) * 1.22
        surface.blit(label, label.get_rect(midtop=(center.x, top)))

    def _label_size(self) -> int:
        return max(15, min(26, round(self._radius * 0.36)))

    def _status_size(self) -> int:
        return max(12, round(self._label_size() * 0.68))

    def _clear_layer(self, size: tuple[int, int]) -> pygame.Surface:
        if self._layer is None or self._layer.get_size() != size:
            self._layer = pygame.Surface(size, pygame.SRCALPHA)

        self._layer.fill((0, 0, 0, 0))
        return self._layer

    def _usage_turn(self, frame: Frame) -> int:
        return frame.next if frame.animating else frame.base

    def _draw_active_links(
        self, layer: pygame.Surface, frame: Frame
    ) -> None:
        usage = self._replay.link_usage(self._usage_turn(frame))

        for link, geometry in self._links.items():
            busy = frame.animating and link in usage

            if busy:
                pygame.draw.polygon(
                    layer, (*self._ACTIVE, 70), geometry.corners(2))

            toward = self._directions.get(link)

            if toward is not None:
                self._draw_arrow(layer, geometry, link, toward, busy)

    def _draw_arrow(
        self, layer: pygame.Surface, geometry: _LinkGeometry,
        link: Connection, toward: Zone, busy: bool,
    ) -> None:
        if geometry.start.distance_to(geometry.end) < 24:
            return

        direction = geometry.direction
        if toward is not link.zone_b:
            direction = -direction

        side = pygame.Vector2(-direction.y, direction.x)
        size = max(5.0, geometry.width * 0.36)
        mid = geometry.middle
        tip = mid + direction * size * 1.1
        back = mid - direction * size * 0.9
        points = [tip, back + side * size * 0.62, back - side * size * 0.62]
        pygame.draw.polygon(
            layer, (*WHITE, 255 if busy else 150), points)

    def _draw_link_labels(
        self, surface: pygame.Surface, frame: Frame
    ) -> None:
        usage = self._replay.link_usage(self._usage_turn(frame))
        size = max(12, round(self._radius * 0.24))

        for link, geometry in self._links.items():
            if geometry.start.distance_to(geometry.end) < size * 5:
                continue

            used = usage.get(link, 0)

            if used == 0:
                continue

            color: Color = TEXT_DIM
            if used >= link.max_link_capacity:
                color = (255, 200, 96)
            elif used > 0:
                color = TEXT_BRIGHT

            direction = geometry.direction
            angle = -math.degrees(math.atan2(direction.y, direction.x))

            if angle > 90:
                angle -= 180
            elif angle < -90:
                angle += 180

            label = self._text.render_rotated(
                f"CAP: {used}/{link.max_link_capacity}", size, color,
                angle, True)
            length = geometry.start.distance_to(geometry.end)
            along = 0.3 if length > size * 9 else 0.5
            anchor = geometry.start + (geometry.end - geometry.start) * along
            spot = anchor + geometry.normal * (
                geometry.width / 2 + size * 0.9)
            surface.blit(label, label.get_rect(center=spot))

    def _status_text(self, zone: Zone, count: int) -> str:
        if zone.role == ZoneRole.START:
            return f"START · {count} DRONE{'' if count == 1 else 'S'}"

        if zone.role == ZoneRole.END:
            return f"GOAL · {count}/{self._graph.nb_drones} DELIVERED"

        if zone.zone_type == ZoneType.BLOCKED:
            return "BLOCKED"

        cap = f"CAP {count}/{zone.max_drones}"

        if zone.zone_type == ZoneType.NORMAL:
            return cap

        return f"{zone.zone_type.value.upper()} · {cap}"

    def _draw_zone_status(
        self, surface: pygame.Surface, frame: Frame
    ) -> None:
        occupants = self._replay.occupants(frame.shown)
        size = self._status_size()

        for zone in self._zones:
            if zone not in self._status_zones:
                continue

            count = len(occupants.get(zone, []))
            color = ColorTools.mix(
                self._palette.color_of(zone, frame.clock), WHITE, 0.45)
            text = self._text.render(
                self._status_text(zone, count), size, color, 1.4)
            center = self._centers[zone]
            top = (center.y + self._zone_radius(zone) * 1.22
                   + self._label_size() + 2)
            surface.blit(text, text.get_rect(midtop=(center.x, top)))

    def _slots(
        self, count: int, radius: float
    ) -> list[tuple[pygame.Vector2, float]]:
        count = min(count, self._SLOT_LIMIT)
        key = (count, round(radius))
        cached = self._slot_cache.get(key)

        if cached is not None:
            return cached

        slots: list[tuple[pygame.Vector2, float]] = []

        if count <= 1:
            slots = [(pygame.Vector2(0, 0), radius * 0.62)]
        elif count <= 6:
            size = radius * (0.5 if count <= 4 else 0.42)
            for i in range(count):
                angle = math.radians(-90 + 360 * i / count)
                slots.append((pygame.Vector2(
                    math.cos(angle), math.sin(angle)) * radius * 0.5, size))
        else:
            rings = 1
            while 1 + 3 * rings * (rings + 1) < count:
                rings += 1

            gap = radius * 0.82 / rings
            size = min(radius * 0.62, gap * 0.95)
            slots.append((pygame.Vector2(0, 0), size))

            for ring in range(1, rings + 1):
                for i in range(6 * ring):
                    angle = math.radians(-90 + 360 * i / (6 * ring))
                    slots.append((pygame.Vector2(
                        math.cos(angle), math.sin(angle)) * gap * ring, size))

        slots = slots[:count]
        self._slot_cache[key] = slots
        return slots

    def _poses_at(self, turn: int) -> dict[int, _Pose]:
        cached = self._poses.get(turn)

        if cached is not None:
            return cached

        poses: dict[int, _Pose] = {}

        for zone, ids in self._replay.occupants(turn).items():
            radius = self._zone_radius(zone)
            slots = self._slots(len(ids), radius)
            color = self._palette.color_of(zone)

            for index, drone_id in enumerate(ids):
                offset, size = slots[min(index, len(slots) - 1)]
                poses[drone_id] = _Pose(
                    self._centers[zone] + offset, size, False, color)

        for drone_id in range(1, self._graph.nb_drones + 1):
            state = self._replay.state(turn, drone_id)

            if state.destination is None:
                continue

            source, target = state.zone, state.destination
            poses[drone_id] = _Pose(
                (self._centers[source] + self._centers[target]) / 2,
                self._radius * 0.5, True,
                ColorTools.mix(self._palette.color_of(source),
                               self._palette.color_of(target), 0.5))

        self._poses[turn] = poses
        return poses

    def _draw_drones(self, surface: pygame.Surface, frame: Frame) -> None:
        before = self._poses_at(frame.base)
        after = self._poses_at(frame.next)
        resting: list[tuple[int, pygame.Vector2, float, Color]] = []
        moving: list[tuple[int, pygame.Vector2, float, Color]] = []

        for drone_id in range(1, self._graph.nb_drones + 1):
            a, b = before[drone_id], after[drone_id]
            ease = frame.progress
            pos = a.pos.lerp(b.pos, ease)
            size = a.size + (b.size - a.size) * ease
            color = ColorTools.mix(a.color, b.color, (ease - 0.35) / 0.3)
            old = self._replay.state(frame.base, drone_id)
            new = self._replay.state(frame.next, drone_id)
            flying = (frame.animating and old != new) or (
                not frame.animating and old.in_flight)

            if flying:
                moving.append((drone_id, pos, size, color))
            else:
                bob = math.sin(frame.clock * 2.2 + drone_id * 1.7)
                pos = pos + pygame.Vector2(0, bob * min(2.0, size * 0.05))
                resting.append((drone_id, pos, size, color))

        for drone_id, pos, size, color in resting:
            self._draw_drone(surface, drone_id, pos, size, color, False)

        for drone_id, pos, size, color in moving:
            self._draw_drone(surface, drone_id, pos, size, color, True)

    def _draw_drone(
        self, surface: pygame.Surface, drone_id: int,
        pos: pygame.Vector2, size: float, color: Color, moving: bool,
    ) -> None:
        tint = ColorTools.quantize(
            ColorTools.mix(color, WHITE, 0.2 if moving else 0.4))
        halo = self._assets.glow(
            ColorTools.quantize(color), round(size * (1.1 if moving else 0.8)),
            150 if moving else 90)
        surface.blit(halo, halo.get_rect(center=pos))

        name = "drone_moving" if moving else "drone"
        sprite = self._assets.tinted(name, tint, round(size))
        surface.blit(sprite, sprite.get_rect(center=pos))

        if (moving and size >= 15) or size >= 34:
            label = self._text.render(
                f"D{drone_id}", max(12, min(20, round(size * 0.42))),
                tint, 1.0)
            spot = (pos.x + size * 0.52 + 2, pos.y - size * 0.5)
            surface.blit(label, label.get_rect(midleft=spot))
