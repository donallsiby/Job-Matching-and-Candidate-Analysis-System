# React + .NET Candidate Evaluation Website

This is the production-style version of the Candidate Evaluation Tool.

## Structure

- `api/` - ASP.NET Core minimal API for parsing, matching, interview analysis, and persistent vector search.
- `client/` - React website built with Vite.

## Environment

The API reads `GROQ_API_KEY` from the environment. Keep using your existing root `.env` for the Python prototype, but for .NET either set the variable in the terminal or launch from an environment that already has it.

PowerShell:

```powershell
$env:GROQ_API_KEY="your_rotated_key_here"
```

## Run The API

```powershell
cd web\api
dotnet run --urls http://127.0.0.1:5097
```

## Run The React App

```powershell
cd web\client
npm install
npm run dev
```

Open:

```text
http://127.0.0.1:5173
```

## Notes

- TXT and JSON job descriptions are supported.
- TXT interview files and notes work locally.
- Media interview files can be processed when `GROQ_API_KEY` is configured.
- Vector data is persisted by the API under its build output in `data/vector-index.json`.

