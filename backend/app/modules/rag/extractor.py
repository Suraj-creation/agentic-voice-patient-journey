import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from app.core.exceptions import ValidationDomainError

SUPPORTED_EXTENSIONS = {".md", ".markdown", ".txt", ".json", ".pdf"}

CATEGORY_BY_PREFIX: dict[str, str] = {
    "hospital_faqs": "hospital_faqs",
    "registration": "registration_procedures",
    "visiting_hours": "visiting_hours",
    "department_locations": "department_locations",
    "appointment_policies": "appointment_policies",
    "insurance": "insurance_billing",
    "discharge": "discharge_procedures",
    "follow_up": "follow_up_policies",
}


@dataclass(frozen=True)
class ExtractedDocument:
    source_key: str
    title: str
    category: str
    language: str
    source_path: str
    content: str
    content_hash: str


def infer_category(stem: str) -> str:
    lower = stem.lower()
    for key, category in CATEGORY_BY_PREFIX.items():
        if key in lower:
            return category
    return "general"


def extract_title(text: str, fallback_stem: str) -> str:
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            return stripped[2:].strip()
    cleaned = re.sub(r"^\d+[_\-\s]*", "", fallback_stem)
    return cleaned.replace("_", " ").replace("-", " ").title()


def _extract_pdf_text_lightweight(raw_bytes: bytes) -> str:
    """Extract UTF-8/ASCII literal strings from simple text-based PDFs without heavy bloat."""
    decoded = raw_bytes.decode("latin-1", errors="ignore")
    # Match parenthesized PDF literal text operators `(text) Tj` / `TJ`
    parts = re.findall(r"\(([^()]{3,})\)", decoded)
    cleaned = " ".join(p.replace("\\n", " ").replace("\\(", "(").replace("\\)", ")") for p in parts)
    return re.sub(r"\s+", " ", cleaned).strip()


def extract_text_from_file(file_path: Path, *, root_dir: Path | None = None) -> ExtractedDocument:
    """Extract text and normalized metadata from supported knowledge base documents."""
    ext = file_path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValidationDomainError(f"Unsupported knowledge base file type: {ext}")

    raw_bytes = file_path.read_bytes()
    content_hash = hashlib.sha256(raw_bytes).hexdigest()

    if ext in {".md", ".markdown", ".txt"}:
        text = raw_bytes.decode("utf-8")
    elif ext == ".json":
        payload = json.loads(raw_bytes.decode("utf-8"))
        if isinstance(payload, dict):
            text = "\n\n".join(f"## {k}\n{v}" for k, v in payload.items())
        elif isinstance(payload, list):
            text = "\n\n".join(str(item) for item in payload)
        else:
            text = str(payload)
    else:
        text = _extract_pdf_text_lightweight(raw_bytes)

    normalized = text.replace("\r\n", "\n").strip()
    if not normalized:
        raise ValidationDomainError(
            f"Knowledge document '{file_path.name}' contains no extractable text."
        )

    source_key = (
        file_path.relative_to(root_dir).as_posix() if root_dir is not None else file_path.name
    )
    title = extract_title(normalized, file_path.stem)
    # Topic folders (data/knowledge_base/<topic>/<file>.md) set the category; root files use the
    # legacy filename-prefix inference.
    parts = source_key.split("/")
    category = parts[0] if len(parts) > 1 else infer_category(file_path.stem)

    return ExtractedDocument(
        source_key=source_key,
        title=title,
        category=category,
        language="en",
        source_path=str(file_path),
        content=normalized,
        content_hash=content_hash,
    )
