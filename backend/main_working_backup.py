from fastapi import FastAPI, UploadFile, File
import shutil
import os
import pdfplumber
import easyocr
import google.generativeai as genai
from dotenv import load_dotenv

# =========================
# Load Environment Variables
# =========================
load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

if not GEMINI_API_KEY:
    raise Exception("GEMINI_API_KEY not found in .env file")

# =========================
# Configure Gemini
# =========================
genai.configure(api_key=GEMINI_API_KEY)

# Use the model we found from your account
model = genai.GenerativeModel("models/gemini-3.5-flash")

# =========================
# FastAPI App
# =========================
app = FastAPI(title="Aarogya AI")

UPLOAD_FOLDER = "uploads"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# OCR Reader
reader = easyocr.Reader(['en'])

# =========================
# Home Route
# =========================
@app.get("/")
def home():
    return {
        "message": "Aarogya AI Backend Running"
    }

# =========================
# Upload Route
# =========================
@app.post("/upload")
async def upload_file(file: UploadFile = File(...)):
    try:

        # Save uploaded file
        file_path = os.path.join(UPLOAD_FOLDER, file.filename)

        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        extracted_text = ""

        # PDF Processing
        if file.filename.lower().endswith(".pdf"):

            with pdfplumber.open(file_path) as pdf:
                for page in pdf.pages:
                    text = page.extract_text()

                    if text:
                        extracted_text += text + "\n"

        # Image Processing
        elif file.filename.lower().endswith((".png", ".jpg", ".jpeg")):

            results = reader.readtext(file_path)

            for result in results:
                extracted_text += result[1] + "\n"

        else:
            return {
                "status": "error",
                "message": "Unsupported file format"
            }

        if not extracted_text.strip():
            return {
                "status": "error",
                "message": "No text detected in uploaded file"
            }

        prompt = f"""
You are a medical report assistant.

Analyze the following medical report.

1. Identify report type.
2. Give a simple summary.
3. Explain findings in patient-friendly language.
4. Give conclusion.

Report Text:

{extracted_text}
"""

        try:
            response = model.generate_content(prompt)

            return {
                "status": "success",
                "filename": file.filename,
                "ocr_text": extracted_text[:3000],
                "ai_summary": response.text
            }

        except Exception as gemini_error:

            return {
                "status": "error",
                "message": f"Gemini Error: {str(gemini_error)}",
                "ocr_text": extracted_text[:3000]
            }

    except Exception as e:

        return {
            "status": "error",
            "message": str(e)
        }