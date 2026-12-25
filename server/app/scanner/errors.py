"""Why a source could not be read. The text is shown to admins, so it holds no address or key."""


class ReadFailed(Exception):
    """The source could not be read today. Its openings stay as they are."""


class NotAllowed(Exception):
    """robots.txt does not allow the page, so the source is paused."""


class NotDue(Exception):
    """Nothing to do now: no key is set, or today's share of a request limit is used."""
