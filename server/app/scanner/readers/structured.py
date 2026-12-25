"""Finds data that a page carries for machines: JSON-LD, or the JSON its own script reads."""

import json
from collections.abc import Iterator
from typing import Any

from bs4 import BeautifulSoup


def embedded_json(soup: BeautifulSoup) -> list[Any]:
    texts = [tag.string or "" for tag in soup.find_all("script", type="application/ld+json")]
    texts += [tag.string or "" for tag in soup.find_all("script", type="application/json")]
    texts += [tag["data-page"] for tag in soup.select("[data-page]")]
    found = []
    for text in texts:
        try:
            found.append(json.loads(text))
        except (ValueError, RecursionError):
            continue
    return found


def objects(data: Any) -> Iterator[dict[str, Any]]:
    """Every object in the data, at any depth."""
    waiting = [data]
    while waiting:
        item = waiting.pop()
        if isinstance(item, dict):
            yield item
            waiting.extend(reversed(list(item.values())))
        elif isinstance(item, list):
            waiting.extend(reversed(item))


def first(item: dict[str, Any], *names: str) -> Any:
    """The first of these fields that has a value."""
    return next((item[name] for name in names if item.get(name) not in (None, "", [])), None)
