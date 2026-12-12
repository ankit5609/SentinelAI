"""Unsupervised log template mining using Drain3."""
import pickle
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from drain3 import TemplateMiner
from drain3.template_miner_config import TemplateMinerConfig

PAD_IDX = 0
UNK_IDX = 1
FIRST_TEMPLATE_IDX = 2


@dataclass(slots=True)
class ParsedLogEvent:
    """Result of parsing a cleaned log line into a structured template."""

    template_id: str
    template_idx: int
    template_text: str
    is_unseen: bool
    level: str
    raw: str
    normalized: str
    session_id: str | None = None


class LogTemplateParser:
    """Drain3-based log template miner with stable integer vocabulary mapping."""

    def __init__(self, depth: int = 5, sim_th: float = 0.6, max_children: int = 100):
        config = TemplateMinerConfig()
        config.drain_depth = depth
        config.drain_sim_th = sim_th
        config.drain_max_children = max_children
        config.profiling_enabled = False
        self.miner = TemplateMiner(config=config)
        self.cluster_to_idx: dict[int, int] = {}
        self.idx_to_template: dict[int, str] = {
            PAD_IDX: "<PAD>",
            UNK_IDX: "<UNK>",
        }
        self._next_idx = FIRST_TEMPLATE_IDX

    @property
    def vocab_size(self) -> int:
        """Total vocabulary size including PAD and UNK tokens."""
        return self._next_idx

    def fit_line(self, normalized_text: str) -> tuple[str, int, str]:
        """Learn or match a log template during training and return (template_id, idx, text)."""
        if not normalized_text:
            return "E_UNK", UNK_IDX, "<UNK>"

        result = self.miner.add_log_message(normalized_text)
        cluster_id = int(result["cluster_id"])
        template_text = result["template_mined"]

        if cluster_id not in self.cluster_to_idx:
            idx = self._next_idx
            self.cluster_to_idx[cluster_id] = idx
            self._next_idx += 1
        else:
            idx = self.cluster_to_idx[cluster_id]

        self.idx_to_template[idx] = template_text
        return f"E{idx - 1}", idx, template_text

    def match_line(self, normalized_text: str) -> tuple[str, int, str, bool]:
        """
        Match a log line against frozen training templates without mutating vocabulary.

        Returns (template_id, template_idx, template_text, is_unseen).
        """
        if not normalized_text:
            return "E_UNK", UNK_IDX, "<UNK>", True

        cluster = self.miner.match(normalized_text)
        if cluster is None or int(cluster.cluster_id) not in self.cluster_to_idx:
            return "E_UNK", UNK_IDX, normalized_text, True

        idx = self.cluster_to_idx[int(cluster.cluster_id)]
        template_text = self.idx_to_template.get(idx, cluster.get_template())
        return f"E{idx - 1}", idx, template_text, False

    def save(self, path: Path) -> None:
        """Persist Drain3 miner and vocabulary state to disk."""
        path.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {
            "miner": self.miner,
            "cluster_to_idx": self.cluster_to_idx,
            "idx_to_template": self.idx_to_template,
            "next_idx": self._next_idx,
        }
        with open(path, "wb") as f:
            pickle.dump(payload, f)

    @classmethod
    def load(cls, path: Path) -> "LogTemplateParser":
        """Load a persisted parser instance from disk."""
        with open(path, "rb") as f:
            payload = pickle.load(f)
        instance = cls()
        instance.miner = payload["miner"]
        instance.cluster_to_idx = payload["cluster_to_idx"]
        instance.idx_to_template = payload["idx_to_template"]
        instance._next_idx = payload["next_idx"]
        return instance
