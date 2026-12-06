"""Civic Complaint Prioritizer - Flask backend. Run: python app.py"""
import os, re, uuid, math, time, random, sqlite3
from dotenv import load_dotenv
load_dotenv()   # reads LLM_API_KEY etc. from the .env file
from functools import wraps
from flask import Flask, request, jsonify, session, render_template, g, send_from_directory
from werkzeug.security import generate_password_hash, check_password_hash
import scoring, ai

BASE = os.path.dirname(os.path.abspath(__file__))
DB, UPLOADS = os.path.join(BASE, "civic.db"), os.path.join(BASE, "uploads")
os.makedirs(UPLOADS, exist_ok=True)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret")
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024          # 8 MB upload limit
ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_HASH = generate_password_hash(os.environ.get("ADMIN_PASSWORD", "admin123"))
SHOW_DEMO_OTP = os.environ.get("SHOW_DEMO_OTP", "1") == "1"  # no SMS service: OTP is returned/printed
OTPS = {}                                                   # phone -> (code, expiry time)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, phone TEXT UNIQUE, role TEXT DEFAULT 'citizen');
CREATE TABLE IF NOT EXISTS complaints(id INTEGER PRIMARY KEY, user_id INTEGER, title TEXT, description TEXT,
  category TEXT, ward TEXT, lat REAL, lng REAL, place TEXT, photo TEXT, affected INTEGER, status TEXT DEFAULT 'Not started',
  severity INTEGER, severity_reason TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS supports(complaint_id INTEGER, user_id INTEGER, PRIMARY KEY(complaint_id, user_id));
CREATE TABLE IF NOT EXISTS comments(id INTEGER PRIMARY KEY, complaint_id INTEGER, user_id INTEGER, text TEXT, created_at REAL);
"""

# ---------- database helpers ----------
def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(_):
    d = g.pop("db", None)
    if d:
        d.close()

def q(sql, args=(), one=False):
    rows = db().execute(sql, args).fetchall()
    return (rows[0] if rows else None) if one else rows

def run(sql, args=()):
    cur = db().execute(sql, args)
    db().commit()
    return cur.lastrowid

def init_db():
    con = sqlite3.connect(DB)
    con.executescript(SCHEMA)
    con.execute("INSERT OR IGNORE INTO users(phone, role) VALUES('admin','admin')")
    if con.execute("SELECT COUNT(*) FROM complaints").fetchone()[0] == 0:
        seed(con)
    con.commit()
    con.close()

def seed(con):
    """Sample data around Pune so the app is not empty on first run."""
    for i in range(90):
        con.execute("INSERT OR IGNORE INTO users(phone) VALUES(?)", (f"seed{i:03d}",))
    sample = [  # title, category, ward, description, affected, likes, comment, days, status, km
        ("Drain overflowing near school", "Drainage", "A", "Drain overflow flooding the road near a primary school, children wading through sewage.", 120, 85, "Same problem every monsoon.", 3, "In progress", .4),
        ("Street light flickering", "Street Lighting", "A", "Street light flickering at park lane.", 15, 54, None, 9, "Not started", .9),
        ("Garbage not collected", "Waste", "A", "Garbage not collected for a week, bad smell in the lane.", 60, 58, None, 7, "Pending", 1.3),
        ("Open manhole on main road", "Roads", "C", "Open manhole without cover on the main road, accident risk for two-wheelers.", 300, 10, "Bike slipped here yesterday.", 11, "Not started", 1.8),
        ("No water supply for 4 days", "Water Supply", "C", "No water supply for 4 days in the entire lane, elderly residents affected.", 200, 13, None, 4, "Pending", 2.2),
        ("Large pothole on lane", "Roads", "B", "Large pothole causing traffic slowdown.", 40, 18, None, 5, "Not started", 2.9),
        ("Sparking pole near bus stop", "Street Lighting", "B", "Live wire sparking from street light pole near the bus stop.", 150, 21, None, 2, "In progress", 3.5),
        ("Garbage dump near market", "Waste", "C", "Garbage dump overflowing near the vegetable market.", 250, 13, None, 6, "Not started", 4.2)]
    for i, (t, cat, w, d, aff, likes, com, days, st, km) in enumerate(sample):
        a = i * .7 + .3
        lat = 18.5204 + km * math.cos(a) / 111
        lng = 73.8567 + km * math.sin(a) / (111 * math.cos(math.radians(18.5204)))
        sev, _ = scoring.rule_severity(cat, t + " " + d)
        cid = con.execute("INSERT INTO complaints(user_id,title,description,category,ward,lat,lng,place,affected,status,severity,severity_reason,created_at) "
                          "VALUES(2,?,?,?,?,?,?,?,?,?,?,?,?)", (t, d, cat, w, lat, lng, "Sample location", aff, st, sev, "Keyword analysis (sample data).", time.time() - days * 86400)).lastrowid
        for u in range(3, 3 + likes):
            con.execute("INSERT OR IGNORE INTO supports VALUES(?,?)", (cid, u))
        if com:
            con.execute("INSERT INTO comments(complaint_id,user_id,text,created_at) VALUES(?,?,?,?)", (cid, 2, com, time.time()))

# ---------- helpers ----------
def login_required(role=None):
    def deco(f):
        @wraps(f)
        def w(*a, **k):
            if "uid" not in session:
                return jsonify(error="Please log in."), 401
            if role and session.get("role") != role:
                return jsonify(error="Not allowed."), 403
            return f(*a, **k)
        return w
    return deco

def haversine(a, b, c, d):
    r = math.radians
    p, qq = r(c - a), r(d - b)
    h = math.sin(p / 2) ** 2 + math.cos(r(a)) * math.cos(r(c)) * math.sin(qq / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))

BASE_Q = ("SELECT c.*, (SELECT COUNT(*) FROM supports s WHERE s.complaint_id=c.id) AS likes, "
          "(SELECT COUNT(*) FROM comments m WHERE m.complaint_id=c.id) AS ncom FROM complaints c ")

def ser(r, fair=True, lat=None, lng=None):
    cms = [x["text"] for x in reversed(q("SELECT text FROM comments WHERE complaint_id=? ORDER BY id DESC LIMIT 5", (r["id"],)))]
    liked = bool(q("SELECT 1 FROM supports WHERE complaint_id=? AND user_id=?", (r["id"], session.get("uid")), one=True))
    return {"id": r["id"], "title": r["title"], "description": r["description"], "category": r["category"], "ward": r["ward"],
            "ward_name": scoring.WARDS[r["ward"]]["name"], "lat": r["lat"], "lng": r["lng"], "place": r["place"],
            "photo": f"/uploads/{r['photo']}" if r["photo"] else None, "affected": r["affected"], "status": r["status"],
            "created_at": r["created_at"], "likes": r["likes"], "liked": liked, "comments": cms, "reason": r["severity_reason"],
            "priority": scoring.priority(r, r["likes"], r["ncom"], fair),
            "distance": round(haversine(lat, lng, r["lat"], r["lng"]), 1) if lat is not None else None}

def reanalyze(cid):
    r = q("SELECT * FROM complaints WHERE id=?", (cid,), one=True)
    if not r:
        return
    cms = [x["text"] for x in q("SELECT text FROM comments WHERE complaint_id=? ORDER BY id DESC LIMIT 10", (cid,))]
    likes = q("SELECT COUNT(*) n FROM supports WHERE complaint_id=?", (cid,), one=True)["n"]
    res = ai.analyze(r["title"], r["description"], r["category"], cms, likes=likes)
    run("UPDATE complaints SET severity=?, severity_reason=? WHERE id=?", (res["severity"], res["reason"], cid))

# ---------- pages ----------
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/admin")
def admin_page():
    return render_template("admin.html")

@app.route("/uploads/<path:name>")
def uploads(name):
    return send_from_directory(UPLOADS, name)

# ---------- citizen auth ----------
@app.post("/api/send-otp")
def send_otp():
    phone = (request.json or {}).get("phone", "")
    if not re.fullmatch(r"[6-9]\d{9}", phone):
        return jsonify(error="Enter a valid 10-digit mobile number."), 400
    code = str(random.randint(100000, 999999))
    OTPS[phone] = (code, time.time() + 300)
    print(f"[demo] OTP for {phone}: {code}")   # replace with a real SMS service later
    return jsonify(ok=True, demo_otp=code if SHOW_DEMO_OTP else None)

@app.post("/api/verify-otp")
def verify_otp():
    d = request.json or {}
    code, exp = OTPS.get(d.get("phone"), (None, 0))
    if not code or time.time() > exp or d.get("otp") != code:
        return jsonify(error="That OTP is wrong or expired."), 400
    OTPS.pop(d["phone"])
    run("INSERT OR IGNORE INTO users(phone) VALUES(?)", (d["phone"],))
    u = q("SELECT * FROM users WHERE phone=?", (d["phone"],), one=True)
    session.update(uid=u["id"], role="citizen", phone=u["phone"])
    return jsonify(ok=True)

@app.get("/api/me")
def me():
    return jsonify(role=session.get("role"), phone=session.get("phone"))

@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify(ok=True)

# ---------- citizen complaints ----------
@app.get("/api/complaints/nearby")
@login_required()
def nearby():
    lat, lng = float(request.args["lat"]), float(request.args["lng"])
    out = [ser(r, True, lat, lng) for r in q(BASE_Q)]
    return jsonify(sorted([c for c in out if c["distance"] <= 5], key=lambda c: c["distance"]))

@app.get("/api/my-complaints")
@login_required()
def mine():
    return jsonify([ser(r) for r in q(BASE_Q + "WHERE c.user_id=? ORDER BY c.created_at DESC", (session["uid"],))])

@app.post("/api/complaints")
@login_required()
def create():
    f = request.form
    title, desc = f.get("title", "").strip()[:120], f.get("description", "").strip()[:1500]
    if not title or not desc or f.get("category") not in scoring.CATS or f.get("ward") not in scoring.WARDS:
        return jsonify(error="Title, description, category and ward are required."), 400
    try:
        lat, lng, aff = float(f["lat"]), float(f["lng"]), max(1, int(f.get("affected", 1)))
    except (KeyError, ValueError):
        return jsonify(error="Location is missing. Allow location or place the pin."), 400
    photo = None
    file = request.files.get("photo")
    if file and file.filename:
        ext = file.filename.rsplit(".", 1)[-1].lower()
        if ext not in {"jpg", "jpeg", "png", "webp"}:
            return jsonify(error="Photo must be a jpg, png or webp image."), 400
        photo = f"{uuid.uuid4().hex}.{ext}"
        file.save(os.path.join(UPLOADS, photo))
    res = ai.analyze(title, desc, f["category"], [])
    cid = run("INSERT INTO complaints(user_id,title,description,category,ward,lat,lng,place,photo,affected,severity,severity_reason,created_at) "
              "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (session["uid"], title, desc, f["category"], f["ward"], lat, lng,
              f.get("place", "").strip()[:150] or "Pinned on map", photo, aff, res["severity"], res["reason"], time.time()))
    return jsonify(ser(q(BASE_Q + "WHERE c.id=?", (cid,), one=True))), 201

@app.post("/api/complaints/<int:cid>/support")
@login_required()
def support(cid):
    if not q("SELECT 1 FROM complaints WHERE id=?", (cid,), one=True):
        return jsonify(error="Complaint not found."), 404
    if q("SELECT 1 FROM supports WHERE complaint_id=? AND user_id=?", (cid, session["uid"]), one=True):
        run("DELETE FROM supports WHERE complaint_id=? AND user_id=?", (cid, session["uid"]))
    else:
        run("INSERT INTO supports VALUES(?,?)", (cid, session["uid"]))
    reanalyze(cid)
    return jsonify(ok=True)

@app.post("/api/complaints/<int:cid>/comments")
@login_required()
def comment(cid):
    if not q("SELECT 1 FROM complaints WHERE id=?", (cid,), one=True):
        return jsonify(error="Complaint not found."), 404
    text = (request.json or {}).get("text", "").strip()[:300]
    if not text:
        return jsonify(error="Comment is empty."), 400
    run("INSERT INTO comments(complaint_id,user_id,text,created_at) VALUES(?,?,?,?)", (cid, session["uid"], text, time.time()))
    reanalyze(cid)
    return jsonify(ok=True)

# ---------- admin ----------
@app.post("/api/admin/login")
def admin_login():
    d = request.json or {}
    if d.get("username") == ADMIN_USER and check_password_hash(ADMIN_HASH, d.get("password", "")):
        u = q("SELECT id FROM users WHERE phone='admin'", one=True)
        session.update(uid=u["id"], role="admin", phone="admin")
        return jsonify(ok=True)
    return jsonify(error="Wrong username or password."), 401

@app.get("/api/admin/complaints")
@login_required("admin")
def admin_list():
    fair = request.args.get("fair", "1") == "1"
    rows = [ser(r, fair) for r in q(BASE_Q)]
    rows.sort(key=lambda c: (c["status"] == "Resolved", -c["priority"]["score"]))
    return jsonify(rows)

@app.patch("/api/admin/complaints/<int:cid>/status")
@login_required("admin")
def set_status(cid):
    s = (request.json or {}).get("status")
    if s not in scoring.STATUSES:
        return jsonify(error="Invalid status."), 400
    run("UPDATE complaints SET status=? WHERE id=?", (s, cid))
    return jsonify(ok=True)

@app.get("/api/admin/ai-status")
@login_required("admin")
def ai_status():
    return jsonify(ai.status())

@app.get("/api/admin/fairness")
@login_required("admin")
def fairness():
    rows = q(BASE_Q)
    out = []
    for w, info in scoring.WARDS.items():
        rs = [r for r in rows if r["ward"] == w]
        if rs:
            avg = lambda fair: round(sum(scoring.priority(r, r["likes"], r["ncom"], fair)["score"] for r in rs) / len(rs), 1)
            out.append({"ward": info["name"], "population": info["population"], "internet": round(info["internet"] * 100),
                        "complaints": len(rs), "avg_likes": round(sum(r["likes"] for r in rs) / len(rs), 1),
                        "avg_raw": avg(False), "avg_fair": avg(True)})
    return jsonify(out)

init_db()
if __name__ == "__main__":
    app.run(debug=True)
