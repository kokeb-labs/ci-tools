"""Which version of a mike site holds the ``latest`` alias.

    mike list --json | kokeb-docs latest VERSION [--dev dev] [--alias latest]

Prints the alias when VERSION, the version published now, takes or keeps it, and nothing otherwise. The rule:

* a full release (``v1.2.0``, ``1.2``) takes it, unless a newer full release is published already;
* the development version holds it while no full release is published, also when a release candidate held it before;
* a release candidate (``v1.2.0-rc.1``) takes it only as the first version of a site, so that the site root resolves,
  and the next build of the development version takes it back.
"""

from __future__ import annotations

import argparse
import json
import re
import sys

_FULL = re.compile(r"v?(\d+)\.(\d+)(?:\.(\d+))?")


def release_key(version: str) -> tuple[int, int, int] | None:
    """The order of a full release, or None for the development version, a candidate or another name."""
    match = _FULL.fullmatch(version)
    return (int(match[1]), int(match[2]), int(match[3] or 0)) if match else None


def takes_latest(version: str, published: list[dict], dev: str = "dev", alias: str = "latest") -> bool:
    """Whether ``version`` holds ``alias`` after it is published; ``published`` is the list of ``mike list --json``."""
    releases = [key for v in published if (key := release_key(v["version"]))]
    key = release_key(version)
    if key:
        return key >= max(releases, default=key)
    if version == dev and not releases:
        return True
    holder = next((v["version"] for v in published if alias in v.get("aliases", [])), None)
    return holder in (None, version)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="kokeb-docs latest", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("version", help="the version published now")
    ap.add_argument("--dev", default="dev", help="name of the development version")
    ap.add_argument("--alias", default="latest", help="the alias")
    args = ap.parse_args(argv)
    published = json.loads(sys.stdin.read().strip() or "[]")
    if takes_latest(args.version, published, args.dev, args.alias):
        print(args.alias)
    return 0
