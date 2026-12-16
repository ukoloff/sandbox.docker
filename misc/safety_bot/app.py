import os
import sqlite3
from datetime import datetime
from flask import Flask, render_template, request, jsonify, send_from_directory

app = Flask(__name__, static_folder='static')
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'uploads')
DB_PATH = os.path.join(BASE_DIR, 'safety.db')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(os.path.join(BASE_DIR, 'static'), exist_ok=True)

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    role TEXT DEFAULT 'initiator',
                    score INTEGER DEFAULT 0)""")
    cur.execute("""CREATE TABLE IF NOT EXISTS reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    worker_name TEXT,
                    master_name TEXT,
                    description TEXT,
                    area_type TEXT DEFAULT 'own',
                    initial_point INTEGER DEFAULT 0,
                    bonus_points INTEGER DEFAULT 0,
                    total_points INTEGER DEFAULT 0,
                    status TEXT DEFAULT 'pending_approval',
                    photo_violation TEXT,
                    photo_fix TEXT,
                    created_at TEXT)""")
    conn.commit()
    conn.close()

init_db()

@app.route('/uploads/<filename>')
def uploaded_file(filename):
    return send_from_directory(UPLOAD_FOLDER, filename)

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/admin')
def admin():
    conn = get_db()
    reports = conn.execute("SELECT * FROM reports ORDER BY id DESC").fetchall()
    initiators = conn.execute("SELECT * FROM users WHERE role = 'initiator' ORDER BY score DESC").fetchall()
    coordinators = conn.execute("SELECT * FROM users WHERE role = 'coordinator' ORDER BY score DESC").fetchall()
    conn.close()
    return render_template('admin.html', reports=reports, initiators=initiators, coordinators=coordinators)

@app.route('/api/admin_data')
def admin_data():
    conn = get_db()
    reports = conn.execute("SELECT * FROM reports ORDER BY id DESC").fetchall()
    initiators = conn.execute("SELECT * FROM users WHERE role = 'initiator' ORDER BY score DESC").fetchall()
    coordinators = conn.execute("SELECT * FROM users WHERE role = 'coordinator' ORDER BY score DESC").fetchall()
    conn.close()
    
    rep_list = [dict(r) for r in reports]
    init_list = [dict(i) for i in initiators]
    coord_list = [dict(c) for c in coordinators]
    
    return jsonify({
        'status': 'ok',
        'reports': rep_list,
        'initiators': init_list,
        'coordinators': coord_list
    })

@app.route('/api/user_account', methods=['POST'])
def user_account():
    data = request.get_json() or {}
    worker_name = data.get('worker_name', '').strip()
    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE user_id = ?", (worker_name,)).fetchone()
    reports = conn.execute("SELECT * FROM reports WHERE worker_name = ? ORDER BY id DESC", (worker_name,)).fetchall()
    conn.close()
    
    rep_list = []
    has_approved = False
    for r in reports:
        if r['status'] in ['hazard_approved', 'completed']:
            has_approved = True
        rep_list.append({
            'id': r['id'],
            'created_at': r['created_at'],
            'description': r['description'],
            'status': r['status'],
            'total_points': r['total_points'],
            'area_type': r['area_type'],
            'photo_violation': r['photo_violation'],
            'photo_fix': r['photo_fix'],
            'master_name': r['master_name']
        })
        
    score = user['score'] if user else 0
    
    return jsonify({
        'status': 'ok', 
        'worker_name': worker_name, 
        'score': score, 
        'has_pen': has_approved,
        'reports': rep_list
    })

@app.route('/api/create_report', methods=['POST'])
def create_report():
    worker_name = request.form.get('worker_name', '').strip()
    master_name = request.form.get('master_name', '').strip()
    description = request.form.get('description', '').strip()
    area_type = request.form.get('area_type', 'own')
    photo1 = request.files.get('photo1')
    
    if not worker_name or not master_name or not description:
        return jsonify({'status': 'error', 'message': 'Заполните все поля'}), 400
        
    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    p1_name = f"{ts}_v_{photo1.filename}" if photo1 else ""
    if photo1 and p1_name:
        photo1.save(os.path.join(UPLOAD_FOLDER, p1_name))
        
    conn = get_db()
    cur = conn.cursor()
    cur.execute("INSERT OR IGNORE INTO users (user_id, role, score) VALUES (?, 'initiator', 0)", (worker_name,))
    cur.execute("""INSERT INTO reports (worker_name, master_name, description, area_type, status, photo_violation, created_at)
                   VALUES (?, ?, ?, ?, 'pending_approval', ?, ?)""",
                (worker_name, master_name, description, area_type, p1_name, datetime.now().strftime('%d.%m.%Y %H:%M')))
    report_id = cur.lastrowid
    conn.commit()
    conn.close()
    return jsonify({'status': 'ok', 'report_id': report_id})

@app.route('/api/submit_fix', methods=['POST'])
def submit_fix():
    report_id = request.form.get('report_id')
    photo2 = request.files.get('photo2')
    
    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    p2_name = f"{ts}_f_{photo2.filename}" if photo2 else ""
    if photo2 and p2_name:
        photo2.save(os.path.join(UPLOAD_FOLDER, p2_name))
        
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""UPDATE reports 
                   SET photo_fix = ?, status = 'pending_fix_review' 
                   WHERE id = ?""", (p2_name, report_id))
    conn.commit()
    conn.close()
    return jsonify({'status': 'ok'})

@app.route('/api/admin_action', methods=['POST'])
def admin_action():
    data = request.get_json() or {}
    report_id = data.get('report_id')
    action = data.get('action')
    
    conn = get_db()
    cur = conn.cursor()
    report = cur.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
    if not report:
        conn.close()
        return jsonify({'status': 'error', 'message': 'Отчет не найден'}), 404
        
    worker = report['worker_name']
    master = report['master_name']
    area = report['area_type']
    
    if action == 'approve_hazard':
        cur.execute("UPDATE users SET score = score + 1 WHERE user_id = ?", (worker,))
        cur.execute("UPDATE reports SET status = 'hazard_approved', initial_point = 1, total_points = 1 WHERE id = ?", (report_id,))
        
    elif action == 'finalize_fix':
        bonus = 3 if area == 'own' else 5
        cur.execute("UPDATE users SET score = score + ? WHERE user_id = ?", (bonus, worker))
        if master and master != 'Не указан':
            cur.execute("INSERT OR IGNORE INTO users (user_id, role, score) VALUES (?, 'coordinator', 0)", (master,))
            cur.execute("UPDATE users SET score = score + ? WHERE user_id = ?", (bonus, master))
            
        cur.execute("""UPDATE reports 
                       SET status = 'completed', bonus_points = ?, total_points = initial_point + ? 
                       WHERE id = ?""", (bonus, bonus, report_id))
                       
    elif action == 'reject':
        cur.execute("UPDATE reports SET status = 'rejected' WHERE id = ?", (report_id,))
        
    conn.commit()
    conn.close()
    return jsonify({'status': 'ok'})

@app.route('/api/edit_report', methods=['POST'])
def edit_report():
    data = request.get_json() or {}
    report_id = data.get('report_id')
    new_worker = data.get('worker_name', '').strip()
    new_master = data.get('master_name', '').strip()
    new_desc = data.get('description', '').strip()
    new_area = data.get('area_type', 'own')
    
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""UPDATE reports 
                   SET worker_name = ?, master_name = ?, description = ?, area_type = ? 
                   WHERE id = ?""", (new_worker, new_master, new_desc, new_area, report_id))
    cur.execute("INSERT OR IGNORE INTO users (user_id, role, score) VALUES (?, 'initiator', 0)", (new_worker,))
    if new_master:
        cur.execute("INSERT OR IGNORE INTO users (user_id, role, score) VALUES (?, 'coordinator', 0)", (new_master,))
    conn.commit()
    conn.close()
    return jsonify({'status': 'ok'})

@app.route('/api/admin_set_score', methods=['POST'])
def admin_set_score():
    data = request.get_json() or {}
    user_id = data.get('user_id')
    new_score = int(data.get('score', 0))
    conn = get_db()
    conn.execute("UPDATE users SET score = ? WHERE user_id = ?", (new_score, user_id))
    conn.commit()
    conn.close()
    return jsonify({'status': 'ok'})

@app.route('/api/delete_photo', methods=['POST'])
def delete_photo():
    data = request.get_json() or {}
    report_id = data.get('report_id')
    photo_type = data.get('photo_type')
    
    conn = get_db()
    cur = conn.cursor()
    r = cur.execute("SELECT photo_violation, photo_fix FROM reports WHERE id = ?", (report_id,)).fetchone()
    if r:
        col = 'photo_violation' if photo_type == 'violation' else 'photo_fix'
        fname = r[col]
        if fname:
            fpath = os.path.join(UPLOAD_FOLDER, fname)
            if os.path.exists(fpath):
                try:
                    os.remove(fpath)
                except:
                    pass
            cur.execute(f"UPDATE reports SET {col} = '' WHERE id = ?", (report_id,))
            conn.commit()
    conn.close()
    return jsonify({'status': 'ok'})

@app.route('/api/admin_reset_all', methods=['POST'])
def admin_reset_all():
    conn = get_db()
    conn.execute("DELETE FROM reports")
    conn.execute("DELETE FROM users")
    conn.commit()
    conn.close()
    
    for f in os.listdir(UPLOAD_FOLDER):
        fp = os.path.join(UPLOAD_FOLDER, f)
        if os.path.isfile(fp):
            try:
                os.remove(fp)
            except:
                pass
    return jsonify({'status': 'ok'})

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)
