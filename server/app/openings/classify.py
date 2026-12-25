"""Reads a job title and location. Rules only: when nothing matches, the answer is "other"."""

import re

from app.enums import OpeningType, RoleCategory, WorkMode

_INTERN = re.compile(r"\b(intern|interns|internship|trainee|apprentice(ship)?|co-?op)\b", re.I)
_SENIOR = re.compile(
    r"\b(senior|sr|staff|principal|lead|leader|manager|director|head|vp|vice president|chief|"
    r"architect|distinguished|fellow|expert|[ivx]*(iii|iv|vi*)|[3-9])\b",
    re.I,
)
_CATEGORIES = (
    (
        RoleCategory.ml,
        r"machine learning|deep learning|\bml\b|\bai\b|\bnlp\b|computer vision|applied scien",
    ),
    (RoleCategory.research, r"\bresearch"),
    (RoleCategory.data, r"\bdata\b|\banalytics\b|business intelligence|\bbi\b"),
    (
        RoleCategory.software,
        r"software|\bsde\b|\bsdet\b|\bswe\b|developer|programmer|full[ -]?stack|back[ -]?end|"
        r"front[ -]?end|\bandroid\b|\bios\b|devops|site reliability|\bsre\b|firmware|embedded|"
        r"(cloud|platform|security|systems|qa|test|web|mobile|infrastructure) engineer",
    ),
)
_INDIA = re.compile(
    r"\bindia\b|bengaluru|bangalore|hyderabad|\bpune\b|chennai|mumbai|\bdelhi\b|\bncr\b|gurgaon|"
    r"gurugram|noida|kolkata|kochi|kottayam|kerala|trivandrum|thiruvananthapuram|ahmedabad|"
    r"gandhinagar|jaipur|indore|coimbatore|chandigarh|bhubaneswar|kanpur|roorkee|mysuru|mysore",
    re.I,
)
_REMOTE = re.compile(r"\bremote\b|work from home|\bwfh\b|anywhere", re.I)


def job_type(title: str) -> OpeningType:
    return OpeningType.internship if _INTERN.search(title) else OpeningType.job


def role_category(title: str) -> RoleCategory:
    for category, pattern in _CATEGORIES:
        if re.search(pattern, title, re.I):
            return category
    return RoleCategory.other


def is_early_career(title: str) -> bool:
    """False for titles that name a senior level. Internships always count."""
    return bool(_INTERN.search(title)) or not _SENIOR.search(title)


def work_mode(*texts: str) -> WorkMode:
    joined = " ".join(texts)
    if re.search(r"\bhybrid\b", joined, re.I):
        return WorkMode.hybrid
    return WorkMode.remote if _REMOTE.search(joined) else WorkMode.unknown


def in_india(location: str) -> bool:
    return bool(_INDIA.search(location))
