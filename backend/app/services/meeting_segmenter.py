import re
from typing import List, Tuple

# Explicit heading patterns indicating the start of a distinct meeting inside one document
MEETING_START_PATTERNS = [
    re.compile(
        r"^(?:#{1,3}\s*)?(?:minutes\s+of\s+(?:the\s+)?meeting|m\.?o\.?m\.?\s*(?:\d+|#|no\.?|[-–:])|meeting\s+(?:no\.?\s*)?\d+\s*[:–\-]|session\s+\d+\s*[:–\-])",
        re.IGNORECASE,
    ),
    re.compile(
        r"^(?:#{1,3}\s*)?(?:meeting\s+title|title\s+of\s+(?:the\s+)?meeting)\s*[:–\-]",
        re.IGNORECASE,
    ),
]

METADATA_FIELD_PATTERN = re.compile(
    r"^(?:\[TABLE\]\s*\n)?\s*(?:date|meeting\s+date|time|venue|location|chairperson|chair|presided\s+by|attendees|participants|theme|agenda)\s*[:|\-]",
    re.IGNORECASE,
)

SEPARATOR_PATTERN = re.compile(r"^(?:--- PAGE BREAK ---|={5,}|-{5,}|_{5,})$")


def _clean_heading_prefix(line: str) -> str:
    return re.sub(r"^#{1,3}\s*", "", line).strip()


def _is_strong_meeting_header(lines: List[str], idx: int) -> bool:
    raw = lines[idx].strip()
    if not raw:
        return False
    stripped = _clean_heading_prefix(raw)

    # Check explicit "Meeting 1:", "Minutes of Meeting", "MoM #2", etc.
    for pattern in MEETING_START_PATTERNS:
        if pattern.match(raw):
            # Avoid splitting on mid-sentence references that happen to be very long
            if len(stripped) <= 180:
                return True

    # Check heading followed closely by Date:/Time:/Venue:/Chairperson: table or metadata
    if raw.startswith("# ") or raw.startswith("## "):
        lookahead = lines[idx + 1 : idx + 6]
        meta_hits = sum(
            1
            for l in lookahead
            if re.search(
                r"\b(?:date|venue|time|chairperson|chair|attendees|theme|agenda)\b\s*[:|]",
                l,
                re.IGNORECASE,
            )
        )
        if meta_hits >= 2:
            return True

    return False


def segment_meetings(raw_text: str) -> List[Tuple[str, str]]:
    """Split a raw document into (label, segment_text) tuples for each distinct meeting.

    Handles:
    - Single meeting documents (returns 1 segment)
    - Multiple meetings separated by explicit headings ("Meeting 1:", "Minutes of Meeting", "MoM 2")
    - Multiple meetings separated by repeated metadata blocks (Date/Venue/Chairperson)
    - Multiple meetings separated by page breaks containing a new meeting header
    """
    lines = raw_text.splitlines()
    if not lines:
        return []

    candidate_starts: List[int] = []
    for i, line in enumerate(lines):
        if _is_strong_meeting_header(lines, i):
            # Merge closely adjacent header lines (e.g., "MINUTES OF MEETING" immediately followed by "Meeting Title:")
            if candidate_starts and (i - candidate_starts[-1]) <= 3:
                # Keep the earlier marker unless earlier was a generic banner with no content
                continue
            candidate_starts.append(i)

    # If explicit headers yielded 0 or 1 hit, also look for repeated "Date:" blocks far apart (>= 10 lines)
    if len(candidate_starts) <= 1:
        date_lines = [
            i
            for i, l in enumerate(lines)
            if re.match(r"^(?:date|meeting\s+date)\s*[:|]\s*\S+", _clean_heading_prefix(l), re.IGNORECASE)
        ]
        if len(date_lines) >= 2:
            # Back up up to 3 lines to include the meeting heading before each Date: line
            inferred_starts: List[int] = []
            for d_idx in date_lines:
                start = d_idx
                for back in range(1, 4):
                    if d_idx - back < 0:
                        break
                    prev = lines[d_idx - back].strip()
                    if not prev or SEPARATOR_PATTERN.match(prev):
                        break
                    if prev.startswith("[TABLE]"):
                        start = d_idx - back
                        break
                    start = d_idx - back
                if not inferred_starts or (start - inferred_starts[-1]) >= 8:
                    inferred_starts.append(start)
            if len(inferred_starts) > len(candidate_starts):
                candidate_starts = inferred_starts

    # Check if there is meaningful preamble before the first marker (e.g. cover page only vs actual content)
    if len(candidate_starts) <= 1:
        text = raw_text.strip()
        label = _extract_segment_label(text, 1)
        return [(label, text)]

    # Pull each candidate start backwards to include an immediately preceding top-level banner
    # (e.g., "# Administrative Decision-Support Tool..." / "Context: ..." / "Theme Focus: ...")
    adjusted_starts: List[int] = []
    for idx, start_line in enumerate(candidate_starts):
        prev_bound = adjusted_starts[-1] + 1 if adjusted_starts else 0
        new_start = start_line
        for back in range(1, 5):
            pos = start_line - back
            if pos < prev_bound:
                break
            line_stripped = lines[pos].strip()
            if not line_stripped or SEPARATOR_PATTERN.match(line_stripped):
                continue
            if line_stripped.startswith("# ") and not line_stripped.startswith("## "):
                new_start = pos
                break
            if re.match(r"^(?:context|theme|theme\s+focus|department|school|subject|agenda)\s*:", line_stripped, re.IGNORECASE):
                new_start = pos
                continue
            break
        adjusted_starts.append(new_start)

    segments: List[Tuple[str, str]] = []
    for idx, start_line in enumerate(adjusted_starts):
        end_line = adjusted_starts[idx + 1] if idx + 1 < len(adjusted_starts) else len(lines)
        chunk_lines = lines[start_line:end_line]
        # Strip trailing pure divider lines
        while chunk_lines and (not chunk_lines[-1].strip() or SEPARATOR_PATTERN.match(chunk_lines[-1].strip())):
            chunk_lines.pop()
        seg_text = "\n".join(chunk_lines).strip()
        if len(seg_text) < 40:
            continue
        label = _extract_segment_label(seg_text, len(segments) + 1)
        segments.append((label, seg_text))

    if not segments:
        return [(_extract_segment_label(raw_text, 1), raw_text.strip())]

    return segments


def _extract_segment_label(text: str, seq_index: int) -> str:
    # Prefer an explicit "Meeting: ..." / "Meeting N: ..." / "Minutes of ..." line over a generic document header
    top_lines = text.splitlines()[:12]
    for line in top_lines:
        cleaned = _clean_heading_prefix(line).replace("[TABLE]", "").replace("[HEADER]", "").strip()
        if cleaned and re.match(r"^(?:minutes\s+of|m\.?o\.?m\.?\s*[\d#]|meeting\s*(?:no\.?\s*)?\d*\s*[:–\-])", cleaned, re.IGNORECASE):
            return cleaned[:160]
    for line in top_lines:
        cleaned = _clean_heading_prefix(line).replace("[TABLE]", "").replace("[HEADER]", "").strip()
        if cleaned and not SEPARATOR_PATTERN.match(cleaned) and not cleaned.startswith("[Page "):
            return cleaned[:160]
    return f"Meeting {seq_index}"


def chunk_text(text: str, max_chars: int = 9000, overlap_chars: int = 400) -> List[str]:
    """Split a long meeting section into overlapping chunks without losing lines."""
    if len(text) <= max_chars:
        return [text]

    paragraphs = re.split(r"\n{1,2}", text)
    chunks: List[str] = []
    current: List[str] = []
    current_len = 0

    for para in paragraphs:
        p_len = len(para) + 1
        if current and current_len + p_len > max_chars:
            chunk_str = "\n".join(current).strip()
            if chunk_str:
                chunks.append(chunk_str)
            # Carry over trailing overlap
            overlap: List[str] = []
            ov_len = 0
            for prev in reversed(current):
                if ov_len + len(prev) + 1 > overlap_chars and overlap:
                    break
                overlap.insert(0, prev)
                ov_len += len(prev) + 1
            current = overlap
            current_len = sum(len(x) + 1 for x in current)
        current.append(para)
        current_len += p_len

    if current:
        tail = "\n".join(current).strip()
        if tail:
            chunks.append(tail)

    return chunks or [text]
