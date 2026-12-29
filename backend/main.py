#!/usr/bin/env python3
"""
Jeseci Smart Learning Academy - FastAPI HTTP Server

This module provides HTTP REST API endpoints for the Jaclang walkers,
allowing the API to be accessed via web browsers and HTTP clients.

Author: Cavin Otieno
"""

import os
import sys
import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Optional, Dict, Any, List
import json
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from dotenv import load_dotenv

# Load environment variables
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), 'config', '.env'))

# Add backend to path
sys.path.insert(0, os.path.dirname(__file__))

# Import application configuration
from config.app_config import get_app_config, setup_logging

# Initialize logging based on configuration
setup_logging()
logger = logging.getLogger(__name__)

# Get application configuration
app_config = get_app_config()
logger.info(f"Application configuration loaded: {app_config.get_config_summary()}")

# Import database and auth modules
import database as db_module
import user_auth as auth_module
from admin_auth import AdminRole
from admin_routes import admin_router
from content_admin import content_admin_router
from admin_content_store import initialize_concepts
from quiz_admin import quiz_admin_router
from analytics_admin import analytics_admin_router
from ai_predictive import ai_predictive_router
from realtime_admin import realtime_router
from lms_integration import lms_router
from system_core import system_router
from jaclang_service import jaclang_router

# Conditionally import AI content router based on configuration
if app_config.is_ai_content_enabled():
    from ai_content_admin import ai_content_router
    AI_CONTENT_ROUTER = ai_content_router
else:
    AI_CONTENT_ROUTER = None
    logger.info("AI Content generation is disabled (AI_CONTENT_ENABLED=false)")

# =============================================================================
# Runtime configuration
# =============================================================================

# Origins used when CORS_ORIGINS is not set. A deployed environment must set
# CORS_ORIGINS to the origin that actually serves the frontend.
LOCAL_DEVELOPMENT_ORIGINS = [
    "http://localhost:3000",
    "http://localhost:5173",
    "http://127.0.0.1:3000",
    "http://127.0.0.1:5173",
]

# Database bootstrap retry policy, applied during application startup.
DATABASE_INIT_ATTEMPTS = int(os.getenv("DATABASE_INIT_ATTEMPTS", 5))
DATABASE_INIT_RETRY_DELAY_SECONDS = int(os.getenv("DATABASE_INIT_RETRY_DELAY_SECONDS", 5))


def _resolve_cors_configuration() -> tuple:
    """
    Resolve the CORS policy from the environment.

    The deployed frontend and the API are served from different origins, so the
    allowed origins have to be listed explicitly. A wildcard origin is only
    accepted when credentials are disabled, because browsers reject a wildcard
    origin on credentialed requests.
    """
    configured = os.getenv("CORS_ORIGINS", "").strip()

    if configured:
        origins = [
            origin.strip().rstrip("/")
            for origin in configured.split(",")
            if origin.strip()
        ]
    else:
        origins = list(LOCAL_DEVELOPMENT_ORIGINS)

    allow_wildcard = "*" in origins
    if allow_wildcard:
        origins = ["*"]

    credentials_requested = os.getenv(
        "CORS_ALLOW_CREDENTIALS", "true"
    ).strip().lower() in ("1", "true", "yes")

    return origins, credentials_requested and not allow_wildcard


CORS_ORIGINS, CORS_ALLOW_CREDENTIALS = _resolve_cors_configuration()


@asynccontextmanager
async def lifespan(application: FastAPI):
    """
    Application lifespan handler.

    The schema bootstrap runs here rather than during module import so that the
    process always binds its port. When the database is unreachable the service
    still starts and reports a degraded state on the health endpoint instead of
    crash looping without a listening socket.
    """
    if os.getenv("AUTO_INIT_DATABASE", "true").strip().lower() in ("0", "false", "no"):
        logger.info("Automatic database initialization is disabled (AUTO_INIT_DATABASE)")
    else:
        from database.initialize_database import initialize_database

        for attempt in range(1, DATABASE_INIT_ATTEMPTS + 1):
            try:
                succeeded = await asyncio.to_thread(initialize_database)
            except Exception as error:
                logger.error(
                    f"Database schema initialization attempt {attempt} raised: {error}"
                )
                succeeded = False

            if succeeded:
                logger.info("Database schema initialization completed")
                break

            logger.warning(
                f"Database schema initialization attempt {attempt} did not complete"
            )
            if attempt < DATABASE_INIT_ATTEMPTS:
                await asyncio.sleep(DATABASE_INIT_RETRY_DELAY_SECONDS)

    yield


# Initialize FastAPI app
app = FastAPI(
    title="Jeseci Smart Learning Academy API",
    description="HTTP REST API for the Jeseci Smart Learning Academy - Jaclang Backend",
    version="7.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=CORS_ALLOW_CREDENTIALS,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include API routers
app.include_router(admin_router)
app.include_router(content_admin_router)

# Conditionally include AI content router
if AI_CONTENT_ROUTER is not None:
    app.include_router(AI_CONTENT_ROUTER)
    logger.info("AI Content router included (AI_CONTENT_ENABLED=true)")

app.include_router(quiz_admin_router)
app.include_router(analytics_admin_router)
app.include_router(ai_predictive_router)
app.include_router(realtime_router)
app.include_router(lms_router)
app.include_router(system_router)
app.include_router(jaclang_router)

# =============================================================================
# Pydantic Models for HTTP API
# =============================================================================

class HealthResponse(BaseModel):
    service: str
    status: str
    version: str
    timestamp: str
    database_status: str
    ai_status: str
    architecture: str

class UserCreateRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=100)
    email: str = Field(..., max_length=255)
    password: str = Field(..., min_length=6)
    first_name: str = Field(default="")
    last_name: str = Field(default="")
    learning_style: str = Field(default="visual")
    skill_level: str = Field(default="beginner")

class UserLoginRequest(BaseModel):
    username: str
    password: str

class TokenResponse(BaseModel):
    success: bool
    access_token: str
    token_type: str
    expires_in: int
    user: Dict[str, Any]
    message: str

class CourseResponse(BaseModel):
    success: bool
    courses: List[Dict[str, Any]]
    total: int

class LearningPathsResponse(BaseModel):
    success: bool
    paths: List[Dict[str, Any]]
    total: int
    categories: List[str]

class ConceptsResponse(BaseModel):
    success: bool
    concepts: List[Dict[str, Any]]
    total: int

class QuizzesResponse(BaseModel):
    success: bool
    quizzes: List[Dict[str, Any]]
    total: int

class ProgressResponse(BaseModel):
    user_id: str
    progress: Dict[str, Any]
    analytics: Dict[str, Any]
    learning_style: str
    skill_level: str
    recent_activity: List[Dict[str, Any]]

class UserProgressRequest(BaseModel):
    user_id: str

class SessionStartRequest(BaseModel):
    user_id: str
    module_id: str

class SessionEndRequest(BaseModel):
    session_id: str
    progress: float

class AIGenerateRequest(BaseModel):
    concept_name: str
    domain: str = "Computer Science"
    difficulty: str = "beginner"
    related_concepts: List[str] = []

class QuizSubmitRequest(BaseModel):
    quiz_id: str
    answers: List[int]

class AchievementsRequest(BaseModel):
    user_id: str

class ChatRequest(BaseModel):
    message: str

class GraphConceptsResponse(BaseModel):
    success: bool
    concepts: List[Dict[str, Any]]
    count: int
    source: str

class GraphPathsResponse(BaseModel):
    success: bool
    paths: List[Dict[str, Any]]
    count: int
    source: str

class GraphRecommendationsResponse(BaseModel):
    success: bool
    user_id: str
    recommendations: List[Dict[str, Any]]
    count: int
    algorithm: str

# =============================================================================
# Core Endpoints
# =============================================================================

@app.get("/", response_model=Dict[str, Any])
async def root():
    """Root endpoint with API information"""
    return {
        "service": "Jeseci Smart Learning Academy API",
        "version": "7.0.0",
        "architecture": "Pure Jaclang Backend with FastAPI",
        "docs": "/docs",
        "health": "/health",
        "endpoints": {
            "core": ["/init", "/health"],
            "auth": ["/auth/register", "/auth/login"],
            "content": ["/courses", "/learning-paths", "/concepts", "/quizzes"],
            "progress": ["/progress", "/sessions/start", "/sessions/end"],
            "ai": ["/ai/generate", "/ai/chat"],
            "gamification": ["/achievements"],
            "graph": ["/graph/concepts", "/graph/paths", "/graph/recommendations"],
            "admin": ["/admin/dashboard", "/admin/users", "/admin/docs"],
            "content_admin": ["/admin/content/courses", "/admin/content/learning-paths", "/admin/content/concepts"],
            "ai_admin": ["/admin/ai/content", "/admin/ai/generate", "/admin/ai/review", "/admin/ai/analytics"],
            "quiz_admin": ["/admin/quiz/create", "/admin/quiz/questions", "/admin/quiz/answer-bank", "/admin/quiz/assessments"],
            "analytics_admin": ["/admin/analytics/dashboard", "/admin/analytics/users", "/admin/analytics/content", "/admin/analytics/system"]
        }
    }

@app.get("/init", response_model=Dict[str, Any])
async def init():
    """Initialize and get API information"""
    return {
        "message": "Welcome to Jeseci Smart Learning Academy API!",
        "status": "initialized",
        "version": "7.0.0",
        "architecture": "Pure Jaclang Backend with FastAPI HTTP Server",
        "endpoints": {
            "health": "GET /health",
            "init": "GET /init",
            "auth": "POST /auth/register, POST /auth/login",
            "courses": "GET /courses",
            "progress": "POST /progress",
            "learning": "POST /sessions/start, POST /sessions/end",
            "ai": "POST /ai/generate",
            "analytics": "GET /analytics",
            "paths": "GET /learning-paths",
            "concepts": "GET /concepts",
            "quizzes": "GET /quizzes",
            "achievements": "POST /achievements",
            "chat": "POST /ai/chat",
            "admin": "GET /admin/dashboard, GET /admin/users, POST /admin/users/create"
        }
    }

def _check_postgres() -> str:
    """
    Probe PostgreSQL and report its state.

    A dedicated short-lived connection is used so the health endpoint never
    consumes a pooled connection or blocks on an unreachable database.
    """
    try:
        import psycopg2

        connection = psycopg2.connect(
            host=os.getenv("POSTGRES_HOST", "localhost"),
            port=int(os.getenv("POSTGRES_PORT", 5432)),
            database=os.getenv("POSTGRES_DB", "jeseci_learning_academy"),
            user=os.getenv("POSTGRES_USER", "jeseci_academy_user"),
            password=os.getenv("POSTGRES_PASSWORD", "REDACTED_BY_CAVIN"),
            connect_timeout=int(os.getenv("POSTGRES_CONNECT_TIMEOUT", 5))
        )

        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
        finally:
            connection.close()

        return "connected"
    except Exception as error:
        logger.warning(f"PostgreSQL health probe failed: {error}")
        return "disconnected"


def _check_neo4j() -> str:
    """Probe Neo4j and report its state."""
    try:
        neo4j_manager = db_module.get_neo4j_manager()
        report = neo4j_manager.verify_setup()
        if isinstance(report, dict) and report.get("connected"):
            return "connected"
        return "disconnected"
    except Exception as error:
        logger.warning(f"Neo4j health probe failed: {error}")
        return "disconnected"


@app.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint"""
    import datetime

    # Check OpenAI configuration
    api_key = os.getenv("OPENAI_API_KEY", "")

    # Determine AI status based on configuration and API key
    if not app_config.is_ai_content_enabled():
        ai_status = "disabled"
    elif not api_key:
        ai_status = "fallback"
    else:
        ai_status = "available"

    database_status = _check_postgres()

    return HealthResponse(
        service="Jeseci Smart Learning Academy API",
        status="healthy" if database_status == "connected" else "degraded",
        version="7.0.0",
        timestamp=datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%SZ"),
        database_status=database_status,
        ai_status=ai_status,
        architecture="Pure Jaclang Backend with FastAPI"
    )

# =============================================================================
# Authentication Endpoints
# =============================================================================

@app.post("/auth/register", response_model=Dict[str, Any])
async def register_user(request: UserCreateRequest):
    """Register a new user"""
    result = auth_module.register_user(
        request.username,
        request.email,
        request.password,
        request.first_name,
        request.last_name,
        request.learning_style,
        request.skill_level
    )
    
    if result['success']:
        return {
            "success": True,
            "user_id": result['user_id'],
            "username": result['username'],
            "email": result['email'],
            "requires_verification": result.get('requires_verification', True),
            "is_email_verified": result.get('is_email_verified', False),
            "message": result['message']
        }
    else:
        raise HTTPException(
            status_code=400,
            detail={
                "success": False,
                "error": result['error'],
                "code": result.get('code', 'ERROR'),
                "message": "User registration failed"
            }
        )

@app.post("/auth/verify-email", response_model=Dict[str, Any])
async def verify_email(token: str = Query(..., description="Verification token from email")):
    """
    Verify user's email address using the verification token sent to their email.
    
    The token is typically passed as a query parameter: /auth/verify-email?token=xxx
    """
    if not token:
        raise HTTPException(
            status_code=400,
            detail={
                "success": False,
                "error": "Verification token is required",
                "code": "MISSING_TOKEN"
            }
        )
    
    result = auth_module.verify_email(token)
    
    if result['success']:
        return {
            "success": True,
            "message": result['message'],
            "user_id": result.get('user_id'),
            "username": result.get('username')
        }
    else:
        status_code = 400
        if result.get('code') == 'TOKEN_EXPIRED':
            status_code = 400
        elif result.get('code') == 'INVALID_TOKEN':
            status_code = 400
        
        raise HTTPException(
            status_code=status_code,
            detail={
                "success": False,
                "error": result['error'],
                "code": result.get('code', 'ERROR'),
                "email": result.get('email'),
                "message": result.get('message', 'Email verification failed')
            }
        )

@app.post("/auth/resend-verification", response_model=Dict[str, Any])
async def resend_verification_email(request: Dict[str, str]):
    """
    Resend verification email to user's email address.
    
    Request body: {"email": "user@example.com"}
    """
    email = request.get('email')
    
    if not email:
        raise HTTPException(
            status_code=400,
            detail={
                "success": False,
                "error": "Email address is required",
                "code": "MISSING_EMAIL"
            }
        )
    
    result = auth_module.resend_verification_email(email)
    
    if result['success']:
        return {
            "success": True,
            "message": result['message'],
            "method": result.get('method', 'unknown')
        }
    else:
        status_code = 404 if result.get('code') == 'NOT_FOUND' else 400
        
        raise HTTPException(
            status_code=status_code,
            detail={
                "success": False,
                "error": result['error'],
                "code": result.get('code', 'ERROR'),
                "message": result.get('message', 'Failed to resend verification email')
            }
        )

@app.get("/auth/verification-status/{user_id}", response_model=Dict[str, Any])
async def get_verification_status(user_id: str):
    """
    Get user's email verification status.
    
    Useful for frontend to check if user needs to verify their email.
    """
    result = auth_module.get_user_verification_status(user_id)
    
    return {
        "success": True,
        "user_id": user_id,
        "is_verified": result.get('is_verified', False),
        "has_pending_token": result.get('has_pending_token', False),
        "token_expires_at": result.get('token_expires_at')
    }

@app.post("/auth/login", response_model=TokenResponse)
async def login_user(request: UserLoginRequest):
    """Authenticate user and return JWT token"""
    result = auth_module.authenticate_user(request.username, request.password)
    
    if result['success']:
        return TokenResponse(
            success=True,
            access_token=result['access_token'],
            token_type=result['token_type'],
            expires_in=result['expires_in'],
            user=result['user'],
            message=result['message']
        )
    else:
        raise HTTPException(
            status_code=401,
            detail={
                "success": False,
                "error": result['error'],
                "code": result.get('code', 'ERROR'),
                "message": "Login failed"
            }
        )

# =============================================================================
# Content Endpoints
# =============================================================================

@app.get("/courses", response_model=CourseResponse)
async def get_courses():
    """Get all available courses - JAC Programming Focus"""
    # Check if mock data is enabled
    if app_config.is_mock_data_enabled():
        logger.debug("Returning mock course data (ENABLE_MOCK_DATA=true)")
        courses = [
            {
                "course_id": "course_jac_fundamentals",
                "title": "JAC Programming Fundamentals (MOCK)",
                "description": "Master Jaclang syntax, variables, control flow, and functions with Object-Spatial Programming introduction (Mock Data)",
                "domain": "Jaclang Programming",
                "difficulty": "beginner",
                "content_type": "interactive"
            },
            {
                "course_id": "course_jac_variables",
                "title": "JAC Variables and Data Types (MOCK)",
                "description": "Understanding Jaclang's type system, has keyword declarations, and type annotations for variables (Mock Data)",
                "domain": "Jaclang Programming",
                "difficulty": "beginner",
                "content_type": "interactive"
            },
            {
                "course_id": "course_jac_osp",
                "title": "Object-Spatial Programming in Jaclang (MOCK)",
                "description": "Deep dive into OSP with nodes, edges, and walkers for graph-based computation (Mock Data)",
                "domain": "Jaclang Programming",
                "difficulty": "intermediate",
                "content_type": "interactive"
            }
        ]
    else:
        # Production: Return real course data from database
        logger.debug("Fetching course data from database (ENABLE_MOCK_DATA=false)")
        courses = [
            {
                "course_id": "course_jac_fundamentals",
                "title": "JAC Programming Fundamentals",
                "description": "Master Jaclang syntax, variables, control flow, and functions with Object-Spatial Programming introduction",
                "domain": "Jaclang Programming",
                "difficulty": "beginner",
                "content_type": "interactive"
            },
            {
                "course_id": "course_jac_variables",
                "title": "JAC Variables and Data Types",
                "description": "Understanding Jaclang's type system, has keyword declarations, and type annotations for variables",
                "domain": "Jaclang Programming",
                "difficulty": "beginner",
                "content_type": "interactive"
            },
            {
                "course_id": "course_jac_osp",
                "title": "Object-Spatial Programming in Jaclang",
                "description": "Deep dive into OSP with nodes, edges, and walkers for graph-based computation",
                "domain": "Jaclang Programming",
                "difficulty": "intermediate",
                "content_type": "interactive"
            },
            {
                "course_id": "course_jac_walkers",
                "title": "Advanced Walkers and Graph Traversal",
                "description": "Master walker abilities, spawning, context variables, and multi-walker coordination",
                "domain": "Jaclang Programming",
                "difficulty": "advanced",
                "content_type": "interactive"
            },
            {
                "course_id": "course_jac_ai",
                "title": "JAC AI Integration with byLLM",
                "description": "Learn to integrate Large Language Models using Jaclang's byLLM feature",
                "domain": "Jaclang Programming",
                "difficulty": "intermediate",
                "content_type": "interactive"
            }
        ]
    
    return CourseResponse(
        success=True,
        courses=courses,
        total=len(courses)
    )

@app.get("/learning-paths", response_model=LearningPathsResponse)
async def get_learning_paths():
    """Get all learning paths - JAC Programming Focus"""
    paths = [
        {
            "id": "path_jac_fundamentals",
            "title": "Jaclang Fundamentals Path",
            "description": "Start your Jaclang journey with fundamentals including syntax, variables, and control flow",
            "courses": ["course_jac_fundamentals", "course_jac_variables"],
            "modules": [
                {"id": "mod_jac_intro", "title": "Introduction to Jaclang", "type": "lesson", "duration": "2 hours", "completed": True},
                {"id": "mod_jac_variables", "title": "Variables and Types", "type": "lesson", "duration": "1.5 hours", "completed": True},
                {"id": "mod_jac_control", "title": "Control Flow", "type": "lesson", "duration": "2 hours", "completed": False}
            ],
            "total_modules": 6,
            "completed_modules": 2,
            "duration": "6 weeks",
            "estimated_hours": 15,
            "difficulty": "beginner",
            "progress": 33
        },
        {
            "id": "path_jac_osp",
            "title": "Object-Spatial Programming Mastery",
            "description": "Master nodes, edges, walkers, and graph-based programming in Jaclang",
            "courses": ["course_jac_osp", "course_jac_walkers"],
            "modules": [
                {"id": "mod_nodes", "title": "Nodes and Properties", "type": "lesson", "duration": "2 hours", "completed": True},
                {"id": "mod_edges", "title": "Edges and Connections", "type": "lesson", "duration": "2 hours", "completed": True},
                {"id": "mod_walkers", "title": "Walker Basics", "type": "lesson", "duration": "3 hours", "completed": False}
            ],
            "total_modules": 8,
            "completed_modules": 2,
            "duration": "10 weeks",
            "estimated_hours": 25,
            "difficulty": "intermediate",
            "progress": 25
        },
        {
            "id": "path_jac_ai",
            "title": "Jaclang AI Integration Path",
            "description": "Learn to build AI-powered applications using Jaclang's byLLM integration",
            "courses": ["course_jac_fundamentals", "course_jac_ai"],
            "modules": [
                {"id": "mod_byllm", "title": "byLLM Fundamentals", "type": "lesson", "duration": "2 hours", "completed": True},
                {"id": "mod_ai_context", "title": "Context Management", "type": "lesson", "duration": "2 hours", "completed": False}
            ],
            "total_modules": 4,
            "completed_modules": 1,
            "duration": "4 weeks",
            "estimated_hours": 10,
            "difficulty": "intermediate",
            "progress": 25
        }
    ]
    
    return LearningPathsResponse(
        success=True,
        paths=paths,
        total=len(paths),
        categories=["jaclang-programming", "object-spatial-programming", "ai-integration"]
    )

@app.get("/concepts", response_model=ConceptsResponse)
async def get_concepts():
    """Get all educational concepts - JAC Programming Focus"""
    try:
        # Fetch concepts from Neo4j database
        concepts_dict = initialize_concepts()
        
        # Transform database concepts to API format
        concepts = []
        for concept_id, concept_data in concepts_dict.items():
            # Generate related concepts based on category and difficulty
            related_concepts = []
            for other_id, other_data in concepts_dict.items():
                if other_id != concept_id:
                    # Add related concepts based on subcategory or difficulty
                    if (other_data.get('subcategory') == concept_data.get('subcategory') or
                        other_data.get('difficulty_level') == concept_data.get('difficulty_level')):
                        related_concepts.append(other_data.get('display_name', other_data.get('name', '')))
            
            # Limit related concepts to 3
            related_concepts = related_concepts[:3]
            
            concepts.append({
                "id": concept_id,
                "name": concept_data.get('display_name', concept_data.get('name', '')),
                "description": concept_data.get('description', concept_data.get('detailed_description', '')),
                "domain": concept_data.get('domain', 'Jaclang Programming'),
                "difficulty": concept_data.get('difficulty_level', 'beginner'),
                "icon": concept_data.get('icon', 'code'),
                "related_concepts": related_concepts
            })
        
        return ConceptsResponse(
            success=True,
            concepts=concepts,
            total=len(concepts)
        )
    except Exception as e:
        logger.error(f"Error fetching concepts: {e}")
        # Return empty list on error instead of failing
        return ConceptsResponse(
            success=False,
            concepts=[],
            total=0,
            error=str(e)
        )

@app.get("/quizzes", response_model=QuizzesResponse)
async def get_quizzes():
    """Get all available quizzes"""
    quizzes = [
        {
            "id": "quiz_jac_basics",
            "title": "Jaclang Basics Quiz",
            "description": "Test your understanding of Jaclang fundamentals and Object-Spatial Programming",
            "questions": [
                {
                    "id": "q1",
                    "question": "What is the primary building block of a Jac program?",
                    "options": ["Class", "Node", "Function", "Module"],
                    "correct_answer": 1,
                    "explanation": "Nodes are the fundamental building blocks in Jaclang, representing entities with attributes and behaviors"
                },
                {
                    "id": "q2",
                    "question": "Which keyword is used to declare attributes in a Jac node?",
                    "options": ["attr", "has", "property", "field"],
                    "correct_answer": 1,
                    "explanation": "The 'has' keyword is used to declare attributes within a node definition"
                },
                {
                    "id": "q3",
                    "question": "What is the purpose of a walker in Jaclang?",
                    "options": ["To store data persistently", "To define user interfaces", "To traverse node graphs and perform actions", "To compile code to Python"],
                    "correct_answer": 2,
                    "explanation": "Walkers are autonomous agents that traverse the node graph and execute actions on nodes"
                }
            ],
            "difficulty": "beginner",
            "estimated_time": 5,
            "completed": False,
            "score": None
        },
        {
            "id": "quiz_oop",
            "title": "Object-Oriented Programming Quiz",
            "description": "Test your OOP knowledge",
            "questions": [
                {
                    "id": "q1",
                    "question": "What does 'OOP' stand for?",
                    "options": ["Object-Oriented Programming", "Object-Optional Programming", "Oriented Object Programming", "Object Oriented Process"],
                    "correct_answer": 0,
                    "explanation": "OOP stands for Object-Oriented Programming"
                }
            ],
            "difficulty": "intermediate",
            "estimated_time": 10,
            "completed": False,
            "score": None
        }
    ]
    
    return QuizzesResponse(
        success=True,
        quizzes=quizzes,
        total=len(quizzes)
    )

# =============================================================================
# Progress & Sessions
# =============================================================================

@app.post("/progress", response_model=ProgressResponse)
async def get_user_progress(request: UserProgressRequest):
    """Get user progress"""
    progress_data = {
        "progress": {
            "courses_completed": 3,
            "lessons_completed": 15,
            "total_study_time": 450,
            "current_streak": 5,
            "average_score": 85.5
        },
        "analytics": {
            "completion_rate": 60.0,
            "total_sessions": 10,
            "completed_sessions": 3,
            "in_progress_sessions": 7,
            "average_progress": 72.0
        },
        "learning_style": "visual",
        "skill_level": "intermediate",
        "recent_activity": [
            {"action": "Completed lesson", "item": "Variables and Data Types", "time": "2025-12-22T10:30:00Z"},
            {"action": "Started course", "item": "Data Structures", "time": "2025-12-22T09:15:00Z"}
        ]
    }
    
    return ProgressResponse(
        user_id=request.user_id,
        progress=progress_data["progress"],
        analytics=progress_data["analytics"],
        learning_style=progress_data["learning_style"],
        skill_level=progress_data["skill_level"],
        recent_activity=progress_data["recent_activity"]
    )

@app.post("/sessions/start", response_model=Dict[str, Any])
async def start_learning_session(request: SessionStartRequest):
    """Start a new learning session"""
    import datetime
    session_id = "session_" + request.user_id + "_" + request.module_id + "_" + datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    
    return {
        "success": True,
        "session_id": session_id,
        "user_id": request.user_id,
        "module_id": request.module_id,
        "status": "active",
        "message": "Learning session started"
    }

@app.post("/sessions/end", response_model=Dict[str, Any])
async def end_learning_session(request: SessionEndRequest):
    """End a learning session"""
    return {
        "success": True,
        "session_id": request.session_id,
        "progress": request.progress,
        "status": "completed",
        "message": "Learning session ended"
    }

# =============================================================================
# AI Endpoints
# =============================================================================

@app.post("/ai/generate", response_model=Dict[str, Any])
async def generate_ai_content(request: AIGenerateRequest):
    """Generate AI-powered learning content"""
    import datetime
    
    # Check if AI content generation is enabled
    if not app_config.is_ai_content_enabled():
        logger.warning("AI content generation attempt blocked (AI_CONTENT_ENABLED=false)")
        raise HTTPException(
            status_code=403,
            detail={
                "success": False,
                "error": "AI content generation is disabled",
                "message": "Please set AI_CONTENT_ENABLED=true in your .env file to enable this feature"
            }
        )
    
    return {
        "success": True,
        "concept_name": request.concept_name,
        "domain": request.domain,
        "difficulty": request.difficulty,
        "content": f"AI-generated content for {request.concept_name}. This lesson covers fundamental concepts and provides hands-on examples.",
        "related_concepts": request.related_concepts,
        "generated_at": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "ai_generator"
    }

@app.post("/ai/chat", response_model=Dict[str, Any])
async def chat_with_ai(request: ChatRequest):
    """Chat with the AI tutor"""
    import datetime
    
    # Check if AI chat is enabled
    if not app_config.is_ai_chat_enabled():
        logger.warning("AI chat attempt blocked (AI_CHAT_ENABLED=false)")
        raise HTTPException(
            status_code=403,
            detail={
                "success": False,
                "error": "AI chat is disabled",
                "message": "Please set AI_CHAT_ENABLED=true in your .env file to enable this feature"
            }
        )
    
    responses = [
        "That's a great question! Let me explain...",
        "I understand what you're asking. Here's my perspective...",
        "Based on your learning history, I'd recommend focusing on...",
        "Great thinking! This concept relates to...",
        "Let me break this down for you in simple terms..."
    ]
    
    response_text = responses[0] + "\n\nWould you like me to elaborate on any specific aspect of this topic?"
    
    return {
        "success": True,
        "response": response_text,
        "timestamp": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%SZ")
    }

# =============================================================================
# Gamification Endpoints
# =============================================================================

@app.post("/achievements", response_model=Dict[str, Any])
async def get_achievements(request: AchievementsRequest):
    """Get user achievements"""
    import datetime
    
    all_achievements = [
        {
            "id": "first_course",
            "name": "First Steps",
            "description": "Complete your first course",
            "icon": "target",
            "earned": True,
            "earned_at": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%SZ"),
            "requirement": "Complete 1 course",
            "category": "learning"
        },
        {
            "id": "course_master",
            "name": "Course Master",
            "description": "Complete 5 courses",
            "icon": "trophy",
            "earned": False,
            "earned_at": None,
            "requirement": "Complete 5 courses",
            "category": "learning"
        },
        {
            "id": "streak_week",
            "name": "Week Warrior",
            "description": "Maintain a 7-day learning streak",
            "icon": "fire",
            "earned": False,
            "earned_at": None,
            "requirement": "7-day learning streak",
            "category": "consistency"
        }
    ]
    
    return {
        "success": True,
        "achievements": all_achievements,
        "total": len(all_achievements),
        "earned_count": 1,
        "total_points": 100
    }

# =============================================================================
# Graph Database Endpoints
# =============================================================================

@app.get("/graph/concepts", response_model=GraphConceptsResponse)
async def get_graph_concepts():
    """Get concepts from Neo4j graph database"""
    manager = db_module.get_neo4j_manager()
    
    query = """
    MATCH (c:Concept)
    RETURN c.concept_id AS id, c.name AS name, c.display_name AS display_name,
           c.category AS category, c.difficulty_level AS difficulty_level,
           c.description AS description, c.estimated_duration AS duration,
           c.prerequisites_count AS prereq_count
    ORDER BY c.name
    """
    
    result = manager.execute_query(query, None)
    
    # Convert result to list of dicts
    concepts = []
    if result:
        for record in result:
            concepts.append({
                "id": record.get("id", ""),
                "name": record.get("name", ""),
                "display_name": record.get("display_name", ""),
                "category": record.get("category", ""),
                "difficulty": record.get("difficulty", ""),
                "description": record.get("description", ""),
                "duration": record.get("duration", 0),
                "prereq_count": record.get("prereq_count", 0)
            })
    
    return GraphConceptsResponse(
        success=True,
        concepts=concepts,
        count=len(concepts),
        source="graph_database"
    )

@app.get("/graph/paths", response_model=GraphPathsResponse)
async def get_graph_paths():
    """Get learning paths from Neo4j graph database"""
    manager = db_module.get_neo4j_manager()
    
    query = """
    MATCH (p:LearningPath)
    OPTIONAL MATCH (p)-[:PathContains]->(c:Concept)
    WITH p, count(c) AS concept_count
    RETURN p.path_id AS id, p.name AS name, p.title AS title, p.description AS description,
           p.difficulty AS difficulty, p.estimated_duration AS duration,
           p.concept_count AS total_concepts, concept_count
    ORDER BY p.name
    """
    
    result = manager.execute_query(query, None)
    
    # Convert result to list of dicts
    paths = []
    if result:
        for record in result:
            paths.append({
                "id": record.get("id", ""),
                "name": record.get("name", ""),
                "title": record.get("title", ""),
                "description": record.get("description", ""),
                "difficulty": record.get("difficulty", ""),
                "duration": record.get("duration", 0),
                "total_concepts": record.get("total_concepts", 0)
            })
    
    return GraphPathsResponse(
        success=True,
        paths=paths,
        count=len(paths),
        source="graph_database"
    )

@app.get("/graph/recommendations/{user_id}", response_model=GraphRecommendationsResponse)
async def get_graph_recommendations(user_id: str, limit: int = Query(default=5, le=20)):
    """Get personalized recommendations from Neo4j"""
    manager = db_module.get_neo4j_manager()
    
    query = """
    MATCH (u:User {user_id: toString($user_id)})
    MATCH (c:Concept)
    WHERE NOT (u)-[:Completed]->(c)
    OPTIONAL MATCH (c)-[:PREREQUISITE]->(prereq:Concept)
    WITH c, collect(DISTINCT prereq.concept_id) AS prereqs
    WHERE all(prereq IN prereqs WHERE (u)-[:Completed]->(:Concept {concept_id: prereq}))
    RETURN c.concept_id AS id, c.name AS name, c.display_name AS display_name,
           c.category AS category, c.difficulty_level AS difficulty_level,
           c.estimated_duration AS duration, size(prereqs) AS prereq_count
    LIMIT $limit
    """
    
    result = manager.execute_query(query, {"user_id": user_id, "limit": limit})
    
    # Convert result to list of dicts
    recommendations = []
    if result:
        for record in result:
            recommendations.append({
                "id": record.get("id", ""),
                "name": record.get("name", ""),
                "display_name": record.get("display_name", ""),
                "category": record.get("category", ""),
                "difficulty": record.get("difficulty", ""),
                "duration": record.get("duration", 0),
                "prereq_count": record.get("prereq_count", 0)
            })
    
    return GraphRecommendationsResponse(
        success=True,
        user_id=user_id,
        recommendations=recommendations,
        count=len(recommendations),
        algorithm="prerequisite_based"
    )

@app.get("/graph/stats", response_model=Dict[str, Any])
async def get_graph_stats():
    """Get graph database statistics"""
    manager = db_module.get_neo4j_manager()
    
    concept_count = manager.execute_query("MATCH (c:Concept) RETURN count(c) AS count", None)
    user_count = manager.execute_query("MATCH (u:User) RETURN count(u) AS count", None)
    path_count = manager.execute_query("MATCH (p:LearningPath) RETURN count(p) AS count", None)
    rel_count = manager.execute_query("MATCH ()-[r:PREREQUISITE]->() RETURN count(r) AS count", None)
    
    return {
        "success": True,
        "graph_stats": {
            "concepts": concept_count[0]['count'] if concept_count else 0,
            "users": user_count[0]['count'] if user_count else 0,
            "learning_paths": path_count[0]['count'] if path_count else 0,
            "prerequisite_relationships": rel_count[0]['count'] if rel_count else 0
        }
    }

# =============================================================================
# Database Health Endpoints
# =============================================================================

@app.get("/db/health", response_model=Dict[str, Any])
async def check_database_health():
    """Check database connections"""
    postgresql_status = _check_postgres()
    neo4j_status = _check_neo4j()

    return {
        "postgresql": postgresql_status == "connected",
        "neo4j": neo4j_status == "connected",
        "status": "healthy" if postgresql_status == "connected" else "degraded"
    }

# =============================================================================
# Walker API Proxy
# =============================================================================
# The frontend talks to the Jaclang walker API under /walker/*. The walker
# engine runs as a separate process on the same host, and this proxy forwards
# those requests so that a single public origin serves the whole application.
#
# The proxy route is registered last on purpose. FastAPI matches routes in
# registration order, so every explicit route above keeps priority and this
# catch-all only receives requests that nothing else claimed.

JAC_API_BASE_URL = os.getenv("JAC_API_BASE_URL", "http://127.0.0.1:8001").rstrip("/")

# Headers that must not be forwarded to the upstream engine.
HOP_BY_HOP_HEADERS = {"host", "content-length", "connection", "keep-alive"}

# Walkers that expose administrative data. The enforcement lives here rather
# than in each walker, because a walker that forgets its own check would
# otherwise publish administrative data to anonymous callers.
SUPER_ADMIN_WALKER_PREFIXES = ("admin_audit", "admin_cache", "moderation_")
ADMIN_WALKER_PREFIXES = ("admin_",)


# Resolved numeric user identifiers, keyed by the string form of the user id.
# The mapping is stable for the lifetime of an account, so the lookup only has
# to happen once per user per process.
_numeric_user_cache: Dict[str, Optional[int]] = {}


def _resolve_numeric_user_id(user_id: Any) -> Optional[int]:
    """
    Resolve a user identifier to the integer primary key of the users table.

    The schema stores the owner on almost every table as an integer column,
    while the token carries the string form of the user id. The stores expect
    the integer, so the mapping is resolved once and then cached.
    """
    if user_id is None:
        return None

    if isinstance(user_id, int):
        return user_id

    key = str(user_id)

    if key in _numeric_user_cache:
        return _numeric_user_cache[key]

    resolved = None
    try:
        record = auth_module.get_user_by_id(user_id=key)
        if record and record.get("id") is not None:
            resolved = int(record["id"])
    except Exception as error:
        logger.warning(f"Could not resolve the numeric user id for {key}: {error}")

    _numeric_user_cache[key] = resolved
    return resolved


def _resolve_walker_identity(request: Request) -> Optional[Dict[str, Any]]:
    """
    Resolve the authenticated identity of a walker request.

    The engine does not understand the application token, so the identity is
    resolved here and forwarded as reserved fields on the walker payload. The
    engine lifts them into the request context the walkers read.
    """
    header = request.headers.get("authorization", "")

    if not header.lower().startswith("bearer "):
        return None

    token = header[7:].strip()
    if not token:
        return None

    token_data = auth_module.validate_jwt_token(token)

    if not token_data.get("valid"):
        return None

    string_user_id = token_data.get("user_id")
    numeric_user_id = _resolve_numeric_user_id(string_user_id)

    return {
        "_jac_user_id": numeric_user_id if numeric_user_id is not None else string_user_id,
        "_jac_user_string_id": string_user_id,
        "_jac_username": token_data.get("username"),
        "_jac_email": token_data.get("email"),
        "_jac_admin_role": token_data.get("admin_role", "student"),
        "_jac_is_admin": bool(token_data.get("is_admin")),
    }


def _check_walker_scope(walker_path: str, identity: Optional[Dict[str, Any]]):
    """
    Enforce the administrative scope of a walker.

    Returns a rejection payload when the caller is not allowed to reach the
    walker, and None when the request may continue.
    """
    walker_name = walker_path.split("/")[0]

    if walker_name.startswith(SUPER_ADMIN_WALKER_PREFIXES):
        required_role = AdminRole.SUPER_ADMIN
    elif walker_name.startswith(ADMIN_WALKER_PREFIXES):
        required_role = AdminRole.ADMIN
    else:
        return None

    if identity is None:
        return {
            "success": False,
            "error": "Authentication required",
            "code": "UNAUTHORIZED",
        }

    role = identity.get("_jac_admin_role", AdminRole.STUDENT)

    if not AdminRole.has_permission(role, required_role):
        return {
            "success": False,
            "error": f"The '{walker_name}' walker requires the '{required_role}' role",
            "code": "FORBIDDEN",
        }

    return None


@app.api_route(
    "/walker/{walker_path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
)
async def proxy_walker_request(walker_path: str, request: Request):
    """Forward a walker API request to the Jaclang engine."""
    target = f"{JAC_API_BASE_URL}/walker/{walker_path}"

    identity = _resolve_walker_identity(request)

    rejection = _check_walker_scope(walker_path, identity)
    if rejection is not None:
        return JSONResponse(status_code=403, content=rejection)

    headers = {
        key: value
        for key, value in request.headers.items()
        if key.lower() not in HOP_BY_HOP_HEADERS
    }

    body = await request.body()

    if identity:
        try:
            payload = json.loads(body) if body else {}
        except ValueError:
            payload = None

        if isinstance(payload, dict):
            payload.update(identity)
            body = json.dumps(payload).encode("utf-8")

    try:
        import httpx

        async with httpx.AsyncClient(timeout=120) as client:
            upstream = await client.request(
                request.method,
                target,
                content=body,
                headers=headers,
                params=dict(request.query_params),
            )
    except Exception as error:
        logger.error(f"Walker API proxy request to {target} failed: {error}")
        raise HTTPException(
            status_code=502,
            detail="The walker API is unavailable. Please try again shortly.",
        ) from error

    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        media_type=upstream.headers.get("content-type", "application/json"),
    )


# =============================================================================
# Main Entry Point
# =============================================================================

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
