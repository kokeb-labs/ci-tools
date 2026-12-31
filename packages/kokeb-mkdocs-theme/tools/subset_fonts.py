#!/usr/bin/env python3
"""Write the fonts of brand 2: a subset of IBM Plex Sans and Mono (OFL-1.1) as WOFF2.

    python packages/kokeb-mkdocs-theme/tools/subset_fonts.py FOLDER_WITH_THE_TTF_FILES

"Plex" is a reserved font name of that licence and a subset is a modified version, so the files and the stylesheets
use the names KB Sans and KB Mono. The copyright and licence entries of the originals stay inside each file, and the
licence text is beside them (FONTS-LICENSE-2.txt). Needs fonttools and brotli (the `fonts` extra).
"""

from __future__ import annotations

import pathlib
import sys

from fontTools import subset
from fontTools.ttLib import TTFont

OUT = pathlib.Path(__file__).resolve().parents[1] / "kokeb_mkdocs_theme/theme/assets/kokeb"
FONTS = {"kb-sans-400": ("IBMPlexSans-Regular", "KB Sans", "Regular"),
         "kb-sans-600": ("IBMPlexSans-SemiBold", "KB Sans", "SemiBold"),
         "kb-mono-400": ("IBMPlexMono-Regular", "KB Mono", "Regular"),
         "kb-mono-600": ("IBMPlexMono-SemiBold", "KB Mono", "SemiBold")}
# Latin, punctuation, Greek letters, the arrows and signs of technical text, box lines of directory trees.
TEXT = [*range(0x20, 0x250), *range(0x391, 0x3CA), *range(0x2000, 0x2070), 0x20AC, 0x2122, 0x2126,
        *range(0x2190, 0x2195), 0x2212, 0x2215, 0x2248, 0x2260, 0x2264, 0x2265, 0x2500, 0x2502, 0x250C, 0x2510, 0x2514,
        0x2518, 0x251C, 0x2524, 0x252C, 0x2534, 0x253C, 0x25CF, 0x2713, 0x2717, 0xFB01, 0xFB02]


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    for name, (source, family, style) in FONTS.items():
        font = TTFont(pathlib.Path(argv[0]) / f"{source}.ttf", recalcTimestamp=False)
        opt = subset.Options()
        opt.layout_features = ["kern", "liga", "tnum", "zero", "mark", "mkmk"]
        opt.hinting = False
        opt.name_IDs = [0, 1, 2, 3, 4, 5, 6, 13, 14]
        sub = subset.Subsetter(opt)
        sub.populate(unicodes=TEXT)
        sub.subset(font)
        new = {1: f"{family} {style}", 2: "Regular", 3: name, 4: f"{family} {style}",
               6: f"{family.replace(' ', '')}-{style}"}
        for record in font["name"].names:
            if record.nameID in new:
                record.string = new[record.nameID]
        font.flavor = "woff2"
        font.save(OUT / f"{name}.woff2")
        print(f"{name}.woff2 {(OUT / f'{name}.woff2').stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
