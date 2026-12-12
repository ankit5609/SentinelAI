"""PyTorch LSTM Sequence Autoencoder for unsupervised log anomaly detection."""
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset

from app.ml.parser import PAD_IDX


@dataclass(slots=True)
class LSTMAnomalyPrediction:
    """Single-window prediction from the LSTM Autoencoder."""

    is_anomaly: bool
    reconstruction_loss: float
    normalized_score: float


class LSTMAutoencoderNet(nn.Module):
    """Sequence-to-sequence LSTM Autoencoder over discrete log template tokens."""

    def __init__(self, vocab_size: int, embed_dim: int = 64, hidden_dim: int = 64, num_layers: int = 1):
        super().__init__()
        self.vocab_size = vocab_size
        self.embed_dim = embed_dim
        self.hidden_dim = hidden_dim
        self.num_layers = num_layers

        self.embedding = nn.Embedding(vocab_size, embed_dim, padding_idx=PAD_IDX)
        self.encoder = nn.LSTM(
            embed_dim,
            hidden_dim,
            num_layers=num_layers,
            batch_first=True,
        )
        self.decoder = nn.LSTM(
            hidden_dim,
            hidden_dim,
            num_layers=num_layers,
            batch_first=True,
        )
        self.output_proj = nn.Linear(hidden_dim, vocab_size)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """Encode token sequence to bottleneck vector and reconstruct token logits."""
        embedded = self.embedding(x)
        _, (h_n, _) = self.encoder(embedded)
        # Use final layer hidden state as sequence bottleneck and repeat across time steps
        latent = h_n[-1].unsqueeze(1).repeat(1, x.size(1), 1)
        decoded, _ = self.decoder(latent)
        return self.output_proj(decoded)


class LSTMAnomalyDetector:
    """Trainer, threshold calibrator, and inference wrapper for LSTMAutoencoderNet."""

    def __init__(
        self,
        vocab_size: int,
        embed_dim: int = 64,
        hidden_dim: int = 64,
        num_layers: int = 1,
        sigma_threshold: float = 3.0,
    ):
        self.vocab_size = vocab_size
        self.embed_dim = embed_dim
        self.hidden_dim = hidden_dim
        self.num_layers = num_layers
        self.sigma_threshold = sigma_threshold
        self.device = torch.device("cpu")

        self.net = LSTMAutoencoderNet(
            vocab_size=vocab_size,
            embed_dim=embed_dim,
            hidden_dim=hidden_dim,
            num_layers=num_layers,
        ).to(self.device)

        self.mean_loss: float = 0.0
        self.std_loss: float = 1.0
        self.threshold: float = 1.0
        self.is_trained: bool = False

    def fit(
        self,
        sequences: np.ndarray,
        epochs: int = 15,
        batch_size: int = 32,
        lr: float = 1e-3,
    ) -> dict[str, list[float]]:
        """Train LSTM Autoencoder on normal sequences and calibrate anomaly threshold."""
        if len(sequences) == 0:
            raise ValueError("Cannot train LSTMAnomalyDetector on empty sequences.")

        tensor_x = torch.tensor(sequences, dtype=torch.long)
        dataset = TensorDataset(tensor_x)
        loader = DataLoader(dataset, batch_size=min(batch_size, len(sequences)), shuffle=True)

        optimizer = torch.optim.Adam(self.net.parameters(), lr=lr)
        criterion = nn.CrossEntropyLoss(ignore_index=PAD_IDX)

        history: dict[str, list[float]] = {"train_loss": []}
        self.net.train()

        for _ in range(epochs):
            epoch_loss = 0.0
            batches = 0
            for (batch_x,) in loader:
                batch_x = batch_x.to(self.device)
                optimizer.zero_grad()
                logits = self.net(batch_x)
                loss = criterion(logits.view(-1, self.vocab_size), batch_x.view(-1))
                loss.backward()
                torch.nn.utils.clip_grad_norm_(self.net.parameters(), max_norm=5.0)
                optimizer.step()
                epoch_loss += float(loss.item())
                batches += 1
            history["train_loss"].append(epoch_loss / max(batches, 1))

        # Calibrate anomaly threshold on training normal distribution
        losses = self._compute_sequence_losses(sequences)
        self.mean_loss = float(np.mean(losses))
        self.std_loss = float(max(np.std(losses), 1e-3))
        self.threshold = float(self.mean_loss + self.sigma_threshold * self.std_loss)
        self.is_trained = True
        return history

    def _compute_sequence_losses(self, sequences: np.ndarray) -> np.ndarray:
        """Compute per-sequence reconstruction cross-entropy loss."""
        self.net.eval()
        criterion = nn.CrossEntropyLoss(ignore_index=PAD_IDX, reduction="none")
        losses: list[float] = []

        with torch.no_grad():
            tensor_x = torch.tensor(sequences, dtype=torch.long, device=self.device)
            logits = self.net(tensor_x)
            token_losses = criterion(
                logits.view(-1, self.vocab_size),
                tensor_x.view(-1),
            ).view(tensor_x.size(0), tensor_x.size(1))

            mask = (tensor_x != PAD_IDX).float()
            lengths = mask.sum(dim=1).clamp(min=1.0)
            seq_losses = (token_losses * mask).sum(dim=1) / lengths
            losses.extend(seq_losses.cpu().numpy().tolist())

        return np.array(losses, dtype=np.float64)

    def predict(self, sequences: np.ndarray) -> list[LSTMAnomalyPrediction]:
        """Predict anomaly flag and reconstruction loss for each sequence window."""
        if not self.is_trained:
            raise RuntimeError("LSTMAnomalyDetector is not trained.")

        losses = self._compute_sequence_losses(sequences)
        results: list[LSTMAnomalyPrediction] = []
        for loss in losses:
            # Sigmoid normalized around calibrated threshold (threshold -> 0.5)
            z = (loss - self.threshold) / max(self.std_loss, 1e-3)
            norm_score = float(1.0 / (1.0 + np.exp(-np.clip(z, -20.0, 20.0))))
            results.append(
                LSTMAnomalyPrediction(
                    is_anomaly=bool(loss > self.threshold),
                    reconstruction_loss=float(loss),
                    normalized_score=norm_score,
                )
            )
        return results

    def save(self, path: Path) -> None:
        """Save model weights and calibrated thresholds."""
        path.parent.mkdir(parents=True, exist_ok=True)
        torch.save(
            {
                "state_dict": self.net.state_dict(),
                "vocab_size": self.vocab_size,
                "embed_dim": self.embed_dim,
                "hidden_dim": self.hidden_dim,
                "num_layers": self.num_layers,
                "sigma_threshold": self.sigma_threshold,
                "mean_loss": self.mean_loss,
                "std_loss": self.std_loss,
                "threshold": self.threshold,
                "is_trained": self.is_trained,
            },
            path,
        )

    @classmethod
    def load(cls, path: Path) -> "LSTMAnomalyDetector":
        """Load trained LSTM Autoencoder detector from disk."""
        ckpt = torch.load(path, map_location="cpu", weights_only=True)
        instance = cls(
            vocab_size=ckpt["vocab_size"],
            embed_dim=ckpt["embed_dim"],
            hidden_dim=ckpt["hidden_dim"],
            num_layers=ckpt["num_layers"],
            sigma_threshold=ckpt["sigma_threshold"],
        )
        instance.net.load_state_dict(ckpt["state_dict"])
        instance.mean_loss = float(ckpt["mean_loss"])
        instance.std_loss = float(ckpt["std_loss"])
        instance.threshold = float(ckpt["threshold"])
        instance.is_trained = bool(ckpt["is_trained"])
        instance.net.eval()
        return instance
