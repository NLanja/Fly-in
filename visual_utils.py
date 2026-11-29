import math
from pathlib import Path
import pygame

from graph import Zone, ZoneRole, ZoneType

Color = tuple[int, int, int]

WHITE: Color = (255, 255, 255)
TEXT_BRIGHT: Color = (214, 234, 246)
TEXT_DIM: Color = (122, 156, 180)


class VisualError(Exception):
    """Raised when the graphical interface cannot start."""


def mix(first: Color, second: Color, ratio: float) -> Color:
    ratio = max(0.0, min(1.0, ratio))
    return (
        round(first[0] + (second[0] - first[0]) * ratio),
        round(first[1] + (second[1] - first[1]) * ratio),
        round(first[2] + (second[2] - first[2]) * ratio),
    )


def scale_color(color: Color, factor: float) -> Color:
    return (
        max(0, min(255, round(color[0] * factor))),
        max(0, min(255, round(color[1] * factor))),
        max(0, min(255, round(color[2] * factor))),
    )


def quantize(color: Color, step: int = 12) -> Color:
    return (
        min(255, round(color[0] / step) * step),
        min(255, round(color[1] / step) * step),
        min(255, round(color[2] / step) * step),
    )


class ZonePalette:
    _BY_TYPE: dict[ZoneType, Color] = {
        ZoneType.NORMAL: (112, 168, 236),
        ZoneType.PRIORITY: (72, 212, 255),
        ZoneType.RESTRICTED: (236, 72, 72),
        ZoneType.BLOCKED: (104, 108, 120),
    }
    _START: Color = (60, 222, 112)
    _END: Color = (238, 70, 70)

    def color_of(self, zone: Zone) -> Color:
        color = self._parse(zone.color)

        if color is None:
            if zone.role == ZoneRole.START:
                color = self._START
            elif zone.role == ZoneRole.END:
                color = self._END
            else:
                color = self._BY_TYPE[zone.zone_type]

        if zone.zone_type == ZoneType.BLOCKED:
            return mix(color, (96, 100, 110), 0.6)

        return color

    @staticmethod
    def _parse(name: str | None) -> Color | None:
        if not name or name.lower() == "none":
            return None

        try:
            parsed = pygame.Color(name)
        except ValueError:
            return None

        return parsed.r, parsed.g, parsed.b


class TextRenderer:
    """Draws text with letter spacing and keeps the results in a cache."""

    _CACHE_LIMIT = 600

    def __init__(self) -> None:
        """Create an empty renderer."""
        self._fonts: dict[int, pygame.font.Font] = {}
        self._cache: dict[
            tuple[str, int, Color, float, int], pygame.Surface
        ] = {}
        self._rotated: dict[
            tuple[str, int, Color, int, bool], pygame.Surface
        ] = {}

    def render(
        self,
        text: str,
        size: int,
        color: Color,
        spacing: float = 1.5,
        alpha: int = 255,
    ) -> pygame.Surface:

        key = (text, size, color, spacing, alpha)
        cached = self._cache.get(key)

        if cached is not None:
            return cached

        if len(self._cache) > self._CACHE_LIMIT:
            self._cache.clear()

        font = self._font(size)
        glyphs = [font.render(ch, True, color) for ch in text]
        gap = size * 0.3
        advances = [
            max(g.get_width(), gap) if ch == " " else g.get_width()
            for ch, g in zip(text, glyphs)
        ]
        width = sum(a + spacing for a in advances)
        surface = pygame.Surface(
            (max(1, math.ceil(width)), font.get_height()), pygame.SRCALPHA)
        cursor = 0.0

        for glyph, advance in zip(glyphs, advances):
            surface.blit(glyph, (round(cursor), 0))
            cursor += advance + spacing

        if alpha < 255:
            surface.set_alpha(alpha)

        self._cache[key] = surface
        return surface

    def render_rotated(
        self, text: str, size: int, color: Color, angle: float,
        backdrop: bool = False,
    ) -> pygame.Surface:
        key = (text, size, color, round(angle), backdrop)
        cached = self._rotated.get(key)

        if cached is not None:
            return cached

        if len(self._rotated) > self._CACHE_LIMIT:
            self._rotated.clear()

        base = self.render(text, size, color, 1.0)

        if backdrop:
            pad = max(2, size // 4)
            box = pygame.Surface(
                (base.get_width() + 2 * pad, base.get_height() + pad),
                pygame.SRCALPHA)
            pygame.draw.rect(
                box, (6, 12, 26, 190), box.get_rect(),
                border_radius=box.get_height() // 2)
            box.blit(base, (pad, pad // 2))
            base = box

        surface = pygame.transform.rotate(base, key[3])
        self._rotated[key] = surface
        return surface

    def _font(self, size: int) -> pygame.font.Font:
        font = self._fonts.get(size)

        if font is None:
            font = pygame.font.Font(None, size)
            self._fonts[size] = font

        return font


class AssetLibrary:
    _CACHE_LIMIT = 500
    _FILES = {
        "planet": "planet.png",
        "drone": "drone.png",
        "drone_moving": "drone_moving.png"
    }
    _BACKGROUND = "background_light.webp"
    _BACKGROUND_WIDTH = 2560
    _VEIL = 105

    def __init__(self, directory: Path) -> None:
        self._originals: dict[str, pygame.Surface] = {}

        for name, filename in self._FILES.items():
            self._originals[name] = self._load(directory / filename, True)

        self._background = self._load_background(directory / self._BACKGROUND)
        self._tint_cache: dict[tuple[str, Color, int], pygame.Surface] = {}
        self._glow_cache: dict[tuple[Color, int, int], pygame.Surface] = {}
        self._cover_cache: dict[tuple[int, int], pygame.Surface] = {}

    def background(self, size: tuple[int, int]) -> pygame.Surface:
        cached = self._cover_cache.get(size)

        if cached is not None:
            return cached

        self._cover_cache.clear()
        width, height = size
        source_w, source_h = self._background.get_size()
        ratio = max(width / source_w, height / source_h)
        scaled = pygame.transform.smoothscale(
            self._background,
            (math.ceil(source_w * ratio), math.ceil(source_h * ratio)))
        cover = pygame.Surface(size)
        cover.blit(scaled, scaled.get_rect(center=(width // 2, height // 2)))
        veil = pygame.Surface(size, pygame.SRCALPHA)
        veil.fill((3, 6, 16, self._VEIL))
        cover.blit(veil, (0, 0))
        self._cover_cache[size] = cover
        return cover

    def tinted(self, name: str, color: Color, size: int) -> pygame.Surface:
        size = max(2, size)
        key = (name, color, size)
        cached = self._tint_cache.get(key)

        if cached is not None:
            return cached

        if len(self._tint_cache) > self._CACHE_LIMIT:
            self._tint_cache.clear()

        original = self._originals[name]
        ratio = original.get_width() / original.get_height()
        image = pygame.transform.smoothscale(
            original, (size, max(2, round(size / ratio))))
        image.fill((*color, 255), special_flags=pygame.BLEND_RGBA_MULT)
        self._tint_cache[key] = image
        return image

    def glow(
        self, color: Color, radius: int, strength: int = 120
    ) -> pygame.Surface:
        radius = max(4, round(radius / 3) * 3)
        key = (color, radius, strength)
        cached = self._glow_cache.get(key)

        if cached is not None:
            return cached

        if len(self._glow_cache) > self._CACHE_LIMIT:
            self._glow_cache.clear()

        surface = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
        steps = min(radius, 36)

        for i in range(steps, 0, -1):
            fade = (1 - i / steps) ** 2
            pygame.draw.circle(
                surface, (*color, round(strength * fade)),
                (radius, radius), radius * i / steps)
        self._glow_cache[key] = surface
        return surface

    @staticmethod
    def _load(path: Path, alpha: bool) -> pygame.Surface:
        try:
            image = pygame.image.load(str(path))
        except (FileNotFoundError, pygame.error) as exc:
            raise VisualError(f"Cannot load image '{path}': {exc}") from exc

        return image.convert_alpha() if alpha else image.convert()

    def _load_background(self, path: Path) -> pygame.Surface:
        image = self._load(path, False)
        width = min(self._BACKGROUND_WIDTH, image.get_width())
        height = round(image.get_height() * width / image.get_width())
        return pygame.transform.smoothscale(image, (width, height))


class Viewport:
    MIN_SCALE = 4.0
    MAX_SCALE = 900.0

    def __init__(self) -> None:
        """Create a camera looking at the origin."""
        self.scale = 100.0
        self.origin = pygame.Vector2(0, 0)

    def fit(
        self,
        zones: list[Zone],
        area: pygame.Rect,
    ) -> None:
        xs = [z.x for z in zones]
        ys = [z.y for z in zones]
        span_x = max(xs) - min(xs)
        span_y = max(ys) - min(ys)
        limits = []

        if span_x:
            limits.append(area.width / span_x)

        if span_y:
            limits.append(area.height / span_y)

        self.scale = min(limits) if limits else 100.0
        self.scale = max(self.MIN_SCALE, min(self.MAX_SCALE, self.scale))
        middle_x = (max(xs) + min(xs)) / 2
        middle_y = (max(ys) + min(ys)) / 2
        self.origin = pygame.Vector2(
            area.centerx - middle_x * self.scale,
            area.centery + middle_y * self.scale)

    def to_screen(self, x: float, y: float) -> pygame.Vector2:
        return pygame.Vector2(
            self.origin.x + x * self.scale,
            self.origin.y - y * self.scale)

    def zoom_at(self, anchor: pygame.Vector2, factor: float) -> None:
        new_scale = max(
            self.MIN_SCALE, min(self.MAX_SCALE, self.scale * factor))
        real = new_scale / self.scale
        self.origin = anchor - (anchor - self.origin) * real
        self.scale = new_scale

    def pan(self, delta: pygame.Vector2) -> None:
        """Move the camera.

        Args:
            delta: The shift in pixels.
        """
        self.origin += delta
