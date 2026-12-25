"""Works out whether one user can apply, from what the opening states and their profile.

A rule the opening does not state is never assumed: the answer is then "unclear".
"""

import re
from collections.abc import Sequence
from functools import lru_cache
from typing import Protocol

from app.enums import Eligibility


class Rules(Protocol):
    eligible_batches: Sequence[int]
    eligible_branches: Sequence[str]
    eligible_semesters: Sequence[int]
    min_cpi: float | None
    eligibility_text: str


class Student(Protocol):
    batch_year: int | None
    branch: str | None
    semester: int | None
    cpi: float | None


_BRANCHES = {
    code: re.compile(pattern)
    for code, pattern in {
        "cse": r"\bcs\b|\bcse\w*|\bcomp(uter)? sci|\bcomputer (and communication )?engineering\b|"
        r"\bcomputers?$|\bcomputing\b|\bsoftware engineering\b",
        "it": r"\bit\b|\binformation (technology|science)|\binfotech\b",
        "ai": r"\bai\b|\baiml\b|\baids\b|\baid\b|\bml\b|\bds\b|\bartificial intelligence\b|"
        r"\bmachine learning\b|\bdata science\b",
        "cyber": r"\bcyber ?security\b|\binformation security\b",
        "ece": r"\bece\b|\bec\b|\bextc\b|\bentc\b|\be and tc\b|"
        r"\belectronics?( and| &)? (tele)?comm|(?<!electrical and )(?<!electrical )"
        r"\belectronics( engineering)?$|\bvlsi\b",
        "ee": r"\bee\b|\beee\b|\belectrical\b",
        "instrumentation": r"\bei\b|\beie\b|\binstrumentation\b",
        "mechanical": r"\bme\b|\bmech(anical)?\b",
        "civil": r"\bcivil\b",
        "chemical": r"\bchem(ical)?\b",
        "aerospace": r"\baerospace\b|\baeronautical\b",
        "metallurgy": r"\bmetallurg|\bmaterials?\b",
        "biotech": r"\bbio ?tech|\bbiomedical\b|\bbioengineering\b",
        "maths": r"\bmath(s|ematics)?\b|\bmnc\b|\bstatistics\b",
        "physics": r"\bphysics\b",
        "production": r"\bproduction\b|\bindustrial engineering\b|\bmanufacturing\b",
        "design": r"\bdesign\b|\barchitecture\b",
        "management": r"\bmba\b|\bmanagement\b",
    }.items()
}
_ALL = re.compile(
    r"^(all|any|every|open to all|stem|engineering|(b ?tech|be|b e)( be| b ?tech)?|be b ?tech)$|"
    r"\b(all|any|every) (the )?(engineering |b ?tech |ug |undergraduate |technical )?"
    r"(branch|branches|discipline|disciplines|stream|streams|department|departments|"
    r"specialisations?|specializations?|majors?|degree|degrees|fields?|backgrounds?)\b"
)
_LOOSE = re.compile(
    r"\b(related|allied|equivalent|similar|relevant|other|others|etc|except|excluding|non|not)\b"
)
# Whether "CSE" covers a course such as "AI and Data Science" differs from one college to another.
_NEAR_CSE = frozenset({"cse", "ai", "cyber"})
_CIRCUIT = re.compile(r"\bcircuit(al)?\b")


@lru_cache(maxsize=2048)
def _plain(name: str) -> str:
    text = name.casefold().replace("&", " and ").replace(".", "")
    return re.sub(r"[^\w]+", " ", text).strip()


@lru_cache(maxsize=2048)
def branch_codes(name: str) -> frozenset[str]:
    """CSE, "CS" and "Computer Science and Engineering" all give the same code."""
    text = _plain(name)
    if _CIRCUIT.search(text):
        return frozenset({"cse", "it", "ai", "cyber", "ece", "ee", "instrumentation"})
    return frozenset(code for code, pattern in _BRANCHES.items() if pattern.search(text))


def branch_allowed(allowed: Sequence[str], branch: str) -> bool | None:
    """None when the wording is too loose to be sure."""
    mine, my_codes = _plain(branch), branch_codes(branch)
    unsure = not my_codes
    for name in allowed:
        text = _plain(name)
        if not text:
            continue
        if _LOOSE.search(text):
            # "CS or related fields" surely covers CSE. "All except civil" is left to the reader.
            excepts = re.search(r"\b(except|excluding|non|not)\b", text)
            if not excepts and branch_codes(name) & my_codes:
                return True
            unsure = True
        elif text == mine or _ALL.search(text) or branch_codes(name) & my_codes:
            return True
        elif not branch_codes(name) or (branch_codes(name) & _NEAR_CSE and my_codes & _NEAR_CSE):
            unsure = True
    return None if unsure else False


def _listed(values: Sequence[object]) -> str:
    words = [str(v) for v in values]
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


def _number(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def check(opening: Rules, student: Student | None) -> tuple[Eligibility, str]:
    """The answer and a short reason. One rule that is not met settles it."""
    batches = sorted(set(opening.eligible_batches or ()))
    branches = [b for b in opening.eligible_branches or () if b.strip()]
    semesters = sorted(set(opening.eligible_semesters or ()))
    min_cpi = opening.min_cpi

    batch = student.batch_year if student else None
    branch = (student.branch or "").strip() if student else ""
    semester = student.semester if student else None
    cpi = student.cpi if student else None

    branch_ok = branch_allowed(branches, branch) if branches and branch else None

    if batches and batch is not None and batch not in batches:
        word = "batch" if len(batches) == 1 else "batches"
        return Eligibility.ineligible, f"For the {_listed(batches)} {word}; you are {batch}"
    if semesters and semester is not None and semester not in semesters:
        word = "semester" if len(semesters) == 1 else "semesters"
        return (
            Eligibility.ineligible,
            f"For {word} {_listed(semesters)}; you are in semester {semester}",
        )
    if branches and branch and branch_ok is False:
        return Eligibility.ineligible, f"For {_listed(branches)}; you are {branch}"
    if min_cpi is not None and cpi is not None and cpi < min_cpi:
        return (
            Eligibility.ineligible,
            f"Needs a CPI of {_number(min_cpi)} or more; yours is {_number(cpi)}",
        )

    if not (batches or branches or semesters or min_cpi is not None):
        if (opening.eligibility_text or "").strip():
            return Eligibility.unclear, "Read who can apply to check this"
        return Eligibility.unclear, "Doesn't say who can apply"

    missing = [
        name
        for name, needed in (
            ("batch year", batches and batch is None),
            ("semester", semesters and semester is None),
            ("branch", branches and not branch),
            ("CPI", min_cpi is not None and cpi is None),
        )
        if needed
    ]
    if missing:
        return (
            Eligibility.unclear,
            f"Add your {_listed(missing)} in your profile to check this",
        )
    if branches and branch_ok is None:
        return Eligibility.unclear, f"For {_listed(branches)}. Check that this covers {branch}"
    if not (batches or semesters):
        return Eligibility.unclear, "Doesn't say which batch can apply"

    if batches:
        return Eligibility.eligible, f"Open to the {batch} batch"
    return Eligibility.eligible, f"Open to semester {semester}"
