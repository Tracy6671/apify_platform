"""
独立启动AI Worker进程的脚本
用于调试或独立部署AI Worker
支持自动重启机制
"""
from scripts.ai_worker import run_worker
from app.utils import sys_logger
import config
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# 0表示将该路径插到第0位，防止同名的库覆盖该模块优先导入

# 配置参数
MAX_RESTART_COUNT = 5  # 最大重启次数
RESTART_DELAY = 10     # 重启延迟（秒）
RESTART_WINDOW = 300   # 重启计数窗口（秒）

def main():
    # 获取环境配置
    env = os.environ.get("FLASK_ENV", "development")
    # 加载配置
    env_class = config.config.get(env)
    
    sys_logger.log_system_event("INFO", f"当前环境: {env}")
    sys_logger.log_system_event("INFO", "AI Worker启动器已启动，支持自动重启")
    
    restart_count = 0
    last_restart_time = 0
    
    while True:
        try:
            current_time = time.time()
            
            # 重置重启计数（如果距离上次重启超过窗口时间）
            if current_time - last_restart_time > RESTART_WINDOW:
                restart_count = 0
            
            sys_logger.log_system_event("INFO", f"正在启动AI Worker进程... (重启次数: {restart_count})")
            
            # 启动AI worker
            run_worker(env_class=env_class)
            
            # 如果正常退出，跳出循环
            sys_logger.log_system_event("INFO", "AI Worker正常退出")
            break
            
        except KeyboardInterrupt:
            sys_logger.log_system_event("INFO", "\n收到键盘中断信号，正在退出...")
            break
            
        except Exception as e:
            restart_count += 1
            last_restart_time = time.time()
            
            sys_logger.log_system_event("ERROR", f"AI Worker进程异常退出: {e}")
            
            # 检查是否超过最大重启次数
            if restart_count >= MAX_RESTART_COUNT:
                sys_logger.log_system_event("ERROR", f"AI Worker重启次数已达到最大值({MAX_RESTART_COUNT})，停止自动重启")
                sys.exit(1)
            
            # 等待后重启
            sys_logger.log_system_event("INFO", f"将在 {RESTART_DELAY} 秒后自动重启... ({restart_count}/{MAX_RESTART_COUNT})")
            time.sleep(RESTART_DELAY)
    
    sys_logger.log_system_event("INFO", "AI Worker启动器已退出")

if __name__ == "__main__": main()
