# UniFlow — Unified Campus Intelligence Platform

A full-stack campus management system with face-recognition attendance, role-based dashboards, canteen wallet payments, and faculty marks upload.

---

## Table of Contents

1. [Quick Start](#quick-start)
2. [Requirements](#requirements)
3. [Installation Step-by-Step](#installation-step-by-step)
4. [Project Structure](#project-structure)
5. [Demo Credentials](#demo-credentials)
6. [Payment Integration Guide](#payment-integration-guide)
7. [Face Recognition Setup](#face-recognition-setup)
8. [API Reference](#api-reference)
9. [Database Schema](#database-schema)
10. [Feature Walkthrough](#feature-walkthrough)
11. [Deployment](#deployment)
12. [Troubleshooting](#troubleshooting)

---

## Quick Start

```bash
git clone <your-repo>
cd UniFlow
pip install -r requirements.txt
python app.py
# Open http://localhost:5000
```

---

## Requirements

| Requirement | Version | Notes |
|------------|---------|-------|
| Python | 3.9+ | 3.10 or 3.11 recommended |
| pip | 23+ | `pip install --upgrade pip` |
| Webcam | Any USB/built-in | For face recognition |
| RAM | 4 GB minimum | 8 GB recommended |
| OS | Windows 10+, macOS 12+, Ubuntu 20.04+ | |

---

## Installation Step-by-Step

### Step 1 — Python Virtual Environment (Recommended)

```bash
python -m venv venv

# Activate:
# Windows:
venv\Scripts\activate
# macOS / Linux:
source venv/bin/activate
```

### Step 2 — Install Dependencies

```bash
pip install -r requirements.txt
```

If insightface fails:
```bash
# Windows
pip install cmake
pip install insightface

# macOS
brew install cmake
pip install insightface

# Ubuntu
sudo apt-get install cmake build-essential
pip install insightface
```

### Step 3 — Download Face Model (First Run Only)

On first launch, InsightFace downloads the `buffalo_sc` model (~150 MB). Requires internet.

```bash
python -c "from insightface.app import FaceAnalysis; a = FaceAnalysis(name='buffalo_sc'); a.prepare(ctx_id=0)"
```

### Step 4 — Run

```bash
python app.py
# Visit http://localhost:5000
```

The `data/` folder, SQLite DB, and demo data are created automatically.

---

## Project Structure

```
UniFlow/
├── app.py                  # Flask backend — all API routes
├── requirements.txt
├── README.md
├── src/
│   ├── database.py         # SQLite layer (users, wallet, canteen, marks, notifications)
│   ├── attendance.py       # Attendance CSV + branch stats
│   ├── classes.py          # Class/section manager
│   └── recognition.py      # InsightFace ArcFace wrapper
├── templates/
│   └── index.html          # Full SPA (HTML + CSS + JS, ~3300 lines)
└── data/                   # Auto-created on first run
    ├── uniflow.db           # SQLite database
    ├── embeddings.pkl       # Face embeddings (ArcFace 512-D vectors)
    └── attendance.csv       # Attendance log
```

---

## Demo Credentials

| Role | User ID | Password |
|------|---------|----------|
| Student | `22BCS001` | `pass123` |
| Student | `22BEC044` | `pass123` |
| Faculty | `FAC0042` | `pass123` |
| Admin | `ADM001` | `admin` |
| Canteen Owner | `CAN001` | `canteen` |

---

## Payment Integration Guide

UniFlow supports two approaches for UPI wallet top-up:

---

### Option 1 — UPI Deep Links (App Redirect) — Already Built In

Students tap **"Open App"** → the selected UPI app launches with pre-filled amount.

**Configure your UPI ID** in `templates/index.html`. Search for `uniflow@okaxis` and replace:

```javascript
// In the openUPIApp() function:
const upiId = 'yourcafe@okaxis';     // ← Your UPI VPA (Virtual Payment Address)
const name  = 'UniFlow Canteen';     // ← Name shown in UPI app
```

**Deep link formats used:**

```
Google Pay:  tez://upi/pay?pa=UPI_ID&pn=NAME&am=AMOUNT&tn=NOTE&cu=INR
PhonePe:     phonepe://pay?pa=UPI_ID&pn=NAME&am=AMOUNT&tn=NOTE&cu=INR
Paytm:       paytmmp://pay?pa=UPI_ID&pn=NAME&am=AMOUNT&tn=NOTE&cu=INR
```

> **Note:** UPI deep links only work on **Android mobile browsers**. On desktop or iOS, the QR code option is automatically offered.

---

### Option 2 — Razorpay (Recommended for Production)

Full payment gateway: UPI, cards, net banking, wallets.

#### Setup Steps

1. Register at [razorpay.com](https://razorpay.com) and complete KYC
2. Get API keys from **Settings → API Keys**
3. Install SDK: `pip install razorpay`

#### Backend routes to add in `app.py`:

```python
import razorpay

RAZORPAY_KEY_ID     = "rzp_test_XXXXXXXXXX"
RAZORPAY_KEY_SECRET = "your_secret"
razorpay_client = razorpay.Client(auth=(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET))

@app.route('/api/payment/create_order', methods=['POST'])
def create_payment_order():
    data   = request.json or {}
    amount = int(float(data.get('amount', 0)) * 100)  # paise
    uid    = data.get('student_id')
    order  = razorpay_client.order.create({
        'amount': amount, 'currency': 'INR',
        'receipt': f'topup_{uid}',
        'notes': {'student_id': uid}
    })
    return jsonify({'order_id': order['id'], 'amount': amount, 'key': RAZORPAY_KEY_ID})

@app.route('/api/payment/verify', methods=['POST'])
def verify_payment():
    data = request.json or {}
    try:
        razorpay_client.utility.verify_payment_signature({
            'razorpay_order_id':   data['razorpay_order_id'],
            'razorpay_payment_id': data['razorpay_payment_id'],
            'razorpay_signature':  data['razorpay_signature']
        })
        uid    = data.get('student_id')
        amount = float(data.get('amount', 0)) / 100
        new_balance = db.topup_wallet(uid, amount, 'razorpay')
        return jsonify({'success': True, 'balance': new_balance})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})
```

#### Frontend — add to `index.html` before `</head>`:

```html
<script src="https://checkout.razorpay.com/v1/checkout.js"></script>
```

And add this JS function:

```javascript
async function payWithRazorpay() {
  if(!selectedTopupAmt) { showToast('Select amount first','error'); return; }
  const order = await api('/api/payment/create_order','POST',{
    amount: selectedTopupAmt, student_id: currentUser?.id
  });
  const options = {
    key: order.key, amount: order.amount, currency: 'INR',
    name: 'UniFlow', description: 'Wallet Top-Up',
    order_id: order.order_id,
    handler: async function(resp) {
      const res = await api('/api/payment/verify','POST',{
        ...resp, student_id: currentUser?.id, amount: order.amount
      });
      if(res.success) {
        document.getElementById('topup-balance').textContent = `₹${res.balance}`;
        showToast(`₹${selectedTopupAmt} added to wallet!`);
      }
    },
    prefill: { name: currentUser?.name },
    theme: { color: '#00d9ff' }
  };
  new Razorpay(options).open();
}
```

---

### Option 3 — PhonePe Payment Gateway

1. Register at [business.phonepe.com](https://business.phonepe.com)
2. Get **Merchant ID** and **Salt Key**
3. Install: `pip install requests`

```python
import hashlib, base64, json, requests

PHONEPE_MERCHANT_ID = "YOUR_MERCHANT_ID"
PHONEPE_SALT_KEY    = "YOUR_SALT_KEY"
PHONEPE_SALT_INDEX  = 1
PHONEPE_BASE_URL    = "https://api-preprod.phonepe.com/apis/hermes"  # staging
# Production: https://api.phonepe.com/apis/hermes

@app.route('/api/phonepe/initiate', methods=['POST'])
def phonepe_initiate():
    data     = request.json or {}
    amount   = int(float(data.get('amount', 0)) * 100)
    uid      = data.get('student_id','user')
    order_id = f"TXN{uid}{int(time.time())}"

    payload = {
        "merchantId": PHONEPE_MERCHANT_ID,
        "merchantTransactionId": order_id,
        "amount": amount,
        "redirectUrl": "http://localhost:5000/api/phonepe/callback",
        "redirectMode": "POST",
        "paymentInstrument": {"type": "PAY_PAGE"}
    }
    encoded  = base64.b64encode(json.dumps(payload).encode()).decode()
    checksum = hashlib.sha256((encoded + "/pg/v1/pay" + PHONEPE_SALT_KEY).encode()).hexdigest()
    checksum += "###" + str(PHONEPE_SALT_INDEX)

    resp = requests.post(
        f"{PHONEPE_BASE_URL}/pg/v1/pay",
        json={"request": encoded},
        headers={"Content-Type":"application/json","X-VERIFY":checksum}
    ).json()

    redirect_url = resp.get("data",{}).get("instrumentResponse",{}).get("redirectInfo",{}).get("url")
    return jsonify({"redirect_url": redirect_url})
```

---

### Option 4 — Paytm Payment Gateway

1. Register at [business.paytm.com](https://business.paytm.com)
2. Get **MID** and **Merchant Key**
3. Install: `pip install paytmchecksum`

```python
import paytmchecksum, json, requests

PAYTM_MID          = "YOUR_MID"
PAYTM_MERCHANT_KEY = "YOUR_KEY"
PAYTM_WEBSITE      = "WEBSTAGING"
PAYTM_BASE_URL     = "https://securegw-stage.paytm.in"  # staging
# Production: https://securegw.paytm.in

@app.route('/api/paytm/initiate', methods=['POST'])
def paytm_initiate():
    data     = request.json or {}
    amount   = str(float(data.get('amount', 0)))
    uid      = data.get('student_id','user')
    order_id = f"ORDER{uid}{int(time.time())}"

    body = {
        "requestType": "Payment", "mid": PAYTM_MID,
        "websiteName": PAYTM_WEBSITE, "orderId": order_id,
        "callbackUrl": "http://localhost:5000/api/paytm/callback",
        "txnAmount": {"value": amount, "currency": "INR"},
        "userInfo": {"custId": uid}
    }
    checksum = paytmchecksum.generateSignature(json.dumps(body), PAYTM_MERCHANT_KEY)
    resp = requests.post(
        f"{PAYTM_BASE_URL}/theia/api/v1/initiateTransaction?mid={PAYTM_MID}&orderId={order_id}",
        json={"head": {"signature": checksum}, "body": body}
    ).json()

    return jsonify({
        "txn_token": resp.get("body",{}).get("txnToken"),
        "order_id": order_id, "mid": PAYTM_MID
    })
```

---

## Face Recognition Setup

### How It Works
1. **Register:** Webcam photo → ArcFace extracts 512-D embedding → stored in `data/embeddings.pkl`
2. **Recognize:** Each frame → compute cosine distance to all stored embeddings → match if distance < 0.5

### Register Faces via API

```bash
curl -X POST http://localhost:5000/api/register \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Student Name",
    "user_id": "22BCS001",
    "role": "Student",
    "password": "pass123",
    "branch": "CSE",
    "image": "data:image/jpeg;base64,/9j/4AAQ..."
  }'
```

### Camera Configuration

In `app.py`, inside `generate_frames()`:

```python
# Default webcam
cam = cv2.VideoCapture(0)

# Specific USB camera (second device)
cam = cv2.VideoCapture(1)

# IP / RTSP camera
cam = cv2.VideoCapture("rtsp://admin:password@192.168.1.100:554/stream1")

# For testing with a video file
cam = cv2.VideoCapture("test.mp4")
```

### Enable GPU (10x faster recognition)

```bash
pip install onnxruntime-gpu
```

Then in `app.py`:
```python
face_system = FaceRecognitionSystem(use_gpu=True)
```

### Adjust Recognition Threshold

In `src/database.py`, `find_user_by_embedding()`:
```python
# Default: 0.5 (stricter)
# Increase for easier matching in poor lighting:
def find_user_by_embedding(self, embedding, threshold=0.55):
```

---

## API Reference

### Auth
| Method | Endpoint | Body / Params | Response |
|--------|----------|--------------|----------|
| POST | `/api/login` | `{user_id, password, role}` | `{success, user:{id,name,role,balance}}` |
| POST | `/api/register` | `{name, user_id, role, password, image?, branch?, ...}` | `{success, message}` |

### Attendance
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/stats` | Dashboard stats + branch counts |
| GET | `/api/logs` | Recent 10 entries |
| GET | `/api/full_logs` | All logs |
| GET | `/api/class_report/<class>` | Per-class attendance |
| GET | `/api/classes` | List classes |
| POST | `/api/classes` | `{class_name, room_number, total_students}` |
| POST | `/api/toggle_camera` | Toggle on/off |
| POST | `/api/set_active_class` | `{class_id}` |

### Canteen
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/canteen/menu` | Menu items |
| POST | `/api/canteen/menu` | `{name, price, category, emoji}` |
| DELETE | `/api/canteen/menu/<id>` | Remove item |
| POST | `/api/canteen/scan` | Face scan → student info |
| POST | `/api/canteen/pay` | `{student_id, pin, items, amount}` |
| POST | `/api/canteen/topup` | `{student_id, amount, upi_method}` |
| GET | `/api/canteen/wallet/<user_id>` | Balance |
| GET | `/api/canteen/transactions` | All transactions |
| GET | `/api/canteen/transactions/<user_id>` | Student history |
| GET | `/api/canteen/revenue` | 6-month revenue |
| GET | `/api/canteen/bestsellers` | Top items |

### Student
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/student/attendance/<id>` | Subject-wise attendance |
| GET | `/api/student/marks/<id>` | Demo marks (seeded) |
| GET | `/api/student/marks_live/<id>` | Live marks from faculty uploads |
| GET | `/api/student/schedule/<id>` | Today's timetable |
| GET | `/api/student/notifications/<id>` | Unread notifications |

### Faculty
| Method | Endpoint | Body | Description |
|--------|----------|------|-------------|
| POST | `/api/marks/upload` | `{branch, year, section, subject, exam_type, max_marks, entries:[{roll,name,marks}]}` | Publish marks + notify students |

---

## Database Schema

```sql
users         (id PK, name, role, email, password, branch, year, section,
               department, designation, admin_level, canteen_name, fssai, created_at)

wallet        (user_id FK, balance REAL, pin, updated_at)

menu          (id PK, name, price, category, emoji, available)

canteen_txn   (id PK, student_id FK, items, amount, balance_after,
               txn_type, upi_method, status, created_at)

marks         (id PK, student_id, subject, exam_type, marks, max_marks,
               branch, year, section, uploaded_by, created_at)

notifications (id PK, user_id, title, body, read, created_at)

classes       (class_id PK, class_name, room_number, total_students)
```

Face embeddings: `data/embeddings.pkl` — Python dict:
```python
{
  "22BCS001": {
    "name": "Arjun Kumar",
    "role": "Student",
    "id":   "22BCS001",
    "embedding": np.ndarray(512,)   # ArcFace vector
  }
}
```

---

## Feature Walkthrough

### Student
- **My Dashboard** — overall attendance %, subject bars (⚠️ below 75%), today's timetable, mid exam marks, assignments
- **My Attendance** — per-subject detail with "need N more classes" alerts
- **Canteen History** — spending chart by month, favourite items, full transaction log
- **Top Up Wallet** — amount → UPI method → Open App (deep link) or Show QR

### Faculty
- **Upload Marks** — filter by branch/year/section → CSV drop or manual entry → Publish → students get notified
- **Class Reports** — live present/absent per class
- **Live Feed** — real-time face recognition
- **Register User** — webcam capture + form

### Admin
- **College Attendance** — all 6 branches with regular/moderate/irregular classification
- **Monthly Report** — attendance summary table

### Canteen Owner
- **Dashboard** — revenue, best sellers, recent transactions
- **Menu Manager** — add/delete items
- **Revenue** — 6-month chart + table
- **Look & Pay** — face scan → order → PIN → wallet deducted

---

## Deployment

### Local Network

```bash
python app.py
# Other devices on same network: http://YOUR_IP:5000
```

Find IP: `ipconfig` (Windows) or `hostname -I` (Linux)

### Production with Gunicorn + Nginx

```bash
pip install gunicorn
gunicorn -w 4 -b 0.0.0.0:5000 app:app
```

Nginx config (`/etc/nginx/sites-available/uniflow`):
```nginx
server {
    listen 80;
    server_name yourdomain.com;
    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
    }
    location /video_feed {
        proxy_pass http://127.0.0.1:5000/video_feed;
        proxy_buffering off;
        proxy_read_timeout 300s;
    }
}
```

### Environment Variables (`.env`)

```env
SECRET_KEY=your-very-long-random-secret-key
CANTEEN_UPI_ID=yourshop@okaxis
RAZORPAY_KEY_ID=rzp_live_XXXX
RAZORPAY_KEY_SECRET=your_secret
PHONEPE_MERCHANT_ID=YOUR_MID
PHONEPE_SALT_KEY=YOUR_SALT
PAYTM_MID=YOUR_MID
PAYTM_MERCHANT_KEY=YOUR_KEY
```

Load in `app.py`:
```python
from dotenv import load_dotenv
load_dotenv()
import os
app.secret_key = os.getenv('SECRET_KEY', 'fallback')
```

---

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `insightface` install fails | `pip install cmake wheel` then retry |
| Camera not detected | Try `cv2.VideoCapture(1)` or check device permissions |
| Face not recognized | Re-enroll with better lighting; increase threshold to `0.6` |
| Database locked | Stop all instances; delete `data/uniflow.db` to reset |
| Port 5000 in use | Change to `app.run(port=8080)` |
| UPI app doesn't open | Deep links only work on Android mobile; use QR on desktop/iOS |
| Model download fails | Check internet; model goes to `~/.insightface/models/buffalo_sc/` |

---

*UniFlow — Flask · InsightFace ArcFace · SQLite · Vanilla JS*
