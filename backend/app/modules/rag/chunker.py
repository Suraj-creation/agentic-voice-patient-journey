import re
from dataclasses import dataclass


@dataclass(frozen=True)
class TextChunk:
    chunk_index: int
    section_heading: str | None
    content: str
    token_count: int


def _split_window(text: str, *, chunk_size: int, chunk_overlap: int) -> list[str]:
    clean = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not clean:
        return []
    if len(clean) <= chunk_size:
        return [clean]

    windows: list[str] = []
    start = 0
    while start < len(clean):
        end = min(len(clean), start + chunk_size)
        if end < len(clean):
            # Prefer snapping to nearest whitespace/newline boundary so words stay intact.
            split_pos = clean.rfind(" ", start + chunk_size // 2, end)
            if split_pos > start:
                end = split_pos
        segment = clean[start:end].strip()
        if segment:
            windows.append(segment)
        if end >= len(clean):
            break
        next_start = max(start + 1, end - chunk_overlap)
        start = next_start
    return windows


def chunk_document_text(
    *,
    title: str,
    content: str,
    chunk_size: int = 650,
    chunk_overlap: int = 100,
) -> list[TextChunk]:
    """Split Markdown or plain text documents into heading-aware overlapping chunks."""
    lines = content.splitlines()
    sections: list[tuple[str | None, list[str]]] = []
    current_heading: str | None = None
    buffer: list[str] = []

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("## "):
            if buffer:
                sections.append((current_heading, buffer))
                buffer = []
            current_heading = stripped[3:].strip()
        elif stripped.startswith("# ") and current_heading is None:
            # Top-level title is carried as document context rather than empty standalone chunk.
            continue
        else:
            buffer.append(line)

    if buffer:
        sections.append((current_heading, buffer))

    chunks: list[TextChunk] = []
    idx = 0
    for heading, body_lines in sections:
        body_text = "\n".join(body_lines).strip()
        if not body_text:
            continue
        header_prefix = f"{title} — {heading}: " if heading else f"{title}: "
        max_body = max(120, chunk_size - len(header_prefix))
        for window in _split_window(body_text, chunk_size=max_body, chunk_overlap=chunk_overlap):
            full_chunk = f"{header_prefix}{window}"
            token_count = len(full_chunk.split())
            chunks.append(
                TextChunk(
                    chunk_index=idx,
                    section_heading=heading,
                    content=full_chunk,
                    token_count=token_count,
                )
            )
            idx += 1

    return chunks
