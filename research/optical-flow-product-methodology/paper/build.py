"""Build article.pdf with Tectonic (XeTeX).

Tectonic's BibTeX writes the Cyrillic strings of ugost2008.bst as ^^xx byte
escapes, which XeTeX reads as separate Latin-1 characters. Pass 1 produces
article.bbl, the escapes are folded back into UTF-8, and pass 2 builds the PDF
from the fixed file (article.tex inputs it when \\USEBBL is defined).
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
TECTONIC = shutil.which("tectonic") or str(Path(os.environ["USERPROFILE"]) / "tools" / "tectonic" / "tectonic.exe")


def run(tex):
    subprocess.run([TECTONIC, "--keep-intermediates", "--keep-logs", tex], cwd=HERE, check=True)


def fix_bbl(src, dst):
    raw = src.read_bytes()
    raw = re.sub(rb"\^\^([0-9a-f]{2})", lambda m: bytes([int(m.group(1), 16)]), raw)
    dst.write_text(raw.decode("utf-8"), encoding="utf-8")


def main():
    run("article.tex")
    fix_bbl(HERE / "article.bbl", HERE / "refs_fixed.bbl")
    (HERE / "article_pdf.tex").write_text("\\def\\USEBBL{}\\input{article}\n", encoding="utf-8")
    run("article_pdf.tex")
    shutil.move(HERE / "article_pdf.pdf", HERE / "article.pdf")
    print("built", HERE / "article.pdf")


if __name__ == "__main__":
    main()
