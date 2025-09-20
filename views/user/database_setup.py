import sys
import os

# 将项目根目录添加到Python路径，以便能正确导入 utils.query
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from utils.query import query

def create_announcements_table():
    """
    创建用于存储系统公告的数据库表。
    """
    # 使用 LONGTEXT 以存储包含复杂HTML格式和内联图片的富文本内容
    sql = """
    CREATE TABLE IF NOT EXISTS `announcements` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `title` VARCHAR(255) NOT NULL COMMENT '公告标题',
    `content` LONGTEXT NOT NULL COMMENT '公告内容 (HTML格式)',
    `priority` ENUM('low', 'medium', 'high') NOT NULL DEFAULT 'medium' COMMENT '优先级',
    `target_audience` ENUM('all', 'admins') NOT NULL DEFAULT 'all' COMMENT '目标用户',
    `show_as_popup` BOOLEAN NOT NULL DEFAULT FALSE COMMENT '是否弹窗显示',
    `image_url` VARCHAR(255) NULL COMMENT '关联图片URL',
    `author_username` VARCHAR(255) NOT NULL COMMENT '发布者用户名',
    `created_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP COMMENT '发布时间',
    FOREIGN KEY (`author_username`) REFERENCES `user`(`username`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """
    try:
        query(sql)
        print("✅ `announcements` 表创建成功或已存在。")
    except Exception as e:
        print(f"❌ 创建 `announcements` 表时出错: {e}")

if __name__ == '__main__':
    print("正在初始化数据库表...")
    create_announcements_table()
    print("初始化完成。")