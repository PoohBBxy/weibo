import time
import requests
import csv
import os
from datetime import datetime
import sys
from bs4 import BeautifulSoup

# --- 配置区 ---
CSV_FILENAME = './articleData_sample.csv'
CSV_HEADERS = [
    'id', 'typename', 'content', 'created_at', 'likeNum', 'commentsLen', 'reposts_count',
    'region', 'contentLen', 'detailUrl', 'authorName', 'authorDetail', 'authorAvatar', 'isVip'
]

def SHOULD_STOP():
    """可由外部注入的停止检查函数，默认不停止。"""
    return False

def SHOULD_PAUSE():
    """可由外部注入的暂停检查函数，默认不暂停。"""
    return False

_PAUSE_REPORTED = False

def WAIT_IF_PAUSED():
    global _PAUSE_REPORTED
    if SHOULD_PAUSE():
        if not _PAUSE_REPORTED:
            print("[任务] 已暂停，等待恢复...")
            _PAUSE_REPORTED = True
        # wait in small steps to respond to resume/stop quickly
        while SHOULD_PAUSE():
            if SHOULD_STOP():
                return
            time.sleep(0.3)
        print("[任务] 已恢复，继续抓取。")
        _PAUSE_REPORTED = False

def init_csv():
    """初始化CSV文件，如果不存在则创建并写入表头。"""
    if not os.path.exists(CSV_FILENAME):
        with open(CSV_FILENAME, 'w', encoding='utf-8', newline='') as csvFile:
            writer = csv.writer(csvFile)
            writer.writerow(CSV_HEADERS)


def write_rows_to_csv(rows):
    """将多行数据一次性追加写入到CSV文件。"""
    with open(CSV_FILENAME, 'a', encoding='utf-8', newline='') as csvFile:
        writer = csv.writer(csvFile)
        writer.writerows(rows)


def get_weibo_headers():
    headers = {
        'Cookie': 'XSRF-TOKEN=HokeuoS_PqynbGiNJjo0dCRp; SCF=AlhoumoW7UZVYRGLYis6L9X5cu6SS7FvfCW3uCHJB240ZwnbYV78AXqp4-9UBU7PJ-qFTjQCPVb1kjZIBGm4JSo.; SUB=_2A25FmZsoDeRhGe5O6loU9ivEyjWIHXVm1pLgrDV8PUNbmtAYLUj1kW9NdXp6cg2JezJdYA02J-RzId-19UmW_4vF; SUBP=0033WrSXqPxfM725Ws9jqgMF55529P9D9WWyA7RWckfpx4AJRxLfe.vL5NHD95QReh2RSKqf1h24Ws4DqcjMi--NiK.Xi-2Ri--ciKnRi-zN1h5p1h-cSKnp1Btt; ALF=02_1757771896; WBPSESS=6AYvRgHgchEaSWT0h6q9IPUifoMiwpqF-POAUJhmby8OZIJSttGfM9XmM636SK22IwAL9RwuXVGgYeym_DcL3cOGYp4W0PJv6GMk7p2HjTji0gYA__Yr2WI0cNgZlJwKlBG74CmeWi2cHKcQ8dVIow==',
        'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36',
        'Referer': 'https://weibo.com/',
        'X-Requested-With': 'XMLHttpRequest',
        'X-XSRF-TOKEN': 'HokeuoS_PqynbGiNJjo0dCRp',
    }
    return headers


def get_data(url, params, headers):
    try:
        response = requests.get(url, headers=headers, params=params, timeout=20)
        response.raise_for_status()
        return response.json()
    except requests.exceptions.RequestException as e:
        print(f"网络请求错误: {e}")
        return None


def get_all_type_list():
    typeList = []
    # 优先查找项目根目录，其次查找当前文件所在目录（spiders/navData.csv）
    nav_data_file = './navData.csv'
    if not os.path.exists(nav_data_file):
        alt_path = os.path.join(os.path.dirname(__file__), 'navData.csv')
        if os.path.exists(alt_path):
            nav_data_file = alt_path
        else:
            print(f"错误: 未找到导航文件 {nav_data_file} 或 {alt_path}。")
            return typeList
    with open(nav_data_file, 'r', encoding='utf-8') as reader:
        readerCsv = csv.reader(reader)
        try:
            next(readerCsv)
            for nav in readerCsv:
                if nav: typeList.append(nav)
        except StopIteration:
            pass
    return typeList


def parse_weibo_time(time_str):
    try:
        dt_object = datetime.strptime(time_str, '%a %b %d %H:%M:%S %z %Y')
        return dt_object.strftime('%Y-%m-%d %H:%M:%S')
    except (ValueError, TypeError):
        return time_str


def clean_html(raw_html):
    if not raw_html: return ""
    soup = BeautifulSoup(raw_html, 'lxml')
    return soup.get_text(separator=' ', strip=True)


def parse_articles(response_data, typename):
    if not response_data or not isinstance(response_data, dict):
        print("解析函数接收到无效数据，跳过。")
        return []

    articles_raw = response_data.get('statuses', [])
    if not articles_raw:
        return []

    cleaned_articles = []
    for article in articles_raw:
        user = article.get('user', {})
        content_cleaned = clean_html(article.get('text_raw', ''))
        created_at_formatted = parse_weibo_time(article.get('created_at', ''))
        region_cleaned = article.get('region_name', 'N/A').replace('IP属地：', '')
        is_vip_formatted = "是" if user.get('verified', False) else "否"

        cleaned_articles.append([
            article.get('idstr', ''), typename, content_cleaned, created_at_formatted,
            article.get('attitudes_count', 0), article.get('comments_count', 0),
            article.get('reposts_count', 0), region_cleaned, len(content_cleaned),
            article.get('mblog_url', ''), user.get('screen_name', ''),
            user.get('profile_url', ''), user.get('profile_image_url', ''), is_vip_formatted
        ])
    return cleaned_articles


def start(pageNum_per_type=5):  # 将每类爬取的页数作为参数，默认为3页（约30条）
    """主逻辑，遍历所有分类，但每个分类只爬取指定页数的数据。"""
    articleUrl = 'https://weibo.com/ajax/feed/hottimeline'
    init_csv()
    typeList = get_all_type_list()
    headers = get_weibo_headers()

    if not typeList:
        return

    print(f"发现 {len(typeList)} 个分类，每个分类将象征性爬取 {pageNum_per_type} 页数据。")

    for type_info in typeList:
        WAIT_IF_PAUSED()
        if SHOULD_STOP():
            print("[任务] 已收到终止信号，停止文章抓取（分类级）。")
            return
        typename, group_id, container_id = type_info[0], type_info[1], type_info[2]
        print(f"\n--- 开始爬取分类: {typename} ---")

        total_written_count_for_type = 0

        for page_index in range(pageNum_per_type):
            WAIT_IF_PAUSED()
            if SHOULD_STOP():
                print("[任务] 已收到终止信号，停止文章抓取（分页级）。")
                return
            current_page = page_index + 1
            print(f"正在爬取 {typename} 中的第 {current_page} 页文章数据...")

            params = {
                'refresh': 2, 'group_id': group_id, 'containerid': container_id,
                'extparam': 'discover|new_feed', 'max_id': current_page, 'count': 10
            }

            response_data = get_data(articleUrl, params, headers)

            if response_data is None:
                print("获取数据失败，终止爬取当前分类。")
                break

            articles_to_write = parse_articles(response_data, typename)

            if not articles_to_write:
                print(f"分类 {typename} 在第 {current_page} 页未返回任何文章，提前结束此分类。")
                break

            write_rows_to_csv(articles_to_write)
            written_count = len(articles_to_write)
            total_written_count_for_type += written_count
            print(f"成功写入 {written_count} 条文章数据。")

            for _ in range(4):
                WAIT_IF_PAUSED()
                if SHOULD_STOP():
                    print("[任务] 已收到终止信号，停止文章抓取（sleep）。")
                    return
                time.sleep(0.5)

        print(f"--- 分类 {typename} 爬取完成，共写入 {total_written_count_for_type} 条数据 ---\n")

    print("所有分类的样本数据已处理完毕！")


if __name__ == '__main__':
    start(pageNum_per_type=5)
