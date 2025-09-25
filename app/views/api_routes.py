from flask import render_template, redirect, url_for, jsonify, request
from app.utils import sys_logger
from app import test_case_db, test_runner, report_generation, test_execution_db
from . import api_bp

def _check_must_fields(data: dict):
    # 检查必填字段
    must_fields = ['case_number', 'case_name', 'api_url', 'request_method', 'expected_status']  # 必填字段
    for field in must_fields:
        if not data.get(field):
            sys_logger.log_system_event("ERROR", f"缺少必填字段：{field}")
            return field
    return None

def _check_case_number_valid(case_number: str):
    # 检查用例编号是否有输入
    if not case_number:
        sys_logger.log_system_event("ERROR", "缺少用例编号参数")
        return {}, 400  # 缺少参数，客户端表单数据错误，返回400 Bad Request
    # 检查用例编号在数据库中是否存在
    test_case = test_case_db.get_test_case_by_number(case_number)  # 返回的是一个字典
    if not test_case:
        sys_logger.log_system_event("ERROR", f"没有找到用例编号为{case_number}的接口测试用例")
        return test_case, 404  # 用例不存在，返回404 Not Found
    return test_case, 200  # 成功，返回200 OK

@api_bp.route('/api_test')
def api_test():
    # 接口测试页面
    test_cases = test_case_db.get_all_test_cases()
    sys_logger.log_system_event("DEBUG", f"获取接口测试用例成功，用例数量：{len(test_cases)}")
    return render_template('api_test.html', test_cases=test_cases)

@api_bp.route('/back_home')
def back_home():
    # 返回首页
    sys_logger.log_system_event("DEBUG", "返回首页")
    return redirect(url_for('home.home'))

@api_bp.route('/api_test/add_test_case', methods=['POST'])
def add_test_case():
    # 新增接口测试用例
    try:
        data = request.get_json() # 获取JSON格式的请求数据
        field = _check_must_fields(data) # 检查必填字段
        if field:
            return jsonify({
                "success": False,
                "message": f"缺少必填字段：{field}"
            }), 400  # 缺少必填字段，客户端表单数据错误，返回400 Bad Request

        result = test_case_db.get_test_case_by_number(data['case_number']) # 检查用例编号是否重复
        if result:
            sys_logger.log_system_event("ERROR", f"新增失败：用例编号{data['case_number']}已存在")
            return jsonify({
                "success": False,
                "message": f"用例编号{data['case_number']}已存在，无法新增"
            }), 409  # 用例编号已存在，返回409 Conflict

        last_id = test_case_db.add_test_case(data) # 新增接口测试用例
        sys_logger.log_system_event("DEBUG", f"新增接口测试用例成功，ID：{last_id}")
        return jsonify({
            "success": True,
            "data": {"case_number": last_id},
            "message": f"新增接口测试用例成功，ID：{last_id}"
        }), 201 # 新增成功，返回201 Created
    except Exception as e:
        sys_logger.log_system_event("ERROR", f"新增接口测试用例失败：{e}")
        return jsonify({
            "success": False,
            "message": "新增接口测试用例失败"
        }), 500 # 服务器内部错误，返回500 Internal Server Error

@api_bp.route('/api_test/refresh_test_cases', methods=['GET'])
def refresh_test_cases():
    # 刷新接口测试用例
    try:
        latest_case_number = request.args.get('case_number') # 获取最新用例编号
        test_cases = test_case_db.get_new_test_cases_by_created_time(latest_case_number)
        if not test_cases:
            sys_logger.log_system_event("DEBUG", "没有新的接口测试用例")
            return jsonify({
                "success": True,
                "data": [],
                "message": "没有新的接口测试用例"
            }), 200 # 没有新的接口测试用例，返回200 OK

        sys_logger.log_system_event("DEBUG", "刷新接口测试用例成功")
        return jsonify({
            "success": True,
            "data": test_cases,
            "message": "刷新接口测试用例成功"
        }), 200 # 刷新成功，返回200 OK
    except Exception as e:
        sys_logger.log_system_event("ERROR", f"刷新接口测试用例失败：{e}")
        return jsonify({
            "success": False,
            "message": "刷新接口测试用例失败"
        }), 500 # 服务器内部错误，返回500 Internal Server Error

@api_bp.route('/api_test/get_test_case', methods=['GET'])
def get_test_case():
    # 获取接口测试用例，用于修改用例弹窗的数据回显
    try:
        case_number = request.args.get('case_number') # 获取用例编号
        test_case, code = _check_case_number_valid(case_number)
        if code == 400:
            return jsonify({
                "success": False,
                "message": "缺少用例编号参数"
            }), 400  # 缺少参数，客户端表单数据错误，返回400 Bad Request
        elif code == 404:
            return jsonify({
                "success": False,
                "message": f"没有找到用例编号为{case_number}的接口测试用例"
            }), 404  # 用例不存在，返回404 Not Found

        return jsonify({
            "success": True,
            "data": [test_case], # 注意这里要返回包含字典的列表，即使是只有一个用例
            "message": f"获取接口测试用例{case_number}成功"
        }), 200 # 获取成功，返回200 OK
    except Exception as e:
        sys_logger.log_system_event("ERROR", f"获取接口测试用例失败：{e}")
        return jsonify({
            "success": False,
            "message": f"获取接口测试用例失败"
        }), 500 # 服务器内部错误，返回500 Internal Server Error

@api_bp.route('/api_test/update_test_case', methods=['POST'])
def update_test_case():
    # 修改接口测试用例
    try:
        data = request.get_json() # 获取JSON格式的请求数据
        field = _check_must_fields(data)  # 检查必填字段
        if field:
            return jsonify({
                "success": False,
                "message": f"缺少必填字段：{field}"
            }), 400  # 缺少必填字段，客户端表单数据错误，返回400 Bad Request

        existing_case = test_case_db.get_test_case_by_number(data['case_number'])
        if not existing_case:
            sys_logger.log_system_event("ERROR", f"修改失败：用例编号{data['case_number']}不存在")
            return jsonify({
                "success": False,
                "message": f"用例编号{data['case_number']}不存在，无法修改"
            }), 404  # 用例不存在，返回404 Not Found

        test_case_db.update_test_case(data) # 修改接口测试用例
        sys_logger.log_system_event("DEBUG", f"修改接口测试用例成功，用例编号：{data['case_number']}")
        return jsonify({
            "success": True,
            "message": f"修改接口测试用例成功，用例编号：{data['case_number']}"
        }), 200 # 修改成功，返回200 OK
    except Exception as e:
        sys_logger.log_system_event("ERROR", f"修改接口测试用例失败：{e}")
        return jsonify({
            "success": False,
            "message": "修改接口测试用例失败"
        }), 500 # 服务器内部错误，返回500 Internal Server Error

@api_bp.route('/api_test/delete_test_case', methods=['DELETE'])
def delete_test_case():
    # 删除接口测试用例
    try:
        case_number = request.args.get('case_number') # 获取用例编号
        test_case, code = _check_case_number_valid(case_number)
        if code == 404:
            return jsonify({
                "success": False,
                "message": f"没有找到用例编号为{case_number}的接口测试用例"
            }), 404  # 用例不存在，返回404 Not Found
        elif code == 400:
            return jsonify({
                "success": False,
                "message": "缺少用例编号参数"
            }), 400  # 缺少参数，客户端表单数据错误，返回400 Bad Request

        test_case_db.delete_test_case(case_number) # 删除接口测试用例
        test_execution_db.delete_execution_batch(case_number) # 同时还要删除该用例的执行结果
        sys_logger.log_system_event("DEBUG", f"删除接口测试用例成功，用例编号：{case_number}")
        return "", 204 # 删除成功，返回204 No Content
    except Exception as e:
        sys_logger.log_system_event("ERROR", f"删除接口测试用例失败：{e}")
        return jsonify({
            "success": False,
            "message": "删除接口测试用例失败"
        }), 500 # 服务器内部错误，返回500 Internal Server Error

@api_bp.route('/api_test/execute_single', methods=['POST']) # 使用POST是因为执行测试用例可能是有“副作用”的，比如修改数据库中的数据，所以不能使用GET方法
def execute_single():
    try:
        data = request.get_json() # 获取JSON格式的请求数据
        case_number = data.get('case_number') # 获取到的数据类型是字符串
        if not case_number:
            sys_logger.log_system_event("ERROR", "缺少用例编号参数")
            return jsonify({
                "success": False,
                "message": "缺少用例编号参数"
            }), 400 # 缺少参数，客户端表单数据错误，返回400 Bad Request

        test_case = test_case_db.get_test_case_by_number(case_number) # 返回的是一个字典
        if not test_case:
            sys_logger.log_system_event("ERROR", f"没有找到用例编号为{case_number}的接口测试用例")
            return jsonify({
                "success": False,
                "message": f"没有找到用例编号为{case_number}的接口测试用例"
            }), 404 # 用例不存在，返回404 Not Found

        execution_data = test_runner.execute_test_case(test_case) # 执行测试用例
        if execution_data.get("actual_status") == "Critical":
            sys_logger.log_system_event("CRITICAL", f"执行接口测试用例{case_number}失败：可能存在数据库问题")
            return jsonify({
                "success": False,
                "message": f"执行接口测试用例{case_number}失败：可能存在数据库问题"
            }), 503 # 服务不可用，返回503 Service Unavailable

        case_numbers = []
        case_numbers.append(case_number)
        report_data, execution_result = report_generation.generate_report(case_numbers) # 生成测试报告，传入的是用例编号列表，以便批量执行时复用
        sys_logger.log_system_event("DEBUG", f"执行接口测试用例{case_number}成功，并生成测试报告{report_data.get('report_name')}")
        return jsonify({
            "success": True,
            "data": {
                "report_data": report_data,
                "execution_result": execution_result
            },
            "message": f"执行接口测试用例{case_number}成功，并生成测试报告{report_data.get('report_name')}"
        }), 200 # 执行成功，返回200 OK
    except Exception as e:
        sys_logger.log_system_event("ERROR", f"执行接口测试用例失败：{e}")
        return jsonify({
            "success": False,
            "message": "执行接口测试用例失败"
        }), 500 # 服务器内部错误，返回500 Internal Server Error

@api_bp.route('/api_test/execute_batch', methods=['POST'])
def execute_batch():
    try:
        data = request.get_json() # 获取JSON格式的请求数据
        case_numbers = data.get('case_numbers') # 获取到的数据类型是列表
        if not case_numbers:
            sys_logger.log_system_event("ERROR", "缺少用例编号参数")
            return jsonify({
                "success": False,
                "message": "缺少用例编号参数"
            }), 400 # 缺少参数，客户端表单数据错误，返回400 Bad Request

        test_cases = test_case_db.get_batch_test_cases_by_number(case_numbers) # 返回的是一个含字典的列表
        if not test_cases:
            sys_logger.log_system_event("ERROR", f"没有找到用例编号为{case_numbers}的接口测试用例")
            return jsonify({
                "success": False,
                "message": f"没有找到用例编号为{case_numbers}的接口测试用例"
            }), 404 # 用例不存在，返回404 Not Found

        test_runner.execute_batch_test_cases(test_cases) # 批量执行测试用例，无返回值
        report_data, execution_result = report_generation.generate_report(case_numbers) # 生成测试报告，传入的是用例编号列表
        sys_logger.log_system_event("DEBUG", f"批量执行接口测试用例{case_numbers}成功，并生成测试报告{report_data.get('report_name')}")
        return jsonify({
            "success": True,
            "data": {
                "report_data": report_data,
                "execution_result": execution_result
            },
            "message": f"批量执行接口测试用例{case_numbers}成功，并生成测试报告{report_data.get('report_name')}"
        }), 200 # 执行成功，返回200 OK
    except Exception as e:
        sys_logger.log_system_event("ERROR", f"批量执行接口测试用例失败：{e}")
        return jsonify({
            "success": False,
            "message": "批量执行接口测试用例失败"
        }), 500 # 服务器内部错误，返回500 Internal Server Error

@api_bp.route('/api_test/get_single_case_result', methods=['GET'])
def get_single_case_result():
    try:
        case_number = request.args.get('case_number') # 获取用例编号
        if not case_number:
            sys_logger.log_system_event("ERROR", "缺少用例编号参数")
            return jsonify({
                "success": False,
                "message": "缺少用例编号参数"
            }), 400 # 缺少参数，客户端表单数据错误，返回400 Bad Request

        execution_data = test_execution_db.get_execution_single(case_number) # 传入的是字符串，返回的是含字典的列表
        if not execution_data:
            sys_logger.log_system_event("ERROR", f"没有找到用例编号为{case_number}的接口测试用例执行结果")
            return jsonify({
                "success": False,
                "message": f"没有找到用例编号为{case_number}的接口测试用例执行结果"
            }), 404 # 用例执行结果不存在，返回404 Not Found

        return jsonify({
            "success": True,
            "data": execution_data, # 注意某用例测试执行详情展示弹窗，前端需要解析这个含字典的列表，可能会有多个执行结果（比如重复执行过的历史记录，同时还便于比较了）
            "message": f"获取接口测试用例{case_number}执行结果成功"
        }), 200 # 获取成功，返回200 OK
    except Exception as e:
        sys_logger.log_system_event("ERROR", f"获取接口测试用例执行结果失败：{e}")
        return jsonify({
            "success": False,
            "message": "获取接口测试用例执行结果失败"
        }), 500 # 服务器内部错误，返回500 Internal Server Error






