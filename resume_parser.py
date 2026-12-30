
from io import BytesIO
from pypdf import PdfReader
from docx import Document


MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB


def extract_resume_text(file):
    """
    Extract text from an uploaded PDF or DOCX file.
    Returns extracted text as a string.
    """

    if not file or not file.filename:
        raise ValueError("Please select a resume file.")

    filename = file.filename.lower()

    if not filename.endswith((".pdf", ".docx")):
        raise ValueError("Only PDF and DOCX files are allowed.")

    file_bytes = file.read()

    if not file_bytes:
        raise ValueError("The uploaded file is empty.")

    if len(file_bytes) > MAX_FILE_SIZE:
        raise ValueError("File size must not exceed 5 MB.")

    try:
        if filename.endswith(".pdf"):

            if not file_bytes.startswith(b"%PDF-"):
                raise ValueError("Invalid PDF file.")

            reader = PdfReader(BytesIO(file_bytes))

            if reader.is_encrypted:
                raise ValueError(
                    "Password-protected PDFs are not supported."
                )

            text_parts = []

            for page in reader.pages:
                text_parts.append(page.extract_text() or "")

            resume_text = "\n".join(text_parts)

        else:

            if not file_bytes.startswith(b"PK"):
                raise ValueError("Invalid DOCX file.")

            document = Document(BytesIO(file_bytes))

            text_parts = [
                paragraph.text
                for paragraph in document.paragraphs
            ]

            resume_text = "\n".join(text_parts)

    except ValueError:
        raise

    except Exception as error:
        raise ValueError(
            "Could not read this file. Please upload a valid PDF or DOCX."
        ) from error

    if not resume_text.strip():
        raise ValueError(
            "No readable text found. Please upload a text-based resume."
        )

    return resume_text.strip()
