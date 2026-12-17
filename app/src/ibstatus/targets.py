"""Loading and validating config/targets.yaml."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from ibstatus.checker import Target

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


class TargetConfigError(ValueError):
    pass


def parse_targets(data: object) -> list[Target]:
    if not isinstance(data, dict) or not isinstance(data.get("targets"), list):
        raise TargetConfigError("targets file must contain a 'targets' list")
    seen: set[str] = set()
    result: list[Target] = []
    for item in data["targets"]:
        if not isinstance(item, dict):
            raise TargetConfigError("each target must be a mapping")
        tid = str(item.get("id", ""))
        url = str(item.get("url", ""))
        name = str(item.get("name") or tid)
        if not _ID_RE.match(tid):
            raise TargetConfigError(f"invalid target id: {tid!r}")
        if tid in seen:
            raise TargetConfigError(f"duplicate target id: {tid!r}")
        if not url.startswith(("http://", "https://")):
            raise TargetConfigError(f"target {tid!r} has invalid url: {url!r}")
        seen.add(tid)
        result.append(Target(id=tid, name=name, url=url))
    return result


def load_targets(path: str | Path) -> list[Target]:
    with Path(path).open(encoding="utf-8") as fh:
        return parse_targets(yaml.safe_load(fh))
