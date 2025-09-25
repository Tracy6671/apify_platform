from flask import Flask
from app.utils import sys_logger, biz_logger, req_res_logger # 初始化日志记录器

db = None
test_case_db = None
test_execution_db = None
test_report_db = None
db_pool = None
http_pool = None
test_runner = None
report_generation = None
env_config = None

def create_app(env_class=None):
    app = Flask(__name__) # 创建Flask应用实例
    global env_config
    env_config = env_class # 保存环境变量类
    sys_logger.log_system_event("INFO", "应用初始化开始")

    # 加载配置
    if env_class:
        app.config.from_object(env_class) # 从环境变量类中加载配置
    else:
        from config import DevelopmentConfig
        app.config.from_object(DevelopmentConfig)
    sys_logger.log_system_event("INFO", f"应用配置加载完成，当前环境为{env_class.__name__}")

    # 初始化资源，后续DEBUG发现要先初始化资源才能注册蓝图
    from app.models.database import Database, TestCase, TestExecution, TestReport
    from app.utils import resource_pool, test_runner, report_generation

    global db, test_case_db, test_execution_db, test_report_db, db_pool, http_pool, test_runner, report_generation
    db = Database(env_class.DATABASE_PATH)  # 初始化数据库
    test_case_db = TestCase(db)  # 初始化测试用例数据模型
    test_execution_db = TestExecution(db)  # 初始化测试执行数据模型
    test_report_db = TestReport(db)  # 初始化测试报告数据模型
    db_pool = resource_pool.DatabasePool()  # 初始化数据库连接池
    http_pool = resource_pool.HTTPSessionPool()  # 初始化HTTP连接池
    test_runner = test_runner.TestRunner()  # 初始化测试执行器
    report_generation = report_generation.ReportGeneration()  # 初始化报告生成器
    sys_logger.log_system_event("INFO", "资源初始化完成：\n数据库、测试用例数据模型、测试执行数据模型、测试报告数据模型\n数据库连接池、HTTP连接池、测试执行器、报告生成器")

    # 注册蓝图
    from app.views import home_bp, api_bp, ui_bp, ai_bp
    app.register_blueprint(home_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(ui_bp)
    app.register_blueprint(ai_bp)
    sys_logger.log_system_event("INFO", "蓝图注册完成，蓝图列表：home_bp, api_bp, ui_bp, ai_bp")

    sys_logger.log_system_event("INFO", "应用初始化完成")
    return app