# Jeseci Smart Learning Academy

<div align="center">

[![JAC Language](https://img.shields.io/badge/JAC-0.9.3+-6f42c1.svg)](https://github.com/Jaseci-Labs/jaseci)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688.svg)](https://fastapi.tiangolo.com)
[![React](https://img.shields.io/badge/React-18.3-61dafb.svg)](https://reactjs.org)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.6-3178c6.svg)](https://typescriptlang.org)
[![Vite](https://img.shields.io/badge/Vite-6.0-646cff.svg)](https://vite.dev)
[![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-3.4-38bdf8.svg)](https://tailwindcss.com)

[![Python](https://img.shields.io/badge/Python-3.12-3776ab.svg)](https://python.org)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169e1.svg)](https://www.postgresql.org)
[![Neo4j](https://img.shields.io/badge/Neo4j-5.x-018bff.svg)](https://neo4j.com)
[![Redis](https://img.shields.io/badge/Redis-7-d82c20.svg)](https://redis.io)

[![Render](https://img.shields.io/badge/Deploy-Render-46e3a3.svg)](https://render.com)
[![GitHub Actions](https://img.shields.io/badge/CI-GitHub_Actions-2088ff.svg)](https://github.com/features/actions)
[![Vercel](https://img.shields.io/badge/Preview-Vercel-000000.svg)](https://vercel.com)
[![License](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

</div>

**Author:** Cavin Otieno  
**Updated:** December 29, 2026  
**Version:** 3.0.0  
**Architecture:** React SPA + FastAPI edge + Jaclang walker engine + PostgreSQL + Neo4j  
**Deployment:** Render, deployed by GitHub Actions on passing checks

An intelligent learning platform featuring a robust React frontend with defensive programming patterns, a powerful JAC backend with AI-powered content generation, personalized learning paths, comprehensive progress tracking, real-time analytics dashboard, relationship management UI, AI-powered quiz generation, and a comprehensive Code Execution Engine supporting multi-language code execution, version control, testing, and debugging.

---

## Live Deployment

The platform is deployed on [Render](https://render.com) and every deployment is
driven by GitHub Actions. The infrastructure is declared in
[`render.yaml`](render.yaml), so the complete production topology is reviewed
in a pull request before it is applied.

| Environment | Service | Address | Branch | Deployment trigger |
|---|---|---|---|---|
| Production | Static site (React SPA) | https://jeseci-academy-web.onrender.com | `main` | GitHub Actions checks pass |
| Production | API (FastAPI edge + Jaclang engine) | https://jeseci-academy-api.onrender.com | `main` | GitHub Actions checks pass |
| Production | PostgreSQL | Render managed instance | `main` | Attached to the API service |
| Local | Static site | http://localhost:4173 | working tree | `pnpm exec vite preview` |
| Local | API | http://localhost:8000 | working tree | `bash backend/scripts/start_api.sh` |

The browser only ever talks to one origin. The API service runs the FastAPI
edge and the Jaclang walker engine together, and the edge forwards the
`/walker/*` contract to the engine on the loopback interface. That keeps the
CORS policy simple and gives the platform a single health endpoint.

### Verifying a Deployment

```bash
# The health endpoint reports the real state of every dependency.
curl https://jeseci-academy-api.onrender.com/health

# The walker contract is reachable through the same public origin.
curl -X POST https://jeseci-academy-api.onrender.com/walker/health_check \
  -H 'Content-Type: application/json' -d '{}'
```

---

## Screenshots

Every image below was captured from a running instance of the platform by an
automated browser session. The application was served from a production build,
the backend answered from a live PostgreSQL database, and the session recorded
**no console errors and no failed network requests**.

The sequence follows a real account through the whole product: the landing
page, the registration form, the verification notice, the verification result,
the sign-in form, and then the authenticated views.

| Landing page | Registration form |
|---|---|
| ![Landing page](docs/screenshots/01-landing.png) | ![Registration form](docs/screenshots/02-register-form.png) |

| Verification notice | Email verified |
|---|---|
| ![Verification sent](docs/screenshots/03-verification-sent.png) | ![Email verified](docs/screenshots/04-email-verified.png) |

| Sign in | Student dashboard |
|---|---|
| ![Login form](docs/screenshots/05-login-form.png) | ![Student dashboard](docs/screenshots/06-student-dashboard.png) |

| Courses | Learning paths |
|---|---|
| ![Courses](docs/screenshots/07-courses.png) | ![Learning paths](docs/screenshots/08-learning-paths.png) |

| Progress | Achievements |
|---|---|
| ![Progress](docs/screenshots/09-progress.png) | ![Achievements](docs/screenshots/10-achievements.png) |

| Concept topics | AI code assistant |
|---|---|
| ![Concept topics](docs/screenshots/11-concepts-topics.png) | ![AI code assistant](docs/screenshots/12-ai-code-assistant.png) |

---

## Architecture

### System architecture

```mermaid
graph TB
    subgraph Client["Client Layer"]
        BROWSER["Web Browser"]
        SPA["React 18 + Vite Single Page Application<br/>TypeScript, Tailwind CSS, Radix UI"]
        MONACO["Monaco Code Editor"]
        CHARTS["Recharts Analytics Views"]
    end

    subgraph Edge["Public API Edge - FastAPI"]
        ROUTER["Route Dispatcher"]
        CORS["CORS Middleware<br/>allow_origins from CORS_ORIGINS"]
        HEALTH["Health Endpoint /health"]
        REST["REST Surface<br/>/auth, /admin, /graph, /courses"]
        PROXY["Walker Proxy<br/>/walker/{path}"]
    end

    subgraph Engine["Jaclang Walker Engine"]
        WALKERS["280 Walkers<br/>user_create, user_login, courses, quizzes"]
        LIB["Jaclang Runtime<br/>Object Spatial Programming"]
        JACFORMAT["Jaclang Format Walker"]
    end

    subgraph Data["Data Layer"]
        PG[("PostgreSQL<br/>Schema jeseci_academy")]
        NEO[("Neo4j Graph<br/>Concept Relationships")]
        REDIS[("Redis<br/>Sync Engine Queue")]
    end

    subgraph Services["External Services"]
        RESEND["Resend HTTPS API<br/>Transactional Email"]
        OPENAI["OpenAI API<br/>Content Generation"]
    end

    BROWSER --> SPA
    SPA --> CHARTS
    SPA --> MONACO
    SPA --> ROUTER
    ROUTER --> CORS
    CORS --> HEALTH
    CORS --> REST
    CORS --> PROXY
    PROXY --> WALKERS
    JACFORMAT --> REST
    WALKERS --> LIB
    REST --> PG
    WALKERS --> PG
    WALKERS --> NEO
    LIB --> REDIS
    WALKERS --> RESEND
    WALKERS --> OPENAI
    REST --> OPENAI
```

### Deployment topology

```mermaid
graph TB
    subgraph Internet["Public Internet"]
        USER["Browser"]
    end

    subgraph Render["Render Platform"]
        subgraph CDN["Global CDN"]
            WEB["jeseci-academy-web<br/>Static Site<br/>runtime: static"]
        end

        subgraph SVC["Web Service - jeseci-academy-api"]
            EDGE["FastAPI Edge<br/>0.0.0.0:$PORT"]
            ENGINE["Jaclang Walker Engine<br/>127.0.0.1:8001"]
            SUP["start_api.sh Supervisor<br/>Starts both processes"]
        end

        DB[("jeseci-academy-db<br/>Render Postgres")]
    end

    subgraph External["External Services"]
        AURA[("Neo4j AuraDB Free")]
        RESEND["Resend API"]
        OPENAI["OpenAI API"]
    end

    USER -->|"HTTPS"| CDN
    CDN --> WEB
    WEB -->|"VITE_API_BASE_URL baked at build time"| SVC
    USER -->|"HTTPS /walker, /health, /api"| EDGE
    EDGE -->|"HTTP loopback proxy"| ENGINE
    EDGE --> DB
    ENGINE --> DB
    ENGINE --> AURA
    ENGINE --> RESEND
    ENGINE --> OPENAI
    SUP -.-> EDGE
    SUP -.-> ENGINE
```

### Continuous delivery

```mermaid
graph LR
    subgraph Source["Source Control"]
        DEV["Developer"]
        REPO["GitHub Repository<br/>OumaCavin/Jeseci-Smart-Learning-Academy"]
        MAIN["main branch"]
    end

    subgraph Actions["GitHub Actions - CI"]
        TRIGGER["Push or Pull Request"]
        BACKEND["Backend Quality Gate<br/>compileall, schema, health tests"]
        FRONTEND["Frontend Quality Gate<br/>type check, vite build"]
        BLUEPRINT["Deployment Configuration<br/>render.yaml validation"]
    end

    subgraph Render["Render Platform"]
        STATIC["Static Site Service<br/>autoDeployTrigger: checksPass"]
        API["Web Service<br/>autoDeployTrigger: checksPass"]
        DB[("Render Postgres")]
    end

    DEV -->|"commit and push"| REPO
    REPO --> MAIN
    MAIN --> TRIGGER
    TRIGGER --> BACKEND
    TRIGGER --> FRONTEND
    BACKEND --> BLUEPRINT
    FRONTEND --> BLUEPRINT
    BLUEPRINT -->|"all checks pass"| STATIC
    BLUEPRINT -->|"all checks pass"| API
    API --> DB
```

### Diagram source files

Every diagram above also exists as a raw Mermaid file under
[`docs/mermaid/`](docs/mermaid). Those files contain pure Mermaid syntax with
no Markdown wrappers, no code fences, and no heading, which is what GitHub
requires in order to render a `.mmd` file directly.

| Diagram | File |
|---|---|
| System architecture | [system_architecture.mmd](docs/mermaid/system_architecture.mmd) |
| Deployment topology | [deployment_topology.mmd](docs/mermaid/deployment_topology.mmd) |
| Continuous delivery | [cicd_pipeline.mmd](docs/mermaid/cicd_pipeline.mmd) |
| API request lifecycle | [api_request_lifecycle.mmd](docs/mermaid/api_request_lifecycle.mmd) |
| Startup sequence | [startup_sequence.mmd](docs/mermaid/startup_sequence.mmd) |
| Email delivery flow | [email_delivery_flow.mmd](docs/mermaid/email_delivery_flow.mmd) |
| Database dual write | [database_dual_write.mmd](docs/mermaid/database_dual_write.mmd) |
| Security layers | [security_layers.mmd](docs/mermaid/security_layers.mmd) |
| Learning agents | [learning_agent_architecture.mmd](docs/mermaid/learning_agent_architecture.mmd) |
| Sync engine flow | [sync_engine_flow.mmd](docs/mermaid/sync_engine_flow.mmd) |
| Frontend component tree | [frontend_component_tree.mmd](docs/mermaid/frontend_component_tree.mmd) |
| Deployment architecture | [deployment_architecture.mmd](docs/mermaid/deployment_architecture.mmd) |
| Component diagram | [component_diagram.mmd](docs/mermaid/component_diagram.mmd) |
| Class diagram | [class_diagram.mmd](docs/mermaid/class_diagram.mmd) |
| Database schema | [db_schema.mmd](docs/mermaid/db_schema.mmd) |
| Sequence diagram | [sequence_diagram.mmd](docs/mermaid/sequence_diagram.mmd) |
| Authentication flow | [auth_flow.mmd](docs/mermaid/auth_flow.mmd) |
| Activity diagram | [activity_diagram.mmd](docs/mermaid/activity_diagram.mmd) |
| Multi agent system | [multi_agent_system.mmd](docs/mermaid/multi_agent_system.mmd) |
| Frontend defensive patterns | [frontend_defensive_patterns.mmd](docs/mermaid/frontend_defensive_patterns.mmd) |
| Project structure | [project_structure.mmd](docs/mermaid/project_structure.mmd) |

---

## Deployment and CI/CD

### Pipeline

The GitHub Actions workflow in [`.github/workflows/ci.yml`](.github/workflows/ci.yml)
runs three jobs on every push and pull request:

| Job | What it checks |
|---|---|
| Backend quality gate | Compiles every source file, provisions the schema, runs the deployment health tests, and proves the API still starts when the database is unreachable |
| Frontend quality gate | Installs the locked dependencies, runs the TypeScript type check, and produces the production bundle |
| Deployment configuration | Validates `render.yaml` and asserts that the blueprint keeps the CI gate and the SPA rewrite in place |

Both Render services use `autoDeployTrigger: checksPass`, so a deployment only
starts once every job above reports a passing conclusion. A failing build never
reaches production.

Every third-party action is pinned to a full commit SHA, because a tag is a
movable pointer. The workflow runs with `permissions: contents: read`, the
least privilege any of these jobs need.

### Required secrets

The blueprint declares the sensitive values with `sync: false`, so Render
prompts for them once when the blueprint is first applied.

| Variable | Purpose |
|---|---|
| `RESEND_API_KEY` | Transactional email over HTTPS |
| `RESEND_FROM` | Verified sender address |
| `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD` | Neo4j AuraDB connection |
| `OPENAI_API_KEY` | AI content generation, optional |

### Local verification

```bash
# Start PostgreSQL and the API, then the frontend production build.
bash backend/scripts/start_api.sh
cd frontend && pnpm install && pnpm exec vite build && pnpm exec vite preview --port 4173

# Confirm the API, the walker contract, and the health endpoint.
curl http://localhost:8000/health
curl -X POST http://localhost:8000/walker/health_check \
  -H 'Content-Type: application/json' -d '{}'
```

---

## Features

### Code Execution Engine

The platform includes a sophisticated Code Execution Engine that provides students with a complete coding environment directly within the learning platform.

- **Multi-Language Support**: Execute Python, JavaScript, and Jac code with language-specific configurations
- **Version History**: Automatic tracking of code changes with the ability to compare versions and rollback
- **Test Case Management**: Create and run test cases to validate student code submissions
- **Debug Sessions**: Step-through debugging with breakpoints, variable inspection, and call stack visualization
- **Error Knowledge Base**: Intelligent error detection with solution recommendations for common programming errors

### Frontend Architecture (React + TypeScript)

- **Defensive Programming**: Comprehensive error handling and data validation
- **Zero Runtime Crashes**: Implemented patterns prevent race conditions and API failures
- **Graceful Degradation**: App continues working with mock data when APIs fail
- **Type Safety**: Enhanced TypeScript integration with generic helpers
- **Modern UI**: Responsive design with Tailwind CSS and intuitive navigation

### Backend Architecture (JAC Language + Hybrid Database)

- **Object-Spatial Programming (OSP)**: Graph-based data modeling with native persistence
- **Walker-based APIs**: Automatically generated REST endpoints from JAC walkers
- **byLLM AI Integration**: Native OpenAI integration for content generation
- **Hybrid Database Layer**: PostgreSQL for transactional data, Neo4j for relationship graphs
- **Real-time Analytics Engine**: Live data aggregation with intelligent caching

### Learning Features

- **Personalized Learning Paths**: AI-driven recommendations based on progress
- **Interactive Courses**: Multi-domain course catalog with difficulty levels
- **Real-time Progress Tracking**: Comprehensive analytics and achievement system
- **AI Content Generation**: Dynamic lesson creation using OpenAI
- **Adaptive Assessments**: Intelligent quizzes with AI-powered feedback
- **Interactive Concepts Graph**: Visual exploration of learning concepts and their relationships

### Admin Panel and Management

- **Comprehensive Dashboard**: Real-time analytics with live data from PostgreSQL and Neo4j
- **Quick Actions Navigation**: Seamless access to user management, content creation, and analytics
- **User Management**: Complete user administration with activity tracking
- **AI Quiz Generator**: Create AI-powered quizzes with intelligent question generation
- **Content Management**: Full course, lesson, and concept management capabilities
- **Relationship Visualization**: Neo4j-powered visualization of learning content relationships
- **Code Exercise Management**: Create coding challenges with test cases and validation

---

## Quick Start

### Prerequisites

- **Python 3.12+** - For JAC runtime and backend services
- **Node.js 18+** - For React frontend development
- **pnpm** - Package manager for frontend dependencies
- **PostgreSQL** - Primary database for transactional data and analytics (see Database Setup below)
- **Redis** - Message queue for sync engine (uses DB=1 for isolation)
- **Neo4j** - Graph database for learning content relationships and analytics

### Installation (Alternative Manual Setup)

```bash
# 1. Clone the repository
git clone https://github.com/OumaCavin/Jeseci-Smart-Learning-Academy.git
cd Jeseci-Smart-Learning-Academy

# 2. Run main setup script
bash ./backend/scripts/setup.sh

# 3. Set up databases
bash backend/database/cleanup_databases.sh
bash backend/database/setup_databases.sh

# 4. Seed initial content (Neo4j)
jac run backend/seed.py

# 5. Create super admin user
bash ./backend/scripts/create_super_admin.sh
```

### Starting the Application

**Terminal 1 - Backend (Jaclang API):**
```bash
# Activate virtual environment
source .venv/bin/activate

# Start the API server
bash ./backend/scripts/jacserve
```

**Terminal 2 - Frontend (React Production Build):**
```bash
cd frontend

# Install dependencies (if not already done by setup.sh)
pnpm install

# Clean and build frontend
pnpm clean
pnpm run build

# Serve production build
serve -s dist
```

### Access Points

- **Frontend Application**: http://localhost:3000 (or 5173 if using dev server)
- **Backend API**: http://localhost:8000
- **Health Check**: http://localhost:8000/health
- **API Docs**: http://localhost:8000/docs

### Development Mode (Alternative)

For development with hot reload:

```bash
# Terminal 1: Backend
source .venv/bin/activate
bash ./backend/scripts/jacserve

# Terminal 2: Frontend Development
cd frontend
pnpm run dev
```

---

## Database Setup

### Prerequisites

Ensure the following databases are running:

| Database   | Default Port     | Purpose                                |
|------------|------------------|----------------------------------------|
| PostgreSQL | 5432             | User data, sync events, analytics      |
| Redis      | 6379 (DB 1)      | Message queue for sync events          |
| Neo4j      | 7687             | Graph database for content relationships and learning analytics |

### Database Configuration

The project uses environment variables for database connections:

```bash
# PostgreSQL (configured in backend/config/.env)
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_DB=jeseci_learning_academy
POSTGRES_USER=jeseci_academy_user
POSTGRES_PASSWORD=REDACTED_BY_CAVIN
DB_SCHEMA=jeseci_academy

# Redis (uses DB=1 for isolation from other projects)
REDIS_HOST=localhost
REDIS_PORT=6379
REDIS_DB=1

# Neo4j
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=REDACTED_BY_CAVIN
```

### Database Scripts

```bash
# Clean and reset all databases
bash backend/database/cleanup_databases.sh

# Set up databases with users, permissions, and ALL tables
bash backend/database/setup_databases.sh

# Optionally run sync engine migration (only for EXISTING installations)
# Fresh installations don't need this - tables are created by setup_databases.sh
cd backend
python migrations/001_create_sync_engine_tables.py
cd ..
```

### Sync Engine Tables Created

The following tables are created by `initialize_database.py` (called by `setup_databases.sh`):

| Table              | Purpose                                                |
|--------------------|--------------------------------------------------------|
| sync_event_log     | Tracks synchronization events (outbox pattern)         |
| sync_status        | Current sync status for each entity                    |
| sync_conflicts     | Records detected conflicts between databases           |
| reconciliation_runs| Records reconciliation job runs for auditing           |

**Note:** The migration script (`001_create_sync_engine_tables.py`) is only needed for **existing** installations that were set up before these tables were added to the centralized initialization. Fresh installations get all tables automatically.

See `docs/sync-engine.md` for complete sync engine documentation.

---

## Real-Time Analytics System

### Overview

The platform features a comprehensive real-time analytics system that aggregates live data from both PostgreSQL and Neo4j to provide administrators with up-to-the-minute insights into platform usage, user engagement, and learning progress.

### Analytics Features

- **Live User Statistics**: Real-time user counts, active sessions, and registration trends
- **Learning Metrics**: Course completion rates, concept mastery tracking, and learning path analytics
- **Content Analytics**: Content usage patterns, popular courses, and engagement metrics
- **Relationship Insights**: Neo4j-powered visualization of learning content relationships and concept connections

### Analytics Architecture

The analytics system uses a multi-layered architecture:

1. **Data Collection Layer**: Queries PostgreSQL for transactional data and Neo4j for relationship data
2. **Aggregation Layer**: Combines data from multiple sources into unified statistics
3. **Caching Layer**: Intelligent 5-minute caching with thread-safe access for optimal performance
4. **Presentation Layer**: Real-time dashboard updates with live data visualization

### Analytics Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/walker/get_analytics` | POST | Retrieve comprehensive platform analytics |
| `/walker/get_user_stats` | POST | Get user statistics and activity metrics |
| `/walker/get_learning_stats` | POST | Get learning progress and completion data |
| `/walker/get_content_stats` | POST | Get content usage and engagement metrics |

### Cache Configuration

The analytics system implements intelligent caching to minimize database load:

- **Cache TTL**: 5 minutes (300 seconds)
- **Thread-safe**: Concurrent access protection
- **Manual Refresh**: Available via force_refresh parameter

---

## Creating Admin Users

### Super Admin Creation

After setting up the database, you need to create an initial super admin user to access the administrative features of the platform. You can use either the interactive shell script or the manual Python script to generate the first admin account.

#### Method 1: Interactive Script (Recommended)

The easiest way to create a super admin user is using the interactive shell script that handles all environment variable loading and input validation automatically:

```bash
bash backend/scripts/create_super_admin.sh
```

This will:
1. Automatically load database credentials from `backend/config/.env`
2. Prompt you for username, email, and password
3. Validate password confirmation
4. Create the super admin user in both PostgreSQL and Neo4j

**Example Session:**
```
==================================================
   SUPER ADMIN USER CREATION
==================================================

Username: admin
Email: admin@example.com
Password: *********
Confirm Password: *********

==================================================
   User Details
==================================================
   Username: admin
   Email: admin@example.com   Role: super_admin
==================================================

Create this super admin user? (y/N): y
Creating super administrator user...

✅ Super admin user created successfully!
   Username: admin
   Email: admin@example.com
   User ID: user_admin_xxxxx
   Admin Role: super_admin
   Created: 2025-12-28

Done.
```

#### Method 2: Manual Python Script

If you prefer to specify all arguments directly, use the Python script:

**Basic Usage:**
```bash
PYTHONPATH=. POSTGRES_USER=jeseci_academy_user POSTGRES_PASSWORD='REDACTED_BY_CAVIN' POSTGRES_DB=jeseci_learning_academy POSTGRES_HOST=localhost python backend/create_super_admin.py --username admin --email admin@example.com --password your_secure_password
```

**Full Command with All Options:**
```bash
PYTHONPATH=. POSTGRES_USER=jeseci_academy_user POSTGRES_PASSWORD='REDACTED_BY_CAVIN' POSTGRES_DB=jeseci_learning_academy POSTGRES_HOST=localhost python backend/create_super_admin.py \
    --username admin \
    --email admin@example.com \
    --password your_secure_password \
    --first-name System \
    --last-name Administrator \
    --force
```

### Command Arguments (Python Script)

| Argument | Required | Description | Default |
|----------|----------|-------------|---------|
| `--username` | Yes | Unique admin username | - |
| `--email` | Yes | Admin email address | - |
| `--password` | No | Admin password (generated if not provided) | Auto-generated |
| `--first-name` | No | First name | Empty |
| `--last-name` | No | Last name | Empty |
| `--force` | No | Overwrite existing admin with same credentials | False |

### Important Notes

- Both methods require the database to be running (PostgreSQL and Neo4j)
- The interactive script automatically loads credentials from `backend/config/.env`
- For the Python script, you must provide database credentials via environment variables
- The `--username` and `--email` arguments are required. The script will fail if either is missing.
- If `--password` is not provided, a secure password will be automatically generated and displayed in the terminal.
- Use the `--force` flag if you need to update an existing admin account with the same username or email.
- The admin user will be created in the `jeseci_academy` schema of the PostgreSQL database.

### Email Verification

After creating a super admin user, you will need to verify the email address before logging in. The verification link will be:
- **Sent to console** if SMTP is not configured
- **Sent to actual email** if SMTP credentials are properly configured in `backend/config/.env`

**Console Output Example (SMTP not configured):**
```
INFO:email_verification:Email password not configured - verification email for admin@example.com:
INFO:email_verification:Verification link: http://localhost:3000/verify-email?token=xxxxx
INFO:user_auth:Verification email sent to admin@example.com: console
```

**To enable actual email delivery**, configure SMTP settings as described below.

### SMTP Configuration

By default, verification emails are printed to the console for development purposes. To send actual emails to users, configure SMTP settings in `backend/config/.env`:

**Required Environment Variables:**

```bash
# SMTP Configuration (for sending real verification emails)
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=your_email@gmail.com
SMTP_PASSWORD=your_gmail_app_password
SMTP_FROM=noreply@yourdomain.com
```

**Configuration Steps:**

1. **Edit the .env file:**
   ```bash
   nano backend/config/.env
   ```

2. **Add or update SMTP settings:**
   ```
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=587
   SMTP_USER=cavin.otieno012@gmail.com
   SMTP_PASSWORD=REDACTED_BY_CAVIN  # Gmail App Password
   SMTP_FROM=noreply@JeseciAcademy.com
   ```

3. **For Gmail users:**
   - Enable 2-Factor Authentication on your Google account
   - Generate an App Password at: Google Account → Security → 2-Step Verification → App passwords
   - Use the 16-character app password in `SMTP_PASSWORD`

4. **Restart the backend server:**
   ```bash
   bash ./backend/scripts/jacserve
   ```

**Email Delivery Methods:**

| Method | Description | Use Case |
|--------|-------------|----------|
| Console | Prints emails to terminal output | Development, testing |
| SMTP | Sends emails to actual inbox | Production, staging |

### Security Recommendations

1. **Use a strong password** with at least 12 characters, including uppercase, lowercase, numbers, and special characters.
2. **Change the default email** from `admin@example.com` to a real email address you can access.
3. **Store the password securely** and never share it publicly.
4. **Consider using environment variables** for automation in CI/CD pipelines.

### Creating Additional Admins

To create additional admin users with different roles, run the script again with different credentials. Each admin user can have different privilege levels assigned through the admin panel once logged in.

---

## Project Structure

```mermaid
graph TB
    ROOT["Jeseci-Smart-Learning-Academy"]

    subgraph FRONTEND["frontend - React TypeScript Application"]
        FSRC["src"]
        FCOMP["components - CodeEditor, LandingPage, GraphKnowledgeExplorer"]
        FCTX["contexts - Auth and progress state"]
        FSERV["services - api, adminApi, contactService, activityService"]
        FHOOK["hooks - custom React hooks"]
        FAPP["App.tsx - shell with defensive patterns"]
        FPUB["public - static assets"]
        FDIST["dist - production build output"]
        FPKG["package.json - dependencies and scripts"]
        FCONFIG["lib/apiConfig.ts - shared API base URL resolver"]
    end

    subgraph BACKEND["backend - Jaclang and FastAPI"]
        BAPP["app.jac - main Jaclang application with 280 walkers"]
        BGRAPH["graph_engine.jac - graph database operations"]
        BMAIN["main.py - FastAPI edge, CORS, health, walker proxy"]
        BCODE["code_execution.py - multi language execution engine"]
        BCODESTORE["code_execution_store.py - execution data layer"]
        BAUTH["user_auth.py - registration, login, email verification"]
        BAGENTS["agents - tutor, path, assessment, content, analytics"]
        BCONFIG["config - environment and logging configuration"]
        BDATABASE["database - schema bootstrap and connection managers"]
        BINIT["initialize_database.py - idempotent schema creation"]
        BSETUP["setup_databases.sh - roles, schemas, permissions"]
        BCLEAN["cleanup_databases.sh - reset script"]
        BSCRIPTS["scripts - setup, create_super_admin, start_api, jacserve"]
        BMIGRATIONS["migrations - numbered SQL migrations"]
        BSYNC["sync_engine - dual write between PostgreSQL and Neo4j"]
        BTESTS["tests - deployment health suite"]
    end

    subgraph DOCS["docs - documentation and diagrams"]
        DSYS["SYSTEM_DOCUMENTATION.md"]
        DARCH["architecture - overview, class and component diagrams"]
        DDEF["architecture/FRONTEND_DEFENSIVE_PATTERNS_GUIDE.md"]
        DMERMAID["mermaid - raw Mermaid diagram sources"]
        DSHOTS["screenshots - captured application views"]
        DSYNC["sync-engine.md"]
        DONBOARD["onboarding_guide.md"]
    end

    subgraph CI["Continuous delivery"]
        GITHUB["github/workflows/ci.yml - quality gate"]
        RENDER["render.yaml - deployment blueprint"]
    end

    ROOT --> FRONTEND
    ROOT --> BACKEND
    ROOT --> DOCS
    ROOT --> CI

    FSRC --> FCOMP
    FSRC --> FCTX
    FSRC --> FSERV
    FSRC --> FHOOK
    FSRC --> FAPP
    FSRC --> FCONFIG
    FRONTEND --> FPUB
    FRONTEND --> FDIST
    FRONTEND --> FPKG

    BACKEND --> BAPP
    BACKEND --> BMAIN
    BAPP --> BGRAPH
    BAPP --> BAUTH
    BAPP --> BAGENTS
    BAPP --> BCODESTORE
    BACKEND --> BCODE
    BACKEND --> BCONFIG
    BACKEND --> BDATABASE
    BDATABASE --> BINIT
    BDATABASE --> BSETUP
    BDATABASE --> BCLEAN
    BACKEND --> BSCRIPTS
    BACKEND --> BMIGRATIONS
    BACKEND --> BSYNC
    BACKEND --> BTESTS

    DOCS --> DSYS
    DOCS --> DARCH
    DOCS --> DDEF
    DOCS --> DMERMAID
    DOCS --> DSHOTS
    DOCS --> DSYNC
    DOCS --> DONBOARD

    BAPP -.-> BDATABASE
    BMAIN -.-> BAPP
```

The same diagram is available as a raw Mermaid source file in
docs/mermaid/project_structure.mmd.

---

## Frontend Defensive Architecture

Our React frontend implements comprehensive defensive programming patterns to ensure zero runtime crashes:

### Key Patterns Implemented

```typescript
// 1. Optional Chaining - Safe nested property access
<p>{userProgress?.progress?.courses_completed || 0}</p>

// 2. Array Method Protection - Prevent .map() errors
{(achievements || []).map(achievement => (...))}

// 3. Generic Data Extraction - Handle API wrapper objects
const extractArrayFromResponse = <T,>(response: any): T[] => {
  if (Array.isArray(response)) return response as T[];
  if (response?.data && Array.isArray(response.data)) return response.data;
  return [] as T[];
};

// 4. Layered Validation - Multi-checkpoint data validation
const dataArray = extractArrayFromResponse<DataType>(apiResponse);
if (Array.isArray(dataArray)) {
  setData(dataArray);
} else {
  setData(getMockData());
}
```

### Benefits Achieved

- **Zero Runtime Crashes** - Eliminated race condition errors
- **Graceful Degradation** - App works with mock data when APIs fail
- **Type Safety** - Enhanced TypeScript integration
- **User Experience** - Seamless loading without interruptions

---

## API Endpoints

### Code Execution

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/walker/execute_code` | POST | Execute code snippet |
| `/walker/snippet_versions` | GET/POST | Version history management |
| `/walker/snippet_rollback` | POST | Rollback to previous version |
| `/walker/test_cases` | GET/POST | Test case management |
| `/walker/run_test_case` | POST | Execute single test case |
| `/walker/run_tests` | POST | Execute all test cases |
| `/walker/debug_start` | POST | Start debug session |
| `/walker/debug_step_over` | POST | Step over in debugging |
| `/walker/debug_step_into` | POST | Step into in debugging |
| `/walker/debug_continue` | POST | Continue debugging |
| `/walker/debug_state` | GET | Get debug state |
| `/walker/error_lookup` | POST | Lookup error solutions |

### Authentication

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/walker/user_create` | POST | User registration |
| `/walker/user_login` | POST | User authentication |
| `/walker/user_logout` | POST | User logout |

### Learning Content

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/walker/get_courses` | GET | List available courses |
| `/walker/get_concepts` | GET | List learning concepts |
| `/walker/get_learning_paths` | GET | List structured learning paths |
| `/walker/get_quizzes` | GET | List available quizzes |

### Progress and Analytics

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/walker/get_user_progress` | POST | Retrieve user progress data |
| `/walker/get_analytics` | POST | Get comprehensive learning analytics |
| `/walker/get_user_stats` | POST | Get real-time user statistics |
| `/walker/get_learning_stats` | POST | Get learning progress metrics |
| `/walker/get_content_stats` | POST | Get content engagement analytics |
| `/walker/get_achievements` | POST | List user achievements |

### Admin Management

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/walker/admin_get_users` | POST | List and manage platform users |
| `/walker/admin_create_quiz` | POST | Create AI-powered quiz |
| `/walker/admin_get_dashboard` | POST | Get admin dashboard data |
| `/walker/admin_manage_content` | POST | Manage courses, lessons, concepts |

### AI Features

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/walker/ai_generate_content` | POST | Generate AI-powered content |
| `/walker/ai_generate_quiz` | POST | Generate intelligent quiz questions |
| `/walker/chat_message` | POST | AI chat assistant |

**Complete API documentation**: [`docs/architecture/api_reference.md`](docs/architecture/api_reference.md)

---

## Technology Stack

### Frontend Stack

| Component | Technology | Version |
|-----------|------------|---------|
| **Framework** | React | 18+ |
| **Language** | TypeScript | 5+ |
| **Build Tool** | Vite | 5+ |
| **Styling** | Tailwind CSS | 3+ |
| **Package Manager** | pnpm | Latest |
| **Error Handling** | Custom Defensive Patterns | - |

### Backend Stack

| Component | Technology | Version |
|-----------|------------|---------|
| **Language** | JAC (Jaclang) | 0.9.3+ |
| **Runtime** | Python | 3.12+ |
| **Primary Database** | PostgreSQL | 13+ |
| **Graph Database** | Neo4j | 4.4+ |
| **AI Integration** | OpenAI API | GPT-4 |
| **Authentication** | JWT | - |
| **Analytics Engine** | Hybrid PostgreSQL + Neo4j | Real-time |

### Development and DevOps

| Component | Technology |
|-----------|------------|
| **Version Control** | Git |
| **Code Quality** | ESLint, TypeScript |
| **Documentation** | Markdown, Mermaid |
| **Testing** | Vitest, React Testing Library |

---

## Documentation

### Architecture Documentation

- [Architecture Overview](docs/architecture/architecture_overview.md) - Hybrid React + JAC architecture
- [Component Diagrams](docs/architecture/component_diagrams.md) - System component relationships
- [Defensive Patterns Guide](docs/architecture/FRONTEND_DEFENSIVE_PATTERNS_GUIDE.md) - Complete implementation guide
- [API Reference](docs/architecture/api_reference.md) - Endpoint documentation

### System Documentation

- [System Documentation](docs/SYSTEM_DOCUMENTATION.md) - Complete system documentation including Code Execution Engine
- [Sync Engine Documentation](docs/sync-engine.md) - Database sync engine details
- [Frontend Architecture Update](docs/FRONTEND_ARCHITECTURE_UPDATE.md) - Recent implementation changes
- [Onboarding Guide](docs/onboarding_guide.md) - Developer setup guide

### Visual Architecture

- [System Architecture Diagram](docs/mermaid/system_arch.mmd) - High-level system overview
- [Frontend Defensive Patterns](docs/mermaid/frontend_defensive_patterns.mmd) - Error handling flow
- [Additional Diagrams](docs/mermaid/) - Complete diagram collection

---

## Development

### Frontend Development

```bash
cd frontend

# Development server
pnpm run dev

# Type checking
pnpm run type-check

# Linting
pnpm run lint

# Build for production
pnpm run build
```

### Backend Development

```bash
# Run JAC backend
bash ./backend/scripts/jacserve

# Run with debug mode
jac serve backend/app.jac --debug

# Check JAC syntax
jac check backend/app.jac
```

### Testing

```bash
# Frontend tests
cd frontend
pnpm run test

# Backend validation
jac test backend/
```

---

## Deployment

### Production Build

```bash
# Frontend production build
cd frontend
pnpm run build

# Serve frontend build
pnpm run preview

# Backend production mode
bash ./backend/scripts/jacserve
```

### Environment Variables

```bash
# Required environment variables
OPENAI_API_KEY=your_openai_api_key
JAC_PORT=8000
NODE_ENV=production

# Security settings
JWT_SECRET_KEY=your_secure_jwt_secret_32_chars_minimum
JWT_ACCESS_TOKEN_EXPIRE_MINUTES=5  # Session timeout (5 minutes for security)
```

---

## Key Achievements

### Implementation Status

- **Frontend Stability**: Zero runtime crashes achieved through defensive programming
- **Real-Time Analytics**: Live data aggregation from PostgreSQL and Neo4j with intelligent caching
- **Admin Management Panel**: Comprehensive dashboard with Quick Actions navigation, user management, and AI quiz generation
- **Hybrid Database Architecture**: PostgreSQL for transactional data, Neo4j for relationship graphs and analytics
- **Code Execution Engine**: Multi-language code execution, version control, testing, and debugging platform
- **Error Handling**: Comprehensive validation and fallback systems
- **Type Safety**: Full TypeScript integration with generic helpers
- **User Experience**: Seamless loading and graceful degradation
- **Documentation**: Complete architecture and implementation guides
- **Code Quality**: Conventional commit messages and clean git history

### Code Execution Engine Features

- **Multi-Language Support**: Python, JavaScript, and Jac language execution
- **Version History**: Automatic tracking and rollback capabilities
- **Test Management**: Create and validate code with test cases
- **Debugging**: Step-through debugging with breakpoints and variable inspection
- **Error Knowledge Base**: Intelligent error detection and solution recommendations

### Defensive Programming Features

- **Optional Chaining**: Safe nested property access everywhere
- **Array Protection**: All `.map()` calls protected with fallbacks
- **API Validation**: Generic helper for extracting arrays from wrapper objects
- **Mock Data System**: Realistic fallback data for all components
- **Error Logging**: Comprehensive debugging and monitoring

---

## Contributing

1. **Fork** the repository
2. **Create** a feature branch with descriptive name
3. **Implement** changes following established defensive patterns
4. **Test** thoroughly with edge cases and error scenarios
5. **Document** new features and architectural changes
6. **Submit** a pull request with clear description

### Commit Message Convention

```bash
feat: add new learning path feature
fix: resolve race condition in dashboard loading
docs: update API reference for new endpoints
refactor: improve error handling in data loading
```

---

## License

This project is licensed under the **MIT License** - see the [LICENSE](LICENSE) file for details.

---

## Acknowledgments

- [Jaclang Team](https://github.com/Jaseci-Labs/jaseci) - For the innovative Object-Spatial Programming language
- [OpenAI](https://openai.com) - For AI content generation capabilities
- [React Team](https://reactjs.org) - For the robust frontend framework
- [TypeScript Team](https://typescriptlang.org) - For type safety and developer experience

---

## Support

For support, questions, or contributions:

- Open an issue on GitHub
- Check the [documentation](docs/)
- Review the [defensive patterns guide](docs/architecture/FRONTEND_DEFENSIVE_PATTERNS_GUIDE.md)

---

**Status: Production Ready with Real-Time Analytics and Admin Management**  
**Architecture: Hybrid PostgreSQL + Neo4j with Intelligent Caching**  
**Quality: Defensive Programming Patterns Implemented**  
**AI Features: Content Generation and Quiz Creation Enabled**  
**Code Execution: Multi-Language Support with Testing and Debugging**
