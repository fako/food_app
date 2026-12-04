"""
Frontend asset tasks. Run them as `invoke web.build-tailwind` from the home directory.
"""
import shutil
import subprocess
from pathlib import Path

from invoke import Context, Exit, task


BASE_DIR = Path(__file__).resolve().parent.parent
TAILWIND_INPUT = Path("common", "tailwind", "input.css")
TAILWIND_OUTPUT = Path("common", "static", "css", "app.css")


@task(help={
    "is_server": "Called by the development server on reload: build unminified and without console noise",
    "watch": "Keep running and rebuild whenever a template changes",
})
def build_tailwind(ctx: Context, is_server: bool = False, watch: bool = False) -> None:
    """
    Compile the Tailwind stylesheet from the classes used in the .htmx templates and app.js.
    """
    command = ["npx", "--no-install", "@tailwindcss/cli", "-i", str(TAILWIND_INPUT), "-o", str(TAILWIND_OUTPUT)]
    if not is_server:
        command.append("--minify")
    if watch:
        command.append("--watch")
    with ctx.cd(str(BASE_DIR)):
        result = ctx.run(" ".join(command), warn=True, hide=is_server, pty=False)
    if result is None or not result.ok:
        stderr = result.stderr if result is not None else ""
        raise Exit(f"Tailwind build failed. Did you run `npm ci`?\n{stderr}")


ICONS_DIR = Path("common", "static", "icons")
ICON_SIZE = 512
ICON_GRADIENT = ("#10b981", "#047857")  # brand-500 at the top left to brand-700 at the bottom right
ICON_CORNER_RADIUS = 112  # of 512, for the rounded square: the favicon, the regular app icon and the login page
ICON_GLYPH = "diary"
ICON_GLYPH_CENTER = (12, 12.021)  # middle of the glyph in its 24 by 24 box
ICON_GLYPH_STROKE = 1.9


def icon_glyph_transform(scale: float) -> tuple[float, float]:
    half = ICON_SIZE / 2
    return round(half - ICON_GLYPH_CENTER[0] * scale, 2), round(half - ICON_GLYPH_CENTER[1] * scale, 2)


@task
def build_icons(ctx: Context) -> None:
    """
    Draw the favicon and app icons from the diary glyph. Needs ImageMagick. The results are committed, so
    installations do not need it.
    """
    from common.icons import ICON_PATHS

    if not shutil.which("magick"):
        raise Exit("ImageMagick's `magick` command is needed to draw the icons")
    path = ICON_PATHS[ICON_GLYPH]
    icons_dir = BASE_DIR / ICONS_DIR
    icons_dir.mkdir(parents=True, exist_ok=True)

    # The rounded icon as SVG, which browsers draw themselves: icon.svg for the login page logo,
    # favicon.svg for browser tabs. The PNGs below are drawn by ImageMagick, whose SVG support is too limited.
    def write_svg(target: Path, scale: float, stroke: float = ICON_GLYPH_STROKE) -> None:
        x, y = icon_glyph_transform(scale)
        target.write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {ICON_SIZE} {ICON_SIZE}">\n'
            f'  <defs>\n'
            f'    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">\n'
            f'      <stop offset="0" stop-color="{ICON_GRADIENT[0]}"/>\n'
            f'      <stop offset="1" stop-color="{ICON_GRADIENT[1]}"/>\n'
            f'    </linearGradient>\n'
            f'  </defs>\n'
            f'  <rect width="{ICON_SIZE}" height="{ICON_SIZE}" rx="{ICON_CORNER_RADIUS}" fill="url(#bg)"/>\n'
            f'  <path transform="translate({x} {y}) scale({scale})" fill="none" stroke="#fff"'
            f' stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round" d="{path}"/>\n'
            f'</svg>\n'
        )

    rounded_scale = 17
    # Tab sized favicons get a bigger and bolder glyph, else its lines blur away at 16 pixels
    favicon_scale, favicon_stroke = 18.5, 2.6
    write_svg(icons_dir / "icon.svg", rounded_scale)
    write_svg(icons_dir / "favicon.svg", favicon_scale, favicon_stroke)

    def draw(target: Path, scale: float, rounded: bool, sizes: list[int], stroke: float = ICON_GLYPH_STROKE) -> None:
        x, y = icon_glyph_transform(scale)
        command = [
            "magick", "-size", f"{ICON_SIZE}x{ICON_SIZE}", "-define", "gradient:direction=SouthEast",
            f"gradient:{ICON_GRADIENT[0]}-{ICON_GRADIENT[1]}",
            "-fill", "none", "-stroke", "white", "-strokewidth", str(stroke),
            "-draw", f"stroke-linecap round stroke-linejoin round translate {x},{y} scale {scale},{scale} path '{path}'",
        ]
        if rounded:
            corner = f"{ICON_CORNER_RADIUS},{ICON_CORNER_RADIUS}"
            command += [
                "(", "-size", f"{ICON_SIZE}x{ICON_SIZE}", "xc:none", "-fill", "white",
                "-draw", f"roundrectangle 0,0 {ICON_SIZE - 1},{ICON_SIZE - 1} {corner}", ")",
                "-compose", "DstIn", "-composite",
            ]
        else:
            command += ["-alpha", "off"]  # iOS shows transparency in a home screen icon as black
        if target.suffix == ".ico":
            command += ["-define", f"icon:auto-resize={','.join(str(size) for size in sizes)}"]
        else:
            command += ["-resize", f"{sizes[0]}x{sizes[0]}"]
        command += ["-depth", "8", "-strip", str(target)]
        subprocess.run(command, check=True)

    # Regular icons keep their rounded corners. Maskable icons fill the square and keep the glyph inside the
    # middle circle, because Android crops them to the launcher's shape. iOS rounds the corners itself.
    draw(icons_dir / "favicon.ico", favicon_scale, rounded=True, sizes=[16, 32, 48], stroke=favicon_stroke)
    draw(icons_dir / "icon-192.png", rounded_scale, rounded=True, sizes=[192])
    draw(icons_dir / "icon-512.png", rounded_scale, rounded=True, sizes=[512])
    draw(icons_dir / "icon-maskable-192.png", 11, rounded=False, sizes=[192])
    draw(icons_dir / "icon-maskable-512.png", 11, rounded=False, sizes=[512])
    draw(icons_dir / "apple-touch-icon.png", 15, rounded=False, sizes=[180])
