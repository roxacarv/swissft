"""Motor da ferramenta "Texto e Emojis": desenha texto, balões e emojis em cima de um vídeo.

Cada elemento vira um PNG transparente (Pillow) e o ffmpeg o cola no vídeo com o filtro `overlay`,
limitado ao trecho escolhido com `enable`. Assim emojis coloridos, contorno e balões funcionam sem
depender do `drawtext`, e a prévia da interface usa exatamente o mesmo desenho da renderização.

Nada aqui toca em Tkinter: pode rodar em threads de trabalho.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

from core.ffmpeg import H264_ARGS, MediaInfo, mp4_audio_args

KIND_TEXT, KIND_BALLOON, KIND_EMOJI, KIND_BAND = "texto", "balao", "emoji", "faixa"
KIND_LABELS = {KIND_TEXT: "Texto", KIND_BALLOON: "Balão", KIND_EMOJI: "Emoji", KIND_BAND: "Faixa"}
TAILS = ["Baixo", "Cima", "Esquerda", "Direita", "Sem ponta"]

# Fontes procuradas em cada sistema (a primeira que existir vence).
FONTS: dict[str, list[str]] = {
    "Sans negrito": [
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/Library/Fonts/Arial Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ],
    "Sans": [
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "/usr/share/fonts/TTF/DejaVuSans.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/Library/Fonts/Arial.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ],
    "Serifa negrito": [
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
        "/usr/share/fonts/TTF/DejaVuSerif-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf",
        "C:/Windows/Fonts/timesbd.ttf",
    ],
    "Impact": [
        "/usr/share/fonts/truetype/msttcorefonts/Impact.ttf",
        os.path.expanduser("~/.local/share/fonts/mscorefonts/Impact.TTF"),
        "/System/Library/Fonts/Supplemental/Impact.ttf",
        "C:/Windows/Fonts/impact.ttf",
    ],
}
DEFAULT_FONT = "Sans negrito"

# (arquivo, tamanho de bitmap): fontes de emoji em bitmap só rendem no tamanho nativo.
EMOJI_FONTS = [
    ("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf", 109),
    ("/usr/share/fonts/noto/NotoColorEmoji.ttf", 109),
    ("/usr/share/fonts/google-noto-color-emoji/NotoColorEmoji.ttf", 109),
    ("/usr/share/fonts/google-noto/NotoColorEmoji.ttf", 109),
    ("/System/Library/Fonts/Apple Color Emoji.ttc", 160),
    ("C:/Windows/Fonts/seguiemj.ttf", 109),
]

PICKER_EMOJIS = (
    "😀 😂 🥹 😍 😎 🤔 😱 😭 😡 🥳 😴 🤯 "
    "👍 👎 👏 🙏 💪 👀 👉 👈 ❤️ 💔 🔥 ✨ "
    "🎉 🎁 ⭐ 💯 ✅ ❌ ❗ ❓ 💡 💰 🚀 🏆 "
    "🐶 🐱 🍕 🍔 ☕ 🌎 ⚽ 🎵").split()


# --------------------------------------------------------------------------- #
# Modelo
# --------------------------------------------------------------------------- #
@dataclass
class Overlay:
    """Um elemento sobre o vídeo. A posição é o centro, em fração da tela final (0..1)."""
    kind: str = KIND_TEXT
    text: str = "Texto"
    cx: float = 0.5
    cy: float = 0.5
    size: int = 48              # altura da fonte, em pixels da tela final
    font: str = DEFAULT_FONT
    color: str = "#ffffff"      # cor do texto
    outline: bool = True        # contorno do texto (ou borda do balão)
    bg: str = "#ffffff"         # fundo do balão
    tail: str = "Baixo"         # ponta do balão
    start: float = 0.0
    end: float | None = None    # None = até o fim do vídeo
    scroll: bool = False        # letreiro: atravessa a tela da direita para a esquerda
    scroll_secs: float = 6.0    # tempo de uma travessia (repete enquanto o elemento estiver ativo)
    angle: float = 0.0          # rotação em graus, anti-horária, em torno do centro
    opacity: float = 1.0        # transparência do elemento inteiro (1 = opaco)
    bg_opacity: float = 0.6     # opacidade do fundo da faixa (o texto continua opaco)
    band_width: float = 1.0     # largura da faixa em fração da tela final (1 = de ponta a ponta)

    def render_key(self) -> tuple:
        """O que muda o desenho (a posição e o tempo não mudam)."""
        return (self.kind, self.text, self.size, self.font, self.color, self.outline, self.bg, self.tail,
                self.opacity, self.bg_opacity, self.band_width)

    def active_at(self, t: float) -> bool:
        return t >= self.start and (self.end is None or t <= self.end)


@dataclass
class Canvas:
    """Margens acrescentadas em volta do vídeo (a "resolução final" aumenta)."""
    left: int = 0
    top: int = 0
    right: int = 0
    bottom: int = 0
    color: str = "#000000"

    def size_for(self, info: MediaInfo) -> tuple[int, int]:
        """Tamanho final, sempre par (exigência do H.264/yuv420p)."""
        w = info.width + self.left + self.right
        h = info.height + self.top + self.bottom
        return w + w % 2, h + h % 2


def default_size(canvas_h: int, kind: str) -> int:
    return max(12, round(canvas_h * (0.14 if kind == KIND_EMOJI else 0.07)))


# --------------------------------------------------------------------------- #
# Fontes
# --------------------------------------------------------------------------- #
def available_fonts() -> list[str]:
    return [name for name, paths in FONTS.items() if any(os.path.isfile(p) for p in paths)] or [DEFAULT_FONT]


@lru_cache(maxsize=64)
def _load_font(name: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in FONTS.get(name, FONTS[DEFAULT_FONT]) + FONTS[DEFAULT_FONT]:
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default(size)


@lru_cache(maxsize=1)
def _emoji_font() -> tuple[ImageFont.FreeTypeFont, int] | None:
    for path, size in EMOJI_FONTS:
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size), size
            except OSError:
                continue
    return None


def emoji_available() -> bool:
    return _emoji_font() is not None


# --------------------------------------------------------------------------- #
# Texto com emojis
# --------------------------------------------------------------------------- #
_EMOJI_RANGES = ((0x1F000, 0x1FAFF), (0x2600, 0x27BF), (0x2B00, 0x2BFF), (0x2300, 0x23FF))
_EMOJI_SINGLES = {0x00A9, 0x00AE, 0x203C, 0x2049, 0x2122, 0x2139, 0x3030, 0x303D, 0x3297, 0x3299}
_JOINERS = {0xFE0F, 0x200D, *range(0x1F3FB, 0x1F400), 0x20E3}


def _is_emoji(ch: str) -> bool:
    cp = ord(ch)
    return cp in _EMOJI_SINGLES or any(lo <= cp <= hi for lo, hi in _EMOJI_RANGES)


def split_runs(line: str) -> list[tuple[str, bool]]:
    """Divide em trechos (texto, é_emoji). Sequências com ZWJ, tom de pele e bandeiras ficam juntas."""
    runs: list[tuple[str, bool]] = []
    i = 0
    while i < len(line):
        ch = line[i]
        if _is_emoji(ch) and emoji_available():
            j = i + 1
            while j < len(line) and (ord(line[j]) in _JOINERS or
                                     (ord(line[j - 1]) == 0x200D and _is_emoji(line[j])) or
                                     (0x1F1E6 <= ord(ch) <= 0x1F1FF and 0x1F1E6 <= ord(line[j]) <= 0x1F1FF
                                      and j == i + 1)):
                j += 1
            runs.append((line[i:j], True))
            i = j
        else:
            if runs and not runs[-1][1]:
                runs[-1] = (runs[-1][0] + ch, False)
            else:
                runs.append((ch, False))
            i += 1
    return runs


@lru_cache(maxsize=256)
def _emoji_cell(cluster: str) -> Image.Image:
    """Imagem do emoji numa célula de proporção fixa (ascendente + descendente da fonte)."""
    font, _ = _emoji_font()  # type: ignore[misc]
    ascent, descent = font.getmetrics()
    width = max(1, int(font.getlength(cluster)))
    img = Image.new("RGBA", (width + 16, ascent + descent + 16), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((8, 8), cluster, font=font, embedded_color=True)
    return img.crop((8, 8, 8 + width, 8 + ascent + descent))


def _contrast(hex_color: str) -> str:
    r, g, b = (int(hex_color.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    return "#000000" if (0.299 * r + 0.587 * g + 0.114 * b) > 140 else "#ffffff"


def _render_text(ov: Overlay) -> Image.Image:
    size = max(4, ov.size)
    font = _load_font(ov.font, size)
    stroke = max(1, size // 14) if ov.outline else 0
    stroke_color = _contrast(ov.color)
    emoji_h = int(size * 1.2)
    line_h = int(size * 1.3)
    pad = stroke + 2

    lines = [split_runs(line) for line in (ov.text or " ").split("\n")]
    pieces: list[list[tuple[str, bool, float]]] = []  # por linha: (conteúdo, é_emoji, largura)
    for runs in lines:
        row = []
        for content, is_emoji in runs:
            if is_emoji:
                cell = _emoji_cell(content)
                row.append((content, True, cell.width * emoji_h / cell.height))
            else:
                row.append((content, False, font.getlength(content)))
        pieces.append(row)

    widths = [sum(w for *_, w in row) for row in pieces]
    img = Image.new("RGBA", (int(max(widths) + 2 * pad) + 1, line_h * len(pieces) + 2 * pad), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    for n, row in enumerate(pieces):
        x = pad + (max(widths) - widths[n]) / 2  # centraliza cada linha
        baseline = pad + n * line_h + int(size * 1.02)
        for content, is_emoji, width in row:
            if is_emoji:
                cell = _emoji_cell(content).resize((max(1, round(width)), emoji_h), Image.Resampling.LANCZOS)
                img.alpha_composite(cell, (round(x), baseline - int(size * 0.98)))
            elif content.strip():
                draw.text((x, baseline), content, font=font, fill=ov.color, anchor="ls",
                          stroke_width=stroke, stroke_fill=stroke_color)
            x += width
    return img


# --------------------------------------------------------------------------- #
# Balão
# --------------------------------------------------------------------------- #
def _tail_points(side: str, box: tuple[int, int, int, int], length: int) -> list[tuple[float, float]]:
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    if side == "Baixo":
        return [(x0 + w * 0.30, y1 - 2), (x0 + w * 0.50, y1 - 2), (x0 + w * 0.22, y1 + length)]
    if side == "Cima":
        return [(x0 + w * 0.30, y0 + 2), (x0 + w * 0.50, y0 + 2), (x0 + w * 0.22, y0 - length)]
    if side == "Esquerda":
        return [(x0 + 2, y0 + h * 0.30), (x0 + 2, y0 + h * 0.50), (x0 - length, y0 + h * 0.22)]
    return [(x1 - 2, y0 + h * 0.30), (x1 - 2, y0 + h * 0.50), (x1 + length, y0 + h * 0.22)]


def _render_balloon(ov: Overlay) -> Image.Image:
    text = _render_text(ov)
    size = max(4, ov.size)
    border = max(2, size // 16) if ov.outline else 0
    pad_x, pad_y = int(size * 0.6), int(size * 0.35)
    tail_len = int(size * 0.7) if ov.tail in TAILS[:4] else 0
    margin = border + 2
    left = margin + (tail_len if ov.tail == "Esquerda" else 0)
    top = margin + (tail_len if ov.tail == "Cima" else 0)
    right = margin + (tail_len if ov.tail == "Direita" else 0)
    bottom = margin + (tail_len if ov.tail == "Baixo" else 0)

    box_w, box_h = text.width + 2 * pad_x, text.height + 2 * pad_y
    img = Image.new("RGBA", (left + box_w + right, top + box_h + bottom), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    box = (left, top, left + box_w, top + box_h)
    radius = min(int(size * 0.7), box_h // 2)
    outline = "#000000"

    tail = _tail_points(ov.tail, box, tail_len) if tail_len else None
    if border:  # 1ª passada: silhueta na cor da borda, ligeiramente maior
        draw.rounded_rectangle((box[0] - border, box[1] - border, box[2] + border, box[3] + border),
                               radius + border, fill=outline)
        if tail:
            draw.polygon(tail, fill=outline)
            draw.line([*tail, tail[0]], fill=outline, width=border * 2, joint="curve")
    draw.rounded_rectangle(box, radius, fill=ov.bg)  # 2ª passada: miolo (esconde a emenda da ponta)
    if tail:
        draw.polygon(tail, fill=ov.bg)
    img.alpha_composite(text, (left + pad_x, top + pad_y))
    return img


def _render_band(ov: Overlay, canvas_w: int | None) -> Image.Image:
    """Faixa de fundo translúcido com o texto centralizado, em geral de ponta a ponta."""
    text = _render_text(ov)
    size = max(4, ov.size)
    pad_x, pad_y = int(size * 0.6), int(size * 0.35)
    width = text.width + 2 * pad_x
    if canvas_w:
        width = max(width, round(canvas_w * ov.band_width))
    r, g, b = (int(ov.bg.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    img = Image.new("RGBA", (width, text.height + 2 * pad_y), (r, g, b, round(255 * ov.bg_opacity)))
    img.alpha_composite(text, ((width - text.width) // 2, pad_y))
    return img


def render_base(ov: Overlay, canvas_w: int | None = None) -> Image.Image:
    """Desenho do elemento sem rotação (o `angle` não entra).

    `canvas_w` (largura da tela final) só importa para a faixa, cuja largura é uma fração dela.
    """
    if ov.kind == KIND_BALLOON:
        img = _render_balloon(ov)
    elif ov.kind == KIND_BAND:
        img = _render_band(ov, canvas_w)
    else:
        img = _render_text(ov)
    if ov.opacity < 1:
        img.putalpha(img.getchannel("A").point(lambda a: round(a * max(0.0, ov.opacity))))
    return img


def rotate_image(img: Image.Image, angle: float) -> Image.Image:
    """Gira em torno do centro, ampliando a imagem para nada ser cortado."""
    if round(angle, 2) % 360 == 0:
        return img
    return img.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)


def render_overlay(ov: Overlay, canvas_w: int | None = None) -> Image.Image:
    """PNG (RGBA) do elemento, no tamanho em que entra na tela final (já girado)."""
    return rotate_image(render_base(ov, canvas_w), ov.angle)


# --------------------------------------------------------------------------- #
# Posição e ffmpeg
# --------------------------------------------------------------------------- #
SNAP_DISTANCE = 8  # em pixels da tela


def snap_axis(center: float, half: float, targets, threshold: float):
    """Ímã em um eixo: se a borda de trás, o meio ou a borda da frente do elemento (centro `center`,
    meia extensão `half`) estiver a `threshold` ou menos de algum alvo, devolve (novo centro, linha alvo).
    Usa a posição bruta do mouse: quem arrasta além do limite passa direto. Sem ímã devolve None."""
    best = None  # (distância, deslocamento, alvo)
    for target in targets:
        for feature in (center - half, center, center + half):
            d = target - feature
            if abs(d) <= threshold and (best is None or abs(d) < best[0]):
                best = (abs(d), d, target)
    return None if best is None else (center + best[1], best[2])


def overlay_x(ov: Overlay, img_w: int, canvas_w: int, t: float | None = None) -> float:
    """Posição X (canto esquerdo) do elemento; num letreiro depende do instante `t`."""
    if ov.scroll and t is not None and ov.active_at(t):
        period = max(0.1, ov.scroll_secs)
        return canvas_w - ((t - ov.start) % period) / period * (canvas_w + img_w)
    return ov.cx * canvas_w - img_w / 2


def overlay_y(ov: Overlay, img_h: int, canvas_h: int) -> float:
    return ov.cy * canvas_h - img_h / 2


def _num(value: float) -> str:
    return f"{value:.3f}".rstrip("0").rstrip(".") or "0"


def build_args(info: MediaInfo, canvas: Canvas, overlays: list[Overlay], tmpdir: str, out: str) -> list[str]:
    """Argumentos do ffmpeg (sem `ffmpeg -y`). Grava os PNGs dos elementos em `tmpdir`.

    O último argumento é o arquivo de saída, como o `Job.ffmpeg` espera.
    """
    cw, ch = canvas.size_for(info)
    color = "0x" + canvas.color.lstrip("#")
    inputs = ["-i", info.path]
    graph = [f"[0:v]pad={cw}:{ch}:{canvas.left}:{canvas.top}:color={color}[b0]"]

    n = 0
    for ov in overlays:
        if not ov.text.strip():
            continue
        n += 1
        png = os.path.join(tmpdir, f"overlay{n}.png")
        img = render_overlay(ov, cw)
        img.save(png)
        inputs += ["-i", png]

        y = round(overlay_y(ov, img.height, ch))
        if ov.scroll:
            period = _num(max(0.1, ov.scroll_secs))
            x = f"W-mod(t-{_num(ov.start)},{period})*(W+w)/{period}"
        else:
            x = str(round(overlay_x(ov, img.width, cw)))
        opts = f"x='{x}':y={y}"
        if ov.end is not None:
            opts += f":enable='between(t,{_num(ov.start)},{_num(ov.end)})'"
        elif ov.start > 0:
            opts += f":enable='gte(t,{_num(ov.start)})'"
        graph.append(f"[b{n - 1}][{n}:v]overlay={opts}[b{n}]")

    return [*inputs, "-filter_complex", ";".join(graph), "-map", f"[b{n}]", "-map", "0:a?",
            *H264_ARGS, *mp4_audio_args(info), "-movflags", "+faststart", out]
