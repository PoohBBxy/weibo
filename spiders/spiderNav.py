import requests
import csv
import numpy as np
import os


def init():
    # 初始化CSV文件，如果不存在则创建并写入表头
    if not os.path.exists('./navData.csv'):
        with open('./navData.csv', 'w', encoding='utf-8', newline='') as csvFile:
            writer = csv.writer(csvFile)
            writer.writerow([
                'typename',
                'gid',
                'containerid'
            ])


def writerRow(row):
    # 将单行数据追加写入到CSV文件
    with open('./navData.csv', 'a', encoding='utf-8', newline='') as csvFile:
        writer = csv.writer(csvFile)
        writer.writerow(row)


def get_data(url):
    headers = {
        'Cookie': 'XSRF-TOKEN=JOtJI5AOid3OzjJMLOn0mxuC; SCF=ArZV6PRh6mHQH0eG7xexw3TDA-NHU3Fg6gtmq8J4XQzM9j9OZEr34n2dIc-43ABFy4Ya_FBK5XjgKm9u3EUsLQA.; SUB=_2A25FlW5uDeRhGe5O6loU9ivEyjWIHXVm6--mrDV8PUNbmtAYLVqkkW9NdXp6ckiCJ7t1ObwNjg-utsZSVr6CqqfO; SUBP=0033WrSXqPxfM725Ws9jqgMF55529P9D9WWyA7RWckfpx4AJRxLfe.vL5NHD95QReh2RSKqf1h24Ws4DqcjMi--NiK.Xi-2Ri--ciKnRi-zN1h5p1h-cSKnp1Btt; ALF=02_1756932926; _s_tentry=weibo.com; Apache=847406606324.2225.1754341439827; SINAGLOBAL=847406606324.2225.1754341439827; ULV=1754341439829:1:1:1:847406606324.2225.1754341439827:; WBPSESS=6AYvRgHgchEaSWT0h6q9IPUifoMiwpqF-POAUJhmby-BX91aGmojpAkRTQizGb-or66LGblNfA-p22QcXn6BgePjWL33Icl0ySbLIoy8CUh8neRx8-4gum8ywzF-2z30hOjPOJnu7jR9bbR1Ww2opQ==',
        'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/137.0.0.0 Safari/537.36',
        'referer': 'https://weibo.com/hot/weibo/1028034288',
        'X-Requested-With': 'XMLHttpRequest',
        'X-XSRF-TOKEN': 'JOtJI5AOid3OzjJMLOn0mxuC',
    }
    params = {'is_new_segment': 1, 'fetch_hot': 1}
    try:
        response = requests.get(url, headers=headers, params=params, timeout=10)
        response.raise_for_status()  # 如果请求失败则抛出异常
        return response.json()
    except requests.exceptions.RequestException as e:
        print(f"网络请求错误: {e}")
        return None


def get_existing_gids():
    """读取CSV中已存在的gid，用于去重"""
    if not os.path.exists('./navData.csv'):
        return set()  # 文件不存在，返回空集合

    existing_gids = set()
    with open('./navData.csv', 'r', encoding='utf-8') as csvFile:
        reader = csv.reader(csvFile)
        # 跳过表头
        try:
            header = next(reader)
            # 找到 'gid' 在第几列
            gid_index = header.index('gid')
            for row in reader:
                if row:  # 避免空行
                    existing_gids.add(row[gid_index])
        except (StopIteration, ValueError):
            # StopIteration: 文件为空；ValueError: 找不到'gid'列
            pass
    return existing_gids


def parse_and_write(json_data, existing_gids):
    if not json_data:
        print("没有接收到有效数据，无法解析。")
        return

    try:
        # 合并两个分组的数据
        navList = np.append(json_data.get('groups', [])[3].get('group', []),
                            json_data.get('groups', [])[4].get('group', []))

        new_items_count = 0
        for nav in navList:
            gid = nav.get('gid')

            # 核心去重逻辑
            if gid and gid not in existing_gids:
                # 如果gid有效且不存在于集合中，则写入
                navName = nav.get('title', 'N/A')
                containerid = nav.get('containerid', 'N/A')
                writerRow([navName, gid, containerid])

                # 将新gid添加到集合中，防止本次运行中写入重复数据
                existing_gids.add(gid)
                new_items_count += 1

        print(f"处理完成！新增 {new_items_count} 条数据到 navData.csv 文件。")

    except (KeyError, IndexError) as e:
        print(f"解析JSON时出错：键或索引不存在 - {e}。可能返回的数据结构已改变。")


if __name__ == '__main__':
    init()

    # 在所有操作开始前，先加载已存在的gid
    existing_gids = get_existing_gids()
    print(f"启动时，CSV文件中已存在 {len(existing_gids)} 条唯一数据。")

    url = 'https://weibo.com/ajax/feed/allGroups?is_new_segment=1&fetch_hot=1'

    raw_data = get_data(url)

    # 将包含已有gid的集合传入处理函数
    parse_and_write(raw_data, existing_gids)