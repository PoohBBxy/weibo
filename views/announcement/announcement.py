import os
import time
import math
import re
from flask import Blueprint, render_template, request, session, flash, redirect, url_for, jsonify, Response
from flask_mail import Message
from werkzeug.utils import secure_filename
from utils.query import query
from views.user.utils import get_current_user_info  # 修正为从 utils 导入
from functools import wraps
from datetime import datetime
import json
from extensions import mail

# --- 蓝图初始化 ---
ab = Blueprint('announcement', __name__,
               url_prefix="/announcement",
               template_folder='templates',
               static_folder='static')


def _check_and_publish_scheduled():
    """
    检查所有'scheduled'状态的公告，如果发布时间已到，则更新为'published'.
    这是一个核心函数，用于处理定时发布和服务器重启后的“追赶”发布。
    """
    try:
        now = datetime.now()
        # 查找所有状态为 'scheduled' 且发布时间已过的公告
        sql = "UPDATE announcements SET status = 'published' WHERE status = 'scheduled' AND publish_at <= %s"
        # query 函数执行 UPDATE/INSERT 时，通常会返回影响的行数
        rows_affected = query(sql, [now], qtype='no_select')
        if rows_affected > 0:
            print(f"[{now.strftime('%Y-%m-%d %H:%M:%S')}] Auto-published {rows_affected} scheduled announcements.")
    except Exception as e:
        print(f"Error during scheduled announcement check: {e}")


# --- 装饰器：权限检查 ---
def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        username = session.get('username')
        if not username:
            flash("请先登录", "warning")
            return redirect(url_for('user.login'))
        user_info = get_current_user_info(username)
        if not user_info or user_info.get('role') not in ['admin', 'super_admin']:
            flash("无权访问：此页面仅限管理员。", "error")
            return redirect(url_for('page.home'))
        kwargs['current_user'] = user_info
        return f(*args, **kwargs)

    return decorated_function


# --- 文件上传配置 ---
UPLOAD_FOLDER = 'static/announcement_files'
if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'pdf', 'doc', 'docx', 'xls', 'xlsx', 'zip', 'rar'}


def allowed_file(filename):
    return '.' in filename and \
        filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def get_file_type(filename):
    ext = filename.rsplit('.', 1)[1].lower()
    if ext in ['png', 'jpg', 'jpeg', 'gif']: return 'image'
    if ext == 'pdf': return 'pdf'
    return 'zip'


@ab.route('/publish', methods=['GET', 'POST'])
@admin_required
def publish_announcement(current_user):
    if request.method == 'GET':
        return render_template('publish_announcement.html', **current_user, user_role=current_user.get('role'),
                               edit_mode=False, data={})

    title = request.form.get('title', '').strip()
    content = request.form.get('content', '').strip()
    priority = request.form.get('priority', 'medium')
    target_audience = request.form.get('target_audience', 'all')
    show_as_popup = 'show_as_popup' in request.form
    author_username = current_user['username']
    file_db_path, file_type = None, None
    publish_at_str = request.form.get('publish_at', '').strip()

    status = 'published'
    publish_at = datetime.now()  # 默认立即发布

    if publish_at_str:
        try:
            publish_at_dt = datetime.strptime(publish_at_str, '%Y-%m-%d %H:%M')
            if publish_at_dt > datetime.now():
                status = 'scheduled'
                publish_at = publish_at_dt
        except ValueError:
            flash("定时发布的时间格式不正确！", "error")
            return redirect(url_for('announcement.publish_announcement'))

    if not all([title, content]):
        flash("公告标题和内容不能为空！", "warning")
        return redirect(url_for('announcement.publish_announcement'))

    if len(title) > 50:
        flash("标题长度不能超过50个字符！", "error")
        return redirect(url_for('announcement.publish_announcement'))

    if 'file' in request.files:
        file = request.files['file']
        if file and file.filename != '' and allowed_file(file.filename):
            # Enforce max file size 20MB
            try:
                pos = file.stream.tell()
            except Exception:
                pos = 0
            try:
                file.stream.seek(0, os.SEEK_END)
                size = file.stream.tell()
            finally:
                file.stream.seek(pos)
            if size > 20 * 1024 * 1024:
                flash("附件大小不能超过 20MB", "error")
                return redirect(url_for('announcement.publish_announcement'))
            timestamp = int(time.time())
            filename = secure_filename(f"{author_username}_{timestamp}_{file.filename}")
            filepath = os.path.join(UPLOAD_FOLDER, filename)
            file.save(filepath)
            file_db_path = os.path.join('announcement_files', filename).replace('\\', '/')
            file_type = get_file_type(filename)

    sql = """
        INSERT INTO announcements 
        (title, content, status, priority, target_audience, show_as_popup, file_url, file_type, author_username, publish_at) 
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    """
    params = [title, content, status, priority, target_audience, 1 if show_as_popup else 0, file_db_path, file_type,
              author_username, publish_at]
    query(sql, params, qtype='no_select')

    flash(f"✅ 公告已{'计划在 ' + publish_at_str if status == 'scheduled' else '成功'}发布！", "success")
    return redirect(url_for('announcement.manage_page'))


@ab.route('/list')
def system_announcements():
    username = session.get('username')
    if not username: return redirect(url_for('user.login'))
    current_user = get_current_user_info(username)
    if not current_user:  # Handle user in session but not in DB
        session.clear()
        return redirect(url_for('user.login'))
    return render_template('system_announcements.html', **current_user, user_role=current_user.get('role'),
                           active_page='system_announcements')


@ab.route('/api/list')
def api_get_announcements():
    _check_and_publish_scheduled()
    try:
        username = session.get('username')
        if not username: return jsonify({'error': '用户未登录'}), 401
        current_user = get_current_user_info(username)
        if not current_user: return jsonify({'error': '用户认证失败'}), 401

        page, limit = request.args.get('page', 1, type=int), 5
        offset = (page - 1) * limit
        priority = request.args.get('priority', 'all')
        start_date = request.args.get('start_date')
        end_date = request.args.get('end_date')
        kw = (request.args.get('q') or '').strip()
        sort_order = (request.args.get('order') or 'DESC').upper()
        if sort_order not in ('ASC', 'DESC'):
            sort_order = 'DESC'

        base_sql_select = """
            SELECT 
                a.id, a.title, a.content, a.priority, a.target_audience, a.show_as_popup, 
                a.file_url, a.file_type, a.author_username, 
                DATE_FORMAT(a.created_at, '%%Y-%%m-%%d %%H:%%i') AS created_at_formatted,
                ar.id IS NOT NULL as is_read 
            FROM announcements a 
            LEFT JOIN announcement_reads ar ON a.id = ar.announcement_id AND ar.user_username = %s
        """
        base_sql_count = "SELECT COUNT(a.id) FROM announcements a"

        where_clauses = ["a.status = 'published'"]
        params = [username]  # for select
        count_params = []  # for count

        user_role = current_user.get('role', 'user')
        if user_role not in ['admin', 'super_admin']:
            where_clauses.append("(a.target_audience = 'all' OR a.target_audience = 'users')")

        if priority != 'all':
            where_clauses.append("a.priority = %s")
            params.append(priority)
            count_params.append(priority)
        if kw:
            where_clauses.append("(a.title LIKE %s OR a.content LIKE %s OR a.author_username LIKE %s)")
            like_kw = f"%{kw}%"
            params.extend([like_kw, like_kw, like_kw])
            count_params.extend([like_kw, like_kw, like_kw])
        if start_date:
            where_clauses.append("DATE(a.created_at) >= %s")
            params.append(start_date)
            count_params.append(start_date)
        if end_date:
            where_clauses.append("DATE(a.created_at) <= %s")
            params.append(f"{end_date} 23:59:59")
            count_params.append(f"{end_date} 23:59:59")

        if where_clauses:
            count_where_conditions = [cond for cond in where_clauses if "ar." not in cond]
            where_sql_for_count = " WHERE " + " AND ".join(count_where_conditions)
            base_sql_count += where_sql_for_count

            where_sql_for_select = " WHERE " + " AND ".join(where_clauses)
            base_sql_select += where_sql_for_select

        announcements_data = query(f"{base_sql_select} ORDER BY a.created_at {sort_order} LIMIT %s OFFSET %s",
                                   params + [limit, offset], qtype='select')
        total_count_result = query(base_sql_count, count_params, qtype='select')
        total_count = total_count_result[0][0] if total_count_result else 0
        total_pages = math.ceil(total_count / limit)

        column_names = ['id', 'title', 'content', 'priority', 'target_audience', 'show_as_popup', 'file_url',
                        'file_type', 'author_username', 'created_at_formatted', 'is_read']
        announcements_list = [dict(zip(column_names, row)) for row in announcements_data]

        for item in announcements_list:
            content_text = re.sub(r'<.*?>', '', item['content'] or '')
            item['content_preview'] = (content_text[:80] + '...') if len(content_text) > 80 else content_text

        return jsonify(
            {'announcements': announcements_list, 'pagination': {'currentPage': page, 'totalPages': total_pages}})
    except Exception as e:
        print(f"Error in /api/list: {e}")
        return jsonify({'error': '服务器内部错误，无法获取公告列表。'}), 500


@ab.route('/api/unread-count')
def get_unread_count():
    _check_and_publish_scheduled()
    """获取未读公告数量的API"""
    try:
        username = session.get('username')
        if not username:
            return jsonify({'unread_count': 0})

        current_user = get_current_user_info(username)
        if not current_user:
            return jsonify({'unread_count': 0})

        sql = """
                    SELECT COUNT(a.id)
                    FROM announcements a
                    LEFT JOIN announcement_reads ar ON a.id = ar.announcement_id AND ar.user_username = %s
                    WHERE a.status = 'published' AND ar.id IS NULL
                """
        params = [username]

        # 如果是普通用户，只统计对他们可见的公告
        user_role = current_user.get('role', 'user')
        if current_user.get('role') not in ['admin', 'super_admin']:
            sql += " AND (a.target_audience = 'all' OR a.target_audience = 'users')"

        result = query(sql, params, qtype='select')
        unread_count = result[0][0] if result and result[0] else 0

        return jsonify({'unread_count': unread_count})
    except Exception as e:
        print(f"Error in /api/unread-count: {e}")
        return jsonify({'error': '服务器内部错误，无法获取未读数量。'}), 500


@ab.route('/api/popup')
def get_popup_announcements():
    _check_and_publish_scheduled()
    """获取【未读】的弹窗公告API"""
    try:
        username = session.get('username')
        if not username:
            return jsonify([])
        current_user = get_current_user_info(username)

        if not current_user:
            return jsonify([])

        user_role = current_user.get('role', 'user')
        role_clause = ""
        if user_role not in ['admin', 'super_admin']:
            role_clause = "AND (a.target_audience = 'all' OR a.target_audience = 'users')"
        sql = f"""
            SELECT a.id, a.title, a.content, a.file_url, a.author_username,
                   DATE_FORMAT(a.created_at, '%%Y-%%m-%%d %%H:%%i') AS created_at_formatted
            FROM announcements a
            LEFT JOIN announcement_reads ar ON a.id = ar.announcement_id AND ar.user_username = %s
            WHERE a.show_as_popup = 1 AND ar.id IS NULL {role_clause} AND a.status = 'published'
            ORDER BY a.priority DESC, a.created_at DESC
        """
        popups_data = query(sql, [username], qtype='select')
        popups = []
        for r in popups_data:
            item = {
                'id': r[0],
                'title': r[1],
                'content': r[2],
                'file_url': r[3],
                'author_username': r[4],
                'created_at_formatted': r[5],
            }
            if item['file_url']:
                item['file_full_url'] = url_for('static', filename=item['file_url'])
            popups.append(item)
        return jsonify(popups)
    except Exception as e:
        print(f"Error in /api/popup: {e}")
        return jsonify({'error': '服务器内部错误，无法获取弹窗公告。'}), 500


@ab.route('/api/detail/<int:announcement_id>')
def api_get_announcement_detail(announcement_id):
    if not session.get('username'): return jsonify({'error': '用户未登录'}), 401
    sql = """
            SELECT 
                id, title, content, priority, target_audience, show_as_popup, 
                file_url, file_type, author_username,
                DATE_FORMAT(created_at, '%%Y-%%m-%%d %%H:%%i') AS created_at_formatted,
                status, publish_at
            FROM announcements 
            WHERE id = %s
        """
    data = query(sql, [announcement_id], qtype='select')
    if not data: return jsonify({'error': '公告不存在'}), 404
    column_names = [
        'id', 'title', 'content', 'priority', 'target_audience', 'show_as_popup',
        'file_url', 'file_type', 'author_username', 'created_at_formatted',
        'status', 'publish_at'
    ]
    announcement = dict(zip(column_names, data[0]))
    if announcement.get('file_url'):
        announcement['file_full_url'] = url_for('static', filename=announcement['file_url'])

    return jsonify(announcement)


@ab.route('/api/mark-as-read', methods=['POST'])
def mark_as_read():
    username = session.get('username')
    if not username: return jsonify({'success': False, 'message': '用户未登录'}), 401
    announcement_id = request.json.get('id')
    if not announcement_id: return jsonify({'success': False, 'message': '缺少公告ID'}), 400
    query("INSERT IGNORE INTO announcement_reads (user_username, announcement_id) VALUES (%s, %s)",
          [username, announcement_id], qtype='no_select')
    return jsonify({'success': True})


@ab.route('/delete/<int:announcement_id>', methods=['POST'])
@admin_required
def delete_announcement(current_user, announcement_id):
    try:
        file_to_delete = query("SELECT file_url FROM announcements WHERE id = %s", [announcement_id], qtype='select')
        if file_to_delete and file_to_delete[0][0]:
            file_path = os.path.join('static', file_to_delete[0][0])
            if os.path.exists(file_path): os.remove(file_path)
        query("DELETE FROM announcements WHERE id = %s", [announcement_id], qtype='no_select')
        return jsonify({'success': True, 'message': '公告已成功删除。'})
    except Exception as e:
        print(f"Error deleting announcement: {e}")
        return jsonify({'success': False, 'message': '删除失败，服务器内部错误。'})


@ab.route('/api/upload-image', methods=['POST'])
@admin_required
def upload_image_for_editor(current_user):
    """处理Quill编辑器上传的图片"""
    if 'image' not in request.files:
        return jsonify({'success': False, 'message': '没有找到上传的图片文件'}), 400

    file = request.files['image']

    if file.filename == '':
        return jsonify({'success': False, 'message': '未选择文件'}), 400

    if file and allowed_file(file.filename):
        try:
            # Enforce 20MB max for editor images as well
            try:
                pos = file.stream.tell()
            except Exception:
                pos = 0
            try:
                file.stream.seek(0, os.SEEK_END)
                size = file.stream.tell()
            finally:
                file.stream.seek(pos)
            if size > 20 * 1024 * 1024:
                return jsonify({'success': False, 'message': '图片大小不能超过 20MB'}), 400
            # 创建一个更安全的文件名，避免文件名冲突和安全问题
            timestamp = int(time.time())
            author_username = current_user.get('username', 'unknown')
            # 提取文件扩展名
            ext = file.filename.rsplit('.', 1)[1].lower()
            filename = secure_filename(f"content_{author_username}_{timestamp}.{ext}")

            # UPLOAD_FOLDER 已在文件顶部定义
            filepath = os.path.join(UPLOAD_FOLDER, filename)
            file.save(filepath)

            # 构建可从浏览器访问的完整URL
            file_url = url_for('static', filename=os.path.join('announcement_files', filename).replace('\\', '/'),
                               _external=True)

            return jsonify({'success': True, 'url': file_url})
        except Exception as e:
            print(f"Error saving uploaded image: {e}")
            return jsonify({'success': False, 'message': '服务器保存文件失败'}), 500

    return jsonify({'success': False, 'message': '文件类型不被允许'}), 400


from flask import request, jsonify, render_template, abort, session


def _get_current_user_for_announcement():
    username = session.get('username')
    if not username:
        return None

    # 优先使用已存在的、更健壮的函数
    if 'get_current_user_info' in globals() or 'get_current_user_info' in locals():
        user_data = get_current_user_info(username)
        if user_data:
            return user_data

    # 作为后备方案
    row = query("SELECT id, username, role FROM user WHERE username=%s LIMIT 1", [username], qtype='select')
    if row and row[0]:
        return dict(zip(['id', 'username', 'role'], row[0]))
    return None


def _roles_required(*roles):
    def deco(fn):
        from functools import wraps
        @wraps(fn)
        def wrap(*args, **kwargs):
            user = _get_current_user_for_announcement()
            if not user or user.get('role') not in roles:
                abort(403)
            return fn(*args, **kwargs)

        return wrap

    return deco


def _can_manage_by_username(item, user):
    """超管任意；管理员仅能管理自己创建（按用户名比对）"""
    if not user:
        return False
    if user['role'] == 'super_admin':
        return True
    return user['role'] == 'admin' and str(item['author_username']) == str(user['username'])


@ab.route('/manage')
@_roles_required('admin', 'super_admin')
def manage_page():
    _check_and_publish_scheduled()
    user = get_current_user_info(session.get('username'))
    if not user:
        # 如果用户信息获取失败，可以做个保护，跳转到登录页
        flash("用户会话已过期，请重新登录。", "warning")
        return redirect(url_for('user.login'))

    # 在这里添加了 current_user=user，将整个user对象传递给模板
    return render_template('manage_announcements.html', **user, current_user=user, user_role=user['role'])

@ab.route('/api/manage/list')
@_roles_required('admin', 'super_admin')
def api_manage_list():
    user = _get_current_user_for_announcement()
    page = max(int(request.args.get('page', 1)), 1)
    size = max(int(request.args.get('size', 10)), 1)
    kw = (request.args.get('q') or '').strip()
    status_filter = (request.args.get('status') or 'all').strip()
    sort_order = (request.args.get('order') or 'DESC').upper()
    if sort_order not in ('ASC', 'DESC'):
        sort_order = 'DESC'
    priority = request.args.get('priority', 'all')
    start = (request.args.get('start_date') or '').replace('/', '-')
    end = (request.args.get('end_date') or '').replace('/', '-')

    wheres, params = ["1=1"], []

    if kw:
        wheres.append("(a.title LIKE %s OR a.content LIKE %s OR a.author_username LIKE %s)")
        like_kw = f"%{kw}%"
        params.extend([like_kw, like_kw, like_kw])
    if priority in ('low', 'medium', 'high'):
        wheres.append("a.priority = %s")
        params.append(priority)
    if status_filter in ('published', 'scheduled'):
        wheres.append("a.status = %s")
        params.append(status_filter)
    if start:
        wheres.append("DATE(a.created_at) >= %s")
        params.append(start)
    if end:
        wheres.append("DATE(a.created_at) <= %s")
        params.append(end)

    base_sql = f" FROM announcements a WHERE {' AND '.join(wheres)} "

    total_params = list(params)
    total_result = query(f"SELECT COUNT(1) AS c {base_sql}", total_params, qtype='select')
    total = total_result[0][0] if total_result and total_result[0] else 0

    data_params = list(params)
    data_params.extend([size, (page - 1) * size])
    rows_data = query(f"""
            SELECT a.id,
                   a.title,
                   a.priority,
                   a.author_username,
                   a.target_audience,
                   a.status,
                   DATE_FORMAT(a.publish_at, '%%Y-%%m-%%d %%H:%%i') AS publish_at_formatted,
                   (SELECT COUNT(*) FROM announcement_reads ar WHERE ar.announcement_id = a.id) AS read_count,
                   CASE
                       WHEN a.target_audience = 'all' THEN (SELECT COUNT(*) FROM user)
                       WHEN a.target_audience = 'admins' THEN (SELECT COUNT(*) FROM user WHERE role IN ('admin', 'super_admin'))
                       WHEN a.target_audience = 'users' THEN (SELECT COUNT(*) FROM user WHERE role NOT IN ('admin', 'super_admin'))
                       ELSE 0
                   END AS total_readers
            {base_sql}
            ORDER BY a.publish_at {sort_order}
            LIMIT %s OFFSET %s
        """, data_params, qtype='select')

    column_names = ['id', 'title', 'priority', 'author_username', 'target_audience', 'status', 'publish_at_formatted',
                    'read_count', 'total_readers']
    rows = [dict(zip(column_names, row)) for row in rows_data]

    for r in rows:
        r['can_delete'] = _can_manage_by_username(r, user)
        r['can_edit'] = _can_manage_by_username(r, user)

    return jsonify({
        "items": rows,
        "pagination": {
            "page": page,
            "size": size,
            "total": total,
            "total_pages": (total + size - 1) // size
        }
    })


@ab.route('/api/manage/delete', methods=['POST'])
@_roles_required('admin', 'super_admin')
def api_manage_delete():
    user = _get_current_user_for_announcement()
    data = request.get_json(silent=True) or {}
    ann_id = int(data.get('id') or 0)

    row_data = query("SELECT id, author_username FROM announcements WHERE id=%s", [ann_id], qtype='select')
    if not row_data:
        return jsonify({"success": False, "message": "公告不存在"}), 404

    row = dict(zip(['id', 'author_username'], row_data[0]))
    if not _can_manage_by_username(row, user):
        return jsonify({"success": False, "message": "无权删除"}), 403

    query("DELETE FROM announcements WHERE id=%s", [ann_id], qtype='no_select')
    return jsonify({"success": True})


@ab.route('/edit/<int:ann_id>', methods=['GET', 'POST'])
@_roles_required('admin', 'super_admin')
def edit_announcement(ann_id):
    user = get_current_user_info(session.get('username'))

    if request.method == 'POST':
        # --- POST 请求处理 ---
        title = (request.form.get('title') or '').strip()
        content = request.form.get('content') or ''
        priority = request.form.get('priority') or 'medium'
        target_audience = request.form.get('target_audience') or 'all'
        show_as_popup = 'show_as_popup' in request.form
        publish_at_str = request.form.get('publish_at', '').strip()
        clear_reads = 'clear_reads' in request.form

        if len(title) > 50:
            flash("标题长度不能超过50个字符！", "error")
            return redirect(url_for('announcement.edit_announcement', ann_id=ann_id))

        status = 'published'
        publish_at = datetime.now()

        if publish_at_str:
            try:
                publish_at_dt = datetime.strptime(publish_at_str, '%Y-%m-%d %H:%M')
                if publish_at_dt > datetime.now():
                    status = 'scheduled'
                    publish_at = publish_at_dt
            except ValueError:
                flash("定时发布的时间格式不正确！", "error")
                return redirect(url_for('announcement.edit_announcement', ann_id=ann_id))

        # --- 可选：更换附件 ---
        file = request.files.get('file')
        fields = [
            "title = %s",
            "content = %s",
            "status = %s",
            "priority = %s",
            "target_audience = %s",
            "show_as_popup = %s",
            "publish_at = %s",
        ]
        params = [title, content, status, priority, target_audience, show_as_popup, publish_at]

        if file and file.filename:
            if not allowed_file(file.filename):
                flash("不支持的附件类型", "error")
                return redirect(url_for('announcement.edit_announcement', ann_id=ann_id))
            # Enforce max file size 20MB
            try:
                pos = file.stream.tell()
            except Exception:
                pos = 0
            try:
                file.stream.seek(0, os.SEEK_END)
                size = file.stream.tell()
            finally:
                file.stream.seek(pos)
            if size > 20 * 1024 * 1024:
                flash("附件大小不能超过 20MB", "error")
                return redirect(url_for('announcement.edit_announcement', ann_id=ann_id))

            # 删除旧文件（如果有）
            old = query("SELECT file_url FROM announcements WHERE id = %s", [ann_id], qtype='select')
            if old and old[0][0]:
                old_path = os.path.join('static', old[0][0])
                try:
                    if os.path.exists(old_path):
                        os.remove(old_path)
                except Exception as e:
                    print(f"Remove old file failed: {e}")

            # 保存新文件
            timestamp = int(time.time())
            author_username = user.get('username', 'unknown')
            filename = secure_filename(f"{author_username}_{timestamp}_{file.filename}")
            filepath = os.path.join(UPLOAD_FOLDER, filename)
            file.save(filepath)
            file_db_path = os.path.join('announcement_files', filename).replace('\\', '/')
            file_type = get_file_type(filename)
            fields.extend(["file_url = %s", "file_type = %s"])
            params.extend([file_db_path, file_type])

        params.append(ann_id)
        sql = f"UPDATE announcements SET {', '.join(fields)} WHERE id = %s"
        query(sql, params, qtype='no_select')

        # 可选：清除阅读记录
        if clear_reads:
            try:
                query("DELETE FROM announcement_reads WHERE announcement_id = %s", [ann_id], qtype='no_select')
            except Exception as e:
                print(f"Clear reads failed for announcement {ann_id}: {e}")

        flash("✅ 公告更新成功！", "success")
        return redirect(url_for('announcement.manage_page'))

    # --- GET 请求处理 ---
    column_names = ['id', 'title', 'content', 'status', 'priority', 'target_audience', 'show_as_popup', 'file_url',
                    'file_type', 'author_username', 'publish_at', 'created_at']
    res_data = query(f"SELECT {', '.join(column_names)} FROM announcements WHERE id=%s", [ann_id], qtype='select')
    if not res_data: abort(404)

    item = dict(zip(column_names, res_data[0]))

    if item['publish_at'] and item['status'] == 'scheduled':
        item['publish_at_str'] = item['publish_at'].strftime('%Y-%m-%d %H:%M')
    else:
        item['publish_at_str'] = ''

    if not _can_manage_by_username(item, user):
        abort(403)

    return render_template('publish_announcement.html',
                           edit_mode=True, data=item, user_role=user['role'], **user)


@ab.route('/api/manage/readers/<int:ann_id>')
@_roles_required('admin', 'super_admin')
def get_announcement_readers(ann_id):
    """
    根据公告ID，获取已读用户列表和总数
    """
    try:
        page = request.args.get('page', 1, type=int)
        size = request.args.get('size', 5, type=int)  # 弹窗内每页显示条数
        offset = (page - 1) * size

        count_sql = "SELECT COUNT(*) FROM announcement_reads WHERE announcement_id = %s"
        total_result = query(count_sql, [ann_id], qtype='select')
        total_count = total_result[0][0] if total_result and total_result[0] else 0

        readers = []
        if total_count > 0:
            # 获取阅读者列表，并关联用户表以获取昵称
            sql = """
                SELECT ar.user_username, u.nickname, ar.read_at
                FROM announcement_reads ar
                LEFT JOIN user u ON ar.user_username = u.username
                WHERE ar.announcement_id = %s
                ORDER BY ar.read_at DESC
                LIMIT %s OFFSET %s
            """
            readers_data = query(sql, [ann_id, size, offset], qtype='select')

            readers = []
            if readers_data:
                for row in readers_data:
                    readers.append({
                        "username": row[0],
                        "nickname": row[1] or row[0],  # 如果没有昵称，则显示用户名
                        "read_at": row[2].strftime('%Y-%m-%d %H:%M:%S')
                    })

        return jsonify({
            "success": True,
            "readers": readers,
            "pagination": {
                "current_page": page,
                "total_pages": (total_count + size - 1) // size,
                "total_count": total_count
            }
        })
    except Exception as e:
        print(f"Error fetching readers for announcement {ann_id}: {e}")
        return jsonify({"success": False, "message": "服务器错误，无法获取阅读者列表。"}), 500


@ab.route('/api/manage/unread_readers/<int:ann_id>')
@_roles_required('admin', 'super_admin')
def get_announcement_unread_readers(ann_id):
    """
    根据公告ID，获取【未读】用户列表（支持分页）
    """
    try:
        page = request.args.get('page', 1, type=int)
        size = request.args.get('size', 10, type=int)
        offset = (page - 1) * size

        # 1. 获取公告的目标群体
        announcement_info = query("SELECT target_audience FROM announcements WHERE id = %s", [ann_id], qtype='select')
        if not announcement_info:
            return jsonify({"success": False, "message": "公告不存在"}), 404
        target_audience = announcement_info[0][0]

        # 2. 根据目标群体构建用户筛选条件
        role_filter = ""
        if target_audience == 'admins':
            role_filter = "AND u.role IN ('admin', 'super_admin')"
        elif target_audience == 'users':
            role_filter = "AND u.role NOT IN ('admin', 'super_admin')"

        # 3. 查询未读用户总数
        count_sql = f"""
            SELECT COUNT(u.id) FROM user u
            WHERE u.username NOT IN (
                SELECT ar.user_username FROM announcement_reads ar WHERE ar.announcement_id = %s
            ) {role_filter}
        """
        total_result = query(count_sql, [ann_id], qtype='select')
        total_count = total_result[0][0] if total_result else 0

        # 4. 查询当前页的未读用户列表
        sql = f"""
            SELECT u.username, u.nickname FROM user u
            WHERE u.username NOT IN (
                SELECT ar.user_username FROM announcement_reads ar WHERE ar.announcement_id = %s
            ) {role_filter}
            ORDER BY u.username
            LIMIT %s OFFSET %s
        """
        unread_data = query(sql, [ann_id, size, offset], qtype='select')

        unread_readers = [{'username': r[0], 'nickname': r[1] or r[0]} for r in unread_data]

        return jsonify({
            "success": True,
            "unread_readers": unread_readers,
            "pagination": {
                "current_page": page,
                "total_pages": (total_count + size - 1) // size,
                "total_count": total_count
            }
        })
    except Exception as e:
        print(f"Error fetching unread readers for announcement {ann_id}: {e}")
        return jsonify({"success": False, "message": "服务器错误，无法获取未读用户列表。"}), 500


@ab.route('/api/manage/remind/<int:ann_id>', methods=['POST'])
@_roles_required('admin', 'super_admin')
def remind_unread_users(ann_id):
    """
    提醒所有未读用户。
    目前的实现方式是重置他们的阅读状态（如果有的话），确保他们能看到未读提示。
    """
    try:
        success_count, fail_count, msg_text = _remind_unread_for_announcement(ann_id)
        return jsonify({"success": True, "message": msg_text, "success_count": success_count, "fail_count": fail_count})
    except Exception as e:
        print(f"Error sending reminders for {ann_id}: {e}")
        return jsonify({"success": False, "message": "提醒失败，服务器错误。"}), 500


def _remind_unread_for_announcement(ann_id):
    ann_data = query("SELECT title, target_audience FROM announcements WHERE id = %s", [ann_id], qtype='select')
    if not ann_data:
        raise ValueError('公告不存在')
    ann_title, target_audience = ann_data[0]
    role_filter = ""
    if target_audience == 'admins':
        role_filter = "AND u.role IN ('admin', 'super_admin')"
    elif target_audience == 'users':
        role_filter = "AND u.role NOT IN ('admin', 'super_admin')"

    sql = f"""
        SELECT u.email, COALESCE(u.nickname, u.username) AS name
        FROM user u
        WHERE u.email IS NOT NULL AND u.email != ''
          AND u.username NOT IN (
            SELECT ar.user_username FROM announcement_reads ar WHERE ar.announcement_id = %s
          ) {role_filter}
    """
    recipients = query(sql, [ann_id], qtype='select')

    link = url_for('announcement.system_announcements', _external=True)
    subject = f"[情感分析平台] 公告提醒：{ann_title}"
    success_count, fail_count = 0, 0
    for email, name in recipients:
        try:
            msg = Message(subject=subject, recipients=[email], html=f"""
                <p>您好，{name}：</p>
                <p>您有一条未读公告：<strong>{ann_title}</strong></p>
                <p>请点击以下链接查看详情：<a href="{link}">{link}</a></p>
                <p style=\"color:#888\">系统自动提醒，请勿回复。</p>
            """, charset='utf-8')
            mail.send(msg)
            success_count += 1
        except Exception as e:
            print(f"Mail send failed to {email}: {e}")
            fail_count += 1

    msg_text = "没有未读用户需要提醒。" if (success_count + fail_count) == 0 else (
        f"提醒完成：成功 {success_count} 封" + (f"，失败 {fail_count} 封" if fail_count else "")
    )
    return success_count, fail_count, msg_text


@ab.route('/api/manage/remind/batch', methods=['POST'])
@_roles_required('admin', 'super_admin')
def remind_unread_users_batch():
    try:
        payload = request.get_json(silent=True) or {}
        ids = payload.get('ids') or []
        if not isinstance(ids, list) or not ids:
            return jsonify({"success": False, "message": "请选择至少一条公告"}), 400
        total_ok, total_fail = 0, 0
        for ann_id in ids:
            try:
                ok, fail, _ = _remind_unread_for_announcement(int(ann_id))
                total_ok += ok; total_fail += fail
            except Exception as e:
                print(f"Batch remind error for {ann_id}: {e}")
        msg = f"批量提醒完成：成功 {total_ok} 封" + (f"，失败 {total_fail} 封" if total_fail else "")
        return jsonify({"success": True, "message": msg, "success_count": total_ok, "fail_count": total_fail})
    except Exception as e:
        print(f"Error in batch remind: {e}")
        return jsonify({"success": False, "message": "批量提醒失败，服务器错误。"}), 500
