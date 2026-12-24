"""Export just the editable manuscript and its dependencies, then compile the ZIP in isolation."""

import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from build import HERE, TECTONIC
from journal import write_references

README = """Главный файл — combined.tex (UTF-8).
Распакуйте архив целиком. Сборка: XeLaTeX два раза либо tectonic combined.tex.
В Overleaf выберите XeLaTeX и главный файл combined.tex.
Для совпадения с авторской вёрсткой нужен Times New Roman.
На системах без него используется Liberation Serif, пагинация может отличаться.
Рисунки лежат в figures/, таблицы — в tables/.
Оба списка литературы уже набраны в combined_refs.tex. BibTeX и Python не нужны.
Для правки ссылок редактируйте combined_refs.tex. refs.bib приложен как исходная база.
"""


def export():
    write_references("combined.tex", "combined_refs.tex")
    source = (HERE / "combined.tex").read_text(encoding="utf-8")
    source = source.replace("../figures/", "figures/")
    source = "% UTF-8, XeLaTeX (два прохода)\n" + source.split("\n", 1)[1]
    inputs = set(re.findall(r"\\input\{([^}]+)\}", source))
    figures = set(re.findall(r"\\includegraphics(?:\[[^]]*\])?\{([^}]+)\}", source))
    target = HERE / "combined-source.zip"
    with TemporaryDirectory(dir=HERE) as temp:
        archive = Path(temp) / target.name
        with ZipFile(archive, "w", compression=ZIP_DEFLATED) as out:
            out.writestr("README.txt", README)
            out.writestr("combined.tex", source)
            for name in sorted(inputs | {"refs.bib"}):
                out.write(HERE / name, name)
            for name in sorted(figures):
                if "local" in name or Path(name).name != name:
                    raise ValueError(f"Unexpected figure {name}")
                out.write(HERE.parent / "figures" / name, "figures/" + name)
        with TemporaryDirectory() as work:
            with ZipFile(archive) as bundle:
                bundle.extractall(work)
            subprocess.run([TECTONIC, "--keep-logs", "combined.tex"], cwd=work, check=True)
            log = (Path(work) / "combined.log").read_text(encoding="utf-8", errors="replace")
            if re.search(r"undefined references|undefined citations|Missing character|Overfull", log):
                raise ValueError("Check TeX diagnostics in standalone build")
        archive.replace(target)
    print(target, len(figures), "figures,", len(inputs), "TeX inputs")


if __name__ == "__main__":
    export()
