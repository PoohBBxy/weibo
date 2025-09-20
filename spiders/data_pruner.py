import pymysql
import logging

# --- 日志配置 ---
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('data_pruner.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# --- 数据库配置 ---
DB_CONFIG = {
    'host': 'localhost', 'port': 3306, 'user': 'root',
    'password': 'Password123!', 'database': 'weiboarticles', 'charset': 'utf8mb4'
}

# --- 可配置的“低价值文章”阈值 ---
# 只有当一篇文章的指标 **同时满足** 以下所有条件时，才会被视为低价值文章
LIKE_THRESHOLD = 50  # 点赞数低于
COMMENT_THRESHOLD = 5  # 评论数低于
REPOST_THRESHOLD = 3  # 转发数低于


class DataPruner:
    """
    数据库数据修剪器
    用于删除低价值的文章（无论是否已爬取评论）及其关联的评论，以精简数据集。
    """

    def __init__(self, db_config):
        self.db_config = db_config
        self.connection = None

    def connect(self):
        """建立数据库连接"""
        try:
            self.connection = pymysql.connect(**self.db_config)
            logger.info("成功连接到数据库")
            return True
        except Exception as e:
            logger.error(f"数据库连接失败: {e}")
            return False

    def disconnect(self):
        """关闭数据库连接"""
        if self.connection:
            self.connection.close()
            logger.info("数据库连接已关闭")

    def run_pruning_process(self):
        """执行完整的扫描、报告和修剪流程"""
        if not self.connect():
            return

        try:
            # 1. 扫描第一类：已处理评论的低价值文章
            processed_articles_to_delete, comments_to_delete_count = self.scan_for_processed_low_value()

            # 2. 扫描第二类：未处理评论的低价值文章
            unprocessed_articles_to_delete = self.scan_for_unprocessed_low_value()

            # 汇总报告
            total_articles_to_delete_count = len(processed_articles_to_delete) + len(unprocessed_articles_to_delete)

            if total_articles_to_delete_count == 0:
                logger.info("未发现符合删除条件的低价值文章。无需操作。")
                return

            logger.info("=" * 60)
            logger.warning("!!! 数据修剪扫描报告 !!!")
            logger.info(f"根据以下阈值:")
            logger.info(f"  - 点赞数 (likeNum) < {LIKE_THRESHOLD}")
            logger.info(f"  - 评论数 (commentsLen) < {COMMENT_THRESHOLD}")
            logger.info(f"  - 转发数 (reposts_count) < {REPOST_THRESHOLD}")
            logger.info("-" * 60)
            logger.warning(f"类型1: 将删除 {len(processed_articles_to_delete)} 篇 [已爬取评论] 的低价值文章。")
            logger.warning(f"       并关联删除 {comments_to_delete_count} 条评论。")
            logger.warning(f"类型2: 将删除 {len(unprocessed_articles_to_delete)} 篇 [未爬取评论] 的低价值文章。")
            logger.info("-" * 60)
            logger.warning(f"总计将删除 {total_articles_to_delete_count} 篇文章。")
            logger.info("=" * 60)

            # 3. 请求用户确认
            confirm = input(">>> 您确定要执行删除操作吗？请输入 'yes' 以确认: ")

            if confirm.lower() == 'yes':
                # 4. 执行删除
                logger.info("用户已确认，开始执行删除操作...")
                all_article_ids_to_delete = processed_articles_to_delete + unprocessed_articles_to_delete
                self.delete_data(all_article_ids_to_delete)
                logger.info("数据修剪操作已完成。")
            else:
                logger.info("用户取消了操作，未删除任何数据。")

        finally:
            self.disconnect()

    def scan_for_processed_low_value(self):
        """扫描数据库，找出【已处理评论】的低价值文章ID和它们关联的评论总数。"""
        logger.info("正在扫描[类型1: 已处理的低价值文章]...")
        article_ids = []
        comment_count = 0
        try:
            with self.connection.cursor() as cursor:
                # 使用 DISTINCT 确保文章ID不重复
                sql_find_articles = """
                    SELECT DISTINCT a.id FROM `article` a
                    INNER JOIN `comments` c ON a.id = c.articleId
                    WHERE a.likeNum < %s AND a.commentsLen < %s AND a.reposts_count < %s
                """
                cursor.execute(sql_find_articles, (LIKE_THRESHOLD, COMMENT_THRESHOLD, REPOST_THRESHOLD))
                results = cursor.fetchall()
                article_ids = [row[0] for row in results]

                if article_ids:
                    format_strings = ','.join(['%s'] * len(article_ids))
                    sql_count_comments = f"SELECT COUNT(*) FROM `comments` WHERE articleId IN ({format_strings})"
                    cursor.execute(sql_count_comments, tuple(article_ids))
                    comment_count = cursor.fetchone()[0]
        except Exception as e:
            logger.error(f"扫描[类型1]数据时出错: {e}")
        return article_ids, comment_count

    def scan_for_unprocessed_low_value(self):
        """扫描数据库，找出【未处理评论】的低价值文章ID。"""
        logger.info("正在扫描[类型2: 未处理的低价值文章]...")
        article_ids = []
        try:
            with self.connection.cursor() as cursor:
                sql_find_articles = """
                    SELECT a.id FROM `article` a
                    LEFT JOIN `comments` c ON a.id = c.articleId
                    WHERE c.articleId IS NULL
                      AND a.likeNum < %s AND a.commentsLen < %s AND a.reposts_count < %s
                """
                cursor.execute(sql_find_articles, (LIKE_THRESHOLD, COMMENT_THRESHOLD, REPOST_THRESHOLD))
                results = cursor.fetchall()
                article_ids = [row[0] for row in results]
        except Exception as e:
            logger.error(f"扫描[类型2]数据时出错: {e}")
        return article_ids

    def delete_data(self, article_ids: list):
        """根据提供的文章ID列表，删除文章和它们关联的评论。"""
        if not article_ids:
            return

        batch_size = 500
        total_articles_deleted, total_comments_deleted = 0, 0
        try:
            for i in range(0, len(article_ids), batch_size):
                batch_ids = article_ids[i:i + batch_size]
                format_strings = ','.join(['%s'] * len(batch_ids))

                with self.connection.cursor() as cursor:
                    sql_delete_comments = f"DELETE FROM `comments` WHERE articleId IN ({format_strings})"
                    comments_deleted = cursor.execute(sql_delete_comments, tuple(batch_ids))

                    sql_delete_articles = f"DELETE FROM `article` WHERE id IN ({format_strings})"
                    articles_deleted = cursor.execute(sql_delete_articles, tuple(batch_ids))

                self.connection.commit()

                total_comments_deleted += comments_deleted
                total_articles_deleted += articles_deleted

                logger.info(f"本批次删除: {articles_deleted}篇文章, {comments_deleted}条评论。")

            logger.info(f"总计删除: {total_articles_deleted}篇文章, {total_comments_deleted}条评论。")

        except Exception as e:
            logger.error(f"删除数据时出错: {e}")
            self.connection.rollback()


def main():
    """主函数"""
    logger.info("启动数据库数据修剪脚本...")
    pruner = DataPruner(DB_CONFIG)
    pruner.run_pruning_process()
    logger.info("脚本执行完毕。")


if __name__ == "__main__":
    main()