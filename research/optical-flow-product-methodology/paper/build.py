"""Build article.pdf with Tectonic (XeTeX).

Tectonic's BibTeX writes the Cyrillic strings of ugost2008.bst as ^^xx byte
escapes, which XeTeX reads as separate Latin-1 characters. Pass 1 produces
article.bbl, the escapes are folded back into UTF-8, and pass 2 builds the PDF
from the fixed file (article.tex inputs it when \\USEBBL is defined).
"""

import argparse
import os
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
TECTONIC = shutil.which("tectonic") or str(Path(os.environ["USERPROFILE"]) / "tools" / "tectonic" / "tectonic.exe")


def run(tex, output_dir=HERE):
    subprocess.run([TECTONIC, "--keep-intermediates", "--keep-logs", "--outdir", str(output_dir), tex],
                   cwd=HERE, check=True)


def fix_bbl(src, dst):
    raw = src.read_bytes()
    raw = re.sub(rb"\^\^([0-9a-f]{2})", lambda m: bytes([int(m.group(1), 16)]), raw)
    dst.write_text(raw.decode("utf-8"), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-frames", action="store_true", help="build article_local.pdf with local MPI Sintel frames")
    parser.add_argument("--output", type=Path, help="override the path to the final PDF")
    args = parser.parse_args()
    # Do not let the intermediate BibTeX pass overwrite the finished PDF.
    with TemporaryDirectory() as output_dir:
        run("article.tex", output_dir)
        fix_bbl(Path(output_dir) / "article.bbl", HERE / "refs_fixed.bbl")
    flag = "\\def\\LocalFrames{}" if args.local_frames else ""
    (HERE / "article_pdf.tex").write_text(f"\\def\\USEBBL{{}}{flag}\\input{{article}}\n", encoding="utf-8")
    run("article_pdf.tex")
    output = args.output or HERE / ("article_local.pdf" if args.local_frames else "article.pdf")
    try:
        (HERE / "article_pdf.pdf").replace(output)
    except PermissionError as exc:
        raise SystemExit(f"Cannot replace {output} ({exc}); close its viewer or use --output.") from exc
    print("built", output)


if __name__ == "__main__":
    main()
