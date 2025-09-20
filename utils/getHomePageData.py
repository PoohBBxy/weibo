import json
import os
import random
from collections import Counter, defaultdict
from datetime import datetime
from utils.getPublicData import getAllCommentData, getAllArticleData
import csv
import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_FILE_PATH = os.path.join(SCRIPT_DIR, 'homepage_cache.json')

political_keywords = {
    '中国', '祖国', '人民', '党',
    '新时代', '国家', '中华民族',
}
positive_keywords = {
    '发展', '建设', '改革', '创新', '进步', '现代化',
    '科技', '经济', '未来', '梦想', '奋斗', '繁荣',
    '和谐', '稳定', '团结', '幸福', '美好', '文明',
    '教育', '文化', '健康', '环境', '生态', '小康',
    '复兴', '强国', '富强', '民主', '自由', '平等',
    '公正', '法治', '爱国', '敬业', '诚信', '友善'
}


def _get_word_color(word):
    """根据词汇分类分配颜色"""
    if word in political_keywords:
        # 红色系
        political_colors = ['#B22222', '#8B0000', '#A52A2A', '#DC143C', '#CD5C5C']
        return np.random.choice(political_colors)
    elif word in positive_keywords:
        # 蓝色系
        positive_colors = ['#1E90FF', '#4169E1', '#0000CD', '#191970', '#4682B4']
        return np.random.choice(positive_colors)
    else:
        # 中性色系
        neutral_colors = ['#696969', '#708090', '#2F4F4F', '#8B4513', '#A0522D']
        return np.random.choice(neutral_colors)


def _compute_word_cloud_data(filename='/Users/wanghaotian/PycharmProjects/WeiBoCommentsAnalysis/model/cipinTotal.csv'):
    """
    从CSV读取词频，应用层次化权重，并返回为ECharts词云准备的数据结构。
    请确保 'cipinTotal.csv' 文件存在于项目相应的目录中。
    """
    word_freq = {}
    csv_path = os.path.join(SCRIPT_DIR, filename)
    try:
        with open(csv_path, 'r', encoding='utf-8-sig') as f:
            reader = csv.reader(f)
            next(reader, None)  # 跳过表头
            for row in reader:
                if len(row) >= 2:
                    word, freq = row[0].strip(), int(row[1])
                    word_freq[word] = freq
    except FileNotFoundError:
        print(f"⚠️ 警告：词频文件 {csv_path} 未找到，词云数据将为空。")
        return []
    except Exception as e:
        print(f"读取词频文件时出错: {str(e)}")
        return []

    if not word_freq:
        return []

    # 应用层次化权重
    max_freq = max(word_freq.values())
    hierarchical_freq = {}
    for word, freq in word_freq.items():
        base_weight = np.log1p(freq) / np.log1p(max_freq)
        if word in political_keywords:
            final_freq = int(800 + base_weight * 400)
        elif word in positive_keywords:
            final_freq = int(400 + base_weight * 400)
        else:
            final_freq = int(50 + base_weight * 350)
        hierarchical_freq[word] = max(final_freq, 30)

    # 为ECharts构建数据结构，并在此处直接指定颜色
    word_cloud_data = []
    # 限制词语数量，避免图表过于拥挤，并按热度排序
    sorted_words = sorted(hierarchical_freq.items(), key=lambda x: x[1], reverse=True)[:500]

    for word, freq in sorted_words:
        word_cloud_data.append({
            "name": word,
            "value": freq,
            "textStyle": {"color": _get_word_color(word)}
        })

    return word_cloud_data


def _process_datetimes(data_list):
    """
    通用函数：遍历数据列表，将所有 datetime 对象转换为 ISO 格式的字符串。
    """
    processed_data = []
    for row in data_list:
        processed_row = []
        for item in row:
            if isinstance(item, datetime):
                processed_row.append(item.isoformat())
            else:
                processed_row.append(item)
        processed_data.append(tuple(processed_row))
    return processed_data


def _precompute_all_data():
    """
    后台离线计算函数：获取所有数据，进行计算，并返回一个包含所有统计数据的字典。
    """
    print("开始从数据库获取数据...")

    # 1. 从数据库获取原始数据
    commentsList_raw = getAllCommentData()
    articleList_raw = getAllArticleData()

    # 2. 立即处理 datetime 对象，避免后续报错
    commentsList = _process_datetimes(commentsList_raw)
    articleList = _process_datetimes(articleList_raw)

    print("数据获取完成，开始计算...")

    # --- 1. 计算 getHomeTagsData() 所需数据 ---
    article_count = len(articleList)
    comment_count = len(commentsList)

    author_likes = {}
    regions = []
    genders = []

    if commentsList:
        AUTHOR_NAME_INDEX = 6
        LIKE_COUNTS_INDEX = 3
        REGION_INDEX = 4
        AUTHOR_GENDER_INDEX = 7
        for comment in commentsList:
            author = comment[AUTHOR_NAME_INDEX]
            likes = comment[LIKE_COUNTS_INDEX] or 0
            region = comment[REGION_INDEX]
            gender = comment[AUTHOR_GENDER_INDEX]

            if author:
                author_likes[author] = author_likes.get(author, 0) + likes
            if region:
                regions.append(region)
            if gender:
                genders.append(gender)

    if author_likes:
        top_author_name = max(author_likes, key=author_likes.get)
        top_author_likes = author_likes[top_author_name]
    else:
        top_author_name = '暂无'
        top_author_likes = 0

    if regions:
        city_counter = Counter(regions)
        most_common_city, most_common_city_count = city_counter.most_common(1)[0]
    else:
        most_common_city = '暂无'
        most_common_city_count = 0

    gender_distribution = Counter(genders) if genders else {}

    # --- 2. 计算 getHomeCommentsLikeCountTopFour() 所需数据 ---
    # 定义情感 -> emoji 的映射
    sentiment_to_emoji = {
        'positive': '😊',  # 积极情感
        'negative': '😠',  # 消极情感
        'neutral': '😐'  # 中性情感
    }

    # 按点赞数排序所有评论
    sorted_comments = sorted(commentsList, key=lambda x: int(x[3]), reverse=True)

    # 准备Top评论数据，并为每条评论附加一个Emoji
    home_comments_top_four = []
    SENTIMENT_INDEX = -1  # 情感数据总是在最后一个字段

    for comment_tuple in sorted_comments[:5]:
        comment_list = list(comment_tuple)  # 将元组(tuple)转换为列表(list)以便修改

        # 获取情感标签并找到对应的Emoji
        sentiment = comment_list[SENTIMENT_INDEX]
        emoji = sentiment_to_emoji.get(sentiment, '🤔')  # 如果找不到情感，则使用一个默认Emoji

        # 在评论数据列表的末尾添加这个Emoji
        comment_list.append(emoji)
        home_comments_top_four.append(comment_list)

    # --- 3. 计算 get_china_province_activity() 所需数据 ---
    provinces_short_set = {
        "北京", "天津", "河北", "山西", "内蒙古", "辽宁", "吉林", "黑龙江", "上海", "江苏", "浙江",
        "安徽", "福建", "江西", "山东", "河南", "湖北", "湖南", "广东", "广西", "海南", "重庆",
        "四川", "贵州", "云南", "西藏", "陕西", "甘肃", "青海", "宁夏", "新疆", "中国台湾", "中国香港", "中国澳门",
        "南海诸岛"
    }

    province_details = {}
    for province in provinces_short_set:
        province_details[province] = {'articles': 0, 'comments': 0, 'activeUsers': 0, 'heatIndex': 0}

    active_users = {}
    if articleList:
        for item in articleList:
            region_str = item[7]
            if isinstance(region_str, str) and region_str != 'N/A' and '发布于' in region_str:
                province_short_name = region_str.split(' ')[-1]
                if province_short_name in provinces_short_set:
                    province_details[province_short_name]['articles'] += 1
                    province_details[province_short_name]['heatIndex'] += item[4] if len(item) > 4 else 0
                    author_name = item[10] if len(item) > 10 else 'unknown'
                    if province_short_name not in active_users:
                        active_users[province_short_name] = set()
                    active_users[province_short_name].add(author_name)

    if commentsList:
        for item in commentsList:
            province_short_name = item[4]
            if province_short_name in provinces_short_set:
                province_details[province_short_name]['comments'] += 1
                province_details[province_short_name]['heatIndex'] += item[3] if len(item) > 3 else 0
                author_name = item[6] if len(item) > 6 else 'unknown'
                if province_short_name not in active_users:
                    active_users[province_short_name] = set()
                active_users[province_short_name].add(author_name)

    for province in province_details:
        articles = province_details[province]['articles']
        comments = province_details[province]['comments']
        activeUsers = len(active_users.get(province, set()))
        province_details[province]['heatIndex'] = (articles * 10) + (comments * 5) + (activeUsers * 2)
        province_details[province]['activeUsers'] = activeUsers

    # --- 4. 再次计算 home_tags_data，以包含新的活跃度数据 ---
    most_active_city_heatIndex = 0
    if most_common_city and most_common_city in province_details:
        most_active_city_heatIndex = province_details[most_common_city]['heatIndex']

    # --- 5. 计算情感分析数据 ---
    sentiment_distribution = Counter()
    if commentsList:
        SENTIMENT_INDEX = -1  # 假设情感数据在最后一个字段
        for comment in commentsList:
            # 确保字段存在且不为空
            if len(comment) > abs(SENTIMENT_INDEX) and comment[SENTIMENT_INDEX]:
                sentiment = comment[SENTIMENT_INDEX]
                # 只统计指定的三种情感
                if sentiment in ['positive', 'negative', 'neutral']:
                    sentiment_distribution[sentiment] += 1

    # 将统计结果和总数打包
    sentiment_payload = {
        'counts': dict(sentiment_distribution),
        'total': sum(sentiment_distribution.values())
    }

    # --- 6. 计算男女用户兴趣分类 (包含双方Top5的所有类别) ---
    # articles 表中: [0] 是文章ID, [1] 是分类名 (typename)
    # comments 表中: [1] 是文章ID, [7] 是作者性别
    article_to_type = {article[0]: article[1] for article in articleList if len(article) > 8}

    male_interests = Counter()
    female_interests = Counter()

    # 定义要排除的分类
    excluded_types = {'热门', '实时', '榜单', '同城'}

    for comment in commentsList:
        if len(comment) > 7:
            article_id = comment[1]
            gender = comment[7]

            if article_id in article_to_type:
                typename = article_to_type[article_id]

                # 排除不必要的分类
                if typename and typename not in excluded_types:
                    if gender == '男':
                        male_interests[typename] += 1
                    elif gender == '女':
                        female_interests[typename] += 1

    # 获取双方的Top5兴趣类别
    top_male = male_interests.most_common(5)
    top_female = female_interests.most_common(5)

    # 合并双方的类别，确保两边都包含所有出现的类别
    all_types = set()
    for name, _ in top_male:
        all_types.add(name)
    for name, _ in top_female:
        all_types.add(name)

    # 转换为列表并按总热度排序（可选）
    sorted_types = sorted(all_types, key=lambda x: male_interests[x] + female_interests[x], reverse=True)

    # 生成包含所有类别的数据，没有数据的填0
    male_interest_data = []
    female_interest_data = []

    for typename in sorted_types:
        male_interest_data.append({"name": typename, "value": male_interests.get(typename, 0)})
        female_interest_data.append({"name": typename, "value": female_interests.get(typename, 0)})

    # 按计数值从低到高排序，以便在ECharts水平条形图中正向显示
    male_interest_data.reverse()
    female_interest_data.reverse()

    gender_interest_data = {
        "male": male_interest_data,
        "female": female_interest_data
    }

    word_cloud_data = _compute_word_cloud_data()

    # --- 7. 计算 Top 4 热门文章 (按互动量) ---
    articles_with_interaction = []
    # 预定义一些鲜艳的颜色
    available_colors = ['#ff6b6b', '#f067ab', '#f782c2', '#f6a4eb', '#e685fd',
                        '#c471f5', '#b39ddb', '#9fa8da', '#90caf9', '#64b5f6',
                        '#4fc3f7', '#4dd0e1', '#4db6ac', '#81c784', '#aed581',
                        '#ffda6b', '#ffb74d', '#a1887f']
    # 数据库原始字段下标: 1=分类, 2=内容, 4=点赞, 5=评论, 6=转发, 10=作者
    for article in articleList:
        try:
            # 计算互动总分
            likes = int(article[4] or 0)
            comments = int(article[5] or 0)
            reposts = int(article[6] or 0)
            interaction_score = likes + comments + reposts

            try:
                author = article[10]
                if not author:  # 处理作者字段为空字符串的情况
                    author = '未知作者'
            except IndexError:
                author = '未知作者'  # 处理原数据没有作者字段的情况

            random_color = random.choice(available_colors)

            articles_with_interaction.append({
                'typename': article[1],
                'content': article[2],
                'author': author,
                'interaction_score': interaction_score,
                'tag_color': random_color
            })

        except (ValueError, TypeError, IndexError):
            continue

    # 按互动量对字典列表进行排序
    sorted_articles = sorted(articles_with_interaction, key=lambda x: x['interaction_score'], reverse=True)

    # 提取互动量最高的前 4 篇文章
    top_articles_by_interaction = sorted_articles[:4]

    # --- 8. 计算热门趋势 (按分类聚合互动量) ---
    excluded_types = {'热门', '实时', '榜单', '同城'}
    hot_trends_agg = {}

    for article_dict in articles_with_interaction:
        try:
            # 使用字典键名（如 'typename'）而不是下标（如 [1]）
            typename = article_dict['typename']
            interaction_score = article_dict['interaction_score']
            content = article_dict['content']

            if typename in excluded_types:
                continue

            if typename not in hot_trends_agg:
                hot_trends_agg[typename] = {
                    'total_interaction': 0,
                    'example_text': '',
                    'top_article_interaction': -1
                }

            # 累加总互动量
            hot_trends_agg[typename]['total_interaction'] += interaction_score

            # 找到该分类下最具代表性的文章作为示例
            if interaction_score > hot_trends_agg[typename]['top_article_interaction']:
                hot_trends_agg[typename]['top_article_interaction'] = interaction_score
                hot_trends_agg[typename]['example_text'] = content

        except (KeyError, TypeError):
            # 如果字典格式不正确, 则跳过
            continue

    # 将聚合后的字典转换为列表
    hot_trends_list = []
    for typename, data in hot_trends_agg.items():
        hot_trends_list.append({
            'typename': typename,
            'total_interaction': data['total_interaction'],
            'example_text': data['example_text']
        })

    # 按总互动量排序并提取前4名
    sorted_hot_trends = sorted(hot_trends_list, key=lambda x: x['total_interaction'], reverse=True)[:4]

    # --- 9. 计算核心影响力用户---
    author_stats = defaultdict(lambda: {
        'article_likes': 0,
        'article_comments': 0,
        'comment_likes': 0
    })

    # 从文章列表聚合数据
    for article in articleList:
        try:
            author_name = article[10]
            if author_name:
                author_stats[author_name]['article_likes'] += int(article[4] or 0)
                author_stats[author_name]['article_comments'] += int(article[5] or 0)
        except (IndexError, ValueError, TypeError):
            continue

    # 从评论列表聚合数据
    for comment in commentsList:
        try:
            author_name = comment[6]
            if author_name:
                author_stats[author_name]['comment_likes'] += int(comment[3] or 0)
        except (IndexError, ValueError, TypeError):
            continue

    # 计算综合影响力分数并附带明细
    author_influence = []
    for name, stats in author_stats.items():
        score = (stats['article_likes'] * 1.5) + (stats['article_comments'] * 2) + (stats['comment_likes'] * 1)

        author_influence.append({
            'authorName': name,
            'influence_score': int(score),
            'details': {
                'article_likes': stats['article_likes'],
                'article_comments': stats['article_comments'],
                'comment_likes': stats['comment_likes']
            }
        })

    # 排序并提取前x名
    key_propagators = sorted(author_influence, key=lambda x: x['influence_score'], reverse=True)[:4]

    home_tags_data = {
        'article_count': article_count,
        'comment_count': comment_count,
        'top_author_name': top_author_name,
        'top_author_likes': top_author_likes,
        'most_common_city': most_common_city,
        'most_common_city_count': most_common_city_count,
        'most_active_city_heatIndex': most_active_city_heatIndex,
        'gender_distribution': dict(gender_distribution)
    }

    final_data = {
        'home_tags_data': home_tags_data,
        'home_comments_top_four': home_comments_top_four,
        'china_province_activity': province_details,
        'sentiment_distribution': sentiment_payload,
        'gender_interest_data': gender_interest_data,
        'word_cloud_data': word_cloud_data,
        'top_articles_by_interaction': top_articles_by_interaction,
        'hot_trends': sorted_hot_trends,
        'key_propagators': key_propagators
    }

    return final_data


def get_cached_data():
    """
    从缓存文件读取数据，如果文件不存在则返回空。
    """
    if os.path.exists(CACHE_FILE_PATH):
        try:
            with open(CACHE_FILE_PATH, 'r', encoding='utf-8') as f:
                return json.load(f)
        except (IOError, json.JSONDecodeError) as e:
            print(f"警告：读取缓存文件失败 - {e}")
            return None
    return None


def getHomeTagsData():
    """
    获取首页统计数据 (从缓存中读取)。
    """
    cached_data = get_cached_data()
    if cached_data:
        return cached_data.get('home_tags_data', {})
    return {}


def getHomeCommentsLikeCountTopFour():
    """
    获取点赞量前四的评论数据 (从缓存中读取)。
    """
    cached_data = get_cached_data()
    if cached_data:
        return cached_data.get('home_comments_top_four', [])
    return []


def get_china_province_activity():
    """
    获取各省份的详细活跃度统计信息 (从缓存中读取)。
    """
    cached_data = get_cached_data()
    if cached_data:
        return cached_data.get('china_province_activity', {})
    return {}


def get_sentiment_distribution():
    """
    获取评论情感分布数据 (从缓存中读取)。
    """
    cached_data = get_cached_data()
    if cached_data:
        # 返回字典，如果不存在则返回空字典
        return cached_data.get('sentiment_distribution', {})
    return {}


def get_gender_interest_data():
    """
    获取男女用户兴趣分布数据 (从缓存中读取)。
    """
    cached_data = get_cached_data()
    if cached_data:
        return cached_data.get('gender_interest_data', {})
    return {}


def get_word_cloud_data():
    """
    获取热点词云数据 (从缓存中读取)。
    """
    cached_data = get_cached_data()
    if cached_data:
        return cached_data.get('word_cloud_data', [])
    return []


def get_top_articles_by_interaction():
    """
    获取互动量最高的Top 4文章 (从缓存中读取)。
    """
    cached_data = get_cached_data()
    if cached_data:
        return cached_data.get('top_articles_by_interaction', [])
    return []


def get_hot_trends():
    """
    获取热门趋势数据 (从缓存中读取).
    """
    cached_data = get_cached_data()
    if cached_data:
        return cached_data.get('hot_trends', [])
    return []


def get_key_propagators():
    """
    获取核心影响力用户Top 5数据 (从缓存中读取)。
    """
    cached_data = get_cached_data()
    if cached_data:
        return cached_data.get('key_propagators', [])
    return []


def update_all_data_cache():
    """
    将所有数据计算并写入缓存文件。
    """
    all_data = _precompute_all_data()
    with open(CACHE_FILE_PATH, 'w', encoding='utf-8') as f:
        json.dump(all_data, f, ensure_ascii=False, indent=4)
    print("所有首页数据缓存已更新至文件。")


if __name__ == '__main__':
    print("此文件是后端逻辑的核心，API函数将从缓存文件中读取数据。")
    print("请手动运行 'update_cache.py' 来生成和更新缓存文件。")