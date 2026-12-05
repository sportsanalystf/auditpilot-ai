"""A small local vector store for policy chunks.

Embeddings: TF-IDF (word 1-2 grams) reduced with truncated SVD (latent semantic analysis), L2-normalised.
Index: FAISS inner-product index (falls back to numpy when faiss is not installed).
Everything runs offline; no hosted vector database and no model download.
"""
from __future__ import annotations

import pickle
from pathlib import Path

import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize

try:
    import faiss  # type: ignore
except Exception:  # pragma: no cover
    faiss = None


class LocalVectorStore:
    def __init__(self) -> None:
        self.ids: list[str] = []
        self.meta: list[dict] = []
        self.vectorizer: TfidfVectorizer | None = None
        self.svd: TruncatedSVD | None = None
        self.tfidf = None
        self.dense: np.ndarray | None = None
        self.index = None

    # -- build --------------------------------------------------------------------------
    def build(self, chunks: list[dict]) -> None:
        self.ids = [c["chunk_id"] for c in chunks]
        self.meta = chunks
        texts = [f"{c.get('title', '')} {c['section_title']} {c['section_title']} {c['text']}" for c in chunks]
        self.vectorizer = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, stop_words="english", min_df=1)
        self.tfidf = self.vectorizer.fit_transform(texts)
        k = max(2, min(64, self.tfidf.shape[0] - 1, self.tfidf.shape[1] - 1))
        self.svd = TruncatedSVD(n_components=k, random_state=7)
        self.dense = normalize(self.svd.fit_transform(self.tfidf)).astype("float32")
        if faiss is not None:
            self.index = faiss.IndexFlatIP(self.dense.shape[1])
            self.index.add(self.dense)

    def embed(self, text: str) -> np.ndarray:
        v = self.vectorizer.transform([text])
        return normalize(self.svd.transform(v)).astype("float32"), v

    # -- query --------------------------------------------------------------------------
    def search(self, query: str, k: int = 8) -> list[tuple[int, float, float, float]]:
        """Return (position, hybrid score, dense score, keyword score), best first."""
        if not self.ids:
            return []
        qd, qs = self.embed(query)
        if self.index is not None:
            dscores, didx = self.index.search(qd, len(self.ids))
            dense = np.zeros(len(self.ids), dtype="float32")
            dense[didx[0]] = dscores[0]
        else:
            dense = (self.dense @ qd[0]).astype("float32")
        kw = (self.tfidf @ qs.T).toarray().ravel()
        kw = kw / kw.max() if kw.max() > 0 else kw
        hybrid = 0.55 * np.clip(dense, 0, 1) + 0.45 * kw
        order = np.argsort(-hybrid)[:k]
        return [(int(i), float(hybrid[i]), float(dense[i]), float(kw[i])) for i in order if hybrid[i] > 0.02]

    # -- persistence --------------------------------------------------------------------
    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as f:
            pickle.dump({"ids": self.ids, "meta": self.meta, "vectorizer": self.vectorizer, "svd": self.svd,
                         "tfidf": self.tfidf, "dense": self.dense}, f)

    @classmethod
    def load(cls, path: Path) -> "LocalVectorStore":
        s = cls()
        with open(path, "rb") as f:
            d = pickle.load(f)
        s.ids, s.meta, s.vectorizer, s.svd, s.tfidf, s.dense = d["ids"], d["meta"], d["vectorizer"], d["svd"], d["tfidf"], d["dense"]
        if faiss is not None and s.dense is not None:
            s.index = faiss.IndexFlatIP(s.dense.shape[1])
            s.index.add(s.dense)
        return s
