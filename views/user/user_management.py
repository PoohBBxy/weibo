import csv
import io
import random
import string
import time
from datetime import datetime
from functools import wraps
from flask import Blueprint, render_template, session, redirect, url_for, flash, request, jsonify, Response
from flask_mail import Message
from werkzeug.security import generate_password_hash
from extensions import mail
from utils.query import query
from views.user.utils import get_current_user_info, get_serializer

umb = Blueprint('user_management', __name__, url_prefix="/user-management", template_folder='templates')


def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        username = session.get('username')
        if not username:
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest': return jsonify(
                {'success': False, 'message': '会话已过期，请重新登录。'}), 401
            flash("请先登录", "warning");
            return redirect(url_for('user.login'))
        user_info = get_current_user_info(username)
        if not user_info or user_info.get('status') == 'disabled':
            session.pop('username', None)
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest': return jsonify(
                {'success': False, 'message': '您的账户已被禁用或会话已过期，系统已强制您下线。'}), 401
            flash("您的账户已被禁用或会话已过期，系统已强制您下线。", "error");
            return redirect(url_for('user.login'))
        if user_info.get('role') not in ['admin', 'super_admin']:
            flash("权限不足，无法访问此页面", "error");
            return redirect(url_for('page.home'))
        kwargs['current_user'] = user_info
        return f(*args, **kwargs)

    return decorated_function


@umb.route('/manage')
@admin_required
def manage_page(current_user):
    return render_template('manage_users.html', user_role=current_user.get('role'),
                           username=current_user.get('username'), nickname=current_user.get('nickname'),
                           current_user=current_user)


def _build_user_query(current_user):
    keyword = request.args.get('q', '').strip()
    role_filter = request.args.get('role', 'all').strip()
    status_filter = request.args.get('status', 'all').strip()
    start_date = request.args.get('start_date', '').strip()
    end_date = request.args.get('end_date', '').strip()
    wheres, params = ["1=1"], []
    if current_user.get('role') == 'admin':
        wheres.append("role != %s")
        params.append('super_admin')
    if keyword:
        wheres.append("(username LIKE %s OR nickname LIKE %s OR email LIKE %s)")
        keyword_param = f"%{keyword}%"
        params.extend([keyword_param, keyword_param, keyword_param])
    if role_filter != 'all': wheres.append("role = %s"); params.append(role_filter)
    if status_filter != 'all': wheres.append("status = %s"); params.append(status_filter)
    if start_date: wheres.append("CAST(createTime AS DATE) >= %s"); params.append(start_date)
    if end_date: wheres.append("CAST(createTime AS DATE) <= %s"); params.append(end_date)
    base_sql = f"FROM user WHERE {' AND '.join(wheres)}"
    sort_by = request.args.get('sortBy', 'id').strip()
    sort_order = request.args.get('sortOrder', 'desc').strip().upper()
    allowed_sort_columns = ['id', 'username', 'role', 'status', 'createTime']
    if sort_by not in allowed_sort_columns: sort_by = 'id'
    if sort_order not in ['ASC', 'DESC']: sort_order = 'DESC'
    order_by_clause = f"ORDER BY {sort_by} {sort_order}"
    return base_sql, params, order_by_clause


@umb.route('/api/users')
@admin_required
def get_users(current_user):
    page = int(request.args.get('page', 1));
    limit = int(request.args.get('limit', 10));
    offset = (page - 1) * limit
    base_query, params, order_by_clause = _build_user_query(current_user)
    count_sql = f"SELECT COUNT(*) {base_query}"
    total_records_result = query(count_sql, params, 'select')
    total_records = total_records_result[0][0] if total_records_result else 0
    total_pages = (total_records + limit - 1) // limit
    data_sql = f"SELECT id, username, nickname, email, role, status, avatar, DATE_FORMAT(createTime, '%%Y-%%m-%%d %%H:%%i:%%s') AS createTime {base_query} {order_by_clause} LIMIT %s OFFSET %s"
    users_data = query(data_sql, params + [limit, offset], 'select')
    users_list = [dict(zip(['id', 'username', 'nickname', 'email', 'role', 'status', 'avatar', 'createTime'], row)) for
                  row in users_data]
    return jsonify({'success': True, 'users': users_list,
                    'pagination': {'page': page, 'limit': limit, 'total_pages': total_pages,
                                   'total_records': total_records}})


@umb.route('/api/users/export', methods=['GET'])
@admin_required
def export_users_csv(current_user):
    base_query, params, order_by_clause = _build_user_query(current_user)
    export_sql = f"SELECT id, username, nickname, email, role, status, DATE_FORMAT(createTime, '%%Y-%%m-%%d %%H:%%i:%%s') AS createTime {base_query} {order_by_clause}"
    users_to_export = query(export_sql, params, 'select')
    output = io.StringIO();
    writer = csv.writer(output)
    writer.writerow(['ID', '用户名', '昵称', '邮箱', '角色', '状态', '注册时间'])
    role_map = {'user': '普通用户', 'admin': '管理员', 'super_admin': '超级管理员'}
    status_map = {'active': '正常', 'disabled': '已禁用'}
    for user_row in users_to_export:
        user_dict = dict(zip(['id', 'username', 'nickname', 'email', 'role', 'status', 'createTime'], user_row))
        writer.writerow([user_dict['id'], user_dict['username'], user_dict['nickname'] or '', user_dict['email'] or '',
                         role_map.get(user_dict['role'], user_dict['role']),
                         status_map.get(user_dict['status'], user_dict['status']), user_dict['createTime']])
    output.seek(0)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    return Response(output, mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment;filename=user_export_{timestamp}.csv"})


@umb.route('/api/user/update', methods=['POST'])
@admin_required
def update_user(current_user):
    data = request.json
    user_id = data.get('id')
    if not user_id: return jsonify({'success': False, 'message': '缺少用户ID'}), 400

    target_user_result = query("SELECT role FROM user WHERE id = %s", [user_id], 'select')
    if not target_user_result: return jsonify({'success': False, 'message': '目标用户不存在'}), 404
    target_role = target_user_result[0][0]

    if int(user_id) == current_user.get('id'):
        if any(k in data for k in ['role', 'status']):
            return jsonify({'success': False, 'message': '您不能修改自己的角色或状态'}), 403
    elif target_role == 'super_admin':
        return jsonify({'success': False, 'message': '权限不足，无法修改超级管理员的信息'}), 403
    elif current_user.get('role') == 'admin' and target_role == 'admin':
        return jsonify({'success': False, 'message': '权限不足，无法修改同级别管理员的信息'}), 403

    fields, params = [], []
    if 'nickname' in data:
        fields.append("nickname = %s");
        params.append(data.get('nickname', '').strip())

    if 'role' in data:
        new_role = data.get('role')
        if current_user.get('role') != 'super_admin':
            return jsonify({'success': False, 'message': '只有超级管理员可以更改用户角色'}), 403
        if new_role not in ['user', 'admin']:
            return jsonify({'success': False, 'message': '无效的目标角色'}), 400
        fields.append("role = %s")
        params.append(new_role)

    if 'status' in data:
        new_status = data.get('status')
        if new_status in ['active', 'disabled']:
            fields.append("status = %s");
            params.append(new_status)
            if new_status == 'disabled':
                ban_reason = data.get('ban_reason');
                ban_details = data.get('ban_details')
                fields.append("ban_reason = %s");
                params.append(ban_reason)
                fields.append("ban_details = %s");
                params.append(ban_details)
                print(
                    f"Admin '{current_user['username']}' disabled user ID {user_id}. Reason: {ban_reason}, Details: {ban_details}")
            else:  # 解封时清空原因
                fields.append("ban_reason = NULL");
                fields.append("ban_details = NULL")

    if not fields: return jsonify({'success': False, 'message': '没有提供任何需要更新的信息'}), 400

    query(f"UPDATE user SET {', '.join(fields)} WHERE id = %s", params + [user_id])
    return jsonify({'success': True, 'message': '用户信息更新成功'})


@umb.route('/api/user/delete', methods=['POST'])
@admin_required
def delete_user(current_user):
    user_id = request.json.get('id')
    if not user_id: return jsonify({'success': False, 'message': '缺少用户ID'}), 400

    if current_user['role'] != 'super_admin': return jsonify(
        {'success': False, 'message': '权限不足，只有超级管理员可删除用户'}), 403
    if int(user_id) == current_user.get('id'): return jsonify(
        {'success': False, 'message': '您不能删除自己的账户。'}), 403

    target_role_result = query("SELECT role FROM user WHERE id = %s", [user_id], 'select')
    if not target_role_result: return jsonify({'success': False, 'message': '用户不存在'}), 404
    if target_role_result[0][0] == 'super_admin': return jsonify(
        {'success': False, 'message': '无法删除超级管理员'}), 403

    query("DELETE FROM user WHERE id = %s", [user_id])
    return jsonify({'success': True, 'message': '用户已删除'})


@umb.route('/api/user/reset-password', methods=['POST'])
@admin_required
def reset_password(current_user):
    user_id = request.json.get('id')
    if not user_id: return jsonify({'success': False, 'message': '缺少用户ID'}), 400

    user_data = query("SELECT username, email, role FROM user WHERE id = %s", [user_id], 'select')
    if not user_data: return jsonify({'success': False, 'message': '用户不存在'}), 404
    username, email, role = user_data[0]

    if int(user_id) != current_user.get('id'):  # 不能重置自己的密码，防止误操作
        if role == 'super_admin': return jsonify(
            {'success': False, 'message': '权限不足，无法重置超级管理员的密码'}), 403
        if current_user.get('role') == 'admin' and role == 'admin': return jsonify(
            {'success': False, 'message': '权限不足，无法重置同级别管理员的密码'}), 403

    reset_method = request.json.get('reset_method', 'email')

    def generate_and_set_password():
        pwd = ''.join(random.choices(string.ascii_letters + string.digits, k=12));
        hashed_pwd = generate_password_hash(pwd, method='pbkdf2:sha256')
        query("UPDATE user SET password = %s WHERE id = %s", [hashed_pwd, user_id]);
        return pwd

    if email:
        if reset_method == 'generate':
            new_password = generate_and_set_password(); return jsonify(
                {'success': True, 'message': '已为用户生成随机密码。', 'new_password': new_password})
        else:
            try:
                token = get_serializer().dumps(email, salt='password-reset-salt');
                url = url_for('user.reset_with_token', token=token, _external=True)
                msg = Message("[情感分析平台] - 管理员密码重置", recipients=[email],
                              html=f"<p>您好, {username}，</p><p>管理员已为您的账户申请重置密码。请点击以下链接设置新密码：<a href='{url}'>{url}</a></p><p>此链接30分钟后失效。</p>")
                mail.send(msg);
                return jsonify({'success': True, 'message': f'已向用户 {username} 的邮箱发送重置链接。'})
            except Exception as e:
                return jsonify({'success': False, 'message': f'邮件发送失败: {e}'}), 500
    else:
        new_password = generate_and_set_password(); return jsonify(
            {'success': True, 'message': '该用户未绑定邮箱，已生成随机密码。', 'new_password': new_password})
