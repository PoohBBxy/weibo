from flask import Flask, session, render_template, redirect, Blueprint, request, jsonify
import os
from datetime import datetime
from utils.getHomePageData import (
    getHomeTagsData, getHomeCommentsLikeCountTopFour, get_top_articles_by_interaction,
    get_hot_trends, get_key_propagators, get_sentiment_distribution,
    get_china_province_activity, get_gender_interest_data, get_word_cloud_data,
    update_all_data_cache, CACHE_FILE_PATH
)
from utils.query import query
from utils.decorators import login_required_api

pb = Blueprint('page', __name__, url_prefix="/page", template_folder='templates')


@pb.route('/home')
def home():
    """
    处理首页的请求。
    它会从 session 中获取用户名，调用 getHomeTagsData 来获取统计数据，
    然后将这些数据传递给 index.html 模板进行渲染。
    """
    username = session.get('username')
    if not username:
        return redirect('/user/login')

    user_data = query(
        "SELECT role, nickname FROM user WHERE username = %s LIMIT 1",
        [username],
        'select'
    )

    if not user_data:
        return jsonify({'status': 'error', 'message': '用户不存在'}), 403

    user_role, nickname = user_data[0]
    nickname = nickname or username

    home_data = getHomeTagsData()
    commentsLikeCountTopFour = getHomeCommentsLikeCountTopFour()
    topArticles = get_top_articles_by_interaction()
    hotTrends = get_hot_trends()
    key_propagators = get_key_propagators()
    sentiment_distribution = get_sentiment_distribution()

    # 根据缓存文件的最后修改时间来确定数据截止日期
    try:
        cache_mtime = os.path.getmtime(CACHE_FILE_PATH)
        last_updated = datetime.fromtimestamp(cache_mtime).strftime('%Y年%m月%d日 %H时%M分%S秒')
    except (OSError, FileNotFoundError):
        last_updated = "暂无记录"

    return render_template(
        'index.html',
        username=username,
        nickname=nickname,
        user_role=user_role,
        home_data=home_data,
        commentsLikeCountTopFour=commentsLikeCountTopFour,
        topArticles=topArticles,
        hotTrends=hotTrends,
        key_propagators=key_propagators,
        sentiment_distribution=sentiment_distribution,
        active_page='home',
        last_updated=last_updated
    )


@pb.route('/home-new')
def home_new():
    """新版仪表盘：沿用相同的数据上下文，模板为 dashboard_new.html"""
    username = session.get('username')
    if not username:
        return redirect('/user/login')

    user_data = query(
        "SELECT role, nickname FROM user WHERE username = %s LIMIT 1",
        [username],
        'select'
    )
    if not user_data:
        return jsonify({'status': 'error', 'message': '用户不存在'}), 403

    user_role, nickname = user_data[0]
    nickname = nickname or username

    home_data = getHomeTagsData()
    commentsLikeCountTopFour = getHomeCommentsLikeCountTopFour()
    topArticles = get_top_articles_by_interaction()
    hotTrends = get_hot_trends()
    key_propagators = get_key_propagators()
    sentiment_distribution = get_sentiment_distribution()

    try:
        cache_mtime = os.path.getmtime(CACHE_FILE_PATH)
        last_updated = datetime.fromtimestamp(cache_mtime).strftime('%Y年%m月%d日 %H时%M分%S秒')
    except (OSError, FileNotFoundError):
        last_updated = "暂无记录"

    return render_template(
        'dashboard_new.html',
        username=username,
        nickname=nickname,
        user_role=user_role,
        home_data=home_data,
        commentsLikeCountTopFour=commentsLikeCountTopFour,
        topArticles=topArticles,
        hotTrends=hotTrends,
        key_propagators=key_propagators,
        sentiment_distribution=sentiment_distribution,
        active_page='home',
        last_updated=last_updated
    )


@pb.route('/api/china_province_activity')
@login_required_api
def china_province_activity_api():
    data = get_china_province_activity()
    return jsonify(data)


@pb.route('/api/sentiment_distribution')
@login_required_api
def sentiment_distribution_api():
    data = get_sentiment_distribution()
    return jsonify(data)


@pb.route('/api/gender_interest_data')
@login_required_api
def gender_interest_data_api():
    data = get_gender_interest_data()
    return jsonify(data)


@pb.route('/api/word_cloud_data')
@login_required_api
def word_cloud_data_api():
    data = get_word_cloud_data()
    return jsonify(data)


@pb.route('/api/update_cache', methods=['POST'])
@login_required_api
def update_cache_api():
    """
    后台数据缓存更新，仅 admin/super_admin 可用。
    """
    username = session.get('username')
    if not username:
        return jsonify({'status': 'error', 'message': '未登录'}), 401

    user_role = session.get('role')
    if not user_role:
        user_role_data = query(
            "SELECT role FROM user WHERE username = %s LIMIT 1",
            [username],
            'select'
        )
        user_role = user_role_data[0][0] if user_role_data else 'user'

    if user_role not in {'admin', 'super_admin'}:
        return jsonify({'status': 'error', 'message': '权限不足'}), 403

    try:
        update_all_data_cache()
        return jsonify({'status': 'success', 'message': '缓存更新成功'})
    except Exception as e:
        return jsonify({'status': 'error', 'message': f'缓存更新失败: {str(e)}'}), 500

@pb.route('/map_test')
def map_test_page():
    return render_template('map_test.html')
