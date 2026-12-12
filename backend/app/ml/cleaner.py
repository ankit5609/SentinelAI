"""Log cleaning, regex normalization, and metadata extraction for SentinelAI."""
import re
from dataclasses import dataclass, field


@dataclass(slots=True)
class CleanedLog:
    """Structured representation of a cleaned log entry."""

    raw: str
    normalized: str
    level: str = "INFO"
    timestamp: str | None = None
    session_id: str | None = None
    extracted_params: dict[str, list[str]] = field(default_factory=dict)


class LogCleaner:
    """Normalize raw microservice and distributed system logs for template mining."""

    # Ordered from most specific to most general to prevent partial replacements
    _TIMESTAMP_PATTERNS = (
        re.compile(r"\b\d{4}-\d{2}-\d{2}-\d{2}\.\d{2}\.\d{2}\.\d+\b"),  # BGL: 2005-06-03-15.42.50.363779
        re.compile(r"\b\d{4}\.\d{2}\.\d{2}\b"),  # BGL short date: 2005.06.03
        re.compile(r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?\b"),
        re.compile(r"\b\d{6}\s+\d{6}\s+\d+\b"),  # HDFS format: 081109 203615 148
        re.compile(r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{1,2}\s+\d{2}:\d{2}:\d{2}\b"),
        re.compile(r"\b1\d{9}\b"),  # Unix epoch seconds (e.g. BGL 1117838570)
    )
    _LEVEL_PATTERN = re.compile(
        r"\b(FATAL|CRITICAL|SEVERE|ERROR|WARN|WARNING|INFO|DEBUG|TRACE)\b",
        re.IGNORECASE,
    )
    _BGL_NODE_PATTERN = re.compile(r"\bR\d{2}-M\d-N[\w]+-[CI]:J\d{2}-U\d{2}\b|\bR\d{2}-M\d-N[\w]+\b")
    _BLOCK_PATTERN = re.compile(r"\bblk_-?\d+\b")
    _UUID_PATTERN = re.compile(
        r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
    )
    _IP_PORT_PATTERN = re.compile(r"/?\b(?:\d{1,3}\.){3}\d{1,3}(?::\d{1,5})?\b")
    _HEX_PATTERN = re.compile(r"\b(?:0x[0-9a-fA-F]+|[0-9a-fA-F]{8,})\b")
    _PATH_PATTERN = re.compile(r"(?<!\w)/(?:[\w.\-]+/)+[\w.\-]*")
    _DURATION_PATTERN = re.compile(r"\b\d+(?:\.\d+)?\s*(?:ms|us|ns|s|sec|MB|GB|KB|bytes)\b", re.IGNORECASE)
    _NUMBER_PATTERN = re.compile(r"(?<![A-Za-z_])\b-?\d+(?:\.\d+)?\b(?![A-Za-z_])")
    _WHITESPACE_PATTERN = re.compile(r"\s+")

    def clean(self, raw_line: str) -> CleanedLog:
        """Normalize a raw log line while preserving semantic error tokens."""
        line = raw_line.strip()
        if not line:
            return CleanedLog(raw=raw_line, normalized="", level="INFO")

        extracted: dict[str, list[str]] = {}
        timestamp = self._extract_timestamp(line)
        level = self._extract_level(line)

        text = line
        for ts_pat in self._TIMESTAMP_PATTERNS:
            text = ts_pat.sub("", text)

        bgl_nodes = self._BGL_NODE_PATTERN.findall(text)
        if bgl_nodes:
            extracted["nodes"] = bgl_nodes
            text = self._BGL_NODE_PATTERN.sub("<NODE>", text)
            text = re.sub(r"(?:<NODE>\s+){2,}", "<NODE> ", text)

        blocks = self._BLOCK_PATTERN.findall(text)
        session_id = blocks[0] if blocks else None
        if blocks:
            extracted["blocks"] = blocks
            text = self._BLOCK_PATTERN.sub("<BLK>", text)

        uuids = self._UUID_PATTERN.findall(text)
        if uuids:
            extracted["uuids"] = uuids
            if session_id is None:
                session_id = uuids[0]
            text = self._UUID_PATTERN.sub("<UUID>", text)

        ips = self._IP_PORT_PATTERN.findall(text)
        if ips:
            extracted["ips"] = [ip.lstrip("/") for ip in ips]
            text = self._IP_PORT_PATTERN.sub("<IP>", text)

        text = self._HEX_PATTERN.sub("<HEX>", text)
        text = self._PATH_PATTERN.sub("<PATH>", text)
        text = self._DURATION_PATTERN.sub("<DUR>", text)
        text = self._NUMBER_PATTERN.sub("<NUM>", text)
        text = self._WHITESPACE_PATTERN.sub(" ", text).strip()

        return CleanedLog(
            raw=raw_line,
            normalized=text,
            level=level,
            timestamp=timestamp,
            session_id=session_id,
            extracted_params=extracted,
        )

    def clean_batch(self, raw_lines: list[str]) -> list[CleanedLog]:
        """Clean a list of raw log lines."""
        return [self.clean(line) for line in raw_lines if line and line.strip()]

    def _extract_timestamp(self, line: str) -> str | None:
        for pat in self._TIMESTAMP_PATTERNS:
            match = pat.search(line)
            if match:
                return match.group(0)
        return None

    def _extract_level(self, line: str) -> str:
        match = self._LEVEL_PATTERN.search(line)
        if not match:
            return "INFO"
        lvl = match.group(1).upper()
        if lvl == "WARNING":
            return "WARN"
        if lvl in {"CRITICAL", "SEVERE"}:
            return "FATAL"
        return lvl
