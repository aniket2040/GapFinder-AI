<div align="center">

<a href="gapfinder-ai-architecture.html">
  <img src="assets/hero-banner.svg" alt="GapFinder AI Diagnostic Study Companion" width="100%" />
</a>

<br /><br />

# GapFinder AI — Diagnostic Study Companion

**Find what the student doesn't know: upload, diagnose, revise, re-test, and improve**

## Demo credentials

- Student: `demo@gapfinder.ai` / `demo123`
- Teacher: `teacher@gapfinder.ai` / `demo123`

## Mandatory 3-node RAG boundary

GapFinder uses a strict LangGraph boundary:

1. **Retrieval (`retrieve_chunks`)** performs a user-scoped, notes-only vector search and abstains when similarity is below `0.45`. It invokes no LLM.
2. **Generation (`generate_output`)** receives only retrieved chunk payloads and produces Pydantic-validated JSON. It has no database access.
3. **Verification (`verify_citations`)** checks every `chunk_id` deterministically, retries once on invalid citations, and hydrates source-file, page, and section metadata.

[![Latest Release](https://img.shields.io/github/v/release/aniket2040/GapFinder-AI?style=for-the-badge&logo=github&color=38BDF8)](https://github.com/aniket2040/GapFinder-AI/releases/latest)
[![Interactive Architecture](https://img.shields.io/badge/Architecture-Interactive_Viewer-7928CA?style=for-the-badge&logo=googlechrome&logoColor=white)](gapfinder-ai-architecture.html)
[![GitHub Stars](https://img.shields.io/github/stars/aniket2040/GapFinder-AI?style=for-the-badge&logo=github&color=FFD700)](https://github.com/aniket2040/GapFinder-AI/stargazers)
[![GitHub Forks](https://img.shields.io/github/forks/aniket2040/GapFinder-AI?style=for-the-badge&logo=github&color=60A5FA)](https://github.com/aniket2040/GapFinder-AI/network/members)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg?style=for-the-badge)](LICENSE)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg?style=for-the-badge)](CONTRIBUTING.md)

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React 19](https://img.shields.io/badge/React-19.2-61DAFB?style=flat-square&logo=react&logoColor=black)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.0%2B-3178C6?style=flat-square&logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![Google Gemini](https://img.shields.io/badge/AI-Google_Gemini-4285F4?style=flat-square&logo=google&logoColor=white)](https://aistudio.google.com/)
[![PostgreSQL](https://img.shields.io/badge/Database-PostgreSQL_16_%2B_pgvector-4169E1?style=flat-square&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Docker](https://img.shields.io/badge/Docker-Enabled-2496ED?style=flat-square&logo=docker&logoColor=white)](docker-compose.yml)
[![PWA](https://img.shields.io/badge/PWA-Ready-purple?style=flat-square&logo=pwa&logoColor=white)](https://web.dev/progressive-web-apps/)

<p align="center">
  <a href="#-key-features">Key Features</a> •
  <a href="#-architecture">Architecture</a> •
  <a href="#-1-click-docker-run">1-Click Docker</a> •
  <a href="#-local-development">Local Setup</a> •
  <a href="#-cloud-deployment">Cloud Deploy</a> •
  <a href="#-api-reference">API Reference</a> •
  <a href="#-roadmap">Roadmap</a> •
  <a href="#-contributing">Contributing</a>
</p>

</div>

---

## 💡 What is GapFinder AI?

Students often spend equal time on every chapter without knowing what they have not understood. GapFinder AI uses the student's syllabus, notes, and past papers to identify weak topics and prioritize revision.

The core loop is **upload → map topics → take a cited diagnostic quiz → review a topic-level gap report → follow an adaptive plan → re-test**. The diagnosis and revision plan are the primary outputs; the grounded topic explainer is a supporting tool.

---

## 🚀 Key Features

| Feature | Description | Tech Highlight |
|---|---|---|
| 📚 **Typed Material Upload** | Upload a syllabus, notes, and past papers as PDF or TXT; retain page and section citations. | FastAPI, PyMuPDF |
| 🗺️ **Topic Map & Exam Weight** | Build a hierarchical syllabus map, tag note chunks, and map past-paper questions to topics. | Gemini structured output, PostgreSQL, pgvector |
| 📝 **Diagnostic Quiz** | Generate topic-level questions grounded in retrieved notes, verify their citations, and explain answers. | LangGraph, Gemini, Pydantic |
| 🔎 **Gap Report** | Classify topics as weak, medium, or strong and explain missed areas using source sections. | Deterministic scoring |
| 📅 **Adaptive Revision Plan** | Allocate study time by topic priority, include source pages, and update the plan after re-testing. | PostgreSQL, deterministic scheduler |
| 💬 **Explain This Topic** | Answer from retrieved notes only, show clickable citations, and abstain when evidence is insufficient. | Notes-only RAG |
| 📊 **Progress Dashboard** | Track overall scores and per-topic mastery across attempts. | Recharts |
| 📱 **Progressive Web App** | Install on supported devices with offline asset caching. | Vite PWA |

---

## 🏗️ Architecture

```mermaid
flowchart TD
    subgraph Client["💻 Frontend (React 19 + TypeScript + Vite)"]
        UI["Tailwind CSS & Lucide Icons"]
        PWA["PWA Service Worker & Cache"]
        ClientAuth["JWT & Google OAuth Guard"]
    end

    subgraph BackendCore["⚡ Backend Core (FastAPI Python)"]
        API["REST API Router (/api/v1)"]
        RAG["LangGraph: retrieve → generate → verify"]
        Diagnosis["Gap Scoring & Adaptive Plan"]
        DBLayer["Async SQLAlchemy"]
    end

    subgraph AI["🧠 Google AI Services"]
        LLM["Google Gemini"]
        Embeddings["768-dimensional embeddings"]
    end

    subgraph Data["💾 Persistence Layer"]
        PostgreSQL[("PostgreSQL 16 + pgvector")]
    end

    UI -->|HTTP / JSON| API
    API --> ClientAuth
    API --> RAG
    API --> Diagnosis
    RAG -->|Vector Embeddings| Embeddings
    RAG -->|Scoped cosine search| PostgreSQL
    RAG -->|Context-Augmented Prompt| LLM
    API --> DBLayer
    DBLayer --> PostgreSQL
```

> 📐 **Interactive Architecture View:** Explore the full-screen system diagram with node inspections, search, and themes in [`gapfinder-ai-architecture.html`](gapfinder-ai-architecture.html).

---

## 🐳 1-Click Docker Run

The easiest way to get the entire full-stack application running with one command:

### 1. Clone & Set Environment
```bash
git clone https://github.com/aniket2040/GapFinder-AI.git
cd GapFinder-AI
cp .env.example .env
```
Add your Google Gemini API key to `GEMINI_API_KEY` in `.env`. Replace `SECRET_KEY` with a long random value before deployment. PostgreSQL/pgvector is exposed on host port `5433`.

### 2. Start Containers
```bash
docker-compose up --build -d
```

### 3. Open Application
- 🖥️ **Frontend Web App:** [http://localhost:5173](http://localhost:5173)
- ⚙️ **FastAPI Backend:** [http://localhost:8000](http://localhost:8000)
- 📖 **Interactive Swagger API Docs:** [http://localhost:8000/docs](http://localhost:8000/docs)

To stop the containers:
```bash
docker-compose down
```

---

## 💻 Local Development

### 1. Prerequisites
- **Python 3.10+**
- **Node.js 18+ (Node 20 recommended)**
- **Docker Desktop** for PostgreSQL 16 with pgvector
- **Google Gemini API Key** for live embeddings and model generation ([Create one here](https://aistudio.google.com/apikey))

---

### 2. Backend Setup

```bash
# From the repository root, copy .env.example to .env and set GEMINI_API_KEY.
# Then create and activate the backend virtual environment.
python -m venv .venv

# Windows:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
source .venv/bin/activate

# Install dependencies
pip install -r backend/requirements.txt

# Start PostgreSQL
docker compose up -d postgres

# Start server with live reload
cd backend
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

---

### 3. Frontend Setup

```bash
cd frontend

# Install dependencies
npm install

# Start Vite dev server
npm run dev
```

Visit [http://localhost:5173](http://localhost:5173) in your browser.

---

## ☁️ Free Cloud Deployment

### Frontend ➔ Vercel
1. Fork this repository.
2. Go to [Vercel](https://vercel.com/) and click **Add New Project**.
3. Select your fork and set **Root Directory** to `frontend`.
4. Set Environment Variables:
   - `VITE_API_URL`: Your deployed backend URL + `/api/v1`
   - `VITE_GOOGLE_CLIENT_ID`: *(Optional)* Your Google OAuth Client ID
5. Click **Deploy**. SPA routing is pre-configured in `frontend/vercel.json`.

---

### Backend ➔ Render
1. Go to [Render](https://render.com/) and create a **New Web Service**.
2. Connect this repository (Render Blueprint `render.yaml` is pre-configured).
3. Set Environment Variables:
   - `GEMINI_API_KEY`: Your Google Gemini API Key
   - `DATABASE_URL`: PostgreSQL connection URL with pgvector enabled
   - `SECRET_KEY`: A 32-character random string for JWT security
4. Deploy service!

---

## 📡 API Reference

Explore the full interactive documentation at `/docs` (Swagger UI) or `/redoc` (ReDoc).

| Category | Method | Endpoint | Description | Auth Required |
|---|---|---|---|---|
| **Auth** | `POST` | `/api/v1/auth/register` | Register a new student account | No |
| **Auth** | `POST` | `/api/v1/auth/login` | Login with email/password and obtain JWT | No |
| **Auth** | `POST` | `/api/v1/auth/google` | Google One-Tap OAuth Login | No |
| **Documents** | `POST` | `/api/v1/documents/upload` | Upload a typed PDF or TXT study material | Yes |
| **Documents** | `GET` | `/api/v1/documents/` | List all uploaded documents for current user | Yes |
| **Syllabus** | `POST` | `/api/v1/syllabus/parse` | Parse syllabus and tag note chunks | Yes |
| **Past Papers** | `POST` | `/api/v1/pyq/map` | Extract and map exam questions to topics | Yes |
| **Topics** | `GET` | `/api/v1/topics/map` | Read the hierarchical topic map and exam weights | Yes |
| **Quiz** | `POST` | `/api/v1/gapfinder/quiz/generate` | Generate a diagnostic quiz or weak-topic re-test | Yes |
| **Quiz** | `POST` | `/api/v1/gapfinder/quiz/submit` | Save answers, question review, and topic mastery | Yes |
| **Diagnosis** | `GET` | `/api/v1/gap-report` | Read the weak/medium/strong gap report | Yes |
| **Revision** | `GET` / `POST` | `/api/v1/revision-plan` | Read or generate a time-budgeted plan | Yes |
| **Explain** | `POST` | `/api/v1/gapfinder/explain` | Explain a topic from notes with verified citations | Yes |
| **Analytics** | `GET` | `/api/v1/analytics/progress` | Read attempt scores and topic mastery deltas | Yes |

---

## 🗺️ Roadmap

- [x] **GapFinder AI core loop**
  - [x] PostgreSQL 16 + pgvector persistence and typed PDF/TXT uploads
  - [x] Hierarchical syllabus topic map and retrieval-based past-paper mapping
  - [x] Cited diagnostic quizzes, deterministic gap report, and question review
  - [x] Time-budgeted revision plans with adaptive re-tests and source pages
  - [x] Grounded topic explanation with citation verification and abstention
  - [x] Progress analytics and seeded student/teacher demo accounts
  - [x] Full Docker & Docker Compose containerization
- [ ] **v1.1 (Upcoming)**
  - [ ] 🎙️ Voice Q&A Mode (Speech-to-Text & Text-to-Speech)
  - [ ] 📄 Direct export of study notes & quizzes to Notion / Markdown
  - [ ] 🌐 Multi-language translation for study materials
- [ ] **v2.0 (Planned)**
  - [ ] 👥 Teacher class-level topic-gap analytics and roster views
  - [ ] 📊 Spaced Repetition Algorithm (SM-2 / Anki-style scheduling)
  - [ ] 📱 Native React Native iOS & Android application

---

## 📈 Star History

[![Star History Chart](https://api.star-history.com/svg?repos=aniket2040/GapFinder-AI&type=Date)](https://star-history.com/#aniket2040/GapFinder-AI&Date)

---

## 🤝 Contributing

Contributions make the open-source community an amazing place to learn, inspire, and create. Any contributions you make are **greatly appreciated**!

1. Check our [Contributing Guide](CONTRIBUTING.md) for standards and setup instructions.
2. Read our [Code of Conduct](CODE_OF_CONDUCT.md).
3. Check open issues for [Good First Issues](https://github.com/aniket2040/GapFinder-AI/issues).

---

## 👨‍💻 Author

**Aniket Kumar**
- GitHub: [@aniket2040](https://github.com/aniket2040)

---

## 📖 Citation

If you use this project in your academic research, coursework, or software projects, please cite it using [`CITATION.cff`](CITATION.cff):

```bibtex
@software{Kumar_Mudhiraj_GapFinder_AI_2026,
  author = {Kumar, Aniket and Mudhiraj, Nagaraju},
  title = {{GapFinder AI: A Diagnostic Study Companion Powered by PostgreSQL pgvector and Grounded Gemini RAG}},
  month = {11},
  year = {2026},
  url = {https://github.com/aniket2040/GapFinder-AI}
}
```

---

## 📄 License

Distributed under the **MIT License**. See [`LICENSE`](LICENSE) for details.
