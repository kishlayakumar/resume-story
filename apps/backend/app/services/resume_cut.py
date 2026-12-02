"""Cutting a master CV down to what one job's resume keeps. No LLM.

A resume written for a job is short. The agent keeps what shows how the person
would add value to that employer and leaves the rest of the master CV out. The
save checks a tailored resume against its source entry by entry and refuses
anything missing, which is right when nothing is meant to be left out and
makes a short resume from a long master CV impossible.

So when the caller says the resume is cut, this module first makes the source
the same shape as what was kept, **by deletion only**. The usual check then
runs against that cut source, as strict as ever: titles, employers and dates
cannot change, a kept bullet cannot gain a number, nothing can be added.

What may be left out:

* bullets of any entry (a role may shrink to its title line);
* whole projects and whole items of a custom section;
* skills, languages, certifications and awards;
* a whole section, by hiding it (the content stays in the resume's data, so
  the user can show it again in the editor).

What may not: a role or a degree. Every one stays, so the work history has no
hole in it. The summary and the contact details stay too.
"""

from __future__ import annotations

import copy
from typing import Any

from app.services.resume_preservation import (
    _matching_source_index,
    _normalized,
    _normalized_candidate_rows,
    _novel_numbers,
    _similarity,
)

#: Sections a resume always shows. The rest may be hidden for a job.
ALWAYS_SHOWN: frozenset[str] = frozenset(
    {"personalInfo", "summary", "workExperience", "education"}
)
_ADDITIONAL_LISTS: tuple[str, ...] = (
    "technicalSkills",
    "languages",
    "certificationsTraining",
    "awards",
)


def _kept_rows(source_rows: list[Any], candidate_rows: Any) -> list[int]:
    """Which rows of the source the candidate's rows are rewrites of.

    Each kept row claims the source row it resembles most, and a source row that
    holds the kept row's numbers is preferred over one that does not: a number
    in a bullet has to come from the bullet it was rewritten from.
    """
    kept = _normalized_candidate_rows(candidate_rows)
    if len(kept) >= len(source_rows):
        return list(range(len(source_rows)))
    pairs = sorted(
        (
            (
                not _novel_numbers(str(source_row), row),
                _similarity(str(source_row), row),
                -source_index,
                -row_index,
            )
            for row_index, row in enumerate(kept)
            for source_index, source_row in enumerate(source_rows)
        ),
        reverse=True,
    )
    taken_rows: set[int] = set()
    chosen: set[int] = set()
    for _numbers_held, _score, negative_source, negative_row in pairs:
        source_index, row_index = -negative_source, -negative_row
        if row_index in taken_rows or source_index in chosen:
            continue
        taken_rows.add(row_index)
        chosen.add(source_index)
    return sorted(chosen)


def _cut_entry(
    source_entry: dict[str, Any], candidate_entry: dict[str, Any], tally: dict[str, int]
) -> dict[str, Any]:
    entry = copy.deepcopy(source_entry)
    rows = source_entry.get("description")
    if not isinstance(rows, list):
        return entry
    keep = _kept_rows(rows, candidate_entry.get("description"))
    tally["of"] += len(rows)
    tally["kept"] += len(keep)
    entry["description"] = [rows[index] for index in keep]
    styles = source_entry.get("descriptionStyles")
    if isinstance(styles, list):
        entry["descriptionStyles"] = [
            styles[index] for index in keep if index < len(styles)
        ]
    return entry


def _cut_entries(
    source_entries: Any,
    candidate_entries: Any,
    section: str,
    *,
    may_drop: bool,
    tally: dict[str, int],
    dropped: list[str],
    label: str,
) -> Any:
    """The source's entries without what the candidate left out."""
    if not isinstance(source_entries, list):
        return copy.deepcopy(source_entries)
    dicts = [entry for entry in source_entries if isinstance(entry, dict)]
    available = set(range(len(dicts)))
    matched: dict[int, dict[str, Any]] = {}
    for candidate_entry in (
        candidate_entries if isinstance(candidate_entries, list) else []
    ):
        if not isinstance(candidate_entry, dict):
            continue
        found = _matching_source_index(candidate_entry, dicts, available, section)
        if found is None:
            continue
        available.remove(found)
        matched[found] = candidate_entry

    result: list[Any] = []
    for position, entry in enumerate(dicts):
        if position in matched:
            result.append(_cut_entry(entry, matched[position], tally))
            continue
        rows = entry.get("description")
        count = len(rows) if isinstance(rows, list) else 0
        tally["of"] += count
        if may_drop:
            name = entry.get("name") or entry.get("title") or entry.get("company") or ""
            dropped.append(f"{label}: {name}".strip(": "))
        else:
            # A role or a degree the candidate lost: left in, so the check that
            # follows reports it missing.
            tally["kept"] += count
            result.append(copy.deepcopy(entry))
    return result


def _cut_list(source_items: Any, candidate_items: Any) -> tuple[Any, int]:
    """The source's strings the candidate still has, in the source's order."""
    if not isinstance(source_items, list):
        return copy.deepcopy(source_items), 0
    remaining: dict[str, int] = {}
    for item in candidate_items if isinstance(candidate_items, list) else []:
        if isinstance(item, str):
            key = _normalized(item)
            remaining[key] = remaining.get(key, 0) + 1
    kept: list[Any] = []
    left_out = 0
    for item in source_items:
        key = _normalized(item) if isinstance(item, str) else None
        if key is not None and remaining.get(key, 0) > 0:
            remaining[key] -= 1
            kept.append(item)
        elif key is not None:
            left_out += 1
        else:
            kept.append(item)
    return kept, left_out


def _cut_section_meta(source_meta: Any, candidate_meta: Any, hidden: list[str]) -> Any:
    """The source's section list, with the candidate's choice of what to show."""
    if not isinstance(source_meta, list):
        return copy.deepcopy(source_meta)
    shown: dict[str, bool] = {}
    for item in candidate_meta if isinstance(candidate_meta, list) else []:
        if isinstance(item, dict) and isinstance(item.get("isVisible"), bool):
            shown[str(item.get("id"))] = item["isVisible"]
    result = copy.deepcopy(source_meta)
    for item in result:
        if not isinstance(item, dict) or item.get("key") in ALWAYS_SHOWN:
            continue
        wanted = shown.get(str(item.get("id")))
        if wanted is None:
            continue
        if item.get("isVisible", True) and not wanted:
            hidden.append(str(item.get("displayName") or item.get("key") or ""))
        item["isVisible"] = wanted
    return result


def cut_source(
    source: dict[str, Any], candidate: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """(``source`` without what ``candidate`` left out, a count of what that was).

    Nothing is taken from the candidate except its choice of what to keep: the
    cut source holds the source's own words. Checking the candidate against it
    then catches every change that is not a cut.
    """
    cut = copy.deepcopy(source)
    # Bullets per section, so those in a section that ends up hidden can be told apart.
    tallies: dict[str, dict[str, int]] = {}

    def tally_for(key: str) -> dict[str, int]:
        return tallies.setdefault(key, {"kept": 0, "of": 0})

    dropped: list[str] = []
    hidden: list[str] = []

    cut["workExperience"] = _cut_entries(
        source.get("workExperience"),
        candidate.get("workExperience"),
        "workExperience",
        may_drop=False,
        tally=tally_for("workExperience"),
        dropped=dropped,
        label="Experience",
    )
    cut["personalProjects"] = _cut_entries(
        source.get("personalProjects"),
        candidate.get("personalProjects"),
        "personalProjects",
        may_drop=True,
        tally=tally_for("personalProjects"),
        dropped=dropped,
        label="Projects",
    )

    names = {
        str(item.get("key")): str(item.get("displayName") or item.get("key"))
        for item in source.get("sectionMeta") or []
        if isinstance(item, dict)
    }
    source_custom = source.get("customSections")
    candidate_custom = candidate.get("customSections")
    if isinstance(source_custom, dict):
        candidate_sections = (
            candidate_custom if isinstance(candidate_custom, dict) else {}
        )
        for key, section in source_custom.items():
            candidate_section = candidate_sections.get(key)
            if (
                not isinstance(section, dict)
                or section.get("sectionType") != "itemList"
                or not isinstance(candidate_section, dict)
            ):
                continue
            cut["customSections"][key]["items"] = _cut_entries(
                section.get("items"),
                candidate_section.get("items"),
                "customItems",
                may_drop=True,
                tally=tally_for(key),
                dropped=dropped,
                label=names.get(key, key),
            )

    listed = 0
    source_additional = source.get("additional")
    candidate_additional = candidate.get("additional")
    if isinstance(source_additional, dict):
        candidate_lists = (
            candidate_additional if isinstance(candidate_additional, dict) else {}
        )
        for field in _ADDITIONAL_LISTS:
            if field not in source_additional:
                continue
            cut["additional"][field], left_out = _cut_list(
                source_additional.get(field), candidate_lists.get(field)
            )
            listed += left_out

    if "sectionMeta" in source:
        cut["sectionMeta"] = _cut_section_meta(
            source.get("sectionMeta"), candidate.get("sectionMeta"), hidden
        )

    unseen = {
        str(item.get("key"))
        for item in cut.get("sectionMeta") or []
        if isinstance(item, dict) and item.get("isVisible") is False
    }
    return cut, {
        # On the page: a bullet kept inside a hidden section is not counted here.
        "bullets_shown": sum(
            tally["kept"] for key, tally in tallies.items() if key not in unseen
        ),
        "bullets_in_hidden_sections": sum(
            tally["kept"] for key, tally in tallies.items() if key in unseen
        ),
        "bullets_in_source": sum(tally["of"] for tally in tallies.values()),
        "entries_left_out": dropped,
        "list_items_left_out": listed,
        "sections_hidden": hidden,
    }
