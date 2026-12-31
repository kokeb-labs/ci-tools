"""``kokeb-docs``: the documentation tasks of a Kokeb Labs repository, run from anywhere inside it.

    kokeb-docs [-f CONFIG] COMMAND ...

    kokeb-docs figures [--check] [ids]   build (or check) the figkit figures under docs/diagrams/figures/
    kokeb-docs figkit COMMAND ...        figure kit: new (scaffold a figure), layout (Graphviz layout locks), font,
                                         kinds, css (see docs/figkit.md)
    kokeb-docs gen [--check|--list]      fill (or check) the <!-- generated: name --> regions
    kokeb-docs hardware [--check] ...    validate docs/hardware.yml, export a circuit (--kicad-netlist OUT)
    kokeb-docs readme --check|--migrate  keep README.md chip-first (checked once hardware.yml has an overview);
                                         --site: the same for docs/index.md
    kokeb-docs check                     all of these checks, as CI runs them before the build
    kokeb-docs screenshots SITE OUT      phone and desktop screenshots, light and dark, of a built site
    kokeb-docs pages SITE                the pages CI audits: the home page and the first navigation pages
    kokeb-docs serve SITE PORT           serve a built site on 127.0.0.1 as GitHub Pages does (gzip for text)
    kokeb-docs publish-root SITE         commit SITE as the whole deployment branch (unversioned sites)
    kokeb-docs publish-version SITE V    commit SITE as version V with mike, without building it again
    kokeb-docs latest VERSION            whether VERSION takes the latest alias (reads mike list --json)

-f/--config CONFIG (before or after the command) names the site configuration, e.g. ``_config/mkdocs.yml``; the
repository root is then the folder that holds its docs_dir. Without it the nearest mkdocs.yml or _config/mkdocs.yml
from the working directory up is used.
"""

from __future__ import annotations

import os
import pathlib
import sys


def _take_config(argv: list[str]) -> tuple[list[str], str | None]:
    """Remove ``-f PATH`` / ``--config PATH`` / ``--config=PATH`` from ``argv``; return the rest and the path."""
    rest, config, i = [], None, 0
    while i < len(argv):
        a = argv[i]
        if a in ("-f", "--config"):
            if i + 1 >= len(argv):
                raise SystemExit(f"kokeb-docs: {a} needs a path")
            config, i = argv[i + 1], i + 2
            continue
        if a.startswith("--config="):
            config = a.split("=", 1)[1]
        else:
            rest.append(a)
        i += 1
    return rest, config


def no_mermaid(root: pathlib.Path) -> bool:
    """Whether ``kokeb-docs check`` bans Mermaid: it does unless the site configuration sets
    ``extra: {no_mermaid: false}``. A Mermaid fence (README files included) or a ``.mmd`` file is an error, because
    Mermaid does not render on phones and the theme no longer loads it."""
    import re

    from .paths import CONFIG_NAMES

    names = [pathlib.Path(os.environ["KOKEB_DOCS_CONFIG"])] if os.environ.get("KOKEB_DOCS_CONFIG") else []
    names += [root / n for n in CONFIG_NAMES]
    for n in names:
        try:
            if re.search(r"^[ \t]+no_mermaid[ \t]*:[ \t]*false\b", n.read_text(), re.M):
                return False
        except OSError:
            continue
    return True


def _check() -> int:
    from .paths import repo_root

    root = repo_root()
    rc = 0
    if (root / "docs/hardware.yml").is_file():
        from .hardware import cli as hardware

        rc |= hardware.main(["--check"])
        if rc:
            return rc  # the figures and the regions are drawn from the same file
    if (root / "docs/diagrams/figures").is_dir() or (root / "docs/hardware.yml").is_file():
        from .figkit import build

        rc |= build.main(["--check"])
    from . import gen

    rc |= gen.main(["--check"])
    if no_mermaid(root):
        from .figkit import build

        rc |= build.main(["--lint", "--ban-mermaid"])
    # The chip-first README layout, once the repository describes its chip with an overview.
    if (root / "README.md").is_file() and (root / "docs/hardware.yml").is_file():
        import yaml

        if (yaml.safe_load((root / "docs/hardware.yml").read_text()) or {}).get("overview"):
            from . import readme

            rc |= readme.main(["--check"])
            # The home page, once it has opted in with the chip summary.
            site = root / readme.SITE
            if site.is_file() and "<!-- generated: chip-summary -->" in site.read_text():
                rc |= readme.main(["--site", "--check"])
    return rc


def main(argv: list[str] | None = None) -> int:
    argv, config = _take_config(list(sys.argv[1:] if argv is None else argv))
    if config is not None:
        path = pathlib.Path(config).resolve()
        if not path.is_file():
            print(f"kokeb-docs: no site configuration at {config}", file=sys.stderr)
            return 2
        # Read by paths.repo_root(); the figure and region modules compute the root when they are imported, below.
        os.environ["KOKEB_DOCS_CONFIG"] = str(path)
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd, rest = argv[0], argv[1:]
    if cmd == "figures":
        from .figkit import build

        return build.main(rest)
    if cmd == "figkit":
        from .figkit import cmd as figkit_cmd

        return figkit_cmd.main(rest)
    if cmd == "gen":
        from . import gen

        return gen.main(rest)
    if cmd == "hardware":
        from .hardware import cli as hardware

        return hardware.main(rest)
    if cmd == "check":
        return _check()
    if cmd == "readme":
        from . import readme

        return readme.main(rest)
    if cmd == "pages":
        from .screenshots import pages

        print("\n".join(pages(pathlib.Path(rest[0]))))
        return 0
    if cmd == "serve":
        from . import serve

        return serve.main(rest)
    if cmd == "publish-root":
        from . import publish

        return publish.main(rest)
    if cmd == "publish-version":
        from . import publish

        return publish.version_main(rest)
    if cmd == "latest":
        from . import latest

        return latest.main(rest)
    if cmd == "screenshots":
        from . import screenshots

        return screenshots.main(rest)
    print(f"kokeb-docs: unknown command {cmd!r}\n{__doc__}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
