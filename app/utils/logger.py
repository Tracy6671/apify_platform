import logging
import logging.handlers
import os
import json
from requests.models import Response
from typing import Union

# 确保日志目录存在
def _ensure_log_dir_exists(log_dir: Union[str, os.PathLike[str]]) -> None:
    os.makedirs(log_dir, exist_ok=True)

# 定义日志文件路径
def _join_log_file_path(log_dir: Union[str, os.PathLike[str]], log_name: Union[str, os.PathLike[str]]):
    return os.path.join(log_dir, log_name)

class SystemLogger:
    def __init__(self):
        self.logger = self.setup_system_logger()

    # 初始化系统日志，记录系统运行debug信息
    @staticmethod
    def setup_system_logger(
            log_dir='logs',
            max_bytes=10 * 1024 * 1024,  # 10MB，超过10MB则分割日志文件
            backup_count=5  # 最多保留5个日志文件
    ) -> logging.Logger:  # 系统日志
        _ensure_log_dir_exists(log_dir)  # 创建日志目录，如果不存在则创建
        logger = logging.getLogger('system_logger')
        logger.setLevel(logging.DEBUG)  # 系统日志需详细

        formatter = logging.Formatter(
            fmt='%(asctime)s - %(levelname)s - [%(module)s:%(lineno)d] - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )  # 先设置日志格式，系统日志更关注出问题的模块和具体代码行

        if logger.handlers: return logger  # 如果已经有handler，则不再添加

        # 如果没有handler，则添加控制台handler
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.INFO)  # 控制台只输出INFO级别及以上日志
        console_handler.setFormatter(formatter)  # 设置控制台handler的日志格式
        logger.addHandler(console_handler)  # 添加控制台handler

        # 添加文件handler
        system_log_file_path = _join_log_file_path(log_dir, 'system_logger')
        file_handler = logging.handlers.RotatingFileHandler(
            system_log_file_path,
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding='utf-8'
        )
        file_handler.setLevel(logging.DEBUG)  # 文件日志输出所有级别的日志，可以详细
        file_handler.setFormatter(formatter)  # 设置文件handler的日志格式
        logger.addHandler(file_handler)  # 添加文件handler

        return logger  # 返回一个具有控制台和文件handler的格式化日志logger

    # 向系统日志中添加系统事件信息
    def log_system_event(
            self,
            level: str,
            message: str
    ) -> None:
        level_method = getattr(self.logger, level.lower(), None)  # 动态获得日志级别的方法，将大写转化为小写，返回system_logger.level方法
        if level_method and callable(level_method):  # 如果level_method是存在且可调用的，则调用level_method输出日志信息
            level_method(message)
        else:
            self.logger.error(f'使用了无效的日志级别: {level}， 且无法记录日志信息: {message}')

class BusinessLogger:
    def __init__(self):
        self.logger = self.setup_business_logger()

    # 初始化业务日志，记录用例执行结果的详细信息
    @staticmethod
    def setup_business_logger(
            log_dir='logs',
            max_bytes=10 * 1024 * 1024,  # 10MB
            backup_count=5
    ) -> logging.Logger:  # 业务日志
        _ensure_log_dir_exists(log_dir)  # 创建日志目录，如果不存在则创建
        logger = logging.getLogger('business_logger')
        logger.setLevel(logging.INFO)  # 业务日志无需debug级别

        formatter = logging.Formatter(
            fmt='%(asctime)s - %(levelname)s - [Case:%(case_number)s] - %(message)s)',
            datefmt='%Y-%m-%d %H:%M:%S'
        )  # 先设置日志格式，业务日志更关注用例的执行情况，方便测试人员查看

        if logger.handlers: return logger  # 如果已经有handler，则不再添加

        # 创建文件handler， 业务日志无需在 console 输出
        business_log_file_path = _join_log_file_path(log_dir, 'business_logger')
        file_handler = logging.handlers.RotatingFileHandler(
            business_log_file_path,
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding='utf-8'
        )
        file_handler.setLevel(logging.INFO)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

        return logger  # 返回一个具有文件handler的格式化日志logger

    # 向业务日志中添加用例执行结果信息
    def log_business_test_result(
            self,
            level: str,
            execution_data: dict
    ) -> None:
        level_method = getattr(self.logger, level.lower(), None)  # 动态获得日志级别的方法，将大写转化为小写，返回business_logger.level方法
        case_number = execution_data.get('case_number', 'UNKNOWN')
        extra = {'case_number': case_number}  # 附加信息，传给日志格式化器Formatter里的格式化参数 %(case_number)s
        expected_status = execution_data.get('expected_status', 'UNKNOWN')
        actual_status = execution_data.get('actual_status', 'UNKNOWN')
        actual_result = execution_data.get('actual_result', 'UNKNOWN')
        error_message = execution_data.get('error_message', 'UNKNOWN')
        execution_duration = execution_data.get('execution_duration', 'UNKNOWN')
        message = (
            f"用例执行结果： {actual_result}\n"
            f"期望响应码： {expected_status} | 实际响应码： {actual_status}\n"
            f"错误信息： {error_message} | 用例执行时长： {execution_duration}\n"
        )  # 多行字符串，可以用括号包裹，并用f字符串格式化输出日志信息
        if level_method and callable(level_method):  # 如果level_method是存在且可调用的，则调用level_method输出日志信息
            level_method(msg=message, extra=extra)
        else:
            message = f'使用了无效的日志级别: {level}， 且无法记录用例执行情况'
            self.logger.error(msg=message, extra=extra)

class RequestResponseLogger:
    def __init__(self):
        self.logger = self.setup_request_logger()

    # 初始化请求日志，记录接口请求和响应的详细信息
    @staticmethod
    def setup_request_logger(
            log_dir='logs',
            max_bytes=50 * 1024 * 1024,  # 50MB，请求日志可以更大一些
            backup_count=10  # 最多保留10个文件
    ) -> logging.Logger:  # 请求响应记录日志，更关注接口请求和响应的详细信息
        _ensure_log_dir_exists(log_dir)  # 创建日志目录，如果不存在则创建
        logger = logging.getLogger('request_response_logger')
        logger.setLevel(logging.INFO)  # 请求日志无需debug级别

        formatter = logging.Formatter(
            fmt='%(asctime)s - [Request/Response:%(request_response_name)s]\n%(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )  # 先设置日志格式，请求日志更关注接口的请求情况，message中包含接口请求以及响应的详细信息

        if logger.handlers: return logger  # 如果已经有handler，则不再添加

        # 创建文件handler， 请求日志无需在 console 输出
        request_log_file_path = os.path.join(log_dir, 'request_response_logger')
        file_handler = logging.handlers.RotatingFileHandler(
            request_log_file_path,
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding='utf-8'
        )
        file_handler.setLevel(logging.INFO)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

        return logger  # 返回一个具有文件handler的格式化日志logger

    # 向请求日志中添加接口请求信息
    def log_request_detail(
            self,
            level: str,
            request_data: dict[any]
    ) -> None:
        level_method = getattr(self.logger, level.lower(), None)  # 动态获得日志级别的方法，将大写转化为小写，返回request_logger.level方法
        case_number = request_data.get('case_number', 'UNKNOWN')
        case_name = request_data.get('case_name', 'UNKNOWN')
        extra = {'request_response_name': case_name}
        api_url = request_data.get('api_url', 'UNKNOWN')
        request_params = request_data.get('request_params', 'UNKNOWN')
        if request_params and isinstance(request_params, dict):
            api_url = api_url + '?'
            for key, value in request_params.items():
                api_url = api_url + f'{key}={value}&'
            api_url = api_url[:-1]
        request_method = request_data.get('request_method', 'UNKNOWN')
        headers_data = request_data.get('headers_data', 'UNKNOWN')
        headers_str = ''
        if headers_data and isinstance(headers_data, dict):
            for key, value in headers_data.items():
                headers_str = headers_str + f'{key}: {value}\n'
        data_type = request_data.get('data_type', 'UNKNOWN')
        if not data_type: data_type = 'NULL'
        body_data = request_data.get('body_data', 'UNKNOWN')
        if data_type and data_type == 'json':
            body_data = str(body_data)
        elif data_type and data_type == 'urlencoded':
            data_type = 'x-www-form-urlencoded'
            body_str = ''
            for key, value in body_data.items():
                body_str = body_str + f'{key}={value}&'
            body_data = body_str[:-1]
        message = (
            f"用例编号： \n{case_number}\n"
            f"请求行： \n{request_method} {api_url} HTTP/1.1\n"
            f"请求头： \n{headers_str}\n"
            f"Content-Type： \napplication/{data_type}\n"
            f"请求体： \n{body_data}\n"
        )
        if level_method and callable(level_method):  # 如果level_method是存在且可调用的，则调用level_method输出日志信息
            level_method(msg=message, extra=extra)
        else:
            message = f'使用了无效的日志级别: {level}， 且无法记录请求详情'
            self.logger.error(msg=message, extra=extra)

    # 向请求日志中添加接口响应信息
    def log_response_detail(
            self,
            level: str,
            case_number: str,
            case_name: str,
            response: Response
    ) -> None:
        level_method = getattr(self.logger, level.lower(), None)  # 动态获得日志级别的方法，将大写转化为小写，返回request_logger.level方法
        response_status_code = response.status_code
        response_headers = json.dumps(dict(response.headers), indent=2)
        response_body = response.text
        extra = {'request_response_name': case_name}
        message = (
            f"用例编号： \n{case_number}\n"
            f"响应行： \n{response_status_code}\n"
            f"响应头： \n{response_headers}\n"
            f"响应体： \n{response_body}\n"
        )
        if level_method and callable(level_method):
            level_method(msg=message, extra=extra)
        else:
            message = f'使用了无效的日志级别: {level}， 且无法记录响应详情'
            self.logger.error(msg=message, extra=extra)
