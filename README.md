# Job Matching and Candidate Analysis System

A modern candidate evaluation platform combining a React frontend, ASP.NET Core API, and recruitment intelligence features.

## What this repository contains

- `web/api/` — ASP.NET Core minimal API for resume/job matching, interview evaluation, and local vector-based evidence retrieval.
- `web/client/` — React + Vite frontend with upload-driven candidate/job matching and interview analysis screens.
- `recruit_ai/` — Python prototype modules for extraction and matching logic.
- `samples/` — example job descriptions, resume, and interview text to test the application.

## Key features

- Job matching across multiple uploaded job descriptions.
- Candidate resume parsing for skills, experience, education, certifications, and technologies.
- Role fit scoring with skill, experience, education, and technology analysis.
- Interview analysis using text or media files with fallback local scoring.
- Local vector storage for retrieved interview evidence.
- Clean React dashboard for recruiters with match and interview workflows.

## Recommended project flow

1. Run the .NET API from `web/api/`.
2. Run the React client from `web/client/`.
3. Upload job descriptions and candidate resumes to get ranked matches.
4. Evaluate interview notes or recordings using the interview analysis workflow.

## Setup

### 1. API

```powershell
cd web/api
dotnet restore
dotnet run --urls http://127.0.0.1:5097
```

### 2. Frontend

```powershell
cd web/client
npm install
npm run dev
```

Open the UI at `http://127.0.0.1:5173`.

## Environment variables

Create or update a local `.env` file in the repository root if you use the Groq media transcription / LLM features.

```text
GROQ_API_KEY=your_rotated_key_here
```

> `.env` is excluded from source control. Do not commit API keys.

## Files to ignore

The repository is configured to ignore:

- local Python virtual environments (`myenv/`)
- build artifacts and caches (`web/client/dist/`, `web/api/bin/`, `web/api/obj/`)
- Node and Python runtime folders (`web/client/node_modules/`, `__pycache__/`)
- `.env` files and generated local data files

## Project architecture

```text
React App (web/client)
  -> uploads jobs, resume, interview input
  -> calls ASP.NET Core API at /api/match and /api/interview/analyze

ASP.NET Core API (web/api)
  -> parses uploads and extracts candidate/job profiles
  -> scores matches and returns ranked job fit
  -> persists interview chunks and searches local evidence
  -> optionally calls Groq for richer interview analysis

Python prototype (recruit_ai)
  -> legacy extraction and matching helpers for research and migration
```

## Usage

- Upload TXT/JSON job descriptions
- Upload resume file for candidate profile extraction
- Generate ranked matches and review fit justification
- Provide interview notes or files for interview evaluation
- Review communication, listening, engagement scores and evidence

## Notes

- Keep `.env` local and do not push secrets.
- The React frontend uses a proxy to the local API for development.
- The API can serve the built React app from `web/client/dist/` if deployed together.

## Push instructions

To push to GitHub once the repository is ready:

```powershell
git remote add origin https://github.com/donallsiby/Job-Matching-and-Candidate-Analysis-System.git
git branch -M main
git push -u origin main
```

