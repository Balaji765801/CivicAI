# Civic Complaint Prioritizer (Flask + SQLite + Leaflet)

## Run it
```
pip install -r requirements.txt
python app.py
```
Open http://127.0.0.1:5000 (citizens) and http://127.0.0.1:5000/admin (admin).
The database `civic.db` and sample complaints (around Pune) are created automatically on first run.
To reset everything, stop the app and delete `civic.db` and the files in `uploads/`.

## Logins
- Citizen: any 10-digit number starting 6-9. The OTP is shown on screen and printed in the terminal (no SMS service).
- Admin: admin / admin123. Change with `ADMIN_USER`, `ADMIN_PASSWORD`, `SECRET_KEY` environment variables.

## AI severity (OpenAI or Grok): just edit the `.env` file
Open `.env`, paste your key after `LLM_API_KEY=` and save. That's all.
- OpenAI key (`sk-...`) works as is. Grok key (`xai-...`) is detected automatically.
- No key? The app still runs using keyword rules. The admin page shows which mode is active.
- Optional: `LLM_MODEL=` to pick a model (check your provider's docs for current names).
- The key stays on the server in `.env`. Never put it in the HTML/JS files, and don't upload `.env` to GitHub (already in `.gitignore`).

## Files
- `.env` your API key | `app.py` routes and database | `scoring.py` priority + fairness | `ai.py` LLM call
- `templates/index.html` citizen page | `templates/admin.html` admin page
- `static/common.js` shared card/API code | `static/style.css`

## Notes
- Maps need internet (Leaflet and OpenStreetMap tiles load from the web).
- Browsers allow location only on https or http://localhost / 127.0.0.1.
- This is a prototype: no real SMS, no rate limiting, no photo moderation.
