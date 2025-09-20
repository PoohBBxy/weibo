from functools import wraps
from flask import session, jsonify

def login_required_api(f):
    """
    用于 API 的登录验证装饰器。
    如果用户未登录，返回 JSON 格式的 401 错误，
    而不是跳转到登录页。
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        username = session.get('username')
        if not username:
            return jsonify({
                'status': 'error',
                'message': '未登录或会话已失效'
            }), 401
        return f(*args, **kwargs)
    return decorated_function