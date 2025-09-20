# -*- coding: utf-8 -*-
from flask import Blueprint, render_template, request, jsonify, Response
from functools import wraps
from flask import session, redirect
from utils.query import get_connection as get_db_connection
import pymysql
import threading
import time
import json
import os
import csv
import io
from datetime import datetime

# 关键修复：添加 template_folder='templates' 来指定此蓝图的模板文件夹
db = Blueprint('data', __name__, url_prefix='/data', template_folder='templates')

# Optional spider modules for ad-hoc recrawl
try:
    from spiders.main import WeiboDataManager
    from spiders import spiderComments as scom
    from views.spider.spider import _log as spider_log
except Exception:
    WeiboDataManager, scom = None, None

REQUIRED_HEADER_KEYS = ['Cookie', 'Referer', 'User-Agent', 'X-Requested-With', 'X-XSRF-TOKEN']
HEADER_FALLBACKS = {
    'Referer': 'https://weibo.com/',
    'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36',
    'X-Requested-With': 'XMLHttpRequest',
}


def login_required(f):
    """登录保护装饰器"""

    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'username' not in session:
            # 对于AJAX请求，返回JSON错误
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify(success=False, message="会话已过期，请重新登录。"), 401
            return redirect('/user/login')
        return f(*args, **kwargs)

    return decorated_function


@db.route('/manage')
@login_required
def manage_page():
    """渲染数据源管理页面"""
    return render_template('manage_data.html')


@db.route('/api/stats', methods=['GET'])
@login_required
def get_stats():
    """获取文章和评论的总数统计"""
    conn = get_db_connection()
    if not conn:
        return jsonify(success=False, message="数据库连接失败"), 500
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cursor:
            cursor.execute("SELECT COUNT(*) as count FROM articles")
            article_count = cursor.fetchone()['count']

            cursor.execute("SELECT COUNT(*) as count FROM comments")
            comment_count = cursor.fetchone()['count']

            return jsonify(success=True, data={'articles': article_count, 'comments': comment_count})
    except Exception as e:
        return jsonify(success=False, message=str(e)), 500
    finally:
        if conn:
            conn.close()


def _stream_csv(rows_iter, header):
    """Stream CSV with header first, even when no data rows."""
    bom = '\ufeff'
    # write header first
    sio = io.StringIO()
    writer = csv.writer(sio)
    writer.writerow(header)
    yield bom + sio.getvalue()
    # then stream rows
    for chunk in rows_iter:
        for row in chunk:
            sio = io.StringIO()
            writer = csv.writer(sio)
            writer.writerow(row)
            yield sio.getvalue()


def build_dynamic_query(base_query, filters, searchable_fields, date_field):
    """构建动态查询语句 (已优化)"""
    where_clauses = []
    params = []

    q = filters.get('q')
    if q:
        search_or_clauses = [f"`{field}` LIKE %s" for field in searchable_fields]
        where_clauses.append(f"({' OR '.join(search_or_clauses)})")
        params.extend([f"%{q}%"] * len(searchable_fields))

    # 通用筛选
    for field in ['region', 'authorName']:
        if filters.get(field):
            where_clauses.append(f"`{field}` LIKE %s")
            params.append(f"%{filters[field]}%")

    # 文章特定筛选
    if filters.get('isVip') and filters['isVip'] != 'all':
        where_clauses.append("`isVip` = %s")
        params.append(filters['isVip'])

    # 评论特定筛选
    author_gender = filters.get('authorGender')
    if author_gender and author_gender != 'all':
        if author_gender == 'unknown':
            where_clauses.append("(`authorGender` IS NULL OR `authorGender` = '' OR `authorGender` = 'unknown')")
        elif author_gender == 'm':
            where_clauses.append("`authorGender` IN (%s,%s,%s,%s,%s)")
            params.extend(['m', 'M', 'male', 'MALE', '男'])
        elif author_gender == 'f':
            where_clauses.append("`authorGender` IN (%s,%s,%s,%s,%s)")
            params.extend(['f', 'F', 'female', 'FEMALE', '女'])

    if filters.get('sentiment') and filters['sentiment'] != 'all':
        if filters['sentiment'] == 'none':
            where_clauses.append("(`sentiment_label` IS NULL OR `sentiment_label` = '')")
        else:
            where_clauses.append("`sentiment_label` = %s")
            params.append(filters['sentiment'])
    if filters.get('articleId'):
        where_clauses.append("`articleId` = %s")
        params.append(filters['articleId'])

    # 日期筛选
    start_date = filters.get('start_date')
    if start_date:
        where_clauses.append(f"`{date_field}` >= %s")
        params.append(start_date)

    end_date = filters.get('end_date')
    if end_date:
        where_clauses.append(f"`{date_field}` <= %s")
        params.append(f"{end_date} 23:59:59")

    query = base_query
    if where_clauses:
        query += " WHERE " + " AND ".join(where_clauses)

    return query, params


@db.route('/api/article/<article_id>', methods=['GET'])
@login_required
def get_single_article(article_id):
    """获取单篇文章的详细信息"""
    conn = get_db_connection()
    if not conn:
        return jsonify(success=False, message="数据库连接失败"), 500
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cursor:
            cursor.execute("SELECT * FROM articles WHERE id = %s", (article_id,))
            article = cursor.fetchone()
            if article:
                return jsonify(success=True, data=article)
            else:
                return jsonify(success=False, message="未找到指定的文章"), 404
    except Exception as e:
        return jsonify(success=False, message=str(e)), 500
    finally:
        if conn:
            conn.close()

@db.route('/api/comment/<comment_id>', methods=['GET'])
@login_required
def get_single_comment(comment_id):
    """获取单条评论的详细信息"""
    conn = get_db_connection()
    if not conn:
        return jsonify(success=False, message="数据库连接失败"), 500
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cursor:
            cursor.execute("SELECT * FROM comments WHERE commentId = %s", (comment_id,))
            comment = cursor.fetchone()
            if comment:
                return jsonify(success=True, data=comment)
            else:
                return jsonify(success=False, message="未找到指定的评论"), 404
    except Exception as e:
        return jsonify(success=False, message=str(e)), 500
    finally:
        if conn:
            conn.close()


@db.route('/api/missing-comments', methods=['GET'])
@login_required
def list_articles_missing_comments():
    """List articles where commentsLen > 0 but no comments exist in DB."""
    page = max(int(request.args.get('page', 1)), 1)
    limit = max(int(request.args.get('limit', 10)), 1)
    offset = (page - 1) * limit
    conn = get_db_connection()
    if not conn:
        return jsonify(success=False, message="数据库连接失败"), 500
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cursor:
            # Robust approach: join with aggregated comment counts
            count_sql = (
                "SELECT COUNT(*) AS cnt "
                "FROM articles a LEFT JOIN (SELECT articleId, COUNT(*) AS cnt FROM comments GROUP BY articleId) c ON c.articleId = a.id "
                "WHERE a.commentsLen > 0 AND COALESCE(c.cnt, 0) = 0"
            )
            cursor.execute(count_sql)
            total = cursor.fetchone()['cnt']

            data_sql = (
                "SELECT a.id, a.authorName, a.commentsLen, DATE_FORMAT(a.created_at, '%%Y-%%m-%%d %%H:%%i:%%s') AS created_at "
                "FROM articles a LEFT JOIN (SELECT articleId, COUNT(*) AS cnt FROM comments GROUP BY articleId) c ON c.articleId = a.id "
                "WHERE a.commentsLen > 0 AND COALESCE(c.cnt, 0) = 0 "
                "ORDER BY a.created_at DESC LIMIT %s OFFSET %s"
            )
            cursor.execute(data_sql, (limit, offset))
            rows = cursor.fetchall()
        return jsonify(success=True, items=rows, pagination={'total': total, 'page': page, 'limit': limit})
    except Exception as e:
        return jsonify(success=False, message=f"查询失败: {e}"), 200
    finally:
        try:
            conn.close()
        except Exception:
            pass


@db.route('/api/missing-comments/check', methods=['GET'])
@login_required
def check_single_missing_article():
    """Check if a given articleId qualifies: commentsLen>0 and no comments rows present."""
    article_id = (request.args.get('articleId') or '').strip()
    if not article_id:
        return jsonify(success=False, message='缺少 articleId'), 400
    conn = get_db_connection()
    if not conn:
        return jsonify(success=False, message='数据库连接失败'), 500
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute(
                "SELECT id, authorName, IFNULL(commentsLen,0) AS commentsLen, DATE_FORMAT(created_at, '%%Y-%%m-%%d %%H:%%i:%%s') AS created_at "
                "FROM articles WHERE id=%s",
                (article_id,)
            )
            art = cur.fetchone()
            if not art:
                return jsonify(success=False, message='文章不存在'), 404
            # has any comments?
            cur.execute("SELECT EXISTS(SELECT 1 FROM comments WHERE articleId=%s LIMIT 1) AS hasc", (article_id,))
            row = cur.fetchone() or {}
            hasc = int(row.get('hasc') or 0)
            try:
                comm_len = int(art.get('commentsLen') or 0)
            except Exception:
                comm_len = 0
            qualifies = (comm_len > 0) and (hasc == 0)
            return jsonify(success=True, qualifies=qualifies, item=art if qualifies else None, comment_count=0 if hasc == 0 else 1)
    except Exception as e:
        # Return 200 with error message to help diagnose on UI
        return jsonify(success=False, message=f'检查失败: {e}')
    finally:
        try: conn.close()
        except Exception: pass


@db.route('/api/missing-comments/all', methods=['GET'])
@login_required
def list_all_missing_articles():
    """Return ALL missing-comment articles (no pagination). Use cautiously."""
    conn = get_db_connection()
    if not conn:
        return jsonify(success=False, message='数据库连接失败'), 500
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cursor:
            sql = (
                "SELECT a.id "
                "FROM articles a LEFT JOIN (SELECT articleId, COUNT(*) AS cnt FROM comments GROUP BY articleId) c ON c.articleId = a.id "
                "WHERE a.commentsLen > 0 AND COALESCE(c.cnt, 0) = 0"
            )
            cursor.execute(sql)
            ids = [row['id'] for row in cursor.fetchall()]
        return jsonify(success=True, ids=ids, total=len(ids))
    except Exception as e:
        return jsonify(success=False, message=str(e)), 500
    finally:
        try: conn.close()
        except Exception: pass

@db.route('/api/missing-comments/headers', methods=['GET'])
@login_required
def get_missing_headers():
    """Provide latest stored headers for missing-comment recrawl dialog."""
    stored = _get_latest_spider_headers() or {}
    headers = {}
    for key in REQUIRED_HEADER_KEYS:
        value = ''
        if isinstance(stored, dict):
            value = str(stored.get(key) or '').strip()
        if not value and key in HEADER_FALLBACKS:
            value = HEADER_FALLBACKS[key]
        headers[key] = value
    return jsonify(success=True, headers=headers)



@db.route('/api/sentiment/summary', methods=['GET'])
@login_required
def sentiment_summary():
    """Return sentiment counts and a few latest unlabeled samples for UI."""
    conn = get_db_connection()
    if not conn: return jsonify(success=False, message='数据库连接失败'), 500
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute("SELECT COUNT(*) AS cnt FROM comments")
            total = cur.fetchone()['cnt']
            cur.execute("SELECT COUNT(*) AS cnt FROM comments WHERE sentiment_label='positive'")
            pos = cur.fetchone()['cnt']
            cur.execute("SELECT COUNT(*) AS cnt FROM comments WHERE sentiment_label='neutral'")
            neu = cur.fetchone()['cnt']
            cur.execute("SELECT COUNT(*) AS cnt FROM comments WHERE sentiment_label='negative'")
            neg = cur.fetchone()['cnt']
            cur.execute("SELECT COUNT(*) AS cnt FROM comments WHERE (sentiment_label IS NULL OR sentiment_label='')")
            none_cnt = cur.fetchone()['cnt']
            cur.execute("""
                SELECT commentId, content, DATE_FORMAT(created_at, '%%Y-%%m-%%d %%H:%%i:%%s') AS created_at, like_counts
                FROM comments
                WHERE (sentiment_label IS NULL OR sentiment_label='') AND content IS NOT NULL AND content<>''
                ORDER BY created_at DESC
                LIMIT 10
            """)
            samples = cur.fetchall()
        return jsonify(success=True, counts={'total': total, 'positive': pos, 'neutral': neu, 'negative': neg, 'none': none_cnt}, samples=samples)
    except Exception as e:
        return jsonify(success=False, message=str(e)), 500
    finally:
        try: conn.close()
        except Exception: pass


def _get_latest_spider_headers():
    """Fetch latest stored headers from spider_tasks for reuse in ad-hoc crawl."""
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT config_headers FROM spider_tasks ORDER BY id DESC LIMIT 1")
            r = cur.fetchone()
            if not r: return {}
            try:
                return json.loads(r[0] or '{}') if r[0] is not None else {}
            except Exception:
                return {}
    except Exception:
        return {}
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _merge_headers_for_recrawl(options: dict) -> dict:
    """Compose headers for recrawl operations using persisted config plus user overrides."""
    base = _get_latest_spider_headers() or {}
    headers = dict(base)
    provided = options.get('headers') if isinstance(options.get('headers'), dict) else {}
    for key, value in HEADER_FALLBACKS.items():
        headers.setdefault(key, value)
    # apply explicit overrides from new structure
    for key in REQUIRED_HEADER_KEYS:
        if key in provided and provided[key] is not None:
            headers[key] = str(provided[key]).strip()
    # backward compatibility with legacy fields
    opt_cookie = (options.get('cookie') or '').strip()
    opt_xsrf = (options.get('xsrf') or '').strip()
    if opt_cookie:
        headers['Cookie'] = opt_cookie
    if opt_xsrf:
        headers['X-XSRF-TOKEN'] = opt_xsrf
    # ensure required keys exist
    for key in REQUIRED_HEADER_KEYS:
        headers[key] = (headers.get(key) or '').strip()
    missing = [key for key in REQUIRED_HEADER_KEYS if not headers[key]]
    if missing:
        raise ValueError(f"缺少 Headers 字段: {', '.join(missing)}")
    return headers


def _recrawl_comments_worker(article_ids, options):
    if not article_ids:
        print("[补爬] 无文章可处理。")
        return
    if scom is None:
        print("[补爬] 无法加载爬虫模块 spiders.spiderComments。")
        return

    ts = int(time.time() * 1000)
    articles_csv = f'./adhoc_articles_{ts}.csv'
    comments_csv = f'./adhoc_comments_{ts}.csv'
    # 写入输入CSV
    try:
        with open(articles_csv, 'w', encoding='utf-8', newline='') as f:
            w = csv.writer(f)
            w.writerow(['articleId'])
            for aid in article_ids:
                w.writerow([aid])
    except Exception as e:
        print(f"[补爬] 生成输入CSV失败: {e}")
        return

    # 配置爬虫参数
    try:
        scom.ARTICLES_CSV_INPUT = articles_csv
        scom.COMMENTS_CSV_OUTPUT = comments_csv
        rpm = max(1, min(360, int(options.get('rpm', 120) or 120)))
        delay_min = max(0.0, float(options.get('delay_min', 3) or 3))
        delay_max = max(delay_min, float(options.get('delay_max', 6) or 6))
        scom.configure_rate_limit(
            rpm=rpm,
            min_delay=delay_min,
            max_delay=delay_max
        )
        headers = _merge_headers_for_recrawl(options)
        def _patched_headers():
            return headers
        scom.get_weibo_headers = _patched_headers
    except Exception as e:
        print(f"[补爬] 配置爬虫失败: {e}")
        return

    try:
        max_workers = max(1, min(20, int(options.get('max_workers', 8) or 8)))
        per_article = max(1, int(options.get('max_per_article', 100) or 100))
        scom.start_scraping_with_threads(
            max_workers=max_workers,
            max_comments_per_article=per_article
        )
    except Exception as e:
        print(f"[补爬] 抓取异常: {e}")
    # 导入到数据库
    try:
        if WeiboDataManager is None:
            print("[补爬] 无法加载 WeiboDataManager 以导入数据库。")
        else:
            mgr = WeiboDataManager()
            if mgr.connect_db():
                try:
                    mgr.create_tables()
                    ok = mgr.import_comments_from_csv(comments_csv)
                    print(f"[补爬] 导入数据库: {'成功' if ok else '失败'}")
                finally:
                    mgr.close_db()
    except Exception as e:
        print(f"[补爬] 导入阶段异常: {e}")
    # 清理临时文件
    for fp in (articles_csv, comments_csv):
        try:
            if os.path.exists(fp): os.remove(fp)
        except Exception:
            pass


@db.route('/api/crawl-missing-comments', methods=['POST'])
@login_required
def crawl_missing_comments():
    """Start background recrawl for selected article IDs missing comments."""
    data = request.get_json(silent=True) or {}
    article_ids = list(dict.fromkeys([str(x) for x in (data.get('article_ids') or []) if x]))
    options = data.get('options') or {}
    if not article_ids:
        return jsonify(success=False, message='请选择至少一篇文章'), 400
    try:
        _merge_headers_for_recrawl(options)
    except ValueError as e:
        return jsonify(success=False, message=str(e)), 400
    t = threading.Thread(target=_recrawl_comments_worker, args=(article_ids, options), daemon=True)
    t.start()
    return jsonify(success=True, message=f'已开始补爬 {len(article_ids)} 篇文章的评论')


@db.route('/api/sentiment/analyze-new', methods=['POST'])
@login_required
def analyze_new_sentiment():
    """Analyze sentiment for comments without a sentiment_label using model/yuqing.py."""
    try:
        from model.yuqing import SentimentPredictor, MODEL_PATH, BATCH_SIZE
    except Exception as e:
        return jsonify(success=False, message=f'加载情感模型失败: {e}'), 500

    payload = request.get_json(silent=True) if request.is_json else None
    limit_raw = (payload or {}).get('limit')
    limit = None
    if limit_raw not in (None, '', 0, '0'):
        try:
            limit_val = int(limit_raw)
            if limit_val > 0:
                limit = limit_val
        except (TypeError, ValueError):
            return jsonify(success=False, message='limit 参数无效'), 400

    conn = get_db_connection()
    if not conn: return jsonify(success=False, message='数据库连接失败'), 500
    try:
        # 获取未标注的评论
        with conn.cursor(pymysql.cursors.DictCursor) as cur:
            base_sql = "SELECT commentId, content FROM comments WHERE (sentiment_label IS NULL OR sentiment_label='') AND content IS NOT NULL AND content<>'' ORDER BY import_time DESC"
            if limit is not None:
                base_sql += " LIMIT %s"
                cur.execute(base_sql, (limit,))
            else:
                cur.execute(base_sql)
            rows = cur.fetchall()
        if not rows:
            return jsonify(success=True, message='没有需要分析的评论', analyzed=0)

        predictor = SentimentPredictor(MODEL_PATH)
        texts = [r['content'] for r in rows]
        results = predictor.predict(texts, batch_size=BATCH_SIZE if isinstance(BATCH_SIZE, int) and BATCH_SIZE > 0 else 16)
        # 批量更新
        updates = []
        for idx, r in enumerate(rows):
            label = results[idx]['label'] if idx < len(results) and 'label' in results[idx] else None
            if label:
                updates.append((label, r['commentId']))
        if updates:
            with conn.cursor() as cur:
                cur.executemany("UPDATE comments SET sentiment_label=%s WHERE commentId=%s", updates)
            conn.commit()
        return jsonify(success=True, message='分析完成', analyzed=len(rows), updated=len(updates))
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        return jsonify(success=False, message=f'分析失败: {e}'), 500
    finally:
        try:
            conn.close()
        except Exception:
            pass


@db.route('/api/recrawl/create-task', methods=['POST'])
@login_required
def create_recrawl_task():
    """Create a spider task that will recrawl comments for selected article IDs and appear in task manager."""
    payload = request.get_json(silent=True) or {}
    article_ids = [str(x).strip() for x in (payload.get('article_ids') or []) if str(x).strip()]
    options = payload.get('options') or {}
    if not article_ids:
        return jsonify(success=False, message='请选择至少一篇文章'), 400

    try:
        headers = _merge_headers_for_recrawl(options)
    except ValueError as e:
        return jsonify(success=False, message=str(e)), 400
    # Compose global config
    per_article = max(1, int(options.get('max_per_article', 100) or 100))
    max_workers = max(1, min(20, int(options.get('max_workers', 8) or 8)))
    rpm = max(1, min(360, int(options.get('rpm', 120) or 120)))
    delay_min = max(0.0, float(options.get('delay_min', 3) or 3))
    delay_max = max(delay_min, float(options.get('delay_max', 6) or 6))
    cfg_global = {
        'per_article_comments': per_article,
        'comments_max_workers': max_workers,
        'comments_rpm': rpm,
        'comments_delay_min': delay_min,
        'comments_delay_max': delay_max,
        'article_ids': article_ids,
    }

    # Insert into spider_tasks table
    conn = get_db_connection()
    if not conn:
        return jsonify(success=False, message='数据库连接失败'), 500
    try:
        username = session.get('username') or 'unknown'
        title = payload.get('title') or f"补爬({len(article_ids)})-{username}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
        target_articles = len(article_ids)
        target_comments = target_articles * cfg_global['per_article_comments']
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO spider_tasks (title, initiator, config_headers, config_global, target_articles, target_comments)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (title, username, json.dumps(headers, ensure_ascii=False), json.dumps(cfg_global, ensure_ascii=False), target_articles, target_comments)
            )
            task_id = cur.lastrowid
        conn.commit()
        # Log creation (best-effort)
        try:
            spider_log(task_id, 'INFO', f'已创建补爬任务，文章数: {target_articles}')
        except Exception:
            pass
        return jsonify(success=True, task_id=task_id, message='已创建任务，请前往任务管理启动')
    except Exception as e:
        try: conn.rollback()
        except Exception: pass
        return jsonify(success=False, message=str(e)), 500
    finally:
        try:
            conn.close()
        except Exception:
            pass


@db.route('/api/articles', methods=['GET'])
@login_required
def get_articles():
    args = request.args
    page, limit = int(args.get('page', 1)), int(args.get('limit', 10))
    offset = (page - 1) * limit
    sort_by, sort_order = args.get('sortBy', 'created_at'), args.get('sortOrder', 'desc')

    allowed_sort_fields = ['id', 'created_at', 'likeNum', 'commentsLen', 'reposts_count', 'contentLen']
    if sort_by not in allowed_sort_fields: sort_by = 'created_at'

    base_query = "FROM articles"
    searchable_fields = ['id', 'content', 'authorName', 'region']
    query, params = build_dynamic_query(base_query, args, searchable_fields, 'created_at')

    conn = get_db_connection()
    if not conn: return jsonify(success=False, message="数据库连接失败"), 500
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cursor:
            cursor.execute(f"SELECT COUNT(*) as total {query}", tuple(params))
            total_records = cursor.fetchone()['total']

            data_query = f"SELECT * {query} ORDER BY `{sort_by}` {sort_order} LIMIT %s OFFSET %s"
            cursor.execute(data_query, tuple(params + [limit, offset]))
            articles = cursor.fetchall()

            return jsonify({'success': True, 'articles': articles, 'pagination': {'total_records': total_records}})
    except Exception as e:
        return jsonify(success=False, message=str(e)), 500
    finally:
        if conn:
            conn.close()


@db.route('/api/comments', methods=['GET'])
@login_required
def get_comments():
    args = request.args
    page, limit = int(args.get('page', 1)), int(args.get('limit', 10))
    offset = (page - 1) * limit
    sort_by, sort_order = args.get('sortBy', 'created_at'), args.get('sortOrder', 'desc')

    allowed_sort_fields = ['commentId', 'created_at', 'like_counts', 'sentiment_label']
    if sort_by not in allowed_sort_fields: sort_by = 'created_at'

    base_query = "FROM comments"
    searchable_fields = ['content', 'authorName', 'region', 'authorAddress']
    query, params = build_dynamic_query(base_query, args, searchable_fields, 'created_at')

    conn = get_db_connection()
    if not conn: return jsonify(success=False, message="数据库连接失败"), 500
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cursor:
            cursor.execute(f"SELECT COUNT(*) as total {query}", tuple(params))
            total_records = cursor.fetchone()['total']

            data_query = f"SELECT * {query} ORDER BY `{sort_by}` {sort_order} LIMIT %s OFFSET %s"
            cursor.execute(data_query, tuple(params + [limit, offset]))
            comments = cursor.fetchall()

            return jsonify({'success': True, 'comments': comments, 'pagination': {'total_records': total_records}})
    except Exception as e:
        return jsonify(success=False, message=str(e)), 500
    finally:
        if conn:
            conn.close()


@db.route('/api/articles/export', methods=['GET'])
@login_required
def export_articles():
    args = request.args
    sort_by, sort_order = args.get('sortBy', 'created_at'), args.get('sortOrder', 'desc')
    allowed_sort_fields = ['id', 'created_at', 'likeNum', 'commentsLen', 'reposts_count', 'contentLen']
    if sort_by not in allowed_sort_fields:
        sort_by = 'created_at'

    base_query = "FROM articles"
    searchable_fields = ['id', 'content', 'authorName', 'region']
    query_sql, params = build_dynamic_query(base_query, args, searchable_fields, 'created_at')

    # Build select statement
    select_sql = (
        "SELECT id, typename, authorName, region, DATE_FORMAT(created_at, '%%Y-%%m-%%d %%H:%%i:%%s') as created_at, "
        "likeNum, commentsLen, reposts_count, contentLen, isVip, content "
        f"{query_sql} ORDER BY `{sort_by}` {sort_order}"
    )

    conn = get_db_connection()
    if not conn:
        return jsonify(success=False, message="数据库连接失败"), 500
    try:
        cursor = conn.cursor(pymysql.cursors.SSCursor)
        cursor.execute(select_sql, tuple(params))

        def row_chunks(cur, chunk_size=1000):
            while True:
                rows = cur.fetchmany(chunk_size)
                if not rows:
                    break
                yield rows

        header = ['文章ID', '类型', '作者', '地区', '发布时间', '点赞', '评论', '转发', '内容长度', 'VIP', '内容']

        def generate():
            try:
                yield from _stream_csv(row_chunks(cursor), header)
            finally:
                try:
                    cursor.close()
                except Exception:
                    pass
                try:
                    conn.close()
                except Exception:
                    pass

        return Response(generate(), mimetype='text/csv', headers={'Content-Disposition': 'attachment; filename=articles_export.csv'})
    except Exception as e:
        try:
            conn.close()
        except Exception:
            pass
        return jsonify(success=False, message=str(e)), 500


@db.route('/api/comments/export', methods=['GET'])
@login_required
def export_comments():
    args = request.args
    sort_by, sort_order = args.get('sortBy', 'created_at'), args.get('sortOrder', 'desc')
    allowed_sort_fields = ['commentId', 'created_at', 'like_counts', 'sentiment_label']
    if sort_by not in allowed_sort_fields:
        sort_by = 'created_at'

    base_query = "FROM comments"
    searchable_fields = ['content', 'authorName', 'region', 'authorAddress']
    query_sql, params = build_dynamic_query(base_query, args, searchable_fields, 'created_at')

    select_sql = (
        "SELECT commentId, articleId, authorName, authorGender, authorAddress, region, "
        "DATE_FORMAT(created_at, '%%Y-%%m-%%d %%H:%%i:%%s') as created_at, like_counts, sentiment_label, content "
        f"{query_sql} ORDER BY `{sort_by}` {sort_order}"
    )

    conn = get_db_connection()
    if not conn:
        return jsonify(success=False, message="数据库连接失败"), 500
    try:
        cursor = conn.cursor(pymysql.cursors.SSCursor)
        cursor.execute(select_sql, tuple(params))

        def row_chunks(cur, chunk_size=1000):
            while True:
                rows = cur.fetchmany(chunk_size)
                if not rows:
                    break
                yield rows

        header = ['评论ID', '文章ID', '作者', '性别', '地址', '地区', '发布时间', '点赞', '情感', '内容']

        def generate():
            try:
                yield from _stream_csv(row_chunks(cursor), header)
            finally:
                try:
                    cursor.close()
                except Exception:
                    pass
                try:
                    conn.close()
                except Exception:
                    pass

        return Response(generate(), mimetype='text/csv', headers={'Content-Disposition': 'attachment; filename=comments_export.csv'})
    except Exception as e:
        try:
            conn.close()
        except Exception:
            pass
        return jsonify(success=False, message=str(e)), 500


@db.route('/api/article/update', methods=['POST'])
@login_required
def update_article():
    data = request.json
    conn = get_db_connection()
    if not conn: return jsonify(success=False, message="数据库连接失败"), 500
    try:
        with conn.cursor() as cursor:
            sql = "UPDATE articles SET content=%s, region=%s, authorName=%s, isVip=%s WHERE id=%s"
            cursor.execute(sql, (data['content'], data['region'], data['authorName'], data['isVip'], data['id']))
        conn.commit()
        return jsonify(success=True, message="文章更新成功")
    except Exception as e:
        conn.rollback()
        return jsonify(success=False, message=str(e)), 500
    finally:
        if conn:
            conn.close()


@db.route('/api/article/delete', methods=['POST'])
@login_required
def delete_article():
    data = request.json
    conn = get_db_connection()
    if not conn: return jsonify(success=False, message="数据库连接失败"), 500
    try:
        with conn.cursor() as cursor:
            cursor.execute("DELETE FROM articles WHERE id = %s", (data['id'],))
        conn.commit()
        return jsonify(success=True, message="文章删除成功")
    except Exception as e:
        conn.rollback()
        return jsonify(success=False, message=str(e)), 500
    finally:
        if conn:
            conn.close()


@db.route('/api/comment/update', methods=['POST'])
@login_required
def update_comment():
    data = request.json
    conn = get_db_connection()
    if not conn: return jsonify(success=False, message="数据库连接失败"), 500
    try:
        with conn.cursor() as cursor:
            sql = "UPDATE comments SET content=%s, region=%s, authorName=%s, authorGender=%s, authorAddress=%s, sentiment_label=%s WHERE commentId=%s"
            cursor.execute(sql, (
            data.get('content'), data.get('region'), data.get('authorName'), data.get('authorGender'),
            data.get('authorAddress'), data.get('sentiment_label'), data.get('commentId')))
        conn.commit()
        return jsonify(success=True, message="评论更新成功")
    except Exception as e:
        conn.rollback()
        return jsonify(success=False, message=str(e)), 500
    finally:
        if conn:
            conn.close()


@db.route('/api/missing-comments/batch-delete', methods=['POST'])
@login_required
def delete_missing_articles_batch():
    """批量删除指定的文章记录 (用于清理缺失评论列表)"""
    data = request.get_json(silent=True) or {}
    ids = data.get('ids')
    if not ids or not isinstance(ids, list):
        return jsonify(success=False, message="无效的ID列表"), 400

    conn = get_db_connection()
    if not conn:
        return jsonify(success=False, message="数据库连接失败"), 500

    try:
        with conn.cursor() as cursor:
            placeholders = ', '.join(['%s'] * len(ids))
            sql_delete_comments = f"DELETE FROM comments WHERE articleId IN ({placeholders})"
            cursor.execute(sql_delete_comments, tuple(ids))

            sql_delete_articles = f"DELETE FROM articles WHERE id IN ({placeholders})"
            deleted_count = cursor.execute(sql_delete_articles, tuple(ids))

        conn.commit()

        if deleted_count > 0:
            return jsonify(success=True, message=f"成功删除 {deleted_count} 篇文章及其关联评论")
        else:
            return jsonify(success=False, message="没有找到匹配的记录或删除失败")

    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        return jsonify(success=False, message=str(e)), 500
    finally:
        if conn:
            conn.close()


@db.route('/api/comment/delete', methods=['POST'])
@login_required
def delete_comment():
    data = request.json
    conn = get_db_connection()
    if not conn: return jsonify(success=False, message="数据库连接失败"), 500
    try:
        with conn.cursor() as cursor:
            cursor.execute("DELETE FROM comments WHERE commentId = %s", (data['id'],))
        conn.commit()
        return jsonify(success=True, message="评论删除成功")
    except Exception as e:
        conn.rollback()
        return jsonify(success=False, message=str(e)), 500
    finally:
        if conn:
            conn.close()
