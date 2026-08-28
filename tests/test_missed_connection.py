"""missed_connection pervasive-tag filter.

Locks the fix in docs/design/optimize-suggestions-reprise.md: a tag carried by
most notes *within a project unit* is structural (project/section label), not
a connection signal, so siblings sharing only it must not raise
missed_connection. Specific shared tags (incl. across projects) still surface.

Lever 1 (2026-08) adds nearest-common-ancestor (NCA) folder pervasiveness: a
shared tag is also dropped when it is structural at the folder the pair
actually shares, even if the coarse project unit does not flag it. The NCA
rule is strict majority (worn by >half the folder's notes), so small subfolders
don't mis-read every shared tag as structural.

These tests build their own throwaway vault so the behaviour is deterministic
and not sensitive to fixtures' pre-existing notes. Folder sizes are kept large
enough (>=4 notes at the NCA; a `system` unit of ~64 notes so the 20% unit
threshold is 12, well above the specific-tag counts) to avoid degenerate cases
where any shared tag looks universal.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from vault import maintain


def _write(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text.lstrip(), encoding="utf-8")


def _seed(v: Path) -> None:
    (v / ".vault").mkdir(parents=True)
    (v / ".vault/config.yaml").write_text(
        "fields:\n"
        "  type: {required: true, allowed: [note, work]}\n"
        "  kind: {required: true, multi: true, allowed: [concept, premise]}\n"
        "  status: {required: true, allowed: [draft]}\n"
        "  tags: {required: true, multi: true}\n"
        "  created: {required: true, format: date}\n",
        encoding="utf-8",
    )


def _fillers(v: Path, n: int) -> None:
    """`n` distinct filler notes under system/other so the `system` unit is
    large enough that specific tags stay below the 20% unit threshold."""
    for i in range(n):
        _write(v / f"system/other/{i:03d}.md", """---
type: note
kind: [concept]
status: draft
tags: [filler-{i}]
created: 2026-08-02
---
Body.
""")


class TestMissedConnectionPervasive:
    def test_project_wide_label_not_a_missed_connection(self, tmp_path: Path):
        # Two sibling notes in a work/.../projects/<name> unit that share only
        # the project label + a section label. Before the filter this raised a
        # missed_connection (the ~50 boilerplate suggestions across TV Series /
        # short stories). After, it must not.
        v = tmp_path
        _seed(v)
        unit = v / "work/creative/projects/tv-series"
        _write(unit / "01-premise/the-central-irony.md", """---
type: note
kind: [premise]
status: draft
tags: [the-writing-is-on-the-wall, tv-series, premise]
created: 2026-08-02
---
Body.
""")
        _write(unit / "01-premise/the-event.md", """---
type: note
kind: [premise]
status: draft
tags: [the-writing-is-on-the-wall, tv-series, premise]
created: 2026-08-02
---
Body.
""")
        findings = maintain.run_suggestions(v, "vault_manager", None)
        mc = [f for f in findings if f["check"] == "missed_connection"]
        assert not any(
            f["path"].startswith("work/creative/projects/tv-series/")
            for f in mc
        ), "project/section labels must not generate missed_connection noise"

    def test_specific_shared_tag_still_surfaces(self, tmp_path: Path):
        # A SPECIFIC (non-pervasive) tag shared across two different project
        # units is real resonance and must still raise missed_connection. The
        # rule requires >= 2 shared content tags, so give the pair two specific
        # tags (grief + memory) that are NOT pervasive in either unit AND not a
        # strict majority at their nearest-common-ancestor folder. Two sibling
        # projects with distinct tags make the NCA folder ('work/creative/
        # projects') 4 notes, so grief/memory are only 2/4 (not a majority) --
        # the degenerate 2-note case would mis-read them as structural. This is
        # the cross-project resonance the design doc keeps; Lever 1 must not
        # suppress it.
        v = tmp_path
        _seed(v)
        _write(v / "work/creative/projects/alpha/a.md", """---
type: note
kind: [concept]
status: draft
tags: [grief, memory]
created: 2026-08-02
---
Body A.
""")
        _write(v / "work/creative/projects/beta/b.md", """---
type: note
kind: [concept]
status: draft
tags: [grief, memory]
created: 2026-08-02
---
Body B.
""")
        _write(v / "work/creative/projects/gamma/c.md", """---
type: note
kind: [concept]
status: draft
tags: [gamma-only]
created: 2026-08-02
---
Body C.
""")
        _write(v / "work/creative/projects/delta/d.md", """---
type: note
kind: [concept]
status: draft
tags: [delta-only]
created: 2026-08-02
---
Body D.
""")
        findings = maintain.run_suggestions(v, "vault_manager", None)
        mc = [f for f in findings if f["check"] == "missed_connection"]
        assert any(
            f["path"].endswith("alpha/a.md") and "grief" in f["suggestion"]
            for f in mc
        ), "specific shared tag across units should still surface"

    def test_pervasive_threshold_is_deterministic(self, tmp_path: Path):
        # The filter is fixed (ratio + minimum), not learned. In a 4-note
        # unit a tag on >= 2 (max(2, int(4*0.2)=0) = 2) notes is pervasive; a
        # tag on 1 note is not. Asserts the math, not vault behaviour.
        notes = [
            type("N", (), {"tags": ["x", "y"], "path": f"work/creative/projects/u/{i}.md"})()
            for i in range(4)
        ]
        pervasive = maintain._pervasive_tags(
            notes, maintain.MISSING_CONNECTION_PERVASIVE_RATIO,
            maintain.MISSING_CONNECTION_PERVASIVE_MIN)
        assert pervasive == {"x", "y"}

    def test_project_unit_groups_by_project_folder(self):
        assert maintain._project_unit(
            "work/creative/projects/tv-series/01-premise/x.md"
        ) == "work/creative/projects/tv-series"
        assert maintain._project_unit("system/handbook/foo.md") == "system"
        assert maintain._project_unit("README.md") == "README.md"

    def test_nca_folder_uses_strict_majority(self):
        # _folder_pervasive must drop a tag only when worn by >half the folder's
        # notes, independent of MISSING_CONNECTION_PERVASIVE_MIN. A 2/4 tag is
        # NOT a majority (it is a specific theme); a 3/4 or 2/2 tag is.
        notes = (
            [type("N", (), {"tags": ["specific", "label"], "path": f"system/decisions/{i}.md"})()
             for i in range(2)]
            + [type("N", (), {"tags": ["label"], "path": f"system/decisions/extra{i}.md"})()
               for i in range(2)]
        )
        perv = maintain._folder_pervasive(
            notes, maintain.MISSING_CONNECTION_PERVASIVE_RATIO,
            maintain.MISSING_CONNECTION_PERVASIVE_MIN)
        # 4 notes in system/decisions: label 4/4 (majority), specific 2/4 (not).
        assert perv.get("system/decisions") == {"label"}, perv


class TestNcaPervasiveness:
    """Lever 1 (2026-08): a shared tag is structural at the nearest-common-
    ancestor folder too, not only at the coarse project unit.

    This is the regression lock for the 4/5 missed_connection noise: section
    labels universal within a subfolder (e.g. ``system/decisions``) but rare
    across the whole top-level tree (the unit) used to trip the rule on every
    sibling pair. The NCA filter drops them.
    """

    def test_section_label_pervasive_in_subfolder_not_unit(self, tmp_path: Path):
        # Make the unit (system) large enough that the subfolder's label is
        # NOT pervasive at the unit level, but IS at the subfolder. Without
        # Lever 1 the two subfolder siblings sharing only that label would
        # raise missed_connection; with it they must not.
        v = tmp_path
        _seed(v)
        # 60 filler notes in another system subfolder -> system unit = 64 notes
        # -> 20% threshold = 12, so 3 decisions notes are NOT unit-pervasive;
        # but at the system/decisions subfolder (3 notes) decisions is 3/3
        # (strict majority) -> dropped. A 3rd subfolder note wears a different
        # tag so the folder has >2 notes (majority rule, not the 2/2 degenerate
        # case).
        _fillers(v, 60)
        _write(v / "system/decisions/a.md", """---
type: note
kind: [concept]
status: draft
tags: [decisions, maintenance]
created: 2026-08-02
---
Body A.
""")
        _write(v / "system/decisions/b.md", """---
type: note
kind: [concept]
status: draft
tags: [decisions, maintenance]
created: 2026-08-02
---
Body B.
""")
        _write(v / "system/decisions/c.md", """---
type: note
kind: [concept]
status: draft
tags: [decisions, other-x]
created: 2026-08-02
---
Body C.
""")
        findings = maintain.run_suggestions(v, "vault_manager", None)
        mc = [f for f in findings if f["check"] == "missed_connection"]
        assert not any(
            f["path"].endswith("system/decisions/a.md")
            for f in mc
        ), "section label pervasive only in subfolder must not raise missed_connection"

    def test_specific_theme_across_subfolders_still_surfaces(self, tmp_path: Path):
        # Counterpart guard: a SPECIFIC tag (not a section label) shared by a
        # pair in DIFFERENT subfolders of a common parent must still raise. Use
        # tags that are NOT unit-pervasive in `system` (system unit = 64 notes,
        # threshold 12; 4 motif notes < 12). At the NCA (system, 64 notes) the
        # specific tag is 4/64 -> not a strict majority -> not dropped. Two
        # shared specific tags -> raise.
        v = tmp_path
        _seed(v)
        _fillers(v, 60)
        _write(v / "system/decisions/a.md", """---
type: note
kind: [concept]
status: draft
tags: [motif-x, motif-y]
created: 2026-08-02
---
Body A.
""")
        _write(v / "system/decisions/b.md", """---
type: note
kind: [concept]
status: draft
tags: [motif-x, motif-y]
created: 2026-08-02
---
Body B.
""")
        _write(v / "system/handbook/c.md", """---
type: note
kind: [concept]
status: draft
tags: [motif-x, motif-y]
created: 2026-08-02
---
Body C.
""")
        _write(v / "system/handbook/d.md", """---
type: note
kind: [concept]
status: draft
tags: [motif-x, motif-y]
created: 2026-08-02
---
Body D.
""")
        findings = maintain.run_suggestions(v, "vault_manager", None)
        mc = [f for f in findings if f["check"] == "missed_connection"]
        # a (system/decisions) <-> c (system/handbook): NCA = system (64 notes),
        # motif-x/motif-y 4/64 each -> not a majority -> pair must raise.
        assert any(
            f["path"].endswith("system/decisions/a.md")
            and f["partner"].endswith("system/handbook/c.md")
            for f in mc
        ), "specific-theme pair across subfolders must still raise"
