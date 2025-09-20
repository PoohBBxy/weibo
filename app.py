from flask import Flask, session, request, redirect, render_template, flash, jsonify
from flask_mail import Mail
from views.user.utils import get_current_user_info
from extensions import mail

app = Flask(__name__)
app.secret_key = 'supersecret'

# --- 邮件配置 ---
app.config['MAIL_SERVER'] = 'smtp.qq.com'
app.config['MAIL_PORT'] = 465
app.config['MAIL_USE_SSL'] = True
app.config['MAIL_USERNAME'] = 'wang88776@foxmail.com'
app.config['MAIL_PASSWORD'] = 'ozhixwayjfkkdjhi'
app.config['MAIL_DEFAULT_SENDER'] = ('情感分析平台', 'wang88776@foxmail.com')
app.config['MAIL_CHARSET'] = 'utf-8'

mail.init_app(app)

@app.route('/')
def hello_world():
    if session.get('username'):
        return redirect('/page/home')
    return redirect('/user/login')


@app.before_request
def before_requese():
    """
    全局请求拦截器 (升级版)
    在每个请求处理之前运行，用于实现全局的权限验证和状态检查。
    """
    # 规则1：允许静态文件和favicon.ico通过
    if request.path.startswith('/static') or request.path == '/favicon.ico':
        return

    # 规则2：定义无需登录即可访问的公开页面
    public_paths = (
        '/user/login',
        '/user/register',
        '/user/forgot-password',
        '/user/reset-password',
        '/user/send-verification-code'
    )
    if request.path.startswith(public_paths):
        if session.get('username') and request.path in ['/user/login', '/user/register']:
             return redirect('/page/home')
        return

    # --- 从这里开始，都是需要登录才能访问的路径 ---
    username = session.get('username')
    if not username:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'message': '会话已过期，请重新登录。'}), 401
        return redirect('/user/login')

    user_info = get_current_user_info(username)

    if not user_info or user_info.get('status') == 'disabled':
        session.pop('username', None)
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
             return jsonify({'success': False, 'message': '您的账户已被禁用或信息已失效，系统已强制您下线。'}), 401
        else:
             flash("您的账户已被禁用或信息已失效，系统已强制您下线。", "error")
             return redirect('/user/login')


@app.errorhandler(404)
def page_not_found(e):
    return render_template('404.html'), 404


# --- 蓝图注册 (保持不变) ---
from views.page import page
from views.user import user
from views.announcement import announcement
from views.data import data
from views.spider import spider
from views.user.user_management import umb

app.register_blueprint(page.pb)
app.register_blueprint(user.ub)
app.register_blueprint(announcement.ab)
app.register_blueprint(umb)
app.register_blueprint(data.db)
app.register_blueprint(spider.sb)

# Inject current user info (nickname, role, avatar) into all templates
@app.context_processor
def inject_user_info():
    username = session.get('username')
    if not username:
        return {}
    try:
        info = get_current_user_info(username)
        if not info:
            return {}
        # 关键修复：将整个用户信息字典作为 'current_user' 传递给模板
        # 这样模板中的 {{ current_user.id }} 就能正确工作了
        return {
            'current_user': info,
            'nickname': info.get('nickname') or username,
            'user_role': info.get('role'),
            'avatar_url': info.get('avatar_url')
        }
    except Exception:
        return {}

if __name__ == '__main__':
    # Enable threaded server and disable reloader to avoid double processes that interfere with SSE/threads
    app.run(debug=True, threaded=True, use_reloader=False)
