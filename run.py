"""
只启动Flask应用的启动脚本
需要单独启动AI Worker: py start_worker.py
"""

from app import create_app
from app.utils import sys_logger
import config
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def main():
    sys_logger.log_system_event("INFO", "=== 启动Flask应用 ===")
    
    # 获取环境配置
    env = os.environ.get("FLASK_ENV", "development")
    env_class = config.config.get(env)
    
    sys_logger.log_system_event("INFO", f"当前环境: {env}")
    sys_logger.log_system_event("INFO", f"调试模式: {env_class.DEBUG}")
    sys_logger.log_system_event("INFO", f"配置类: {env_class.__name__}")
    
    # 创建Flask应用
    app = create_app(env_class=env_class)
    sys_logger.log_system_event("INFO", "Flask应用已创建")
    
    sys_logger.log_system_event("INFO", "注意: 请在另一个终端运行 'py start_worker.py' 启动AI Worker")
    
    # 启动Flask应用
    try:
        app.run(debug=env_class.DEBUG, host="127.0.0.1", port=5000, use_reloader=env_class.DEBUG) # use_reloader是否开启热重载取决于是开发环境还是生产还是测试
        sys_logger.log_system_event("INFO", f"Flask应用已启动，监听地址：127.0.0.1:5000，调试模式：{env_class.DEBUG}，使用reloader：{env_class.DEBUG}")
    except KeyboardInterrupt:
        sys_logger.log_system_event("INFO", "\n收到键盘中断信号，应用已停止")
        sys.exit(1) # 正常停止，返回状态1

if __name__ == "__main__": 
    main()
