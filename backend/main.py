"""
Aarogya AI — Backend
AI-powered healthcare report analysis platform.
"""

from fastapi import FastAPI, UploadFile, File, HTTPException, Header, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

import os
import re
import json
import time
import uuid
import gc
import shutil
import secrets
import hashlib
import logging
import ipaddress
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from typing import Optional
from urllib.parse import urlparse

import bcrypt
import jwt
import pdfplumber

from dotenv import load_dotenv

try:
    from backend.database import (
        DBConnection,
        init_db,
        is_postgres,
        is_production_mode,
        assert_production_database_configured,
    )
    from backend.email_service import (
        send_password_reset_email,
        get_email_provider_status,
    )
except ImportError:
    from database import (
        DBConnection,
        init_db,
        is_postgres,
        is_production_mode,
        assert_production_database_configured,
    )
    from email_service import (
        send_password_reset_email,
        get_email_provider_status,
    )

# =====================================================
# LOAD ENVIRONMENT VARIABLES
# =====================================================

for _env_path in [
    os.path.join(os.path.dirname(__file__), ".env"),
    os.path.join(os.path.dirname(__file__), "..", ".env"),
    ".env",
]:
    if os.path.isfile(_env_path):
        load_dotenv(_env_path)

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
JWT_SECRET = os.getenv("JWT_SECRET", "aarogya-secret-key-change-in-production")
PORT = int(os.getenv("PORT", "8000"))
ENVIRONMENT = os.getenv("ENVIRONMENT", "development").lower()
EASYOCR_ENABLED = os.getenv("EASYOCR_ENABLED", "false").lower() == "true"

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("aarogya")

if not GEMINI_API_KEY:
    logger.warning("GEMINI_API_KEY not found. AI features will not work.")

if is_production_mode():
    assert_production_database_configured()
    if JWT_SECRET == "aarogya-secret-key-change-in-production":
        raise RuntimeError(
            "Production mode requires a strong JWT_SECRET environment variable."
        )

# Lazy-loaded AI and optional OCR singletons
_gemini_model = None
_easyocr_reader = None


def get_gemini_model():
    """Lazy-load Gemini model to reduce startup memory."""
    global _gemini_model
    if _gemini_model is None:
        import google.generativeai as genai
        genai.configure(api_key=GEMINI_API_KEY)
        _gemini_model = genai.GenerativeModel("gemini-2.5-flash")
    return _gemini_model


# =====================================================
# FASTAPI APP & CORS
# =====================================================

app = FastAPI(title="Aarogya AI", version="2.1.0")

raw_origins = os.getenv("ALLOWED_ORIGINS", "")
allowed_origins = [o.strip().rstrip("/") for o in raw_origins.split(",") if o.strip()]

if allowed_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )
else:
    # Allow Vercel preview/prod domains and local dev without wildcard+credentials spec violation
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    """Enforce strict Referrer-Policy and disable caching on sensitive auth/reset routes."""
    response = await call_next(request)
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    path = request.url.path.lower()
    if any(
        p in path
        for p in (
            "/reset-password",
            "/forgot-password",
            "/login",
            "/signup",
        )
    ):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
        response.headers["Pragma"] = "no-cache"
    return response

# =====================================================
# CONFIGURATION
# =====================================================

UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), "uploads")
DB_PATH = os.path.join(os.path.dirname(__file__), "aarogya.db")
FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend")
MAX_FILE_SIZE_MB = 10
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg"}
EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")

os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# Initialize database schema
init_db(DB_PATH)


def get_db() -> DBConnection:
    return DBConnection(DB_PATH)


# =====================================================
# PYDANTIC MODELS
# =====================================================

class SignupRequest(BaseModel):
    full_name: str
    email: str
    password: str


class LoginRequest(BaseModel):
    email: str
    password: str


class ChatRequest(BaseModel):
    question: str
    report_id: Optional[int] = None


class TranslateRequest(BaseModel):
    text: str
    language: str


class TranslateReportRequest(BaseModel):
    analysis: dict
    language: str


class ForgotPasswordRequest(BaseModel):
    email: str


class ValidateResetTokenRequest(BaseModel):
    token: str


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str
    confirm_password: str


# =====================================================
# RATE LIMITER & TOKEN HELPERS
# =====================================================
# NOTE: _rate_limit_buckets is process-local in-memory state. It is NOT
# distributed across multiple workers or container instances and resets
# whenever the service restarts or spins down on Render Free.

RESET_TOKEN_EXPIRE_MINUTES = 20
RATE_LIMIT_WINDOW_SECONDS = 900
RATE_LIMIT_MAX_BUCKETS = 5000
FIXED_PRODUCTION_FRONTEND_URL = "https://aarogya-ai-mu.vercel.app"
FIXED_DEV_FRONTEND_URL = "http://127.0.0.1:8000"
ALLOWED_DEV_LOCAL_PORTS = {None, 3000, 5173, 5500, 8000, 8080}
_rate_limit_buckets: dict[str, list[float]] = defaultdict(list)
_last_rate_limit_cleanup: float = 0.0


def _get_client_ip(request: Request) -> str:
    """
    Determine client IP safely without blindly trusting X-Forwarded-For.
    Only honors X-Forwarded-For when TRUST_PROXY_HEADERS=true (and peer matches
    TRUSTED_PROXY_IPS if configured), taking the rightmost valid IP appended
    by the trusted proxy rather than the client-controlled leftmost value.
    """
    peer_ip = request.client.host if request.client and request.client.host else "unknown"
    trust_proxy = os.getenv("TRUST_PROXY_HEADERS", "false").strip().lower() == "true"
    if not trust_proxy:
        return peer_ip

    trusted_proxies_raw = os.getenv("TRUSTED_PROXY_IPS", "").strip()
    if trusted_proxies_raw:
        trusted_proxies = {ip.strip() for ip in trusted_proxies_raw.split(",") if ip.strip()}
        if peer_ip not in trusted_proxies:
            return peer_ip

    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        candidates = [part.strip() for part in forwarded.split(",") if part.strip()]
        if candidates:
            rightmost = candidates[-1]
            try:
                ipaddress.ip_address(rightmost)
                return rightmost
            except ValueError:
                pass
    return peer_ip


def _prune_rate_limit_buckets(now: float) -> None:
    """Remove expired timestamps and empty/excess buckets to keep memory bounded."""
    global _last_rate_limit_cleanup
    stale_cutoff = now - RATE_LIMIT_WINDOW_SECONDS
    expired_keys = []
    for key, timestamps in list(_rate_limit_buckets.items()):
        fresh = [ts for ts in timestamps if ts > stale_cutoff]
        if fresh:
            _rate_limit_buckets[key] = fresh
        else:
            expired_keys.append(key)
    for key in expired_keys:
        _rate_limit_buckets.pop(key, None)

    # If still at/over capacity with active buckets, evict down to 80% in one pass
    # so subsequent requests do not trigger full-table scans on every call.
    if len(_rate_limit_buckets) >= RATE_LIMIT_MAX_BUCKETS:
        target_size = max(1, int(RATE_LIMIT_MAX_BUCKETS * 0.8))
        overflow = len(_rate_limit_buckets) - target_size + 1
        oldest_keys = sorted(
            _rate_limit_buckets.keys(),
            key=lambda k: max(_rate_limit_buckets[k]) if _rate_limit_buckets[k] else 0.0,
        )[:overflow]
        for key in oldest_keys:
            _rate_limit_buckets.pop(key, None)

    _last_rate_limit_cleanup = now


def _check_rate_limit(bucket_key: str, max_requests: int, window_seconds: int) -> None:
    """
    Sliding-window in-memory rate limit check (per-process, non-distributed;
    resets on server restart/sleep). Prunes on cleanup interval or when adding
    a new bucket at capacity.
    """
    now = time.time()
    is_new_bucket = bucket_key not in _rate_limit_buckets
    if (
        now - _last_rate_limit_cleanup >= RATE_LIMIT_WINDOW_SECONDS
        or (is_new_bucket and len(_rate_limit_buckets) >= RATE_LIMIT_MAX_BUCKETS)
    ):
        _prune_rate_limit_buckets(now)

    cutoff = now - window_seconds
    recent = [ts for ts in _rate_limit_buckets.get(bucket_key, []) if ts > cutoff]
    if len(recent) >= max_requests:
        _rate_limit_buckets[bucket_key] = recent
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Please wait a few minutes and try again.",
        )
    recent.append(now)
    _rate_limit_buckets[bucket_key] = recent


def _hash_reset_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _parse_utc_timestamp(value) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        cleaned = value.strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(cleaned)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return None


def _resolve_frontend_url() -> str:
    """
    Resolve frontend base URL strictly from validated FRONTEND_URL env var or
    fixed fallback. Rejects credentials, unexpected ports, paths, query strings,
    fragments, or non-allowlisted origins; never reads incoming request headers.
    """
    production = is_production_mode()
    fallback = FIXED_PRODUCTION_FRONTEND_URL if production else FIXED_DEV_FRONTEND_URL
    configured = os.getenv("FRONTEND_URL", "").strip()
    if not configured:
        return fallback

    if any(ch.isspace() or ch == "\\" or ord(ch) < 32 for ch in configured) or "@" in configured:
        logger.error("Rejected unsafe FRONTEND_URL characters; using fixed fallback URL.")
        return fallback

    parsed = urlparse(configured)
    if (
        parsed.username is not None
        or parsed.password is not None
        or parsed.params
        or parsed.query
        or parsed.fragment
        or parsed.path not in ("", "/")
    ):
        logger.error("Rejected invalid FRONTEND_URL components; using fixed fallback URL.")
        return fallback

    try:
        port = parsed.port
    except ValueError:
        logger.error("Rejected invalid FRONTEND_URL port; using fixed fallback URL.")
        return fallback

    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()

    if scheme == "https" and host == "aarogya-ai-mu.vercel.app" and port in (None, 443):
        return FIXED_PRODUCTION_FRONTEND_URL

    if not production and scheme == "http" and host in {"127.0.0.1", "localhost"} and port in ALLOWED_DEV_LOCAL_PORTS:
        return f"http://{host}:{port}" if port is not None else f"http://{host}"

    logger.error("Rejected disallowed FRONTEND_URL origin; using fixed fallback URL.")
    return fallback


# =====================================================
# PASSWORD FUNCTIONS
# =====================================================

def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


# =====================================================
# JWT FUNCTIONS
# =====================================================

def create_access_token(user_id: int, token_version: int = 0) -> str:
    payload = {
        "sub": str(user_id),
        "tv": int(token_version),
        "iat": int(time.time()),
        "exp": int(time.time()) + 60 * 60 * 8,
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def get_current_user(authorization: str = Header(None)) -> dict:
    """Validate JWT and return current user dict."""
    if authorization is None:
        raise HTTPException(status_code=401, detail="Login required")

    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Invalid token format")

    token = authorization.split(" ", 1)[1].strip()

    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
        user_id = int(payload["sub"])
        token_version = int(payload.get("tv", 0))
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Session expired. Please login again.")
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")

    conn = get_db()
    try:
        user = conn.fetchone(
            "SELECT id, full_name, email, COALESCE(token_version, 0) AS token_version FROM users WHERE id = ?",
            (user_id,),
        )
    finally:
        conn.close()

    if not user:
        raise HTTPException(status_code=401, detail="User not found")

    if int(user.get("token_version", 0)) != token_version:
        raise HTTPException(status_code=401, detail="Session expired. Please login again.")

    return user


# =====================================================
# FILE VALIDATION & TEXT EXTRACTION (Memory-Optimized)
# =====================================================

def validate_file_content(content: bytes, extension: str) -> None:
    """Validate file magic bytes and image integrity to prevent spoofed uploads."""
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    if extension == ".pdf":
        if not content[:1024].lstrip().startswith(b"%PDF"):
            raise HTTPException(status_code=400, detail="Invalid or corrupted PDF file.")
    elif extension in {".png", ".jpg", ".jpeg"}:
        from PIL import Image
        import io
        try:
            with Image.open(io.BytesIO(content)) as img:
                img.verify()
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid or corrupted image file.")


def extract_text_from_pdf(file_path: str) -> str:
    """Extract selectable text from PDF using pdfplumber."""
    text = ""
    try:
        with pdfplumber.open(file_path) as pdf:
            for page in pdf.pages[:15]:
                page_text = page.extract_text()
                if page_text:
                    text += page_text + "\n"
    except Exception as e:
        logger.error(f"PDF extraction error: {type(e).__name__}")
    return text


def extract_text_from_image(file_path: str) -> str:
    """
    Memory-optimized OCR pipeline:
    1. pytesseract (if system tesseract binary is available)
    2. Optional lazy EasyOCR (only when EASYOCR_ENABLED=true on >=2GB instances)
    3. Gemini Vision OCR (zero local ML RAM footprint — ideal for 512MB free tier)
    """
    # Strategy 1: pytesseract
    try:
        import pytesseract
        from PIL import Image
        with Image.open(file_path) as img:
            text = pytesseract.image_to_string(img, lang="eng")
        if text.strip():
            return text
    except ImportError:
        pass
    except Exception:
        pass

    # Strategy 2: Optional lazy EasyOCR (disabled by default for 512MB Render Free)
    if EASYOCR_ENABLED:
        global _easyocr_reader
        try:
            if _easyocr_reader is None:
                import easyocr
                _easyocr_reader = easyocr.Reader(["en"], gpu=False)
            result = _easyocr_reader.readtext(file_path, detail=0)
            extracted = "\n".join(str(line) for line in result if str(line).strip())
            if extracted.strip():
                return extracted
        except Exception as e:
            logger.warning(f"EasyOCR fallback skipped: {type(e).__name__}")

    # Strategy 3: Gemini Vision OCR (lightweight & accurate)
    if GEMINI_API_KEY:
        try:
            from PIL import Image
            with Image.open(file_path) as img:
                model = get_gemini_model()
                response = model.generate_content(
                    [
                        "Extract ALL text from this medical report image. "
                        "Return ONLY the extracted text, preserving layout where possible. "
                        "Include all numbers, units, reference ranges, dates, and medical terms accurately.",
                        img,
                    ],
                    generation_config={"temperature": 0.1},
                )
            return (response.text or "").strip()
        except Exception as e:
            logger.error(f"Gemini Vision OCR error: {type(e).__name__}")

    return ""


def extract_text(file_path: str) -> str:
    """Extract text from PDF or image report."""
    ext = os.path.splitext(file_path)[1].lower()

    if ext == ".pdf":
        text = extract_text_from_pdf(file_path)
        if not text.strip():
            logger.info("Digital PDF text empty; attempting scanned PDF page rasterization.")
            try:
                import pypdfium2 as pdfium
                pdf_doc = pdfium.PdfDocument(file_path)
                try:
                    for page_idx in range(min(len(pdf_doc), 5)):
                        page = pdf_doc[page_idx]
                        pil_image = page.render(scale=1.5).to_pil()
                        temp_img = f"{file_path}_page{page_idx}.png"
                        try:
                            pil_image.save(temp_img)
                            pil_image.close()
                            page_text = extract_text_from_image(temp_img)
                            if page_text:
                                text += page_text + "\n"
                        finally:
                            if os.path.exists(temp_img):
                                try:
                                    os.remove(temp_img)
                                except OSError:
                                    pass
                finally:
                    pdf_doc.close()
            except Exception as e:
                logger.warning(f"Scanned PDF rasterization error: {type(e).__name__}")
        return text

    if ext in {".png", ".jpg", ".jpeg"}:
        return extract_text_from_image(file_path)

    return ""


# =====================================================
# AI ANALYSIS HELPERS
# =====================================================

def _extract_json_object(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```json"):
        cleaned = cleaned.replace("```json", "", 1).strip()
    elif cleaned.startswith("```"):
        cleaned = cleaned.replace("```", "", 1).strip()
    if cleaned.endswith("```"):
        cleaned = cleaned[:-3].strip()

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        return cleaned[start : end + 1]
    return cleaned


def _build_fallback_analysis(report_text: str, filename: str) -> dict:
    text_lower = (report_text or "").lower()
    concerning = any(
        term in text_lower
        for term in [
            "high", "elevated", "abnormal", "critical", "positive",
            "tumor", "cancer", "infection", "severe", "deficiency", "acute", "low",
        ]
    )
    return {
        "report_type": "Medical Report",
        "health_score": 68 if concerning else 80,
        "risk_level": "High" if concerning else "Moderate",
        "summary": [
            "Your report was received and processed successfully.",
            "Important findings should be reviewed by a qualified healthcare professional.",
            "Please consult your doctor for a detailed medical interpretation.",
        ],
        "parameters": [{"name": "Key Findings", "status": "Review Required"}],
        "recommendations": [
            "Discuss the report with your healthcare professional.",
            "Follow any prescribed treatment or monitoring plan.",
            "Schedule a follow-up if symptoms persist.",
        ],
        "disclaimer": (
            "This AI analysis is for educational and informational purposes only. "
            "It is not a medical diagnosis. Please consult a qualified healthcare professional."
        ),
    }


def _normalize_analysis(raw: dict, report_text: str, filename: str) -> dict:
    if not isinstance(raw, dict):
        return _build_fallback_analysis(report_text, filename)

    report_type = str(raw.get("report_type") or "Medical Report").strip() or "Medical Report"

    try:
        health_score = int(raw.get("health_score"))
    except (TypeError, ValueError):
        health_score = 75
    health_score = max(0, min(100, health_score))

    risk_level = str(raw.get("risk_level") or "Moderate").strip().capitalize()
    if risk_level not in ["Low", "Moderate", "High"]:
        risk_level = "Moderate"

    summary = raw.get("summary")
    if not isinstance(summary, list) or not summary:
        summary = [
            "Your report has been analyzed.",
            "Review the findings with your healthcare provider.",
            "Follow up as recommended.",
        ]
    summary = [str(s).strip() for s in summary if str(s).strip()][:5]

    parameters = raw.get("parameters")
    cleaned_params = []
    if isinstance(parameters, list):
        for item in parameters[:10]:
            if isinstance(item, dict):
                name = str(item.get("name") or "Finding").strip()
                status = str(item.get("status") or "Reviewed").strip()
                if name and status:
                    cleaned_params.append({"name": name, "status": status})
    if not cleaned_params:
        cleaned_params = [{"name": "Key Findings", "status": "Review Required"}]

    recommendations = raw.get("recommendations")
    if not isinstance(recommendations, list) or not recommendations:
        recommendations = [
            "Discuss the report with your healthcare professional.",
            "Follow any prescribed treatment plan.",
            "Schedule a follow-up if symptoms continue.",
        ]
    recommendations = [str(r).strip() for r in recommendations if str(r).strip()][:5]

    return {
        "report_type": report_type,
        "health_score": health_score,
        "risk_level": risk_level,
        "summary": summary,
        "parameters": cleaned_params,
        "recommendations": recommendations,
        "disclaimer": (
            "This AI analysis is for educational and informational purposes only. "
            "It is not a medical diagnosis. Please consult a qualified healthcare professional."
        ),
    }


def _friendly_ai_error(err: Exception) -> str:
    msg = str(err).lower()
    if "429" in msg or "quota" in msg or "resource_exhausted" in msg or "rate" in msg:
        return "AI service quota temporarily reached. Please wait a minute and try again."
    if "timeout" in msg or "deadline" in msg:
        return "AI request timed out. Please try again."
    return "AI service is temporarily unavailable. Please try again."


def analyze_report(report_text: str, filename: str) -> dict:
    """Analyze medical report text using Gemini AI."""
    if not GEMINI_API_KEY:
        return _build_fallback_analysis(report_text, filename)

    max_chars = 15000
    truncated_text = report_text[:max_chars] if len(report_text) > max_chars else report_text

    prompt = f"""You are Aarogya AI, a strict medical report analyzer.

Analyze the uploaded medical report using ONLY the information explicitly present in the report.
Do NOT invent findings, values, diagnoses, or patient history.

Return ONLY valid JSON in this exact structure:

{{
  "report_type": "",
  "health_score": 0,
  "risk_level": "Low",
  "summary": ["", "", ""],
  "parameters": [{{"name": "", "status": ""}}],
  "recommendations": ["", "", ""]
}}

Rules:
1. Detect the report type correctly.
2. Health score: integer 0-100 based ONLY on findings in the report.
3. Risk level: Low, Moderate, or High.
4. Generate 3-5 AI Summary points.
5. Write summaries for an ordinary patient, not a doctor.
6. Explain as if talking to a 15-year-old student.
7. Never use difficult medical words without immediately explaining them in brackets.
8. Keep each summary point concise (1-2 sentences maximum).
9. Extract key measured parameters with their exact values/units and status (e.g. "148 mg/dL (High)").
10. Never invent diseases or findings not in the report.
11. Return ONLY valid JSON.

Filename: {filename}

Report Text:
{truncated_text}"""

    try:
        model = get_gemini_model()
        try:
            response = model.generate_content(
                prompt,
                generation_config={
                    "temperature": 0.1,
                    "response_mime_type": "application/json",
                },
            )
            raw_text = response.text.strip()
        except Exception:
            response = model.generate_content(prompt)
            raw_text = response.text.strip()

        raw_text = _extract_json_object(raw_text)
        analysis = json.loads(raw_text)
        return _normalize_analysis(analysis, report_text, filename)
    except Exception as e:
        logger.error(f"Gemini analysis error: {type(e).__name__}")
        return _build_fallback_analysis(report_text, filename)


# =====================================================
# ROUTES: AUTH
# =====================================================

@app.post("/signup")
async def signup(user: SignupRequest):
    full_name = user.full_name.strip()
    email = user.email.strip().lower()
    password = user.password.strip()

    if not full_name or not email or not password:
        raise HTTPException(status_code=400, detail="All fields are required")

    if not EMAIL_REGEX.match(email):
        raise HTTPException(status_code=400, detail="Please enter a valid email address")

    if len(password) < 8:
        raise HTTPException(status_code=400, detail="Password must contain at least 8 characters")

    if len(password.encode("utf-8")) > 72:
        raise HTTPException(status_code=400, detail="Password must not exceed 72 bytes")

    conn = get_db()
    try:
        existing = conn.fetchone("SELECT id FROM users WHERE email = ?", (email,))
        if existing:
            raise HTTPException(status_code=409, detail="Email already registered")

        password_hash = hash_password(password)
        user_id = conn.insert_returning_id(
            "INSERT INTO users (full_name, email, password_hash) VALUES (?, ?, ?)",
            (full_name, email, password_hash),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "status": "success",
        "message": "Signup successful",
        "user": {
            "id": user_id,
            "full_name": full_name,
            "email": email,
        },
    }


@app.post("/login")
async def login(user: LoginRequest):
    email = user.email.strip().lower()
    password = user.password.strip()

    if not email or not password:
        raise HTTPException(status_code=400, detail="Email and password are required")

    conn = get_db()
    try:
        row = conn.fetchone(
            "SELECT id, full_name, email, password_hash, COALESCE(token_version, 0) AS token_version FROM users WHERE email = ?",
            (email,),
        )
    finally:
        conn.close()

    if not row or not verify_password(password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    token = create_access_token(row["id"], row["token_version"])

    return {
        "status": "success",
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": row["id"],
            "full_name": row["full_name"],
            "email": row["email"],
        },
    }


@app.post("/forgot-password")
async def forgot_password(payload: ForgotPasswordRequest, request: Request):
    """
    Generate a single-use cryptographic reset token (stored hashed) and send email.
    Always returns a generic response to prevent email enumeration.
    """
    client_ip = _get_client_ip(request)
    _check_rate_limit(f"fp_ip:{client_ip}", max_requests=10, window_seconds=900)

    email = payload.email.strip().lower()
    if not email or not EMAIL_REGEX.match(email):
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")

    _check_rate_limit(f"fp_email:{email}", max_requests=4, window_seconds=900)

    generic_response = {
        "status": "success",
        "message": "If an account with that email exists, a password reset link has been sent.",
    }

    email_status = get_email_provider_status()
    if not email_status.get("configured"):
        logger.warning("Forgot password requested while email delivery is unconfigured.")
        raise HTTPException(
            status_code=503,
            detail="Password reset email service is not configured right now. Please try again later.",
        )

    conn = get_db()
    user = None
    raw_token = None
    token_hash = None
    try:
        user = conn.fetchone("SELECT id, full_name, email FROM users WHERE email = ?", (email,))
        if user:
            raw_token = secrets.token_urlsafe(32)
            token_hash = _hash_reset_token(raw_token)
            now_utc = datetime.now(timezone.utc)
            expires_utc = now_utc + timedelta(minutes=RESET_TOKEN_EXPIRE_MINUTES)
            now_val = now_utc if conn.postgres else now_utc.isoformat()
            exp_val = expires_utc if conn.postgres else expires_utc.isoformat()

            # Invalidate any earlier unused reset tokens for this user
            conn.execute(
                "UPDATE password_reset_tokens SET used_at = ? WHERE user_id = ? AND used_at IS NULL",
                (now_val, user["id"]),
            )
            conn.execute(
                "INSERT INTO password_reset_tokens (user_id, token_hash, expires_at) VALUES (?, ?, ?)",
                (user["id"], token_hash, exp_val),
            )
            conn.commit()
    except Exception as e:
        conn.rollback()
        logger.error(f"Forgot password database error: {type(e).__name__}")
        raise HTTPException(status_code=500, detail="Unable to process request right now.")
    finally:
        conn.close()

    if user and raw_token:
        frontend_base = _resolve_frontend_url()
        # Put the reset token in the URL fragment so browsers never transmit it in HTTP requests or Referer headers
        reset_url = f"{frontend_base}/reset-password.html#token={raw_token}"
        email_result = send_password_reset_email(
            recipient_email=user["email"],
            full_name=user["full_name"],
            reset_url=reset_url,
            expire_minutes=RESET_TOKEN_EXPIRE_MINUTES,
        )
        if not email_result.get("sent"):
            # Revoke undelivered token and still return the same generic response
            # so registered and unregistered emails cannot be distinguished.
            revoke_conn = get_db()
            try:
                now_revoke = datetime.now(timezone.utc)
                revoke_val = now_revoke if revoke_conn.postgres else now_revoke.isoformat()
                revoke_conn.execute(
                    "UPDATE password_reset_tokens SET used_at = ? WHERE token_hash = ? AND used_at IS NULL",
                    (revoke_val, token_hash),
                )
                revoke_conn.commit()
            except Exception as revoke_err:
                revoke_conn.rollback()
                logger.error(f"Failed to revoke undelivered reset token: {type(revoke_err).__name__}")
            finally:
                revoke_conn.close()
            logger.error("Password reset email delivery failed; reset token revoked without exposing account state.")

    return generic_response


@app.post("/reset-password/validate")
async def validate_reset_token(payload: ValidateResetTokenRequest, request: Request):
    """Validate a reset token via POST body (never URL query params) so secrets are not logged."""
    client_ip = _get_client_ip(request)
    _check_rate_limit(f"rp_val_ip:{client_ip}", max_requests=20, window_seconds=900)

    cleaned = (payload.token or "").strip()
    if len(cleaned) < 16:
        raise HTTPException(status_code=400, detail="Invalid or expired reset link.")

    token_hash = _hash_reset_token(cleaned)
    conn = get_db()
    try:
        row = conn.fetchone(
            "SELECT id, expires_at, used_at FROM password_reset_tokens WHERE token_hash = ?",
            (token_hash,),
        )
    finally:
        conn.close()

    if not row or row.get("used_at") is not None:
        raise HTTPException(status_code=400, detail="Invalid or expired reset link.")

    expires_at = _parse_utc_timestamp(row.get("expires_at"))
    if not expires_at or expires_at <= datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Invalid or expired reset link.")

    return {"status": "success", "valid": True}


@app.post("/reset-password")
async def reset_password(payload: ResetPasswordRequest, request: Request):
    """Validate reset token, update password hash, invalidate token and active JWT sessions."""
    client_ip = _get_client_ip(request)
    _check_rate_limit(f"rp_ip:{client_ip}", max_requests=15, window_seconds=900)

    raw_token = (payload.token or "").strip()
    new_password = payload.new_password or ""

    if len(raw_token) < 16:
        raise HTTPException(status_code=400, detail="Invalid or expired reset link.")

    if not new_password or new_password != new_password.strip():
        raise HTTPException(
            status_code=400,
            detail="Password must not start or end with whitespace.",
        )

    if len(new_password) < 8:
        raise HTTPException(status_code=400, detail="Password must contain at least 8 characters.")

    if len(new_password.encode("utf-8")) > 72:
        raise HTTPException(status_code=400, detail="Password must not exceed 72 bytes.")

    if not payload.confirm_password or new_password != payload.confirm_password:
        raise HTTPException(status_code=400, detail="Passwords do not match.")

    token_hash = _hash_reset_token(raw_token)
    now_utc = datetime.now(timezone.utc)

    conn = get_db()
    try:
        row = conn.fetchone(
            "SELECT id, user_id, expires_at, used_at FROM password_reset_tokens WHERE token_hash = ?",
            (token_hash,),
        )
        if not row or row.get("used_at") is not None:
            raise HTTPException(status_code=400, detail="Invalid or expired reset link.")

        expires_at = _parse_utc_timestamp(row.get("expires_at"))
        if not expires_at or expires_at <= now_utc:
            raise HTTPException(status_code=400, detail="Invalid or expired reset link.")

        now_val = now_utc if conn.postgres else now_utc.isoformat()
        cur = conn.execute(
            "UPDATE password_reset_tokens SET used_at = ? WHERE id = ? AND used_at IS NULL",
            (now_val, row["id"]),
        )
        if cur.rowcount != 1:
            conn.rollback()
            raise HTTPException(status_code=400, detail="Invalid or expired reset link.")
        cur.close()

        new_hash = hash_password(new_password)
        conn.execute(
            "UPDATE users SET password_hash = ?, token_version = COALESCE(token_version, 0) + 1 WHERE id = ?",
            (new_hash, row["user_id"]),
        )
        conn.commit()
    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        logger.error(f"Reset password error: {type(e).__name__}")
        raise HTTPException(status_code=500, detail="Unable to reset password right now.")
    finally:
        conn.close()

    return {
        "status": "success",
        "message": "Your password has been reset successfully. Please log in with your new password.",
    }


# =====================================================
# ROUTES: UPLOAD & ANALYZE
# =====================================================

@app.post("/upload")
async def upload_report(
    file: UploadFile = File(...),
    authorization: str = Header(None),
):
    """Upload, extract text, and analyze a medical report."""
    current_user = get_current_user(authorization)

    raw_name = os.path.basename(file.filename or "report")
    extension = os.path.splitext(raw_name)[1].lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Only PDF, PNG, JPG and JPEG files are supported.",
        )

    # Read up to MAX_FILE_SIZE_BYTES + 1 to enforce size limit safely
    content = await file.read(MAX_FILE_SIZE_BYTES + 1)
    if len(content) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=400,
            detail=f"File size exceeds {MAX_FILE_SIZE_MB}MB limit.",
        )

    validate_file_content(content, extension)

    safe_filename = f"{uuid.uuid4().hex}{extension}"
    filepath = os.path.join(UPLOAD_FOLDER, safe_filename)

    try:
        with open(filepath, "wb") as buffer:
            buffer.write(content)

        del content
        gc.collect()

        extracted_text = extract_text(filepath)

        if not extracted_text.strip():
            raise HTTPException(
                status_code=422,
                detail="No readable text found in the uploaded report. Please try a clearer image or text-based PDF.",
            )

        analysis = analyze_report(extracted_text, raw_name)

        conn = get_db()
        try:
            report_id = conn.insert_returning_id(
                "INSERT INTO reports (user_id, filename, original_text, analysis_json) VALUES (?, ?, ?, ?)",
                (current_user["id"], raw_name, extracted_text, json.dumps(analysis)),
            )
            conn.commit()
        finally:
            conn.close()

        return {
            "status": "success",
            "message": "Report analyzed successfully.",
            "report_id": report_id,
            "user": {
                "id": current_user["id"],
                "name": current_user["full_name"],
            },
            "filename": raw_name,
            "ocr_text": extracted_text,
            "analysis": analysis,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Upload processing error: {type(e).__name__}")
        raise HTTPException(status_code=500, detail="Failed to process the report. Please try again.")
    finally:
        if os.path.exists(filepath):
            try:
                os.remove(filepath)
            except OSError:
                pass


# =====================================================
# ROUTES: REPORT HISTORY & MANAGEMENT (USER-ISOLATED)
# =====================================================

def _format_timestamp(value) -> str:
    if value is None:
        return ""
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _serialize_report_summary(row: dict) -> dict:
    analysis = {}
    if row.get("analysis_json"):
        try:
            analysis = json.loads(row["analysis_json"])
        except json.JSONDecodeError:
            analysis = {}

    return {
        "id": row["id"],
        "filename": row["filename"],
        "report_type": analysis.get("report_type", "Medical Report"),
        "health_score": analysis.get("health_score"),
        "risk_level": analysis.get("risk_level", "Moderate"),
        "created_at": _format_timestamp(row.get("created_at")),
    }


@app.get("/reports")
async def list_reports(authorization: str = Header(None)):
    """List all uploaded reports belonging to the authenticated user."""
    current_user = get_current_user(authorization)

    conn = get_db()
    try:
        rows = conn.fetchall(
            "SELECT id, filename, analysis_json, created_at FROM reports WHERE user_id = ? ORDER BY created_at DESC, id DESC LIMIT 50",
            (current_user["id"],),
        )
    finally:
        conn.close()

    return {
        "status": "success",
        "reports": [_serialize_report_summary(r) for r in rows],
    }


@app.get("/reports/{report_id}")
async def get_report_detail(report_id: int, authorization: str = Header(None)):
    """Retrieve a specific report only if owned by the authenticated user."""
    current_user = get_current_user(authorization)

    conn = get_db()
    try:
        row = conn.fetchone(
            "SELECT id, filename, analysis_json, created_at FROM reports WHERE id = ? AND user_id = ?",
            (report_id, current_user["id"]),
        )
    finally:
        conn.close()

    if not row:
        raise HTTPException(status_code=404, detail="Report not found")

    try:
        analysis = json.loads(row["analysis_json"]) if row.get("analysis_json") else None
    except json.JSONDecodeError:
        analysis = None

    return {
        "status": "success",
        "report": {
            "id": row["id"],
            "filename": row["filename"],
            "analysis": analysis,
            "analyzed_at": _format_timestamp(row.get("created_at")),
        },
    }


@app.delete("/reports/{report_id}")
async def delete_report(report_id: int, authorization: str = Header(None)):
    """Delete a specific report only if owned by the authenticated user."""
    current_user = get_current_user(authorization)

    conn = get_db()
    try:
        existing = conn.fetchone(
            "SELECT id FROM reports WHERE id = ? AND user_id = ?",
            (report_id, current_user["id"]),
        )
        if not existing:
            raise HTTPException(status_code=404, detail="Report not found")

        conn.execute(
            "DELETE FROM reports WHERE id = ? AND user_id = ?",
            (report_id, current_user["id"]),
        )
        conn.commit()
    finally:
        conn.close()

    return {"status": "success", "message": "Report deleted successfully."}


# =====================================================
# ROUTES: AI CHAT
# =====================================================

@app.post("/chat")
async def chat_with_ai(
    chat: ChatRequest,
    authorization: str = Header(None),
):
    """AI chatbot using the user's selected or latest report as context."""
    current_user = get_current_user(authorization)

    if not chat.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    if not GEMINI_API_KEY:
        return {"status": "error", "answer": "AI service is not configured."}

    conn = get_db()
    try:
        if chat.report_id is not None:
            report = conn.fetchone(
                "SELECT original_text, analysis_json FROM reports WHERE id = ? AND user_id = ?",
                (chat.report_id, current_user["id"]),
            )
        else:
            report = conn.fetchone(
                "SELECT original_text, analysis_json FROM reports WHERE user_id = ? ORDER BY created_at DESC, id DESC LIMIT 1",
                (current_user["id"],),
            )
    finally:
        conn.close()

    if report and report.get("original_text"):
        report_context = report["original_text"][:10000]
    else:
        report_context = "No medical report has been uploaded yet."

    prompt = f"""You are Aarogya AI, a friendly and caring healthcare assistant.

The uploaded medical report is your PRIMARY source of information.

Medical Report:
{report_context}

User Question:
{chat.question[:1000]}

Rules:
1. First understand the uploaded report.
2. Answer using the report and general medical knowledge when the report doesn't contain the answer.
3. Explain in simple language that a 15-year-old student can understand.
4. Avoid medical jargon. If a medical term must be used, explain it simply.
5. For questions about cures, doctors, medicines, food, exercise, danger, surgery, or prevention — provide general educational guidance.
6. Never prescribe medicines or dosages.
7. Never claim certainty if treatment depends on a doctor's examination.
8. Always remind the user to consult a healthcare professional.
9. Be friendly, supportive and reassuring.
10. Use bullet points when appropriate.
11. Keep answers concise but informative.
12. Never mention JSON, AI models, or technical details.
13. If the report doesn't contain the exact answer, say: "Your report doesn't mention this specifically, but generally..." and explain.
14. End with a brief reminder: "Please consult your doctor for personalized advice."
"""

    try:
        model = get_gemini_model()
        response = model.generate_content(
            prompt,
            generation_config={"temperature": 0.3},
        )
        answer = (response.text or "").strip()
        return {"status": "success", "answer": answer}
    except Exception as e:
        logger.error(f"Chat error: {type(e).__name__}")
        return {"status": "error", "answer": _friendly_ai_error(e)}


# =====================================================
# ROUTES: TRANSLATION
# =====================================================

@app.post("/translate-report")
async def translate_report_endpoint(
    request: TranslateReportRequest,
    authorization: str = Header(None),
):
    """Translate an entire analysis report into target language in one shot."""
    get_current_user(authorization)

    if not GEMINI_API_KEY:
        return {"status": "error", "message": "AI service is not configured."}

    lang = request.language.strip()
    if not lang:
        return {"status": "error", "message": "Target language is required.", "analysis": request.analysis}
    if lang.lower() in ["en", "english"]:
        return {"status": "success", "analysis": request.analysis}

    prompt = f"""You are a medical translator for Aarogya AI.
Translate the following medical analysis JSON structure into {lang}.

Input JSON:
{json.dumps(request.analysis, ensure_ascii=False)}

Rules:
1. Translate all natural language text fields into {lang}:
   - "report_type"
   - "risk_level" (translate to equivalent of Low, Moderate, High in {lang})
   - each item in "summary" array
   - each item's "name" and "status" in "parameters" array
   - each item in "recommendations" array
   - "disclaimer"
2. Keep "health_score" as the exact same integer number.
3. Keep all numbers, units, laboratory values (e.g. mg/dL, mmHg, %, bpm) and dates unchanged.
4. Keep the exact same JSON keys and structure.
5. Return ONLY the valid JSON object, no explanation or markdown formatting.
"""
    try:
        model = get_gemini_model()
        try:
            response = model.generate_content(
                prompt,
                generation_config={"temperature": 0.1, "response_mime_type": "application/json"},
            )
            raw_text = response.text.strip()
        except Exception:
            response = model.generate_content(prompt)
            raw_text = response.text.strip()

        cleaned_json = _extract_json_object(raw_text)
        translated_analysis = json.loads(cleaned_json)
        return {"status": "success", "analysis": translated_analysis}
    except Exception as e:
        logger.error(f"Report translation error: {type(e).__name__}")
        return {
            "status": "error",
            "message": _friendly_ai_error(e),
            "analysis": request.analysis,
        }


@app.post("/translate")
async def translate_text(
    request: TranslateRequest,
    authorization: str = Header(None),
):
    """Translate medical text to a target language using Gemini."""
    get_current_user(authorization)

    if not GEMINI_API_KEY:
        return {"status": "error", "message": "AI service is not configured."}

    if not request.text.strip():
        return {"status": "error", "message": "No text provided for translation."}

    text_to_translate = request.text[:8000]

    prompt = f"""Translate the following medical report content into {request.language}.

Rules:
1. Keep the medical meaning exactly the same.
2. Do not add or remove information.
3. Preserve all numbers, values, units, dates, and medical values exactly as they are.
4. Translate medical terms but keep the original term in parentheses where helpful.
5. Return ONLY the translated text.

Text:
{text_to_translate}"""

    try:
        model = get_gemini_model()
        response = model.generate_content(prompt)
        return {"status": "success", "translation": (response.text or "").strip()}
    except Exception as e:
        logger.error(f"Translation error: {type(e).__name__}")
        return {"status": "error", "message": _friendly_ai_error(e)}


# =====================================================
# ROUTES: USER DASHBOARD DATA
# =====================================================

@app.get("/dashboard")
async def get_dashboard(authorization: str = Header(None)):
    """Get user's dashboard data including latest report and history summary."""
    current_user = get_current_user(authorization)

    conn = get_db()
    try:
        latest_report = conn.fetchone(
            "SELECT id, filename, analysis_json, created_at FROM reports WHERE user_id = ? ORDER BY created_at DESC, id DESC LIMIT 1",
            (current_user["id"],),
        )
        recent_rows = conn.fetchall(
            "SELECT id, filename, analysis_json, created_at FROM reports WHERE user_id = ? ORDER BY created_at DESC, id DESC LIMIT 20",
            (current_user["id"],),
        )
        count_row = conn.fetchone(
            "SELECT COUNT(*) as count FROM reports WHERE user_id = ?",
            (current_user["id"],),
        )
    finally:
        conn.close()

    result = {
        "status": "success",
        "user": {
            "id": current_user["id"],
            "full_name": current_user["full_name"],
            "email": current_user["email"],
        },
        "report_count": int(count_row["count"]) if count_row else 0,
        "latest_report": None,
        "reports": [_serialize_report_summary(r) for r in recent_rows],
    }

    if latest_report and latest_report.get("analysis_json"):
        try:
            result["latest_report"] = {
                "id": latest_report["id"],
                "filename": latest_report["filename"],
                "analysis": json.loads(latest_report["analysis_json"]),
                "analyzed_at": _format_timestamp(latest_report.get("created_at")),
            }
        except json.JSONDecodeError:
            pass

    return result


# =====================================================
# ROUTES: HEALTH CHECK & FRONTEND SERVING
# =====================================================

@app.get("/health")
def health():
    db_status = "error"
    db_backend = "postgresql" if is_postgres() else "sqlite"
    try:
        conn = get_db()
        conn.fetchone("SELECT 1 AS ok")
        conn.close()
        db_status = "connected"
    except Exception:
        db_status = "disconnected"

    tesseract_ready = bool(shutil.which("tesseract"))
    ocr_engine = (
        "tesseract+gemini-vision"
        if tesseract_ready and GEMINI_API_KEY
        else ("tesseract" if tesseract_ready else ("gemini-vision" if GEMINI_API_KEY else "unavailable"))
    )

    email_status = get_email_provider_status()

    return {
        "status": "running",
        "backend": "Aarogya AI",
        "version": "2.1.0",
        "environment": ENVIRONMENT,
        "database": db_backend,
        "database_status": db_status,
        "gemini_configured": bool(GEMINI_API_KEY),
        "pdf_extractor": "pdfplumber",
        "tesseract_installed": tesseract_ready,
        "ocr_engine": ocr_engine,
        "email_configured": email_status["configured"],
        "email_provider": email_status["provider"],
    }


@app.get("/")
async def root():
    """Serve the landing page at root URL if frontend exists."""
    index_file = os.path.join(FRONTEND_DIR, "index.html")
    if os.path.isfile(index_file):
        return FileResponse(index_file)
    return {"message": "Aarogya AI Backend Running Successfully"}


@app.get("/api")
def api_status():
    return {"message": "Aarogya AI Backend Running Successfully", "version": "2.1.0"}


if os.path.isdir(FRONTEND_DIR):
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=PORT,
        workers=1,
        log_level="info",
    )
