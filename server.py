import time, secrets
ACTIVATION_KEYS = {}
ADMIN_SECRET = "const/4 0x1,punamraj"

def _get_req_tier():
    data = request.get_json(silent=True) or {}
    return (data.get("tier") or request.form.get("tier") or request.args.get("tier") or "Free").strip()

def _is_video_req():
    data = request.get_json(silent=True) or {}
    prompt = str(data.get("prompt") or data.get("message") or request.form.get("prompt") or "").lower()
    mtype = str(data.get("type") or request.form.get("type") or "").lower()
    has_vid_file = any(f.filename.lower().endswith((".mp4", ".mov", ".mkv", ".webm")) for f in request.files.values())
    return (mtype == "video") or any(w in prompt for w in ("video", ".mp4", "reel")) or has_vid_file

from flask_cors import CORS
import os, json, time, base64, io
from collections import Counter
from flask import Flask, request, jsonify, send_from_directory
from PIL import Image, ImageEnhance, ImageOps

app = Flask(__name__)
CORS(app)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MEDIA_DIR = os.path.join(BASE_DIR, "media")
MEM_FILE = os.path.join(BASE_DIR, "memories.json")
KEYS_FILE = os.path.join(BASE_DIR, "keys.json")
os.makedirs(MEDIA_DIR, exist_ok=True)

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()

def load_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default

def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

# Default demo 24h keys (if keys.json missing)
if not os.path.exists(KEYS_FILE):
    now = time.time()
    save_json(KEYS_FILE, {
        "ZZ-MAX-24H": {"tier": "max", "created_at": now, "expires_at": now + 86400}
    })

@app.route("/health", methods=["GET"])
def health():
    mems = load_json(MEM_FILE, [])
    keys = load_json(KEYS_FILE, {})
    return jsonify({
        "status": "ok",
        "gemini_key_set": bool(GEMINI_API_KEY),
        "memories_count": len(mems),
        "keys_count": len(keys)
    })

def call_gemini(prompt, memories):
    if not GEMINI_API_KEY:
        return None
    import urllib.request, urllib.error

    sys_txt = (
        "You are ZzSYSTEM AI, a highly intelligent, sharp, and friendly Indian AI assistant. "
        "You understand all languages (Hindi, English, Hinglish, Bengali, Odia, etc.) and always reply in the same language/style the user speaks. "
        "Follow the conversation context closely, understand user intent, and give clear, actionable, concise replies suitable for voice output."
    )
    if memories:
        sys_txt += "\nSaved user memories:\n" + "\n".join(f"- {m}" for m in memories[-20:])

    # Fast, working models confirmed on this API key
    tier = _get_req_tier()
    if tier == "Max":
        models = [
            "gemini-2.5-pro",
            "gemini-2.5-flash",
            "gemini-flash-lite-latest",
            "gemini-3.5-flash-lite",
        ]
    elif tier == "Pro":
        models = [
            "gemini-2.5-flash",
            "gemini-flash-lite-latest",
            "gemini-3.5-flash-lite",
        ]
    else:
        models = [
            "gemini-flash-lite-latest",
            "gemini-3.5-flash-lite",
            "gemini-3.1-flash-lite",
            "gemini-2.5-flash-lite",
        ]
    body = json.dumps({
        "contents": [{"parts": [{"text": f"{sys_txt}\n\nUser: {prompt}"}]}]
    }).encode("utf-8")

    last_err = ""
    for model in models:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
            req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data["candidates"][0]["content"]["parts"][0]["text"].strip()
        except urllib.error.HTTPError as e:
            last_err = f"{model}: HTTP {e.code}"
            continue
        except Exception as e:
            last_err = f"{model}: {e}"
            continue

    print("GEMINI ALL MODELS FAILED:", last_err)
    return None

@app.route("/chat", methods=["POST"])
def chat():
    data = request.get_json(silent=True) or {}
    msg = (data.get("message") or data.get("prompt") or "").strip()
    low = msg.lower()
    mems = load_json(MEM_FILE, [])

    if low.startswith("remember:"):
        item = msg.split(":", 1)[1].strip()
        if item:
            mems.append(item)
            save_json(MEM_FILE, mems)
            return jsonify({"reply": f"Saved to memory: {item}"})
        return jsonify({"reply": "Kya save karna hai? Format: remember: <baat>"})

    if low == "show memories":
        if not mems:
            return jsonify({"reply": "Abhi koi memory saved nahi hai."})
        return jsonify({"reply": "Saved memories:\n" + "\n".join(f"{i+1}. {m}" for i, m in enumerate(mems))})

    if low.startswith("forget:"):
        q = msg.split(":", 1)[1].strip().lower()
        new_mems = [m for m in mems if q not in m.lower()]
        save_json(MEM_FILE, new_mems)
        return jsonify({"reply": f"Deleted {len(mems) - len(new_mems)} matching memory item(s)."})

    ai = call_gemini(msg, mems)
    if ai:
        return jsonify({"reply": ai})
    return jsonify({"reply": f"ZzSYSTEM online hai! Aapne kaha: '{msg}'. (Full AI replies ke liye GEMINI_API_KEY set karo.)"})

@app.route("/analyze-colour", methods=["POST"])
def analyze_colour():
    data = request.get_json(silent=True) or {}
    hist = data.get("history", [])
    if not hist:
        return jsonify({"analysis": "No data yet."})
    sizes = Counter(h.get("size", "") for h in hist)
    cols = Counter(h.get("colour", "") for h in hist)
    last_s = hist[-1].get("size", "")
    streak = 0
    for h in reversed(hist):
        if h.get("size") == last_s:
            streak += 1
        else:
            break
    summary = (
        f"Total: {len(hist)} | Big: {sizes['Big']} | Small: {sizes['Small']} | "
        f"R:{cols['Red']} G:{cols['Green']} V:{cols['Violet']} | "
        f"Current Streak: {streak}x {last_s}"
    )
    return jsonify({"analysis": summary})

@app.route("/edit-media", methods=["POST"])
def edit_media():
    if _get_req_tier() == "Free" and _is_video_req():
        return jsonify({"ok": False, "reply": "🔒 Video edit/generation is locked on the Free plan. Upgrade to Pro or Max!", "error": "Video locked on Free plan"}), 403
    data = request.get_json(silent=True) or {}
    b64 = (data.get("image_base64") or "").strip()
    prompt = (data.get("prompt") or data.get("message") or "").lower()
    if not b64:
        return jsonify({"reply": "Pehle '+' se ek photo pick karo!"})
    try:
        raw = base64.b64decode(b64)
        img = Image.open(io.BytesIO(raw)).convert("RGB")
        if "golden" in prompt:
            r, g, b = img.split()
            r = r.point(lambda i: min(255, int(i * 1.15)))
            g = g.point(lambda i: min(255, int(i * 1.04)))
            b = b.point(lambda i: int(i * 0.82))
            img = Image.merge("RGB", (r, g, b))
            img = ImageEnhance.Contrast(img).enhance(1.1)
        elif "vintage" in prompt:
            img = ImageOps.colorize(ImageOps.grayscale(img), "#2b1d0e", "#f4e1c1")
        elif "cinematic" in prompt:
            img = ImageEnhance.Contrast(img).enhance(1.25)
            img = ImageEnhance.Color(img).enhance(0.85)
        elif "dream" in prompt:
            img = ImageEnhance.Brightness(img).enhance(1.12)
            img = ImageEnhance.Color(img).enhance(1.2)
        else:
            img = ImageEnhance.Sharpness(img).enhance(1.2)
            img = ImageEnhance.Contrast(img).enhance(1.08)

        fname = f"ZzEDIT_{int(time.time() * 1000)}.jpg"
        out_path = os.path.join(MEDIA_DIR, fname)
        img.save(out_path, "JPEG", quality=92)
        return jsonify({"output_path": out_path, "reply": "Edit ready! Tap image to zoom or Download."})
    except Exception as e:
        return jsonify({"reply": f"Edit error: {e}"})

@app.route("/generate-media", methods=["POST"])
def generate_media():
    if _get_req_tier() == "Free" and _is_video_req():
        return jsonify({"ok": False, "reply": "🔒 Video edit/generation is locked on the Free plan. Upgrade to Pro or Max!", "error": "Video locked on Free plan"}), 403
    return jsonify({"reply": "Image generation endpoint ready hai. Photo edit karne ke liye '+' se image select karo!"})

@app.route("/media/<path:filename>", methods=["GET"])
def serve_media(filename):
    return send_from_directory(MEDIA_DIR, filename)

@app.route("/yt-first", methods=["GET"])
def yt_first():
    import urllib.request, urllib.parse, re, json
    q = (request.args.get("q") or "").strip()
    if not q:
        return jsonify({"video_id": ""})

    # 1. Gemini se speech-to-text spelling fix (phela loves -> pehla lafz, riha -> reha)
    fixed_q = q
    if GEMINI_API_KEY:
        try:
            fix_prompt = (
                "Fix any speech-to-text spelling mistakes in this Indian/Hindi/Hinglish/English YouTube song query. "
                "Return ONLY the clean corrected song search query (no quotes, no explanation). "
                f"Input: {q}"
            )
            url_fix = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-lite-latest:generateContent?key={GEMINI_API_KEY}"
            body = json.dumps({"contents": [{"parts": [{"text": fix_prompt}]}]}).encode("utf-8")
            req_fix = urllib.request.Request(url_fix, data=body, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req_fix, timeout=4) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                cand = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                if cand and len(cand) < 80:
                    print(f"YT FIXED: '{q}' -> '{cand}'")
                    fixed_q = cand
        except Exception as e:
            print("YT FIX ERR:", e)

    # 2. YouTube search se top 5 non-ad video IDs + titles nikaalo
    try:
        url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote(fixed_q)
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        html = urllib.request.urlopen(req, timeout=6).read().decode("utf-8", errors="ignore")

        matches = re.findall(r'"videoRenderer":\{"videoId":"([a-zA-Z0-9_-]{11})".*?"title":\{"runs":\[\{"text":"([^"]+)"', html)
        if not matches:
            m = re.search(r'"videoId":"([a-zA-Z0-9_-]{11})"', html)
            if m:
                return jsonify({"video_id": m.group(1), "url": f"https://www.youtube.com/watch?v={m.group(1)}", "query": fixed_q})
            return jsonify({"video_id": ""})

        top = matches[:5]
        chosen_id = top[0][0]

        # 3. Gemini se exact official song choose karwao (remix/wrong song skip)
        if GEMINI_API_KEY and len(top) > 1:
            try:
                opts = "\n".join(f"{i+1}. {t} (id:{vid})" for i, (vid, t) in enumerate(top))
                pick_prompt = (
                    f"User wants the song: '{fixed_q}'.\n"
                    f"Pick the BEST matching official song from this list:\n{opts}\n"
                    "Reply with ONLY the number (1 to 5)."
                )
                url_pick = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-lite-latest:generateContent?key={GEMINI_API_KEY}"
                body = json.dumps({"contents": [{"parts": [{"text": pick_prompt}]}]}).encode("utf-8")
                req_pick = urllib.request.Request(url_pick, data=body, headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req_pick, timeout=4) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    num_txt = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                    idx = int(re.search(r'[1-5]', num_txt).group(0)) - 1
                    chosen_id = top[idx][0]
            except Exception as e:
                print("YT PICK ERR:", e)

        return jsonify({"video_id": chosen_id, "url": f"https://www.youtube.com/watch?v={chosen_id}", "query": fixed_q})
    except Exception as e:
        print("YT_FIRST ERR:", e)
    return jsonify({"video_id": ""})

HIST_FILE = os.path.join(BASE_DIR, "history.json")

def load_history():
    try:
        if os.path.exists(HIST_FILE):
            with open(HIST_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return []

def save_history(items):
    try:
        with open(HIST_FILE, "w", encoding="utf-8") as f:
            json.dump(items[-100:], f, ensure_ascii=False, indent=2)
    except Exception as e:
        print("HIST SAVE ERR:", e)

@app.route("/memories", methods=["GET", "POST", "DELETE"])
def memories_api():
    mems = load_memories()
    if request.method == "GET":
        return jsonify({"memories": mems})
    data = request.get_json(silent=True) or {}
    if request.method == "POST":
        text = (data.get("text") or "").strip()
        if text and text not in mems:
            mems.append(text)
            save_memories(mems)
        return jsonify({"ok": True, "memories": mems})
    if request.method == "DELETE":
        idx = data.get("index", None)
        if idx is not None and isinstance(idx, int) and 0 <= idx < len(mems):
            mems.pop(idx)
            save_memories(mems)
        elif data.get("clear"):
            mems = []
            save_memories(mems)
        return jsonify({"ok": True, "memories": mems})

@app.route("/history", methods=["GET", "POST", "DELETE"])
def history_api():
    hist = load_history()
    if request.method == "GET":
        return jsonify({"history": hist})
    data = request.get_json(silent=True) or {}
    if request.method == "POST":
        user_msg = (data.get("user") or "").strip()
        ai_msg = (data.get("ai") or "").strip()
        if user_msg or ai_msg:
            import time
            hist.append({"user": user_msg, "ai": ai_msg, "ts": int(time.time())})
            save_history(hist)
        return jsonify({"ok": True, "count": len(hist)})
    if request.method == "DELETE":
        save_history([])
        return jsonify({"ok": True, "history": []})

SETTINGS_FILE = os.path.join(BASE_DIR, "settings.json")

def load_settings():
    try:
        if os.path.exists(SETTINGS_FILE):
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return {
        "nickname": "Raj",
        "language": "Hinglish",
        "personality": "Friendly, smart, concise AI assistant",
        "save_history": True,
        "web_search": True,
        "higher_intel": False,
        "appearance": "Dark Purple"
    }

def save_settings(d):
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print("SETTINGS SAVE ERR:", e)

@app.route("/settings", methods=["GET", "POST"])
def settings_route():
    if request.method == "GET":
        return jsonify(load_settings())
    data = request.get_json(silent=True) or {}
    cur = load_settings()
    cur.update(data)
    save_settings(cur)
    return jsonify({"ok": True, "settings": cur})

@app.route("/export-data", methods=["GET"])
def export_data():
    return jsonify({
        "settings": load_settings(),
        "memories": load_memories(),
        "history": load_history() if "load_history" in globals() else []
    })

# === Razorpay Payment Integration ===
import hmac, hashlib, time, requests

RAZORPAY_KEY_ID = os.environ.get("RAZORPAY_KEY_ID", "")
RAZORPAY_KEY_SECRET = os.environ.get("RAZORPAY_KEY_SECRET", "")
RAZORPAY_WEBHOOK_SECRET = os.environ.get("RAZORPAY_WEBHOOK_SECRET", "zz_wh_secret_2027")

PLAN_PRICES = {
    "Pro": 29900,  # Rs 299 in paise
    "Max": 49900,  # Rs 499 in paise
}

USER_PLANS = {}

@app.route("/create-order", methods=["POST"])
def create_order():
    data = request.get_json(silent=True) or {}
    user_id = str(data.get("user_id", "")).strip()
    plan = str(data.get("plan", "")).strip()

    if not user_id or plan not in PLAN_PRICES:
        return jsonify({"ok": False, "error": "Invalid user_id or plan"}), 400
    if not RAZORPAY_KEY_ID or not RAZORPAY_KEY_SECRET:
        return jsonify({"ok": False, "error": "Razorpay keys not configured on server"}), 500

    amount = PLAN_PRICES[plan]
    payload = {
        "amount": amount,
        "currency": "INR",
        "receipt": f"zz_{user_id[:12]}_{int(time.time())}",
        "notes": {"user_id": user_id, "plan": plan},
    }
    try:
        r = requests.post(
            "https://api.razorpay.com/v1/orders",
            auth=(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET),
            json=payload,
            timeout=15,
        )
        res = r.json()
        if r.status_code in (200, 201) and "id" in res:
            return jsonify({
                "ok": True,
                "order_id": res["id"],
                "amount": res["amount"],
                "currency": res.get("currency", "INR"),
                "key_id": RAZORPAY_KEY_ID,
            })
        return jsonify({"ok": False, "error": res.get("error", {}).get("description", "Order failed")}), 400
    except Exception as e:
        shutil.rmtree(frames_dir, ignore_errors=True)
        if os.path.exists(in_path):
            try: os.remove(in_path)
            except OSError: pass
        shutil.rmtree(frames_dir, ignore_errors=True)
        if os.path.exists(in_path):
            try: os.remove(in_path)
            except OSError: pass
        return jsonify({"ok": False, "error": str(e)}), 500

@app.route("/razorpay-webhook", methods=["POST"])
def razorpay_webhook():
    raw_body = request.get_data()
    sig = request.headers.get("X-Razorpay-Signature", "")
    expected = hmac.new(
        RAZORPAY_WEBHOOK_SECRET.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(expected, sig):
        return jsonify({"ok": False, "error": "Invalid signature"}), 400

    event = request.get_json(silent=True) or {}
    ev_type = event.get("event", "")
    if ev_type in ("payment.captured", "order.paid"):
        entity = (
            event.get("payload", {}).get("payment", {}).get("entity", {})
            or event.get("payload", {}).get("order", {}).get("entity", {})
        )
        notes = entity.get("notes", {}) or {}
        user_id = notes.get("user_id")
        plan = notes.get("plan")
        if user_id and plan in PLAN_PRICES:
            USER_PLANS[user_id] = {
                "plan": plan,
                "updated_at": int(time.time()),
            }
    return jsonify({"ok": True})

@app.route("/my-plan", methods=["GET"])
def my_plan():
    user_id = str(request.args.get("user_id", "")).strip()
    info = USER_PLANS.get(user_id, {"plan": "Free"})
    return jsonify({"ok": True, "user_id": user_id, **info})

@app.route("/admin/generate-key", methods=["GET"])
def admin_generate_key():
    secret = request.args.get("secret", "")
    plan = request.args.get("plan", "Pro")
    if secret != ADMIN_SECRET:
        return jsonify({"ok": False, "error": "Unauthorized"}), 403
    if plan not in ("Pro", "Max"):
        plan = "Pro"
    now = time.time()
    key = f"ZZ-{plan.upper()}-{secrets.token_hex(3).upper()}"
    expires_at = now + 86400
    keys = load_json(KEYS_FILE, {})
    keys[key] = {"tier": plan, "created_at": now, "expires_at": expires_at}
    save_json(KEYS_FILE, keys)
    return jsonify({"ok": True, "key": key, "plan": plan, "expires_in": "24 hours"})

@app.route("/app-update", methods=["GET"])
def app_update():
    return jsonify({
        "ok": True,
        "latest_version_code": 2,
        "latest_version_name": "1.0.1",
        "force_update": True,
        "apk_url": "https://github.com/zzsystem0007/ZzSYSTEM0007/releases/latest/download/ZzSYSTEM_updated.apk",
        "notes": "Activation key dialog fix aur UI update",
    })

@app.route("/verify-key", methods=["GET", "POST"])
def verify_key():
    data = request.get_json(silent=True) or {}
    key = (
        data.get("key")
        or request.form.get("key")
        or request.args.get("key")
        or ""
    ).strip().upper()
    if not key:
        return jsonify({"valid": False, "message": "Key enter karo"}), 400
    keys = load_json(KEYS_FILE, {})
    entry = keys.get(key)
    if not isinstance(entry, dict):
        return jsonify({"valid": False, "message": "Invalid key"}), 404
    expires_at = entry.get("expires_at")
    if expires_at is not None and time.time() > float(expires_at):
        return jsonify({"valid": False, "tier": "Expired", "message": "Key expired"}), 403
    raw_tier = str(entry.get("tier") or "pro").strip().lower()
    tier_map = {"free": "Free", "pro": "Pro", "max": "Max"}
    tier = tier_map.get(raw_tier, raw_tier.capitalize())
    return jsonify({"valid": True, "tier": tier, "message": f"Activated: {tier}"}), 200

# === EYE.PY SECTION ===
import math
import shutil
import subprocess
import uuid
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from flask import jsonify, request, send_from_directory

ASCII_CHARS = " .:-=+*#%@"
EYE_OUT_DIR = os.path.join(BASE_DIR, "media", "eye_py")
os.makedirs(EYE_OUT_DIR, exist_ok=True)

def _eye_zoom_crop(bgr_frame, progress, max_zoom=1.22, pan_amp=0.06):
    h, w = bgr_frame.shape[:2]
    ease = 0.5 - 0.5 * math.cos(math.pi * max(0.0, min(1.0, progress)))
    zoom = 1.0 + (max_zoom - 1.0) * ease
    cw = max(1, int(w / zoom))
    ch = max(1, int(h / zoom))
    cx = int((w - cw) * (0.5 + pan_amp * math.sin(2.0 * math.pi * progress)))
    cy = int((h - ch) * (0.5 + pan_amp * math.cos(2.0 * math.pi * progress)))
    cx = max(0, min(w - cw, cx))
    cy = max(0, min(h - ch, cy))
    return bgr_frame[cy:cy + ch, cx:cx + cw]

def _render_ascii_frame(bgr_frame, cols=96, cell_w=8, cell_h=12, scan_y=None, pulse=1.0):
    h, w = bgr_frame.shape[:2]
    rows = max(12, int((h / max(1, w)) * cols * (cell_w / cell_h)))
    small_bgr = cv2.resize(bgr_frame, (cols, rows), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32) * pulse
    gray = np.clip(gray, 0, 255).astype(np.uint8)

    canvas = Image.new("RGB", (cols * cell_w, rows * cell_h), (4, 6, 12))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default()

    idx = (gray.astype(np.float32) / 255.0 * (len(ASCII_CHARS) - 1)).astype(np.int32)
    scan_row = int(scan_y * rows) if scan_y is not None else -999

    for r in range(rows):
        y = r * cell_h
        near_scan = abs(r - scan_row) <= 1
        for c in range(cols):
            ch = ASCII_CHARS[idx[r, c]]
            b, g, r_ch = small_bgr[r, c]
            if near_scan:
                glyph = "=" if ch == " " else ch
                fg = (min(255, int(r_ch) + 90), min(255, int(g) + 120), 255)
                draw.text((c * cell_w, y), glyph, fill=fg, font=font)
            elif ch != " ":
                fg = (max(35, int(r_ch)), max(35, int(g)), max(35, int(b)))
                draw.text((c * cell_w, y), ch, fill=fg, font=font)
    return canvas

def _detect_is_image(filename, mimetype):
    ext = os.path.splitext(filename or "")[1].lower()
    if ext in {".jpg", ".jpeg", ".png", ".webp", ".bmp"}:
        return True
    if ext in {".mp4", ".mov", ".mkv", ".webm", ".avi", ".3gp"}:
        return False
    return (mimetype or "").lower().startswith("image/")

@app.route("/eye-py", methods=["POST"])
def eye_py_generate():
    uploaded = request.files.get("file") or request.files.get("media")
    if not uploaded or not uploaded.filename:
        return jsonify({"ok": False, "error": "Video ya photo file bhejo"}), 400

    job_id = uuid.uuid4().hex[:10]
    ext = os.path.splitext(uploaded.filename)[1].lower()
    is_image = _detect_is_image(uploaded.filename, uploaded.mimetype)
    if not ext:
        ext = ".png" if is_image else ".mp4"

    in_path = os.path.join(EYE_OUT_DIR, f"in_{job_id}{ext}")
    frames_dir = os.path.join(EYE_OUT_DIR, f"frames_{job_id}")
    os.makedirs(frames_dir, exist_ok=True)
    uploaded.save(in_path)

    cols = max(48, min(96, int(request.form.get("cols", 72))))
    slow_factor = max(1.0, min(3.0, float(request.form.get("slow_factor", 1.6))))
    max_zoom = max(1.05, min(1.5, float(request.form.get("zoom", 1.22))))

    try:
        if is_image:
            img = cv2.imread(in_path)
            if img is None:
                return jsonify({"ok": False, "error": "Photo read nahi ho saki"}), 400
            fps = 16.0
            total = 48
            for i in range(total):
                progress = i / max(1, total - 1)
                cropped = _eye_zoom_crop(img, progress, max_zoom=max_zoom, pan_amp=0.07)
                pulse = 0.92 + 0.14 * math.sin(2.0 * math.pi * progress)
                scan_y = (progress * 1.4) % 1.0
                rendered = _render_ascii_frame(cropped, cols=cols, scan_y=scan_y, pulse=pulse)
                rendered.save(os.path.join(frames_dir, f"frame_{i:05d}.png"))
        else:
            cap = cv2.VideoCapture(in_path)
            if not cap.isOpened():
                return jsonify({"ok": False, "error": "Video open nahi ho saka"}), 400
            src_fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
            fps = min(30.0, max(15.0, src_fps))
            raw_frames = []
            while len(raw_frames) < 48:
                ok, frame = cap.read()
                if not ok:
                    break
                raw_frames.append(frame)
            cap.release()
            if not raw_frames:
                return jsonify({"ok": False, "error": "Video mein frames nahi mile"}), 400

            steps = max(1, min(2, int(round(slow_factor))))
            out_idx = 0
            total_est = max(1, len(raw_frames) * steps)
            for i in range(len(raw_frames)):
                f_curr = raw_frames[i]
                f_next = raw_frames[min(len(raw_frames) - 1, i + 1)]
                for s in range(steps):
                    alpha = s / float(steps)
                    blended = cv2.addWeighted(f_curr, 1.0 - alpha, f_next, alpha, 0.0)
                    progress = out_idx / float(max(1, total_est - 1))
                    cropped = _eye_zoom_crop(blended, progress, max_zoom=max_zoom, pan_amp=0.05)
                    pulse = 0.94 + 0.08 * math.sin(2.0 * math.pi * progress)
                    scan_y = (progress * 1.6) % 1.0
                    rendered = _render_ascii_frame(cropped, cols=cols, scan_y=scan_y, pulse=pulse)
                    rendered.save(os.path.join(frames_dir, f"frame_{out_idx:05d}.png"))
                    out_idx += 1

        out_name = f"eye_py_{job_id}.mp4"
        out_path = os.path.join(EYE_OUT_DIR, out_name)
        cmd = [
            "ffmpeg", "-y",
            "-framerate", str(fps),
            "-i", os.path.join(frames_dir, "frame_%05d.png"),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
            out_path,
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        shutil.rmtree(frames_dir, ignore_errors=True)
        if os.path.exists(in_path):
            try: os.remove(in_path)
            except OSError: pass
        return jsonify({
            "ok": True,
            "module": "eye.py",
            "mode": "photo_animated" if is_image else "video_ascii_slowmo",
            "filename": out_name,
            "download_url": f"/eye-py/download/{out_name}",
        })
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500

@app.route("/eye-py/download/<filename>", methods=["GET"])
def eye_py_download(filename):
    safe_name = os.path.basename(filename)
    return send_from_directory(EYE_OUT_DIR, safe_name, as_attachment=True)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
