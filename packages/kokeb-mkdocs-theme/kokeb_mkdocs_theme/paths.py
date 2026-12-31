"""Where the repository being documented is.

The repository root is the folder that holds the site's ``docs_dir``. With ``mkdocs.yml`` at the root (the default
``docs_dir: docs``) that is the folder of ``mkdocs.yml``; with the configuration in a tool folder, for example
``_config/mkdocs.yml`` with ``docs_dir: ../docs``, it is the parent of that folder.

How the configuration is found, first match wins:

1. ``KOKEB_DOCS_ROOT``: the root itself.
2. ``KOKEB_DOCS_CONFIG`` (set by ``kokeb-docs -f PATH``): the root of that configuration.
3. From the working directory up, the nearest folder with ``mkdocs.yml`` or ``_config/mkdocs.yml``.
"""

from __future__ import annotations

import os
import pathlib
import re

import yaml

CONFIG_NAMES = ("mkdocs.yml", "_config/mkdocs.yml")
"""Where a repository keeps its site configuration, relative to the repository root."""

_DOCS_DIR = re.compile(r"^docs_dir\s*:\s*(?P<v>[^#\n]*?)\s*(?:#.*)?$", re.M)


def docs_dir_of(config: pathlib.Path) -> pathlib.Path:
    """The ``docs_dir`` a configuration file names (MkDocs' default ``docs``), resolved against its folder."""
    value = "docs"
    try:
        m = _DOCS_DIR.search(config.read_text())
    except OSError:
        m = None
    if m and m.group("v"):
        value = m.group("v").strip("'\"")
    return (config.parent / value).resolve()


def root_of(config_dir: pathlib.Path, docs_dir: pathlib.Path) -> pathlib.Path:
    """The repository root for a configuration in ``config_dir`` whose pages are in ``docs_dir``.

    The folder of the configuration when ``docs_dir`` lies inside it (``mkdocs.yml`` at the root), otherwise the
    folder that holds ``docs_dir`` (``_config/mkdocs.yml`` with ``docs_dir: ../docs``).
    """
    config_dir, docs_dir = config_dir.resolve(), docs_dir.resolve()
    if config_dir in docs_dir.parents:
        return config_dir
    return docs_dir.parent


def root_of_config(config: pathlib.Path) -> pathlib.Path:
    config = config.resolve()
    return root_of(config.parent, docs_dir_of(config))


def config_path() -> pathlib.Path | None:
    """The site configuration in use, or None when there is none."""
    env = os.environ.get("KOKEB_DOCS_CONFIG")
    if env:
        return pathlib.Path(env).resolve()
    here = pathlib.Path.cwd().resolve()
    for d in (here, *here.parents):
        for name in CONFIG_NAMES:
            if (d / name).is_file():
                return d / name
    return None


def repo_root() -> pathlib.Path:
    env = os.environ.get("KOKEB_DOCS_ROOT")
    if env:
        return pathlib.Path(env).resolve()
    config = config_path()
    if config is not None:
        return root_of_config(config)
    return pathlib.Path.cwd().resolve()


def is_site_root(folder: pathlib.Path) -> bool:
    """True when ``folder`` has its own site configuration (another site, e.g. a template or a fixture)."""
    return any((folder / name).is_file() for name in CONFIG_NAMES)


SKIP_DIRS = {".git", "build", "site", "node_modules", ".venv", "venv", "third_party", "_doxygen", "lib", "external"}


class _Loader(yaml.SafeLoader):
    """The configuration as plain data. MkDocs' own tags (``!ENV``, ``!!python/name:``) are read as None, never run."""


_Loader.add_multi_constructor("", lambda loader, suffix, node: None)


def _brand_in(text: str) -> int:
    """``brand`` of the kokeb plugin in the text of a site configuration; 1 when it is absent or the text isn't YAML."""
    try:
        data = yaml.load(text, _Loader)
    except yaml.YAMLError:
        return 1
    plugins = data.get("plugins") if isinstance(data, dict) else None
    for entry in [plugins] if isinstance(plugins, dict) else plugins if isinstance(plugins, list) else []:
        options = entry.get("kokeb") if isinstance(entry, dict) else None
        if isinstance(options, dict) and options.get("brand") == 2:
            return 2
    return 1


_BRAND_OF: dict[str, int] = {}


def brand() -> int:
    """The brand of the site: ``KOKEB_DOCS_BRAND``, else ``brand:`` of the kokeb plugin in the site configuration, else 1.

    Brand 1 is the look every site had when the choice was added; it stays the default for the whole v1 line, so a
    release of the theme changes no site. Brand 2 is black, gold and ivory with IBM Plex.
    """
    env = os.environ.get("KOKEB_DOCS_BRAND", "").strip()
    if env:
        if env not in ("1", "2"):
            raise SystemExit(f"KOKEB_DOCS_BRAND is {env!r}: 1 or 2")
        return int(env)
    config = config_path()
    key = str(config)
    if key in _BRAND_OF:
        return _BRAND_OF[key]
    try:
        _BRAND_OF[key] = _brand_in(config.read_text(encoding="utf-8")) if config else 1
    except OSError:
        _BRAND_OF[key] = 1
    return _BRAND_OF[key]


def brand_file(kind: str) -> pathlib.Path:
    """The file of the theme for the brand in use: ``doxygen`` (API stylesheet), ``404`` (root page), ``licence``."""
    theme, two = pathlib.Path(__file__).resolve().parent / "theme", "-2" if brand() == 2 else ""
    return {"doxygen": theme / f"assets/kokeb/kokeb-doxygen{two}.css", "404": theme / f"root-404{two}.html",
            "licence": theme / f"assets/kokeb/FONTS-LICENSE{two}.txt"}[kind]
