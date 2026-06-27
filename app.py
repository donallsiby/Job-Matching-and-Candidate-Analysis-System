from __future__ import annotations

import json

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from recruit_ai.extractors import extract_candidate, parse_job_descriptions
from recruit_ai.matching import match_candidate_to_jobs
from recruit_ai.rag import analyze_interview, process_interview_upload


load_dotenv()

st.set_page_config(page_title="Candidate Evaluation Tool", page_icon="CE", layout="wide")

st.title("Candidate Evaluation Tool")
st.caption("Match resumes to roles and evaluate interview performance with persistent RAG.")


def _read_uploaded(upload):
    return upload.name, upload.getvalue()


with st.sidebar:
    st.header("Workspace")
    st.write("Vector data is stored in `data/chroma`.")
    st.write("Set `GROQ_API_KEY` in `.env` for AI generated interview summaries.")

tabs = st.tabs(["Job Matching", "Interview Analysis"])

with tabs[0]:
    st.subheader("Job Matching System")
    left, right = st.columns(2)
    with left:
        job_uploads = st.file_uploader(
            "Upload job descriptions",
            type=["txt", "json"],
            accept_multiple_files=True,
        )
    with right:
        resume_upload = st.file_uploader("Upload candidate resume", type=["pdf", "txt", "docx"])

    if st.button("Analyze Matches", type="primary", disabled=not job_uploads or not resume_upload):
        try:
            jobs = []
            for upload in job_uploads:
                name, data = _read_uploaded(upload)
                jobs.extend(parse_job_descriptions(name, data))
            resume_name, resume_data = _read_uploaded(resume_upload)
            candidate = extract_candidate(resume_name, resume_data)
            st.session_state["candidate"] = candidate
            st.session_state["jobs"] = jobs
            st.session_state["matches"] = match_candidate_to_jobs(candidate, jobs)
        except Exception as exc:
            st.error(f"Unable to analyze uploads: {exc}")

    if "matches" in st.session_state:
        candidate = st.session_state["candidate"]
        matches = st.session_state["matches"]
        st.markdown(f"**Candidate:** {candidate.name}")
        st.write(
            {
                "skills": candidate.skills,
                "years_experience": candidate.years_experience,
                "education": candidate.education,
                "certifications": candidate.certifications,
            }
        )

        table = pd.DataFrame(
            [
                {
                    "Role": item["job"]["title"],
                    "Overall": item["overall_score"],
                    "Skill": item["skill_match"],
                    "Experience": item["experience_match"],
                    "Education": item["education_fit"],
                    "Technology": item["technology_fit"],
                }
                for item in matches
            ]
        )
        st.dataframe(table, use_container_width=True, hide_index=True)

        for item in matches:
            with st.expander(f"{item['job']['title']} - {item['overall_score']}% match"):
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("Skill match", f"{item['skill_match']}%")
                c2.metric("Experience match", f"{item['experience_match']}%")
                c3.metric("Education fit", f"{item['education_fit']}%")
                c4.metric("Technology fit", f"{item['technology_fit']}%")
                st.write(item["justification"])
                st.markdown("**Matched skills**")
                st.write(", ".join(item["matched_skills"]) or "None detected")
                st.markdown("**Skills to validate**")
                st.write(", ".join(item["missing_skills"]) or "No major gaps")

with tabs[1]:
    st.subheader("Interview Analysis Module")
    interview_upload = st.file_uploader(
        "Upload interview file",
        type=["mp4", "mov", "m4a", "mp3", "wav", "txt", "vtt", "srt", "json"],
    )
    candidate_name = st.text_input(
        "Candidate name",
        value=getattr(st.session_state.get("candidate"), "name", ""),
    )
    job_context = ""
    if "matches" in st.session_state and st.session_state["matches"]:
        top_job = st.session_state["matches"][0]["job"]
        job_context = json.dumps(top_job, indent=2)
    job_context = st.text_area("Role context", value=job_context, height=140)
    support_notes = st.text_area(
        "Optional interview notes",
        height=160,
        placeholder="Paste notes here if the uploaded media cannot be processed automatically.",
    )

    ready = bool(interview_upload and candidate_name.strip())
    if st.button("Evaluate Interview", type="primary", disabled=not ready):
        name, data = _read_uploaded(interview_upload)
        interview_text = process_interview_upload(name, data, support_notes)
        if not interview_text:
            st.warning("Add interview notes or configure `GROQ_API_KEY` so the interview can be prepared for analysis.")
        else:
            analysis = analyze_interview(candidate_name.strip(), interview_text, job_context)
            st.session_state["interview_analysis"] = analysis

    if "interview_analysis" in st.session_state:
        analysis = st.session_state["interview_analysis"]
        m1, m2, m3 = st.columns(3)
        m1.metric("Communication", f"{analysis.communication_score}/100")
        m2.metric("Active listening", f"{analysis.listening_score}/100")
        m3.metric("Engagement", f"{analysis.engagement_score}/100")
        st.markdown("**Contextual summary**")
        st.write(analysis.summary)
        st.markdown("**Retrieved evidence**")
        for excerpt in analysis.evidence:
            st.info(excerpt)
        st.markdown("**Recommendations**")
        for recommendation in analysis.recommendations:
            st.write(f"- {recommendation}")

