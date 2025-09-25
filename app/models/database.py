import sqlite3
import os
import ast
import json
from app.utils import sys_logger

class Database:
    def __init__(self, database_path='data/test_platform.db'):
        self.database_path = database_path # 默认数据库路径为 data/test_platform.db，如果是测试环境可以修改为 :memory:
        self.init_database() # 调用 init_database 方法初始化数据库

    def init_database(self):
        """初始化数据库，创建表"""
        try:
            sys_logger.log_system_event("INFO", "初始化数据库中......")
            os.makedirs(os.path.dirname(self.database_path), exist_ok=True) # 创建数据库目录，如果目录已存在则忽略
            sys_logger.log_system_event("DEBUG", f"检查数据库目录: {self.database_path}")

            conn = sqlite3.connect(self.database_path) # 连接数据库
            if conn is not None: sys_logger.log_system_event("DEBUG", "数据库连接成功")
            cursor = conn.cursor() # 创建游标，实现数据库操作，类似数组中的指针
            sys_logger.log_system_event("DEBUG", "游标创建成功")

            # 创建测试用例表
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS test_cases (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    case_number TEXT UNIQUE NOT NULL,
                    case_name TEXT NOT NULL,
                    api_url TEXT NOT NULL,
                    request_params TEXT,
                    request_method TEXT NOT NULL,
                    headers_data TEXT,
                    data_type TEXT,
                    body_data TEXT,
                    expected_status TEXT NOT NULL,
                    expected_headers TEXT,
                    expected_body TEXT,
                    preconditions TEXT,
                    created_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
            ''')

            # 创建测试执行记录表
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS test_executions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    case_number TEXT NOT NULL,
                    created_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    actual_status TEXT NOT NULL,
                    actual_result TEXT NOT NULL,
                    error_message TEXT,
                    execution_duration REAL NOT NULL,
                    FOREIGN KEY (case_number) REFERENCES test_cases (case_number)
                    )
            ''')

            # 创建测试报告表
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS test_reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    report_name TEXT UNIQUE NOT NULL,
                    created_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    total_cases INTEGER NOT NULL,
                    passed_cases INTEGER NOT NULL,
                    failed_cases INTEGER NOT NULL,
                    pass_rate TEXT NOT NULL
                    )  
            ''')

            sys_logger.log_system_event("DEBUG", "创建测试用例表、测试执行记录表、测试报告表中......")
            conn.commit() # 提交事务，事务是数据库一组操作的集合，要么全部成功，要么全部失败回滚，不提交事务数据库将不会被修改，只是内存中的数据会被修改
            conn.close()   # 关闭数据库连接，释放资源
            sys_logger.log_system_event(f"INFO", f"数据库初始化完成， 路径为：{self.database_path}")
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"初始化数据库失败，原因：{e}")


    def get_connection(self):
        """获取数据库连接"""
        try:
            return sqlite3.connect(self.database_path)
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"获取数据库连接失败，路径：{self.database_path}, 原因：{e}")
            return None

    def execute_query(self, query, params=None):
        """执行 SQL 查询语句"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            if params:
                cursor.execute(query, params) # 带参数的查询语句，参数用元组传入，query里用?占位符代替参数
            else:
                cursor.execute(query) # 不带参数的查询语句
            result = cursor.fetchall() # 获取查询结果，不用提交事务，返回元组列表
            conn.close()
            return result
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"执行 SQL 查询语句失败，原因：{e}")
            return None

    def execute_insert_update_delete(self, query, params=None):
        """执行 SQL 插入、更新、删除语句"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            if params:
                cursor.execute(query, params) # 带参数的插入、更新、删除语句，参数用元组传入，query里用?占位符代替参数
            else:
                cursor.execute(query) # 不带参数的插入、更新、删除语句
            conn.commit() # 提交事务，增删改需要提交事务才能生效
            last_id = cursor.lastrowid # 获取最后插入的主键ID（只对INSERT语句有效）
            conn.close() # 关闭数据库连接，释放资源
            return last_id
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"执行 SQL 插入、更新、删除语句失败，原因：{e}")
            return None

class TestCase:
    def __init__(self, database_object=None):
        if database_object:
            self.database_object = database_object # 传入数据库对象(比如测试环境时用的对象是:memory:数据库对象)
            sys_logger.log_system_event("INFO", f"初始化测试用例数据库对象成功，路径为：{database_object.database_path}")
        else:
            self.database_object = Database() # 默认使用本地数据库对象
            sys_logger.log_system_event("INFO", "初始化测试用例数据库对象成功，路径为：{self.database_object.database_path}")

    def add_test_case(self, case_data):
        """添加测试用例"""
        query = '''
            INSERT INTO test_cases 
            (case_number, case_name, api_url, request_params, request_method, headers_data, data_type, body_data, expected_status, expected_headers, expected_body, preconditions)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        '''
        params = (
            case_data['case_number'],
            case_data['case_name'],
            case_data['api_url'],
            case_data['request_params'],
            case_data['request_method'],
            case_data['headers_data'],
            case_data['data_type'],
            case_data['body_data'],
            case_data['expected_status'],
            case_data['expected_headers'],
            case_data['expected_body'],
            case_data['preconditions']
        )
        last_id = self.database_object.execute_insert_update_delete(query, params)
        if not last_id:
            sys_logger.log_system_event("ERROR", "测试用例添加失败")
            return None # 如果last_id为None，则表示添加失败
        sys_logger.log_system_event("DEBUG", f"测试用例添加成功，ID为：{last_id}")
        return last_id # 返回新增的主键ID，可以用于判断是否添加成功

    def update_test_case(self, case_data):
        """更新测试用例"""
        query = '''
            UPDATE test_cases 
            SET case_name = ?, api_url = ?, request_params = ?, 
                request_method = ?, headers_data = ?, data_type = ?, 
                body_data = ?, expected_status = ?, expected_headers = ?, 
                expected_body = ?, preconditions = ?, updated_time = CURRENT_TIMESTAMP
            WHERE case_number = ?
        '''
        params = (
            case_data['case_name'],
            case_data['api_url'],
            case_data['request_params'],
            case_data['request_method'],
            case_data['headers_data'],
            case_data['data_type'],
            case_data['body_data'],
            case_data['expected_status'],
            case_data['expected_headers'],
            case_data['expected_body'],
            case_data['preconditions'],
            case_data['case_number'] # WHERE条件
        )
        effected_rows = self.database_object.execute_insert_update_delete(query, params)
        sys_logger.log_system_event("DEBUG", f"测试用例更新成功，被更新对象用例编号为：{case_data['case_number']}")
        return effected_rows # 好像只会返回0

    def delete_test_case(self, case_number):
        """删除测试用例"""
        query = '''
            DELETE FROM test_cases 
            WHERE case_number = ?
        '''
        params = (case_number,)
        deleted_rows = self.database_object.execute_insert_update_delete(query, params)
        if not deleted_rows:
            sys_logger.log_system_event("ERROR", f"测试用例删除失败，用例编号：{case_number}")
            return None # 如果deleted_rows为None，则表示删除失败
        sys_logger.log_system_event("DEBUG", f"测试用例删除成功，被删除对象用例编号为：{case_number}")
        return deleted_rows # 返回受影响的行数, 0表示未删除任何行,可以判断是否删除成功

    def delete_multiple_test_cases(self, case_numbers: list):
        """批量删除测试用例(传入case_numbers列表)"""
        if not case_numbers:
            sys_logger.log_system_event("WARNING", f"测试用例批量删除失败，原因：未传入有效用例编号")
            return 0 # 如果case_numbers为空，则直接返回0,功能涉及多选但未选后点击删除
        # 动态生成占位符参数，方便批量删除
        params = ', '.join(['?' for _ in case_numbers])
        query = f'''
            DELETE FROM test_cases 
            WHERE case_number IN ({params})
        '''
        params = tuple(case_numbers)
        deleted_rows = self.database_object.execute_insert_update_delete(query, params)
        if not deleted_rows:
            sys_logger.log_system_event("ERROR", f"测试用例批量删除失败，用例编号：{case_numbers}")
            return None # 如果deleted_rows为None，则表示删除失败
        sys_logger.log_system_event("DEBUG", f"测试用例批量删除成功，被删除对象用例编号为：{case_numbers}")
        return deleted_rows # 返回受影响的行数, 0表示未删除任何行,可以判断是否删除成功

    def get_test_case_by_number(self, case_number: str) -> dict or None:
        """根据用例编号获取测试用例"""
        query = '''
            SELECT * FROM test_cases
            WHERE case_number = ?
        '''
        params = (case_number,)
        result = self.database_object.execute_query(query, params)
        if not result:
            sys_logger.log_system_event("WARNING", f"测试用例查询失败，原因：未查询到编号为{case_number}的测试用例")
            return [] # 如果查询不到结果，则返回空列表
        result[0] = self._pre_handle_element(case=result[0]) # 预处理元素
        if not result[0]:
            sys_logger.log_system_event("ERROR", f"预处理元素出错，错误元素：{result[0]}")
            return None # 如果预处理出错，则返回None
        res = {
            'id': result[0][0],
            'case_number': result[0][1],
            'case_name': result[0][2],
            'api_url': result[0][3],
            'request_params': result[0][4],
            'request_method': result[0][5],
            'headers_data': result[0][6],
            'data_type': result[0][7],
            'body_data': result[0][8],
            'expected_status': result[0][9],
            'expected_headers': result[0][10],
            'expected_body': result[0][11],
            'preconditions': result[0][12],
            'created_time': result[0][13],
            'updated_time': result[0][14]
        }
        sys_logger.log_system_event("DEBUG", f"测试用例查询成功，用例信息为：\n{res}")
        return res

    def get_batch_test_cases_by_number(self, case_numbers: list) -> list[dict] or None:
        """根据用例编号列表批量获取测试用例"""
        params = ', '.join(['?' for _ in case_numbers])
        query = f'''
            SELECT * FROM test_cases
            WHERE case_number IN ({params})
        '''
        params = tuple(case_numbers)
        result = self.database_object.execute_query(query, params)
        cases = []
        if not result:
            sys_logger.log_system_event("WARNING", f"测试用例查询失败，原因：未查询到编号为{case_numbers}的测试用例")
            return cases  # 如果查询不到结果，则返回空列表
        cases = self._batch_handle_cases(result)
        sys_logger.log_system_event("DEBUG", "测试用例批量查询完成")
        return cases

    def get_all_test_cases(self) -> list[dict]:
        """获取所有测试用例"""
        query = '''
            SELECT * FROM test_cases
            ORDER BY created_time DESC
        '''
        result = self.database_object.execute_query(query)
        cases = []
        if not result:
            sys_logger.log_system_event("WARNING", f"测试用例查询失败，原因：未查询到任何测试用例")
            return cases # 如果查询不到结果，则返回空列表
        cases = self._batch_handle_cases(result)
        sys_logger.log_system_event("DEBUG", "所有测试用例查询完成")
        return cases

    def get_new_test_cases_by_created_time(self, case_number: str) -> list[dict] or None:
        """根据创建时间获取最新测试用例"""
        query = '''
            SELECT * FROM test_cases
            WHERE created_time > (SELECT created_time FROM test_cases WHERE case_number = ?)
        '''
        params = (case_number,)
        result = self.database_object.execute_query(query, params)
        cases = []
        if not result:
            sys_logger.log_system_event("WARNING", f"测试用例查询失败，原因：未查询到最新测试用例")
            return cases # 如果查询不到结果，则返回None
        cases = self._batch_handle_cases(result)
        sys_logger.log_system_event("DEBUG", "最新测试用例查询完成")
        return cases

    @staticmethod
    def _pre_handle_element(case: tuple) -> tuple or None:
        """预处理元素"""
        try:
            ele = [c for c in case]
            ele[4] = ast.literal_eval(ele[4]) if ele[4] is not None and isinstance(ele[4], str) else ele[4]  # 如果请求参数是字典字符串，则转为字典类型
            ele[6] = ast.literal_eval(ele[6]) if ele[6] is not None and isinstance(ele[6], str) else ele[6]  # 如果请求头是字典字符串，则转为字典类型
            if ele[8] is not None and ele[7] == 'json': # 如果请求体是JSON字符串，则转为字典类型
                ele[8] = json.loads(ele[8])
            elif ele[8] is not None and ele[7] == 'urlencoded': # 如果请求体是urlencoded表单数据，则转为字典类型
                ele[8] = ast.literal_eval(ele[8])
            elif ele[8] is None: ele[8] = None # 如果请求体为空，则保持None
            else: ele[8] = ele[8].encode('utf-8') # 如果请求体是其他类型，则转为字节类型
            ele[10] = ast.literal_eval(ele[10]) if ele[10] is not None and isinstance(ele[10], str) else ele[10]  # 如果预期响应头是字典字符串，则转为字典类型
            if ele[11] is not None and 'json' in ele[10].get('Content-Type').lower(): # 如果预期响应体是JSON字符串，则转为JSON格式
                ele[11] = json.loads(ele[11]) # 只支持解析JSON响应，其余保持字符串格式
            ele[11] = json.loads(ele[11]) if ele[11] is not None and isinstance(ele[11], str) else ele[11]  # 如果预期响应体是字符串，则转为字典类型
            return ele
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"预处理元素出错，错误信息：{e}")
            return None # 如果预处理出错，则返回None

    def _batch_handle_cases(self, result: list[tuple]) -> list[dict] or None:
        cases = []
        for row in result:
            row = self._pre_handle_element(case=row)  # 预处理元素
            if not row:
                sys_logger.log_system_event("ERROR", f"预处理元素出错，错误元素：{row}")
                continue  # 如果预处理出错，则跳过该元素
            case = {
                'id': row[0],
                'case_number': row[1],
                'case_name': row[2],
                'api_url': row[3],
                'request_params': row[4],
                'request_method': row[5],
                'headers_data': row[6],
                'data_type': row[7],
                'body_data': row[8],
                'expected_status': row[9],
                'expected_headers': row[10],
                'expected_body': row[11],
                'preconditions': row[12],
                'created_time': row[13],
                'updated_time': row[14]
            }
            cases.append(case)
            sys_logger.log_system_event("DEBUG", f"测试用例查询成功，用例信息为：\n{case}")
        return cases

class TestExecution:
    def __init__(self, database_object=None):
        if database_object:
            self.database_object = database_object # 传入数据库对象(比如测试环境时用的对象是:memory:数据库对象)
            sys_logger.log_system_event("INFO", f"初始化测试执行数据库对象成功，路径为：{database_object.database_path}")
        else:
            self.database_object = Database() # 默认使用本地数据库对象
            sys_logger.log_system_event("INFO", "初始化测试执行数据库对象成功，路径为：{self.database_object.database_path}")

    def add_execution_record(self, execution_data: dict) -> int or None:
        """添加测试执行记录"""
        query = '''
            INSERT INTO test_executions (case_number, actual_status, actual_result, error_message, execution_duration)
            VALUES (?, ?, ?, ?, ?)
        '''
        params = (
            execution_data['case_number'],
            execution_data['actual_status'],
            str(execution_data['actual_result']),
            execution_data['error_message'] if execution_data['error_message'] is not None else None,
            execution_data['execution_duration']
        )
        last_id = self.database_object.execute_insert_update_delete(query, params)
        if not last_id:
            sys_logger.log_system_event("ERROR", f"测试执行记录添加失败，测试执行数据为：\n{execution_data}")
            return None # 如果last_id为None，则表示添加失败
        sys_logger.log_system_event("DEBUG", f"测试执行记录添加成功，ID为：{last_id}")
        return last_id # 返回新增的主键ID，可以用于判断是否添加成功

    def get_execution_single(self, case_number: str) -> list[dict]:
        """获取单个测试执行记录(单个用例可能有多个执行记录)"""
        query = '''
            SELECT c.case_number, c.case_name, e.created_time, e.actual_status, e.actual_result, e.error_message, e.execution_duration
            FROM test_executions as e 
            JOIN test_cases as c ON e.case_number = c.case_number
            WHERE c.case_number = ?
            ORDER BY e.created_time DESC
        '''
        params = (case_number,)
        result = self.database_object.execute_query(query, params)
        executions = []
        if not result:
            sys_logger.log_system_event("ERROR", f"{case_number}测试执行记录查询失败，原因：未查询到任何测试执行记录")
            return executions # 如果查询不到结果，则返回空列表
        executions = self._turn_tuple_to_dict(result)
        sys_logger.log_system_event("DEBUG", f"{case_number}测试执行记录查询成功，执行记录有{len(executions)}条")
        return executions

    def get_execution_batch(self, case_numbers: list) -> list[dict]:
        """批量获取测试执行记录"""
        if not case_numbers:
            sys_logger.log_system_event("WARNING", f"测试执行记录批量查询失败，原因：未传入有效用例编号")
            return []
        params = ', '.join(['?' for _ in case_numbers])
        query = f'''
            SELECT 
                e.case_number, 
                c.case_name, 
                e.created_time, 
                e.actual_status, 
                e.actual_result, 
                e.error_message, 
                e.execution_duration
            FROM test_executions as e 
            JOIN test_cases as c ON e.case_number = c.case_number
            JOIN (
                SELECT case_number, MAX(created_time) as max_time
                FROM test_executions
                WHERE case_number IN ({params})
                GROUP BY case_number
            ) as latest ON e.case_number = latest.case_number AND e.created_time = latest.max_time
            ORDER BY e.case_number ASC
        '''
        params = tuple(case_numbers)
        result = self.database_object.execute_query(query, params)
        executions = []
        if not result:
            sys_logger.log_system_event("ERROR", f"测试执行记录批量查询失败，原因：未查询到编号为{case_numbers}的测试执行记录")
            return executions # 如果查询不到结果，则返回空列表
        executions = self._turn_tuple_to_dict(result)
        sys_logger.log_system_event("DEBUG", "所有测试执行记录查询完成")
        return executions

    def delete_execution_batch(self, case_number: str):
        """批量删除某条测试用例的同时删除该用例的所有测试执行记录"""
        if not case_number:
            sys_logger.log_system_event("WARNING", f"测试执行记录批量删除失败，原因：未传入有效用例编号")
            return 0 # 如果case_number为空，则直接返回0,功能涉及多选但未选后点击删除
        query = '''
            DELETE FROM test_executions
            WHERE case_number = ?
        '''
        params = (case_number,)
        self.database_object.execute_insert_update_delete(query, params)
        sys_logger.log_system_event("DEBUG", f"测试执行记录批量删除成功，用例编号为：{case_number}")
        return 1 # 返回1表示删除成功

    @staticmethod
    def _turn_tuple_to_dict(result: list[tuple]):
        """将查询结果从含元组的列表转换为含字典的列表"""
        executions = []
        for row in result:
            # ====================== FIXED: 解析actual_result字符串为字典，避免dictionary iteration错误 ======================
            actual_result_parsed = row[4]
            if isinstance(row[4], str):
                try:
                    actual_result_parsed = ast.literal_eval(row[4])
                except (ValueError, SyntaxError) as e:
                    sys_logger.log_system_event("WARNING", f"解析actual_result失败，保持字符串格式：{e}")
                    actual_result_parsed = row[4]
            
            execution = {
                'case_number': row[0],
                'case_name': row[1],
                'created_time': row[2],
                'actual_status': row[3],
                'actual_result': actual_result_parsed,  # ====================== FIXED: 使用解析后的字典 ======================
                'error_message': row[5],
                'execution_duration': row[6]
            }
            executions.append(execution)
            sys_logger.log_system_event("DEBUG", f"用例{row[0]}的创建时间为{row[2]}的测试执行记录查询成功，执行记录为：\n{execution}")
        return executions

class TestReport:
    def __init__(self, database_object=None):
        if database_object:
            self.database_object = database_object # 传入数据库对象(比如测试环境时用的对象是:memory:数据库对象)
            sys_logger.log_system_event("INFO", f"初始化测试报告数据库对象成功，路径为：{database_object.database_path}")
        else:
            self.database_object = Database() # 默认使用本地数据库对象
            sys_logger.log_system_event("INFO", f"初始化测试报告数据库对象成功，路径为：{self.database_object.database_path}")

    def add_report(self, report_data: dict):
        """添加测试报告"""
        if not report_data['report_name']:
            sys_logger.log_system_event("WARNING", f"测试报告添加失败，原因：报告名称为空")
            return None # 如果报告名称为空， 则返回None
        query = '''
            INSERT INTO test_reports (report_name, total_cases, passed_cases, failed_cases, pass_rate)
            VALUES (?, ?, ?, ?, ?)
        '''
        params = (
            report_data['report_name'],
            report_data['total_cases'],
            report_data['passed_cases'],
            report_data['failed_cases'],
            report_data['pass_rate']
        )
        last_id = self.database_object.execute_insert_update_delete(query, params)
        if not last_id:
            sys_logger.log_system_event("ERROR", f"测试报告添加失败，测试报告数据为：\n{report_data}")
            return None # 如果last_id为None，则表示添加失败
        sys_logger.log_system_event("DEBUG", f"测试报告添加成功，ID为：{last_id}")
        return last_id # 返回新增的主键ID，可以用于判断是否添加成功

    def get_report_by_name(self, report_name: str) -> dict or None:
        """根据报告名称获取测试报告"""
        if not report_name: return None # 如果报告名称为空， 则返回None
        query = '''
            SELECT * FROM test_reports
            WHERE report_name = ?
        '''
        params = (report_name,)
        result = self.database_object.execute_query(query, params)
        if not result:
            sys_logger.log_system_event("WARNING", f"测试报告查询失败，原因：未查询到名称为{report_name}的测试报告")
            return None # 如果查询不到结果，则返回None
        sys_logger.log_system_event("DEBUG", f"测试报告查询成功，报告信息为：\n{result[0]}")
        return {
            'id': result[0][0],
            'report_name': result[0][1],
            'created_time': result[0][2],
            'total_cases': result[0][3],
            'passed_cases': result[0][4],
            'failed_cases': result[0][5],
            'pass_rate': result[0][6]
        }

    def get_all_reports(self) -> list[dict]:
        """获取所有测试报告"""
        query = '''
            SELECT * FROM test_reports
            ORDER BY created_time DESC
        '''
        params = None
        result = self.database_object.execute_query(query, params)
        reports = []
        if not result:
            sys_logger.log_system_event("WARNING", f"测试报告查询失败，原因：未查询到任何测试报告")
            return reports # 如果查询不到结果，则返回空列表
        for row in result:
            report = {
                'id': row[0],
                'report_name': row[1],
                'created_time': row[2],
                'total_cases': row[3],
                'passed_cases': row[4],
                'failed_cases': row[5],
                'pass_rate': row[6]
            }
            reports.append(report)
            sys_logger.log_system_event("DEBUG", f"测试报告查询成功，报告信息为：\n{report}")
        sys_logger.log_system_event("DEBUG", "所有测试报告查询完成")
        return reports







