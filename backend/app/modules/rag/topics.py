"""Topic-folder view of the knowledge base: list, read whole topics, and admin write/delete.

Layout: <KNOWLEDGE_BASE_DIR>/<topic_slug>/<NN_name>.md. All paths are validated here so callers
(HTTP router, agent tools) never touch the filesystem with raw user input.
"""

import re
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError, ValidationDomainError
from app.modules.rag.embeddings.base import EmbeddingProvider
from app.modules.rag.embeddings.factory import get_embedding_provider
from app.modules.rag.extractor import extract_title
from app.modules.rag.ingestion import KnowledgeIngestionService, resolve_knowledge_base_dir
from app.modules.rag.schemas import (
    KnowledgeDocInfo,
    KnowledgeDocumentContent,
    KnowledgeTopicInfo,
    KnowledgeTopicText,
)

TOPIC_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]{0,95}\.md$")
MAX_MARKDOWN_CHARS = 200_000


def humanize(slug: str) -> str:
    return slug.replace("_", " ").title()


def _root() -> Path:
    return resolve_knowledge_base_dir().resolve()


def _check_topic(topic: str) -> None:
    if not TOPIC_RE.fullmatch(topic):
        raise ValidationDomainError(
            "Topic must be a lowercase slug of letters, digits and underscores (2-64 chars)."
        )


def _check_filename(filename: str) -> None:
    if not FILENAME_RE.fullmatch(filename):
        raise ValidationDomainError(
            "Filename must be a plain Markdown file name ending in .md "
            "(letters, digits, '_' and '-' only)."
        )


def _doc_path(topic: str, filename: str, *, must_exist: bool) -> Path:
    _check_topic(topic)
    _check_filename(filename)
    root = _root()
    path = (root / topic / filename).resolve()
    if not path.is_relative_to(root):  # defence in depth; the regexes already exclude separators
        raise ValidationDomainError("Invalid knowledge document path.")
    if must_exist and not path.is_file():
        raise NotFoundError(f"Knowledge document '{topic}/{filename}' was not found.")
    return path


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n").strip()


def _doc_info(path: Path, text: str | None = None) -> KnowledgeDocInfo:
    text = _read(path) if text is None else text
    return KnowledgeDocInfo(
        filename=path.name,
        title=extract_title(text, path.stem),
        updated_at=datetime.fromtimestamp(path.stat().st_mtime, tz=UTC),
        chars=len(text),
    )


def _topic_files(topic_dir: Path) -> list[Path]:
    return sorted(p for p in topic_dir.glob("*.md") if p.is_file())


def _topic_dirs(root: Path) -> list[Path]:
    if not root.exists():
        return []
    return sorted(p for p in root.iterdir() if p.is_dir() and TOPIC_RE.fullmatch(p.name))


def list_topics() -> list[KnowledgeTopicInfo]:
    return [
        KnowledgeTopicInfo(
            topic=d.name,
            title=humanize(d.name),
            documents=[_doc_info(f) for f in _topic_files(d)],
        )
        for d in _topic_dirs(_root())
    ]


def topic_slugs() -> list[str]:
    return [d.name for d in _topic_dirs(_root())]


def read_topic(topic: str) -> KnowledgeTopicText:
    """Whole topic as one text block (files in name order) plus the source file titles."""
    _check_topic(topic)
    topic_dir = _root() / topic
    files = _topic_files(topic_dir) if topic_dir.is_dir() else []
    if not files:
        raise NotFoundError(f"Knowledge topic '{topic}' was not found.")
    texts = [_read(f) for f in files]
    return KnowledgeTopicText(
        topic=topic,
        title=humanize(topic),
        text="\n\n".join(texts),
        sources=[extract_title(t, f.stem) for t, f in zip(texts, files, strict=True)],
    )


def read_document(topic: str, filename: str) -> KnowledgeDocumentContent:
    path = _doc_path(topic, filename, must_exist=True)
    text = _read(path)
    return KnowledgeDocumentContent(
        **_doc_info(path, text).model_dump(), topic=topic, markdown=text
    )


def write_document(
    db: Session,
    topic: str,
    filename: str,
    markdown: str,
    *,
    embedding_provider: EmbeddingProvider | None = None,
) -> KnowledgeDocumentContent:
    """Create or replace one document (creating the topic folder if needed) and re-index it."""
    path = _doc_path(topic, filename, must_exist=False)
    text = markdown.replace("\r\n", "\n").strip()
    if not text:
        raise ValidationDomainError("Markdown content must not be empty.")
    if len(text) > MAX_MARKDOWN_CHARS:
        raise ValidationDomainError("Markdown content is too large.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n", encoding="utf-8")
    KnowledgeIngestionService.ingest_file(
        db,
        path,
        root_dir=_root(),
        provider=embedding_provider or get_embedding_provider(),
    )
    db.commit()
    return read_document(topic, filename)


def delete_document(db: Session, topic: str, filename: str) -> None:
    """Remove one document file and its indexed chunks. Empty topic folders are removed too."""
    path = _doc_path(topic, filename, must_exist=True)
    path.unlink()
    KnowledgeIngestionService.remove_source(db, f"{topic}/{filename}")
    db.commit()
    if not any(path.parent.iterdir()):
        path.parent.rmdir()
