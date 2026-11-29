"""
Frontend asset tasks. Run them as `invoke web.build-tailwind` from the home directory.
"""
from pathlib import Path

from invoke import Context, Exit, task


BASE_DIR = Path(__file__).resolve().parent.parent
TAILWIND_INPUT = Path("common", "static", "css", "input.css")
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
