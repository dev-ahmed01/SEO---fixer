"""Minimal RFC 9309-style robots matching plus non-standard crawl-delay extension."""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from urllib.parse import urlsplit


@dataclass
class Group:
    agents: list[str] = field(default_factory=list)
    rules: list[tuple[str, str]] = field(default_factory=list)
    delay: float | None = None


@dataclass
class RobotsPolicy:
    groups: list[Group] = field(default_factory=list)
    default_allow: bool = True

    @classmethod
    def parse(cls, contents: str) -> "RobotsPolicy":
        groups: list[Group] = []
        group = Group()

        def flush() -> None:
            nonlocal group
            if group.agents:
                groups.append(group)
            group = Group()

        for raw in contents.lstrip("\ufeff").splitlines():
            line = raw.split("#", 1)[0].strip()
            if not line:
                flush()
                continue
            if ":" not in line:
                continue
            key, val = (v.strip() for v in line.split(":", 1))
            key = key.lower()
            if key == "user-agent":
                if group.rules or group.delay is not None:
                    flush()
                group.agents.append(val.lower())
            elif group.agents and key in ("allow", "disallow"):
                if val:  # An empty Disallow is not a blocking rule.
                    group.rules.append((key, val))
            elif group.agents and key == "crawl-delay":
                try:
                    delay = float(val)
                    if 0 <= delay <= 120:
                        group.delay = delay
                except ValueError:
                    pass
        flush()
        return cls(groups)

    def _applicable(self, agent: str) -> list[Group]:
        token = agent.split("/", 1)[0].lower()
        chosen: list[Group] = []
        best = -1
        for group in self.groups:
            matches = [
                len(a) if a != "*" else 0
                for a in group.agents if a == "*" or a in token
            ]
            if not matches:
                continue
            score = max(matches)
            if score > best:
                chosen, best = [group], score
            elif score == best:
                chosen.append(group)
        return chosen

    def allowed(self, url: str, agent: str) -> bool:
        if not self.default_allow:
            return False
        path = urlsplit(url)
        target = path.path or "/"
        if path.query:
            target += "?" + path.query
        best_len, decision = -1, True
        for group in self._applicable(agent):
            for kind, pattern in group.rules:
                end = pattern.endswith("$")
                regex = re.escape(pattern.rstrip("$")).replace(r"\*", ".*")
                if re.match("^" + regex + ("$" if end else ""), target):
                    specificity = len(pattern.replace("*", "").rstrip("$"))
                    if specificity > best_len or (specificity == best_len and kind == "allow"):
                        best_len, decision = specificity, kind == "allow"
        return decision

    def delay(self, agent: str) -> float:
        return max((g.delay or 0 for g in self._applicable(agent)), default=0)
