"""Build the combined paper, journal manuscript or extended report with Tectonic (XeTeX).

Tectonic's BibTeX writes the Cyrillic strings of ugost2008.bst as ^^xx byte
escapes, which XeTeX reads as separate Latin-1 characters. Pass 1 produces
extended.bbl, the escapes are folded back into UTF-8, and pass 2 builds the PDF
from the fixed file (extended.tex inputs it when \\USEBBL is defined).
"""

import argparse
import os
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from journal import write_references

HERE = Path(__file__).resolve().parent
TECTONIC = shutil.which("tectonic") or str(Path(os.environ["USERPROFILE"]) / "tools" / "tectonic" / "tectonic.exe")


def run(tex, output_dir=HERE, source=None):
    subprocess.run([TECTONIC, "--keep-intermediates", "--keep-logs", "--outdir", str(output_dir), tex],
                   cwd=HERE, check=True, input=source)


def fix_bbl(src, dst):
    raw = src.read_bytes()
    raw = re.sub(rb"\^\^([0-9a-f]{2})", lambda m: bytes([int(m.group(1), 16)]), raw)
    dst.write_text(raw.decode("utf-8"), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extended", action="store_true", help="build the full experimental report")
    versions = parser.add_mutually_exclusive_group()
    versions.add_argument("--combined", action="store_true", help="build the standalone paper with full colour figures")
    versions.add_argument("--local-frames", action="store_true", help="extended report with local MPI Sintel frames")
    versions.add_argument("--journal-local", action="store_true", help="journal preview with local MPI Sintel frames")
    parser.add_argument("--output", type=Path, help="override the path to the final PDF")
    args = parser.parse_args()
    if args.extended and (args.journal_local or args.combined):
        parser.error("--extended cannot be combined with --journal-local or --combined")
    if not (args.extended or args.local_frames):
        if args.combined:
            write_references("combined.tex", "combined_refs.tex")
            stem = "combined"
        else:
            write_references()
            stem = "journal_local" if args.journal_local else "article"
        output = args.output or HERE / f"{stem}.pdf"
        with TemporaryDirectory(dir=HERE) as directory:
            if args.journal_local:
                run("-", directory, rb"\def\FrameSheet{journal_frames_local}\input{article}")
            else:
                run(f"{stem}.tex", directory)
            pdf = Path(directory) / ("texput.pdf" if args.journal_local else f"{stem}.pdf")
            shutil.copyfile(pdf.with_suffix(".log"), HERE / f"{stem}.log")
            pdf.replace(output)
        print("built", output)
        return

    # Do not let the intermediate BibTeX pass overwrite the finished PDF.
    with TemporaryDirectory() as output_dir:
        run("extended.tex", output_dir)
        fix_bbl(Path(output_dir) / "extended.bbl", HERE / "refs_fixed.bbl")
    flag = "\\def\\LocalFrames{}" if args.local_frames else ""
    (HERE / "article_pdf.tex").write_text(f"\\def\\USEBBL{{}}{flag}\\input{{extended}}\n", encoding="utf-8")
    run("article_pdf.tex")
    output = args.output or HERE / ("article_local.pdf" if args.local_frames else "extended.pdf")
    try:
        (HERE / "article_pdf.pdf").replace(output)
    except PermissionError as exc:
        raise SystemExit(f"Cannot replace {output} ({exc}); close its viewer or use --output.") from exc
    print("built", output)


if __name__ == "__main__":
    main()
