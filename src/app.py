import os
import io
import base64
import logging
import json
import tempfile
import requests as http_requests
import qrcode
from flask import Flask, request, render_template_string, redirect, session, url_for
from itsdangerous import URLSafeTimedSerializer, SignatureExpired, BadSignature
from werkzeug.utils import secure_filename
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload
from urllib.parse import urlencode

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
BASE_DIR       = os.path.dirname(os.path.abspath(__file__))
_LOCAL_SECRETS = os.path.join(BASE_DIR, "credentials.json")


def _get_client_secrets_file() -> str:
    """
    On Vercel: GOOGLE_CREDENTIALS env var holds the credentials.json content.
    Locally:   use the actual file in src/.
    Always writes a fresh temp file so it survives serverless cold starts.
    """
    raw = os.environ.get("GOOGLE_CREDENTIALS")
    if raw:
        tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False
        )
        tmp.write(raw)
        tmp.flush()
        tmp.close()
        return tmp.name
    return _LOCAL_SECRETS


def _get_google_client_info() -> dict:
    """Parse client_id and client_secret from env var or local file."""
    raw = os.environ.get("GOOGLE_CREDENTIALS")
    if raw:
        data = json.loads(raw)
    else:
        with open(_LOCAL_SECRETS) as f:
            data = json.load(f)
    # Support both "web" and "installed" credential types
    return data.get("web") or data.get("installed") or {}


# ---------------------------------------------------------------------------
# App config
# ---------------------------------------------------------------------------
app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-me-to-a-random-secret-in-production")

# Allow HTTP for local dev only
if os.environ.get("FLASK_ENV") != "production":
    os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "1"

MAX_UPLOAD_MB = 500
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024

s = URLSafeTimedSerializer(app.secret_key)

logging.getLogger("werkzeug").setLevel(logging.ERROR)

SCOPES = ["https://www.googleapis.com/auth/drive.file"]


# ---------------------------------------------------------------------------
# Token helpers — read from env var (Vercel) or local file (dev)
# ---------------------------------------------------------------------------
TOKEN_FILE = os.path.join(BASE_DIR, "token.json")


def _load_token_json():
    raw = os.environ.get("GOOGLE_TOKEN")
    if raw:
        try:
            return json.loads(raw)
        except Exception:
            pass
    if os.path.exists(TOKEN_FILE):
        with open(TOKEN_FILE) as f:
            return json.load(f)
    return None


def _save_token(creds: Credentials):
    token_json = creds.to_json()
    try:
        with open(TOKEN_FILE, "w") as f:
            f.write(token_json)
    except Exception:
        pass
    # Print to Vercel logs so it can be copied to GOOGLE_TOKEN env var
    app.logger.warning(
        "\n\n========== COPY THIS INTO VERCEL ENV VAR 'GOOGLE_TOKEN' ==========\n"
        "%s"
        "\n===================================================================\n",
        token_json,
    )


def get_drive_service():
    token_data = _load_token_json()
    if not token_data:
        raise RuntimeError("Not authorized.")

    creds = Credentials.from_authorized_user_info(token_data, SCOPES)

    if not creds.valid:
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            _save_token(creds)
        else:
            raise RuntimeError("Token expired. Re-authorize.")

    return build("drive", "v3", credentials=creds)


# ---------------------------------------------------------------------------
# File security
# ---------------------------------------------------------------------------
ALLOWED_MIME_TYPES = {
    "image/jpeg", "image/png", "image/gif", "image/webp",
    "image/heic", "image/heif", "image/bmp", "image/tiff",
    "video/mp4", "video/quicktime", "video/x-msvideo",
    "video/x-matroska", "video/webm", "video/3gpp", "video/3gpp2",
    "video/mpeg", "video/ogg",
}

ALLOWED_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".heif", ".bmp", ".tiff", ".tif",
    ".mp4", ".mov", ".avi", ".mkv", ".webm", ".3gp", ".3g2", ".mpeg", ".mpg", ".ogv",
}

BLOCKED_EXTENSIONS = {
    ".exe", ".bat", ".cmd", ".sh", ".ps1", ".msi", ".dll",
    ".py", ".php", ".js", ".html", ".htm", ".zip", ".rar",
    ".tar", ".gz", ".7z", ".jar", ".apk", ".dmg", ".iso",
    ".doc", ".docx", ".xls", ".xlsx", ".pdf", ".txt", ".csv", ".json", ".sql",
}


def is_file_allowed(filename, mimetype):
    _, ext = os.path.splitext(filename.lower())
    if ext in BLOCKED_EXTENSIONS:
        return False, f"File type '{ext}' is blocked."
    if ext not in ALLOWED_EXTENSIONS:
        return False, f"Only photos and videos accepted (got '{ext}')."
    if mimetype not in ALLOWED_MIME_TYPES:
        return False, "File content type not permitted."
    return True, ""


# ---------------------------------------------------------------------------
# HTML TEMPLATES
# ---------------------------------------------------------------------------
BASE_STYLE = """
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <link href="https://fonts.googleapis.com/css2?family=Cormorant+Garamond:wght@400;600;700&family=Lato:wght@300;400;700&display=swap" rel="stylesheet">
  <style>
    *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      min-height: 100vh;
      background: linear-gradient(135deg, #1a0533 0%, #3b0764 40%, #6b21a8 100%);
      font-family: 'Lato', sans-serif; color: #f3e8ff;
      display: flex; flex-direction: column;
      align-items: center; justify-content: center; padding: 24px 16px;
    }
    body::before {
      content: ''; position: fixed; inset: 0;
      background-image:
        radial-gradient(1px 1px at 20% 15%, rgba(255,215,0,0.6) 0%, transparent 100%),
        radial-gradient(1px 1px at 75% 10%, rgba(255,215,0,0.5) 0%, transparent 100%),
        radial-gradient(1px 1px at 55% 80%, rgba(255,215,0,0.4) 0%, transparent 100%),
        radial-gradient(1px 1px at 10% 60%, rgba(255,215,0,0.4) 0%, transparent 100%),
        radial-gradient(1px 1px at 90% 55%, rgba(255,215,0,0.5) 0%, transparent 100%),
        radial-gradient(1.5px 1.5px at 40% 40%, rgba(255,255,255,0.3) 0%, transparent 100%);
      pointer-events: none; z-index: 0;
    }
    .card {
      position: relative; z-index: 1;
      background: rgba(255,255,255,0.07);
      backdrop-filter: blur(18px); -webkit-backdrop-filter: blur(18px);
      border: 1px solid rgba(255,215,0,0.25); border-radius: 20px;
      padding: 48px 40px; width: 100%; max-width: 560px;
      box-shadow: 0 8px 40px rgba(0,0,0,0.45); text-align: center;
    }
    .icon { font-size: 3rem; margin-bottom: 10px; display: block; }
    h1 { font-family: 'Cormorant Garamond', serif; font-size: 2.2rem; font-weight: 700; color: #fde68a; letter-spacing: 1px; margin-bottom: 6px; }
    .subtitle { font-size: 0.9rem; color: rgba(243,232,255,0.65); margin-bottom: 32px; line-height: 1.5; }
    .steps { text-align: left; background: rgba(255,255,255,0.05); border-radius: 12px; padding: 16px 20px; margin-bottom: 28px; font-size: 0.88rem; color: rgba(243,232,255,0.75); line-height: 1.9; }
    .steps span { display: inline-block; background: #7c3aed; color: #fff; border-radius: 50%; width: 20px; height: 20px; font-size: 0.75rem; text-align: center; line-height: 20px; margin-right: 8px; font-weight: 700; }
    label { display: block; text-align: left; font-size: 0.82rem; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; color: #d8b4fe; margin-bottom: 8px; }
    input[type="text"] { width: 100%; padding: 13px 16px; border-radius: 10px; border: 1px solid rgba(167,139,250,0.4); background: rgba(255,255,255,0.08); color: #f3e8ff; font-size: 0.95rem; font-family: 'Lato', sans-serif; outline: none; transition: border-color 0.2s; margin-bottom: 20px; }
    input[type="text"]::placeholder { color: rgba(243,232,255,0.35); }
    input[type="text"]:focus { border-color: #fbbf24; box-shadow: 0 0 0 3px rgba(251,191,36,0.15); }
    .btn { display: inline-block; width: 100%; padding: 14px 24px; border: none; border-radius: 10px; font-size: 1rem; font-weight: 700; font-family: 'Lato', sans-serif; letter-spacing: 0.05em; cursor: pointer; transition: transform 0.15s, filter 0.15s; text-decoration: none; }
    .btn-primary { background: linear-gradient(135deg, #7c3aed, #a855f7); color: #fff; box-shadow: 0 4px 20px rgba(124,58,237,0.5); }
    .btn-primary:hover { filter: brightness(1.12); transform: translateY(-1px); }
    .btn-google { background: #fff; color: #333; box-shadow: 0 4px 20px rgba(0,0,0,0.2); display: flex; align-items: center; justify-content: center; gap: 10px; }
    .btn-google:hover { filter: brightness(0.97); transform: translateY(-1px); }
    .btn-success { background: linear-gradient(135deg, #059669, #10b981); color: #fff; box-shadow: 0 4px 20px rgba(5,150,105,0.45); }
    .btn-success:hover { filter: brightness(1.1); transform: translateY(-1px); }
    .qr-box { margin-top: 32px; background: rgba(255,255,255,0.06); border: 1px solid rgba(255,215,0,0.2); border-radius: 14px; padding: 28px 24px; }
    .qr-box h3 { font-family: 'Cormorant Garamond', serif; font-size: 1.3rem; color: #fde68a; margin-bottom: 18px; }
    .qr-box img { border-radius: 12px; border: 3px solid rgba(255,215,0,0.3); max-width: 220px; padding: 8px; background: #fff; }
    .qr-link { margin-top: 16px; font-size: 0.8rem; color: rgba(243,232,255,0.6); word-break: break-all; }
    .qr-link a { color: #c4b5fd; text-decoration: underline; }
    .file-drop { position: relative; border: 2px dashed rgba(167,139,250,0.45); border-radius: 14px; padding: 36px 20px; cursor: pointer; transition: border-color 0.2s; margin-bottom: 16px; background: rgba(255,255,255,0.04); }
    .file-drop:hover { border-color: #fbbf24; background: rgba(251,191,36,0.05); }
    .file-drop input[type="file"] { position: absolute; inset: 0; opacity: 0; cursor: pointer; width: 100%; height: 100%; }
    .file-drop-icon { font-size: 2.4rem; display: block; margin-bottom: 10px; }
    .file-drop-text { font-size: 0.95rem; color: rgba(243,232,255,0.7); }
    .file-drop-sub { font-size: 0.78rem; color: rgba(243,232,255,0.4); margin-top: 4px; }
    #file-name-display { font-size: 0.82rem; color: #a78bfa; margin-top: 10px; min-height: 18px; }
    .limit-notice { font-size: 0.78rem; color: rgba(243,232,255,0.45); margin-bottom: 20px; line-height: 1.6; }
    .limit-notice strong { color: #fbbf24; }
    .alert { border-radius: 10px; padding: 14px 18px; font-size: 0.9rem; margin-bottom: 22px; text-align: left; display: flex; align-items: flex-start; gap: 10px; line-height: 1.5; }
    .alert-success { background: rgba(16,185,129,0.15); border: 1px solid rgba(16,185,129,0.4); color: #6ee7b7; }
    .alert-error   { background: rgba(239,68,68,0.15);  border: 1px solid rgba(239,68,68,0.4);  color: #fca5a5; }
    .badge { display: inline-block; background: rgba(251,191,36,0.15); border: 1px solid rgba(251,191,36,0.35); color: #fde68a; font-size: 0.75rem; font-weight: 700; letter-spacing: 0.06em; padding: 3px 10px; border-radius: 20px; margin-bottom: 20px; }
    .auth-status { font-size: 0.8rem; margin-bottom: 20px; padding: 10px 14px; border-radius: 8px; background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.1); }
    .auth-status.ok   { border-color: rgba(16,185,129,0.4); color: #6ee7b7; }
    .auth-status.need { border-color: rgba(251,191,36,0.4); color: #fde68a; }
    footer { position: relative; z-index: 1; text-align: center; margin-top: 18px; font-size: 0.75rem; color: rgba(243,232,255,0.3); }
  </style>
"""

ADMIN_HTML = """
<!DOCTYPE html>
<html lang="en">
<head><title>Event Setup — Celebrations</title>""" + BASE_STYLE + """</head>
<body>
  <div class="card">
    <span class="icon">🎊</span>
    <h1>Celebrations</h1>
    <p class="subtitle">Generate a secure guest photo upload link for your event</p>
    {% if not authorized %}
    <div class="auth-status need">⚠️ Not connected to Google Drive yet. Click below to connect.</div>
    <a href="/authorize" class="btn btn-google">
      <svg width="20" height="20" viewBox="0 0 48 48"><path fill="#EA4335" d="M24 9.5c3.5 0 6.6 1.2 9 3.2l6.7-6.7C35.7 2.5 30.2 0 24 0 14.7 0 6.7 5.4 2.7 13.3l7.8 6C12.4 13 17.8 9.5 24 9.5z"/><path fill="#4285F4" d="M46.5 24.5c0-1.6-.1-3.1-.4-4.5H24v8.5h12.7c-.6 3-2.3 5.5-4.8 7.2l7.5 5.8c4.4-4 6.9-10 6.9-17z"/><path fill="#FBBC05" d="M10.5 28.7A14.5 14.5 0 0 1 9.5 24c0-1.6.3-3.2.8-4.7l-7.8-6A24 24 0 0 0 0 24c0 3.9.9 7.6 2.6 10.8l7.9-6.1z"/><path fill="#34A853" d="M24 48c6.2 0 11.4-2 15.2-5.5l-7.5-5.8c-2 1.4-4.6 2.2-7.7 2.2-6.2 0-11.5-4.2-13.4-9.9l-7.9 6.1C6.6 42.5 14.7 48 24 48z"/></svg>
      Connect Your Google Drive
    </a>
    {% else %}
    <div class="auth-status ok">✅ Connected to Google Drive — ready to generate QR codes</div>
    <div class="steps">
      <div><span>1</span> Client shares their Google Drive folder with your Gmail as Editor</div>
      <div><span>2</span> Copy the Folder ID from the Drive URL and paste below</div>
      <div><span>3</span> Share the QR code with guests — valid for 24 hours</div>
    </div>
    <form method="POST">
      <label for="folder_id">Google Drive Folder ID</label>
      <input type="text" id="folder_id" name="folder_id"
             placeholder="e.g. 1GHrV4M9dzVAA4KnyX1eQO0JsTZxV5-z_" required>
      <button type="submit" class="btn btn-primary">✨ Generate QR Code</button>
    </form>
    {% if qr_code %}
    <div class="qr-box">
      <h3>🎉 Guest Upload QR Code</h3>
      <span class="badge">⏱ Valid for 24 Hours</span><br>
      <img src="data:image/png;base64,{{ qr_code }}" alt="QR Code">
      <div class="qr-link">Or share this link:<br>
        <a href="{{ link }}" target="_blank">{{ link }}</a>
      </div>
    </div>
    {% endif %}
    {% endif %}
  </div>
  <footer>Celebrations &mdash; Powered by Google Drive</footer>
</body>
</html>
"""

GUEST_HTML = """
<!DOCTYPE html>
<html lang="en">
<head><title>Share Your Photos — Celebrations</title>""" + BASE_STYLE + """
  <script>
    document.addEventListener('DOMContentLoaded', function () {
      var input = document.getElementById('photo-input');
      var display = document.getElementById('file-name-display');
      var btn = document.getElementById('upload-btn');
      if (input) {
        input.addEventListener('change', function () {
          if (this.files.length > 0) {
            var names = Array.from(this.files).map(function(f){ return f.name; });
            display.textContent = this.files.length === 1 ? names[0] : this.files.length + ' files selected: ' + names.slice(0,3).join(', ') + (names.length > 3 ? '…' : '');
          } else { display.textContent = ''; }
        });
      }
      var form = document.getElementById('upload-form');
      if (form) {
        form.addEventListener('submit', function () {
          if (btn) { btn.disabled = true; btn.textContent = '⏳ Uploading… please wait'; }
        });
      }
    });
  </script>
</head>
<body>
  <div class="card">
    <span class="icon">📸</span>
    <h1>Share Your Memories</h1>
    <p class="subtitle">Upload your photos from the celebration.<br>This link is valid for 24 hours.</p>
    {% if message %}
    <div class="alert alert-success"><span>✅</span><div>{{ message }}</div></div>
    {% endif %}
    {% if error %}
    <div class="alert alert-error"><span>⚠️</span><div>{{ error }}</div></div>
    {% endif %}
    <form method="POST" enctype="multipart/form-data" id="upload-form">
      <div class="file-drop">
        <input type="file" id="photo-input" name="photos" accept="image/*,video/*" multiple required>
        <span class="file-drop-icon">🖼️</span>
        <div class="file-drop-text">Tap to choose photos &amp; videos</div>
        <div class="file-drop-sub">JPG, PNG, HEIC, MP4, MOV and more</div>
        <div id="file-name-display"></div>
      </div>
      <div class="limit-notice">
        📦 <strong>Max 500 MB per upload.</strong><br>
        Please upload <strong>photos only</strong> — avoid large video files.<br>
        Only image and video files are accepted.
      </div>
      <button type="submit" class="btn btn-success" id="upload-btn">🚀 Upload to the Celebration</button>
    </form>
  </div>
  <footer>Celebrations &mdash; Powered by Google Drive</footer>
</body>
</html>
"""

EXPIRED_HTML = """
<!DOCTYPE html>
<html lang="en">
<head><title>Link Expired — Celebrations</title>""" + BASE_STYLE + """</head>
<body>
  <div class="card">
    <span class="icon">⏰</span>
    <h1>Link Expired</h1>
    <p class="subtitle">This upload link has expired or is invalid.<br>Please ask the event organiser for a new QR code.</p>
  </div>
  <footer>Celebrations &mdash; Powered by Google Drive</footer>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Error handlers
# ---------------------------------------------------------------------------
@app.errorhandler(413)
def request_too_large(e):
    return render_template_string(
        GUEST_HTML,
        error=f"Upload too large. Maximum is {MAX_UPLOAD_MB} MB."
    ), 413


# ---------------------------------------------------------------------------
# OAuth2 routes
# The state check is skipped on Vercel because sessions don't persist
# across serverless function invocations. Google's own CSRF protection
# on the token exchange is sufficient.
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# OAuth2 routes — manual implementation to avoid PKCE issues on Vercel
# ---------------------------------------------------------------------------
@app.route("/authorize")
def authorize():
    info = _get_google_client_info()
    params = {
        "client_id":     info["client_id"],
        "redirect_uri":  url_for("oauth_callback", _external=True),
        "response_type": "code",
        "scope":         " ".join(SCOPES),
        "access_type":   "offline",
        "prompt":        "consent",
    }
    auth_url = info["auth_uri"] + "?" + urlencode(params)
    return redirect(auth_url)


@app.route("/oauth_callback")
def oauth_callback():
    try:
        code = request.args.get("code")
        if not code:
            return "No authorization code received. <a href='/authorize'>Try again</a>", 400

        info = _get_google_client_info()
        redirect_uri = url_for("oauth_callback", _external=True)
        # Force HTTPS for Vercel
        if redirect_uri.startswith("http://") and os.environ.get("FLASK_ENV") == "production":
            redirect_uri = "https://" + redirect_uri[7:]

        # Exchange code for token directly — no PKCE, no session needed
        resp = http_requests.post(info["token_uri"], data={
            "code":          code,
            "client_id":     info["client_id"],
            "client_secret": info["client_secret"],
            "redirect_uri":  redirect_uri,
            "grant_type":    "authorization_code",
        })

        token_data = resp.json()
        if "error" in token_data:
            return f"Token exchange failed: {token_data}<br><a href='/authorize'>Try again</a>", 500

        # Build a Credentials object and save it
        creds = Credentials(
            token=token_data["access_token"],
            refresh_token=token_data.get("refresh_token"),
            token_uri=info["token_uri"],
            client_id=info["client_id"],
            client_secret=info["client_secret"],
            scopes=SCOPES,
        )
        _save_token(creds)
        return redirect(url_for("admin"))

    except Exception as e:
        app.logger.exception("OAuth callback failed")
        return f"Authorization failed: {str(e)}<br><a href='/authorize'>Try again</a>", 500


# ---------------------------------------------------------------------------
# Admin — QR generator
# ---------------------------------------------------------------------------
@app.route("/", methods=["GET", "POST"])
def admin():
    authorized = _load_token_json() is not None
    qr_base64  = None
    event_link = None

    if request.method == "POST" and authorized:
        folder_id = request.form.get("folder_id", "").strip()
        if folder_id:
            token      = s.dumps({"folder_id": folder_id})
            event_link = request.url_root + "upload/" + token

            qr = qrcode.QRCode(version=1, box_size=10, border=5)
            qr.add_data(event_link)
            qr.make(fit=True)
            img = qr.make_image(fill_color="black", back_color="white")
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            qr_base64 = base64.b64encode(buf.getvalue()).decode("utf-8")

    return render_template_string(
        ADMIN_HTML, authorized=authorized, qr_code=qr_base64, link=event_link
    )


# ---------------------------------------------------------------------------
# Guest upload
# ---------------------------------------------------------------------------
@app.route("/upload/<token>", methods=["GET", "POST"])
def upload(token):
    try:
        data      = s.loads(token, max_age=86400)
        folder_id = data["folder_id"]
    except (SignatureExpired, BadSignature, Exception):
        return render_template_string(EXPIRED_HTML), 410

    if request.method == "POST":
        files = request.files.getlist("photos")
        if not files or files[0].filename == "":
            return render_template_string(GUEST_HTML, error="No files selected.")

        rejected   = []
        safe_files = []

        for f in files:
            if f.filename == "":
                continue
            safe_name = secure_filename(f.filename)
            if not safe_name:
                rejected.append(f.filename)
                continue
            allowed, reason = is_file_allowed(safe_name, f.mimetype)
            if not allowed:
                rejected.append(f"{safe_name} ({reason})")
                continue
            safe_files.append((safe_name, f))

        if not safe_files:
            return render_template_string(
                GUEST_HTML,
                error="No valid files. " + ("; ".join(rejected) if rejected else "Only photos and videos accepted.")
            )

        try:
            drive_service  = get_drive_service()
            uploaded_count = 0
            for safe_name, f in safe_files:
                file_stream = io.BytesIO(f.read())
                media       = MediaIoBaseUpload(file_stream, mimetype=f.mimetype, resumable=False)
                file_meta   = {"name": safe_name, "parents": [folder_id]}
                drive_service.files().create(
                    body=file_meta, media_body=media, fields="id"
                ).execute()
                uploaded_count += 1

            msg = f"Successfully uploaded {uploaded_count} file(s)! Thank you for sharing your memories. 🎉"
            if rejected:
                msg += f" ({len(rejected)} file(s) skipped — not photos/videos.)"
            return render_template_string(GUEST_HTML, message=msg)

        except Exception:
            app.logger.exception("Drive upload failed")
            return render_template_string(
                GUEST_HTML,
                error="Upload failed. Please try again or contact the event organiser."
            )

    return render_template_string(GUEST_HTML)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
