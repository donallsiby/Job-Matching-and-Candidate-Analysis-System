using System.Net.Http.Headers;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using Microsoft.Extensions.FileProviders;

ApiHelpers.LoadDotEnv();

var builder = WebApplication.CreateBuilder(args);

builder.Services.AddCors(options =>
{
    options.AddPolicy("Client", policy =>
        policy.WithOrigins("http://127.0.0.1:5173", "http://localhost:5173")
            .AllowAnyHeader()
            .AllowAnyMethod());
});
builder.Services.AddHttpClient();
builder.Services.AddSingleton<RecruitmentAnalyzer>();
builder.Services.AddSingleton<VectorStore>();

var app = builder.Build();

var clientDistPath = Path.GetFullPath(Path.Combine(builder.Environment.ContentRootPath, "..", "client", "dist"));
if (Directory.Exists(clientDistPath))
{
    app.UseDefaultFiles(new DefaultFilesOptions
    {
        FileProvider = new PhysicalFileProvider(clientDistPath),
        DefaultFileNames = new List<string> { "index.html" }
    });
    app.UseStaticFiles(new StaticFileOptions
    {
        FileProvider = new PhysicalFileProvider(clientDistPath),
        RequestPath = string.Empty
    });
}

app.UseCors("Client");

app.MapGet("/api/health", () => Results.Ok(new { status = "ok", service = "CandidateEval.Api" }));

app.MapPost("/api/match", async (HttpRequest request, RecruitmentAnalyzer analyzer) =>
{
    var form = await request.ReadFormAsync();
    var jobs = new List<JobProfile>();

    foreach (var file in form.Files.Where(file => file.Name == "jobs"))
    {
        var text = await ApiHelpers.ReadUploadText(file);
        jobs.AddRange(analyzer.ParseJobs(file.FileName, text));
    }

    var resume = form.Files.FirstOrDefault(file => file.Name == "resume");
    if (resume is null)
    {
        return Results.BadRequest(new { error = "Upload a resume file." });
    }

    if (jobs.Count == 0)
    {
        return Results.BadRequest(new { error = "Upload at least one job description." });
    }

    var candidate = analyzer.ExtractCandidate(resume.FileName, await ApiHelpers.ReadUploadText(resume));
    var matches = analyzer.Match(candidate, jobs);
    return Results.Ok(new MatchResponse(candidate, matches));
});

app.MapPost("/api/interview/analyze", async (
    HttpRequest request,
    RecruitmentAnalyzer analyzer,
    VectorStore vectorStore,
    IHttpClientFactory httpClientFactory) =>
{
    var form = await request.ReadFormAsync();
    var candidateName = form["candidateName"].ToString();
    var jobContext = form["jobContext"].ToString();
    var notes = form["notes"].ToString();
    var file = form.Files.FirstOrDefault(file => file.Name == "interview");

    if (string.IsNullOrWhiteSpace(candidateName))
    {
        return Results.BadRequest(new { error = "Candidate name is required." });
    }

    var interviewText = notes;
    if (file is not null)
    {
        interviewText = await analyzer.PrepareInterviewText(file, notes, httpClientFactory);
    }

    if (string.IsNullOrWhiteSpace(interviewText))
    {
        return Results.BadRequest(new { error = "Upload a text interview, add notes, or configure GROQ_API_KEY for media processing." });
    }

    var interviewId = vectorStore.UpsertInterview(candidateName, interviewText);
    var evidence = vectorStore.Search(interviewId, new[]
    {
        "clear structured communication",
        "active listening direct answer to question",
        "engagement rapport enthusiasm",
        jobContext
    }, 6);

    var result = await analyzer.AnalyzeInterview(candidateName, jobContext, interviewText, evidence, httpClientFactory);
    return Results.Ok(result);
});

app.MapFallback(() =>
{
    var clientDist = Path.GetFullPath(Path.Combine(builder.Environment.ContentRootPath, "..", "client", "dist"));
    var indexHtml = Path.Combine(clientDist, "index.html");
    return File.Exists(indexHtml) ? Results.File(indexHtml, "text/html") : Results.NotFound();
});

app.Run();

public static class ApiHelpers
{
    public static void LoadDotEnv()
    {
        var candidates = new[]
        {
            Path.Combine(Directory.GetCurrentDirectory(), ".env"),
            Path.Combine(Directory.GetCurrentDirectory(), "..", "..", ".env"),
            Path.Combine(AppContext.BaseDirectory, ".env")
        };

        foreach (var path in candidates.Select(Path.GetFullPath).Where(File.Exists))
        {
            foreach (var line in File.ReadAllLines(path))
            {
                var trimmed = line.Trim();
                if (trimmed.Length == 0 || trimmed.StartsWith('#')) continue;
                var separator = trimmed.IndexOf('=');
                if (separator <= 0) continue;
                var key = trimmed[..separator].Trim();
                var value = trimmed[(separator + 1)..].Trim().Trim('"');
                if (string.IsNullOrWhiteSpace(Environment.GetEnvironmentVariable(key)))
                {
                    Environment.SetEnvironmentVariable(key, value);
                }
            }
            return;
        }
    }

    public static async Task<string> ReadUploadText(IFormFile file)
    {
        await using var stream = file.OpenReadStream();
        using var reader = new StreamReader(stream, Encoding.UTF8, detectEncodingFromByteOrderMarks: true);
        return await reader.ReadToEndAsync();
    }
}

public sealed record CandidateProfile(
    string Name,
    IReadOnlyList<string> Skills,
    double YearsExperience,
    IReadOnlyList<string> Education,
    IReadOnlyList<string> Certifications,
    IReadOnlyList<string> Technologies,
    string RawText);

public sealed record JobProfile(
    string Title,
    IReadOnlyList<string> Skills,
    double YearsExperience,
    IReadOnlyList<string> Education,
    IReadOnlyList<string> Responsibilities,
    IReadOnlyList<string> Technologies,
    string RawText);

public sealed record MatchResponse(CandidateProfile Candidate, IReadOnlyList<JobMatch> Matches);

public sealed record JobMatch(
    JobProfile Job,
    double OverallScore,
    double SkillMatch,
    double ExperienceMatch,
    double EducationFit,
    double TechnologyFit,
    IReadOnlyList<string> MatchedSkills,
    IReadOnlyList<string> MissingSkills,
    string Justification);

public sealed record InterviewResult(
    string Summary,
    int CommunicationScore,
    int ListeningScore,
    int EngagementScore,
    IReadOnlyList<string> Evidence,
    IReadOnlyList<string> Recommendations);

public sealed class RecruitmentAnalyzer
{
    private static readonly string[] SkillTerms =
    {
        "python", "java", "javascript", "typescript", "sql", "nosql", "pandas", "numpy",
        "machine learning", "deep learning", "nlp", "llm", "large language models",
        "prompt engineering", "rag", "retrieval augmented generation", "vector database",
        "chromadb", "pinecone", "faiss", "langchain", "openai", "groq", "fastapi",
        "flask", "streamlit", "react", "c#", ".net", "asp.net", "docker", "kubernetes",
        "aws", "azure", "gcp", "git", "ci/cd", "rest api", "microservices",
        "data analysis", "communication", "leadership"
    };

    private static readonly string[] DegreeTerms =
    {
        "bachelor", "b.tech", "btech", "b.e", "master", "m.tech", "mtech", "m.s", "mba", "phd", "doctorate"
    };

    public IReadOnlyList<JobProfile> ParseJobs(string fileName, string text)
    {
        if (Path.GetExtension(fileName).Equals(".json", StringComparison.OrdinalIgnoreCase))
        {
            return ParseJobJson(text);
        }

        return new[] { JobFromText(Path.GetFileNameWithoutExtension(fileName).Replace("_", " "), text) };
    }

    public CandidateProfile ExtractCandidate(string fileName, string text)
    {
        var skills = ExtractTerms(text, SkillTerms);
        return new CandidateProfile(
            GuessName(text) ?? ToTitle(Path.GetFileNameWithoutExtension(fileName).Replace("_", " ")),
            skills,
            ExtractYears(text),
            ExtractTerms(text, DegreeTerms),
            ExtractCertifications(text),
            skills,
            text);
    }

    public IReadOnlyList<JobMatch> Match(CandidateProfile candidate, IReadOnlyList<JobProfile> jobs)
    {
        return jobs.Select(job => Score(candidate, job))
            .OrderByDescending(match => match.OverallScore)
            .ToList();
    }

    public async Task<string> PrepareInterviewText(IFormFile file, string notes, IHttpClientFactory httpClientFactory)
    {
        var extension = Path.GetExtension(file.FileName).ToLowerInvariant();
        if (new[] { ".txt", ".md", ".json", ".vtt", ".srt" }.Contains(extension))
        {
            return await ApiHelpers.ReadUploadText(file);
        }

        var key = Environment.GetEnvironmentVariable("GROQ_API_KEY");
        if (string.IsNullOrWhiteSpace(key))
        {
            return notes;
        }

        try
        {
            var client = httpClientFactory.CreateClient();
            client.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", key);
            await using var stream = file.OpenReadStream();
            using var form = new MultipartFormDataContent
            {
                { new StringContent("whisper-large-v3-turbo"), "model" },
                { new StreamContent(stream), "file", file.FileName }
            };
            var response = await client.PostAsync("https://api.groq.com/openai/v1/audio/transcriptions", form);
            return response.IsSuccessStatusCode ? await response.Content.ReadAsStringAsync() : notes;
        }
        catch
        {
            return notes;
        }
    }

    public async Task<InterviewResult> AnalyzeInterview(
        string candidateName,
        string jobContext,
        string interviewText,
        IReadOnlyList<string> evidence,
        IHttpClientFactory httpClientFactory)
    {
        var key = Environment.GetEnvironmentVariable("GROQ_API_KEY");
        if (!string.IsNullOrWhiteSpace(key))
        {
            var llm = await TryGroqAnalysis(candidateName, jobContext, evidence, httpClientFactory, key);
            if (llm is not null)
            {
                return llm;
            }
        }

        return FallbackInterviewAnalysis(interviewText, evidence);
    }

    private static IReadOnlyList<JobProfile> ParseJobJson(string text)
    {
        using var document = JsonDocument.Parse(text);
        var root = document.RootElement;
        var items = root.ValueKind == JsonValueKind.Array
            ? root.EnumerateArray()
            : root.TryGetProperty("jobs", out var jobs) && jobs.ValueKind == JsonValueKind.Array
                ? jobs.EnumerateArray()
                : new[] { root }.AsEnumerable();

        return items.Select(JobFromJson).ToList();
    }

    private static JobProfile JobFromJson(JsonElement item)
    {
        var raw = JsonSerializer.Serialize(item, new JsonSerializerOptions { WriteIndented = true });
        var title = GetString(item, "title") ?? GetString(item, "role") ?? "Untitled Role";
        var skills = GetList(item, "skills");
        if (skills.Count == 0) skills = ExtractTerms(raw, SkillTerms);
        var education = GetList(item, "education");
        if (education.Count == 0) education = ExtractTerms(raw, DegreeTerms);
        var technologies = GetList(item, "technologies");
        if (technologies.Count == 0) technologies = skills;
        return new JobProfile(
            title,
            Normalize(skills),
            ExtractYears(raw),
            Normalize(education),
            GetList(item, "responsibilities"),
            Normalize(technologies),
            raw);
    }

    private static JobProfile JobFromText(string title, string text)
    {
        var skills = ExtractTerms(text, SkillTerms);
        return new JobProfile(
            ToTitle(title),
            skills,
            ExtractYears(text),
            ExtractTerms(text, DegreeTerms),
            ExtractBullets(text),
            skills,
            text);
    }

    private static JobMatch Score(CandidateProfile candidate, JobProfile job)
    {
        var candidateSkills = candidate.Skills.ToHashSet(StringComparer.OrdinalIgnoreCase);
        var jobSkills = job.Skills.ToHashSet(StringComparer.OrdinalIgnoreCase);
        var candidateEducation = candidate.Education.ToHashSet(StringComparer.OrdinalIgnoreCase);
        var jobEducation = job.Education.ToHashSet(StringComparer.OrdinalIgnoreCase);
        var candidateTech = candidate.Technologies.ToHashSet(StringComparer.OrdinalIgnoreCase);
        var jobTech = job.Technologies.ToHashSet(StringComparer.OrdinalIgnoreCase);

        var skill = Coverage(candidateSkills, jobSkills);
        var tech = Coverage(candidateTech, jobTech);
        var education = jobEducation.Count == 0 ? 100 : Coverage(candidateEducation, jobEducation);
        var experience = job.YearsExperience <= 0 ? 100 : Math.Min(candidate.YearsExperience / job.YearsExperience, 1) * 100;
        var overall = skill * 0.42 + experience * 0.24 + education * 0.16 + tech * 0.18;
        var matched = candidateSkills.Intersect(jobSkills, StringComparer.OrdinalIgnoreCase).Order().ToList();
        var missing = jobSkills.Except(candidateSkills, StringComparer.OrdinalIgnoreCase).Order().ToList();
        var justification = $"Strongest overlap: {(matched.Count == 0 ? "no direct skill overlap found" : string.Join(", ", matched.Take(8)))}. " +
            $"Gaps to validate: {(missing.Count == 0 ? "no major required skill gaps detected" : string.Join(", ", missing.Take(6)))}. " +
            $"Experience signal: {candidate.YearsExperience:g} years found against {job.YearsExperience:g} requested.";

        return new JobMatch(job, Round(overall), Round(skill), Round(experience), Round(education), Round(tech), matched, missing, justification);
    }

    private static async Task<InterviewResult?> TryGroqAnalysis(
        string candidateName,
        string jobContext,
        IReadOnlyList<string> evidence,
        IHttpClientFactory httpClientFactory,
        string key)
    {
        try
        {
            var prompt = $"""
            Evaluate this interview evidence for candidate {candidateName}.
            Job context:
            {jobContext}

            Retrieved interview evidence:
            {string.Join("\n", evidence.Select(item => "- " + item))}

            Provide concise grounded feedback and include communication, active listening, and engagement scores out of 100.
            """;

            var payload = new
            {
                model = "llama-3.3-70b-versatile",
                temperature = 0.2,
                messages = new object[]
                {
                    new { role = "system", content = "You are a fair interview evaluator. Ground every claim in the supplied evidence." },
                    new { role = "user", content = prompt }
                }
            };

            var client = httpClientFactory.CreateClient();
            client.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", key);
            var response = await client.PostAsJsonAsync("https://api.groq.com/openai/v1/chat/completions", payload);
            if (!response.IsSuccessStatusCode) return null;
            using var document = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
            var content = document.RootElement.GetProperty("choices")[0].GetProperty("message").GetProperty("content").GetString() ?? "";
            var scores = Regex.Matches(content, @"\b(\d{1,3})\b").Select(match => int.Parse(match.Value)).Where(value => value <= 100).Take(3).ToList();
            while (scores.Count < 3) scores.Add(75);
            return new InterviewResult(content, scores[0], scores[1], scores[2], evidence, Recommendations(scores));
        }
        catch
        {
            return null;
        }
    }

    private static InterviewResult FallbackInterviewAnalysis(string text, IReadOnlyList<string> evidence)
    {
        var words = Regex.Matches(text.ToLowerInvariant(), @"\b\w+\b").Select(match => match.Value).ToList();
        var sentences = Regex.Split(text, @"[.!?]+").Where(item => !string.IsNullOrWhiteSpace(item)).ToList();
        var fillerCount = words.Count(word => new[] { "um", "uh", "like", "basically", "actually" }.Contains(word));
        var directMarkers = CountContains(text, "yes", "to answer", "for example", "because", "i would");
        var engagementMarkers = CountContains(text, "thank", "excited", "interested", "collaborate", "team");
        var averageSentence = words.Count / Math.Max(sentences.Count, 1.0);
        var communication = Clamp(82 - fillerCount * 4 - Math.Max(averageSentence - 28, 0) * 1.5);
        var listening = Clamp(62 + directMarkers * 7);
        var engagement = Clamp(60 + engagementMarkers * 8 + Math.Min(sentences.Count, 12));
        return new InterviewResult(
            "The interview shows measurable signals for clarity, responsiveness, and engagement. Scores are generated from retrieved evidence and local language indicators because no live LLM response was available.",
            communication,
            listening,
            engagement,
            evidence,
            Recommendations(new[] { communication, listening, engagement }));
    }

    private static List<string> ExtractTerms(string text, IEnumerable<string> terms)
    {
        var lower = text.ToLowerInvariant();
        return terms.Where(term => Regex.IsMatch(lower, $@"(?<![a-z0-9+#.]){Regex.Escape(term.ToLowerInvariant())}(?![a-z0-9+#.])"))
            .Distinct(StringComparer.OrdinalIgnoreCase)
            .Order()
            .ToList();
    }

    private static double ExtractYears(string text)
    {
        var values = Regex.Matches(text.ToLowerInvariant(), @"(\d+(?:\.\d+)?)\+?\s*(?:years|yrs)")
            .Select(match => double.Parse(match.Groups[1].Value))
            .ToList();
        return values.Count == 0 ? 0 : values.Max();
    }

    private static List<string> ExtractCertifications(string text)
    {
        return Regex.Matches(text.ToLowerInvariant(), @"(?:aws certified|azure certified|google cloud certified|certified|certification in)[^\n,.]*")
            .Select(match => ToTitle(match.Value.Trim()))
            .Distinct()
            .Take(10)
            .ToList();
    }

    private static List<string> ExtractBullets(string text)
    {
        return text.Split('\n')
            .Select(line => Regex.Replace(line.Trim(), @"^[\s\-*•\d.)]+", ""))
            .Where(line => line.Length is >= 20 and <= 220)
            .Take(12)
            .ToList();
    }

    private static string? GuessName(string text)
    {
        return text.Split('\n').Take(8)
            .Select(line => line.Trim())
            .FirstOrDefault(line => line.Split(' ', StringSplitOptions.RemoveEmptyEntries).Length is >= 2 and <= 4
                && !line.Any(char.IsDigit)
                && !line.Contains("resume", StringComparison.OrdinalIgnoreCase)
                && !line.Contains("curriculum", StringComparison.OrdinalIgnoreCase));
    }

    private static double Coverage(HashSet<string> candidate, HashSet<string> required)
    {
        return required.Count == 0 ? 100 : candidate.Intersect(required, StringComparer.OrdinalIgnoreCase).Count() * 100.0 / required.Count;
    }

    private static List<string> GetList(JsonElement item, string property)
    {
        if (!item.TryGetProperty(property, out var value)) return new List<string>();
        if (value.ValueKind == JsonValueKind.Array)
        {
            return value.EnumerateArray().Select(element => element.ToString()).Where(text => !string.IsNullOrWhiteSpace(text)).ToList();
        }
        return value.ToString().Split(',', ';', '\n').Select(part => part.Trim()).Where(part => part.Length > 0).ToList();
    }

    private static string? GetString(JsonElement item, string property)
    {
        return item.TryGetProperty(property, out var value) ? value.ToString() : null;
    }

    private static List<string> Normalize(IEnumerable<string> values)
    {
        return values.Select(value => value.Trim().ToLowerInvariant()).Where(value => value.Length > 0).Distinct().Order().ToList();
    }

    private static IReadOnlyList<string> Recommendations(IReadOnlyList<int> scores)
    {
        var labels = new[] { "communication clarity", "direct responsiveness", "interviewer engagement" };
        var recs = labels.Zip(scores).Where(item => item.Second < 75)
            .Select(item => $"Strengthen {item.First} with tighter examples and more explicit structure.")
            .ToList();
        return recs.Count == 0 ? new[] { "Maintain the current interview style and add more quantified examples where possible." } : recs;
    }

    private static int CountContains(string text, params string[] terms)
    {
        return terms.Count(term => text.Contains(term, StringComparison.OrdinalIgnoreCase));
    }

    private static int Clamp(double value) => (int)Math.Max(0, Math.Min(100, Math.Round(value)));
    private static double Round(double value) => Math.Round(value, 1);
    private static string ToTitle(string value) => Thread.CurrentThread.CurrentCulture.TextInfo.ToTitleCase(value.ToLowerInvariant());
}

public sealed class VectorStore
{
    private readonly string _path = Path.Combine(AppContext.BaseDirectory, "data", "vector-index.json");
    private readonly object _sync = new();

    public string UpsertInterview(string candidateName, string interviewText)
    {
        var interviewId = StableId(candidateName + interviewText[..Math.Min(500, interviewText.Length)]);
        var chunks = Chunk(interviewText);
        lock (_sync)
        {
            var records = Load().Where(record => record.InterviewId != interviewId).ToList();
            records.AddRange(chunks.Select((chunk, index) => new VectorRecord(
                $"{interviewId}-{index}",
                candidateName,
                interviewId,
                index,
                chunk,
                Embed(chunk))));
            Save(records);
        }
        return interviewId;
    }

    public IReadOnlyList<string> Search(string interviewId, IEnumerable<string> queries, int take)
    {
        var activeQueries = queries.Where(query => !string.IsNullOrWhiteSpace(query)).Select(Embed).ToList();
        if (activeQueries.Count == 0) return Array.Empty<string>();
        lock (_sync)
        {
            return Load()
                .Where(record => record.InterviewId == interviewId)
                .Select(record => new
                {
                    record.Document,
                    Score = activeQueries.Max(query => Cosine(query, record.Embedding))
                })
                .OrderByDescending(item => item.Score)
                .Take(take)
                .Select(item => item.Document)
                .ToList();
        }
    }

    private List<VectorRecord> Load()
    {
        if (!File.Exists(_path)) return new List<VectorRecord>();
        try
        {
            return JsonSerializer.Deserialize<List<VectorRecord>>(File.ReadAllText(_path)) ?? new List<VectorRecord>();
        }
        catch
        {
            return new List<VectorRecord>();
        }
    }

    private void Save(List<VectorRecord> records)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(_path)!);
        File.WriteAllText(_path, JsonSerializer.Serialize(records, new JsonSerializerOptions { WriteIndented = true }));
    }

    private static IReadOnlyList<string> Chunk(string text, int size = 900, int overlap = 120)
    {
        var cleaned = Regex.Replace(text, @"\s+", " ").Trim();
        var chunks = new List<string>();
        for (var start = 0; start < cleaned.Length; start += size - overlap)
        {
            chunks.Add(cleaned.Substring(start, Math.Min(size, cleaned.Length - start)));
        }
        return chunks;
    }

    private static float[] Embed(string text)
    {
        const int dimensions = 384;
        var vector = new float[dimensions];
        foreach (Match match in Regex.Matches(text.ToLowerInvariant(), @"[a-z0-9+#.]+"))
        {
            var token = match.Value;
            AddToken(vector, token);
        }
        var norm = Math.Sqrt(vector.Sum(value => value * value));
        if (norm == 0) return vector;
        for (var i = 0; i < vector.Length; i++) vector[i] = (float)(vector[i] / norm);
        return vector;
    }

    private static void AddToken(float[] vector, string token)
    {
        var hash = BitConverter.ToUInt32(SHA256.HashData(Encoding.UTF8.GetBytes(token)), 0);
        vector[hash % vector.Length] += 1;
    }

    private static double Cosine(float[] left, float[] right)
    {
        var length = Math.Min(left.Length, right.Length);
        var sum = 0.0;
        for (var i = 0; i < length; i++) sum += left[i] * right[i];
        return sum;
    }

    private static string StableId(string value)
    {
        return Convert.ToHexString(SHA1.HashData(Encoding.UTF8.GetBytes(value))).ToLowerInvariant()[..16];
    }

    private sealed record VectorRecord(string Id, string Candidate, string InterviewId, int Chunk, string Document, float[] Embedding);
}
