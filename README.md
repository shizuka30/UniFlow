# UniFlow  
### Unified Campus Intelligence Platform

A full-stack campus platform that automates attendance, enables cashless transactions, and manages academic workflows using face recognition.

---

## Overview

UniFlow is a unified system designed to handle multiple campus operations through a single platform.

- Attendance tracking  
- Canteen payments  
- Academic records  
- Role-based dashboards  

The system runs on a single server and allows multiple devices (student phones, faculty systems, canteen screens, admin dashboards) to interact with the same backend over a local network.

---

## Key Features

### Face Recognition System
- Face-based login and attendance  
- 512-dimensional embedding using ArcFace  
- Liveness detection to prevent spoofing  
- Mask detection for secure verification  

### Attendance Management
- Automatic attendance marking  
- Subject-wise attendance tracking  
- Attendance shortfall calculator  

### Canteen Payment System
- Face-based “Look & Pay” workflow  
- Wallet-based transactions with PIN verification  
- UPI integration (Google Pay, PhonePe, Paytm)  
- Transaction history and analytics  

### Academic Management
- Faculty can upload marks (CSV or manual)  
- Student dashboard with marks and timetable  
- Real-time notifications  

### Admin & Analytics
- Branch-wise attendance analytics  
- Monthly reports with CSV export  
- System-wide monitoring dashboard  

---

## System Architecture

- Single Flask backend serving all roles  
- Role-based UI rendered dynamically  
- Multi-device access through the same URL  

### Data Flow

Camera Frame → Face Detection → Embedding → Identity Match → Liveness Check → Mask Detection → Database Update  

---

## Tech Stack

- Backend: Python (Flask)  
- Frontend: HTML, CSS, JavaScript  
- Database: SQLite  
- Face Recognition: InsightFace (ArcFace)  
- Computer Vision: OpenCV  
- Payments: UPI (Deep Links, QR), Razorpay  

---

## Project Structure

```
UniFlow/
├── app.py
├── database.py
├── recognition.py
├── attendance.py
├── security.py
├── requirements.txt
├── faceguard.db
├── attendance.csv
├── uploads/
├── static/
├── templates/
```

---

## Installation

### Clone the repository
git clone https://github.com/shizuka30/UniFlow.git

cd UniFlow


---

### Install dependencies
pip install -r requirements.txt


If pip is not recognized:
python -m pip install -r requirements.txt


---

### Run the application
python app.py


---

### Access the application
http://127.0.0.1:5000/

For multi-device access:
http://<SERVER-IP>:5000/


---

## Roles Supported

- Student  
- Faculty  
- Admin  
- Canteen Owner  

---

