"""Build parallel reference lists and export the official MIPT TeX template in CP1251."""

import argparse
import hashlib
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
TEMPLATE = "https://mipt.ru/" + quote("upload/Труды мфти/template_2025.rar")
SHA256 = "f764b20f5f2caa64d6608f4fd1ecdfd8fd2fe720443bf378abc1e053dc2d2cc8"
TRANSLATIONS = {
    "gusev2024": (
        "Gusev P.Yu., Sokolnikov V.V., Vetokhin V.V., Ageev A.A.",
        "Optimization of optical flow algorithm parameters for navigation systems of unmanned vehicles",
        "Proceedings of TUSUR University",
    ),
    "butakova2025": (
        "Butakova M.A., Shcherban I.V., Mishin N.A., Belyavskiy G.I.",
        "Two methods for estimating optical flow from a video sequence of images",
        "Artificial Intelligence and Decision Making",
    ),
}


def reference(key, fields, english):
    russian = fields.get("language") == "russian"
    if english and russian:
        names, title, publication = TRANSLATIONS[key]
    else:
        authors = [name.split(", ") for name in fields["author"].split(" and ")]
        names = ", ".join(surname + "~" + initials.replace(" ", "") for surname, initials in authors)
        title = fields["title"]
        publication = fields.get("journal") or fields["booktitle"]
    vol, no, page = ("Т.", r"\textnumero", "С.") if russian and not english else ("V.", "N", "P.")
    result = r"\textit{" + names + "} " + title + (". " if english else " // ")
    publication = publication.removesuffix(" " + fields["year"])
    result += publication + ". " + fields["year"] + "."
    if "volume" in fields:
        result += f" {vol}~{fields['volume']}" + ("," if "number" in fields else ".")
    if "number" in fields:
        result += f" {no}~{fields['number']}."
    result += f" {page}~{fields['pages']}."
    if english and russian:
        result += " (In Russian)."
    # Latin diacritics not representable in Windows-1251.
    return result.replace("ö", r'{\"o}').replace("ä", r'{\"a}').replace("ü", r'{\"u}')


def write_references(source="manuscript.tex", destination="journal_refs.tex"):
    """The local .bib uses one braced field per line; preserve the order of first citation."""
    text = (HERE / source).read_text(encoding="utf-8")
    citations = re.findall(r"\\cite\{([^}]+)\}", text)
    keys = dict.fromkeys(k.strip() for group in citations for k in group.split(","))
    entries = {}
    bib = (HERE / "refs.bib").read_text(encoding="utf-8")
    for key, block in re.findall(r"^@\w+\{([^,]+),(.*?)^\}", bib, re.M | re.S):
        entries[key] = dict(re.findall(r"^\s*(\w+)\s*=\s*\{(.*)\},?\s*$", block, re.M))
    lines = [r"\renewcommand\bibname{Список литературы}"]
    for english in (False, True):
        if english:
            lines.append(r"\selectlanguage{english}")
        lines.append(r"\begin{thebibliography}{99}")
        if english:
            lines.append(r"\selectlanguage{russian}")
        for key in keys:
            label = ("en-" if english else "") + key
            lines.append(r"\bibitem{" + label + "} " + reference(key, entries[key], english))
        lines.append(r"\end{thebibliography}")
    (HERE / destination).write_text("\n".join(lines) + "\n", encoding="utf-8")


def export(dest, archive):
    # Do not replace author-supplied information on a later export.
    if dest.exists():
        raise FileExistsError(f"Choose a new directory to preserve the registration form: {dest}")
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        raise ValueError("Journal template has changed; verify the new layout before exporting")

    def member(name):
        return subprocess.check_output(["tar", "-xOf", str(archive), "template_2025/" + name])

    def template(name):
        return member(name).decode("cp1251").replace("\r", "")

    write_references()
    preview = (HERE / "article.tex").read_text(encoding="utf-8")
    body = (HERE / "manuscript.tex").read_text(encoding="utf-8")
    ru = re.search(r"^\{\\large\\bfseries (.*)\}$", preview, re.M)[1]
    en = re.search(r"\\arthead\{.*?\n\{([^{}\n]+)\}\s*\\begin\{abstract\}", body, re.S)[1]
    institutes = re.findall(r"\$\^\{\d\}\$([А-Я][^\\}\n]+)", preview)
    main = template("main.tex")
    for original, replacement in (
        (r"И1.\,О1.", r"А.\,В."), (r"И2.\,О2.", r"Л.\,М."),
        ("Фамилия1", "Царюк"), ("Фамилия2", "Тепляков"),
        ("Место работы 1", institutes[0]), ("Место работы 2", institutes[1]),
        ("Название статьи", ru), ("xxx.yyy", "004.932.2"), ("familia", "tsaryuk"),
    ):
        main = main.replace(original, replacement)
    main = re.sub(r"\\newcommand\{\\issuemark\}.*", lambda _: r"\newcommand{\issuemark}{ТРУДЫ МФТИ. Рукопись}", main)
    authors = template("authors.tex").replace("Название статьи", ru)
    for i, name in enumerate(("Царюк А.В.", "Тепляков Л.М."), 1):
        authors = authors.replace(f"Фамилия имя отчество автора {i} полностью", name)
        authors = authors.replace("{место работы}", "{" + institutes[i-1] + "}", 1).replace(f"e-mail{i}", "")
    links = template("links.tex").replace("Фамилия1 И1.О1., Фамилия2 И2.О2.", "Царюк А.В., Тепляков Л.М.")
    links = links.replace("Surname1 A1.B1., Surname2 A2.B2.", "Tsaryuk A.V., Teplyakov L.M.")
    links = links.replace("Название статьи", ru).replace("{Title}", "{" + en + "}").replace("{familia}", "{tsaryuk}")
    links = re.sub(r"2025\. +(?:Т\.~17,\s*\\textnumero~1|V\.~11, N~1)\.", "", links)
    body = re.sub(r"\\input\{([^}]+)\}", lambda m: (HERE / m[1]).read_text(encoding="utf-8"), body)
    # Resolve the public montage explicitly: the private preview must never enter a submission.
    body = body.replace(r"{\FrameSheet}", "{journal_frames}")
    images = re.findall(r"\\includegraphics(?:\[[^]]*\])?\{([^}]+)\}", body)
    if images != ["journal_frames", "journal_curves", "journal_delta"]:
        raise ValueError(f"Check the public figures and their order: {images}")
    for index, name in enumerate(images, 1):
        body = body.replace("{" + name + "}", f"{{tsaryuk{index}}}")
    files = {"main.tex": main, "authors.tex": authors, "links.tex": links, "tsaryuk/tsaryuk.tex": body}
    encoded = {name: text.replace("\n", "\r\n").encode("cp1251") for name, text in files.items()}
    (dest / "tsaryuk").mkdir(parents=True)
    for name, content in encoded.items():
        (dest / name).write_bytes(content)
    for style in ("mycommon.sty", "style.sty"):
        (dest / style).write_bytes(member(style))
    (dest / "tsaryuk/tsaryuk.xls").write_bytes(member("familia/familia.xls"))
    for index, name in enumerate(images, 1):
        shutil.copyfile(HERE.parent / "figures" / f"{name}.jpg", dest / f"tsaryuk/tsaryuk{index}.jpg")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE / "submission-resolution")
    parser.add_argument("--template", type=Path, help="Local copy of template_2025.rar")
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        path = args.template
        if path is None:
            path = Path(tmp) / "template.rar"
            with urlopen(TEMPLATE, timeout=30) as response:
                path.write_bytes(response.read())
        export(args.out, path)
    print(f"Exported {args.out}. Complete the author details and run pdflatex main.tex twice.")
