import os

app_code = '''import os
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
'''

html_code = '''<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <title>Оцени свою безопасность</title>
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background-color: #f1f5f9; margin: 0; display: flex; justify-content: center; }
        .app-container { width: 100%; max-width: 440px; background: white; min-height: 100vh; display: flex; flex-direction: column; box-shadow: 0 0 20px rgba(0,0,0,0.08); position: relative; }
        .header { background-color: #1e3a8a; color: white; padding: 14px 18px; display: flex; align-items: center; justify-content: center; gap: 12px; border-bottom: 3px solid #ea580c; }
        .header-logo { width: 38px; height: 38px; border-radius: 50%; background: white; object-fit: cover; }
        .header h3 { margin: 0; font-size: 17px; font-weight: 700; }
        .content { padding: 16px; flex: 1; display: flex; flex-direction: column; }
        .screen { display: none; flex-direction: column; flex: 1; }
        .screen.active { display: flex; }
        
        /* Виджет цели на главном экране */
        .home-goal-card { background: linear-gradient(135deg, #1e3a8a 0%, #1e40af 100%); color: white; border-radius: 12px; padding: 14px 16px; margin-bottom: 12px; box-shadow: 0 4px 12px rgba(30, 58, 138, 0.15); }
        .home-goal-header { display: flex; justify-content: space-between; align-items: baseline; }
        .home-goal-points { font-size: 24px; font-weight: 800; color: #f59e0b; }
        .progress-bar-bg { background: rgba(255, 255, 255, 0.25); border-radius: 8px; height: 10px; width: 100%; overflow: hidden; margin: 8px 0 6px 0; }
        .progress-bar-fill { background: #10b981; height: 100%; width: 0%; transition: width 0.4s; }
        
        .pen-status-pill { display: none; background: #ecfdf5; border: 1px solid #10b981; color: #065f46; font-size: 11px; font-weight: 700; padding: 6px 10px; border-radius: 20px; margin-bottom: 12px; align-items: center; gap: 6px; }

        .bubble { background: #f8fafc; border-left: 4px solid #1e3a8a; padding: 12px 14px; border-radius: 8px; font-size: 14px; line-height: 1.45; color: #1e293b; margin-bottom: 14px; white-space: pre-line; }
        
        .btn { display: block; width: 100%; padding: 13px; margin-bottom: 10px; border: 1.5px solid #ea580c; background: white; color: #0f172a; border-radius: 25px; font-size: 15px; font-weight: 600; cursor: pointer; text-align: center; box-sizing: border-box; }
        .btn:active { background: #fff7ed; }
        .btn-action { background: #1e3a8a; border: none; color: white; border-radius: 10px; font-weight: 600; margin-top: 10px; }
        .btn-green { background: #10b981; border: none; color: white; border-radius: 8px; font-weight: bold; padding: 9px 12px; font-size: 13px; cursor: pointer; }
        
        label { font-size: 13px; font-weight: 600; color: #334155; margin-bottom: 4px; display: block; }
        input[type="text"], textarea { width: 100%; padding: 11px; margin-bottom: 12px; border: 1.5px solid #cbd5e1; border-radius: 8px; box-sizing: border-box; font-family: inherit; font-size: 14px; }
        
        .area-select { display: flex; gap: 10px; margin-bottom: 15px; }
        .area-btn { flex: 1; padding: 12px; border: 2px solid #cbd5e1; border-radius: 10px; background: white; font-weight: 600; font-size: 13px; cursor: pointer; text-align: center; }
        .area-btn.active { border-color: #1e3a8a; background: #eff6ff; color: #1e3a8a; }
        
        .upload-box { border: 2px dashed #94a3b8; background: #f8fafc; border-radius: 10px; padding: 20px 15px; text-align: center; color: #64748b; margin-bottom: 15px; cursor: pointer; }
        .upload-box.done { border-color: #10b981; background: #ecfdf5; color: #059669; font-weight: bold; }
        .file-input { display: none; }
        
        .report-card { background: #f8fafc; border: 1.5px solid #e2e8f0; border-radius: 10px; padding: 12px; margin-bottom: 10px; }
        .report-card.ready-to-fix { border-color: #10b981; background: #f0fdf4; }
        .tag-status { font-size: 11px; font-weight: 700; padding: 3px 6px; border-radius: 4px; }
        .score-huge { font-size: 46px; font-weight: 800; color: #16a34a; text-align: center; margin: 10px 0; }

        /* Всплывающее окно подарка (ручки) */
        .gift-overlay { display: none; position: fixed; top: 0; left: 0; width: 100%; height: 100%; background: rgba(15, 23, 42, 0.75); z-index: 999; align-items: center; justify-content: center; padding: 20px; box-sizing: border-box; }
        .gift-popup { background: white; border-radius: 18px; padding: 24px 20px; text-align: center; max-width: 340px; width: 100%; box-shadow: 0 20px 25px -5px rgba(0, 0, 0, 0.3); animation: popIn 0.3s ease; }
        .gift-icon { font-size: 52px; margin-bottom: 8px; }
        .gift-title { font-size: 18px; font-weight: 800; color: #1e3a8a; margin-bottom: 8px; }
        .gift-desc { font-size: 13px; color: #475569; line-height: 1.5; margin-bottom: 18px; }
        @keyframes popIn { from { transform: scale(0.85); opacity: 0; } to { transform: scale(1); opacity: 1; } }
    </style>
</head>
<body>

<div class="app-container">
    <div class="header">
        <img src="/static/logo.png" onerror="this.style.display='none'" class="header-logo" alt="Лого">
        <h3>Оцени свою безопасность</h3>
    </div>
    
    <div class="content">
        <!-- 1. Главный экран -->
        <div id="scr-start" class="screen active">
            
            <div id="welcome-badge" style="background:#f1f5f9; color:#475569; padding:7px 12px; border-radius:8px; font-size:12px; margin-bottom:10px; font-weight:600; display:flex; justify-content:space-between; align-items:center;">
                <span>👤 Работник: <b id="main-user-name" style="color:#1e3a8a;">—</b></span>
                <span style="font-size:11px; text-decoration:underline; cursor:pointer; color:#ea580c;" onclick="changeUserPrompt()">сменить</span>
            </div>

            <!-- ВИДЖЕТ ЦЕЛИ ДО ПРЕМИИ 5000 НА ГЛАВНОМ ЭКРАНЕ -->
            <div class="home-goal-card">
                <div class="home-goal-header">
                    <span style="font-size: 13px; font-weight: 600;">🎯 Цель: премия 5 000 ₽</span>
                    <span class="home-goal-points"><span id="home-score">0</span> <small style="font-size: 13px; color: white;">/ 30 б.</small></span>
                </div>
                <div class="progress-bar-bg">
                    <div id="home-prog" class="progress-bar-fill"></div>
                </div>
                <div style="display: flex; justify-content: space-between; font-size: 11px; color: #cbd5e1;">
                    <span id="home-rem-text">Осталось: 30 баллов</span>
                    <span>Итоги квартала</span>
                </div>
            </div>

            <!-- БЕЙДЖ СТАТУСА РУЧКИ -->
            <div id="home-pen-pill" class="pen-status-pill">
                <span style="font-size: 16px;">🎁</span>
                <span>Твоя фирменная ручка ждет тебя в ООТиПрБ!</span>
            </div>

            <button class="btn" style="background:#1e3a8a; color:white; border:none; margin-bottom:12px;" onclick="startNewReport()">🚨 Зафиксировать новое нарушение</button>

            <!-- Список активных заявок работника -->
            <div style="display:flex; justify-content:space-between; align-items:center; margin: 4px 0 6px 0;">
                <label style="margin:0;">📋 Твои заявки в работе:</label>
                <button style="border:none; background:none; color:#2563eb; font-size:12px; cursor:pointer;" onclick="refreshUserTasks()">🔄 Обновить</button>
            </div>
            
            <div id="active-tasks-list" style="flex:1; overflow-y:auto; max-height: 270px; margin-bottom: 12px;">
                <div style="color:#94a3b8; text-align:center; padding:20px; font-size:13px;">Заявок пока нет. Нажмите синюю кнопку выше!</div>
            </div>

            <div style="margin-top: auto;">
                <button class="btn" onclick="openAccountPrompt()">💰 История закрытых заявок</button>
            </div>
        </div>

        <!-- 2. Личный кабинет (Архив) -->
        <div id="scr-account" class="screen">
            <div class="bubble">
                <b>Твой баланс: <span id="acc-points">0</span> баллов</b><br>
                Норматив квартала: 30 баллов для премии 5 000 ₽.
            </div>

            <label>Архив всех закрытых заявок:</label>
            <div id="acc-history" style="flex: 1; overflow-y: auto; max-height: 350px; margin-bottom: 12px;"></div>

            <div style="margin-top: auto;">
                <button class="btn" onclick="goTo('scr-start')">🔙 На главный экран</button>
            </div>
        </div>

        <!-- 3. Форма создания заявки: Шаг 1 -->
        <div id="scr-photo1" class="screen">
            <div class="bubble">Шаг 1 из 2: Сделай фото нарушения или опасности.
🎁 <b>За 1-е подтвержденное фото</b> дарим фирменную ручку участника!</div>
            <div id="box1" class="upload-box" onclick="triggerInput('f1')">📷 Нажмите, чтобы сделать фото</div>
            <input type="file" id="f1" class="file-input" accept="image/*" capture="environment" onchange="fileChosen(1)">
            <div style="margin-top: auto;">
                <button id="next1" class="btn btn-action" style="display:none;" onclick="goTo('scr-desc')">Далее ➔</button>
                <button class="btn" onclick="goTo('scr-start')">Отмена</button>
            </div>
        </div>

        <!-- 4. Форма создания заявки: Шаг 2 -->
        <div id="scr-desc" class="screen">
            <div class="bubble">Шаг 2 из 2: Укажите участников и чей это участок:</div>
            
            <label>Чей это технологический участок?</label>
            <div class="area-select">
                <div id="btn-area-own" class="area-btn active" onclick="setArea('own')">🏡 Мой участок<br><small style="font-weight:normal;">(+3 балла)</small></div>
                <div id="btn-area-other" class="area-btn" onclick="setArea('other')">🚀 Чужой участок<br><small style="font-weight:normal;">(+5 баллов)</small></div>
            </div>

            <label>ТВОЕ ФИО (Инициатор):</label>
            <input type="text" id="worker-name" placeholder="Например: Иванов И.И.">

            <label>ФИО мастера (Координатор участка):</label>
            <input type="text" id="master-name" placeholder="Например: Петров П.П.">

            <label>Место и суть нарушения:</label>
            <textarea id="desc-text" rows="2" placeholder="Цех, пролет и что произошло..."></textarea>

            <div style="margin-top: auto;">
                <button class="btn btn-action" onclick="submitInitialReport()">Отправить на допуск ➔</button>
                <button class="btn" onclick="goTo('scr-start')">Отмена</button>
            </div>
        </div>

        <!-- 5. Экран устранения конкретной заявки -->
        <div id="scr-photo2" class="screen">
            <div class="bubble" style="border-left-color: #10b981;">
                🟢 <b>Устранение опасности по заявке #<span id="fix-report-id"></span></b>
                <div id="fix-report-desc" style="font-weight:bold; margin-top:5px; color:#1e3a8a;"></div>
                <br>
                Сделайте и прикрепите <b>фото-подтверждение (как стало)</b>:
            </div>
            <div id="box2" class="upload-box" onclick="triggerInput('f2')">📷 Нажмите, чтобы сфотографировать результат</div>
            <input type="file" id="f2" class="file-input" accept="image/*" capture="environment" onchange="fileChosen(2)">
            <div style="margin-top: auto;">
                <button id="next2" class="btn btn-action" style="display:none;" onclick="submitFix()">Отправить отчет на приемку ➔</button>
                <button class="btn" onclick="goTo('scr-start')">Отложить (на главный экран)</button>
            </div>
        </div>

        <!-- 6. Экран поздравления -->
        <div id="scr-congrats" class="screen">
            <div class="bubble" style="border-left-color: #10b981; text-align: center;">
                🎉 <b>Поздравляем! Заявка закрыта!</b>
            </div>
            
            <div class="score-huge">+<span id="awarded-bonus">0</span> ⭐️</div>
            
            <div class="bubble" style="font-size: 14px; line-height: 1.6;">
                • Твой общий баланс: <b><span id="notify-total">0</span> баллов</b><br>
                • Мастеру начислено: <b>+<span id="notify-master-bonus">0</span> баллов</b> 👨‍🏭
            </div>

            <div style="margin-top: auto;">
                <button class="btn" onclick="goTo('scr-start'); refreshUserTasks();">🏠 К моим заявкам</button>
            </div>
        </div>
    </div>

    <!-- ВСПЛЫВАЮЩИЙ ПОДАРОЧНЫЙ БАННЕР (РУЧКА) -->
    <div id="giftModal" class="gift-overlay">
        <div class="gift-popup">
            <div class="gift-icon">🎁🖋️</div>
            <div class="gift-title">Твой первый подарок готов!</div>
            <div class="gift-desc">
                Специалист ООТиПрБ выдал допуск к первой заявке! Тебе начислен <b>+1 балл</b>.<br><br>
                Зайди в <b>кабинет ООТиПрБ</b> и забери свою <b>фирменную корпоративную ручку участника</b>!
            </div>
            <button class="btn-green" style="width: 100%; padding: 12px; font-size: 15px;" onclick="closeGiftModal()">Отлично, заберу!</button>
        </div>
    </div>
</div>

<script>
    let activeFixReportId = null;
    let selectedArea = 'own';

    function goTo(id) {
        document.querySelectorAll('.screen').forEach(s => s.classList.remove('active'));
        document.getElementById(id).classList.add('active');
    }

    function setArea(type) {
        selectedArea = type;
        document.getElementById('btn-area-own').className = 'area-btn' + (type === 'own' ? ' active' : '');
        document.getElementById('btn-area-other').className = 'area-btn' + (type === 'other' ? ' active' : '');
    }

    function triggerInput(id) { document.getElementById(id).click(); }

    function fileChosen(n) {
        const inp = document.getElementById('f' + n);
        const box = document.getElementById('box' + n);
        if (inp.files && inp.files[0]) {
            box.classList.add('done');
            box.innerText = '✅ Фото прикреплено: ' + inp.files[0].name;
            document.getElementById('next' + n).style.display = 'block';
        }
    }

    function changeUserPrompt() {
        const name = prompt('Введите ваше ФИО:');
        if (name && name.trim()) {
            localStorage.setItem('safety_worker_name', name.trim());
            localStorage.removeItem('pen_modal_shown_' + name.trim());
            initUser();
        }
    }

    function initUser() {
        let name = localStorage.getItem('safety_worker_name');
        if (!name) {
            name = prompt('Добро пожаловать! Введите ваше ФИО:');
            if (name && name.trim()) {
                name = name.trim();
                localStorage.setItem('safety_worker_name', name);
            } else {
                name = 'Иванов И.И.';
            }
        }
        document.getElementById('main-user-name').innerText = name;
        document.getElementById('worker-name').value = name;
        refreshUserTasks();
    }

    function closeGiftModal() {
        document.getElementById('giftModal').style.display = 'none';
        const name = localStorage.getItem('safety_worker_name') || '';
        localStorage.setItem('pen_modal_shown_' + name, 'yes');
    }

    function startNewReport() {
        document.getElementById('desc-text').value = '';
        document.getElementById('f1').value = '';
        document.getElementById('box1').className = 'upload-box';
        document.getElementById('box1').innerText = '📷 Нажмите, чтобы сделать фото';
        document.getElementById('next1').style.display = 'none';
        goTo('scr-photo1');
    }

    function refreshUserTasks() {
        const name = localStorage.getItem('safety_worker_name');
        if (!name) return;

        fetch('/api/user_account', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ worker_name: name })
        })
        .then(r => r.json())
        .then(d => {
            // 1. Обновление виджета цели на главном экране
            document.getElementById('home-score').innerText = d.score;
            const pct = Math.min(100, Math.round((d.score / 30) * 100));
            document.getElementById('home-prog').style.width = pct + '%';
            const rem = Math.max(0, 30 - d.score);
            document.getElementById('home-rem-text').innerText = rem === 0 ? '🎉 Норматив 30 б. выполнен!' : 'Осталось до премии: ' + rem + ' б.';

            // 2. Проверка статуса ручки и показ модального окна
            const penPill = document.getElementById('home-pen-pill');
            if (d.has_pen) {
                penPill.style.display = 'flex';
                const key = 'pen_modal_shown_' + name;
                if (!localStorage.getItem(key)) {
                    document.getElementById('giftModal').style.display = 'flex';
                }
            } else {
                penPill.style.display = 'none';
            }

            // 3. Список активных задач
            const list = document.getElementById('active-tasks-list');
            list.innerHTML = '';

            const inProgress = d.reports ? d.reports.filter(r => r.status !== 'completed' && r.status !== 'rejected') : [];

            if (inProgress.length === 0) {
                list.innerHTML = '<div style="color:#94a3b8; text-align:center; padding:15px; font-size:13px;">Активных заявок нет.<br>Все нарушения устранены или еще не поданы 👍</div>';
            } else {
                inProgress.forEach(r => {
                    const card = document.createElement('div');
                    card.className = 'report-card' + (r.status === 'hazard_approved' ? ' ready-to-fix' : '');
                    
                    let statusHtml = '';
                    let actionBtn = '';

                    if (r.status === 'pending_approval') {
                        statusHtml = '<span class="tag-status" style="background:#fef3c7; color:#b45309;">⏳ Ждет допуска ООТиПрБ</span>';
                    } else if (r.status === 'hazard_approved') {
                        statusHtml = '<span class="tag-status" style="background:#dcfce7; color:#15803d;">🟢 Допуск выдан (+1 б.)</span>';
                        actionBtn = '<button class="btn-green" style="margin-top:8px; width:100%;" onclick="openFixScreen(' + r.id + ', \\'' + escape(r.description) + '\\')">📷 Прикрепить фото устранения</button>';
                    } else if (r.status === 'pending_fix_review') {
                        statusHtml = '<span class="tag-status" style="background:#ede9fe; color:#6d28d9;">⏳ На проверке ООТиПрБ</span>';
                    }

                    card.innerHTML = '<div style="display:flex; justify-content:space-between; align-items:center;">' +
                                     '<b>Заявка #' + r.id + '</b>' + statusHtml +
                                     '</div>' +
                                     '<div style="font-size:13px; color:#334155; margin-top:5px;">' + r.description + '</div>' +
                                     '<div style="font-size:11px; color:#64748b; margin-top:4px;">Мастер: ' + r.master_name + ' | ' + r.created_at + '</div>' +
                                     actionBtn;
                    list.appendChild(card);
                });
            }
        });
    }

    function openFixScreen(id, desc) {
        activeFixReportId = id;
        document.getElementById('fix-report-id').innerText = id;
        document.getElementById('fix-report-desc').innerText = unescape(desc);
        document.getElementById('f2').value = '';
        document.getElementById('box2').className = 'upload-box';
        document.getElementById('box2').innerText = '📷 Нажмите, чтобы сфотографировать результат';
        document.getElementById('next2').style.display = 'none';
        goTo('scr-photo2');
    }

    function submitInitialReport() {
        const worker = document.getElementById('worker-name').value.trim();
        const master = document.getElementById('master-name').value.trim();
        const desc = document.getElementById('desc-text').value.trim();
        const photo1 = document.getElementById('f1').files[0];

        if (!worker || !master || !desc) {
            alert('Пожалуйста, заполните все поля.');
            return;
        }

        localStorage.setItem('safety_worker_name', worker);

        const fd = new FormData();
        fd.append('worker_name', worker);
        fd.append('master_name', master);
        fd.append('description', desc);
        fd.append('area_type', selectedArea);
        if (photo1) fd.append('photo1', photo1);

        fetch('/api/create_report', { method: 'POST', body: fd })
        .then(r => r.json())
        .then(d => {
            if (d.status === 'ok') {
                alert('✅ Заявка зарегистрирована! Она появилась в списке на главном экране.');
                goTo('scr-start');
                refreshUserTasks();
            } else {
                alert(d.message);
            }
        });
    }

    function submitFix() {
        if (!activeFixReportId) return;
        const fd = new FormData();
        fd.append('report_id', activeFixReportId);
        const f2 = document.getElementById('f2').files[0];
        if (f2) fd.append('photo2', f2);

        fetch('/api/submit_fix', { method: 'POST', body: fd })
        .then(r => r.json())
        .then(d => {
            if (d.status === 'ok') {
                alert('✅ Фото устранения отправлено! Специалист ООТиПрБ проверит его.');
                goTo('scr-start');
                refreshUserTasks();
            }
        });
    }

    function openAccountPrompt() {
        const name = localStorage.getItem('safety_worker_name');
        if (!name) return;

        fetch('/api/user_account', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ worker_name: name })
        })
        .then(r => r.json())
        .then(d => {
            document.getElementById('acc-points').innerText = d.score;
            const list = document.getElementById('acc-history');
            list.innerHTML = '';
            const completed = d.reports ? d.reports.filter(r => r.status === 'completed' || r.status === 'rejected') : [];
            if (completed.length === 0) {
                list.innerHTML = '<div style="color:#94a3b8; text-align:center; padding:10px;">Завершенных заявок пока нет</div>';
            } else {
                completed.forEach(r => {
                    let stText = r.status === 'completed' ? 'Закрыта (+' + r.total_points + ' б.)' : 'Отклонена';
                    let stColor = r.status === 'completed' ? '#15803d' : '#b91c1c';
                    const item = document.createElement('div');
                    item.style = 'background:#f8fafc; border:1px solid #e2e8f0; border-radius:8px; padding:8px; margin-bottom:6px; font-size:12px;';
                    item.innerHTML = '<div style="display:flex; justify-content:space-between; font-weight:bold;">' +
                                     '<span>Заявка #' + r.id + '</span><span style="color:' + stColor + ';">' + stText + '</span>' +
                                     '</div>' +
                                     '<div style="color:#64748b; font-size:11px;">' + r.created_at + '</div>' +
                                     '<div>' + r.description + '</div>';
                    list.appendChild(item);
                });
            }
            goTo('scr-account');
        });
    }

    window.onload = initUser;
</script>
</body>
</html>
'''

with open('app.py', 'w', encoding='utf-8') as f:
    f.write(app_code)

with open('templates/index.html', 'w', encoding='utf-8') as f:
    f.write(html_code)

print("Обновление завершено! Цель на главном экране и модальное уведомление о ручке активны.")