from flask import Blueprint
import redis

home_bp = Blueprint('home', __name__) # 创建一个home主页蓝图
api_bp = Blueprint('api', __name__, url_prefix='/api') # 创建一个api接口测试页面蓝图
ui_bp = Blueprint('ui', __name__) # 创建一个ui测试界面蓝图
ai_bp = Blueprint('ai', __name__, url_prefix='/ai') # 创建一个ai帮助界面蓝图

class RedisManager:
    """Redis连接管理器，支持延迟初始化"""
    def __init__(self):
        self._redis = None
        self._initialized = False
    
    def _init_redis(self):
        """初始化Redis连接"""
        if not self._initialized:
            from app import env_config
            if env_config and hasattr(env_config, 'REDIS'):
                self._redis = redis.Redis(
                    host=env_config.REDIS.get('host'),
                    port=env_config.REDIS.get('port'),
                    decode_responses=True,
                    username=env_config.REDIS.get('username'),
                    password=env_config.REDIS.get('password')
                )
                self._init_queues()
                self._initialized = True
            else:
                raise RuntimeError("Redis配置未初始化，请确保Flask应用已创建")
    
    def _init_queues(self):
        """初始化Redis队列"""
        # 初始化redis任务队列
        if not self._redis.exists("task_ready_queue"):
            self._redis.lpush("task_ready_queue", "")
            self._redis.rpop("task_ready_queue")

        # 初始化redis结果队列
        if not self._redis.exists("task_done_queue"):
            self._redis.lpush("task_done_queue", "")
            self._redis.rpop("task_done_queue")

        # 初始化redis文件ID队列
        if not self._redis.exists("files_id_list"):
            self._redis.lpush("files_id_list", "")
            self._redis.rpop("files_id_list")
    
    def __getattr__(self, name): # 魔法方法，代理调用redis的方法
        """代理Redis方法调用"""
        if not self._initialized:
            self._init_redis()
        return getattr(self._redis, name)

# 创建Redis管理器实例
my_redis = RedisManager()

from app.views import home_routes, api_routes, ui_routes, ai_routes # 导入蓝图的视图函数
# 导入home和api和ui蓝图的视图函数，实现蓝图和路由的绑定
# 只有导入后，装饰器才会被执行，路由才会被注册到蓝图中