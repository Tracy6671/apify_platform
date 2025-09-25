import os
import secrets
from datetime import timedelta

class Config:
    """基础配置类"""
    # 安全密钥配置
    SECRET_KEY = os.environ.get("SECRET_KEY") or secrets.token_hex(16)
    # 数据库配置
    DATABASE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "test_platform.db")
    # 上传文件配置
    UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "uploads")
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16MB
    ALLOWED_EXTENSIONS = {"txt", "pdf", "md"}  # 允许上传的文件类型
    # 会话配置
    PERMANENT_SESSION_LIFETIME = timedelta(days=1)
    # 日志配置
    LOG_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
    # 静态文件配置
    SEND_FILE_MAX_AGE_DEFAULT = timedelta(days=1)  # 静态文件缓存时间
    # JSON配置
    JSON_AS_ASCII = False  # 解决中文乱码问题
    JSONIFY_PRETTYPRINT_REGULAR = True  # 美化json输出

class DevelopmentConfig(Config):
    """开发环境配置类"""
    DEBUG = True
    TESTING = True
    BASE_URL = "https://yansd666.top/v1" # 开发测试环境下，API的中转URL
    API_KEY = "sk-1MsNx6bi1gvaq7dl16Ncn6ggt09A2vRRzo4J7Q5BobpPLeFV" # 开发测试环境下，API的密钥
    MODEL = "claude-sonnet-4-20250514" # 开发测试环境下，LLM选择的模型
    REDIS = {
        "host": "redis-14014.c80.us-east-1-2.ec2.redns.redis-cloud.com",
        "port": 14014,
        "decode_responses": True,
        "username": "default",
        "password": "yGGoPD1398WdsnaSE6hFgyTWKcnGLRrI"
    }

class ProductionConfig(Config):
    """生产环境配置类"""
    DEBUG = False
    TESTING = False

class TestingConfig(Config):
    """测试环境配置类"""
    DEBUG = True
    TESTING = True
    DATABASE_PATH = ':memory:'  # 使用内存数据库，方便测试，不会污染数据库文件
    BASE_URL = "https://yansd666.top/v1" # 开发测试环境下，API的中转URL
    API_KEY = "sk-1MsNx6bi1gvaq7dl16Ncn6ggt09A2vRRzo4J7Q5BobpPLeFV" # 开发测试环境下，API的密钥
    MODEL = "claude-sonnet-4-20250514" # 开发测试环境下，LLM选择的模型
    REDIS = {
        "host": "redis-14014.c80.us-east-1-2.ec2.redns.redis-cloud.com",
        "port": 14014,
        "decode_responses": True,
        "username": "default",
        "password": "yGGoPD1398WdsnaSE6hFgyTWKcnGLRrI"
    }

# 配置字典映射
config = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
}