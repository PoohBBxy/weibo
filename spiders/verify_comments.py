import csv
import pymysql

# --- 数据库配置区，与 main.py 保持一致 ---
DB_CONFIG = {
    'host': '127.0.0.1',
    'user': 'root',
    'password': 'Password123!',  # 请修改为你的MySQL密码
    'database': 'weiboarticles',  # 请修改为你的数据库名
    'charset': 'utf8mb4'
}


def analyze_comments_unique(csv_file='./commentsData.csv'):
    """
    分析评论 CSV 文件，计算唯一评论数，并与数据库进行比对。
    """
    connection = None
    try:
        # 1. 从 CSV 文件中获取唯一的评论 ID
        unique_csv_ids = set()
        total_csv_lines = 0
        with open(csv_file, 'r', encoding='utf-8') as f:
            reader = csv.reader(f)
            next(reader)  # 跳过表头
            for row in reader:
                if row and len(row) > 1:
                    total_csv_lines += 1
                    unique_csv_ids.add(row[1])

        unique_csv_count = len(unique_csv_ids)
        print(f"CSV 文件总行数（含重复）：{total_csv_lines} 条")
        print(f"CSV 文件中唯一的评论 ID 数量：{unique_csv_count} 条")

        # 2. 从数据库中获取已存在的评论 ID
        connection = pymysql.connect(**DB_CONFIG)
        cursor = connection.cursor()
        cursor.execute("SELECT commentId FROM comments")
        db_comment_ids = set(row[0] for row in cursor.fetchall())
        db_comment_count = len(db_comment_ids)
        print(f"数据库中已存在的评论 ID 数量：{db_comment_count} 条")

        # 3. 找出在 CSV 中但不在数据库中的 ID
        missing_ids = unique_csv_ids - db_comment_ids
        missing_count = len(missing_ids)

        # 4. 打印分析报告
        print("\n=== 评论数据唯一性分析报告 ===")
        print(f"CSV 文件中唯一的评论 ID 总数：{unique_csv_count} 条")
        print(f"数据库中已存在的评论 ID 总数：{db_comment_count} 条")
        print("------------------------------")
        print(f"可以成功导入数据库的新评论数: {missing_count} 条")

    except FileNotFoundError:
        print(f"错误: CSV 文件 {csv_file} 未找到。")
    except Exception as e:
        print(f"程序执行过程中发生错误: {e}")
    finally:
        if connection:
            connection.close()
            print("\n数据库连接已关闭。")


if __name__ == '__main__':
    analyze_comments_unique()