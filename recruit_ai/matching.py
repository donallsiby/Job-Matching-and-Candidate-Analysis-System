from __future__ import annotations

from dataclasses import asdict

from recruit_ai.extractors import CandidateProfile, JobProfile


def match_candidate_to_jobs(candidate: CandidateProfile, jobs: list[JobProfile]) -> list[dict]:
    results = [_score_job(candidate, job) for job in jobs]
    return sorted(results, key=lambda item: item["overall_score"], reverse=True)


def _score_job(candidate: CandidateProfile, job: JobProfile) -> dict:
    candidate_skills = set(candidate.skills)
    job_skills = set(job.skills)
    candidate_education = set(candidate.education)
    job_education = set(job.education)
    candidate_tech = set(candidate.technologies)
    job_tech = set(job.technologies)

    skill_score = _coverage(candidate_skills, job_skills)
    tech_score = _coverage(candidate_tech, job_tech)
    education_score = 100 if not job_education else _coverage(candidate_education, job_education)
    experience_score = 100 if not job.years_experience else min(candidate.years_experience / job.years_experience, 1) * 100

    overall = (
        skill_score * 0.42
        + experience_score * 0.24
        + education_score * 0.16
        + tech_score * 0.18
    )

    matched_skills = sorted(candidate_skills & job_skills)
    missing_skills = sorted(job_skills - candidate_skills)
    return {
        "job": asdict(job),
        "overall_score": round(overall, 1),
        "skill_match": round(skill_score, 1),
        "experience_match": round(experience_score, 1),
        "education_fit": round(education_score, 1),
        "technology_fit": round(tech_score, 1),
        "matched_skills": matched_skills,
        "missing_skills": missing_skills,
        "justification": _build_justification(candidate, job, matched_skills, missing_skills),
    }


def _coverage(candidate_items: set[str], required_items: set[str]) -> float:
    if not required_items:
        return 100.0
    return len(candidate_items & required_items) / len(required_items) * 100


def _build_justification(
    candidate: CandidateProfile,
    job: JobProfile,
    matched_skills: list[str],
    missing_skills: list[str],
) -> str:
    strengths = ", ".join(matched_skills[:8]) if matched_skills else "no direct skill overlap found"
    gaps = ", ".join(missing_skills[:6]) if missing_skills else "no major required skill gaps detected"
    exp = f"{candidate.years_experience:g} years found against {job.years_experience:g} requested"
    return f"Strongest overlap: {strengths}. Gaps to validate: {gaps}. Experience signal: {exp}."

