from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pypdf import PdfReader


SKILL_TERMS = {
    "python",
    "java",
    "javascript",
    "typescript",
    "sql",
    "nosql",
    "pandas",
    "numpy",
    "scikit-learn",
    "sklearn",
    "tensorflow",
    "pytorch",
    "machine learning",
    "deep learning",
    "nlp",
    "llm",
    "large language models",
    "prompt engineering",
    "rag",
    "retrieval augmented generation",
    "vector database",
    "chromadb",
    "pinecone",
    "faiss",
    "langchain",
    "llamaindex",
    "openai",
    "groq",
    "fastapi",
    "flask",
    "streamlit",
    "docker",
    "kubernetes",
    "aws",
    "azure",
    "gcp",
    "git",
    "ci/cd",
    "rest api",
    "microservices",
    "data analysis",
    "communication",
    "leadership",
}

DEGREE_TERMS = {
    "bachelor",
    "b.tech",
    "btech",
    "b.e",
    "master",
    "m.tech",
    "mtech",
    "m.s",
    "mba",
    "phd",
    "doctorate",
}

CERT_PATTERNS = [
    r"aws certified[^\n,.]*",
    r"azure certified[^\n,.]*",
    r"google cloud certified[^\n,.]*",
    r"certified [^\n,.]*",
    r"certification in [^\n,.]*",
]


@dataclass
class CandidateProfile:
    name: str = "Candidate"
    skills: list[str] = field(default_factory=list)
    years_experience: float = 0
    education: list[str] = field(default_factory=list)
    certifications: list[str] = field(default_factory=list)
    technologies: list[str] = field(default_factory=list)
    raw_text: str = ""


@dataclass
class JobProfile:
    title: str
    skills: list[str] = field(default_factory=list)
    years_experience: float = 0
    education: list[str] = field(default_factory=list)
    responsibilities: list[str] = field(default_factory=list)
    technologies: list[str] = field(default_factory=list)
    raw_text: str = ""


def read_upload_text(file_name: str, data: bytes) -> str:
    suffix = Path(file_name).suffix.lower()
    if suffix == ".pdf":
        return _read_pdf(data)
    if suffix == ".docx":
        return _read_docx(data)
    return data.decode("utf-8", errors="ignore")


def parse_job_descriptions(file_name: str, data: bytes) -> list[JobProfile]:
    text = read_upload_text(file_name, data)
    suffix = Path(file_name).suffix.lower()
    if suffix == ".json":
        return _parse_job_json(text)
    return [_job_from_text(Path(file_name).stem.replace("_", " ").title(), text)]


def extract_candidate(file_name: str, data: bytes) -> CandidateProfile:
    text = read_upload_text(file_name, data)
    name = _guess_name(text) or Path(file_name).stem.replace("_", " ").title()
    skills = _extract_terms(text, SKILL_TERMS)
    education = _extract_terms(text, DEGREE_TERMS)
    certifications = _extract_certifications(text)
    return CandidateProfile(
        name=name,
        skills=skills,
        years_experience=_extract_years(text),
        education=education,
        certifications=certifications,
        technologies=skills,
        raw_text=text,
    )


def _read_pdf(data: bytes) -> str:
    from io import BytesIO

    reader = PdfReader(BytesIO(data))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _read_docx(data: bytes) -> str:
    try:
        from docx import Document
    except ImportError as exc:
        raise RuntimeError("DOCX support requires python-docx. Install it in myenv or upload PDF/TXT.") from exc

    from io import BytesIO

    document = Document(BytesIO(data))
    return "\n".join(paragraph.text for paragraph in document.paragraphs)


def _parse_job_json(text: str) -> list[JobProfile]:
    payload = json.loads(text)
    jobs = payload if isinstance(payload, list) else payload.get("jobs", [payload])
    return [_job_from_mapping(item) for item in jobs]


def _job_from_mapping(item: dict[str, Any]) -> JobProfile:
    title = str(item.get("title") or item.get("role") or "Untitled Role")
    raw_text = json.dumps(item, indent=2)
    skills = _normalize_list(item.get("skills")) or _extract_terms(raw_text, SKILL_TERMS)
    education = _normalize_list(item.get("education")) or _extract_terms(raw_text, DEGREE_TERMS)
    responsibilities = _normalize_list(item.get("responsibilities"))
    technologies = _normalize_list(item.get("technologies")) or skills
    return JobProfile(
        title=title,
        skills=sorted(set(skill.lower() for skill in skills)),
        years_experience=_extract_years(raw_text),
        education=sorted(set(education)),
        responsibilities=responsibilities,
        technologies=sorted(set(tech.lower() for tech in technologies)),
        raw_text=raw_text,
    )


def _job_from_text(title: str, text: str) -> JobProfile:
    responsibilities = _extract_bullets(text)
    skills = _extract_terms(text, SKILL_TERMS)
    return JobProfile(
        title=title,
        skills=skills,
        years_experience=_extract_years(text),
        education=_extract_terms(text, DEGREE_TERMS),
        responsibilities=responsibilities,
        technologies=skills,
        raw_text=text,
    )


def _extract_terms(text: str, vocabulary: set[str]) -> list[str]:
    lowered = text.lower()
    matches = []
    for term in vocabulary:
        pattern = r"(?<![a-z0-9+#.])" + re.escape(term.lower()) + r"(?![a-z0-9+#.])"
        if re.search(pattern, lowered):
            matches.append(term)
    return sorted(set(matches))


def _extract_years(text: str) -> float:
    lowered = text.lower()
    values = [float(match) for match in re.findall(r"(\d+(?:\.\d+)?)\+?\s*(?:years|yrs)", lowered)]
    if values:
        return max(values)
    ranges = re.findall(r"(\d+)\s*[-to]+\s*(\d+)\s*(?:years|yrs)", lowered)
    return float(max(int(high) for _, high in ranges)) if ranges else 0


def _extract_bullets(text: str) -> list[str]:
    bullets = []
    for line in text.splitlines():
        cleaned = re.sub(r"^[\s\-*•\d.)]+", "", line).strip()
        if 20 <= len(cleaned) <= 220:
            bullets.append(cleaned)
    return bullets[:12]


def _extract_certifications(text: str) -> list[str]:
    lowered = text.lower()
    results = []
    for pattern in CERT_PATTERNS:
        results.extend(match.strip().title() for match in re.findall(pattern, lowered))
    return sorted(set(results))[:10]


def _guess_name(text: str) -> str | None:
    for line in text.splitlines()[:8]:
        cleaned = line.strip()
        if 2 <= len(cleaned.split()) <= 4 and not any(ch.isdigit() for ch in cleaned):
            if "resume" not in cleaned.lower() and "curriculum" not in cleaned.lower():
                return cleaned
    return None


def _normalize_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [item.strip() for item in re.split(r"[,;\n]", value) if item.strip()]
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return []

