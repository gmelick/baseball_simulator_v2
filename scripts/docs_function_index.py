#!/usr/bin/env python3
"""Write the function index: every function and class of every Python program file.

The index is the folder ``docs/technical/function-index/``: one page per stage of
the code review path, and a ``README.md`` that lists the pages. A page has one
table per file. A row is one function, class or method, with the first sentence
of its docstring, the functions that use it and the functions it uses.

The script reads the code with ``ast`` and never imports it. It follows a name
to its definition through the file's imports. Three limits follow from that:

* A call on an object whose class the script cannot see (``sampler.draw(...)``)
  is matched by the method's name, and only when one class in the program
  defines that name and no built-in type does.
* A function that a framework calls (a FastAPI route, a pytest fixture, a
  command's ``main``) shows its decorator, or no user.
* A name built at run time (a registry of strings) is not followed. A
  ``getattr(obj, "name")`` with the name written out is followed.

The index covers the program folders and ``scripts/``. It leaves out the tests
(a row counts the test files that use it), the database migrations and the
frontend. A nested function is part of the function that holds it.

The unit test ``tests/unit/test_docs_function_index.py`` builds the pages again
and fails when a committed page differs.

Usage::

    python scripts/docs_function_index.py            # write the pages
    python scripts/docs_function_index.py --check    # exit 1 when a page is stale

It needs ``git`` and the standard library only.
"""

from __future__ import annotations

import argparse
import ast
import builtins
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import docs_file_index as file_index  # noqa: E402

REPO = file_index.REPO
OUT_DIR = REPO / "docs" / "technical" / "function-index"
MODULE_LEVEL = "<module>"
MAX_LISTED = 8

# The folders whose Python files the index lists.
PROGRAM_FOLDERS = (
    "simulation",
    "similarity",
    "ingest",
    "profiles",
    "pools",
    "bundle",
    "live",
    "betting",
    "api",
    "db",
    "operations",
    "validation",
    "scripts",
)
_SKIPPED_PREFIXES = ("db/migrations/",)

# A method name a built-in or common library type also has is never matched by name.
_BUILTIN_ATTRS: set[str] = set()
for _type in (dict, list, str, set, tuple, bytes, int, float, object, frozenset, BaseException):
    _BUILTIN_ATTRS.update(dir(_type))
_BUILTIN_ATTRS.update(dir(Path))
# A short everyday name is never matched to one class, even when one class alone has it.
_COMMON_ATTRS: set[str] = set(_BUILTIN_ATTRS)
_COMMON_ATTRS.update(
    [
        "get",
        "run",
        "close",
        "execute",
        "read",
        "write",
        "open",
        "send",
        "start",
        "stop",
        "load",
        "save",
        "add",
        "update",
        "keys",
        "values",
        "items",
        "name",
        "fetch",
        "fetchone",
        "fetchall",
        "commit",
        "rollback",
        "connect",
        "cursor",
        "json",
        "text",
        "status",
        "info",
        "debug",
        "warning",
        "error",
        "exception",
        "submit",
        "result",
        "done",
        "cancel",
        "put",
        "set",
        "delete",
        "publish",
        "subscribe",
        "render",
        "build",
        "check",
        "validate",
        "apply",
        "reset",
        "flush",
        "shape",
        "size",
        "mean",
        "sum",
        "min",
        "max",
        "all",
        "any",
        "copy",
        "sort",
        "append",
        "extend",
        "pop",
        "clear",
    ]
)

Key = tuple[str, str]  # (file path, qualified name)


@dataclass
class Definition:
    """One function, class or method."""

    path: str
    name: str
    kind: str  # "function", "class" or "method"
    text: str
    decorators: list[str] = field(default_factory=list)
    uses: set[Key] = field(default_factory=set)
    used_by: set[Key] = field(default_factory=set)
    by_name: set[Key] = field(default_factory=set)  # users that call a method of this name
    tests: set[str] = field(default_factory=set)


@dataclass
class Module:
    """One parsed Python file: its definitions and what its names point at."""

    path: str
    name: str
    tree: ast.Module
    is_package: bool
    defs: dict[str, ast.AST] = field(default_factory=dict)
    bases: dict[str, list[ast.expr]] = field(default_factory=dict)
    names: dict[str, tuple[str, str, str]] = field(default_factory=dict)


# --- reading the files ---------------------------------------------------------------


def module_name(path: str) -> str:
    """The dotted module name of a file path (``a/b/__init__.py`` is ``a.b``)."""
    parts = path[: -len(".py")].split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def is_program_file(path: str) -> bool:
    """True for a Python file the index lists."""
    if not path.endswith(".py") or path.startswith(_SKIPPED_PREFIXES):
        return False
    return path.split("/", 1)[0] in PROGRAM_FOLDERS


def parse(path: str) -> Module | None:
    """One file as a :class:`Module`, or ``None`` when the file does not parse."""
    source = (REPO / path).read_text(encoding="utf-8", errors="replace")
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    module = Module(path, module_name(path), tree, path.endswith("__init__.py"))
    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            module.defs[node.name] = node
        elif isinstance(node, ast.ClassDef):
            module.defs[node.name] = node
            module.bases[node.name] = node.bases
            for item in node.body:
                if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef):
                    module.defs[f"{node.name}.{item.name}"] = item
    return module


def _import_base(module: Module, node: ast.ImportFrom) -> str:
    """The absolute module an ``from ... import`` line names."""
    if not node.level:
        return node.module or ""
    parts = module.name.split(".")
    if not module.is_package:
        parts = parts[:-1]
    parts = parts[: len(parts) - (node.level - 1)]
    if node.module:
        parts.append(node.module)
    return ".".join(parts)


def bind_names(module: Module, modules: dict[str, Module]) -> None:
    """Fill the module's name table from its own definitions and its imports.

    A value is ``("def", path, name)`` or ``("module", dotted name, "")``. The
    table holds the imports of every scope of the file, a function's included.
    """
    names = module.names
    pending: list[tuple[str, str, str]] = []
    for node in ast.walk(module.tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    names[alias.asname] = ("module", alias.name, "")
                else:
                    head = alias.name.split(".")[0]
                    names[head] = ("module", head, "")
        elif isinstance(node, ast.ImportFrom):
            base = _import_base(module, node)
            for alias in node.names:
                local = alias.asname or alias.name
                dotted = f"{base}.{alias.name}" if base else alias.name
                if dotted in modules:
                    names[local] = ("module", dotted, "")
                else:
                    pending.append((local, base, alias.name))
    for local, base, name in pending:
        names[local] = ("import", base, name)
    for name in module.defs:
        if "." not in name:
            names[name] = ("def", module.path, name)


def _follow(
    target: tuple[str, str, str], modules: dict[str, Module], depth: int = 0
) -> Key | str | None:
    """A name table value as a definition key, a module name, or ``None``."""
    kind, first, second = target
    if kind == "def":
        return (first, second)
    if kind == "module":
        return first
    source = modules.get(first)
    if source is None or depth > 4:
        return None
    if second in source.defs:
        return (source.path, second)
    onward = source.names.get(second)  # a name the module itself imports
    return _follow(onward, modules, depth + 1) if onward else None


class Resolver:
    """Turns an expression of one module into the definition it names."""

    def __init__(self, modules: dict[str, Module]) -> None:
        self.modules = modules
        self.by_path = {m.path: m for m in modules.values()}
        owners: dict[str, list[Key]] = {}
        for module in modules.values():
            for name in module.defs:
                if "." in name:
                    owners.setdefault(name.split(".", 1)[1], []).append((module.path, name))
        self.unique_method = {
            method: keys[0]
            for method, keys in owners.items()
            if len(keys) == 1
            and method not in _COMMON_ATTRS
            and not method.startswith("__")
            and not hasattr(builtins, method)
        }

    def method(self, klass: Key, attr: str, depth: int = 0) -> Key | None:
        """The method ``attr`` of a class, looked up through its base classes."""
        module = self.by_path.get(klass[0])
        if module is None or depth > 6:
            return None
        if f"{klass[1]}.{attr}" in module.defs:
            return (module.path, f"{klass[1]}.{attr}")
        for base in module.bases.get(klass[1], []):
            found = self.resolve(module, base, None)
            owner = self.by_path.get(found[0]) if isinstance(found, tuple) else None
            if isinstance(found, tuple) and owner is not None and found[1] in owner.bases:
                hit = self.method(found, attr, depth + 1)
                if hit:
                    return hit
        return None

    def resolve(self, module: Module, node: ast.expr, klass: str | None) -> Key | str | None:
        """A definition key, a module name, or ``None`` for an expression."""
        if isinstance(node, ast.Name):
            target = module.names.get(node.id)
            return _follow(target, self.modules) if target else None
        if not isinstance(node, ast.Attribute):
            return None
        value = node.value
        if isinstance(value, ast.Name) and value.id in ("self", "cls") and klass:
            return self.method((module.path, klass), node.attr)
        base = self.resolve(module, value, klass)
        if isinstance(base, str):
            dotted = f"{base}.{node.attr}"
            if dotted in self.modules:
                return dotted
            source = self.modules.get(base)
            if source is None:
                return None
            if node.attr in source.defs:
                return (source.path, node.attr)
            onward = source.names.get(node.attr)
            return _follow(onward, self.modules) if onward else None
        if isinstance(base, tuple):
            owner = self.by_path.get(base[0])
            if owner is not None and base[1] in owner.bases:
                return self.method(base, node.attr)
            return None
        return None


# --- the uses ------------------------------------------------------------------------


def _local_names(node: ast.AST) -> set[str]:
    """The parameters and the assigned names of a function, nested scopes included."""
    found: set[str] = set()
    for item in ast.walk(node):
        if isinstance(item, ast.arg):
            found.add(item.arg)
        elif isinstance(item, ast.Name) and isinstance(item.ctx, ast.Store):
            found.add(item.id)
    return found


def references(
    resolver: Resolver, module: Module, node: ast.AST, klass: str | None, by_name: bool
) -> tuple[set[Key], set[str]]:
    """Every definition the code under ``node`` names, and the loose method names.

    ``by_name`` also matches a call on an unknown object by its method name. A
    loose name is an attribute of an unknown object that the script cannot match
    to one class.
    """
    shadowed = _local_names(node) if not isinstance(node, ast.Module | ast.ClassDef) else set()
    found: set[Key] = set()
    loose: set[str] = set()

    def visit(item: ast.AST) -> None:
        if isinstance(item, ast.Name):
            if isinstance(item.ctx, ast.Load) and item.id not in shadowed:
                hit = resolver.resolve(module, item, klass)
                if isinstance(hit, tuple):
                    found.add(hit)
            return
        if isinstance(item, ast.Attribute):
            head = item
            while isinstance(head, ast.Attribute):
                head = head.value
            known = not (isinstance(head, ast.Name) and head.id in shadowed)
            hit = resolver.resolve(module, item, klass) if known else None
            if isinstance(hit, tuple):
                found.add(hit)
                return
            # A name the file imports is a library or a known module: not an object.
            imported = known and isinstance(head, ast.Name) and head.id in module.names
            if hit is None and by_name and not imported:
                if item.attr in resolver.unique_method:
                    found.add(resolver.unique_method[item.attr])
                elif item.attr not in _BUILTIN_ATTRS:
                    loose.add(item.attr)
            visit(item.value)
            return
        if (
            by_name
            and isinstance(item, ast.Call)
            and isinstance(item.func, ast.Name)
            and item.func.id == "getattr"
            and len(item.args) >= 2
            and isinstance(item.args[1], ast.Constant)
            and isinstance(item.args[1].value, str)
        ):
            # getattr(obj, "name") reads obj.name: match it by name too.
            attr = item.args[1].value
            if attr in resolver.unique_method:
                found.add(resolver.unique_method[attr])
            elif attr not in _BUILTIN_ATTRS:
                loose.add(attr)
        for child in ast.iter_child_nodes(item):
            visit(child)

    for child in ast.iter_child_nodes(node):
        visit(child)
    return found, loose


def _scopes(module: Module) -> list[tuple[str, ast.AST, str | None]]:
    """(name, node, class) of each scope of a file: the module level, then each
    definition. A class's scope is its body without its methods."""
    scopes: list[tuple[str, ast.AST, str | None]] = []
    top = ast.Module(
        body=[
            n
            for n in module.tree.body
            if not isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
        ],
        type_ignores=[],
    )
    scopes.append((MODULE_LEVEL, top, None))
    for name, node in module.defs.items():
        if isinstance(node, ast.ClassDef):
            shell = ast.ClassDef(
                name=node.name,
                bases=node.bases,
                keywords=node.keywords,
                decorator_list=node.decorator_list,
                body=[
                    n
                    for n in node.body
                    if not isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)
                ],
            )
            scopes.append((name, shell, name))
        else:
            scopes.append((name, node, name.split(".")[0] if "." in name else None))
    return scopes


def _decorator(node: ast.expr) -> str:
    """A decorator as the text of its name (``router.get``)."""
    if isinstance(node, ast.Call):
        node = node.func
    return ast.unparse(node)


def build() -> dict[str, list[Definition]]:
    """Every definition of every program file, by file path, in source order."""
    paths = file_index.tracked_files()
    program = [p for p in paths if is_program_file(p)]
    tests = [p for p in paths if p.endswith(".py") and p.startswith("tests/")]
    modules: dict[str, Module] = {}
    for path in program:
        parsed = parse(path)
        if parsed is not None:
            modules[parsed.name] = parsed
    for module in modules.values():
        bind_names(module, modules)
    resolver = Resolver(modules)

    table: dict[Key, Definition] = {}
    by_file: dict[str, list[Definition]] = {}
    for module in modules.values():
        rows: list[Definition] = []
        for name, node in module.defs.items():
            kind = (
                "class"
                if isinstance(node, ast.ClassDef)
                else ("method" if "." in name else "function")
            )
            doc = ast.get_docstring(node) or ""  # type: ignore[arg-type]
            row = Definition(
                path=module.path,
                name=name,
                kind=kind,
                text=file_index._first_sentence(doc) if doc.strip() else "",
                decorators=[_decorator(d) for d in getattr(node, "decorator_list", [])],
            )
            table[(module.path, name)] = row
            rows.append(row)
        by_file[module.path] = rows

    loose_users: dict[str, set[Key]] = {}
    for module in modules.values():
        for name, node, klass in _scopes(module):
            user: Key = (module.path, name)
            used_keys, loose = references(resolver, module, node, klass, by_name=True)
            for attr in loose:
                loose_users.setdefault(attr, set()).add(user)
            for used in used_keys:
                if used == user or used not in table:
                    continue
                table[used].used_by.add(user)
                if name != MODULE_LEVEL:
                    table[user].uses.add(used)

    # A test file is one user: the index counts the files, not the test functions.
    scratch = dict(modules)
    for path in tests:
        parsed = parse(path)
        if parsed is None:
            continue
        scratch[parsed.name] = parsed
        bind_names(parsed, scratch)
        for used in references(resolver, parsed, parsed.tree, None, by_name=False)[0]:
            if used in table:
                table[used].tests.add(path)
        del scratch[parsed.name]
    for key, row in table.items():
        if row.kind == "method" and not row.used_by:
            row.by_name = loose_users.get(row.name.split(".", 1)[1], set()) - {key}
    return by_file


# --- the pages -----------------------------------------------------------------------


def _stem(path: str) -> str:
    """A file's short name in a cell: its stem, or its folder for ``__init__.py``."""
    parts = path[: -len(".py")].split("/")
    return parts[-2] if parts[-1] == "__init__" and len(parts) > 1 else parts[-1]


def _label(key: Key, home: str) -> str:
    """A definition's name in a cell: bare in its own file, with the file's stem elsewhere."""
    path, name = key
    if name == MODULE_LEVEL:
        return f"`{_stem(path)}` (module level)"
    return f"`{name}`" if path == home else f"`{_stem(path)}.{name}`"


def _listed(keys: set[Key], home: str) -> str:
    """The names of a cell: the same file's first, then the others, at most ``MAX_LISTED``."""
    ordered = sorted(keys, key=lambda k: (k[0] != home, k[0], k[1]))
    labels = [_label(k, home) for k in ordered[:MAX_LISTED]]
    if len(ordered) > MAX_LISTED:
        labels.append(f"+{len(ordered) - MAX_LISTED} more")
    return ", ".join(labels)


def _used_by_cell(row: Definition) -> str:
    """The "Used by" cell: the users, the count of test files, or the decorator."""
    parts: list[str] = []
    method = row.name.split(".", 1)[1] if row.kind == "method" else ""
    if row.used_by:
        parts.append(_listed(row.used_by, row.path))
    elif row.decorators:
        parts.append("registered by " + ", ".join(f"`@{d}`" for d in row.decorators))
    elif method.startswith("__") and method.endswith("__"):
        parts.append("Python calls it")
    elif row.by_name:
        parts.append("by name: " + _listed(row.by_name, row.path))
    elif method in _BUILTIN_ATTRS:
        parts.append("not traced (a built-in type has this name)")
    if row.tests:
        parts.append(f"{len(row.tests)} test file{'s' if len(row.tests) != 1 else ''}")
    return "; ".join(parts) if parts else "none found"


def slug(title: str) -> str:
    """A stage title as a file name part."""
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def page_name(number: int, title: str) -> str:
    """The file name of one stage's page."""
    return f"{number:02d}-{slug(title)}.md"


def render(by_file: dict[str, list[Definition]]) -> dict[str, str]:
    """Every page of the index, by file name."""
    staged: dict[int, list[tuple[int, str]]] = {}
    for path in by_file:
        spot = file_index.place(path)
        stage, order = spot if spot else (0, 0)
        staged.setdefault(stage, []).append((order, path))

    pages: dict[str, str] = {}
    summary: list[str] = []
    totals = [0, 0, 0]
    for number, title, _summary, _patterns in file_index.STAGES:
        files = [p for _o, p in sorted(staged.get(number, []))]
        files = [p for p in files if by_file[p]]
        if not files:
            continue
        count = sum(len(by_file[p]) for p in files)
        silent = sum(1 for p in files for r in by_file[p] if not r.text)
        name = page_name(number, title)
        summary.append(f"| [{number}. {title}]({name}) | {len(files)} | {count:,} | {silent:,} |")
        totals = [totals[0] + len(files), totals[1] + count, totals[2] + silent]
        out = [
            f"# Function index: {number}. {title}",
            "",
            f"`scripts/docs_function_index.py` writes this page. Do not edit it by hand. "
            f"[The index's first page](README.md) says how to read it. The "
            f"[review path](../code-review-path.md#stage-{number}) says what this stage is.",
            "",
        ]
        for path in files:
            out += [
                f"## `{path}`",
                "",
                f"[Source](../../../{path})",
                "",
                "| Name | What it does | Used by | Uses |",
                "|---|---|---|---|",
            ]
            for row in by_file[path]:
                text = file_index._cell(row.text) if row.text else "*(no docstring)*"
                label = f"`{row.name}`" + (" (class)" if row.kind == "class" else "")
                uses = _listed(row.uses, row.path) if row.uses else "—"
                out.append(f"| {label} | {text} | {_used_by_cell(row)} | {uses} |")
            out.append("")
        pages[name] = "\n".join(out)

    readme = [
        "# Function index",
        "",
        "Every function, class and method of every Python program file: what it does, "
        "what uses it and what it uses. One page per stage of the "
        "[code review path](../code-review-path.md), with one table per file, in the "
        "order of the [file index](../file-index.md).",
        "",
        "`scripts/docs_function_index.py` writes these pages from the code. Do not edit "
        "them by hand. Regenerate them with `python scripts/docs_function_index.py`. "
        "`tests/unit/test_docs_function_index.py` fails when a page differs from the code.",
        "",
        "| Stage | Files | Names | No docstring |",
        "|---|--:|--:|--:|",
        *summary,
        f"| **All** | **{totals[0]}** | **{totals[1]:,}** | **{totals[2]:,}** |",
        "",
        "## How to read a row",
        "",
        "- **Name**: a function, a class, or a method as `Class.method`. A nested function "
        "is part of the function that holds it.",
        "- **What it does**: the first sentence of the docstring. A poor sentence needs a "
        "better docstring, not an edit here.",
        "- **Used by**: the functions that name it. A name with no file is in the same "
        "file; `file.name` is in another file. `(module level)` is code outside any "
        "function. The cell then counts the test files that use it. `registered by` shows "
        "the decorator of a function that only a framework calls. `none found` is a "
        "function to check: it is dead code, or its user finds it at run time.",
        "- **Used by, the weaker answers**: `by name:` lists the functions that call a "
        "method of this name on an object of unknown class; another class with the same "
        "method name gets the same list. `Python calls it` marks a special method "
        "(`__init__`). `not traced` marks a method whose name a built-in type also has "
        "(`get`), so the script cannot tell the calls apart.",
        f"- **Uses**: the program's own functions and classes that it names. A cell lists "
        f"at most {MAX_LISTED} names.",
        "",
        "## What the script cannot see",
        "",
        "The script reads the code and does not run it.",
        "",
        "- A call on an object of unknown class (`sampler.draw(...)`) is matched by the "
        "method's name, and only when one class in the program defines that name and no "
        "built-in type does. A method name that two classes share gets no such match.",
        "- A name built at run time (a table of strings) is not followed. A "
        '`getattr(obj, "name")` with the name written out is followed.',
        "- The index leaves out the tests, the database migrations and the frontend.",
        "",
    ]
    pages["README.md"] = "\n".join(readme)
    return pages


def stale_pages(pages: dict[str, str]) -> list[str]:
    """The pages whose committed text differs, and the committed pages that are extra."""
    stale = [
        name
        for name, text in pages.items()
        if not (OUT_DIR / name).is_file() or (OUT_DIR / name).read_text(encoding="utf-8") != text
    ]
    extra = (
        [p.name for p in OUT_DIR.glob("*.md") if p.name not in pages] if OUT_DIR.is_dir() else []
    )
    return sorted(stale + extra)


def main(argv: list[str] | None = None) -> int:
    """Write the pages, or check them with ``--check``."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("--check", action="store_true", help="exit 1 when a page is stale")
    args = parser.parse_args(argv)
    pages = render(build())
    if args.check:
        stale = stale_pages(pages)
        if stale:
            print("stale function index pages: " + ", ".join(stale))
            print("run: python scripts/docs_function_index.py")
            return 1
        print(f"the function index is current ({len(pages)} pages)")
        return 0
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for old in OUT_DIR.glob("*.md"):
        if old.name not in pages:
            old.unlink()
    for name, text in pages.items():
        (OUT_DIR / name).write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {len(pages)} pages to {OUT_DIR.relative_to(REPO).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
