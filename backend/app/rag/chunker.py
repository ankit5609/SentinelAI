"""Markdown runbook chunker for Hybrid RAG indexing."""
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True)
class RunbookChunk:
    """A semantically coherent section from an operations runbook."""

    chunk_id: str
    doc_id: str
    title: str
    section: str
    content: str

    @property
    def full_text(self) -> str:
        return f"{self.title} | {self.section}\n{self.content}"


class RunbookChunker:
    """Load and split Markdown runbooks by section headings while preserving document context."""

    _H1_PATTERN = re.compile(r"^#\s+(.+)$", re.MULTILINE)
    _H2_PATTERN = re.compile(r"^##\s+(.+)$", re.MULTILINE)

    def load_directory(self, kb_dir: Path) -> list[RunbookChunk]:
        """Load and chunk all Markdown runbooks in a directory."""
        if not kb_dir.exists():
            return []

        chunks: list[RunbookChunk] = []
        for md_path in sorted(kb_dir.glob("*.md")):
            text = md_path.read_text(encoding="utf-8")
            chunks.extend(self.chunk_markdown(doc_id=md_path.stem, markdown_text=text))
        return chunks

    def chunk_markdown(self, doc_id: str, markdown_text: str) -> list[RunbookChunk]:
        """Split a single Markdown document into document-level + section-level chunks."""
        h1_match = self._H1_PATTERN.search(markdown_text)
        title = h1_match.group(1).strip() if h1_match else doc_id

        matches = list(self._H2_PATTERN.finditer(markdown_text))
        if not matches:
            cleaned = markdown_text.strip()
            if not cleaned:
                return []
            return [
                RunbookChunk(
                    chunk_id=f"{doc_id}::full",
                    doc_id=doc_id,
                    title=title,
                    section="Overview",
                    content=cleaned,
                )
            ]

        chunks: list[RunbookChunk] = []
        # Full-document summary chunk helps cross-section queries match both symptoms and fixes
        chunks.append(
            RunbookChunk(
                chunk_id=f"{doc_id}::summary",
                doc_id=doc_id,
                title=title,
                section="Full Runbook",
                content=markdown_text.strip(),
            )
        )

        for idx, match in enumerate(matches):
            section_name = match.group(1).strip()
            start = match.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(markdown_text)
            body = markdown_text[start:end].strip()
            if body:
                chunks.append(
                    RunbookChunk(
                        chunk_id=f"{doc_id}::{idx}_{section_name.lower().replace(' ', '_')}",
                        doc_id=doc_id,
                        title=title,
                        section=section_name,
                        content=body,
                    )
                )
        return chunks
