# utils包初始化文件，utils目录下存放测试执行引擎、测试数据生成器，日志记录器等工具类
from .logger import SystemLogger, BusinessLogger, RequestResponseLogger

# 提前实例化日志记录器对象，便于后续调用
sys_logger = SystemLogger()
biz_logger = BusinessLogger()
req_res_logger = RequestResponseLogger()