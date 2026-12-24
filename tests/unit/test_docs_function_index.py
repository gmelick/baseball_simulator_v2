"""Doc guard: the function index matches the code.

``scripts/docs_function_index.py`` writes ``docs/technical/function-index/``: every
function, class and method of every Python program file, with what uses it and
what it uses. This test builds the pages again from the checkout. It fails when
a committed page differs: a function was added, removed or renamed, its first
docstring sentence changed, or a function gained or lost a user. The fix is
``python scripts/docs_function_index.py``.

The test needs ``git`` and a git checkout. It skips without them: the app image
has neither, so the container lane skips it and CI runs it.
"""

from __future__ import annotations

import shutil

import pytest
from tests.script_loader import REPO, load_script

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None or not (REPO / ".git").exists(),
    reason="the function index reads git ls-files; this run has no git checkout",
)


@pytest.fixture(scope="module")
def index_module():
    return load_script("docs_function_index")


@pytest.fixture(scope="module")
def pages(index_module):
    return index_module.render(index_module.build())


def test_the_function_index_is_current(index_module, pages) -> None:
    stale = index_module.stale_pages(pages)
    assert not stale, (
        f"docs/technical/function-index/ is stale ({', '.join(stale)}). "
        "Run: python scripts/docs_function_index.py"
    )


def test_every_program_folder_has_rows(index_module) -> None:
    by_file = index_module.build()
    folders = {path.split("/", 1)[0] for path, rows in by_file.items() if rows}
    assert folders == set(index_module.PROGRAM_FOLDERS)


def test_a_known_function_shows_its_user_and_what_it_uses(index_module) -> None:
    by_file = index_module.build()
    rows = {row.name: row for row in by_file["betting/pricing.py"]}
    devig = rows["devig"]
    assert devig.text, "devig has a docstring sentence"
    assert ("betting/pricing.py", "implied_prob_from_american") in devig.uses
    assert devig.used_by, "another function uses devig"
    assert devig.tests, "a test file uses devig"
