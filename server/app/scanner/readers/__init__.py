"""One reader per kind of source."""

from functools import partial

from app.enums import SourceKind
from app.scanner.errors import NotDue
from app.scanner.readers import company_feeds, events, job_search, programs
from app.scanner.readers.base import Found, Reader, Reading


def _no_reader(_reading: Reading) -> Found:
    raise NotDue("There is no reader for this site yet")


READERS: dict[SourceKind, Reader] = {
    **{kind: partial(programs.read_program, kind=kind) for kind in programs.PROGRAMS},
    SourceKind.lfx: programs.read_lfx,
    SourceKind.greenhouse: company_feeds.read_greenhouse,
    SourceKind.lever: company_feeds.read_lever,
    SourceKind.jsearch: job_search.read_jsearch,
    SourceKind.adzuna: job_search.read_adzuna,
    SourceKind.kaggle: events.read_kaggle,
    SourceKind.codeforces: events.read_codeforces,
    SourceKind.mlh: events.read_mlh,
    SourceKind.devfolio: events.read_devfolio,
    SourceKind.unstop: _no_reader,
}
