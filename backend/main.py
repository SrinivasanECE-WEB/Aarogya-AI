from fastapi import FastAPI, UploadFile, File, HTTPException, Header, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import os
import json
import time
import shutil
import sqlite3

import bcrypt
import jwt
import pdfplumber
import easyocr

import google.generativeai as genai

from dotenv import load_dotenv

# =====================================================
# LOAD ENVIRONMENT VARIABLES
# =====================================================

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
JWT_SECRET = os.getenv("JWT_SECRET", "aarogya-secret-key")

if not GEMINI_API_KEY:
    raise Exception("GEMINI_API_KEY not found in .env")

genai.configure(api_key=GEMINI_API_KEY)

model = genai.GenerativeModel("gemini-2.5-flash")

# =====================================================
# FASTAPI APP
# =====================================================

app = FastAPI(title="Aarogya AI")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# =====================================================
# GLOBAL VARIABLES
# =====================================================

UPLOAD_FOLDER = "uploads"

os.makedirs(UPLOAD_FOLDER, exist_ok=True)

reader = easyocr.Reader(["en"])

latest_report_text = ""

DB_PATH = "aarogya.db"

# =====================================================
# DATABASE
# =====================================================

def init_db():

    conn = sqlite3.connect(DB_PATH)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS users(

            id INTEGER PRIMARY KEY AUTOINCREMENT,

            full_name TEXT NOT NULL,

            email TEXT UNIQUE NOT NULL,

            password_hash TEXT NOT NULL

        )
    """)

    conn.commit()

    conn.close()


init_db()


def get_db():

    conn = sqlite3.connect(DB_PATH)

    conn.row_factory = sqlite3.Row

    return conn

# =====================================================
# PYDANTIC MODELS
# =====================================================

class SignupRequest(BaseModel):

    full_name:str

    email:str

    password:str


class LoginRequest(BaseModel):

    email:str

    password:str


class ChatRequest(BaseModel):

    question:str

# =====================================================
# PASSWORD FUNCTIONS
# =====================================================

def hash_password(password):

    return bcrypt.hashpw(
        password.encode(),
        bcrypt.gensalt()
    ).decode()


def verify_password(password,password_hash):

    return bcrypt.checkpw(

        password.encode(),

        password_hash.encode()

    )
class TranslateRequest(BaseModel):

    text: str

    language: str

# =====================================================
# JWT FUNCTIONS
# =====================================================

def create_access_token(user_id):

    payload={

        "sub":str(user_id),

        "iat":int(time.time()),

        "exp":int(time.time())+60*60*8

    }

    return jwt.encode(

        payload,

        JWT_SECRET,

        algorithm="HS256"

    )


def get_current_user(authorization: str = Header(None)):

    if authorization is None:

        raise HTTPException(

            status_code=401,

            detail="Login required"

        )

    if not authorization.startswith("Bearer "):

        raise HTTPException(

            status_code=401,

            detail="Invalid token"

        )

    token=authorization.split(" ")[1]

    try:

        payload=jwt.decode(

            token,

            JWT_SECRET,

            algorithms=["HS256"]

        )

        user_id=int(payload["sub"])

    except Exception:

        raise HTTPException(

            status_code=401,

            detail="Session expired"

        )

    conn=get_db()

    user=conn.execute(

        "SELECT id,full_name,email FROM users WHERE id=?",

        (user_id,)

    ).fetchone()

    conn.close()

    if not user:

        raise HTTPException(

            status_code=401,

            detail="User not found"

        )

    return dict(user)

# =====================================================
# HOME ROUTE
# =====================================================

@app.get("/")
def home():

    return{

        "message":"Aarogya AI Backend Running"

    }
# =====================================================
# SIGNUP ROUTE
# =====================================================

@app.post("/signup")
async def signup(user: SignupRequest):

    full_name = user.full_name.strip()
    email = user.email.strip().lower()
    password = user.password.strip()

    if not full_name or not email or not password:
        raise HTTPException(
            status_code=400,
            detail="All fields are required"
        )

    if len(password) < 8:
        raise HTTPException(
            status_code=400,
            detail="Password must contain at least 8 characters"
        )

    conn = get_db()

    existing = conn.execute(
        "SELECT id FROM users WHERE email=?",
        (email,)
    ).fetchone()

    if existing:
        conn.close()
        raise HTTPException(
            status_code=409,
            detail="Email already registered"
        )

    password_hash = hash_password(password)

    cursor = conn.execute(
        """
        INSERT INTO users(full_name,email,password_hash)
        VALUES(?,?,?)
        """,
        (
            full_name,
            email,
            password_hash
        )
    )

    conn.commit()

    user_id = cursor.lastrowid

    conn.close()

    return {

        "status": "success",

        "message": "Signup successful",

        "user": {

            "id": user_id,

            "full_name": full_name,

            "email": email

        }

    }


# =====================================================
# LOGIN ROUTE
# =====================================================

@app.post("/login")
async def login(user: LoginRequest):

    email = user.email.strip().lower()
    password = user.password.strip()

    conn = get_db()

    row = conn.execute(

        """
        SELECT *
        FROM users
        WHERE email=?
        """,

        (email,)

    ).fetchone()

    conn.close()

    if not row:

        raise HTTPException(

            status_code=401,

            detail="Invalid email or password"

        )

    if not verify_password(

        password,

        row["password_hash"]

    ):

        raise HTTPException(

            status_code=401,

            detail="Invalid email or password"

        )

    token = create_access_token(

        row["id"]

    )

    return {

        "status": "success",

        "access_token": token,

        "token_type": "bearer",

        "user": {

            "id": row["id"],

            "full_name": row["full_name"],

            "email": row["email"]

        }

    }


# =====================================================
# OCR FUNCTION
# =====================================================

def extract_text(file_path):

    text = ""

    if file_path.lower().endswith(".pdf"):

        with pdfplumber.open(file_path) as pdf:

            for page in pdf.pages:

                page_text = page.extract_text()

                if page_text:

                    text += page_text + "\n"

    elif file_path.lower().endswith(

        (".png", ".jpg", ".jpeg")

    ):

        result = reader.readtext(file_path)

        for item in result:

            text += item[1] + "\n"

    return text
# =====================================================
# GEMINI AI ANALYSIS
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
        return cleaned[start:end + 1]

    return cleaned


def _build_fallback_analysis(report_text: str, filename: str) -> dict:
    text_lower = (report_text or "").lower()
    has_concerning_terms = any(term in text_lower for term in ["high", "elevated", "abnormal", "critical", "positive", "tumor", "cancer", "infection", "severe", "deficiency", "acute", "low"])

    risk_level = "High" if has_concerning_terms else "Moderate"
    health_score = 68 if has_concerning_terms else 80

    return {
        "report_type": "Medical Report",
        "health_score": health_score,
        "risk_level": risk_level,
        "summary": [
            "Your report was received successfully.",
            "Important findings should be reviewed by a clinician.",
            "Please follow up with your healthcare provider."
        ],
        "parameters": [
            {"name": "Key Findings", "status": "Review Required"}
        ],
        "recommendations": [
            "Discuss the report with your healthcare professional.",
            "Follow any prescribed treatment plan.",
            "Schedule a follow-up if symptoms continue."
        ]
    }


def _normalize_analysis_payload(raw_analysis: dict, report_text: str, filename: str) -> dict:
    if not isinstance(raw_analysis, dict):
        return _build_fallback_analysis(report_text, filename)

    report_type = str(raw_analysis.get("report_type") or "Medical Report").strip() or "Medical Report"
    try:
        health_score = int(raw_analysis.get("health_score"))
    except (TypeError, ValueError):
        health_score = 75
    health_score = max(0, min(100, health_score))

    risk_level = str(raw_analysis.get("risk_level") or "Moderate").strip().capitalize()
    if risk_level not in ["Low", "Moderate", "High"]:
        risk_level = "Moderate"

    summary = raw_analysis.get("summary")
    if not isinstance(summary, list) or not summary:
        summary = [
            "Your report highlights important findings.",
            "These results should be reviewed carefully.",
            "Follow up with a clinician for guidance."
        ]
    summary = [str(item).strip() for item in summary if str(item).strip()][:3]
    if len(summary) < 3:
        summary += [
            "Please review these results with your clinician.",
            "Follow any treatment advice provided."
        ][:3 - len(summary)]

    parameters = raw_analysis.get("parameters")
    cleaned_parameters = []
    if isinstance(parameters, list):
        for item in parameters[:6]:
            if isinstance(item, dict):
                name = str(item.get("name") or "Finding").strip()
                status = str(item.get("status") or "Reviewed").strip()
                if name and status:
                    cleaned_parameters.append({"name": name, "status": status})
    if not cleaned_parameters:
        cleaned_parameters = [{"name": "Key Findings", "status": "Review Required"}]

    recommendations = raw_analysis.get("recommendations")
    if not isinstance(recommendations, list) or not recommendations:
        recommendations = [
            "Discuss the report with your healthcare professional.",
            "Follow any prescribed treatment plan.",
            "Schedule a follow-up if symptoms continue."
        ]
    recommendations = [str(item).strip() for item in recommendations if str(item).strip()][:3]
    if len(recommendations) < 3:
        recommendations += [
            "Discuss these findings with your clinician.",
            "Follow the recommended care plan."
        ][:3 - len(recommendations)]

    return {
        "report_type": report_type,
        "health_score": health_score,
        "risk_level": risk_level,
        "summary": summary,
        "parameters": cleaned_parameters,
        "recommendations": recommendations,
    }


def analyze_report(report_text, filename):

    prompt = f"""
You are Aarogya AI, a strict medical report analyzer.

Analyze the uploaded medical report using only the information explicitly present in the report.
Do not invent findings, values, diagnoses, or patient history.
Do not add explanations outside the JSON output.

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

2. Health score must be an integer between 0 and 100 based only on the findings in the report.

3. Risk level must be one of: Low, Moderate or High.

4. Generate exactly 3 AI Summary points.

5. Write the summary for an ordinary patient, not for a doctor.

6. Imagine you are explaining the report to a 15-year-old school student.

7. Never use difficult medical words if there is an easier everyday explanation.

8. If you must mention a medical term, immediately explain it in brackets.

Example:

Instead of:
"Chronic lacunar infarcts"

Write:
"There are signs of a few very small old strokes (tiny areas where blood flow was blocked in the past)."

Instead of:
"Hypodensity"

Write:
"A small area of the brain looks different from normal on the scan."

Instead of:
"Pansinusitis"

Write:
"The air spaces around the nose are swollen because of inflammation."

9. Explain what each finding means for the patient's daily life.

10. Keep every summary point short (maximum 2 sentences).

11. Never copy sentences directly from the medical report.

12. Use simple words like:
brain
blood
heart
infection
swelling
old injury
high
low
normal

Avoid words like:
lacunar infarct
hypodensity
degenerative
parenchyma
ischemia
lesion
without explaining them.

13. Never invent diseases or findings.

14. Return ONLY valid JSON.
{filename}

Report Text:
{report_text}
"""

    try:
        try:
            response = model.generate_content(
                prompt,
                generation_config={
                    "temperature": 0.1,
                    "response_mime_type": "application/json"
                }
            )
            raw = response.text.strip()

        except Exception:
            response = model.generate_content(prompt)
            raw = response.text.strip()

        raw = _extract_json_object(raw)
        analysis = json.loads(raw)

        return _normalize_analysis_payload(
            analysis,
            report_text,
            filename
        )

    except Exception as e:
        print("================================")
        print("Gemini Analysis Error:")
        print(e)
        print("================================")
        raise
    # =====================================================
# UPLOAD MEDICAL REPORT
# =====================================================

@app.post("/upload")
async def upload_report(
    file: UploadFile = File(...),
    authorization: str = Header(None)
):

    global latest_report_text

    # Verify logged in user
    current_user = get_current_user(authorization)

    try:

        filename = file.filename

        extension = os.path.splitext(filename)[1].lower()

        if extension not in [".pdf", ".png", ".jpg", ".jpeg"]:

            return {

                "status": "error",

                "message": "Only PDF, PNG, JPG and JPEG files are supported."

            }

        filepath = os.path.join(

            UPLOAD_FOLDER,

            filename

        )

        with open(filepath, "wb") as buffer:

            shutil.copyfileobj(

                file.file,

                buffer

            )

        # ==================================
        # OCR
        # ==================================

        extracted_text = extract_text(filepath)

        if extracted_text.strip() == "":

            return {

                "status": "error",

                "message": "No readable text found in the uploaded report."

            }

        latest_report_text = extracted_text

        # ==================================
        # AI Analysis
        # ==================================

        analysis = analyze_report(

            extracted_text,

            filename

        )

        return {

            "status": "success",

            "message": "Report analyzed successfully.",

            "user": {

                "id": current_user["id"],

                "name": current_user["full_name"]

            },

            "filename": filename,

            "ocr_text": extracted_text,

            "analysis": analysis

        }

    except Exception as e:

        return {

            "status": "error",

            "message": str(e)

        }
    # =====================================================
# AI CHAT
# =====================================================

@app.post("/chat")
async def chat_with_ai(
    chat: ChatRequest,
    authorization: str = Header(None)
):

    global latest_report_text

    # Verify Login
    get_current_user(authorization)

    if latest_report_text.strip() == "":

        return {

            "answer": "Please upload a medical report first."

        }

    prompt = f"""
You are Aarogya AI, a friendly and caring healthcare assistant.

The uploaded medical report is your PRIMARY source of information.

Medical Report:
{latest_report_text}

User Question:
{chat.question}

Rules:

1. First understand the uploaded report.

2. Answer the user's question using:
   - the uploaded report
   - general medical knowledge when the report does not explicitly contain the answer.

3. Explain everything in simple language that a 15-year-old student can understand.

4. Avoid medical jargon whenever possible.
If a medical term must be used, immediately explain it in simple everyday language.

5. If the user asks:
   - How to cure it?
   - Which doctor should I consult?
   - What medicines are usually used?
   - What food should I eat?
   - What food should I avoid?
   - Is this dangerous?
   - Can I exercise?
   - Can I travel?
   - Is surgery needed?
   - Can this be prevented?
   then provide general educational guidance based on the report and accepted medical knowledge.

6. Never prescribe medicines or dosages.

7. Never claim certainty if treatment depends on a doctor's examination.

8. Always remind the user to consult the appropriate healthcare professional for diagnosis and treatment decisions.

9. Be friendly, supportive and reassuring.

10. Use bullet points whenever appropriate.

11. Keep answers concise but informative.

12. Never mention JSON.

13. Never mention AI models.

14. Never say:
"I couldn't find that information in your uploaded report."

Instead, if the report doesn't contain the exact answer, say:

"Your report doesn't mention this specifically, but generally..."
and then explain using reliable medical knowledge.
"""

    try:

        response = model.generate_content(
    prompt,
    generation_config={
        "temperature": 0.3
    }
)

        answer = response.text.strip()

        return {

            "status": "success",

            "answer": answer

        }

    except Exception:

        return {

            "status": "error",

            "answer": "Unable to connect to AI."

        }
    # =====================================================
# TRANSLATE TEXT
# =====================================================

@app.post("/translate")
async def translate_text(request: TranslateRequest):

    try:

        prompt = f"""
Translate the following medical report into {request.language}.

Rules:

1. Keep the medical meaning exactly the same.

2. Do not add or remove information.

3. Translate everything into {request.language}.

4. Return ONLY the translated text.

Text:

{request.text}
"""

        response = model.generate_content(prompt)

        return {

            "status": "success",

            "translation": response.text.strip()

        }

    except Exception as e:

        return {

            "status": "error",

            "message": str(e)

        }


# =====================================================
# HEALTH CHECK
# =====================================================

@app.get("/health")

def health():

    return {

        "status": "running",

        "backend": "Aarogya AI",

        "gemini": "connected"

    }


# =====================================================
# ROOT
# =====================================================

@app.get("/")

def root():

    return {

        "message": "Aarogya AI Backend Running Successfully"

    }