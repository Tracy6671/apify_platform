from openai import OpenAI # 中转转译一般OpenAI SDK兼容
from openai import APIConnectionError, BadRequestError, AuthenticationError,InternalServerError, APITimeoutError
from app.utils import sys_logger
from io import StringIO
from queue import Queue
import threading
import csv
import re
# 已用usage字段测试了中转站对上下文可用

class AIHelp:
    def __init__(self, base_url=None, api_key=None, model=None):
        # 初始化中转路径和代理客户端
        self.base_url = base_url
        self.api_key = api_key
        self.model = model
        self.queue = Queue()
        self.lock = threading.Lock()
        self.failed_cases = list()
        self.client = self._init_client()

    def _init_client(self):
        # 初始化OpenAI SDK
        if self.base_url is None:
            sys_logger.log_system_event("ERROR", "缺乏base_url")
            return None
        elif self.api_key is None:
            sys_logger.log_system_event("ERROR", "缺乏api_key")
            return None
        elif self.model is None:
            sys_logger.log_system_event("ERROR", "缺乏model_name")
            return None
        sys_logger.log_system_event("INFO", "初始化OpenAI SDK成功")
        client = OpenAI(base_url=self.base_url, api_key=self.api_key)
        if not client:
            sys_logger.log_system_event("ERROR", "初始化AI客户端失败")
            return None
        return client

    @staticmethod
    def _with_open_file(file_path):
        # 将文件内容读取为文本字符串
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                return f.read()
        except FileNotFoundError:
            sys_logger.log_system_event("ERROR", "文件不存在")
            return None

    def _generate_test_case(self, prompt, rule, api_doc, retry_count=0):
        # AI生成测试用例，包含健壮性处理
        try:
            while retry_count < 3:  # 重试3次
                if prompt.startswith("#普通对话#"):
                    sys_logger.log_system_event("INFO", "普通对话中")
                    response = self.client.chat.completions.create(
                        model=self.model,  # 选择模型
                        messages=[
                            {
                                "role": "user",
                                "content": f"""
                                    # 任务：
                                    聊天：{prompt}
                                    这里提供的文件内容（如有）：{api_doc}
                                """
                            }
                        ],
                        temperature=1,  # 控制生成的文本的多样性，居中
                        max_tokens=20000,  # 控制生成的文本的长度
                    )
                else:
                    sys_logger.log_system_event("INFO", "生成接口测试用例中")
                    response = self.client.chat.completions.create(
                        model=self.model,  # 选择模型
                        messages=[
                            {
                                "role": "user",
                                "content": f"""
                                    # 任务：
                                    生成接口测试用例，{prompt}
                                    ## 严格按照生成规则：
                                    {rule}
                                    ## 仔细阅读接口文档（如果以下没有提供内容，根据prompt内容生成）：
                                    {api_doc}
                                """
                            }
                        ],
                        temperature=1,  # 控制生成的文本的多样性，居中
                        max_tokens=20000,  # 控制生成的文本的长度
                    )
                    
                if response.choices[0].message.content.strip():
                    content = response.choices[0].message.content.strip()
                    sys_logger.log_system_event("INFO", f"生成测试用例成功：{content}")
                    return content, {"status": 200, "message": "API测试用例生成成功"}
                else:
                    retry_count += 1
                    sys_logger.log_system_event("WARNING", f"生成测试用例失败，生成结果为空，重试{retry_count}次")
            return None, {"status": 400, "message": "生成始终为空，可能存在代理Tokens限制问题"}
        except APITimeoutError:
            sys_logger.log_system_event("ERROR", f"请求超时，请稍后重试，可能是网络拥堵或AI服务器负载过高，当前尝试次数：{retry_count}")
            if retry_count < 3: return self._generate_test_case(prompt, rule, api_doc, retry_count+1)
            else: return None, {"status": 504, "message": "请求超时，请稍后重试，可能是网络拥堵或AI服务器负载过高"}
        except APIConnectionError:
            sys_logger.log_system_event("ERROR", f"API连接失败，请检查网络或Base URL有效性，当前尝试次数：{retry_count}")
            if retry_count < 3: return self._generate_test_case(prompt, rule, api_doc, retry_count+1)
            else: return None, {"status": 500, "message": "API连接失败，请检查网络或Base URL有效性"}
        except BadRequestError:
            sys_logger.log_system_event("ERROR", f"请求参数错误，请检查参数或模型名是否正确，没有重试必要")
            return None, {"status": 400, "message": "请求参数错误，请检查参数或模型名是否正确"}
        except AuthenticationError:
            sys_logger.log_system_event("ERROR", f"认证失败，请检查API Key是否正确，没有重试必要")
            return None, {"status": 401, "message": "认证失败，请检查API Key是否正确"}
        except InternalServerError:
            sys_logger.log_system_event("ERROR", f"AI服务器内部错误，请稍后重试或联系管理员，当前尝试次数：{retry_count}")
            if retry_count < 3: return self._generate_test_case(prompt, rule, api_doc, retry_count+1)
            else: return None, {"status": 500, "message": "AI服务器内部错误，请稍后重试或联系管理员"}
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"生成测试用例失败：{e}，当前尝试次数：{retry_count}")
            if retry_count < 3: return self._generate_test_case(prompt, rule, api_doc, retry_count+1)
            else: return None, {"status": 500, "message": f"未知错误：{e}"}

    def request_ai_response(self, prompt: str, upload_file_content: str):
        # 向AI模型请求响应
        try:
            # 1. 读取rule文件和传入文件
            rule_text = self._with_open_file("rules/testcase_generation_rule.txt")
            if rule_text is None: raise FileNotFoundError("rule文件不存在")
            sys_logger.log_system_event("DEBUG", "读取rule文件成功")

            api_doc_text = upload_file_content # 上传文件可以为空

            # 2. 向AI模型请求响应
            content, message = self._generate_test_case(prompt, rule_text, api_doc_text)

            return content, message
        except FileNotFoundError as e:
            sys_logger.log_system_event("ERROR", f"文件不存在：{e}")
            return None, {"status": 500, "message": "文件不存在"} # 文件不存在，提示用户规则文件损坏
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"请求AI响应失败：{e}")
            return None, {"status": 500, "message": "内部错误"} # 未知错误，提示用户稍后重试

    def _init_clear_queue(self):
        # 初始化清空队列
        while not self.queue.empty():
            self.queue.get()
            self.queue.task_done()
        sys_logger.log_system_event("DEBUG", "任务队列已清空")

    def _background_write_to_db(self):
        # 后台线程，将队列中的测试用例写入数据库
        self.failed_cases.clear() # 清空失败用例列表
        
        # Worker进程中直接创建独立的数据库连接和TestCase实例
        test_case_db = None
        try:
            from app.models.database import Database, TestCase
            
            # 直接使用默认数据库路径，简单直白
            database_path = 'data/test_platform.db'
            sys_logger.log_system_event("DEBUG", f"Worker进程创建独立数据库连接：{database_path}")
            
            # 创建独立的数据库连接和TestCase实例
            sys_logger.log_system_event("DEBUG", "开始创建Database对象")
            db = Database(database_path)
            sys_logger.log_system_event("DEBUG", f"Database对象创建成功：{db}")
            
            sys_logger.log_system_event("DEBUG", "开始创建TestCase对象")
            test_case_db = TestCase(db)
            sys_logger.log_system_event("DEBUG", f"TestCase对象创建成功：{test_case_db}")
            sys_logger.log_system_event("DEBUG", f"TestCase对象类型：{type(test_case_db)}")
            
            sys_logger.log_system_event("DEBUG", "Worker进程成功创建独立的TestCase执行器")
            
            # 验证test_case_db是否创建成功
            if test_case_db is None:
                sys_logger.log_system_event("ERROR", "test_case_db创建后仍为None")
                return
            
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"Worker进程创建数据库连接失败：{e}")
            import traceback
            sys_logger.log_system_event("ERROR", f"详细错误信息：{traceback.format_exc()}")
            return
        
        while not self.queue.empty() or self.lock.locked():
            try:
                test_case = self.queue.get(block=True, timeout=2) # 设置超时时间防止死锁
                self.queue.task_done()
                try:
                    # 再次验证test_case_db不为None
                    if test_case_db is None:
                        raise Exception("test_case_db为None，无法添加测试用例")
                    
                    # 向数据库中添加测试用例
                    last_id = test_case_db.add_test_case(test_case)
                    if last_id: 
                        sys_logger.log_system_event("DEBUG", f"向数据库中添加测试用例成功：{last_id}")
                    else: 
                        raise Exception(f"向数据库中添加测试用例{test_case.get('case_number')}失败")
                except Exception as e:
                    # 若向数据库中添加失败，可能是存在格式问题，直接记录并返回给用户
                    sys_logger.log_system_event("WARNING", f"向数据库中添加测试用例失败：{e}")
                    sys_logger.log_system_event("DEBUG", f"失败的测试用例：{test_case}")
                    self.failed_cases.append(test_case)
            except Exception as e:
                sys_logger.log_system_event("WARNING", f"从队列中获取测试用例失败：{e}，等待元素加入队列")
                continue


    def parse_and_add_to_db(self, content: str):
        # 解析AI生成的CSV格式测试用例并异步写入到数据库
        hash_key = [
            "case_number",
            "case_name",
            "api_url",
            "request_params",
            "request_method",
            "headers_data",
            "data_type",
            "body_data",
            "expected_status",
            "expected_headers",
            "expected_body",
            "preconditions"
        ]

        background_thread = None
        try:
            # 1. 解析CSV格式测试用例
            # 先找到csv内容的开始和结束位置
            csv_content = re.search(r'```csv(.*?)```', content, re.DOTALL) # 这是是非贪婪模式，匹配到第一个```csv```和``````之间的内容，re.DOTALL表示匹配所有字符，包括换行符
            csv_content = csv_content.group(1).strip() if csv_content is not None else None # 取第一个捕获组，刚好去除两个包裹符
            # 再用csv模块解析csv内容
            if csv_content:
                virtual_file = StringIO(csv_content) # 将csv内容转换为虚拟文件对象，放在内存中
                csv_text = csv.reader(virtual_file) # 读取csv文件内容，因为csv只能读取文件，所以需要转换为虚拟文件
                background_thread = threading.Thread(target=self._background_write_to_db) # 启动后台线程
                self._init_clear_queue() # 初始化清空队列
                self.lock.acquire() # 加锁，表示任务开始
                background_thread.start() # 后台线程开始运行
                sys_logger.log_system_event("DEBUG", "队列已启动，开始解析AI生成的测试用例")
                for row in csv_text:
                    if not row: continue # 跳过空行
                    test_case = dict(zip(hash_key, row)) # 按hash_key顺序将csv行内容映射为字典
                    # 处理null值
                    copy_case = test_case.copy()
                    for key in copy_case.keys():
                        if copy_case[key].lower() == "null": test_case[key] = None
                    # 将测试用例加入队列
                    self.queue.put(test_case)
                    sys_logger.log_system_event("DEBUG", f"已加入测试用例队列：{test_case.get('case_number')}")
                self.lock.release() # 解锁，表示任务结束
                background_thread.join() # 等待后台线程结束
                sys_logger.log_system_event("INFO", "测试用例解析完成")
                if self.failed_cases:
                    sys_logger.log_system_event("WARNING", f"存在添加失败的测试用例：{self.failed_cases}")
                    return self.failed_cases, {"status": 206, "message": "向数据库中添加测试用例失败"}
                return [], {"status": 200, "message": "OK"}
            else:
                sys_logger.log_system_event("WARNING", "AI生成的测试用例格式不正确")
                return [], {"status": 400, "message": "AI生成的测试用例格式不正确"}
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"解析AI生成的测试用例失败：{e}")
            if self.lock.locked(): self.lock.release() # 解锁，防止死锁
            if background_thread and background_thread.is_alive(): background_thread.join() # 杀死后台线程
            return [], {"status": 500, "message": "内部错误"} # 未知错误，提示用户稍后重试
