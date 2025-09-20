from flask import Blueprint, render_template, request, jsonify, session
from functools import wraps
from datetime import datetime
import json
import threading
import time
import math
import os
import sys
from queue import Queue, Empty

# --- Imports for spider modules ---
# Prefer importing from the 'spiders' package; fall back to top-level main.py if present.
try:
    try:
        from spiders.main import WeiboDataManager
    except ImportError:
        from main import WeiboDataManager  # fallback if main.py is at project root

    from spiders import spiderContent as sc
    from spiders import spiderComments as scom

    SPIDER_MODULES_IMPORTED = True
except Exception as e:
    print(f"CRITICAL ERROR: Could not import spider modules or DB manager: {e}")
    print("Please ensure spiders/main.py, spiders/spiderContent.py, and spiders/spiderComments.py exist and are importable.")
    WeiboDataManager, sc, scom = None, None, None
    SPIDER_MODULES_IMPORTED = False

from utils.query import get_connection
from views.user.utils import get_current_user_info

sb = Blueprint('spider', __name__, url_prefix='/spider', template_folder='templates')
RUNNING_TASKS = {}
EVENT_SUBSCRIBERS = {}
RUNNING_LOCK = threading.RLock()
SUBSCRIBERS_LOCK = threading.RLock()

REQUIRED_HEADER_KEYS = ['Cookie', 'Referer', 'User-Agent', 'X-Requested-With', 'X-XSRF-TOKEN']


def _current_user():
    """Return (username, role) for the current session."""
    username = session.get('username')
    if not username:
        return None, 'user'
    info = get_current_user_info(username)
    role = (info or {}).get('role') or 'user'
    return username, role


def _is_super_admin(role: str) -> bool:
    return role == 'super_admin'


def _headers_complete(headers: dict) -> bool:
    if not isinstance(headers, dict):
        return False
    for key in REQUIRED_HEADER_KEYS:
        value = (headers.get(key) or '').strip()
        if not value:
            return False
    return True


def _normalize_global_config(cfg: dict) -> dict:
    """Apply defaults and bounds to task global config."""
    cfg = dict(cfg or {})
    cfg.setdefault('per_category_pages', 5)
    cfg.setdefault('per_article_comments', 100)
    cfg.setdefault('comments_max_workers', 8)
    cfg.setdefault('comments_rpm', 120)
    cfg.setdefault('comments_delay_min', 3)
    cfg.setdefault('comments_delay_max', 6)

    try:
        cfg['comments_max_workers'] = max(1, min(20, int(cfg.get('comments_max_workers') or 8)))
    except Exception:
        cfg['comments_max_workers'] = 8
    try:
        cfg['comments_rpm'] = max(1, min(360, int(cfg.get('comments_rpm') or 120)))
    except Exception:
        cfg['comments_rpm'] = 120
    try:
        cfg['per_article_comments'] = max(1, int(cfg.get('per_article_comments') or 100))
    except Exception:
        cfg['per_article_comments'] = 100
    try:
        cfg['per_category_pages'] = max(1, int(cfg.get('per_category_pages') or 5))
    except Exception:
        cfg['per_category_pages'] = 5
    try:
        # Ensure delays are non-negative and coherent
        min_delay = float(cfg.get('comments_delay_min') or 3)
        max_delay = float(cfg.get('comments_delay_max') or 6)
        min_delay = max(0.0, min_delay)
        max_delay = max(min_delay, max_delay)
        cfg['comments_delay_min'] = min_delay
        cfg['comments_delay_max'] = max_delay
    except Exception:
        cfg['comments_delay_min'] = 3
        cfg['comments_delay_max'] = 6
    return cfg

def _cleanup_task_csv(task_id: int):
    """Delete temporary CSV files generated for a task, if present."""
    files = [f'./articleData_{task_id}.csv', f'./commentsData_{task_id}.csv']
    for fp in files:
        try:
            if os.path.exists(fp):
                os.remove(fp)
                try:
                    _log(task_id, 'INFO', f'已删除临时文件: {fp}')
                except Exception:
                    pass
        except Exception:
            # best-effort cleanup
            pass

def _get_tracker(task_id: int):
    with RUNNING_LOCK:
        return RUNNING_TASKS.get(task_id)

def _set_tracker(task_id: int, tracker: dict):
    with RUNNING_LOCK:
        RUNNING_TASKS[task_id] = tracker

def _del_tracker(task_id: int):
    with RUNNING_LOCK:
        RUNNING_TASKS.pop(task_id, None)


def login_required(f):
    @wraps(f)
    def wrap(*args, **kwargs):
        if not session.get('username'):
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'message': '会话已过期，请重新登录。'}), 401
            return render_template('404.html'), 404
        return f(*args, **kwargs)

    return wrap


def _ensure_tables():
    # This function is unchanged.
    conn = get_connection();
    try:
        with conn.cursor() as cur:
            cur.execute(
                """CREATE TABLE IF NOT EXISTS spider_tasks (id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY, title VARCHAR(200) NOT NULL, initiator VARCHAR(100) NOT NULL, status ENUM('pending','running','completed','failed','cancelled') NOT NULL DEFAULT 'pending', config_headers JSON NULL, config_global JSON NULL, target_articles INT UNSIGNED NOT NULL DEFAULT 0, target_comments INT UNSIGNED NOT NULL DEFAULT 0, done_articles INT UNSIGNED NOT NULL DEFAULT 0, done_comments INT UNSIGNED NOT NULL DEFAULT 0, started_at DATETIME(3) NULL, finished_at DATETIME(3) NULL, created_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
            cur.execute(
                """CREATE TABLE IF NOT EXISTS spider_task_items (id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY, task_id BIGINT UNSIGNED NOT NULL, category VARCHAR(100) NOT NULL, target_articles INT UNSIGNED NOT NULL DEFAULT 0, per_article_comments INT UNSIGNED NOT NULL DEFAULT 0, done_articles INT UNSIGNED NOT NULL DEFAULT 0, done_comments INT UNSIGNED NOT NULL DEFAULT 0, status ENUM('pending','running','completed','failed','cancelled') NOT NULL DEFAULT 'pending', last_error TEXT NULL, created_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3), FOREIGN KEY (task_id) REFERENCES spider_tasks(id) ON DELETE CASCADE) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
            cur.execute(
                """CREATE TABLE IF NOT EXISTS spider_task_logs (id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY, task_id BIGINT UNSIGNED NOT NULL, item_id BIGINT UNSIGNED NULL, level ENUM('INFO','WARN','ERROR') NOT NULL DEFAULT 'INFO', message VARCHAR(1000) NOT NULL, ts TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3), FOREIGN KEY (task_id) REFERENCES spider_tasks(id) ON DELETE CASCADE, FOREIGN KEY (item_id) REFERENCES spider_task_items(id) ON DELETE SET NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        conn.commit()
        # create useful indexes (ignore if already exist)
        try:
            with conn.cursor() as cur:
                try:
                    cur.execute("CREATE INDEX idx_spider_tasks_status_created ON spider_tasks (status, created_at)")
                except Exception:
                    pass
                try:
                    cur.execute("CREATE INDEX idx_spider_tasks_initiator_created ON spider_tasks (initiator, created_at)")
                except Exception:
                    pass
                try:
                    cur.execute("CREATE INDEX idx_spider_task_logs_taskid_id ON spider_task_logs (task_id, id)")
                except Exception:
                    pass
                try:
                    cur.execute("CREATE INDEX idx_spider_task_logs_taskid_level_id ON spider_task_logs (task_id, level, id)")
                except Exception:
                    pass
            conn.commit()
        except Exception:
            pass
    finally:
        conn.close()


def _log(task_id, level, message):
    # robust logger with small retries to avoid transient lock waits
    last_err = None
    for attempt in range(3):
        conn = get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO spider_task_logs (task_id, level, message) VALUES (%s, %s, %s)",
                    (task_id, level.upper(), message)
                )
            conn.commit()
            # push to SSE subscribers (best-effort)
            _notify(task_id, {
                'type': 'log', 'level': level.upper(), 'message': message,
                'ts': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            })
            return
        except Exception as e:
            last_err = e
            # MySQL lock wait timeout 1205 / deadlock 1213 -> small backoff then retry
            try:
                code = e.args[0] if isinstance(e.args, (list, tuple)) and e.args else None
            except Exception:
                code = None
            if code in (1205, 1213) or 'Lock wait timeout' in str(e) or 'deadlock' in str(e).lower():
                time.sleep(0.2 * (attempt + 1))
                continue
            else:
                break
        finally:
            try:
                conn.close()
            except Exception:
                pass
    print(f"DB Log failed for task {task_id}: {last_err}")


def _update_task_status(task_id, status, finished=False):
    # This function is unchanged.
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            sql, params = "UPDATE spider_tasks SET status=%s", [status]
            if finished: sql += ", finished_at=NOW(3)"
            sql += " WHERE id=%s";
            params.append(task_id)
            cur.execute(sql, params)
        conn.commit()
    except Exception as e:
        print(f"DB status update failed for task {task_id}: {e}")
    finally:
        conn.close()
    # notify status change (best-effort)
    try:
        _notify(task_id, {'type': 'status', 'status': status})
    except Exception:
        pass


def _count_csv_rows(path: str) -> int:
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return max(0, sum(1 for line in f if line.strip()) - 1)
    except Exception:
        return 0


def _progress_monitor(task_id: int, articles_csv: str, comments_csv: str, per_art_comments: int, interval_sec: int = 2):
    """Periodically update progress by counting CSV rows. Stops when task ends or is cancelled."""
    last_art, last_com = -1, -1
    while True:
        try:
            # stop if task removed or cancelled
            tracker = _get_tracker(task_id)
            cancel_ev = tracker and tracker.get('cancel')
            if cancel_ev is None or cancel_ev.is_set():
                break

            # stop if task no longer running
            conn = get_connection()
            status = None
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT status FROM spider_tasks WHERE id=%s", (task_id,))
                    row = cur.fetchone(); status = row and row[0]
            finally:
                conn.close()
            if status != 'running':
                break

            # compute counts
            art = _count_csv_rows(articles_csv)
            com = _count_csv_rows(comments_csv)

            # update DB when changed
            if art != last_art or com != last_com:
                conn = get_connection()
                try:
                    messages = []
                    with conn.cursor() as cur:
                        if art != last_art:
                            cur.execute("UPDATE spider_tasks SET done_articles=%s, target_articles=%s WHERE id=%s",
                                        (art, art, task_id))
                            # also update target comments upper bound based on discovered articles
                            cur.execute("UPDATE spider_tasks SET target_comments=%s WHERE id=%s",
                                        (art * per_art_comments, task_id))
                            messages.append(f'文章进度已更新: {art}')
                        if com != last_com:
                            cur.execute("UPDATE spider_tasks SET done_comments=%s WHERE id=%s", (com, task_id))
                            messages.append(f'评论进度已更新: {com}')
                    conn.commit()
                    # emit logs after commit to avoid FK lock contention
                    for msg in messages:
                        _log(task_id, 'INFO', msg)
                    # notify progress change (best-effort)
                    _notify(task_id, {
                        'type': 'progress',
                        'done_articles': art, 'done_comments': com,
                        'target_articles': art, 'target_comments': art * per_art_comments
                    })
                except Exception:
                    # swallow intermittent DB errors to keep monitor lightweight
                    pass
                finally:
                    conn.close()
                last_art, last_com = art, com

            time.sleep(max(1, int(interval_sec)))
        except Exception:
            # Never let monitor crash the task
            time.sleep(max(1, int(interval_sec)))


def _run_task_real(task_id: int):
    tracker = _get_tracker(task_id)
    cancel_event = tracker and tracker.get('cancel')
    pause_event = tracker and tracker.get('pause')
    articles_csv, comments_csv = f'./articleData_{task_id}.csv', f'./commentsData_{task_id}.csv'
    try:
        conn = get_connection()
        with conn.cursor() as cur:
            cur.execute("SELECT config_headers, config_global FROM spider_tasks WHERE id=%s", (task_id,));
            row = cur.fetchone()
            if not row: raise Exception("Task not found")
            cfg_headers, cfg_global = json.loads(row[0] or '{}'), json.loads(row[1] or '{}')

        if tracker is not None:
            tracker['cfg_headers'] = cfg_headers
            tracker['cfg_global'] = cfg_global

        # capture prints from spider modules into task logs (SSE + throttled DB)
        class _TaskLogStream:
            def __init__(self, task_id, orig):
                self.task_id = task_id
                self.orig = orig
                self.buf = ''
                self._last_db = 0.0
            def write(self, s):
                try:
                    self.orig.write(s)
                except Exception:
                    pass
                self.buf += s
                while '\n' in self.buf:
                    line, self.buf = self.buf.split('\n', 1)
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        _notify(self.task_id, {'type': 'log', 'level': 'INFO', 'message': line, 'ts': datetime.now().strftime('%Y-%m-%d %H:%M:%S')})
                    except Exception:
                        pass
                    try:
                        now = time.monotonic()
                        if now - self._last_db >= 0.5:
                            _log(self.task_id, 'INFO', line)
                            self._last_db = now
                    except Exception:
                        pass
            def flush(self):
                try:
                    self.orig.flush()
                except Exception:
                    pass

        # --- Target Calculation & Mode Selection ---
        per_art_comments = int(cfg_global.get('per_article_comments', 100))
        sel_ids = []
        try:
            if isinstance(cfg_global.get('article_ids'), list):
                sel_ids = [str(x).strip() for x in cfg_global.get('article_ids') if str(x).strip()]
        except Exception:
            sel_ids = []

        if sel_ids:
            # Recrawl-only mode: skip article discovery, use provided IDs
            _log(task_id, 'INFO', f'检测到补爬模式：将针对 {len(sel_ids)} 篇文章抓取评论。')
            # prepare article CSV
            try:
                with open(articles_csv, 'w', encoding='utf-8', newline='') as f:
                    import csv as _csv
                    w = _csv.writer(f)
                    w.writerow(['articleId'])
                    for aid in sel_ids:
                        w.writerow([aid])
            except Exception as e:
                raise Exception(f'生成文章列表CSV失败: {e}')

            with conn.cursor() as cur:
                cur.execute("UPDATE spider_tasks SET target_articles=%s, target_comments=%s WHERE id=%s",
                            (len(sel_ids), len(sel_ids) * per_art_comments, task_id))
            conn.commit(); conn.close()

            # start monitor
            threading.Thread(target=_progress_monitor, args=(task_id, articles_csv, comments_csv, per_art_comments, 2), daemon=True).start()

            def _patched_headers():
                return cfg_headers
            sc.get_weibo_headers, scom.get_weibo_headers = _patched_headers, _patched_headers

            # Directly go to comment scraping phase
            _log(task_id, 'INFO', f'开始抓取评论 (每文上限 {per_art_comments})...')
            scom.ARTICLES_CSV_INPUT, scom.COMMENTS_CSV_OUTPUT = articles_csv, comments_csv
            _orig_stdout = sys.stdout
            sys.stdout = _TaskLogStream(task_id, _orig_stdout)
            try:
                try:
                    scom.SHOULD_STOP = (lambda: bool(cancel_event and cancel_event.is_set()))
                    scom.SHOULD_PAUSE = (lambda: bool(pause_event and pause_event.is_set()))
                    # 配置速率限制与并发
                    comments_workers = int(cfg_global.get('comments_max_workers', 2) or 2)
                    comments_rpm = int(cfg_global.get('comments_rpm', 12) or 12)
                    delay_min = float(cfg_global.get('comments_delay_min', 3) or 3)
                    delay_max = float(cfg_global.get('comments_delay_max', 6) or 6)
                    try:
                        scom.configure_rate_limit(rpm=comments_rpm, min_delay=delay_min, max_delay=delay_max)
                    except Exception:
                        pass
                except Exception:
                    pass
                scom.start_scraping_with_threads(max_workers=comments_workers, max_comments_per_article=per_art_comments)
            finally:
                sys.stdout = _orig_stdout

            comment_count = _count_csv_rows(comments_csv)
            _log(task_id, 'INFO', f'评论抓取完成，共 {comment_count} 条')

            if cancel_event and cancel_event.is_set():
                raise InterruptedError("Task cancelled")

            _log(task_id, 'INFO', '抓取流程已完成。数据已保存在 CSV 中，可在操作中点击“写入数据库”执行导入。')

            conn2 = get_connection()
            try:
                with conn2.cursor() as cur:
                    cur.execute("UPDATE spider_tasks SET done_articles=%s, done_comments=%s WHERE id=%s",
                                (len(sel_ids), comment_count, task_id))
                conn2.commit()
            finally:
                conn2.close()

            _update_task_status(task_id, 'completed', finished=True)
            _log(task_id, 'INFO', '任务已完成！')
            return
        else:
            # Default full crawl mode
            _log(task_id, 'INFO', '正在计算目标数量...')
            categories_count = len(sc.get_all_type_list() or [])
            # 兼容：优先按页数，其次按文章数换算
            per_cat_pages = int(cfg_global.get('per_category_pages', 0) or 0)
            per_cat_articles = int(cfg_global.get('per_category_articles', 0) or 0)
            if per_cat_pages <= 0 and per_cat_articles > 0:
                per_cat_pages = max(1, math.ceil(per_cat_articles / 10))
            if per_cat_pages <= 0:
                per_cat_pages = 5
            # 目标按每页约10篇估算
            target_articles = categories_count * per_cat_pages * 10
            target_comments = target_articles * per_art_comments
            with conn.cursor() as cur:
                cur.execute("UPDATE spider_tasks SET target_articles=%s, target_comments=%s WHERE id=%s",
                            (target_articles, target_comments, task_id))
            conn.commit()
            _log(task_id, 'INFO', f'计算完成: 目标 {target_articles} 篇文章, {target_comments} 条评论。')
            conn.close()

        def _patched_headers():
            return cfg_headers

        sc.get_weibo_headers, scom.get_weibo_headers = _patched_headers, _patched_headers
        pages = max(1, int(per_cat_pages))

        _log(task_id, 'INFO', f'开始抓取文章 (每类 {pages} 页, 每文评论上限 {per_art_comments})...');
        # start lightweight monitor for realtime progress
        threading.Thread(target=_progress_monitor, args=(task_id, articles_csv, comments_csv, per_art_comments, 2), daemon=True).start()

        # capture prints from spider modules into task logs (SSE + throttled DB)
        class _TaskLogStream:
            def __init__(self, task_id, orig):
                self.task_id = task_id
                self.orig = orig
                self.buf = ''
                self._last_db = 0.0
            def write(self, s):
                try:
                    self.orig.write(s)
                except Exception:
                    pass
                self.buf += s
                while '\n' in self.buf:
                    line, self.buf = self.buf.split('\n', 1)
                    line = line.strip()
                    if not line:
                        continue
                    # always push to SSE subscribers for realtime UX
                    try:
                        _notify(self.task_id, {'type': 'log', 'level': 'INFO', 'message': line, 'ts': datetime.now().strftime('%Y-%m-%d %H:%M:%S')})
                    except Exception:
                        pass
                    # throttle DB logging to at most ~2 msgs/sec to avoid DB pressure
                    try:
                        now = time.monotonic()
                        if now - self._last_db >= 0.5:
                            _log(self.task_id, 'INFO', line)
                            self._last_db = now
                    except Exception:
                        pass
            def flush(self):
                try:
                    self.orig.flush()
                except Exception:
                    pass

        _orig_stdout = sys.stdout
        sys.stdout = _TaskLogStream(task_id, _orig_stdout)
        try:
            sc.CSV_FILENAME = articles_csv
            # 注入停止检查函数
            try:
                sc.SHOULD_STOP = (lambda: bool(cancel_event and cancel_event.is_set()))
                sc.SHOULD_PAUSE = (lambda: bool(pause_event and pause_event.is_set()))
            except Exception:
                pass
            sc.start(pageNum_per_type=pages)
        finally:
            sys.stdout = _orig_stdout

        conn = get_connection()
        try:
            article_count = _count_csv_rows(articles_csv)
            with conn.cursor() as cur:
                # set targets to actual discovered amounts for clearer progress denominators
                cur.execute("UPDATE spider_tasks SET done_articles=%s, target_articles=%s, target_comments=%s WHERE id=%s",
                            (article_count, article_count, article_count * per_art_comments, task_id))
            conn.commit();
            _log(task_id, 'INFO', f'文章抓取阶段完成，发现 {article_count} 篇文章。')
        except Exception as e:
            _log(task_id, 'WARN', f'更新文章进度失败: {e}')
        finally:
            conn.close()

        if cancel_event and cancel_event.is_set(): raise InterruptedError("Task cancelled")

        _log(task_id, 'INFO', f'开始抓取评论 (每文上限 {per_art_comments})...');
        scom.ARTICLES_CSV_INPUT, scom.COMMENTS_CSV_OUTPUT = articles_csv, comments_csv
        _orig_stdout = sys.stdout
        sys.stdout = _TaskLogStream(task_id, _orig_stdout)
        try:
            try:
                scom.SHOULD_STOP = (lambda: bool(cancel_event and cancel_event.is_set()))
                scom.SHOULD_PAUSE = (lambda: bool(pause_event and pause_event.is_set()))
                # 配置速率限制与并发
                comments_workers = int(cfg_global.get('comments_max_workers', 2) or 2)
                comments_rpm = int(cfg_global.get('comments_rpm', 12) or 12)
                delay_min = float(cfg_global.get('comments_delay_min', 3) or 3)
                delay_max = float(cfg_global.get('comments_delay_max', 6) or 6)
                try:
                    scom.configure_rate_limit(rpm=comments_rpm, min_delay=delay_min, max_delay=delay_max)
                except Exception:
                    pass
            except Exception:
                pass
            scom.start_scraping_with_threads(max_workers=comments_workers, max_comments_per_article=per_art_comments)
        finally:
            sys.stdout = _orig_stdout
        comment_count = _count_csv_rows(comments_csv)
        _log(task_id, 'INFO', f'评论抓取完成，共 {comment_count} 条')

        if cancel_event and cancel_event.is_set(): raise InterruptedError("Task cancelled")

        _log(task_id, 'INFO', '抓取流程已完成。数据已保存在 CSV 中，可在操作中点击“写入数据库”执行导入。')

        conn = get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE spider_tasks SET done_comments=%s WHERE id=%s", (comment_count, task_id))
            conn.commit()
        finally:
            conn.close()

        _update_task_status(task_id, 'completed', finished=True);
        _log(task_id, 'INFO', '任务已完成！')
    except InterruptedError:
        _log(task_id, 'WARN', '任务被手动终止');
        _update_task_status(task_id, 'cancelled', finished=True)
        try:
            _cleanup_task_csv(task_id)
        except Exception:
            pass
    except Exception as e:
        _log(task_id, 'ERROR', f"任务执行失败: {e}"); _update_task_status(task_id, 'failed', finished=True)
    finally:
        _del_tracker(task_id)


def _subscribe(task_id: int) -> Queue:
    q = Queue(maxsize=200)
    with SUBSCRIBERS_LOCK:
        EVENT_SUBSCRIBERS.setdefault(task_id, set()).add(q)
    return q


def _unsubscribe(task_id: int, q: Queue):
    try:
        with SUBSCRIBERS_LOCK:
            EVENT_SUBSCRIBERS.get(task_id, set()).discard(q)
    except Exception:
        pass


def _notify(task_id: int, payload: dict):
    with SUBSCRIBERS_LOCK:
        subs = EVENT_SUBSCRIBERS.get(task_id)
        if not subs:
            return
        targets = list(subs)
    dead = []
    for q in targets:
        try:
            q.put_nowait(payload)
        except Exception:
            dead.append(q)
    if dead:
        with SUBSCRIBERS_LOCK:
            for q in dead:
                EVENT_SUBSCRIBERS.get(task_id, set()).discard(q)


@sb.route('/manage')
@login_required
def manage_page(): _ensure_tables(); return render_template('manage_spider_tasks.html')


@sb.route('/api/defaults', methods=['GET'])
@login_required
def get_defaults():
    # --- FIX: Return empty string for Cookie ---
    headers = {
        'Cookie': '',
        'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36',
        'Referer': 'https://weibo.com/',
        'X-Requested-With': 'XMLHttpRequest',
        'X-XSRF-TOKEN': '',
    }
    return jsonify({'success': True,
                    'headers': headers,
                    'global': {
                        'per_category_pages': 5,
                        'per_article_comments': 100,
                        'comments_max_workers': 8,
                        'comments_rpm': 120,
                        'comments_delay_min': 3,
                        'comments_delay_max': 6,
                    }})


@sb.route('/api/tasks', methods=['GET'])
@login_required
def list_tasks():
    username, role = _current_user()
    args = request.args
    page = max(int(args.get('page', 1)), 1)
    limit = max(int(args.get('limit', 10)), 1)
    filters = {
        'status': args.get('status'),
        'initiator': args.get('initiator'),
        'title': args.get('title'),
        'created_at_start': args.get('created_at_start'),
        'created_at_end': args.get('created_at_end'),
    }
    if not _is_super_admin(role):
        filters['initiator'] = username
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            where, params = [], []
            for key, val in filters.items():
                if not val: continue
                if key == 'title':
                    where.append(f"title LIKE %s"); params.append(f"%{val}%")
                elif key == 'created_at_start':
                    where.append("created_at >= %s"); params.append(val)
                elif key == 'created_at_end':
                    where.append("created_at <= %s"); params.append(val)
                else:
                    where.append(f"{key} = %s"); params.append(val)
            where_sql = (" WHERE " + " AND ".join(where)) if where else ""
            cur.execute(f"SELECT COUNT(*) FROM spider_tasks{where_sql}", params)
            total = cur.fetchone()[0]
            cur.execute(
                f"""SELECT id, title, initiator, status, target_articles, target_comments, done_articles, done_comments, DATE_FORMAT(created_at, '%%Y-%%m-%%d %%H:%%i:%%s'), DATE_FORMAT(started_at, '%%Y-%%m-%%d %%H:%%i:%%s'), DATE_FORMAT(finished_at, '%%Y-%%m-%%d %%H:%%i:%%s') FROM spider_tasks {where_sql} ORDER BY id DESC LIMIT %s OFFSET %s""",
                params + [limit, (page - 1) * limit])
            rows = cur.fetchall()
            items = []
            for r in rows:
                item = {
                    'id': r[0], 'title': r[1], 'initiator': r[2], 'status': r[3],
                    'target_articles': r[4], 'target_comments': r[5],
                    'done_articles': r[6], 'done_comments': r[7],
                    'created_at': r[8], 'started_at': r[9], 'finished_at': r[10]
                }
                # 活跃态标记: 仅当状态为 running 且在内存字典中
                tracker = _get_tracker(item['id'])
                item['active'] = (item['status'] == 'running' and tracker is not None)
                item['paused'] = bool(tracker and tracker.get('pause') and tracker['pause'].is_set())
                items.append(item)
        return jsonify({'success': True, 'items': items, 'pagination': {'total': total, 'page': page, 'limit': limit}})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500
    finally:
        conn.close()


@sb.route('/api/tasks', methods=['POST'])
@login_required
def create_task():
    # --- FIX: Removed slow calculation from this function ---
    data = request.get_json(silent=True) or {}
    initiator = session.get('username') or 'unknown'
    title = (data.get('title') or '').strip() or f"{initiator}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    headers = dict(data.get('headers') or {})
    for key in REQUIRED_HEADER_KEYS:
        headers[key] = (headers.get(key) or '').strip()
    global_cfg = _normalize_global_config(data.get('global', {}))
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            # Targets are now set to 0 initially and calculated when the task starts.
            cur.execute(
                "INSERT INTO spider_tasks (title, initiator, config_headers, config_global, target_articles, target_comments) VALUES (%s, %s, %s, %s, 0, 0)",
                (title, initiator, json.dumps(headers, ensure_ascii=False),
                 json.dumps(global_cfg, ensure_ascii=False)))
            task_id = cur.lastrowid
        conn.commit();
        _log(task_id, 'INFO', f"任务已创建: {title}")
        return jsonify({'success': True, 'task_id': task_id})
    except Exception as e:
        conn.rollback(); return jsonify({'success': False, 'message': str(e)}), 500
    finally:
        conn.close()


@sb.route('/api/tasks/<int:task_id>/config', methods=['GET'])
@login_required
def get_task_config(task_id: int):
    """Return stored headers and global config for a task."""
    username, role = _current_user()
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT initiator, status, config_headers, config_global FROM spider_tasks WHERE id=%s", (task_id,))
            row = cur.fetchone()
            if not row:
                return jsonify({'success': False, 'message': '任务不存在'}), 404
            initiator, status, raw_headers, raw_global = row
            if not _is_super_admin(role) and initiator != username:
                return jsonify({'success': False, 'message': '没有权限查看这个任务'}), 403
            try:
                cfg_headers = json.loads(raw_headers or '{}') if raw_headers is not None else {}
            except Exception:
                cfg_headers = {}
            try:
                cfg_global = json.loads(raw_global or '{}') if raw_global is not None else {}
            except Exception:
                cfg_global = {}
        return jsonify({'success': True, 'headers': cfg_headers, 'global': cfg_global, 'status': status})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500
    finally:
        conn.close()


@sb.route('/api/tasks/<int:task_id>/config', methods=['PUT'])
@login_required
def update_task_config(task_id: int):
    username, role = _current_user()
    payload = request.get_json(silent=True) or {}
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT initiator, status, config_headers, config_global FROM spider_tasks WHERE id=%s", (task_id,))
            row = cur.fetchone()
            if not row:
                return jsonify({'success': False, 'message': '任务不存在'}), 404
            initiator, status, raw_headers, raw_global = row
            if not _is_super_admin(role) and initiator != username:
                return jsonify({'success': False, 'message': '没有权限修改该任务'}), 403

            try:
                headers = json.loads(raw_headers or '{}') if raw_headers is not None else {}
            except Exception:
                headers = {}
            try:
                global_cfg = json.loads(raw_global or '{}') if raw_global is not None else {}
            except Exception:
                global_cfg = {}

            headers_changed = False
            globals_changed = False

            incoming_headers = payload.get('headers') if isinstance(payload, dict) else None
            incoming_global = payload.get('global') if isinstance(payload, dict) else None

            if incoming_headers is not None:
                if status != 'pending':
                    return jsonify({'success': False, 'message': '仅未开始的任务可以修改 Headers'}), 400
                merged_headers = dict(headers)
                for key, value in incoming_headers.items():
                    merged_headers[key] = (value or '').strip()
                for key in REQUIRED_HEADER_KEYS:
                    merged_headers[key] = (merged_headers.get(key) or '').strip()
                if not _headers_complete(merged_headers):
                    return jsonify({'success': False, 'message': 'Headers 配置不完整，请填写所有必需字段'}), 400
                headers = merged_headers
                headers_changed = True

            if incoming_global is not None:
                if status == 'pending':
                    merged_global = dict(global_cfg)
                    merged_global.update(incoming_global)
                    global_cfg = _normalize_global_config(merged_global)
                    globals_changed = True
                elif status == 'running':
                    tracker = _get_tracker(task_id)
                    if not tracker or not tracker.get('pause') or not tracker['pause'].is_set():
                        return jsonify({'success': False, 'message': '请先暂停任务后再调整运行参数'}), 400
                    allowed_keys = {'comments_max_workers', 'comments_rpm', 'comments_delay_min', 'comments_delay_max'}
                    merged_global = dict(global_cfg)
                    for key in allowed_keys:
                        if key in incoming_global:
                            merged_global[key] = incoming_global[key]
                    global_cfg = _normalize_global_config(merged_global)
                    globals_changed = True
                else:
                    return jsonify({'success': False, 'message': '当前任务状态不支持修改全局配置'}), 400

            if not headers_changed and not globals_changed:
                return jsonify({'success': True, 'message': '配置未发生变化'})

            updates = []
            params = []
            if headers_changed:
                updates.append('config_headers=%s')
                params.append(json.dumps(headers, ensure_ascii=False))
            if globals_changed:
                updates.append('config_global=%s')
                params.append(json.dumps(global_cfg, ensure_ascii=False))
            params.append(task_id)
            cur.execute(f"UPDATE spider_tasks SET {', '.join(updates)} WHERE id=%s", params)
        conn.commit()

        if globals_changed and status == 'running':
            tracker = _get_tracker(task_id)
            if tracker is not None:
                tracker.setdefault('cfg_global', {}).update({
                    'comments_max_workers': global_cfg.get('comments_max_workers'),
                    'comments_rpm': global_cfg.get('comments_rpm'),
                    'comments_delay_min': global_cfg.get('comments_delay_min'),
                    'comments_delay_max': global_cfg.get('comments_delay_max'),
                })
                try:
                    scom.configure_rate_limit(
                        rpm=global_cfg.get('comments_rpm'),
                        min_delay=global_cfg.get('comments_delay_min'),
                        max_delay=global_cfg.get('comments_delay_max'),
                    )
                except Exception:
                    pass
        if headers_changed:
            _log(task_id, 'INFO', '任务 Headers 已更新')
        if globals_changed:
            _log(task_id, 'INFO', '任务全局配置已更新')

        return jsonify({'success': True, 'message': '配置已保存'})
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        return jsonify({'success': False, 'message': str(e)}), 500
    finally:
        conn.close()


@sb.route('/api/tasks/<int:task_id>/start', methods=['POST'])
@login_required
def start_task(task_id):
    # --- FIX: Added check for module import success ---
    if not SPIDER_MODULES_IMPORTED:
        msg = "无法启动任务：爬虫模块导入失败，请检查服务器日志。"
        _log(task_id, 'ERROR', msg)
        return jsonify({'success': False, 'message': msg}), 500
    username, role = _current_user()
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT initiator, status, config_headers, config_global FROM spider_tasks WHERE id=%s", (task_id,))
            row = cur.fetchone()
            if not row:
                return jsonify({'success': False, 'message': '任务不存在'}), 404
            initiator, status, raw_headers, raw_global = row
            if not _is_super_admin(role) and initiator != username:
                return jsonify({'success': False, 'message': '没有权限启动该任务'}), 403
            try:
                cfg_headers = json.loads(raw_headers or '{}') if raw_headers is not None else {}
            except Exception:
                cfg_headers = {}
            try:
                cfg_global = json.loads(raw_global or '{}') if raw_global is not None else {}
            except Exception:
                cfg_global = {}
            if not _headers_complete(cfg_headers):
                return jsonify({'success': False, 'message': 'Headers 配置不完整，请先在“配置”中补充完整'}), 400
            normalized_global = _normalize_global_config(cfg_global)
            normalized_global_json = json.dumps(normalized_global, ensure_ascii=False)
            raw_global_json = raw_global if isinstance(raw_global, str) else (raw_global.decode() if isinstance(raw_global, (bytes, bytearray)) else None)
            if raw_global_json != normalized_global_json:
                cur.execute("UPDATE spider_tasks SET config_global=%s WHERE id=%s", (normalized_global_json, task_id))
            cfg_global = normalized_global

            # 检查数据库中 running 任务，并对离线任务做清理
            cur.execute("SELECT id FROM spider_tasks WHERE status='running'")
            running_ids = [row[0] for row in cur.fetchall()]
            active_ids = [i for i in running_ids if _get_tracker(i) is not None]
            stale_ids = [i for i in running_ids if _get_tracker(i) is None]
            if stale_ids:
                for sid in stale_ids:
                    _log(sid, 'WARN', '检测到任务处于运行状态但未发现活动进程，自动标记为失败。')
                cur.executemany("UPDATE spider_tasks SET status='failed', finished_at=NOW(3) WHERE id=%s",
                                [(sid,) for sid in stale_ids])
            if active_ids:
                return jsonify({'success': False, 'message': '已有任务在运行，请稍候'}), 400
            if status != 'pending':
                return jsonify({'success': False, 'message': '任务状态不允许开始'}), 400
            cur.execute(
                "UPDATE spider_tasks SET status='running', started_at=NOW(3), finished_at=NULL, done_articles=0, done_comments=0 WHERE id=%s",
                (task_id,))
        conn.commit()
        _log(task_id, 'INFO', '任务已启动');
        tracker_payload = {
            'cancel': threading.Event(),
            'pause': threading.Event(),
            'initiator': initiator,
            'cfg_headers': cfg_headers,
            'cfg_global': cfg_global,
        }
        _set_tracker(task_id, tracker_payload)
        threading.Thread(target=_run_task_real, args=(task_id,), daemon=True).start()
        return jsonify({'success': True, 'message': '任务已开始'})
    except Exception as e:
        conn.rollback(); return jsonify({'success': False, 'message': str(e)}), 500
    finally:
        conn.close()


# The cancel and delete endpoints are unchanged.
@sb.route('/api/tasks/<int:task_id>/cancel', methods=['POST'])
@login_required
def cancel_task(task_id):
    username, role = _current_user()
    # 如果内存中存在，发送终止信号
    tracker = _get_tracker(task_id)
    if tracker:
        initiator = tracker.get('initiator')
        if not _is_super_admin(role) and initiator and initiator != username:
            return jsonify({'success': False, 'message': '没有权限终止这个任务'}), 403
        tracker['cancel'].set()
        _log(task_id, 'WARN', '收到终止请求')
        return jsonify({'success': True, 'message': '已发送终止信号'})
    # 否则检查数据库状态，若为 running 则视为离线任务，直接标记取消
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT initiator, status FROM spider_tasks WHERE id=%s", (task_id,))
            row = cur.fetchone()
            if not row:
                return jsonify({'success': False, 'message': '任务不存在'}), 404
            initiator, status = row
            if not _is_super_admin(role) and initiator != username:
                return jsonify({'success': False, 'message': '没有权限终止这个任务'}), 403
            if status == 'running':
                cur.execute("UPDATE spider_tasks SET status='cancelled', finished_at=NOW(3) WHERE id=%s", (task_id,))
                conn.commit()
                _log(task_id, 'WARN', '未检测到活动进程，任务已被标记为取消。')
                try:
                    _cleanup_task_csv(task_id)
                except Exception:
                    pass
                return jsonify({'success': True, 'message': '任务已取消（离线）。'})
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return jsonify({'success': False, 'message': '任务未在运行'}), 404


@sb.route('/api/tasks/<int:task_id>', methods=['DELETE'])
@login_required
def delete_task(task_id):
    username, role = _current_user()
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT initiator, status FROM spider_tasks WHERE id=%s", (task_id,))
            row = cur.fetchone()
            if not row:
                return jsonify({'success': False, 'message': '任务不存在'}), 404
            initiator, status = row
            if not _is_super_admin(role) and initiator != username:
                return jsonify({'success': False, 'message': '没有权限删除该任务'}), 403
            if status == 'running':
                # 若为运行状态但内存未检测到，视为离线，允许删除
                if task_id in RUNNING_TASKS:
                    return jsonify({'success': False, 'message': '任务正在运行，请先终止'}), 400
                else:
                    _log(task_id, 'WARN', '任务为运行状态但无活动进程，允许直接删除。')
            cur.execute("DELETE FROM spider_tasks WHERE id=%s", (task_id,))
        conn.commit()
        try:
            _cleanup_task_csv(task_id)
        except Exception:
            pass
        return jsonify({'success': True, 'message': '任务已删除'})
    except Exception as e:
        conn.rollback(); return jsonify({'success': False, 'message': str(e)}), 500
    finally:
        conn.close()


@sb.route('/api/tasks/<int:task_id>/logs', methods=['GET'])
@login_required
def list_logs(task_id):
    username, role = _current_user()
    page = max(int(request.args.get('page', 1)), 1)
    limit = max(int(request.args.get('limit', 50)), 1)
    level = request.args.get('level')
    ts_start = request.args.get('ts_start')  # format: YYYY-MM-DD HH:MM:SS
    ts_end = request.args.get('ts_end')
    q = request.args.get('q')
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT initiator FROM spider_tasks WHERE id=%s", (task_id,))
            owner_row = cur.fetchone()
            if not owner_row:
                return jsonify({'success': False, 'message': '任务不存在'}), 404
            if not _is_super_admin(role) and owner_row[0] != username:
                return jsonify({'success': False, 'message': '没有权限查看该任务日志'}), 403
            where = "task_id=%s"
            params = [task_id]
            if level:
                where += " AND level=%s"; params.append(level.upper())
            if ts_start:
                where += " AND ts >= %s"; params.append(ts_start)
            if ts_end:
                where += " AND ts <= %s"; params.append(ts_end)
            if q:
                where += " AND message LIKE %s"; params.append(f"%{q}%")

            cur.execute(f"SELECT COUNT(*) FROM spider_task_logs WHERE {where}", params)
            total = cur.fetchone()[0]

            cur.execute(
                f"""
                SELECT id, item_id, level, message, DATE_FORMAT(ts, '%%Y-%%m-%%d %%H:%%i:%%s')
                FROM spider_task_logs
                WHERE {where}
                ORDER BY id DESC
                LIMIT %s OFFSET %s
                """,
                params + [limit, (page - 1) * limit]
            )
            logs = [{'id': r[0], 'item_id': r[1], 'level': r[2], 'message': r[3], 'ts': r[4]} for r in cur.fetchall()]
        return jsonify({'success': True, 'logs': logs, 'pagination': {'total': total, 'page': page, 'limit': limit}})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500
    finally:
        conn.close()


@sb.route('/api/tasks/<int:task_id>/stream')
@login_required
def stream_task(task_id):
    username, role = _current_user()
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT initiator FROM spider_tasks WHERE id=%s", (task_id,))
            owner_row = cur.fetchone()
    finally:
        conn.close()
    if not owner_row:
        return jsonify({'success': False, 'message': '任务不存在'}), 404
    if not _is_super_admin(role) and owner_row[0] != username:
        return jsonify({'success': False, 'message': '没有权限订阅该任务'}), 403
    def gen():
        q = _subscribe(task_id)
        # initial heartbeat
        yield 'event: ping\n' + 'data: {}\n\n'
        last_ping = time.time()
        try:
            while True:
                try:
                    payload = q.get(timeout=5)
                except Empty:
                    payload = None
                now = time.time()
                if payload is not None:
                    evt = payload.get('type', 'message')
                    data = json.dumps(payload, ensure_ascii=False)
                    yield f'event: {evt}\n' + f'data: {data}\n\n'
                # heartbeat every 15s to keep connection alive
                if now - last_ping >= 15:
                    yield 'event: ping\n' + 'data: {}\n\n'
                    last_ping = now
        finally:
            _unsubscribe(task_id, q)

    from flask import Response
    headers = {'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache', 'Connection': 'keep-alive'}
    return Response(gen(), headers=headers)


@sb.route('/api/tasks/<int:task_id>/pause', methods=['POST'])
@login_required
def pause_task(task_id):
    username, role = _current_user()
    tracker = RUNNING_TASKS.get(task_id)
    if not tracker:
        return jsonify({'success': False, 'message': '任务未在运行'}), 404
    initiator = tracker.get('initiator')
    if not _is_super_admin(role) and initiator != username:
        return jsonify({'success': False, 'message': '没有权限暂停该任务'}), 403
    tracker['pause'].set()
    _log(task_id, 'WARN', '任务已暂停（网络或人工控制）')
    try:
        _notify(task_id, {'type': 'control', 'paused': True})
    except Exception:
        pass
    return jsonify({'success': True, 'message': '已暂停任务'})


@sb.route('/api/tasks/<int:task_id>/resume', methods=['POST'])
@login_required
def resume_task(task_id):
    username, role = _current_user()
    tracker = RUNNING_TASKS.get(task_id)
    if not tracker:
        return jsonify({'success': False, 'message': '任务未在运行'}), 404
    initiator = tracker.get('initiator')
    if not _is_super_admin(role) and initiator != username:
        return jsonify({'success': False, 'message': '没有权限恢复该任务'}), 403
    tracker['pause'].clear()
    _log(task_id, 'INFO', '任务已恢复')
    try:
        _notify(task_id, {'type': 'control', 'paused': False})
    except Exception:
        pass
    return jsonify({'success': True, 'message': '已恢复任务'})


@sb.route('/api/tasks/<int:task_id>/import', methods=['POST'])
@login_required
def import_task_data(task_id):
    username, role = _current_user()
    # disallow importing while running
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT initiator, status FROM spider_tasks WHERE id=%s", (task_id,))
            row = cur.fetchone()
            if not row:
                return jsonify({'success': False, 'message': '任务不存在'}), 404
            initiator, status = row
            if not _is_super_admin(role) and initiator != username:
                return jsonify({'success': False, 'message': '没有权限导入该任务数据'}), 403
            if status == 'running':
                return jsonify({'success': False, 'message': '任务运行中，无法导入'}), 400
    finally:
        conn.close()

    articles_csv, comments_csv = f'./articleData_{task_id}.csv', f'./commentsData_{task_id}.csv'
    if not os.path.exists(articles_csv) and not os.path.exists(comments_csv):
        return jsonify({'success': False, 'message': '未找到可导入的CSV文件'}), 400

    db_manager = WeiboDataManager()
    if not db_manager.connect_db():
        return jsonify({'success': False, 'message': '数据库连接失败'}), 500
    try:
        db_manager.create_tables()
        ok_articles = True
        ok_comments = True
        if os.path.exists(articles_csv):
            ok_articles = db_manager.import_articles_from_csv(articles_csv)
        if os.path.exists(comments_csv):
            ok_comments = db_manager.import_comments_from_csv(comments_csv)
        if ok_articles and ok_comments:
            # 删除临时文件
            for f in [articles_csv, comments_csv]:
                if os.path.exists(f):
                    try:
                        os.remove(f)
                        _log(task_id, 'INFO', f'数据已导入并删除临时文件: {f}')
                    except Exception:
                        pass
            _log(task_id, 'INFO', '数据已成功导入数据库')
            return jsonify({'success': True, 'message': '导入成功'})
        else:
            _log(task_id, 'ERROR', '导入失败，请检查CSV与数据库表结构')
            return jsonify({'success': False, 'message': '导入失败'}), 500
    finally:
        db_manager.close_db()
