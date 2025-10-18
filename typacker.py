from collections.abc import Iterable
from pathlib import Path
import shutil
from dataclasses import dataclass
import re
import os
from functools import lru_cache
from argparse import ArgumentParser
import subprocess
import warnings

import toml
from frozendict import frozendict

type PathLike = os.PathLike | str | Path

DIR = Path(__file__).resolve().parent if "__file__" in locals() else Path.cwd()
ident_re_src = r"[A-Za-z_][A-Za-z0-9\-_]*"
ident_re = re.compile(ident_re_src)
export_file_re = re.compile(r"^\/\/\s*->\s+")
public_item_re = re.compile(
    rf"^#let\s*\/\*\s*pub(?:\s+as\s+(?P<alias>{ident_re_src}))?\s*\*\/\s*(?P<name>{ident_re_src})"
)


@lru_cache(maxsize=1)
def get_valid_categories():
    import json

    return frozenset(
        json.loads((DIR / "assets/categories.json").read_text(encoding="utf-8"))
    )


@lru_cache(maxsize=1)
def get_valid_desciplines():
    import json

    return frozenset(
        json.loads((DIR / "assets/desciplines.json").read_text(encoding="utf-8"))
    )


@dataclass(frozen=True)
class PublicItem:
    name: str
    alias: str | None = None


def ensure_typst_project(project_dir: Path):
    toml_file = project_dir / "typst.toml"
    impl_dir = project_dir / "src/_impl"
    if not toml_file.exists() or not toml_file.is_file():
        raise FileNotFoundError(
            "`typst.toml` not found in project directory. Not a valid Typst package."
        )
    if not impl_dir.exists() or not impl_dir.is_dir():
        raise FileNotFoundError(
            "`src/_impl` directory not found in project directory. Not a valid Typst package."
        )


def new_project(
    project_dir: PathLike,
    /,
    *,
    name: str | None = None,
    categories: Iterable[str] = (),
    disciplines: Iterable[str] = (),
    **kwargs,
):
    project_dir = Path(project_dir)

    # ensure that the project directory is not an existing one
    if project_dir.exists():
        raise FileExistsError(
            f"Project directory `{project_dir}` already exists. Cannot create a new project there."
        )

    # use directory name as project name by default
    if name is None:
        name = project_dir.name

    # validate project name
    if not ident_re.fullmatch(name):
        raise ValueError(
            f"`{name}` is not a valid project name. "
            "A valid project name should follow Typst's identifier naming rules."
        )

    # validate categories
    categories = tuple(categories)
    if len(categories) > 3:
        raise ValueError("Too many categories. Maximum 3 allowed.")
    if len(categories) > 0:
        valid_categories = get_valid_categories()
        for category in categories:
            if category not in valid_categories:
                raise ValueError(f"Invalid category: `{category}`.")
        kwargs["categories"] = categories

    # validate disciplines
    disciplines = tuple(disciplines)
    if len(disciplines) > 0:
        valid_disciplines = get_valid_desciplines()
        for discipline in disciplines:
            if discipline not in valid_disciplines:
                raise ValueError(f"Invalid discipline: `{discipline}`.")
        kwargs["disciplines"] = disciplines

    # only create package directory if everything is valid
    project_dir.mkdir(parents=True)

    # initialize `src` directory
    (project_dir / "src/_impl").mkdir(parents=True)
    (project_dir / "src/lib.typ").write_text("")
    (project_dir / ".gitignore").write_text("/packed/\n")
    (project_dir / "README.orig.md").write_text("# Typst package: {{name}}\n")

    project_info = dict(
        package=dict(
            name=name,
            entrypoint="src/lib.typ",
            **kwargs,
        )
    )
    cwd = os.getcwd()
    os.chdir(project_dir)
    try:
        subprocess.run(["git", "init"], check=True)
    except subprocess.CalledProcessError:
        warnings.warn("Failed to initialize git repository.")
    os.chdir(cwd)

    with (project_dir / "typst.toml").open("w", encoding="utf-8") as f:
        toml.dump(project_info, f)


@lru_cache
def get_package_info(project_dir: os.PathLike):
    project_dir = Path(project_dir)
    return frozendict(toml.load(project_dir / "typst.toml")["package"])


def generate_export(project_dir: os.PathLike):
    project_dir = Path(project_dir)
    ensure_typst_project(project_dir)
    src_dir = project_dir / "src"
    impl_dir = src_dir / "_impl"

    # generate export files for each implementation file that have public items
    for source_file in impl_dir.glob("**/*.typ"):
        with source_file.open(encoding="utf-8") as f:
            line = f.readline()
            if (match := export_file_re.match(line)) is not None:
                export_file = src_dir / (line[match.end() :].strip())

                # disallow export files inside the implementation directory
                # otherwise this may overwrite implementation files
                if impl_dir in export_file.parents:
                    raise ValueError(
                        "Export file cannot be inside the implementation directory."
                    )
            else:
                export_file = src_dir / (source_file.relative_to(impl_dir))

            export_dir = export_file.parent
            export_dir.mkdir(exist_ok=True, parents=True)

            module_doc = ""
            while True:
                line = f.readline()
                if not line.startswith("///"):
                    break
                module_doc += line
            module_doc = module_doc.strip()

            public_items = []
            while True:
                match = public_item_re.match(line)
                if match is not None:
                    public_items.append(
                        PublicItem(name=match.group("name"), alias=match.group("alias"))
                    )
                line = f.readline()
                if len(line) == 0:
                    break

            if len(public_items) == 0:
                continue

            source_file_relative = source_file.relative_to(export_dir, walk_up=True)
            print(
                f"exporting `{source_file.relative_to(project_dir, walk_up=True).as_posix()}` "
                f"to `{export_file.relative_to(project_dir, walk_up=True).as_posix()}`"
            )
            with export_file.open("w", encoding="utf-8") as f:
                if len(module_doc) > 0:
                    f.write(module_doc)
                    f.write("\n\n")

                f.write(f'#import "{source_file_relative.as_posix()}": (\n')
                for public_item in public_items:
                    match public_item:
                        case PublicItem(name=name, alias=None):
                            f.write(f"  {name},\n")
                        case PublicItem(name=name, alias=alias):
                            f.write(f"  {name} as {alias},\n")
                f.write(")\n\n")
                f.write(
                    "// This is a program-generated file. Do not edit it directly.\n"
                )


def generate_readme(project_dir):
    project_dir = Path(project_dir)
    ensure_typst_project(project_dir)
    package_info = get_package_info(project_dir)

    # replace package info fields in `README.orig.md` and write to `README.md`
    readme_orig_file = project_dir / "README.orig.md"
    readme_file = project_dir / "README.md"
    with (
        readme_orig_file.open(encoding="utf-8") as f1,
        readme_file.open("w", encoding="utf-8") as f2,
    ):
        f2.write(
            "<!-- This is a program-generated file. Do not edit it directly. -->\n\n"
        )
        while len(line := f1.readline()) > 0:
            replaced_line = line
            for k, v in package_info.items():
                if not isinstance(v, str):
                    continue
                replaced_line = replaced_line.replace(f"{{{{{k}}}}}", v)
            f2.write(replaced_line)


def copy_files(project_dir: os.PathLike):
    project_dir = Path(project_dir)
    ensure_typst_project(project_dir)
    package_info = get_package_info(project_dir)
    package_version = package_info["version"]

    # copy files that need to be packed to `packed/<version>`
    target_dir = project_dir / "packed" / package_version
    files_to_copy = (
        project_dir / "src",
        project_dir / "assets",
        project_dir / "README.md",
        project_dir / "LICENSE.txt",
        project_dir / "typst.toml",
    )
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(exist_ok=True, parents=True)
    for file in files_to_copy:
        if file.exists():
            file.copy_into(target_dir)


if __name__ == "__main__":
    parser = ArgumentParser(
        prog="typacker",
        description="A helper script for Typst package development.",
    )
    subparsers = parser.add_subparsers(dest="command")

    new_parser = subparsers.add_parser("new", help="Initialize a new Typst package.")
    new_parser.add_argument(
        "path",
        type=str,
        help=(
            "The desired package root directory. "
            "(not its parent directory) Should not already exist)."
        ),
    )
    new_parser.add_argument(
        "--name",
        "-n",
        type=str,
        help="The name of the package. If not provided, the directory name will be used.",
    )
    new_parser.add_argument(
        "--version",
        "-v",
        type=str,
        default="0.1.0",
        help="The initial version of the package. Defaults to 0.1.0.",
    )
    new_parser.add_argument(
        "--license",
        "-l",
        type=str,
        default="MIT",
        help="The license of the package. Defaults to MIT.",
    )
    new_parser.add_argument(
        "--categories",
        "-c",
        type=str,
        nargs="*",
        help=(
            "The categories of the package. "
            "See https://github.com/typst/packages/blob/main/docs/CATEGORIES.md for details."
        ),
    )
    new_parser.add_argument(
        "--description",
        "-d",
        type=str,
        help="A brief description of the package.",
    )
    new_parser.add_argument(
        "--disciplines",
        "-p",
        type=str,
        nargs="*",
        help=(
            "The target audience of the package. Only domain-specific packages need this field. "
            "See https://github.com/typst/packages/blob/main/docs/DISCIPLINES.md for details."
        ),
    )
    new_parser.add_argument(
        "--keywords",
        "-w",
        type=str,
        nargs="*",
        help="Keywords to help search for the package.",
    )
    new_parser.add_argument(
        "--authors",
        "-a",
        type=str,
        nargs="*",
        help="Package authors, in the format of `name` or `name <github_main_page>`.",
    )

    export_parser = subparsers.add_parser(
        "export", help="Generate export files for implementation files."
    )
    doc_parser = subparsers.add_parser(
        "doc",
        help=(
            "Fill the package-info-related fields in the `README.orig.md` file "
            "for the package and generate a formal `README.md`."
        ),
    )
    copy_parser = subparsers.add_parser(
        "copy",
        help=(
            "Copy the files that need to be packed to the `packed/<version>` directory "
            "to prepare for submission to Typst Universe."
        ),
    )

    for subparser in (export_parser, doc_parser, copy_parser):
        subparser.add_argument(
            "path",
            type=str,
            help="The directory of the package.",
            default=Path.cwd(),
            nargs="?",
        )

    args = parser.parse_args()
    match args.command:
        case "new":
            new_kwargs = vars(args).copy()
            del new_kwargs["command"]
            del new_kwargs["path"]
            none_keys = {k for k, v in new_kwargs.items() if v is None}
            for k in none_keys:
                del new_kwargs[k]
            try:
                new_project(args.path, **new_kwargs)
            except Exception as e:
                parser.error(str(e))
        case "export":
            try:
                generate_export(args.path)
            except Exception as e:
                parser.error(str(e))
        case "doc":
            try:
                generate_readme(args.path)
            except Exception as e:
                parser.error(str(e))
        case "copy":
            try:
                copy_files(args.path)
            except Exception as e:
                parser.error(str(e))
        case _:
            parser.print_help()
