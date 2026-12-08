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
    "notebooks",
    "misc",
    "lms-downloads",
    "src",
    "docker",
    "results",
    "docs",
    "english self-study",
    "custdev",
}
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
    return name in COLLAPSE_DIRS or name.lower() == "services"


def count_files(dir_path: str) -> int:
    """Считает количество файлов в директории рекурсивно."""
    file_count = 0
    for root, dirs, files in os.walk(dir_path):
        dirs[:] = [d for d in dirs if not is_excluded_dir(d)]
        file_count += sum(1 for f in files if not f.startswith("."))
    return file_count


def collapsed_children(dir_path: str, level: int) -> list[str]:
    """Первый уровень внутри свёрнутой папки: сабмодули со ссылкой, иначе (N files)."""
    projects = []
    entries = [
        e for e in os.listdir(dir_path)
        if not is_excluded_dir(e)
    ]
    for entry in sorted(entries, key=str.lower):
        path = os.path.join(dir_path, entry)
        if not os.path.isdir(path):
            continue
        rel_path = os.path.relpath(path, ".").replace("\\", "/")
        link = f"[{entry}]({urllib.parse.quote(rel_path)})"
        indent = "  " * level
        is_sub = is_submodule(path) or rel_path in submodules
        sub_url = submodules.get(rel_path)
        if is_sub:
            if sub_url:
                projects.append(f"{indent}- {link} 🔗 [submodule]({sub_url})")
            else:
                projects.append(f"{indent}- {link} 🔗 [submodule]")
        else:
            files_count = count_files(path)
            projects.append(f"{indent}- {link} ({files_count} files)")
    return projects


def collapsed_entry(entry: str, path: str, rel_path: str, level: int) -> list[str]:
    """Папка целиком как одна строка (N files), для services — список проектов."""
    indent = "  " * level
    link = f"[{entry}]({urllib.parse.quote(rel_path)})"
    if entry.lower() == "services":
        return [f"{indent}- {link}", *collapsed_children(path, level + 1)]
    files_count = count_files(path)
    return [f"{indent}- {link} ({files_count} files)"]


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


lines = ["# Структура проекта", ""]
lines.extend(tree("."))

with open("README.md", "w", encoding="utf-8") as f:
    f.write("\n".join(lines) + "\n")
