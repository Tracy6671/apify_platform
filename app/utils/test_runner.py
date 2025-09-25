import ast
import json
import re
import time
import threading
import requests
from requests.adapters import HTTPAdapter
from queue import Queue, Full

from urllib3 import Retry

# ====================== MODIFIED: 移除循环导入，改为延迟导入 ======================
# from app import http_pool, test_execution_db  # 移除这行，避免循环导入
from .resource_pool import ThreadPool
from app.utils import sys_logger, biz_logger, req_res_logger

class TestRunner:
    def __init__(self, max_timeout: int = 30): # 初始化测试执行器，设置最大超时时间
        self.max_timeout = max_timeout
        self.cache_queue = Queue(maxsize=10) # 初始化缓存队列，最大容量为10
        self.background_thread_switched = threading.Event() # 后台线程是否启动
        sys_logger.log_system_event("INFO", f"测试执行器初始化完成，最大超时时间为{max_timeout}秒，缓存队列最大容量为10")

    # ====================== ADDED: 延迟导入辅助函数，解决循环导入问题 ======================
    def _get_app_resources(self):
        """延迟导入app模块的资源，避免循环导入问题"""
        try:
            import app
            return app.http_pool, app.test_execution_db
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"延迟导入app资源失败：{e}")
            return None, None

    # 从HTTP会话池获取session会话，单例执行和批量执行通用
    def _get_session(self, index):  # ====================== MODIFIED: 改为实例方法，使用延迟导入 ======================
        try:
            http_pool, _ = self._get_app_resources()  # ====================== MODIFIED: 延迟获取http_pool ======================
            if http_pool is None:
                raise Exception("http_pool未初始化")
            session, session_lock = http_pool.get_http_session(index)  # 从会话池获取session，会话池有三个会话，避免硬编码
            sys_logger.log_system_event("DEBUG", "从会话池获取session会话成功")
            return session, session_lock, True
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"从会话池获取session会话失败：{e}")
            retry_strategy = Retry(
                total=3,  # 总重试次数上限（避免无限重试）
                connect=3,  # 连接超时（如建立 TCP 连接时超时）重试 3 次
                read=3,  # 读取超时（如连接建立后，获取响应时超时）重试 3 次
                backoff_factor=1  # 重试间隔：1s, 2s, 4s...（指数退避）
            )
            session = requests.Session()  # 创建新的session会话
            adapter = HTTPAdapter(max_retries=retry_strategy)  # 设置重试次数
            session.mount("https://", adapter)
            session.mount("http://", adapter)
            session.headers.update({'User-Agent': 'TestRunner/1.0'})
            session_lock = threading.Lock()  # 创建临时会话锁
            sys_logger.log_system_event("DEBUG", "创建新的临时session会话成功")
            return session, session_lock, False

    # 释放session会话，单例执行和批量执行通用
    def _release_session(self, index, session, session_from_pool):  # ====================== MODIFIED: 改为实例方法 ======================
        try:
            if session_from_pool:
                http_pool, _ = self._get_app_resources()  # ====================== MODIFIED: 延迟获取http_pool ======================
                if http_pool is not None:
                    http_pool.release_http_session(index, session)  # 释放会话还给会话池
                    sys_logger.log_system_event("DEBUG", "释放会话还给会话池成功")
                else:
                    session.close()  # 如果http_pool为None，直接关闭会话
                    sys_logger.log_system_event("WARNING", "http_pool未初始化，直接关闭会话")
            else:
                session.close()  # 关闭会话
                sys_logger.log_system_event("DEBUG", "关闭临时session会话成功")
        except Exception as e:
            session.close() # 强制关闭会话，可能导致会话池缩小，导致创建大量临时会话，内存泄露
            sys_logger.log_system_event("ERROR", f"释放session会话失败：{e}")
            sys_logger.log_system_event("ERROR", "已强制关闭临时session会话，可能导致内存泄露")

    # 解析测试用例前置条件
    def _execute_preconditions(self, preconditions: str, session: requests.Session):
        """
        前置条件支持格式：
        1.login:username=admin,password=123456,url=/api/login;
        2.request:method=GET,url=/api/users,params={'id': 1},headers={"Content-Type": "application/json"},data={"name": "test"};
        """
        try:
            precondition_list = preconditions.split(';')
            for precondition in precondition_list:
                precondition = re.sub(r'^\d+\.', '', precondition.strip())
                if precondition.startswith('login'): # 执行登录前置条件
                    # ====================== FIXED: 修复URL解析问题，使用split(':',1)只分割第一个冒号 ======================
                    precondition = precondition.split(':', 1)[1].strip()
                    sys_logger.log_system_event("DEBUG", f"执行前置条件登录......")
                    session, status = self._execute_preconditions_login(precondition, session)
                    if status is False: raise Exception("执行前置条件登录失败")
                elif precondition.startswith('request'): # 执行请求前置条件
                    precondition = precondition.split(':', 1)[1].strip()
                    sys_logger.log_system_event("DEBUG", f"执行前置条件请求......")
                    session, status = self._execute_preconditions_request(precondition, session)
                    if status is False: raise Exception("执行前置条件请求失败")
            sys_logger.log_system_event("DEBUG", f"前置条件执行完毕")
            return session, True
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"执行前置条件失败：{e}")
            return session, False

    # 执行登录前置条件
    def _execute_preconditions_login(self, precondition: str, session: requests.Session):
        try:
            item_list = precondition.split(',')
            username_items = item_list[0].split('=')
            username_key, username_value = username_items[0].strip(), username_items[1].strip()
            password_items = item_list[1].split('=')
            password_key, password_value = password_items[0].strip(), password_items[1].strip()
            url = item_list[2].split('=')[1].strip()
            session.post(url=url, data={username_key: username_value, password_key: password_value}, timeout=self.max_timeout)
            sys_logger.log_system_event("DEBUG", f"执行前置条件登录成功")
            return session, True
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"执行前置条件登录失败：{e}")
            return session, False

    # 执行请求前置条件
    def _execute_preconditions_request(self, precondition: str, session: requests.Session):
        try:
            item_list = precondition.split(',')
            executor_method = getattr(session, 'get') # 默认使用GET请求
            req_dict = {}
            for item in item_list:
                item = item.strip()
                if item.startswith('method'):
                    try:
                        method = item.split('=')[1].strip()
                        executor_method = getattr(session, method)
                        sys_logger.log_system_event("DEBUG", f"请求前置条件已解析指定请求方法为{method}")
                    except IndexError:
                        sys_logger.log_system_event("WARNING", "请求前置条件中未指定请求方法，使用默认GET请求")
                elif item.startswith('url'):
                    try:
                        url = item.split('=')[1].strip()
                        req_dict['url'] = url
                        sys_logger.log_system_event("DEBUG", f"请求前置条件已解析指定请求URL为{url}")
                    except IndexError:
                        sys_logger.log_system_event("ERROR", "请求前置条件中未指定请求URL，请求前置条件中断")
                        raise ValueError("请求前置条件中未指定请求URL")
                elif item.startswith('params'):
                    try:
                        params = item.split('=')[1].strip()
                        req_dict['params'] = json.loads(params)
                        sys_logger.log_system_event("DEBUG", f"请求前置条件已解析指定请求参数为\n{params}")
                    except IndexError:
                        sys_logger.log_system_event("WARNING", "请求前置条件中未指定请求参数，忽略请求参数")
                elif item.startswith('headers'):
                    try:
                        headers = item.split('=')[1].strip()
                        req_dict['headers'] = json.loads(headers)
                        sys_logger.log_system_event("DEBUG", f"请求前置条件已解析指定请求头为\n{headers}")
                    except IndexError:
                        sys_logger.log_system_event("WARNING", "请求前置条件中未指定请求头，忽略请求头")
                elif item.startswith('data'):
                    try:
                        data = item.split('=')[1].strip()
                        if req_dict.get('headers', None) and req_dict['headers'].get('Content-Type', None):
                            if 'json' in req_dict['headers'].get('Content-Type', '').lower():
                                req_dict['json'] = json.loads(data) # 解析字符串为json
                            elif req_dict['headers']['Content-Type'].endswith('urlencoded'):
                                req_dict['data'] = ast.literal_eval(data) # 解析字符串为字典
                            else: req_dict['data'] = data.encode('utf-8') # 其他类型数据直接以utf-8编码
                    except IndexError:
                        sys_logger.log_system_event("WARNING", "请求前置条件中未指定请求数据，忽略请求数据")
            executor_method(**req_dict, timeout=self.max_timeout)
            return session, True
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"执行前置条件请求失败：{e}")
            return session, False

    # 解析测试用例
    @staticmethod
    def _analyze_test_case(test_case: dict):
        try:
            req_dict = {}
            if test_case.get('api_url'):
                sys_logger.log_system_event("DEBUG", "解析请求URL......")
                req_dict['url'] = test_case.get('api_url')  # 已经是字符串类型
                sys_logger.log_system_event("DEBUG", f"请求URL解析完毕，请求URL为{req_dict['url']}")
            if test_case.get('request_params'):  # 解析参数
                sys_logger.log_system_event("DEBUG", "解析请求参数......")
                req_dict['params'] = test_case['request_params']  # 已经是字典类型
                sys_logger.log_system_event("DEBUG", f"请求参数解析完毕，请求参数为\n{req_dict['params']}")
            if test_case.get('headers_data'):  # 解析头部
                sys_logger.log_system_event("DEBUG", "解析请求头部......")
                req_dict['headers'] = test_case['headers_data']  # 已经是字典类型
                sys_logger.log_system_event("DEBUG", f"请求头部解析完毕，请求头部为\n{req_dict['headers']}")
            if test_case.get('data_type'):  # 解析json请求体
                if test_case.get('data_type') == 'json':
                    sys_logger.log_system_event("DEBUG", "解析json请求体......")
                    req_dict['json'] = test_case.get('body_data')  # 已经是json格式
                    sys_logger.log_system_event("DEBUG", f"json请求体解析完毕，json请求体为\n{req_dict['json']}")
                else:
                    sys_logger.log_system_event("DEBUG", "解析请求体......")
                    req_dict['data'] = test_case.get('body_data')  # 对于表单数据或其他类型数据，已经转换格式
                    sys_logger.log_system_event("DEBUG", f"{test_case.get('data_type')}请求体解析完毕，请求体为\n{req_dict['data']}")

            res_dict = {}
            if test_case.get('expected_status'):  # 解析期望状态码
                sys_logger.log_system_event("DEBUG", "解析期望状态码......")
                res_dict['expected_status'] = test_case.get('expected_status')  # 已经是字符串类型
                sys_logger.log_system_event("DEBUG", f"期望状态码解析完毕，期望状态码为{res_dict['expected_status']}")
            if test_case.get('expected_headers'):  # 解析期望响应头
                sys_logger.log_system_event("DEBUG", "解析期望响应头......")
                res_dict['expected_headers'] = test_case.get('expected_headers')  # 已经是字典类型
                sys_logger.log_system_event("DEBUG", f"期望响应头解析完毕，期望响应头为\n{res_dict['expected_headers']}")
                # 当期望响应头中存在Content-Type时，解析期望响应体
                if test_case.get('expected_headers').get('Content-Type') == 'application/json':  # 解析期望json响应体
                    sys_logger.log_system_event("DEBUG", "解析期望json响应体......")
                    res_dict['expected_body'] = test_case.get('expected_body')  # 已经是json格式
                    sys_logger.log_system_event("DEBUG", f"期望json响应体解析完毕，期望json响应体为\n{res_dict['expected_body']}")
            sys_logger.log_system_event("DEBUG", "测试用例解析完毕")
            return req_dict, res_dict
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"解析测试用例失败：{e}")
            return {}, {}

    # 解析响应内容
    @staticmethod
    def _analyze_response(response: requests.Response):
        res_actual_dict = {}
        try:
            sys_logger.log_system_event("DEBUG", "解析响应内容......")
            res_actual_dict = {
                'status_code': response.status_code,  # 实际响应状态码
                'headers': dict(response.headers),  # 实际响应头转化为字典
            }
            sys_logger.log_system_event("DEBUG", f"状态码和响应头解析完毕，实际响应状态码为{res_actual_dict['status_code']}")
            if res_actual_dict.get('headers', None) and res_actual_dict.get('headers').get('Content-Type', None):
                if 'json' in res_actual_dict.get('headers').get('Content-Type').lower():
                    res_actual_dict['body'] = response.json()  # 实际响应体转化为json
                else:
                    res_actual_dict['body'] = response.text  # 其他类型数据直接以字符串形式保存，不支持断言
                sys_logger.log_system_event("DEBUG", "响应体解析完毕")
            sys_logger.log_system_event("DEBUG", "响应内容解析完毕")
            return res_actual_dict, True
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"解析响应内容失败：{e}")
            return res_actual_dict, False # 解析失败时返回异常前的字典

    # 断言测试结果
    def _assert_test_result(self, res_expected_dict: dict, res_actual_dict: dict):
        sys_logger.log_system_event("DEBUG", "开始断言测试结果......")
        error_message = "" # 初始化错误信息记录
        assert_code = False  # 初始化断言状态码标志
        assert_headers = False  # 初始化断言响应头标志
        assert_body = False  # 初始化断言响应体标志
        # 状态码断言
        try:
            if res_expected_dict.get('expected_status'):
                assert res_actual_dict.get('status_code') == int(res_expected_dict.get('expected_status'))
                sys_logger.log_system_event("INFO", f"状态码断言成功，实际状态码为{res_actual_dict.get('status_code')}，期望状态码为{res_expected_dict.get('expected_status')}")
                error_message += f"SUCCESS---状态码断言成功，实际状态码为{res_actual_dict.get('status_code')}，期望状态码为{res_expected_dict.get('expected_status')}\n"
                assert_code = assert_code or True  # 状态码断言成功，更新断言状态码标志
            else: assert_code = assert_code or True # 状态码断言未指定，默认成功
        except AssertionError:
            sys_logger.log_system_event("INFO", f"状态码断言失败：实际状态码为{res_actual_dict.get('status_code')}，期望状态码为{res_expected_dict.get('expected_status')}")
            error_message += f"FAILED---状态码断言失败：实际状态码为{res_actual_dict.get('status_code')}，期望状态码为{res_expected_dict.get('expected_status')}\n"
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"状态码断言异常：{e}")
            error_message += f"ERROR---状态码断言异常：{e}\n"
        # 响应头断言
        key, value = None, None
        try:
            if res_expected_dict.get('expected_headers'):
                for k, v in res_expected_dict.get('expected_headers').items():
                    key, value = k, v
                    assert k in res_actual_dict.get('headers').keys()
                    assert v in res_actual_dict.get('headers').get(k)
                    sys_logger.log_system_event("INFO", f"响应头断言成功，响应头{key}: {value}存在")
                    error_message += f"SUCCESS---响应头断言成功：响应头{key}: {value}存在\n"
                sys_logger.log_system_event("INFO", "响应头断言成功，所有期望响应头都存在")
                error_message += "SUCCESS---响应头断言成功：所有期望响应头都存在\n"
                assert_headers = assert_headers or True  # 响应头断言成功，更新断言响应头标志
            else: assert_headers = assert_headers or True # 响应头断言未指定，默认成功
        except AssertionError:
            sys_logger.log_system_event("INFO", f"响应头断言失败：响应头{key}: {value}异常")
            error_message += f"FAILED---响应头断言失败：响应头{key}: {value}异常\n"
            try:
                assert key in res_actual_dict.get('headers').keys()
                sys_logger.log_system_event("INFO", f"异常响应头key值检查正常，{key}存在")
                error_message += f"FAILED---异常响应头key值检查正常，{key}存在\n"
            except AssertionError:
                sys_logger.log_system_event("INFO", f"异常响应头key值检查异常，{key}不存在")
                error_message += f"FAILED---异常响应头key值检查异常，{key}不存在\n"
            try:
                assert value in res_actual_dict.get('headers').values()
                sys_logger.log_system_event("INFO", f"异常响应头value值检查正常，{value}存在")
                error_message += f"FAILED---异常响应头value值检查正常，{value}存在\n"
            except AssertionError:
                sys_logger.log_system_event("INFO", f"异常响应头value值检查异常，{value}不存在")
                error_message += f"FAILED---异常响应头value值检查异常，{value}不存在\n"
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"响应头断言异常：{e}")
            error_message += f"ERROR---响应头断言异常：{e}\n"
        # 响应体断言
        try:
            if res_expected_dict.get('expected_body'):
                assert res_actual_dict.get('body')
                sys_logger.log_system_event("INFO", "响应体存在")
                # 仅支持json格式断言
                if res_expected_dict.get('expected_headers').get('Content-Type').endswith('json'):
                    # 先解析预期响应体
                    analysis_result, error_message = self._analyze_expected_json_body(res_expected_dict.get('expected_body'), error_message)
                    # 再调用高级JSON响应断言
                    assert_body, error_message = self._assert_json_body(analysis_result, res_actual_dict.get('body'), error_message)
                else:
                    sys_logger.log_system_event("INFO", "响应体类型不支持断言")
                    error_message += "SUCCESS---响应体断言成功：响应体类型不支持断言，默认成功\n"
                    assert_body = assert_body or True # 响应体断言成功，更新断言响应体标志
            else:
                sys_logger.log_system_event("INFO", "预期响应体不存在，默认成功")
                error_message += "SUCCESS---响应体断言成功：预期响应体不存在，默认成功\n"
                assert_body = assert_body or True # 响应体断言未指定，默认成功
        except AssertionError:
            sys_logger.log_system_event("INFO", "响应体不存在")
            error_message += "FAILED---响应体断言失败：预期响应体存在，但实际响应体不存在\n"
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"响应体断言异常：{e}")
            error_message += f"ERROR---响应体断言异常：{e}\n"
        # 返回断言结果
        return assert_code and assert_headers and assert_body, error_message

    # 高级JSON响应断言
    @staticmethod
    def _assert_json_body(analysis_result, actual_body, error_message):
        try:
            for item in analysis_result:
                to_place = actual_body
                for _ in item[0]:
                    if isinstance(_, str):
                        to_place = to_place.get(_)
                        if to_place is None: raise AssertionError(f"响应体断言失败：预期响应体路径在实际响应体中不存在，不存在字典键{_}")
                    elif isinstance(_, int):
                        if _ >= len(to_place): raise AssertionError(f"响应体断言失败：预期响应体路径在实际响应体中不存在，不存在列表索引{_}")
                        to_place = to_place[_]
                if item[1] == '==':
                    try:
                        assert to_place == item[2]
                        sys_logger.log_system_event("INFO", f"响应体断言成功：预期响应体路径{item[0]}的预期值{item[2]}与实际响应体的实际路径的实际值{to_place}一致")
                        error_message += f"SUCCESS---响应体断言成功：预期响应体路径{item[0]}的预期值{item[2]}与实际响应体的实际路径的实际值{to_place}一致\n"
                    except AssertionError:
                        raise AssertionError(f"响应体断言失败：预期响应体路径{item[0]}的预期值{item[2]}与实际响应体的实际路径的实际值{to_place}不一致")
                elif item[1] == 'in':
                    try:
                        assert item[2] in to_place
                        sys_logger.log_system_event("INFO", f"响应体断言成功：预期响应体路径{item[0]}的值{item[2]}存在于实际响应体的实际路径{to_place}中")
                        error_message += f"SUCCESS---响应体断言成功：预期响应体路径{item[0]}的值{item[2]}存在于实际响应体的实际路径{to_place}中\n"
                    except AssertionError:
                        raise AssertionError(f"响应体断言失败：预期响应体路径{item[0]}的值{item[2]}不存在于实际响应体的实际路径{to_place}中")
                elif item[1] == 'is not None':
                    try:
                        assert to_place is not None
                        sys_logger.log_system_event("INFO", f"响应体断言成功：预期响应体路径{item[0]}的值不为空")
                        error_message += f"SUCCESS---响应体断言成功：预期响应体路径{item[0]}的值不为空\n"
                    except AssertionError:
                        raise AssertionError(f"响应体断言失败：预期响应体路径{item[0]}的值为空")
                elif item[1] == '>':
                    try:
                        assert to_place > item[2]
                        sys_logger.log_system_event("INFO", f"响应体断言成功：预期响应体路径{item[0]}的实际值{to_place}大于{item[2]}")
                        error_message += f"SUCCESS---响应体断言成功：预期响应体路径{item[0]}的实际值{to_place}大于{item[2]}\n"
                    except AssertionError:
                        raise AssertionError(f"响应体断言失败：预期响应体路径{item[0]}的实际值{to_place}不大于{item[2]}")
                elif item[1] == '<':
                    try:
                        assert to_place < item[2]
                        sys_logger.log_system_event("INFO", f"响应体断言成功：预期响应体路径{item[0]}的实际值{to_place}小于{item[2]}")
                        error_message += f"SUCCESS---响应体断言成功：预期响应体路径{item[0]}的实际值{to_place}小于{item[2]}\n"
                    except AssertionError:
                        raise AssertionError(f"响应体断言失败：预期响应体路径{item[0]}的实际值{to_place}不小于{item[2]}")
                elif item[1] == 'isinstance':
                    type_map = {
                        "bool": bool,
                        "int": int,
                        "float": float,
                        "str": str,
                        "list": list,
                        "dict": dict
                    }
                    try:
                        assert isinstance(to_place, type_map[item[2]])
                        sys_logger.log_system_event("INFO", f"响应体断言成功：预期响应体路径{item[0]}的实际值{to_place}类型为{item[2]}")
                        error_message += f"SUCCESS---响应体断言成功：预期响应体路径{item[0]}的实际值{to_place}类型为{item[2]}\n"
                    except AssertionError:
                        raise AssertionError(f"响应体断言失败：预期响应体路径{item[0]}的实际值{to_place}类型不为{item[2]}")
                elif item[1] == 're.search':
                    try:
                        assert re.search(to_place, item[2])
                        sys_logger.log_system_event("INFO", f"响应体断言成功：预期响应体路径{item[0]}的实际值{to_place}匹配正则表达式{item[2]}")
                        error_message += f"SUCCESS---响应体断言成功：预期响应体路径{item[0]}的实际值{to_place}匹配正则表达式{item[2]}\n"
                    except AssertionError:
                        raise AssertionError(f"响应体断言失败：预期响应体路径{item[0]}的实际值{to_place}不匹配正则表达式{item[2]}")
                sys_logger.log_system_event("INFO", "响应体断言成功：预期响应体与实际响应体的实际路径验证一致")
                error_message += "SUCCESS---响应体断言成功：预期响应体与实际响应体的实际路径验证一致\n"
            return True, error_message
        except AssertionError as ae:
            sys_logger.log_system_event("INFO", ae)
            error_message += f"FAILED---{ae}\n"
            return False, error_message
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"响应体断言异常：{e}")
            error_message += f"ERROR---响应体断言异常：{e}\n"
            return False, error_message

    # 高级JSON预期响应解析：
    @staticmethod
    def _analyze_expected_json_body(expected_body, error_message):
        """
        1. 先明确预期响应基本结构：list[dict]，若不符合，抛出无法解析的异常
        2. 遍历预期响应列表的每个字典，每个字典需包含3个键值对（双引号）：
            {
                "path": "字段路径",
                "rule": "校验规则",
                "value": "期望值"
            }
        3. 明确path格式：
            a. .data[2].name 表示最外层是字典结构，取data键对应列表内的第3个字典的name键对应的值
            b. [2].data.members[1] 表示最外层是列表结构，取列表内的第3个字典的data键对应字典的members键对应列表内的第2个字典的name键对应的值
        4. 明确rule格式：
            a. $eq 表示完全相同
            b. $contains 表示包含子内容
            c. $exists 表示存在该字段，不关心value值
            d. $gt 表示大于value值，value为int或float
            e. $lt 表示小于value值，value为int或float
            f. $type 表示类型匹配，value为python类型
            g. $regex 表示正则匹配，value为正则表达式
        """
        try:
            # 1. 先明确预期响应基本结构：list[dict]
            if isinstance(expected_body, list) and all(isinstance(item, dict) for item in expected_body):
                sys_logger.log_system_event("DEBUG", "预期响应基本结构正确")
            else: raise TypeError
        except TypeError:
            sys_logger.log_system_event("ERROR", "预期响应格式错误，必须为list[dict]")
            error_message += "FAILED---响应体断言失败：预期响应格式错误，必须为list[dict]\n"
            return [], error_message
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"响应体断言异常，预期响应解析异常：{e}")
            error_message += f"ERROR---响应体断言异常，预期响应解析异常：{e}\n"
            return [], error_message

        try:
            # 2. 遍历预期响应列表的每个字典，每个字典需包含3个键值对
            analysis_result = []
            for item in expected_body:
                if not all(key in item for key in ['path', 'rule', 'value']): raise KeyError
                sys_logger.log_system_event("DEBUG", "逐条检查预期响应元素字典格式正确")
                try:
                    # 3. 明确path格式
                    if not item['path']: raise ValueError
                    ptr = 0
                    path_list = []
                    while ptr < len(item['path']):
                        if item['path'][ptr] == '[':
                            tmp = ptr
                            # ====================== FIXED: 统一指针操作逻辑，避免重复增加 ======================
                            while ptr < len(item['path']):
                                ptr += 1
                                if ptr >= len(item['path']) or item['path'][ptr] == ']': break
                            try:
                                index = int(item['path'][tmp+1:ptr])
                                path_list.append(index)
                            except ValueError or TypeError:
                                sys_logger.log_system_event("ERROR", "预期响应格式错误，path中存在非法索引")
                                error_message += "FAILED---响应体断言失败：预期响应格式错误，path中存在非法索引\n"
                                return [], error_message
                            # ====================== FIXED: 添加continue避免外层循环再次增加ptr ======================
                            continue
                        if item['path'][ptr] == '.':
                            tmp = ptr
                            # ====================== FIXED: 移除重复的ptr增加操作，避免指针错误 ======================
                            while ptr < len(item['path']):
                                ptr += 1
                                if ptr >= len(item['path']) or item['path'][ptr] in ('.', '['): break
                            if ptr >= len(item['path']): path_list.append(item['path'][tmp+1:])
                            else: path_list.append(item['path'][tmp+1:ptr])
                            # ====================== FIXED: 避免在这里再次增加ptr，因为外层循环会处理 ======================
                            continue
                        ptr += 1
                    sys_logger.log_system_event("DEBUG", f"预期响应元素{item['path']}的path{path_list}解析完毕")
                except ValueError:
                    sys_logger.log_system_event("ERROR", "预期响应格式错误，path不能为空")
                    error_message += "FAILED---响应体断言失败：预期响应格式错误，path不能为空\n"
                    return [], error_message
                except Exception as e:
                    sys_logger.log_system_event("ERROR", f"响应体断言异常，预期响应解析异常：{e}")
                    error_message += f"ERROR---响应体断言异常，预期响应解析异常：{e}\n"
                    return [], error_message
                try:
                    # 4. 明确rule格式
                    if item['rule'].startswith('$eq'): rule_str = '=='
                    elif item['rule'].startswith('$contains'): rule_str = 'in'
                    elif item['rule'].startswith('$exists'): rule_str = 'is not None'
                    elif item['rule'].startswith('$gt'): rule_str = '>'
                    elif item['rule'].startswith('$lt'): rule_str = '<'
                    elif item['rule'].startswith('$type'): rule_str = 'isinstance'
                    elif item['rule'].startswith('$regex'): rule_str = 're.search'
                    else: raise ValueError
                    sys_logger.log_system_event("DEBUG", f"预期响应元素{item['path']}的校验规则{item['rule']}解析完毕")
                except ValueError:
                    sys_logger.log_system_event("ERROR", f"预期响应格式错误，rule{item['rule']}不属于预期规则")
                    error_message += f"FAILED---响应体断言失败：预期响应格式错误，rule{item['rule']}不属于预期规则\n"
                    return [], error_message
                except Exception as e:
                    sys_logger.log_system_event("ERROR", f"响应体断言异常，预期响应解析异常：{e}")
                    error_message += f"ERROR---响应体断言异常，预期响应解析异常：{e}\n"
                    return [], error_message
                # 5. 不需要解析value值
                analysis_result.append((path_list, rule_str, item['value']))
            # 6. 预期响应解析完毕
            sys_logger.log_system_event("DEBUG", f"预期响应解析完毕")
            return analysis_result, error_message
        except KeyError:
            sys_logger.log_system_event("ERROR", "预期响应格式错误，每个字典需包含3个键值对")
            error_message += "FAILED---响应体断言失败：预期响应格式错误，每个字典需包含3个键值对\n"
            return [], error_message
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"响应体断言异常，预期响应解析异常：{e}")
            error_message += f"ERROR---响应体断言异常，预期响应解析异常：{e}\n"
            return [], error_message

    # 执行单条测试用例
    def execute_test_case(self, test_case: dict, thread_index: int=0):
        # 1.获取会话资源和会话锁，并加锁
        sys_logger.log_system_event("INFO", f"开始执行测试用例：{test_case.get('case_number')}")
        session, session_lock, session_from_pool = self._get_session(thread_index)  # 获取session会话，单例执行时默认获取0号会话
        session_lock.acquire()  # 对绑定的会话加锁
        start_time = time.time() # 记录测试用例开始时间
        error_message = ""  # 错误信息，用于记录测试用例执行过程中的错误信息
        execution_data = {}  # 测试用例执行结果数据
        try:
            # 2.解析是否有前置条件，并执行前置条件
            if test_case.get('preconditions'):
                sys_logger.log_system_event("DEBUG", "执行前置条件......")
                session,status = self._execute_preconditions(test_case['preconditions'], session)
                if status is False: raise Exception("执行前置条件失败")
                else: sys_logger.log_system_event("DEBUG", "执行前置条件成功")
            # 3.解析测试用例请求内容和期望响应内容
            sys_logger.log_system_event("DEBUG", "解析测试用例请求内容和期望响应内容......")
            executor_method = getattr(session, test_case.get('request_method').lower(), session.get)
            req_dict, res_dict = self._analyze_test_case(test_case)
            if not req_dict: raise Exception("测试用例请求参数解析失败")
            if not res_dict: raise Exception("测试用例响应参数解析失败")
            # 4.执行测试用例
            sys_logger.log_system_event("DEBUG", "执行测试用例......")
            req_log_dict = {
                "request_method": test_case.get('request_method'),
                "case_number": test_case.get('case_number'),
                "case_name": test_case.get('case_name'),
                "api_url": test_case.get('api_url'),
                "request_params": test_case.get('request_params'),
                "headers_data": test_case.get('headers_data'),
                "data_type": test_case.get('data_type'),
                "body_data": test_case.get('body_data')
            }
            req_res_logger.log_request_detail("INFO", req_log_dict)
            response = executor_method(**req_dict, timeout=self.max_timeout)
            req_res_logger.log_response_detail("INFO", test_case.get('case_number'), test_case.get('case_name'), response)
            # 5.解析测试用例响应内容
            sys_logger.log_system_event("DEBUG", "解析测试用例响应内容......")
            res_actual_dict, status = self._analyze_response(response)
            if status is False: sys_logger.log_system_event("ERROR", "测试用例响应内容解析失败，仅对已有数据进行断言")
            # 6.断言测试结果
            sys_logger.log_system_event("DEBUG", "断言测试结果......")
            actual_status, error_message = self._assert_test_result(res_dict, res_actual_dict)
            actual_status = "True" if actual_status else "False"
            execution_duration = round(time.time() - start_time, 3)
            sys_logger.log_system_event("INFO", f"测试用例执行完成， 编号：{test_case.get('case_number')}, 结果：{actual_status}, 耗时：{execution_duration}秒")
            execution_data = {
                "case_number": test_case.get('case_number'),
                "actual_status": actual_status,
                "actual_result": res_actual_dict,
                "error_message": error_message,
                "execution_duration": execution_duration
            }
            # 7.向数据库写入测试执行条目(单例时执行，批量复用时不直接写入，而是由后台写入线程写入数据库)
            if thread_index == 0:
                _, test_execution_db = self._get_app_resources()  # ====================== MODIFIED: 延迟获取test_execution_db ======================
                if test_execution_db is not None:
                    test_execution = test_execution_db
                    sys_logger.log_system_event("DEBUG", "已实例化测试执行条目对象，向数据库写入测试执行条目......")
                    try:
                        test_execution.add_execution_record(execution_data)
                        sys_logger.log_system_event("DEBUG", "测试执行条目写入数据库成功")
                    except Exception as e:
                        sys_logger.log_system_event("ERROR", f"测试执行条目写入数据库失败：{e}")
                        error_message += f"ERROR---测试执行条目写入数据库失败：{e}\n"
                        raise Exception(f"测试执行条目写入数据库失败：{e}")
                else:
                    sys_logger.log_system_event("WARNING", "test_execution_db未初始化，跳过数据库写入")
            biz_logger.log_business_test_result("INFO", execution_data)  # ====================== FIXED: 修正方法名 ======================
        except Exception as e:
            execution_data = {
                "case_number": test_case.get('case_number'),
                "actual_status": "Error From Execute Failed",
                "actual_result": "UNKNOWN",
                "error_message": error_message,
                "execution_duration": round(time.time() - start_time, 3)
            }
            biz_logger.log_business_test_result("ERROR", execution_data)  # ====================== FIXED: 修正方法名 ======================
            sys_logger.log_system_event("ERROR", f"执行测试用例{test_case.get('case_number')}失败：{e}")
            if thread_index == 0:
                _, test_execution_db = self._get_app_resources()  # ====================== MODIFIED: 延迟获取test_execution_db ======================
                if test_execution_db is not None:
                    test_execution = test_execution_db
                    sys_logger.log_system_event("DEBUG", "已实例化测试执行条目对象，向数据库写入已异常的测试执行条目......")
                    try:
                        test_execution.add_execution_record(execution_data)
                        sys_logger.log_system_event("DEBUG", "已异常的测试执行条目写入数据库成功")
                    except Exception as e:
                        sys_logger.log_system_event("ERROR", f"已异常的测试执行条目写入数据库失败：{e}")
                        error_message += f"ERROR---已异常的测试执行条目写入数据库失败：{e}\n"
                        execution_data = {
                            "case_number": test_case.get('case_number'),
                            "actual_status": "Critical",
                            "actual_result": "UNKNOWN",
                            "error_message": error_message,
                            "execution_duration": round(time.time() - start_time, 3)
                        } # 已异常的测试执行条目写入数据库再次失败，将状态置为严重错误，可能是数据库自身异常等
                else:
                    sys_logger.log_system_event("WARNING", "test_execution_db未初始化，跳过异常数据库写入")
        finally:
            # 8.解锁并释放会话资源
            if session_lock and session_lock.locked(): session_lock.release()  # 会话锁存在且状态为锁定，释放会话锁
            self._release_session(index=thread_index, session=session, session_from_pool=session_from_pool)  # 释放会话资源
            sys_logger.log_system_event("INFO", f"测试用例{test_case.get('case_number')}执行结束，已释放会话资源")
            if thread_index == 0:
                http_pool, _ = self._get_app_resources()  # ====================== MODIFIED: 延迟获取http_pool ======================
                if http_pool is not None:
                    http_pool.clear_thread_session_map()  # 如果是单例执行，需要清除线程会话映射
                    sys_logger.log_system_event("INFO", "已清除线程会话映射")
                else:
                    sys_logger.log_system_event("WARNING", "http_pool未初始化，跳过清除线程会话映射")
            sys_logger.log_system_event("INFO", f"测试用例{test_case.get('case_number')}执行结束，大约耗时：{round(time.time() - start_time, 3)}秒")
            return execution_data  # 批量执行时，返回执行结果数据

    # 初始化清除缓存队列
    def _init_cache_queue(self):
        while not self.cache_queue.empty():
            self.cache_queue.get() # 清除缓存队列
            self.cache_queue.task_done() # 标记缓存队列任务完成
        sys_logger.log_system_event("INFO", "已清除缓存队列")

    # 线程回调函数
    def _thread_callback(self, future):
        result = future.result()  # 返回结果字典
        try:
            self.cache_queue.put(result, timeout=3) # 向缓存队列中添加结果字典
            sys_logger.log_system_event("INFO", f"已向缓存队列中添加结果字典，线程id：{threading.get_ident()}")
        except Full:
            sys_logger.log_system_event("WARNING", "缓存队列已满，无法添加结果，正在等待...")
            while self.cache_queue.full(): time.sleep(0.1) # 等待缓存队列有空位
            self.cache_queue.put(result) # 再次尝试向缓存队列中添加结果字典
            sys_logger.log_system_event("INFO", f"已向缓存队列中添加结果字典，线程id：{threading.get_ident()}")
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"线程回调函数异常：{e}")

    # 从缓存队列中获取结果并后台写入数据库
    def _background_write_to_db(self):
        retry_count = 0  # 重试次数
        while not self.background_thread_switched.is_set() or not self.cache_queue.empty():
            if not self.cache_queue.empty():
                result = self.cache_queue.get()  # 从缓存队列中获取结果字典
                self.cache_queue.task_done()  # 标记缓存队列任务完成
                try:
                    _, test_execution_db = self._get_app_resources()  # ====================== MODIFIED: 延迟获取test_execution_db ======================
                    if test_execution_db is not None:
                        test_execution = test_execution_db
                        sys_logger.log_system_event("INFO", "已实例化测试执行条目对象，向数据库写入测试执行条目......")
                        last_id = test_execution.add_execution_record(result)  # 向数据库写入测试执行条目
                        if last_id: sys_logger.log_system_event("INFO", f"测试执行条目{result.get('case_number')}写入数据库成功，线程id：{threading.get_ident()}")
                        else: raise Exception("测试执行条目写入数据库失败")
                    else:
                        raise Exception("test_execution_db未初始化")
                except Exception as e:
                    if retry_count > 3: # 重试3次后仍然失败，写入空结果
                        self.cache_queue.put({
                            "case_number": result.get('case_number'),
                            "actual_status": "Error From Retry",
                            "actual_result": "UNKNOWN",
                            "error_message": result.get("error_message") + f"测试执行条目写入数据库失败：{e}",
                            "execution_duration": 0
                        })
                    sys_logger.log_system_event("ERROR", f"测试执行条目{result.get('case_number')}写入数据库失败，线程id：{threading.get_ident()}，{e}")
                    self.cache_queue.put(result) # 向结果队列的尾部重新添加结果字典
                    sys_logger.log_system_event("WARNING", "已向结果队列的尾部重新添加结果字典，等待下次写入")
                    retry_count += 1
            else: time.sleep(0.5) # 缓存队列为空，休眠500ms

    # 批量执行测试用例的线程函数
    def _execute_batch_threads(self, test_case: dict):
        sys_logger.log_system_event("INFO", f"开始执行测试用例：{test_case.get('case_number')}")
        thread_index = threading.get_ident() # 获取当前线程的标识符
        execution_data = self.execute_test_case(test_case=test_case, thread_index=thread_index)  # 执行测试用例
        return execution_data  # 返回执行结果数据

    # 批量执行测试用例
    def execute_batch_test_cases(self, test_cases: list[dict]):
        # 1. 初始化线程池，创建3个线程
        try:
            thread_pool = ThreadPool()
            sys_logger.log_system_event("INFO", "已创建线程池，线程数为3")
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"创建线程池失败：{e}")
            return
        # 2. 初始化清除缓存队列
        try:
            self._init_cache_queue()
        except Exception as e:
            self.cache_queue = Queue(maxsize=10)  # 缓存队列初始化失败，创建新的缓存队列
            sys_logger.log_system_event("WARNING", f"缓存队列初始化失败，已创建新的缓存队列：{e}")
        # 3. 提交所有测试任务到线程池并注册回调函数
        try:
            futures = []
            for test_case in test_cases:
                try:
                    future = thread_pool.submit_test_task(self._execute_batch_threads, test_case=test_case)
                    sys_logger.log_system_event("DEBUG", f"已提交测试任务{test_case.get('case_number')}到线程池")
                except Exception as e:
                    sys_logger.log_system_event("ERROR", f"提交测试任务{test_case.get('case_number')}到线程池失败：{e}")
                    return
                try:
                    future.add_done_callback(self._thread_callback)
                    sys_logger.log_system_event("DEBUG", f"已为用例{test_case.get('case_number')}注册回调函数")
                except Exception as e:
                    sys_logger.log_system_event("ERROR", f"为用例{test_case.get('case_number')}注册回调函数失败：{e}")
                    self.cache_queue.put(future.result()) # 阻塞主线程，等待该测试用例执行完成，向结果队列中添加结果字典
                    sys_logger.log_system_event("WARNING", "已阻塞主线程，等待当前测试用例执行完成，向结果队列中添加所有结果字典")
                futures.append(future)
            sys_logger.log_system_event("INFO", "已提交所有测试任务到线程池")
            sys_logger.log_system_event("INFO", "已为所有句柄注册回调函数")
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"提交测试任务到线程池失败：{e}")
            return
        # 4. 初始化一个后台写入线程执行从缓存队列中获取结果并写入数据库操作
        try:
            background_write_thread = threading.Thread(target=self._background_write_to_db)
            background_write_thread.start()
            sys_logger.log_system_event("INFO", f"已创建并启动后台写入线程，线程id：{background_write_thread.ident}")
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"创建后台写入线程失败：{e}")
            return
        # 5. 等待所有测试用例执行完成，显式关闭线程池
        try:
            thread_pool.executor.shutdown(wait=True) # 等待所有测试用例执行完成
            sys_logger.log_system_event("INFO", "所有测试用例执行完成，已显式关闭线程池")
            self.background_thread_switched.set()  # 后台写入线程开关关闭
            background_write_thread.join()  # 等待后台写入线程结束
            sys_logger.log_system_event("INFO", "后台写入线程已结束")
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"关闭线程池或后台写入线程失败：{e}")
            time.sleep(10) # 等待10秒，强制结束主线程，关闭线程池和后台写入线程
            sys_logger.log_system_event("WARNING", "已等待10秒，强制结束主线程，关闭线程池和后台写入线程")
            thread_pool.executor.shutdown(wait=False) # 强制关闭线程池
            sys_logger.log_system_event("WARNING", "已强制关闭线程池")
            background_write_thread.join()
            sys_logger.log_system_event("INFO", "后台写入线程已结束")
        finally:
            # 最终一定要执行：清除HTTP会话池与线程的绑定关系
            http_pool, _ = self._get_app_resources()  # ====================== MODIFIED: 延迟获取http_pool ======================
            self.background_thread_switched.clear() # 后台写入线程开关清除
            if http_pool is not None:
                http_pool.clear_thread_session_map()
                sys_logger.log_system_event("INFO", "已清除所有线程会话映射")
            else:
                sys_logger.log_system_event("WARNING", "http_pool未初始化，跳过清除所有线程会话映射")
            sys_logger.log_system_event("INFO", "测试用例批量执行完成")