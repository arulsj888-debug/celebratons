# Celebrations — Guest Photo Upload App

A secure web app for events (weddings, birthdays, functions) where guests can upload photos directly to the client's Google Drive by scanning a QR code. No app install needed for guests.

---

## How It Works

```
You (admin) → generate QR code for each event
     ↓
Guest scans QR → opens upload page in browser
     ↓
Guest selects photos → uploads
     ↓
Photos land in client's Google Drive folder instantly
```

---

## Features

- One QR code per event — valid for 24 hours
- Photos go directly into the client's Google Drive folder
- 500 MB upload limit per session
- Only image and video files accepted — all other file types blocked
- Filename sanitization — prevents path traversal attacks
- No public Drive access — folder stays private
- Works on any phone browser — no app install needed

---

## Tech Stack

- Python + Flask
- Google Drive API (OAuth2)
- itsdangerous (token-based QR links)
- qrcode + Pillow
- Deployed on Railway (not Vercel — Vercel has a 4.5 MB upload limit)

---

## Setup Guide

### 1. Clone the repo

```bash
git clone https://github.com/your-username/your-repo-name.git
cd your-repo-name
```

### 2. Create a virtual environment and install dependencies

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows
# or
source .venv/bin/activate     # Mac/Linux

pip install -r requirements.txt
```

---

### 3. Google Cloud Console Setup

#### Step 1 — Create a project
- Go to [console.cloud.google.com](https://console.cloud.google.com)
- Click the project dropdown → **New Project** → give it a name → **Create**

#### Step 2 — Enable Google Drive API
- Left menu → **APIs & Services → Library**
- Search **Google Drive API** → click it → **Enable**

#### Step 3 — Configure OAuth Consent Screen
- Left menu → **APIs & Services → OAuth consent screen** (or **Google Auth Platform**)
- Click **Branding** → fill in:
  - App name: anything (e.g. `Celebrations Photo Upload`)
  - User support email: your Gmail
- Click **Audience** → select **External**
- Click **Data Access** → add scope: `Google Drive API - .../auth/drive.file`
- Click **Audience** again → under **Test users** → add your Gmail
- Once ready for production → click **Publish App**

#### Step 4 — Create OAuth 2.0 Credentials
- Left menu → **Credentials** → **+ Create Credentials → OAuth 2.0 Client ID**
- Application type: **Web application**
- Name: anything
- Authorised JavaScript origins:
  ```
  http://localhost:5000
  https://your-production-domain.com
  ```
- Authorised redirect URIs:
  ```
  http://localhost:5000/oauth_callback
  https://your-production-domain.com/oauth_callback
  ```
- Click **Create** → **Download JSON**
- Rename the downloaded file to `credentials.json`
- Place it at `src/credentials.json`

> ⚠️ Never commit `credentials.json` to GitHub. It is already in `.gitignore`.

---

### 4. Run locally

```bash
python src/app.py
```

Open [http://localhost:5000](http://localhost:5000) in your browser.

Click **Connect Your Google Drive** → log in with your Gmail → Allow.

After connecting, a `token.json` is saved in `src/`. This is also gitignored.

---

### 5. Deploy to Railway (Recommended)

Vercel does NOT work for this app — it has a 4.5 MB serverless payload limit which blocks photo uploads.

**Railway has no upload size limit and runs a real persistent server.**

#### Step 1 — Push code to GitHub
```bash
git add .
git commit -m "initial commit"
git push
```

#### Step 2 — Deploy on Railway
- Go to [railway.app](https://railway.app) → sign in with GitHub
- Click **New Project** → **Deploy from GitHub repo** → select your repo
- Under **Settings** → set Start Command:
  ```
  python src/app.py
  ```
- Railway will give you a URL like `https://your-app.up.railway.app`

#### Step 3 — Add Environment Variables in Railway
Go to your project → **Variables** tab → add these:

| Key | Value |
|---|---|
| `SECRET_KEY` | any long random string — generate with `python -c "import secrets; print(secrets.token_hex(32))"` |
| `FLASK_ENV` | `production` |
| `GOOGLE_CREDENTIALS` | open `src/credentials.json` → copy entire contents → paste as one line |
| `GOOGLE_TOKEN` | see Step 5 below |

#### Step 4 — Update Google OAuth redirect URIs
Go back to Google Cloud Console → **Credentials → your OAuth Client → Edit**

Add your Railway URL:
- Authorised JavaScript origins: `https://your-app.up.railway.app`
- Authorised redirect URIs: `https://your-app.up.railway.app/oauth_callback`

Update `GOOGLE_CREDENTIALS` env var with the new downloaded credentials JSON.

#### Step 5 — Connect Google Drive and get the token
- Open your Railway app URL
- Click **Connect Your Google Drive** → log in → Allow
- Go to Railway → **Logs** tab
- Find the line that says:
  ```
  ========== COPY THIS INTO VERCEL ENV VAR 'GOOGLE_TOKEN' ==========
  ```
- Copy the JSON value → add it as `GOOGLE_TOKEN` environment variable in Railway
- Redeploy

---

### 6. How to use for each event

**What the client does:**
1. Creates a Google Drive folder
2. Shares it with your Gmail as **Editor**
3. Sends you the folder URL

**What you do:**
1. Copy the Folder ID from the URL — it's the part after `/folders/`:
   ```
   https://drive.google.com/drive/folders/FOLDER_ID_IS_HERE
   ```
2. Open your app URL → paste the Folder ID → click **Generate QR Code**
3. Share the QR code or link with guests

**What guests do:**
1. Scan the QR code with their phone camera
2. Select photos → tap Upload
3. Photos appear in the client's Drive folder instantly

---

## Security

| Layer | What it does |
|---|---|
| Server-side file type check | Only images and videos allowed — executables, scripts, zip files etc. are blocked |
| Filename sanitization | Strips path traversal characters from filenames |
| 500 MB upload limit | Prevents storage abuse |
| Encrypted tokens | Folder ID is sealed in a cryptographic token — never visible in the URL |
| Token expiry | QR code links expire after 24 hours |
| No public Drive access | Client's folder stays Restricted — only your app can write to it |
| Error sanitization | Stack traces and internal details never shown to users |

---

## Project Structure

```
your-repo/
├── src/
│   ├── app.py              # Main Flask application
│   └── credentials.json    # OAuth2 credentials (gitignored — create your own)
├── requirements.txt        # Python dependencies
├── vercel.json             # Vercel config (not recommended — use Railway)
├── .gitignore
├── .env.example            # Example environment variables
└── README.md
```

---

## Environment Variables Reference

| Variable | Required | Description |
|---|---|---|
| `SECRET_KEY` | Yes | Random secret for Flask sessions and token signing |
| `FLASK_ENV` | Yes | Set to `production` on server |
| `GOOGLE_CREDENTIALS` | Yes | Full contents of `credentials.json` as a single line |
| `GOOGLE_TOKEN` | Yes | OAuth token JSON — obtained after first Google login |

---

## Common Issues

**"Service Accounts do not have storage quota"**
You are using a service account. This app uses OAuth2 (your personal Google account), not a service account. Delete any service account credentials and create OAuth2 credentials instead.

**413 Payload Too Large on Vercel**
Vercel has a 4.5 MB limit. Switch to Railway.

**"Connect Your Google Drive" keeps looping**
The `GOOGLE_TOKEN` env var is not set. After first login, copy the token from logs and add it as an environment variable.

**Token expired**
The refresh token handles this automatically. If it fails, click Connect Your Google Drive again and repeat the token copy step.
