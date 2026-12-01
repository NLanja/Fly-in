"""Graphical interface that replays a simulation in a window.

The window shows the network of zones, the connections with their live
capacity, and the drones flying from turn to turn. The user can pause,
change the speed, step through the turns, zoom and move the camera.
"""


import math
import time
from pathlib import Path

import pygame

from graph import Graph
from visual_utils import (
    TEXT_BRIGHT, TEXT_DIM, WHITE, AssetLibrary, VisualError,
    TextRenderer,
)
from replay import Replay
from scene import Frame, SceneRenderer


class Playback:
    """Controls the time of the replay: play, pause, speed and steps.

    Attributes:
        position: The current time, in turns (1.5 is halfway through
            turn 2).
        playing: Whether time is running.
        total: The number of turns of the simulation.
    """

    SPEEDS = (0.25, 0.5, 1.0, 2.0, 4.0, 8.0)
    SECONDS_PER_TURN = 1.0

    def __init__(self, total: int) -> None:
        """Create a playback that starts running.

        Args:
            total: The number of turns of the simulation.
        """
        self.total = total
        self.position = 0.0
        self.playing = total > 0
        self._speed_index = self.SPEEDS.index(1.0)
        self._stop_at: float | None = None

    @property
    def speed(self) -> float:
        """Return the speed multiplier.

        Returns:
            One of the values of ``SPEEDS``.
        """
        return self.SPEEDS[self._speed_index]

    @property
    def finished(self) -> bool:
        """Tell whether the last turn has been played.

        Returns:
            True if the replay reached its end.
        """
        return self.position >= self.total

    def update(self, seconds: float) -> None:
        """Let time pass.

        Args:
            seconds: The real time elapsed since the last call.
        """
        if not self.playing:
            return

        self.position += seconds * self.speed / self.SECONDS_PER_TURN

        if self._stop_at is not None and self.position >= self._stop_at:
            self.position = self._stop_at
            self._stop_at = None
            self.playing = False

        if self.position >= self.total:
            self.position = float(self.total)
            self.playing = False

    def toggle(self) -> None:
        """Pause or resume, restarting if the replay is over."""
        if self.finished:
            self.restart()
        else:
            self.playing = not self.playing
            self._stop_at = None

    def restart(self) -> None:
        """Go back to the beginning and play."""
        self.position = 0.0
        self._stop_at = None
        self.playing = self.total > 0

    def step_forward(self) -> None:
        """Play exactly one turn, then pause."""
        if self.finished:
            return

        self._stop_at = float(math.floor(self.position) + 1)
        self.playing = True

    def step_back(self) -> None:
        """Jump to the previous turn and pause."""
        self.playing = False
        self._stop_at = None
        self.position = float(max(0, math.ceil(self.position - 1e-9) - 1))

    def faster(self) -> None:
        """Select the next higher speed."""
        self._speed_index = min(self._speed_index + 1, len(self.SPEEDS) - 1)

    def slower(self) -> None:
        """Select the next lower speed."""
        self._speed_index = max(self._speed_index - 1, 0)

    def cycle_speed(self) -> None:
        """Select the next speed, going back to the slowest at the end."""
        self._speed_index = (self._speed_index + 1) % len(self.SPEEDS)

    def frame(self, clock: float) -> Frame:
        """Describe the instant to draw.

        Args:
            clock: Seconds since the window opened.

        Returns:
            The frame, with a smoothed progress between two turns.
        """
        base = min(int(math.floor(self.position)), self.total)
        raw = 0.0 if base >= self.total else self.position - base
        eased = raw * raw * (3 - 2 * raw)
        return Frame(base, eased, clock, self.total)


class Hud:
    """Texts and buttons drawn above the scene."""

    _MARGIN = 26
    _FILLS: dict[int, tuple[int, int, int, int]] = {
        0: (6, 12, 26, 150), 1: (10, 22, 42, 205), 2: (36, 84, 122, 230),
    }
    _EDGES: dict[int, tuple[int, int, int, int]] = {
        0: (130, 180, 220, 70), 1: (130, 180, 220, 120),
        2: (190, 230, 255, 230),
    }
    _ACCENT = (110, 200, 255)
    _HINT = (120, 155, 185)
    _HINT_FULL = (
        "SPACE: PLAY/PAUSE   LEFT/RIGHT: STEP   UP/DOWN: SPEED   "
        "WHEEL: ZOOM   DRAG: MOVE   F: FIT   R: RESTART   ESC: QUIT")
    _HINT_SHORT = "SPACE: PLAY/PAUSE   LEFT/RIGHT: STEP   F: FIT   ESC: QUIT"

    def __init__(self, text: TextRenderer, replay: Replay, title: str) -> None:
        """Prepare the heads-up display.

        Args:
            text: The text renderer.
            replay: The timeline of the simulation.
            title: The name of the map.
        """
        self._text = text
        self._replay = replay
        self._title = title
        self._buttons: dict[str, pygame.Rect] = {}
        self._boxes: dict[tuple[int, int, int], pygame.Surface] = {}

    def hit(self, pos: tuple[int, int]) -> str | None:
        """Find the button under the cursor.

        Args:
            pos: The cursor position.

        Returns:
            ``speed``, ``play`` or ``restart``, or None.
        """
        for name, rect in self._buttons.items():
            if rect.collidepoint(pos):
                return name

        return None

    def draw(
        self, surface: pygame.Surface, frame: Frame, playback: Playback,
        hover: str | None,
    ) -> None:
        """Draw every text of the interface.

        Args:
            surface: The surface to draw on.
            frame: The current frame.
            playback: The playback state.
            hover: The button under the cursor, if any.
        """
        width, height = surface.get_size()
        scale = max(0.7, min(1.2, width / 1376))
        shown = frame.shown
        total = self._replay.nb_drones
        delivered = self._replay.delivered(shown)
        edge = round(self._MARGIN * scale)
        pad = round(10 * scale)

        self._draw_counters(
            surface, shown, delivered, total, round(27 * scale), edge, pad)
        self._draw_stats(surface, shown, round(19 * scale), edge, pad)
        row_top = self._draw_controls(
            surface, playback, hover, scale, edge)

        if frame.shown == frame.last and not frame.animating:
            banner = (f"ALL DRONES DELIVERED IN {frame.last} TURNS"
                      if delivered == total else "SIMULATION ENDED")
            text = self._text.render(
                banner, round(27 * scale), (140, 240, 170), 3.0)
            rect = text.get_rect(
                midbottom=(width // 2, row_top - round(14 * scale)))
            self._panel(surface, rect.inflate(4 * pad, 2 * pad))
            surface.blit(text, rect)

    def _box(self, size: tuple[int, int], style: int) -> pygame.Surface:
        key = (size[0], size[1], style)
        cached = self._boxes.get(key)

        if cached is not None:
            return cached

        if len(self._boxes) > 64:
            self._boxes.clear()

        box = pygame.Surface(size, pygame.SRCALPHA)
        rect = box.get_rect()
        radius = min(12, rect.height // 2)
        pygame.draw.rect(box, self._FILLS[style], rect, border_radius=radius)
        pygame.draw.rect(
            box, self._EDGES[style], rect, 1, border_radius=radius)
        self._boxes[key] = box
        return box

    def _panel(self, surface: pygame.Surface, rect: pygame.Rect) -> None:
        surface.blit(self._box(rect.size, 0), rect)

    def _draw_counters(
        self, surface: pygame.Surface, shown: int, delivered: int,
        total: int, size: int, edge: int, pad: int,
    ) -> None:
        lines = [f"SIMULATION TURN: {shown}",
                 f"DRONES DELIVERED: {delivered}/{total}"]
        images = [self._text.render(t, size, TEXT_BRIGHT, 2.0) for t in lines]
        step = round(size * 1.25)
        width = max(image.get_width() for image in images)
        panel = pygame.Rect(
            0, 0, width + 2 * pad, step + images[1].get_height() + 2 * pad)
        panel.topright = (surface.get_width() - edge + pad, edge - pad)
        self._panel(surface, panel)

        for index, image in enumerate(images):
            surface.blit(image, image.get_rect(
                topright=(surface.get_width() - edge, edge + index * step)))

    def _draw_stats(
        self, surface: pygame.Surface, shown: int, size: int, edge: int,
        pad: int,
    ) -> None:
        lines = [
            f"MAP: {self._title.upper()}",
            f"MOVES THIS TURN: {self._replay.moves(shown)}",
            f"TOTAL TURNS: {self._replay.total_turns}",
            f"AVG TURNS / DRONE: {self._replay.average_turns():.1f}",
        ]
        images = [self._text.render(t, size, TEXT_DIM, 1.6) for t in lines]
        step = round(size * 1.3)
        width = max(image.get_width() for image in images)
        height = step * (len(images) - 1) + images[-1].get_height()
        self._panel(surface, pygame.Rect(
            edge - pad, edge - pad, width + 2 * pad, height + 2 * pad))

        for index, image in enumerate(images):
            surface.blit(image, (edge, edge + index * step))

    def _draw_controls(
        self, surface: pygame.Surface, playback: Playback,
        hover: str | None, scale: float, edge: int,
    ) -> int:
        width, height = surface.get_size()
        size = max(13, round(21 * scale))
        pad_x, pad_y = round(14 * scale), round(7 * scale)
        hint_size = max(11, round(14 * scale))
        hint_top = height - round(18 * scale) - hint_size
        labels = [
            ("restart", "RESTART"),
            ("play", self._play_label(playback)),
            ("speed", f"SPEED: {playback.speed:g}x"),
        ]
        images = [
            (name, self._text.render(
                label, size, WHITE if hover == name else TEXT_BRIGHT, 1.5))
            for name, label in labels
        ]
        button_height = images[0][1].get_height() + 2 * pad_y
        row_top = hint_top - round(8 * scale) - button_height
        right = width - edge
        self._buttons.clear()

        for name, image in reversed(images):
            rect = pygame.Rect(
                0, row_top, image.get_width() + 2 * pad_x, button_height)
            rect.right = right
            right = rect.left - round(10 * scale)
            surface.blit(
                self._box(rect.size, 2 if hover == name else 1), rect)
            surface.blit(image, image.get_rect(center=rect.center))
            self._buttons[name] = rect

        hint = self._HINT_FULL

        if self._text.render(hint, hint_size, self._HINT, 1.0).get_width() \
                > width - 2 * edge:
            hint = self._HINT_SHORT

        surface.blit(
            self._text.render(hint, hint_size, self._HINT, 1.0),
            (edge, hint_top))
        return row_top

    @staticmethod
    def _play_label(playback: Playback) -> str:
        """Choose the text of the play button.

        Args:
            playback: The playback state.

        Returns:
            ``PAUSE`` while playing, ``REPLAY`` at the end, else ``PLAY``.
        """
        if playback.playing:
            return "PAUSE"

        return "REPLAY" if playback.finished else "PLAY"


class Visualizer:
    """Window that replays a simulation.

    Attributes:
        playback: The time controls of the replay.
    """

    DEFAULT_SIZE = (1376, 768)
    FPS = 60

    def __init__(
        self, graph: Graph, replay: Replay, title: str = "",
        assets_dir: Path | None = None,
    ) -> None:
        """Prepare the interface without opening the window.

        Args:
            graph: The simulated map.
            replay: The timeline of the simulation.
            title: The name of the map, shown in the window.
            assets_dir: The folder holding the images. Defaults to the
                ``assets`` folder next to this file.
        """
        self._graph = graph
        self._replay = replay
        self._title = title
        self._assets_dir = assets_dir or Path(__file__).parent / "assets"
        self.playback = Playback(replay.total_turns)
        self._screen: pygame.Surface | None = None
        self._scene: SceneRenderer | None = None
        self._hud: Hud | None = None
        self._dragging = False
        self._hand = False
        self._started = time.monotonic()

    def run(self) -> None:
        """Open the window and run until the user closes it.

        Raises:
            VisualError: If the window or the images cannot be loaded.
        """
        self._open(self.DEFAULT_SIZE, pygame.RESIZABLE)
        clock = pygame.time.Clock()
        running = True

        try:
            while running:
                seconds = clock.tick(self.FPS) / 1000
                running = all(self._handle(e) for e in pygame.event.get())
                self.playback.update(seconds)
                self._draw()
                pygame.display.flip()
        finally:
            pygame.quit()

    def render_frame(
        self, position: float, size: tuple[int, int] | None = None
    ) -> pygame.Surface:
        """Draw the interface at a given time, without running the loop.

        This is used to produce screenshots and to test the rendering.

        Args:
            position: The time in turns (2.5 is halfway through turn 3).
            size: The window size, the default size if omitted.

        Returns:
            The surface holding the drawn frame.

        Raises:
            VisualError: If the images cannot be loaded.
        """
        if self._screen is None:
            self._open(size or self.DEFAULT_SIZE, 0)

        self.playback.position = position
        self._draw()
        assert self._screen is not None
        return self._screen

    def _open(self, size: tuple[int, int], flags: int) -> None:
        """Create the window and everything that needs it.

        Args:
            size: The window size in pixels.
            flags: The pygame display flags.

        Raises:
            VisualError: If pygame or the images fail.
        """
        try:
            pygame.display.init()
            pygame.font.init()
            pygame.display.set_icon(pygame.Surface((32, 32), pygame.SRCALPHA))
            self._screen = pygame.display.set_mode(size, flags)
            pygame.display.set_caption(f"Fly-in - {self._title}")
            assets = AssetLibrary(self._assets_dir)
        except pygame.error as exc:
            raise VisualError(f"Cannot open the window: {exc}") from exc

        text = TextRenderer()
        self._scene = SceneRenderer(self._graph, self._replay, assets, text)
        self._scene.fit(size)
        self._hud = Hud(text, self._replay, self._title)

    def _draw(self) -> None:
        """Draw the scene and the interface on the window."""
        assert self._screen and self._scene and self._hud
        frame = self.playback.frame(time.monotonic() - self._started)
        self._scene.draw(self._screen, frame)
        hover = self._hud.hit(pygame.mouse.get_pos())
        self._update_cursor(hover is not None)
        self._hud.draw(self._screen, frame, self.playback, hover)

    def _update_cursor(self, hand: bool) -> None:
        if hand == self._hand:
            return

        self._hand = hand

        try:
            pygame.mouse.set_cursor(
                pygame.SYSTEM_CURSOR_HAND if hand
                else pygame.SYSTEM_CURSOR_ARROW)
        except pygame.error:
            pass

    def _handle(self, event: pygame.event.Event) -> bool:
        """React to one event.

        Args:
            event: The event to handle.

        Returns:
            False if the window must close, True otherwise.
        """
        assert self._scene and self._hud

        if event.type == pygame.QUIT:
            return False

        if event.type == pygame.KEYDOWN:
            return self._on_key(int(event.key))

        if event.type == pygame.VIDEORESIZE:
            self._scene.fit((int(event.w), int(event.h)))
        elif event.type == pygame.MOUSEWHEEL:
            anchor = pygame.Vector2(pygame.mouse.get_pos())
            self._scene.viewport.zoom_at(anchor, 1.12 ** int(event.y))
            self._scene.refresh()
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self._on_click((int(event.pos[0]), int(event.pos[1])))
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self._dragging = False
        elif event.type == pygame.MOUSEMOTION and self._dragging:
            self._scene.viewport.pan(pygame.Vector2(event.rel))
            self._scene.refresh()

        return True

    def _on_key(self, key: int) -> bool:
        """React to a key press.

        Args:
            key: The pygame key code.

        Returns:
            False if the window must close, True otherwise.
        """
        assert self._scene
        play = self.playback

        if key in (pygame.K_ESCAPE, pygame.K_q):
            return False

        if key == pygame.K_SPACE:
            play.toggle()
        elif key == pygame.K_RIGHT:
            play.step_forward()
        elif key == pygame.K_LEFT:
            play.step_back()
        elif key in (pygame.K_UP, pygame.K_PLUS, pygame.K_EQUALS,
                     pygame.K_KP_PLUS):
            play.faster()
        elif key in (pygame.K_DOWN, pygame.K_MINUS, pygame.K_KP_MINUS):
            play.slower()
        elif key == pygame.K_r:
            play.restart()
        elif key == pygame.K_f:
            self._scene.fit(pygame.display.get_window_size())

        return True

    def _on_click(self, pos: tuple[int, int]) -> None:
        """React to a left click: press a button or start moving.

        Args:
            pos: The cursor position.
        """
        assert self._hud
        button = self._hud.hit(pos)

        if button == "speed":
            self.playback.cycle_speed()
        elif button == "play":
            self.playback.toggle()
        elif button == "restart":
            self.playback.restart()
        else:
            self._dragging = True
