import secrets
import hashlib
import smtplib
import ssl
import os
import re
from authlib.integrations.flask_client import OAuth

from pathlib import Path
from datetime import datetime, timedelta
from email.message import EmailMessage

from flask import (
    Flask, render_template, request, redirect,
    url_for, flash, session, current_app
)

from werkzeug.security import (
    generate_password_hash, check_password_hash
)

from sqlalchemy.exc import SQLAlchemyError

from db import SessionLocal
from model import User, Report
from resume_parser import extract_resume_text
from ai import analyze_resume

import json
from dotenv import load_dotenv
from flask_wtf.csrf import CSRFProtect


# Load environment variables
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(dotenv_path=BASE_DIR / ".env", override=True)


# Flask initialization
app = Flask(__name__)
def get_display_name(email):
    if not email:
        return "User"

    # Get the part before @
    username = email.split("@")[0]

    # Remove Gmail aliases after +
    username = username.split("+")[0]

    # Separate camelCase words
    username = re.sub(r"([a-z])([A-Z])", r"\1 \2", username)

    # Replace dots, underscores and hyphens with spaces
    username = re.sub(r"[._-]+", " ", username)

    # Remove numbers
    username = re.sub(r"\d+", "", username)

    # Clean extra spaces
    username = " ".join(username.split())

    if not username:
        return "User"

    return username.title()


app.jinja_env.globals["get_display_name"] = get_display_name
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
app.secret_key = os.getenv("FLASK_SECRET_KEY")

if not app.secret_key:
    raise ValueError("FLASK_SECRET_KEY missing from .env")

# Enable CSRF protection
csrf = CSRFProtect(app)

# ==========================================
# GOOGLE OAUTH CONFIGURATION
# ==========================================

GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET")

if not GOOGLE_CLIENT_ID or not GOOGLE_CLIENT_SECRET:
    raise ValueError("Google OAuth credentials missing from .env")

oauth = OAuth(app)

oauth.register(
    name="google",
    client_id=GOOGLE_CLIENT_ID,
    client_secret=GOOGLE_CLIENT_SECRET,
    server_metadata_url=(
        "https://accounts.google.com/.well-known/openid-configuration"
    ),
    client_kwargs={"scope": "openid email profile"},
)

# ==========================================
# SEND PASSWORD RESET EMAIL
# ==========================================

def send_reset_email(recipient, reset_link):

    message = EmailMessage()

    message["Subject"] = "Reset Your Resume Analyzer Password"
    message["From"] = os.getenv("MAIL_DEFAULT_SENDER")
    message["To"] = recipient

    message.set_content(f"""
Hello,

We received a request to reset your Resume Analyzer password.

Click the link below to create a new password:

{reset_link}

This link will expire in 15 minutes and can only be used once.

If you did not request this password reset, ignore this email.

Regards,
Resume Analyzer Team
""")

    smtp_server = os.getenv("MAIL_SERVER")
    smtp_port = int(os.getenv("MAIL_PORT", "587"))
    smtp_username = os.getenv("MAIL_USERNAME")
    smtp_password = os.getenv("MAIL_PASSWORD")

    if not all([
        smtp_server,
        smtp_username,
        smtp_password,
        os.getenv("MAIL_DEFAULT_SENDER")
    ]):
        raise ValueError("Email configuration is incomplete.")

    context = ssl.create_default_context()

    with smtplib.SMTP(
        smtp_server, smtp_port, timeout=20
    ) as server:

        server.ehlo()
        server.starttls(context=context)
        server.ehlo()

        server.login(smtp_username, smtp_password)
        server.send_message(message)


# ==========================================
# HOME
# ==========================================

@app.route("/")
def home():

    if "user_id" in session:
        return redirect(url_for("dashboard"))

    return redirect(url_for("login"))


# ==========================================
# SIGNUP
# ==========================================

@app.route("/signup", methods=["GET", "POST"])
def signup():

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not email or not password:
            flash("Please fill in all fields.", "error")
            return render_template("signup.html")

        if len(password) < 8:
            flash("Password must contain at least 8 characters.", "error")
            return render_template("signup.html")

        if password != confirm_password:
            flash("Passwords do not match.", "error")
            return render_template("signup.html")

        db = SessionLocal()

        try:
            existing_user = db.query(User).filter_by(email=email).first()

            if existing_user:
                flash("This email is already registered.", "error")
                return render_template("signup.html")

            hashed_password = generate_password_hash(password)

            new_user = User(
                email=email,
                password=hashed_password
            )

            db.add(new_user)
            db.commit()

            flash("Account created successfully! Please login.", "success")
            return redirect(url_for("login"))

        except Exception:
            db.rollback()
            app.logger.exception("Signup failed")
            flash("Something went wrong. Please try again.", "error")
            return render_template("signup.html")

        finally:
            db.close()

    return render_template("signup.html")

# ==========================================
# GOOGLE LOGIN
# ==========================================


@app.route("/google/login")
def google_login():

    redirect_uri = url_for("google_callback", _external=True)

    return oauth.google.authorize_redirect(redirect_uri)


@app.route("/google/callback")
def google_callback():

    db = SessionLocal()

    try:
        token = oauth.google.authorize_access_token()

        user_info = token.get("userinfo")

        if not user_info:
            flash("Could not verify your Google account.", "error")
            return redirect(url_for("login"))

        email = user_info.get("email", "").strip().lower()
        email_verified = user_info.get("email_verified", False)

        if not email or email_verified is not True:
            flash("Please use a Google account with a verified email.", "error")
            return redirect(url_for("login"))

        user = db.query(User).filter_by(email=email).first()

        if not user:
            random_password = secrets.token_urlsafe(48)

            new_user = User(
                email=email, password=generate_password_hash(random_password)
            )

            db.add(new_user)
            db.commit()
            db.refresh(new_user)

            user = new_user

        session.clear()
        session["user_id"] = user.id
        session["user_email"] = user.email

        flash("Google login successful!", "success")
        return redirect(url_for("dashboard"))

    except Exception:
        db.rollback()

        current_app.logger.exception("Google login failed")

        flash("Google login failed. Please try again.", "error")

        return redirect(url_for("login"))

    finally:
        db.close()


# ==========================================
# LOGIN
# ==========================================

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        db = SessionLocal()

        try:
            user = db.query(User).filter_by(email=email).first()

            if user and check_password_hash(user.password, password):

                session.clear()
                session["user_id"] = user.id
                session["user_email"] = user.email

                flash("Login successful!", "success")
                return redirect(url_for("dashboard"))

            flash("Invalid email or password.", "error")

        except Exception:
            app.logger.exception("Login failed")
            flash("Something went wrong. Please try again.", "error")

        finally:
            db.close()

    return render_template("login.html")


# ==========================================
# FORGOT PASSWORD
# ==========================================

@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()

        generic_message = (
            "If an account exists for that email, "
            "a password reset link has been sent."
        )

        db = SessionLocal()

        try:
            user = db.query(User).filter_by(email=email).first()

            if user:

                token = secrets.token_urlsafe(32)

                token_hash = hashlib.sha256(
                    token.encode()
                ).hexdigest()

                user.reset_token_hash = token_hash

                user.reset_token_expires = (
                    datetime.utcnow() + timedelta(minutes=15)
                )

                db.commit()

                reset_link = url_for(
                    "reset_password",
                    token=token,
                    _external=True
                )

                try:
                    send_reset_email(user.email, reset_link)

                except Exception:

                    current_app.logger.exception(
                        "Password reset email failed"
                    )

                    user.reset_token_hash = None
                    user.reset_token_expires = None
                    db.commit()

        except SQLAlchemyError:

            db.rollback()

            current_app.logger.exception(
                "Forgot password database error"
            )

        except Exception:

            db.rollback()

            current_app.logger.exception(
                "Forgot password request failed"
            )

        finally:
            db.close()

        flash(generic_message, "success")
        return redirect(url_for("login"))

    return render_template("forgot_password.html")


# ==========================================
# RESET PASSWORD
# ==========================================

@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):

    token_hash = hashlib.sha256(
        token.encode()
    ).hexdigest()

    db = SessionLocal()

    try:

        user = db.query(User).filter_by(
            reset_token_hash=token_hash
        ).first()

        if (
            not user
            or not user.reset_token_expires
            or user.reset_token_expires <= datetime.utcnow()
        ):

            return render_template(
                "reset_password.html",
                invalid_token=True
            ), 400

        if request.method == "POST":

            password = request.form.get("password", "")

            confirm_password = request.form.get(
                "confirm_password", ""
            )

            if len(password) < 8:

                flash(
                    "Password must contain at least 8 characters.",
                    "error"
                )

                return render_template(
                    "reset_password.html",
                    invalid_token=False
                )

            if password != confirm_password:

                flash("Passwords do not match.", "error")

                return render_template(
                    "reset_password.html",
                    invalid_token=False
                )

            user.password = generate_password_hash(password)

            user.reset_token_hash = None
            user.reset_token_expires = None

            db.commit()

            # Log the user out after changing the password
            session.clear()

            flash(
                "Password changed successfully. Please login.",
                "success"
            )

            return redirect(url_for("login"))

        return render_template(
            "reset_password.html",
            invalid_token=False
        )

    except Exception:

        db.rollback()

        current_app.logger.exception(
            "Password reset failed"
        )

        flash("Something went wrong. Please try again.", "error")

        return redirect(url_for("forgot_password"))

    finally:
        db.close()


# ==========================================
# DASHBOARD
# ==========================================

@app.route("/dashboard")
def dashboard():

    if "user_id" not in session:
        flash("Please login first.", "error")
        return redirect(url_for("login"))

    db = SessionLocal()

    try:
        recent_reports = (
            db.query(Report)
            .filter_by(user_id=session["user_id"])
            .order_by(Report.created_at.desc())
            .limit(5)
            .all()
        )

        return render_template(
            "dashboard.html",
            recent_reports=recent_reports
        )

    except Exception:
        app.logger.exception("Dashboard loading failed")
        flash("Could not load dashboard.", "error")
        return redirect(url_for("login"))

    finally:
        db.close()


# ==========================================
# ANALYZE RESUME
# ==========================================

@app.route("/analyze", methods=["POST"])
def analyze():

    # Check login
    if "user_id" not in session:
        flash("Please login first.", "error")
        return redirect(url_for("login"))

    target_role = request.form.get("target_role", "").strip()
    resume_text = request.form.get("resume_text", "").strip()
    uploaded_file = request.files.get("resume_file")

    # Validate target role
    if not target_role:
        flash("Please enter your target job role.", "error")
        return redirect(url_for("dashboard"))

    if len(target_role) > 150:
        flash("Target job role must be under 150 characters.", "error")
        return redirect(url_for("dashboard"))

    # Extract text from uploaded file, if provided
    try:
        if uploaded_file and uploaded_file.filename:
            resume_text = extract_resume_text(uploaded_file)

        elif not resume_text:
            flash(
                "Please upload a PDF/DOCX file or paste your resume text.",
                "error"
            )
            return redirect(url_for("dashboard"))

        if len(resume_text) > 30000:
            flash("Resume text is too long.", "error")
            return redirect(url_for("dashboard"))

    except ValueError as error:
        flash(str(error), "error")
        return redirect(url_for("dashboard"))

    db = SessionLocal()

    try:
        # Generate AI analysis
        analysis = analyze_resume(
            resume_text=resume_text,
            target_role=target_role
        )

        # Save report in TiDB
        new_report = Report(
            user_id=session["user_id"],
            target_role=target_role,
            resume_text=resume_text,
            result=json.dumps(analysis, ensure_ascii=False)
        )

        db.add(new_report)
        db.commit()
        db.refresh(new_report)

        flash("Resume analyzed successfully!", "success")

        return redirect(
            url_for("view_report", report_id=new_report.id)
        )

    except Exception as error:
        db.rollback()

        current_app.logger.exception("Resume analysis failed")

        error_message = str(error).lower()

        if "429" in error_message or "no credits" in error_message:
            flash(
                "AI service credits are exhausted. Please try again later.",
                "error"
            )
        else:
            flash(
                "Resume analysis failed. Please check your AI configuration.",
                "error"
            )

        return redirect(url_for("dashboard"))

    finally:
        db.close()
# ==========================================
# VIEW SAVED REPORT
# ==========================================

@app.route("/report/<int:report_id>")
def view_report(report_id):

    if "user_id" not in session:
        flash("Please login first.", "error")
        return redirect(url_for("login"))

    db = SessionLocal()

    try:
        report = (
            db.query(Report)
            .filter_by(
                id=report_id,
                user_id=session["user_id"]
            )
            .first()
        )

        if not report:
            flash("Report not found.", "error")
            return redirect(url_for("dashboard"))

        analysis = json.loads(report.result)

        return render_template(
            "report_detail.html",
            report=report,
            analysis=analysis
        )

    except Exception:
        db.rollback()
        current_app.logger.exception("Report loading failed")
        flash("Could not load the report.", "error")
        return redirect(url_for("dashboard"))

    finally:
        db.close()

# ==========================================
# ANALYSIS HISTORY
# ==========================================

@app.route("/history")
def history():

    if "user_id" not in session:
        flash("Please login first.", "error")
        return redirect(url_for("login"))

    db = SessionLocal()

    try:
        reports = (
            db.query(Report)
            .filter_by(user_id=session["user_id"])
            .order_by(Report.created_at.desc())
            .all()
        )

        return render_template(
            "history.html",
            reports=reports
        )

    except Exception:
        app.logger.exception("History loading failed")
        flash("Could not load analysis history.", "error")
        return redirect(url_for("dashboard"))

    finally:
        db.close()


# ==========================================
# LOGOUT
# ==========================================

@app.route("/logout")
def logout():

    session.clear()

    flash("You have been logged out.", "success")

    return redirect(url_for("login"))


# ==========================================
# RUN APPLICATION
# ==========================================

if __name__ == "__main__":
    app.run(debug=True)
