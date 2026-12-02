"""
Aarogya AI — Backend
AI-powered healthcare report analysis platform.
"""

from fastapi import FastAPI, UploadFile, File, HTTPException, Header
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
import logging
from typing import Optional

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
except ImportError:
    from database import (
        DBConnection,
        init_db,
        is_postgres,
        is_production_mode,
        assert_production_database_configured,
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

def create_access_token(user_id: int) -> str:
    payload = {
        "sub": str(user_id),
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
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Session expired. Please login again.")
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")

    conn = get_db()
    try:
        user = conn.fetchone(
            "SELECT id, full_name, email FROM users WHERE id = ?",
            (user_id,),
        )
    finally:
        conn.close()

    if not user:
        raise HTTPException(status_code=401, detail="User not found")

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
        row = conn.fetchone("SELECT id, full_name, email, password_hash FROM users WHERE email = ?", (email,))
    finally:
        conn.close()

    if not row or not verify_password(password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    token = create_access_token(row["id"])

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
