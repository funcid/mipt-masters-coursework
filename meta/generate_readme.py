import os
import urllib.parse
import configparser

EXCLUDE_DIRS = {
    ".git",
    "__pycache__",
    ".ipynb_checkpoints",
    "node_modules",
    "third_party",
    "черновики",
    "scripts",
}
COLLAPSE_DIRS = {
    "misc",
    "lms-downloads",
    "src",
    "docker",
    "results",
    "docs",
    "english self-study",
    "custdev",
}
# Папки-«курсы»: показываем состав первого уровня, без полной рекурсии.
COURSE_DIRS = {"notebooks", "services"}
EXCLUDE_FILES = {"README.md"}
INCLUDE_EXTS = {".md", ".ipynb", ".java", ".kt", ".py", ".pptx", ".docx"}


def load_submodules() -> dict[str, str]:
    """Загружает информацию о submodule'ах из .gitmodules"""
    submodules = {}
    if os.path.exists(".gitmodules"):
        try:
            config = configparser.ConfigParser()
            # ConfigParser требует, чтобы секции были в квадратных скобках
            # .gitmodules использует формат [submodule "path"], что configparser понимает
            config.read(".gitmodules", encoding="utf-8")
            for section in config.sections():
                if "path" in config[section] and "url" in config[section]:
                    path = config[section]["path"].strip()
                    url = config[section]["url"].strip()
                    submodules[path] = url
        except Exception:
            # Если configparser не справился, парсим вручную
            with open(".gitmodules", "r", encoding="utf-8") as f:
                current_path = None
                current_url = None
                for line in f:
                    line = line.strip()
                    if line.startswith("[submodule"):
                        # Сохраняем предыдущий submodule, если есть
                        if current_path and current_url:
                            submodules[current_path] = current_url
                        current_path = None
                        current_url = None
                    elif line.startswith("path ="):
                        current_path = line.split("=", 1)[1].strip()
                    elif line.startswith("url ="):
                        current_url = line.split("=", 1)[1].strip()
                # Сохраняем последний submodule
                if current_path and current_url:
                    submodules[current_path] = current_url
    return submodules


def is_submodule(dir_path: str) -> bool:
    """Проверяет, является ли директория submodule'ом"""
    git_file = os.path.join(dir_path, ".git")
    return os.path.isfile(git_file)


submodules = load_submodules()


def is_excluded_dir(name: str) -> bool:
    return name.startswith(".") or name in EXCLUDE_DIRS


def should_collapse(name: str) -> bool:
    return name in COLLAPSE_DIRS


def is_course_dir(name: str) -> bool:
    return name.lower() in COURSE_DIRS


def count_files(dir_path: str) -> int:
    """Считает количество файлов в директории рекурсивно."""
    file_count = 0
    for root, dirs, files in os.walk(dir_path):
        dirs[:] = [d for d in dirs if not is_excluded_dir(d)]
        file_count += sum(1 for f in files if not f.startswith("."))
    return file_count


def collapsed_entry(entry: str, path: str, rel_path: str, level: int) -> list[str]:
    """Папка целиком как одна строка (N files)."""
    indent = "  " * level
    link = f"[{entry}]({urllib.parse.quote(rel_path)})"
    files_count = count_files(path)
    return [f"{indent}- {link} ({files_count} files)"]


def course_entry(entry: str, path: str, rel_path: str, level: int) -> list[str]:
    """Курсы/предметы: подпапки + файлы первого уровня (без глубокого дампа)."""
    indent = "  " * level
    link = f"[{entry}]({urllib.parse.quote(rel_path)})"
    lines = [f"{indent}- {link}"]
    child_indent = "  " * (level + 1)
    entries = [e for e in os.listdir(path) if not is_excluded_dir(e)]
    entries = sorted(
        entries,
        key=lambda x: (os.path.isdir(os.path.join(path, x)), x.lower()),
    )
    for child in entries:
        child_path = os.path.join(path, child)
        child_rel = os.path.relpath(child_path, ".").replace("\\", "/")
        child_link = f"[{child}]({urllib.parse.quote(child_rel)})"
        if os.path.isdir(child_path):
            is_sub = is_submodule(child_path) or child_rel in submodules
            sub_url = submodules.get(child_rel)
            if is_sub:
                if sub_url:
                    lines.append(f"{child_indent}- {child_link} 🔗 [submodule]({sub_url})")
                else:
                    lines.append(f"{child_indent}- {child_link} 🔗 [submodule]")
            elif should_collapse(child):
                lines.extend(collapsed_entry(child, child_path, child_rel, level + 1))
            else:
                files_count = count_files(child_path)
                lines.append(f"{child_indent}- {child_link} ({files_count} files)")
        else:
            if child in EXCLUDE_FILES:
                continue
            _, ext = os.path.splitext(child)
            if ext.lower() in INCLUDE_EXTS:
                lines.append(f"{child_indent}- {child_link}")
    return lines


def tree(dir_path: str, level: int = 0) -> list[str]:
    entries = [e for e in os.listdir(dir_path) if not is_excluded_dir(e)]
    entries = sorted(
        entries,
        key=lambda x: (os.path.isdir(os.path.join(dir_path, x)), x.lower()),
    )

    lines = []
    for entry in entries:
        path = os.path.join(dir_path, entry)
        rel_path = os.path.relpath(path, ".").replace("\\", "/")

        if os.path.isdir(path):
            is_sub = is_submodule(path) or rel_path in submodules
            sub_url = submodules.get(rel_path)

            if is_sub:
                indent = "  " * level
                link = f"[{entry}]({urllib.parse.quote(rel_path)})"
                if sub_url:
                    lines.append(f"{indent}- {link} 🔗 [submodule]({sub_url})")
                else:
                    lines.append(f"{indent}- {link} 🔗 [submodule]")
            elif is_course_dir(entry):
                lines.extend(course_entry(entry, path, rel_path, level))
            elif should_collapse(entry):
                lines.extend(collapsed_entry(entry, path, rel_path, level))
            else:
                children = tree(path, level + 1)
                if children:
                    indent = "  " * level
                    link = f"[{entry}]({urllib.parse.quote(rel_path)})"
                    lines.append(f"{indent}- {link}")
                    lines.extend(children)
        else:
            if entry in EXCLUDE_FILES:
                continue
            _, ext = os.path.splitext(entry)
            if ext.lower() in INCLUDE_EXTS:
                indent = "  " * level
                link = f"[{entry}]({urllib.parse.quote(rel_path)})"
                lines.append(f"{indent}- {link}")
    return lines


HEADER = """# mipt-masters-coursework

Материалы магистратуры МФТИ **«Разработка IT-продукта» (ДИП)** · группа **102 221** · Царюк Артём.

| Что искать | Куда идти |
|---|---|
| Текущий семестр, курсы, ВКРС | [`3 semester/`](3%20semester) |
| Стартап FuncFund (НИР / защита) | [`3 semester/FuncFund_ВКРС/`](3%20semester/FuncFund_%D0%92%D0%9A%D0%A0%D0%A1) |
| ДЗ и сервисы 1–2 семестра | [`1 semester/`](1%20semester), [`2 semester/`](2%20semester) |
| Research (optical flow) | [`research/`](research) |
| Пересобрать это дерево | `python meta/generate_readme.py` |

```bash
git clone --recurse-submodules https://github.com/funcid/mipt-masters-coursework.git
# если уже клонировали без сабмодулей:
git submodule update --init --recursive
```

Сабмодули: [financial-tracker](https://github.com/BHEMBD-25-PP-1/financial-tracker), [funcfund](https://github.com/funcid/funcfund), [dispute-mcp-processing](https://github.com/BHEMBD-25-PP-1/dispute-mcp-processing) и др. — см. `.gitmodules`.

---

# Структура проекта
"""

lines = [HEADER.rstrip(), ""]
lines.extend(tree("."))

with open("README.md", "w", encoding="utf-8") as f:
    f.write("\n".join(lines) + "\n")
