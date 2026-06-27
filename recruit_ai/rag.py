from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

import chromadb
import numpy as np
from chromadb.api.types import Documents, EmbeddingFunction, Embeddings
from dotenv import load_dotenv
from groq import Groq
from sklearn.feature_extraction.text import HashingVectorizer


PERSIST_DIR = Path("data/chroma")
FALLBACK_INDEX = Path("data/local_vector_index.json")


class LocalHashEmbedding(EmbeddingFunction):
    """Deterministic local embeddings that avoid model downloads during demos."""

    def __init__(self, dimensions: int = 384) -> None:
        self.vectorizer = HashingVectorizer(
            n_features=dimensions,
            alternate_sign=False,
            norm="l2",
            ngram_range=(1, 2),
        )

    def __call__(self, input: Documents) -> Embeddings:
        matrix = self.vectorizer.transform(list(input))
        return matrix.astype(np.float32).toarray().tolist()


@dataclass
class InterviewAnalysis:
    summary: str
    communication_score: int
    listening_score: int
    engagement_score: int
    evidence: list[str]
    recommendations: list[str]


def process_interview_upload(file_name: str, data: bytes, fallback_notes: str = "") -> str:
    suffix = Path(file_name).suffix.lower()
    if suffix in {".txt", ".md", ".json", ".vtt", ".srt"}:
        return data.decode("utf-8", errors="ignore")

    generated = _try_groq_interview_capture(file_name, data)
    if generated.strip():
        return generated

    return fallback_notes.strip()


def index_interview(candidate_name: str, interview_text: str) -> str:
    interview_id = _stable_id(candidate_name + interview_text[:500])
    chunks = _chunk_text(interview_text)
    if not chunks:
        return interview_id

    try:
        collection = _collection()
        ids = [f"{interview_id}-{index}" for index in range(len(chunks))]
        metadatas = [
            {"candidate": candidate_name, "interview_id": interview_id, "chunk": index}
            for index in range(len(chunks))
        ]
        collection.upsert(ids=ids, documents=chunks, metadatas=metadatas)
    except Exception:
        _fallback_upsert(candidate_name, interview_id, chunks)
    return interview_id


def analyze_interview(candidate_name: str, interview_text: str, job_context: str = "") -> InterviewAnalysis:
    interview_id = index_interview(candidate_name, interview_text)
    evidence = retrieve_context(interview_id, job_context)
    llm_result = _try_llm_analysis(candidate_name, job_context, evidence)
    if llm_result:
        return llm_result
    return _fallback_analysis(interview_text, evidence)


def retrieve_context(interview_id: str, job_context: str = "") -> list[str]:
    queries = [
        "clear communication concise structured answer",
        "active listening responds directly to interviewer question",
        "engagement rapport enthusiasm examples",
        job_context[:500],
    ]
    active_queries = [query for query in queries if query.strip()]
    try:
        collection = _collection()
        results = collection.query(
            query_texts=active_queries,
            n_results=3,
            where={"interview_id": interview_id},
        )
        documents = []
        for group in results.get("documents", []):
            documents.extend(group)
    except Exception:
        documents = _fallback_query(interview_id, active_queries, n_results=6)
    # Keep the most relevant unique excerpts while preserving order.
    seen = set()
    unique = []
    for doc in documents:
        key = doc[:80]
        if key not in seen:
            seen.add(key)
            unique.append(doc)
    return unique[:6]


def _collection():
    PERSIST_DIR.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(PERSIST_DIR))
    return client.get_or_create_collection(
        name="interview_segments",
        embedding_function=LocalHashEmbedding(),
        metadata={"hnsw:space": "cosine"},
    )


def _fallback_upsert(candidate_name: str, interview_id: str, chunks: list[str]) -> None:
    FALLBACK_INDEX.parent.mkdir(parents=True, exist_ok=True)
    records = _load_fallback_records()
    records = [record for record in records if record.get("interview_id") != interview_id]
    embeddings = [_plain_vector(vector) for vector in LocalHashEmbedding()(chunks)]
    for index, (chunk, embedding) in enumerate(zip(chunks, embeddings)):
        records.append(
            {
                "id": f"{interview_id}-{index}",
                "candidate": candidate_name,
                "interview_id": interview_id,
                "chunk": index,
                "document": chunk,
                "embedding": embedding,
            }
        )
    FALLBACK_INDEX.write_text(json.dumps(records, indent=2), encoding="utf-8")


def _fallback_query(interview_id: str, queries: list[str], n_results: int) -> list[str]:
    records = [record for record in _load_fallback_records() if record.get("interview_id") == interview_id]
    if not records:
        return []
    query_embeddings = [_plain_vector(vector) for vector in LocalHashEmbedding()(queries)]
    scored = []
    for record in records:
        vector = np.array(record["embedding"], dtype=np.float32)
        score = max(_cosine_similarity(np.array(query, dtype=np.float32), vector) for query in query_embeddings)
        scored.append((score, record["document"]))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [document for _, document in scored[:n_results]]


def _load_fallback_records() -> list[dict]:
    if not FALLBACK_INDEX.exists():
        return []
    try:
        return json.loads(FALLBACK_INDEX.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []


def _cosine_similarity(left: np.ndarray, right: np.ndarray) -> float:
    denominator = np.linalg.norm(left) * np.linalg.norm(right)
    if denominator == 0:
        return 0.0
    return float(np.dot(left, right) / denominator)


def _plain_vector(vector) -> list[float]:
    return np.asarray(vector, dtype=np.float32).reshape(-1).tolist()


def _try_groq_interview_capture(file_name: str, data: bytes) -> str:
    load_dotenv()
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return ""

    suffix = Path(file_name).suffix or ".mp4"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp:
        temp.write(data)
        temp_path = temp.name
    try:
        client = Groq(api_key=api_key)
        with open(temp_path, "rb") as uploaded:
            response = client.audio.transcriptions.create(
                file=(Path(file_name).name, uploaded.read()),
                model="whisper-large-v3-turbo",
                response_format="text",
            )
        return str(response)
    except Exception:
        return ""
    finally:
        try:
            os.unlink(temp_path)
        except OSError:
            pass


def _try_llm_analysis(candidate_name: str, job_context: str, evidence: list[str]) -> InterviewAnalysis | None:
    load_dotenv()
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return None

    prompt = f"""
Evaluate this interview evidence for candidate {candidate_name}.
Job context:
{job_context[:1200]}

Retrieved interview evidence:
{chr(10).join(f"- {item}" for item in evidence)}

Return concise feedback with communication, active listening, and engagement scores out of 100.
"""
    try:
        client = Groq(api_key=api_key)
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[
                {"role": "system", "content": "You are a fair interview evaluator. Ground every claim in supplied evidence."},
                {"role": "user", "content": prompt},
            ],
            temperature=0.2,
        )
        text = response.choices[0].message.content or ""
        scores = [int(value) for value in re.findall(r"\b(\d{1,3})\b", text) if 0 <= int(value) <= 100]
        while len(scores) < 3:
            scores.append(75)
        return InterviewAnalysis(
            summary=text,
            communication_score=scores[0],
            listening_score=scores[1],
            engagement_score=scores[2],
            evidence=evidence,
            recommendations=_recommendations_from_scores(scores[:3]),
        )
    except Exception:
        return None


def _fallback_analysis(text: str, evidence: list[str]) -> InterviewAnalysis:
    words = re.findall(r"\b\w+\b", text.lower())
    sentences = [s.strip() for s in re.split(r"[.!?]+", text) if s.strip()]
    avg_sentence = (len(words) / max(len(sentences), 1)) if words else 0
    filler_count = sum(words.count(term) for term in ["um", "uh", "like", "basically", "actually"])
    direct_markers = sum(phrase in text.lower() for phrase in ["yes", "to answer", "for example", "because", "i would"])
    engagement_markers = sum(phrase in text.lower() for phrase in ["thank", "excited", "interested", "collaborate", "team"])

    communication = _clamp(82 - filler_count * 4 - max(avg_sentence - 28, 0) * 1.5)
    listening = _clamp(62 + direct_markers * 7)
    engagement = _clamp(60 + engagement_markers * 8 + min(len(sentences), 12))
    summary = (
        "The interview shows analyzable signals for clarity, responsiveness, and engagement. "
        "Scores are generated from retrieved segments and linguistic indicators because no live LLM response was available."
    )
    return InterviewAnalysis(
        summary=summary,
        communication_score=communication,
        listening_score=listening,
        engagement_score=engagement,
        evidence=evidence,
        recommendations=_recommendations_from_scores([communication, listening, engagement]),
    )


def _recommendations_from_scores(scores: list[int]) -> list[str]:
    labels = ["communication clarity", "direct responsiveness", "interviewer engagement"]
    recs = []
    for label, score in zip(labels, scores):
        if score < 75:
            recs.append(f"Strengthen {label} with tighter examples and more explicit structure.")
    return recs or ["Maintain the current interview style and add more quantified examples where possible."]


def _chunk_text(text: str, chunk_size: int = 900, overlap: int = 120) -> list[str]:
    cleaned = re.sub(r"\s+", " ", text).strip()
    chunks = []
    start = 0
    while start < len(cleaned):
        chunks.append(cleaned[start : start + chunk_size])
        start += chunk_size - overlap
    return chunks


def _stable_id(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8", errors="ignore")).hexdigest()[:16]


def _clamp(value: float) -> int:
    return int(max(0, min(100, round(value))))
