import re


_UNIT_HEADER = re.compile(
    r"^\s*(?:unit|chapter|module)\s+(\d+)\s*[:.\-)]*\s*(.*?)\s*$",
    re.IGNORECASE,
)
_NUMBERED_LINE = re.compile(r"^\s*(\d+(?:\.\d+)*)(?:[.)])?\s+(.+?)\s*$")


def parse_syllabus_text(text: str) -> list[dict]:
    """Parse common syllabus headings into a Unit > Topic > Subtopic tree."""
    roots: list[dict] = []
    current_unit: dict | None = None
    current_topic: dict | None = None

    def add_topic(parent: dict, name: str) -> dict:
        topic = {"name": name.strip(" :-\t"), "children": []}
        if topic["name"]:
            parent["children"].append(topic)
        return topic

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        unit_match = _UNIT_HEADER.match(line)
        if unit_match:
            unit_name = unit_match.group(2).strip() or f"Unit {unit_match.group(1)}"
            current_unit = {"name": unit_name, "children": []}
            roots.append(current_unit)
            current_topic = None
            continue

        bullet = re.match(r"^(?:[-*•]|\u2022)\s+(.+)$", line)
        if bullet:
            if current_unit is None:
                current_unit = {"name": "Topics", "children": []}
                roots.append(current_unit)
            if current_topic is None:
                current_topic = add_topic(current_unit, "General")
            add_topic(current_topic, bullet.group(1))
            continue

        numbered = _NUMBERED_LINE.match(line)
        if numbered:
            number, name = numbered.groups()
            depth = number.count(".")
            if current_unit is None:
                current_unit = {"name": "Topics", "children": []}
                roots.append(current_unit)
            if depth == 0:
                current_topic = add_topic(current_unit, name)
            elif current_topic is not None:
                add_topic(current_topic, name)
            else:
                current_topic = add_topic(current_unit, name)
            continue

        if re.match(r"^(?:topics?|subtopics?|contents?)\s*:?\s*$", line, re.I):
            continue

        if current_unit is None:
            current_unit = {"name": "Topics", "children": []}
            roots.append(current_unit)
        if current_topic is None:
            current_topic = add_topic(current_unit, line)
        else:
            add_topic(current_topic, line)

    roots = [root for root in roots if root["children"]]
    return roots


def extract_exam_questions(text: str) -> list[str]:
    """Extract numbered or question-mark-terminated past-paper questions."""
    numbered = re.split(r"(?m)^\s*(?:Q(?:uestion)?\s*)?\d{1,3}\s*[.)]\s*", text)
    candidates = [part.strip() for part in numbered if len(part.strip()) >= 12]
    if len(candidates) <= 1:
        candidates = []
        for line in text.splitlines():
            line = re.sub(r"^\s*(?:Q(?:uestion)?\s*)?\d{1,3}\s*[.)]\s*", "", line).strip()
            if len(line) >= 12 and (
                "?" in line
                or re.match(r"^(?:explain|describe|define|what|how|why|compare)\b", line, re.I)
            ):
                candidates.append(line)
    questions: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        candidate = re.sub(r"\s+", " ", candidate)
        if re.match(r"^(?:past|exam|question)\s+paper\b", candidate, re.I):
            continue
        candidate = re.sub(r"\s*\(\s*\d+\s*marks?\s*\)\s*$", "", candidate, flags=re.I)
        if not re.match(
            r"^(?:explain|describe|define|what|how|why|compare|state|list|discuss|calculate|"
            r"evaluate|identify|give|outline|name|write|derive|prove|differentiate)\b",
            candidate,
            re.I,
        ) and "?" not in candidate:
            continue
        key = candidate.casefold()
        if len(candidate) >= 12 and key not in seen:
            seen.add(key)
            questions.append(candidate[:2000])
    return questions


def extract_exam_year(text: str) -> str | None:
    match = re.search(r"\b(?:19|20)\d{2}\b", text)
    return match.group(0) if match else None
