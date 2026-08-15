import re


_IPV4_CANDIDATE = re.compile(
    r"(?<![A-Za-z0-9_.-])(?:\d{1,3}\.){3}\d{1,3}"
    r"(?![A-Za-z0-9_-]|\.[A-Za-z0-9_-])"
)
_URL_CANDIDATE = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)
_EMAIL_CANDIDATE = re.compile(
    r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}(?![A-Za-z0-9_%+-])",
    re.IGNORECASE,
)
_HASH_CANDIDATE = re.compile(r"(?<![A-Fa-f0-9])(?:[A-Fa-f0-9]{32}|[A-Fa-f0-9]{40}|[A-Fa-f0-9]{64})(?![A-Fa-f0-9])")
_DOMAIN_CANDIDATE = re.compile(
    r"(?<![@A-Za-z0-9_-])(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}(?![A-Za-z0-9_-])",
    re.IGNORECASE,
)


def extract_ipv4s(text: str) -> list[str]:
    seen: set[str] = set()
    ipv4s: list[str] = []

    for match in _IPV4_CANDIDATE.finditer(text):
        candidate = match.group(0)
        if candidate in seen:
            continue

        octets = candidate.split(".")
        if all(0 <= int(octet) <= 255 for octet in octets):
            seen.add(candidate)
            ipv4s.append(candidate)

    return ipv4s


def extract_iocs(text: str) -> dict[str, list[str]]:
    return {
        "ipv4": extract_ipv4s(text),
        "domain": _extract_domains(text),
        "url": _extract_regex(text, _URL_CANDIDATE),
        "hash": [value.lower() for value in _extract_regex(text, _HASH_CANDIDATE)],
        "email": [value.lower() for value in _extract_regex(text, _EMAIL_CANDIDATE)],
    }


def _extract_domains(text: str) -> list[str]:
    domains: list[str] = []
    seen: set[str] = set()
    for match in _DOMAIN_CANDIDATE.finditer(text):
        candidate = match.group(0).lower().rstrip(".")
        if _looks_like_ipv4(candidate) or candidate in seen:
            continue
        seen.add(candidate)
        domains.append(candidate)
    return domains


def _extract_regex(text: str, pattern: re.Pattern[str]) -> list[str]:
    values: list[str] = []
    seen: set[str] = set()
    for match in pattern.finditer(text):
        value = match.group(0).rstrip(".,);]")
        if value in seen:
            continue
        seen.add(value)
        values.append(value)
    return values


def _looks_like_ipv4(value: str) -> bool:
    octets = value.split(".")
    if len(octets) != 4:
        return False
    return all(octet.isdigit() for octet in octets)
