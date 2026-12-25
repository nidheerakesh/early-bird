"""Reads a job title and location. Rules only: when nothing matches, the answer is "other"."""

import re

from app.enums import OpeningType, RoleCategory, WorkMode
from app.openings import places

_INTERN = re.compile(
    r"\b(interns?|internships?|apprentice(ship)?s?|co-?op|industrial training|"
    r"(summer|winter) (trainee|training))\b",
    re.I,
)
# Someone who runs an internship programme is not an intern.
_RUNS_INTERNS = re.compile(
    r"\bintern(ship)?s?\b[\s\w]{0,20}\b(manager|coordinator|recruiter|director)\b|"
    r"\b(manager|coordinator|recruiter|director|head)\b.*\b(internships|interns)\b",
    re.I,
)
_SENIOR = re.compile(
    r"\b(senior|sr|snr|staff|principal|lead|leader|manager|director|head|vp|avp|svp|"
    r"(vice )?president|chief|cto|architect|distinguished|expert|smts|"
    r"mid[- ]?(level|senior)|experienced|post[- ]?doc(toral)?)\b|\bfellow\b",
    re.I,
)
# These hold a senior-sounding word but are open to graduates.
_NOT_SENIOR = re.compile(
    r"\bmembers? of (the )?technical staff\b|\b(junior|jr\.?|project|student) (research )?fellow\b",
    re.I,
)
_ROLE_WORD = (
    r"(engineer|engineering|developer|programmer|scientist|analyst|sde|sdet|swe|sre|mts|qa|"
    r"researcher|associate|technical staff|dev)"
)
_LEVEL = re.compile(
    # "Software Engineer 2", "SDE-2", "SDE2", but not "Developer 3 months"
    rf"\b{_ROLE_WORD}[\s,(–-]*[2-9]\b(?!\s*[-–+]?\s*\d*\s*(months?|mos?|weeks?|days?|years?|yrs?|"
    r"positions?|posts?|openings?|roles?|vacanc|d\b|x\b))|"
    rf"\b{_ROLE_WORD}[\s,(–-]*(v|vi|vii)\b|"
    r"\b(ii|iii|iv)\b|\b(level|grade|band)[\s-]*[2-9]\b|\bic-?[3-9]\b|\bl-?[4-9]\b",
    re.I,
)
# "SDE I/II" takes people at the first level too.
_FIRST_LEVEL = re.compile(r"\b(i|1)\s*(/|,|&|-|–|or|and|to)\s*(sde[\s-]*)?(ii|2|iii|3)\b", re.I)
_YEARS = re.compile(
    r"\b(\d{1,2})(?:\s*\+|\s*(?:-|–|to)\s*\d{1,2}\s*\+?)\s*(?:years?|yrs?)\b|"
    r"\b(\d{1,2})\s*(?:years?|yrs?)\W+(?:of )?exp",
    re.I,
)

_NOT_TECHNICAL = re.compile(
    r"\b(sales|account (executive|manager|director)|marketing|recruit(er|ing|ment)|talent|legal|"
    r"counsel|finance|financial|accountant|accounting|human resources|hr|customer success|"
    r"business development|public relations|content writer|copywriter|procurement|"
    r"data[- ]?entry|data[- ]?cent(er|re)s?|"
    r"(market|user|ux|equity|clinical|legal) research(er)?)\b",
    re.I,
)
_TECHNICAL_ROLE = re.compile(
    r"\b(software|sde|swe|sdet|developer|programmer|data (scien|engineer|analy)\w*|"
    r"machine learning|(ml|ai|platform|back[ -]?end|front[ -]?end|full[ -]?stack) engineer\w*)\b",
    re.I,
)
_NEVER_TECHNICAL = re.compile(r"\b(pre-?)?sales engineer|\bdata[- ]?entry\b", re.I)
_CATEGORIES = tuple(
    (category, re.compile(pattern, re.I))
    for category, pattern in (
        (
            RoleCategory.ml,
            r"machine learning|deep learning|artificial intelligence|\bmlops\b|\bml\b|\bai\b|"
            r"\bgen ?ai\b|\baiml\b|\bllms?\b|\bnlp\b|natural language|computer vision|"
            r"applied scien|reinforcement learning",
        ),
        (RoleCategory.research, r"\bresearch"),
        (
            RoleCategory.data,
            r"\bdata\b|\banalytics\b|business intelligence|\bbi\b|statistic(s|al|ian)|\betl\b",
        ),
        (
            RoleCategory.software,
            r"software|\bsde\b|\bsde-?\d|\bsdet\b|\bswe\b|developer|programmer|programming|"
            r"full[ -]?stack|back[ -]?end|front[ -]?end|\bandroid\b|\bios\b|devops|devsecops|"
            r"site reliability|\bsre\b|firmware|embedded|computer science|cyber ?security|"
            r"information security|blockchain|members? of (the )?technical staff|\bmts\b|"
            r"quality assurance|\bqa\b|(web|app|application|game|mobile) development|"
            r"open[- ]source|\b(python|java|javascript|typescript|golang|kotlin|react|node\.?js)\b|"
            r"c\+\+|\b(cloud|platform|security|systems|test|testing|web|mobile|infrastructure|"
            r"product|application|applications|automation|integration|release|build|network|"
            r"database|algorithms?|forward deployed) (engineer|engineering|intern)\b",
        ),
    )
)


def job_type(title: str) -> OpeningType:
    if _INTERN.search(title) and not _RUNS_INTERNS.search(title):
        return OpeningType.internship
    return OpeningType.job


def role_category(title: str) -> RoleCategory:
    if _NEVER_TECHNICAL.search(title):
        return RoleCategory.other
    if _NOT_TECHNICAL.search(title) and not _TECHNICAL_ROLE.search(title):
        return RoleCategory.other
    for category, pattern in _CATEGORIES:
        if pattern.search(title):
            return category
    return RoleCategory.other


def is_early_career(title: str) -> bool:
    """False for titles that name a senior level. Internships always count."""
    if job_type(title) == OpeningType.internship:
        return True
    if _SENIOR.search(_NOT_SENIOR.sub(" ", title)):
        return False
    if any(int(least or stated) >= 2 for least, stated in _YEARS.findall(title)):
        return False
    return bool(_FIRST_LEVEL.search(title)) or not _LEVEL.search(title)


def work_mode(*texts: str) -> WorkMode:
    if any(re.search(r"\bhybrid\b", text, re.I) for text in texts):
        return WorkMode.hybrid
    if any(places.is_remote(text) for text in texts):
        return WorkMode.remote
    onsite = r"\bon-?site\b|\bin[- ](office|person)\b|work from office|\bwfo\b"
    if any(places.says_not_remote(text) or re.search(onsite, text, re.I) for text in texts):
        return WorkMode.onsite
    return WorkMode.unknown


def in_india(location: str) -> bool:
    return places.in_india(location)
