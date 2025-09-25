from requests.adapters import HTTPAdapter
from concurrent.futures import ThreadPoolExecutor # 导入线程池，可以简化并发请求操作
from concurrent.futures import Future
from dbutils.persistent_db import PersistentDB # 导入持久化数据库模块
from urllib3 import Retry

from . import sys_logger
import threading
import requests
import sqlite3

class HTTPSessionPool:
    def __init__(self):
        self.http_pool = {} # 资源池字典，用于存放HTTP会话
        self.http_pool_lock = {} # HTTP会话资源池锁
        self.idle_pool = [] # 空闲资源池列表，用于存放空闲的HTTP会话
        self.hash_map = {} # 资源池哈希表，用于存放资源池中session资源与线程ID的映射关系
        self._init_http_session_pool() # 初始化HTTP会话池

    # 创建HTTP会话，并设置重试策略，挂载适配器
    @staticmethod
    def _create_http_session() -> requests.Session or None:
        try:
            retry_strategy = Retry(
                total=3,  # 总重试次数上限（避免无限重试）
                connect=3,  # 连接超时（如建立 TCP 连接时超时）重试 3 次
                read=3,  # 读取超时（如连接建立后，获取响应时超时）重试 3 次
                backoff_factor=1  # 重试间隔：1s, 2s, 4s...（指数退避）
            )
            session = requests.Session()  # 创建一个HTTP会话
            adapter = HTTPAdapter(max_retries=retry_strategy)  # 设置会话每次请求失败后最大重试次数
            session.mount('http://', adapter)  # 挂载适配器
            session.mount('https://', adapter)  # 挂载适配器
            session.headers.update({'User-Agent': 'TestRunner/1.0'})  # 设置默认的User-Agent
            return session
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"创建HTTP会话失败：{e}")
            return None

    # 初始化HTTP会话池
    def _init_http_session_pool(self, max_workers=3):
        try:
            for i in range(max_workers):
                session = self._create_http_session() # 创建一个HTTP会话
                self.http_pool[f'session_{i}'] = session # 将会话添加到资源池中
                self.http_pool_lock[f'session_{i}'] = threading.Lock() # 为每个HTTP会话创建一个锁
                sys_logger.log_system_event("INFO", f"成功初始化HTTP会话：session_{i}，并加锁")
                self.idle_pool.append(f'session_{i}') # 将会话添加到空闲资源池中
                sys_logger.log_system_event("INFO", f"成功添加HTTP会话：session_{i}到空闲资源池")
            sys_logger.log_system_event("INFO", f"成功初始化HTTP会话池并挂载适配器，成功设置重试策略，最大容量：{max_workers}")
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"初始化HTTP会话池失败：{e}")

    # 获取HTTP会话资源
    def get_http_session(self, thread_index: int) -> (requests.Session or None, threading.Lock or None):
        # 由于线程数量和HTTP会话数量是一一对应的，因此可以通过哈希表将线程索引映射到HTTP会话资源池中的session
        # 但是现在要抛弃先前的轮询分配策略，以防哈希冲突
        try:
            if thread_index in self.hash_map: # 如果线程索引已经存在于哈希表中，则直接复用对应的HTTP会话
                session_key = self.hash_map[thread_index]
                session = self.http_pool[session_key]
                lock = self.http_pool_lock[session_key]
                sys_logger.log_system_event("INFO", f"成功复用线程{thread_index}对应的HTTP会话：{session_key}")
                return session, lock # 返回会话和锁
            # 如果线程索引不存在于哈希表中，则分配一个空闲的HTTP会话给线程
            if not self.idle_pool: # 如果空闲资源池为空，很可能是在批量执行时有其他批量执行请求，抛出内存泄露异常
                sys_logger.log_system_event("ERROR", f"线程{thread_index}对应的HTTP会话不存在，且资源池已满，请检查是否存在内存泄露")
                raise IndexError("可能存在内存泄露，也可能是任务执行过多")
            session_key = self.idle_pool.pop() # 弹出一个空闲的HTTP会话
            session = self.http_pool.get(session_key)
            self.hash_map[thread_index] = session_key # 将线程索引和HTTP会话资源池中的session绑定
            if not session: # 如果会话不存在，则重新初始化一个临时会话
                session = self._create_http_session() # 创建一个HTTP会话
                self.http_pool[f'session_temp_{thread_index}'] = session
                self.http_pool_lock[f'session_temp_{thread_index}'] = threading.Lock()
                lock = self.http_pool_lock[f'session_temp_{thread_index}']
                sys_logger.log_system_event("WARNING", f"会话池中不存在线程{thread_index}对应的HTTP会话，已创建临时会话：session_temp_{thread_index}")
                return session, lock # 返回临时会话和锁
            else:
                lock = self.http_pool_lock[session_key]
                sys_logger.log_system_event("INFO", f"成功获取线程{thread_index}对应的HTTP会话：{session_key}")
                return session, lock # 返回会话和锁
        except IndexError:
            sys_logger.log_system_event("ERROR", f"线程{thread_index}对应的HTTP会话不存在，且资源池已满，请检查是否存在内存泄露")
            session = self._create_http_session()  # 创建一个HTTP会话
            self.http_pool[f'session_temp_{thread_index}'] = session
            self.http_pool_lock[f'session_temp_{thread_index}'] = threading.Lock()
            lock = self.http_pool_lock[f'session_temp_{thread_index}']
            sys_logger.log_system_event("WARNING", f"会话池中不存在线程{thread_index}对应的HTTP会话，已创建临时会话：session_temp_{thread_index}")
            return session, lock  # 返回临时会话和锁
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"获取线程{thread_index}对应的HTTP会话失败：{e}")
            return None, None # 返回空会话和空锁

    # 释放HTTP会话资源
    def release_http_session(self, thread_index: int, session: requests.Session or None) -> None:
        # 由于线程数量和HTTP会话数量是一一对应的，因此可以通过线程索引释放对应的HTTP会话
        if not session: return # 如果会话不存在，则直接返回
        try:
            if thread_index in self.hash_map:
                session.cookies.clear() # 清除会话中的cookies
                session.headers.clear() # 清除会话中的headers
                session.headers.update({'User-Agent': 'TestRunner/1.0'}) # 重新设置默认的User-Agent
                sys_logger.log_system_event("INFO", f"成功释放线程{thread_index}对应的HTTP会话")
            elif f'session_temp_{thread_index}' in self.http_pool: # 如果这是临时会话，则将其从资源池中删除
                del self.http_pool[f'session_temp_{thread_index}']  # 删除临时会话
                del self.http_pool_lock[f'session_temp_{thread_index}']  # 删除临时会话锁
                session.close() # 删除临时会话
                sys_logger.log_system_event("WARNING", f"删除线程{thread_index}对应的临时HTTP会话：session_temp_{thread_index}")
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"释放归还线程{thread_index}对应的HTTP会话失败：{e}")

    # 当线程回收后，彻底清除线程与HTTP会话的绑定关系
    def clear_thread_session_map(self) -> None:
        for thread_index in list(self.hash_map.keys()): # 严重问题已修复： 不能在遍历字典的过程中修改字典，因此需要先获取快照
            session_key = self.hash_map[thread_index]
            del self.hash_map[thread_index] # 删除线程索引与HTTP会话资源池中的session的映射关系
            self.idle_pool.append(session_key) # 将HTTP会话资源添加到空闲资源池中
            sys_logger.log_system_event("INFO", f"成功清除线程{thread_index}与HTTP会话资源池中的session的映射关系")
        sys_logger.log_system_event("INFO", f"成功清除所有线程与HTTP会话资源池中的session的映射关系")

class ThreadPool:
    def __init__(self):
        self.executor = ThreadPoolExecutor(max_workers=3) # 线程池最大容量为3，线程池执行器
        sys_logger.log_system_event("INFO", f"成功初始化线程池，最大容量：3")

    # 提交测试任务
    def submit_test_task(self, task_func, *args, **kwargs) -> Future or None: # *args, **kwargs 用于接收任务函数的位置参数和关键字参数(可一个也没有，也可以一个或多个)
        try:
            future = self.executor.submit(task_func, *args, **kwargs)
            sys_logger.log_system_event("DEBUG", f"成功提交测试任务：{task_func.__name__}")
            return future
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"提交测试任务失败：{e}")
            return None

class DatabasePool:
    def __init__(self):
        self.db_pool = PersistentDB(
            creator=sqlite3,  # 使用sqlite3作为数据库引擎
            maxusage=None,  # 连接池中连接的最大复用次数，None表示无限制
            setsession=[],  # 开始会话前执行的命令列表
            failures=3,  # 连接失败后的最大重试次数，None表示无限制
            ping=1,  # 总是验证数据库连接是否有效
            database='data/test_platform.db',  # 数据库文件路径
            check_same_thread=False # 设为False,允许连接被其他线程使用，配合连接池实现线程间复用
        )
        self._connections = set() # 数据库连接集合，用于回收连接

    # 获取数据库连接，并将池内资源和线程绑定
    def get_db_connection(self) -> sqlite3.Connection or None:
        try:
            conn = self.db_pool.connection()
            self._connections.add(conn) # 将连接添加到集合中，以便回收时关闭连接
            sys_logger.log_system_event("INFO", f"成功获取数据库连接，连接池大小：{len(self._connections)}")
            return conn
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"获取数据库连接失败：{e}\n连接池大小：{len(self._connections)}")
            return None

    # 关闭整个数据库连接池，一般可以在批量执行完测试用例后调用
    # 理论上可以不调用此方法，因为连接是与线程的生命周期绑定的，当线程结束时，连接会自动被回收
    # 但是如果遇到线程未捕获的异常而崩溃时，可能会出现悬空连接，因此还是建议调用此方法
    def close_db_pool(self) -> None:
        size = len(self._connections)
        for conn in self._connections:
            try:
                conn.close() # 关闭连接
                size -= 1
                sys_logger.log_system_event("INFO", f"成功关闭一个数据库连接，连接池大小：{size}")
            except Exception as e:
                sys_logger.log_system_event("ERROR", f"关闭数据库连接失败：{e}")
        self._connections.clear() # 清空集合
        sys_logger.log_system_event("INFO", f"成功关闭旧数据库连接池")