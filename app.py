from flask import Flask, render_template, Response, jsonify, request, session
try:
    from flask_cors import CORS
    _has_cors = True
except ImportError:
    _has_cors = False
import cv2
import pandas as pd
import time
import numpy as np
import base64
import os
from src.recognition import FaceRecognitionSystem
from src.database import Database
from src.attendance import AttendanceSystem
from src.classes import ClassManager
from src.security import SecuritySystem

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'uniflow-secret-2026')
if _has_cors:
    CORS(app)

# ── Global State ───────────────────────────────────────────────────
face_system = None
db = None
attendance = None
class_manager = None
security_system = None
is_camera_active = True
active_class_id = None


def init_systems():
    global face_system, db, attendance, class_manager
    if db is None:
        print("[UniFlow] Initialising systems...")
        db = Database()
        attendance = AttendanceSystem()
        class_manager = ClassManager()
        try:
            face_system = FaceRecognitionSystem(use_gpu=False)
            security_system = SecuritySystem()
            print("[UniFlow] Face recognition + security ready.")
        except Exception as e:
            print(f"[UniFlow] Face recognition unavailable: {e}")
            face_system = None
            security_system = None
        print("[UniFlow] All systems ready.")


with app.app_context():
    init_systems()


# ══════════════════════════════════════════════════════════════════
# VIDEO FEED
# ══════════════════════════════════════════════════════════════════

def generate_frames():
    global is_camera_active
    cam = cv2.VideoCapture(0)
    while True:
        if not is_camera_active:
            blank = np.zeros((480, 640, 3), np.uint8)
            cv2.putText(blank, "SYSTEM PAUSED", (180, 240),
                        cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 217, 255), 2)
            _, buf = cv2.imencode('.jpg', blank)
            yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + buf.tobytes() + b'\r\n')
            time.sleep(1)
            continue

        ok, frame = cam.read()
        if not ok:
            break

        names_found, colors_found = [], []
        if face_system:
            faces = face_system.detect_faces(frame)
            for face in faces:
                user_info, distance = db.find_user_by_embedding(face.embedding)

                # ── Security checks ────────────────────────────────
                sec = None
                if security_system:
                    sec = security_system.analyse(frame, face.bbox)

                is_live    = sec.is_live    if sec else True
                is_masked  = sec.is_masked  if sec else False

                if user_info:
                    uid      = user_info['id']
                    name     = user_info['name']
                    role     = user_info['role']
                    branch   = user_info.get('branch', 'N/A') or 'N/A'
                    assigned = user_info.get('assigned_class', 'N/A') or 'N/A'
                    location = active_class_id if active_class_id else "General Entry"

                    # Only mark attendance if face is live and not masked
                    if is_live and not is_masked:
                        attendance.mark_attendance(uid, name, role, location, assigned, branch)
                        color = (0, 255, 0)
                        label = f"{name} ({role})"
                    elif is_masked:
                        color = (0, 165, 255)  # Orange — masked
                        label = f"{name} [MASK DETECTED]"
                    else:
                        color = (0, 0, 255)    # Red — spoof
                        label = f"{name} [SPOOF ALERT]"

                    if active_class_id and role == 'Student':
                        if assigned == active_class_id:
                            label += " [OK]"
                        else:
                            color = (0, 0, 255)
                            label += " [WRONG CLASS]"
                else:
                    names_found.append(f"Unknown ({distance:.2f})")
                    colors_found.append((0, 0, 255))
                    continue

                # Overlay security info on frame
                if sec:
                    x1, y1 = int(face.bbox[0]), int(face.bbox[1])
                    live_text = f"Live:{sec.liveness_score:.2f}"
                    mask_text = f"Mask:{sec.mask_score:.2f}" if is_masked else ""
                    cv2.putText(annotated if 'annotated' in dir() else frame,
                                live_text, (x1, max(y1 - 30, 10)),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                                (0, 255, 0) if is_live else (0, 0, 255), 1)

                names_found.append(label)
                colors_found.append(color)

            annotated = face_system.draw_annotations(frame, faces, names_found, colors_found)
        else:
            annotated = frame.copy()
            cv2.putText(annotated, "Face Recognition Offline",
                        (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 217, 255), 2)
        _, buf = cv2.imencode('.jpg', annotated)
        yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + buf.tobytes() + b'\r\n')


# ══════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/video_feed')
def video_feed():
    return Response(generate_frames(),
                    mimetype='multipart/x-mixed-replace; boundary=frame')


# ══════════════════════════════════════════════════════════════════
# AUTH
# ══════════════════════════════════════════════════════════════════

@app.route('/api/login', methods=['POST'])
def login():
    data      = request.json or {}
    uid       = data.get('user_id', '').strip()
    pwd       = data.get('password', '').strip()
    role_hint = data.get('role', '')
    if not uid or not pwd:
        return jsonify({'success': False, 'message': 'ID and password required'})
    user = db.authenticate(uid, pwd)
    if not user:
        return jsonify({'success': False, 'message': 'Invalid credentials'})
    if role_hint and user['role'].lower() != role_hint.lower():
        return jsonify({'success': False, 'message': f"Account is registered as {user['role']}"})
    session['user_id'] = user['id']
    session['role']    = user['role']
    payload = {
        'success': True,
        'user': {
            'id': user['id'], 'name': user['name'], 'role': user['role'],
            'email': user.get('email'), 'branch': user.get('branch'),
            'year': user.get('year'), 'section': user.get('section'),
        }
    }
    if user['role'] == 'Student':
        wallet = db.get_wallet(user['id'])
        payload['user']['balance'] = wallet['balance'] if wallet else 0
    return jsonify(payload)


@app.route('/api/register', methods=['POST'])
def register_user():
    data    = request.json or {}
    name    = data.get('name', '').strip()
    role    = data.get('role', '').strip()
    uid     = data.get('user_id', '').strip()
    img_b64 = data.get('image')
    if not all([name, role, uid]):
        return jsonify({'success': False, 'message': 'Missing required fields'})
    embedding = np.zeros(512)
    if img_b64 and face_system:
        try:
            encoded = img_b64.split(',')[1] if ',' in img_b64 else img_b64
            nparr   = np.frombuffer(base64.b64decode(encoded), np.uint8)
            img     = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            emb, _  = face_system.get_embedding(img)
            if emb is None:
                return jsonify({'success': False, 'message': 'No face detected in photo'})
            embedding = emb
        except Exception as e:
            return jsonify({'success': False, 'message': f'Image error: {e}'})
    ok = db.add_user(
        name=name, role=role, user_id=uid, embedding=embedding,
        assigned_class=data.get('assigned_class', 'N/A'),
        email=data.get('email'), password=data.get('password', 'pass123'),
        branch=data.get('branch'), year=data.get('year'), section=data.get('section'),
        department=data.get('department'), designation=data.get('designation'),
        admin_level=data.get('admin_level'), canteen_name=data.get('canteen_name'),
        wallet_pin=data.get('wallet_pin')
    )
    return jsonify({'success': ok, 'message': f'{name} registered!' if ok else 'Registration failed'})


# ══════════════════════════════════════════════════════════════════
# CAMERA CONTROL
# ══════════════════════════════════════════════════════════════════

@app.route('/api/toggle_camera', methods=['POST'])
def toggle_camera():
    global is_camera_active
    is_camera_active = not is_camera_active
    return jsonify({'status': 'success', 'camera_state': 'ON' if is_camera_active else 'OFF'})

@app.route('/api/set_active_class', methods=['POST'])
def set_active_class():
    global active_class_id
    active_class_id = (request.json or {}).get('class_id')
    return jsonify({'status': 'success', 'active_class': active_class_id})


# ══════════════════════════════════════════════════════════════════
# ATTENDANCE & STATS
# ══════════════════════════════════════════════════════════════════

@app.route('/api/stats')
def get_stats():
    logs     = attendance.get_logs()
    today    = pd.Timestamp.now().strftime("%Y-%m-%d")
    today_df = logs[logs['date'] == today] if not logs.empty else pd.DataFrame()
    total_present = len(today_df)
    unique_count  = today_df['id'].nunique() if not today_df.empty else 0
    role_counts   = today_df['role'].value_counts().to_dict() if not today_df.empty else {}
    branch_present = attendance.get_branch_stats()
    branches_def = [
        {'name':'CSE','total':240},{'name':'ECE','total':220},
        {'name':'EEE','total':180},{'name':'MECH','total':200},
        {'name':'CIVIL','total':160},{'name':'IT','total':247},
    ]
    branch_stats = []
    for b in branches_def:
        present = branch_present.get(b['name'], 0)
        branch_stats.append({
            'branch': b['name'], 'present': present, 'total': b['total'],
            'pct': round(present / b['total'] * 100, 1)
        })
    all_txns = db.get_all_transactions(limit=1000)
    canteen_today = sum(1 for t in all_txns if str(t.get('created_at','')).startswith(today))
    unknown_count = len(today_df[today_df['name'] == 'Unknown']) if not today_df.empty else 0
    return jsonify({
        'total_present': total_present, 'unique_count': unique_count,
        'role_distribution': role_counts, 'branch_stats': branch_stats,
        'canteen_txns_today': canteen_today, 'unknown_count': unknown_count,
    })

@app.route('/api/logs')
def get_logs():
    logs = attendance.get_logs()
    return jsonify(logs.fillna('').tail(10).iloc[::-1].to_dict(orient='records'))

@app.route('/api/full_logs')
def get_full_logs():
    logs = attendance.get_logs()
    return jsonify(logs.fillna('').iloc[::-1].to_dict(orient='records'))

@app.route('/api/system_health')
def system_health():
    import random
    return jsonify({
        'status': 'ONLINE',
        'face_recognition': 'ONLINE' if face_system else 'OFFLINE',
        'anti_spoof': 'ONLINE' if security_system else 'OFFLINE',
        'mask_detection': 'ONLINE' if security_system else 'OFFLINE',
        'cpu_percent': random.randint(5, 35),
        'memory_percent': random.randint(40, 65),
        'disk_percent': random.randint(20, 50),
        'db_users': len(db.get_users()),
        'logs_count': len(attendance.get_logs()),
    })


@app.route('/api/security_status', methods=['POST'])
def security_status():
    """
    Run liveness + mask check on a submitted base64 image.
    Used by the frontend to show real-time security analysis.
    """
    data    = request.json or {}
    img_b64 = data.get('image')
    if not img_b64 or not security_system:
        return jsonify({
            'success': True, 'offline': True,
            'is_live': True, 'is_masked': False,
            'liveness_score': 1.0, 'mask_score': 0.0,
            'liveness_reason': 'Security module offline',
            'mask_reason': 'Security module offline',
        })
    try:
        encoded = img_b64.split(',')[1] if ',' in img_b64 else img_b64
        nparr   = np.frombuffer(base64.b64decode(encoded), np.uint8)
        img     = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError("Could not decode image")

        # Use full image as face crop if no bbox provided
        bbox = data.get('bbox')
        if bbox:
            result = security_system.analyse(img, np.array(bbox))
        else:
            h, w = img.shape[:2]
            result = security_system.analyse(img, np.array([0, 0, w, h]))

        return jsonify({
            'success': True,
            'is_live':         result.is_live,
            'is_masked':       result.is_masked,
            'liveness_score':  result.liveness_score,
            'mask_score':      result.mask_score,
            'liveness_reason': result.liveness_reason,
            'mask_reason':     result.mask_reason,
        })
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@app.route('/api/class_report/<class_name>')
def class_report(class_name):
    all_users = db.get_users()
    if all_users.empty:
        return jsonify([])
    roster = all_users if class_name.lower() == 'all' else \
             all_users[all_users.get('assigned_class', pd.Series()) == class_name]
    if roster.empty:
        return jsonify([])
    logs     = attendance.get_logs()
    today    = pd.Timestamp.now().strftime("%Y-%m-%d")
    today_df = logs[logs['date'] == today] if not logs.empty else pd.DataFrame()
    report = []
    for _, user in roster.iterrows():
        status, ts = "Absent", "-"
        if not today_df.empty:
            ul = today_df[today_df['id'] == user['id']]
            if not ul.empty:
                status, ts = "Present", ul.iloc[0]['timestamp']
        report.append({'id': user['id'], 'name': user['name'], 'role': user['role'],
                        'assigned_class': user.get('assigned_class', 'N/A'),
                        'status': status, 'timestamp': ts, 'date': today})
    return jsonify(report)

@app.route('/api/classes', methods=['GET'])
def get_classes():
    return jsonify(db.get_classes())

@app.route('/api/classes', methods=['POST'])
def add_class():
    data = request.json or {}
    ok, msg = db.add_class(data.get('class_name'), data.get('room_number'), data.get('total_students'))
    return jsonify({'success': ok, 'message': msg})


# ══════════════════════════════════════════════════════════════════
# CANTEEN — MENU
# ══════════════════════════════════════════════════════════════════

@app.route('/api/canteen/menu', methods=['GET'])
def get_menu():
    return jsonify(db.get_menu())

@app.route('/api/canteen/menu', methods=['POST'])
def add_menu_item():
    data = request.json or {}
    name  = data.get('name','').strip()
    price = float(data.get('price', 0))
    if not name or price <= 0:
        return jsonify({'success': False, 'message': 'Name and valid price required'})
    db.add_menu_item(name, price, data.get('category','Other'), data.get('emoji','🍽️'))
    return jsonify({'success': True, 'message': f'{name} added'})

@app.route('/api/canteen/menu/<int:item_id>', methods=['DELETE'])
def delete_menu_item(item_id):
    db.delete_menu_item(item_id)
    return jsonify({'success': True})


# ══════════════════════════════════════════════════════════════════
# CANTEEN — PAYMENT & WALLET
# ══════════════════════════════════════════════════════════════════

@app.route('/api/canteen/scan', methods=['POST'])
@app.route('/api/canteen/recognize', methods=['POST'])
def canteen_scan():
    data    = request.json or {}
    img_b64 = data.get('image')
    if not img_b64 or not face_system:
        # Demo / offline fallback
        users    = db.get_users()
        students = users[users['role'] == 'Student'] if not users.empty else pd.DataFrame()
        if not students.empty:
            u      = students.iloc[0]
            wallet = db.get_wallet(u['id'])
            return jsonify({'success': True, 'demo': True,
                            'user': {'id': u['id'], 'name': u['name'],
                                     'branch': u.get('branch', 'N/A'),
                                     'wallet_balance': wallet['balance'] if wallet else 0}})
        return jsonify({'success': False, 'message': 'No students in database'})
    try:
        # Decode image
        encoded = img_b64.split(',')[1] if ',' in img_b64 else img_b64
        nparr   = np.frombuffer(base64.b64decode(encoded), np.uint8)
        img     = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

        # Face detection
        faces = face_system.detect_faces(img)
        if not faces:
            return jsonify({'success': False, 'message': 'No face detected — please look at the camera'})
        if len(faces) > 1:
            return jsonify({'success': False, 'message': 'Multiple faces detected — one person at a time'})

        face = faces[0]

        # Security: liveness + mask check
        sec = None
        if security_system:
            sec = security_system.analyse(img, face.bbox)

            if sec.is_masked:
                return jsonify({
                    'success': False,
                    'blocked': True,
                    'reason': 'mask',
                    'message': '😷 Mask detected — please remove face covering to pay',
                    'mask_score': round(sec.mask_score, 2),
                    'liveness_score': round(sec.liveness_score, 2),
                })

            if not sec.is_live:
                return jsonify({
                    'success': False,
                    'blocked': True,
                    'reason': 'spoof',
                    'message': '🚨 Liveness check failed — please use your real face',
                    'liveness_score': round(sec.liveness_score, 2),
                    'liveness_reason': sec.liveness_reason,
                })

        # Match student in database
        user_info, distance = db.find_user_by_embedding(face.embedding)
        if not user_info or user_info['role'] != 'Student':
            return jsonify({'success': False, 'message': 'Student not recognised — please register first'})

        wallet  = db.get_wallet(user_info['id'])
        payload = {
            'success': True,
            'user': {
                'id'            : user_info['id'],
                'name'          : user_info['name'],
                'branch'        : user_info.get('branch', 'N/A'),
                'wallet_balance': wallet['balance'] if wallet else 0,
            },
        }
        if sec:
            payload['liveness_score'] = round(sec.liveness_score, 2)
            payload['mask_score']     = round(sec.mask_score, 2)

        return jsonify(payload)

    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@app.route('/api/canteen/pay', methods=['POST'])
def canteen_pay():
    data   = request.json or {}
    uid    = data.get('student_id','').strip()
    pin    = data.get('pin','').strip()
    items  = data.get('items','')
    amount = float(data.get('amount', 0))
    if not uid or not pin or amount <= 0:
        return jsonify({'success': False, 'message': 'Missing payment details'})
    ok, msg, balance = db.deduct_wallet(uid, pin, items, amount)
    return jsonify({'success': ok, 'message': msg, 'balance': balance})

@app.route('/api/canteen/topup', methods=['POST'])
def canteen_topup():
    data   = request.json or {}
    uid    = data.get('student_id','').strip()
    amount = float(data.get('amount', 0))
    method = data.get('upi_method','')
    if not uid or amount <= 0:
        return jsonify({'success': False, 'message': 'Invalid top-up details'})
    new_bal = db.topup_wallet(uid, amount, method)
    return jsonify({'success': True, 'message': f'₹{amount:.0f} added', 'balance': new_bal})

@app.route('/api/canteen/wallet/<user_id>', methods=['GET'])
def get_wallet(user_id):
    wallet = db.get_wallet(user_id)
    if not wallet:
        return jsonify({'success': False, 'message': 'Wallet not found'})
    return jsonify({'success': True, 'balance': wallet['balance']})

@app.route('/api/canteen/transactions', methods=['GET'])
def all_transactions():
    return jsonify(db.get_all_transactions(int(request.args.get('limit', 100))))

@app.route('/api/canteen/transactions/<user_id>', methods=['GET'])
def student_transactions(user_id):
    return jsonify(db.get_student_transactions(user_id))

@app.route('/api/canteen/revenue', methods=['GET'])
def canteen_revenue():
    return jsonify(db.get_canteen_revenue())

@app.route('/api/canteen/bestsellers', methods=['GET'])
def best_sellers():
    return jsonify(db.get_best_sellers())


# ══════════════════════════════════════════════════════════════════
# STUDENT PORTAL
# ══════════════════════════════════════════════════════════════════

@app.route('/api/student/attendance/<user_id>', methods=['GET'])
def student_attendance(user_id):
    subjects = [
        {'code':'CS501','name':'Operating Systems',   'attended':42,'total':50},
        {'code':'CS502','name':'Computer Networks',   'attended':38,'total':50},
        {'code':'CS503','name':'DBMS',                'attended':35,'total':45},
        {'code':'CS504','name':'Software Engineering','attended':28,'total':40},
        {'code':'CS505','name':'Machine Learning',    'attended':20,'total':30},
        {'code':'CS506','name':'Compiler Design',     'attended':22,'total':32},
    ]
    for s in subjects:
        s['percentage'] = round(s['attended'] / s['total'] * 100, 1)
        s['safe'] = s['percentage'] >= 75
    overall = round(sum(s['attended'] for s in subjects) /
                    sum(s['total'] for s in subjects) * 100, 1)
    return jsonify({'subjects': subjects, 'overall': overall})

@app.route('/api/student/marks/<user_id>', methods=['GET'])
def student_marks(user_id):
    return jsonify({
        'mid_exam': [
            {'subject':'Operating Systems',   'marks':23,'max':30,'grade':'A'},
            {'subject':'Computer Networks',   'marks':19,'max':30,'grade':'B+'},
            {'subject':'DBMS',                'marks':27,'max':30,'grade':'A+'},
            {'subject':'Software Engineering','marks':21,'max':30,'grade':'A'},
            {'subject':'Machine Learning',    'marks':15,'max':30,'grade':'B'},
            {'subject':'Compiler Design',     'marks':18,'max':30,'grade':'B+'},
        ],
        'assignments': [
            {'name':'Assignment 3','subject':'DBMS','scored':18,'max':20,'status':'Submitted'},
            {'name':'Assignment 2','subject':'ML',  'scored':14,'max':20,'status':'Submitted'},
            {'name':'Assignment 4','subject':'OS',  'scored':0, 'max':20,'status':'Pending'},
            {'name':'Assignment 3','subject':'CN',  'scored':16,'max':20,'status':'Submitted'},
            {'name':'Mini Project','subject':'SE',  'scored':0, 'max':30,'status':'Pending'},
        ]
    })

@app.route('/api/student/schedule/<user_id>', methods=['GET'])
def student_schedule(user_id):
    return jsonify([
        {'time':'09:00','end':'10:00','subject':'Operating Systems',  'room':'CSE-301','faculty':'Dr. Ravi Kumar',  'status':'completed'},
        {'time':'10:00','end':'11:00','subject':'Computer Networks',  'room':'CSE-302','faculty':'Dr. Meena Iyer',  'status':'completed'},
        {'time':'11:15','end':'12:15','subject':'DBMS Lab',           'room':'Lab-2',  'faculty':'Mr. Suresh G',    'status':'ongoing'},
        {'time':'14:00','end':'15:00','subject':'Machine Learning',   'room':'CSE-301','faculty':'Dr. Pooja Rao',   'status':'upcoming'},
        {'time':'15:00','end':'16:00','subject':'Compiler Design',    'room':'CSE-304','faculty':'Dr. Anand T',     'status':'upcoming'},
    ])




# ══════════════════════════════════════════════════════════════════
# MARKS UPLOAD (Faculty → publishes to students)
# ══════════════════════════════════════════════════════════════════

@app.route('/api/marks/upload', methods=['POST'])
def upload_marks():
    """
    Faculty uploads marks for a class.
    Payload: { branch, year, section, subject, exam_type, max_marks, entries:[{roll,name,marks}] }
    Stores in SQLite marks table; students see updated marks on next load.
    """
    data      = request.json or {}
    branch    = data.get('branch', '')
    year      = data.get('year', '')
    section   = data.get('section', '')
    subject   = data.get('subject', '').strip()
    exam_type = data.get('exam_type', 'Mid Exam')
    max_marks = data.get('max_marks', 30)
    entries   = data.get('entries', [])
    uploaded_by = data.get('uploaded_by', session.get('user_id', 'faculty'))

    if not subject or not entries:
        return jsonify({'success': False, 'message': 'Subject and entries are required'})

    from src.database import get_conn
    conn = get_conn()
    try:
        # Ensure marks table exists
        conn.execute("""
            CREATE TABLE IF NOT EXISTS marks (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id  TEXT,
                subject     TEXT,
                exam_type   TEXT,
                marks       REAL,
                max_marks   REAL DEFAULT 30,
                branch      TEXT,
                year        TEXT,
                section     TEXT,
                uploaded_by TEXT,
                created_at  TEXT DEFAULT (datetime('now'))
            )
        """)

        # Ensure notifications table exists
        conn.execute("""
            CREATE TABLE IF NOT EXISTS notifications (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id     TEXT,
                title       TEXT,
                body        TEXT,
                read        INTEGER DEFAULT 0,
                created_at  TEXT DEFAULT (datetime('now'))
            )
        """)

        saved = 0
        for entry in entries:
            roll  = str(entry.get('roll', '')).strip()
            marks = entry.get('marks', 0)
            if not roll:
                continue
            # Upsert: delete old entry for same student/subject/exam then insert fresh
            conn.execute("""
                DELETE FROM marks
                WHERE student_id=? AND subject=? AND exam_type=?
            """, (roll, subject, exam_type))
            conn.execute("""
                INSERT INTO marks (student_id, subject, exam_type, marks, max_marks, branch, year, section, uploaded_by)
                VALUES (?,?,?,?,?,?,?,?,?)
            """, (roll, subject, exam_type, marks, max_marks, branch, year, section, uploaded_by))

            # Write notification for student
            conn.execute("""
                INSERT INTO notifications (user_id, title, body)
                VALUES (?, 'Marks Updated', ?)
            """, (roll, f'Your {exam_type} marks for {subject} have been published. Tap to view your score.'))
            saved += 1

        conn.commit()
        return jsonify({'success': True, 'message': f'Marks published for {saved} students', 'saved': saved})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})
    finally:
        conn.close()


@app.route('/api/student/marks_live/<user_id>', methods=['GET'])
def student_marks_live(user_id):
    """Return live marks from DB (uploaded by faculty)."""
    from src.database import get_conn
    conn = get_conn()
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS marks (
                id INTEGER PRIMARY KEY AUTOINCREMENT, student_id TEXT, subject TEXT,
                exam_type TEXT, marks REAL, max_marks REAL DEFAULT 30,
                branch TEXT, year TEXT, section TEXT, uploaded_by TEXT,
                created_at TEXT DEFAULT (datetime('now'))
            )
        """)
        rows = conn.execute(
            "SELECT * FROM marks WHERE student_id=? ORDER BY created_at DESC",
            (user_id,)
        ).fetchall()
        return jsonify([dict(r) for r in rows])
    finally:
        conn.close()


@app.route('/api/student/notifications/<user_id>', methods=['GET'])
def student_notifications(user_id):
    from src.database import get_conn
    conn = get_conn()
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, title TEXT,
                body TEXT, read INTEGER DEFAULT 0, created_at TEXT DEFAULT (datetime('now'))
            )
        """)
        rows = conn.execute(
            "SELECT * FROM notifications WHERE user_id=? ORDER BY created_at DESC LIMIT 20",
            (user_id,)
        ).fetchall()
        conn.execute("UPDATE notifications SET read=1 WHERE user_id=?", (user_id,))
        conn.commit()
        return jsonify([dict(r) for r in rows])
    finally:
        conn.close()


@app.route('/api/device_info', methods=['GET'])
def device_info():
    """Returns server info so any connected device knows it's on the right server."""
    import socket
    try:
        hostname = socket.gethostname()
        local_ip = socket.gethostbyname(hostname)
    except Exception:
        local_ip = '127.0.0.1'
    return jsonify({
        'app': 'UniFlow',
        'version': '1.0',
        'server_ip': local_ip,
        'status': 'ONLINE',
        'face_recognition': 'ONLINE' if face_system else 'OFFLINE',
        'note': f'Connect any device on the same network to http://{local_ip}:5000'
    })


if __name__ == '__main__':
    # host='0.0.0.0' allows ALL devices on the same WiFi/LAN to connect
    # Access via: http://<this-machine-ip>:5000
    # Find your IP: ipconfig (Windows) or hostname -I (Linux/Mac)
    app.run(debug=True, use_reloader=False, host='0.0.0.0', port=5000)
