import React, { useMemo, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  BarChart3,
  BriefcaseBusiness,
  CheckCircle2,
  FileSearch,
  Gauge,
  MessageSquareText,
  Play,
  Upload,
  Video,
} from 'lucide-react';
import './styles.css';

const API_BASE = import.meta.env.VITE_API_BASE ?? 'http://127.0.0.1:5097';

function App() {
  const [activeTab, setActiveTab] = useState('match');
  const [jobs, setJobs] = useState([]);
  const [resume, setResume] = useState(null);
  const [matchData, setMatchData] = useState(null);
  const [matchLoading, setMatchLoading] = useState(false);
  const [matchError, setMatchError] = useState('');
  const [interview, setInterview] = useState(null);
  const [candidateName, setCandidateName] = useState('');
  const [jobContext, setJobContext] = useState('');
  const [notes, setNotes] = useState('');
  const [interviewResult, setInterviewResult] = useState(null);
  const [interviewLoading, setInterviewLoading] = useState(false);
  const [interviewError, setInterviewError] = useState('');

  const bestMatch = matchData?.matches?.[0];
  const selectedContext = useMemo(() => {
    if (jobContext.trim()) return jobContext;
    if (bestMatch) return JSON.stringify(bestMatch.job, null, 2);
    return '';
  }, [jobContext, bestMatch]);

  async function runMatch() {
    setMatchError('');
    setMatchLoading(true);
    const form = new FormData();
    jobs.forEach((file) => form.append('jobs', file));
    form.append('resume', resume);
    try {
      const response = await fetch(`${API_BASE}/api/match`, { method: 'POST', body: form });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error ?? 'Matching failed');
      setMatchData(payload);
      setCandidateName(payload.candidate.name);
      setActiveTab('match');
    } catch (error) {
      setMatchError(error.message);
    } finally {
      setMatchLoading(false);
    }
  }

  async function runInterview() {
    setInterviewError('');
    setInterviewLoading(true);
    const form = new FormData();
    form.append('candidateName', candidateName);
    form.append('jobContext', selectedContext);
    form.append('notes', notes);
    if (interview) form.append('interview', interview);
    try {
      const response = await fetch(`${API_BASE}/api/interview/analyze`, { method: 'POST', body: form });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error ?? 'Interview analysis failed');
      setInterviewResult(payload);
    } catch (error) {
      setInterviewError(error.message);
    } finally {
      setInterviewLoading(false);
    }
  }

  return (
    <main className="shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark"><FileSearch size={22} /></div>
          <div>
            <h1>Candidate Eval</h1>
            <p>Recruitment intelligence</p>
          </div>
        </div>
        <nav className="nav">
          <button className={activeTab === 'match' ? 'active' : ''} onClick={() => setActiveTab('match')}>
            <BriefcaseBusiness size={18} /> Job Matching
          </button>
          <button className={activeTab === 'interview' ? 'active' : ''} onClick={() => setActiveTab('interview')}>
            <Video size={18} /> Interview Analysis
          </button>
        </nav>
        <div className="status-panel">
          <span className="status-dot" />
          <div>
            <strong>API target</strong>
            <p>{API_BASE}</p>
          </div>
        </div>
      </aside>

      <section className="workspace">
        <header className="topbar">
          <div>
            <p className="eyebrow">Recruiter Workspace</p>
            <h2>{activeTab === 'match' ? 'Match candidates to open roles' : 'Evaluate interview performance'}</h2>
          </div>
          {bestMatch && (
            <div className="best-fit">
              <Gauge size={18} />
              <span>Best fit: {bestMatch.job.title}</span>
              <strong>{bestMatch.overallScore}%</strong>
            </div>
          )}
        </header>

        {activeTab === 'match' ? (
          <JobMatching
            jobs={jobs}
            resume={resume}
            setJobs={setJobs}
            setResume={setResume}
            runMatch={runMatch}
            loading={matchLoading}
            error={matchError}
            data={matchData}
          />
        ) : (
          <InterviewAnalysis
            interview={interview}
            setInterview={setInterview}
            candidateName={candidateName}
            setCandidateName={setCandidateName}
            jobContext={jobContext}
            setJobContext={setJobContext}
            selectedContext={selectedContext}
            notes={notes}
            setNotes={setNotes}
            runInterview={runInterview}
            loading={interviewLoading}
            error={interviewError}
            result={interviewResult}
          />
        )}
      </section>
    </main>
  );
}

function JobMatching({ jobs, resume, setJobs, setResume, runMatch, loading, error, data }) {
  return (
    <div className="content-grid">
      <section className="panel input-panel">
        <h3>Uploads</h3>
        <FileDrop
          icon={<BriefcaseBusiness size={20} />}
          label="Job descriptions"
          detail="TXT or JSON, multiple files"
          multiple
          accept=".txt,.json"
          files={jobs}
          onChange={(files) => setJobs(files)}
        />
        <FileDrop
          icon={<Upload size={20} />}
          label="Candidate resume"
          detail="TXT, PDF text, or DOCX"
          accept=".txt,.pdf,.docx"
          files={resume ? [resume] : []}
          onChange={(files) => setResume(files[0] ?? null)}
        />
        <button className="primary-action" disabled={loading || jobs.length === 0 || !resume} onClick={runMatch}>
          <Play size={18} /> {loading ? 'Analyzing...' : 'Analyze Matches'}
        </button>
        {error && <p className="error">{error}</p>}
      </section>

      <section className="panel results-panel">
        <h3>Match Analytics</h3>
        {!data ? (
          <EmptyState text="Upload job descriptions and a resume to generate ranked role matches." />
        ) : (
          <>
            <CandidateStrip candidate={data.candidate} />
            <div className="match-list">
              {data.matches.map((match) => (
                <MatchCard key={match.job.title} match={match} />
              ))}
            </div>
          </>
        )}
      </section>
    </div>
  );
}

function InterviewAnalysis({
  interview,
  setInterview,
  candidateName,
  setCandidateName,
  jobContext,
  setJobContext,
  selectedContext,
  notes,
  setNotes,
  runInterview,
  loading,
  error,
  result,
}) {
  return (
    <div className="content-grid">
      <section className="panel input-panel">
        <h3>Interview Input</h3>
        <label className="field">
          <span>Candidate name</span>
          <input value={candidateName} onChange={(event) => setCandidateName(event.target.value)} placeholder="Candidate name" />
        </label>
        <FileDrop
          icon={<Video size={20} />}
          label="Interview file"
          detail="TXT/VTT/SRT or media with Groq key"
          accept=".txt,.md,.json,.vtt,.srt,.mp4,.mov,.m4a,.mp3,.wav"
          files={interview ? [interview] : []}
          onChange={(files) => setInterview(files[0] ?? null)}
        />
        <label className="field">
          <span>Role context</span>
          <textarea value={jobContext} onChange={(event) => setJobContext(event.target.value)} placeholder={selectedContext || 'Paste role context or run job matching first'} />
        </label>
        <label className="field">
          <span>Interview notes</span>
          <textarea value={notes} onChange={(event) => setNotes(event.target.value)} placeholder="Paste interview notes for analysis or as a fallback for media files." />
        </label>
        <button className="primary-action" disabled={loading || !candidateName.trim()} onClick={runInterview}>
          <MessageSquareText size={18} /> {loading ? 'Evaluating...' : 'Evaluate Interview'}
        </button>
        {error && <p className="error">{error}</p>}
      </section>

      <section className="panel results-panel">
        <h3>Evaluation</h3>
        {!result ? (
          <EmptyState text="Run an interview evaluation to see RAG evidence, scores, and recommendations." />
        ) : (
          <>
            <div className="score-grid">
              <Score label="Communication" value={result.communicationScore} />
              <Score label="Active Listening" value={result.listeningScore} />
              <Score label="Engagement" value={result.engagementScore} />
            </div>
            <div className="summary-box">
              <h4>Contextual Summary</h4>
              <p>{result.summary}</p>
            </div>
            <EvidenceList title="Retrieved Evidence" items={result.evidence} />
            <EvidenceList title="Recommendations" items={result.recommendations} />
          </>
        )}
      </section>
    </div>
  );
}

function FileDrop({ icon, label, detail, multiple = false, accept, files, onChange }) {
  return (
    <label className="file-drop">
      <input
        type="file"
        multiple={multiple}
        accept={accept}
        onChange={(event) => onChange(Array.from(event.target.files ?? []))}
      />
      <span className="file-icon">{icon}</span>
      <span>
        <strong>{label}</strong>
        <small>{files.length ? files.map((file) => file.name).join(', ') : detail}</small>
      </span>
    </label>
  );
}

function CandidateStrip({ candidate }) {
  return (
    <div className="candidate-strip">
      <div>
        <p className="eyebrow">Candidate</p>
        <h4>{candidate.name}</h4>
      </div>
      <div><strong>{candidate.yearsExperience}</strong><span>Years</span></div>
      <div><strong>{candidate.skills.length}</strong><span>Skills</span></div>
      <div><strong>{candidate.certifications.length}</strong><span>Certs</span></div>
    </div>
  );
}

function MatchCard({ match }) {
  return (
    <article className="match-card">
      <div className="match-head">
        <div>
          <h4>{match.job.title}</h4>
          <p>{match.justification}</p>
        </div>
        <div className="score-ring">{match.overallScore}%</div>
      </div>
      <div className="metric-row">
        <Metric label="Skills" value={match.skillMatch} />
        <Metric label="Experience" value={match.experienceMatch} />
        <Metric label="Education" value={match.educationFit} />
        <Metric label="Tech" value={match.technologyFit} />
      </div>
      <div className="chips">
        {match.matchedSkills.slice(0, 10).map((skill) => <span key={skill} className="chip positive"><CheckCircle2 size={14} />{skill}</span>)}
        {match.missingSkills.slice(0, 6).map((skill) => <span key={skill} className="chip muted">{skill}</span>)}
      </div>
    </article>
  );
}

function Metric({ label, value }) {
  return (
    <div className="metric">
      <span>{label}</span>
      <div><i style={{ width: `${value}%` }} /></div>
      <strong>{value}%</strong>
    </div>
  );
}

function Score({ label, value }) {
  return (
    <div className="score-tile">
      <BarChart3 size={18} />
      <span>{label}</span>
      <strong>{value}/100</strong>
    </div>
  );
}

function EvidenceList({ title, items }) {
  return (
    <div className="evidence">
      <h4>{title}</h4>
      {items.map((item, index) => <p key={`${title}-${index}`}>{item}</p>)}
    </div>
  );
}

function EmptyState({ text }) {
  return <div className="empty-state"><FileSearch size={36} /><p>{text}</p></div>;
}

createRoot(document.getElementById('root')).render(<App />);

