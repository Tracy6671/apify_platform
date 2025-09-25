from flask import render_template, request, jsonify, session
from . import ai_bp, my_redis
from app.utils.ai_help import AIHelp
import uuid
import json

@ai_bp.route('/ai_help', methods=['GET'])
def ai_help():
    # 加载ai帮助页面，事件触发源：用户点击跳转ai帮助页面的按钮（home页面的2个AIhelp按钮，api_test的页面的AIHelp按钮）
    return render_template('ai_help.html')

@ai_bp.route('/ai_help/config_ai', methods=['POST'])
def config_ai():
    # 加载ai配置，事件触发源：用户在ai_help页面的config模态框里点击verify按钮，提交配置信息
    config_data = request.get_json() # 需注意前后端数据一致性，前端传来的参数名需与后端一致（"base_url", "api_key", "model"）
    # 非空校验
    for k, v in config_data.items():
        if not v:
            return jsonify({
                "success": False,
                "message": f"参数{k}不能为空"
            }), 400 # 缺少必填参数，返回400 Bad Request

    # 初始化客户端资源
    ai = AIHelp(**config_data)
    if not ai.client:
        return jsonify({
            "success": False,
            "message": "AI初始化配置失败，可能是内部错误"
        }), 500 # AI配置错误，返回500 Internal Server Error

    # 对于多用户，每个用户有唯一的Flask session，所以ai实例需要绑定到session，以便在不同用户间隔离
    # 缓存热点数据，将字典转为JSON字符串缓存到redis
    # 获取当前用户的session ID，如果没有则生成一个
    if 'user_id' not in session:
        session['user_id'] = str(uuid.uuid4())
    user_id = session['user_id']
    my_redis.set(f"ai_config_{user_id}", json.dumps(config_data)) # 缓存用户配置信息到redis
    return jsonify({
        "success": True,
        "message": "AI配置成功，已缓存热点数据"
    }), 201 # AI配置成功，返回201 Created

@ai_bp.route('/ai_help/prepare_config', methods=['GET'])
def prepare_config():
    # 加载config模态框，事件触发源：用户在ai_help页面点击Config Key and Choose Model按钮，主要用于用户先前已填config信息的数据回显
    # 获取当前用户的session ID，如果没有则生成一个
    if 'user_id' not in session:
        session['user_id'] = str(uuid.uuid4())
    user_id = session['user_id']
    config_data = my_redis.get(f"ai_config_{user_id}") # 读取专属热点数据
    if not config_data: # 热点数据不存在，说明用户未配置ai，返回空配置
        return jsonify({
            "success": True,
            "message": "无配置数据，暂无回显",
            "data": {
                "base_url": "",
                "api_key": "",
                "model": ""
            }
        }), 200 # 返回空配置，用户可能是第一次配置，没有热点数据缓存，返回200 OK
    else: # 热点数据存在，返回配置信息
        return jsonify({
            "success": True,
            "message": "已有配置数据，回显",
            "data": json.loads(config_data) # 热点数据是字符串，需转换为字典
        }), 200 # 返回配置信息，返回200 OK

@ai_bp.route('/ai_help/request_ai_response', methods=['POST'])
def request_ai_response():
    # 向AI请求响应，事件触发源：用户在ai_help页面的主体输入框里点击Send按钮，提交请求信息（含有prompt和上传文件）
    prompt = request.form.get('prompt', '') # 获取用户输入的prompt，从表单中获取，注意表单名需与前端一致
    file = request.files.get('upload_file') # 获取用户上传的文件，注意文件名需与前端一致
    
    # 获取当前用户的session ID，如果没有则生成一个
    if 'user_id' not in session:
        session['user_id'] = str(uuid.uuid4())
    user_id = session['user_id']

    # 非空校验，prompt和文件不能同时为空
    if not prompt and not file:
        if not prompt:
            msg = "请输入prompt"
        else:
            msg = "请上传文本文件"
        return jsonify({
            "success": False,
            "message": msg
        }), 400 # 缺少必填参数，返回400 Bad Request

    # 处理上传文件，检查文件类型
    allowed_extensions = {'txt'}
    if file and file.filename.split('.')[-1] not in allowed_extensions:
        return jsonify({
            "success": False,
            "message": "不支持的文件类型，请上传txt文件"
        }), 400 # 不支持的文件类型，返回400 Bad Request

    # 读取文件内容并解码
    if file:
        file_content = file.read().decode('utf-8')
    else:
        file_content = ""

    # 确认当前user_id存在redis缓存的ai配置信息
    if not my_redis.exists(f"ai_config_{user_id}"): # 用户未配置ai，返回错误信息
        return jsonify({
            "success": False,
            "message": "AI未配置，请先配置AI"
        }), 400 # 缺少必填参数，返回400 Bad Request
    else:
        # 提交请求AI任务到Redis队列
        try:
            # 构建task信息
            task_id = str(uuid.uuid4()) # 生成任务ID
            task_info = {
                "task_id": task_id,
                "task_type": "request",
                "prompt": prompt,
                "file_content": file_content,
                "user_id": user_id,
            }
            my_redis.lpush("task_ready_queue", json.dumps(task_info)) # 将任务信息放入Redis队列

            # 构建结果信息初始化
            my_redis.hset(
                task_id,
                mapping={
                    "success": "False", # 任务是否成功，False表示可能失败或可能正在处理
                    "content": "", # AI生成文本字符串内容
                    "message": "生成中", # 任务信息日志
                    "status": "202", # 任务状态码，202 Accepted，当前端轮询时遇到202，需继续保持轮询，直到任务完成或失败
                    "id": "", # 生成的内容文件ID，前端点击回显时需要用来到redis中取出文件内容
                    "old_file_id": "" # 旧文件ID，当存在时说明当前缓存的文件数已经达到3，需删除前端的旧文件横幅框的渲染，并添加新文件横幅框
                }
            )
            my_redis.expire(task_id, 60*60*24) # 设置任务结果缓存过期时间为1天
            # 主线程直接返回202 Accepted，由前端轮询任务状态，直到任务完成或失败
            return jsonify({
                "success": True,
                "message": "AI请求响应成功，请稍后查看结果",
                "data": {
                    "task_id": task_id # 前端需要用到，用于前端轮询任务状态
                }
            }), 202 # AI请求响应成功，请稍后查看结果，返回202 Accepted

        except Exception as e:
            return jsonify({
                "success": False,
                "message": str(e)
            }), 500 # 向AI请求响应失败，返回500 Internal Server Error

@ai_bp.route('/ai_help/parse_and_add_to_db', methods=['POST'])
def parse_and_add_to_db():
    # 解析并添加到数据库，事件触发源：用户在ai_help页面的预览AI生成内容的模态框里点击Parse按钮，提交解析请求(如果是点击cancel按钮，则关闭模态框，不做任何操作)
    data = request.get_json() # 需注意前后端数据一致性，前端传来的参数名需与后端一致（"id"），且传回来的JSON数据只需要id参数，内容会去redis中取出
    # 获取当前用户的session ID，如果没有则生成一个
    if 'user_id' not in session:
        session['user_id'] = str(uuid.uuid4())
    user_id = session['user_id']
    if not data:
        return jsonify({
            "success": False,
            "message": "未传输请求数据"
        }), 400 # 缺少必填参数，返回400 Bad Request

    file_id = data.get('id') # 获取需要解析的文件ID
    if not file_id: # 文件ID不存在，一般使用接口工具时会出现不携带文件ID的情况，返回错误信息
        return jsonify({
            "success": False,
            "message": "未传输文件ID"
        }), 400 # 缺少必填参数，返回400 Bad Request

    content = my_redis.get(file_id) # 从redis中读取缓存文件内容
    if not content:
        return jsonify({
            "success": False,
            "message": "文件内容不存在"
        }), 404 # 文件内容不存在，返回404 Not Found

    # 当前user_id存在redis缓存的ai配置信息
    if not my_redis.exists(f"ai_config_{user_id}"):  # 用户未配置ai，返回错误信息
        return jsonify({
            "success": False,
            "message": "AI未配置，请先配置AI"
        }), 400  # 缺少必填参数，返回400 Bad Request

    # 将解析任务提交到Redis队列
    try:
        # 构建task信息
        task_id = str(uuid.uuid4())  # 生成任务ID
        task_info = {
            "task_id": task_id,
            "task_type": "parse",
            "content": content,
            "user_id": user_id
        }
        my_redis.lpush("task_ready_queue", json.dumps(task_info))  # 将任务信息放入Redis队列

        # 构建结果信息初始化
        my_redis.hset(
            task_id,
            mapping={
                "success": "False",  # 任务是否成功，False表示可能失败可能正在处理
                "message": "解析中",  # 任务信息日志
                "data": json.dumps([]),  # 解析结果数据，前端需要用到，用于显示部分添加数据库失败的测试用例
                "status": "202",  # 任务状态码，202 Accepted，当前端轮询时遇到202，需继续保持轮询，直到任务完成或失败
            }
        )
        my_redis.expire(task_id, 60*60*24)  # 设置任务结果缓存过期时间为1天
        # 主线程直接返回202 Accepted，由前端轮询任务状态，直到任务完成或失败
        return jsonify({
            "success": True,
            "message": "解析请求成功，请稍后查看结果",
            "data": {
                "task_id": task_id  # 前端需要用到，用于前端轮询任务状态
            }
        }), 202  # 解析请求成功，请稍后查看结果，返回202 Accepted
    except Exception as e:
        return jsonify({
            "success": False,
            "message": str(e)
        }), 500 # 解析失败，返回500 Internal Server Error

@ai_bp.route('/ai_help/preview_file', methods=['GET'])
def preview_file():
    # 预览文件内容，事件触发源：ai_help页面的主体输入框下方的横幅框（最多3个）点击，前端传回文件ID，会从redis中读缓存回显文件内容，并显示在AI生成内容模态框里给用户预览
    file_id = request.args.get('id') # 获取需要回显的文件ID
    if not file_id: # 文件ID不存在，一般使用接口工具时会出现不携带文件ID的情况，返回错误信息
        return jsonify({
            "success": False,
            "message": "未传输文件ID"
        }), 400 # 缺少必填参数，返回400 Bad Request
    elif file_id and not my_redis.exists(file_id): # redis缓存里并不存在该文件ID，是前端未及时删除横幅框导致的数据错位，返回错误信息
        return jsonify({
            "success": False,
            "message": "文件ID不存在"
        }), 404 # 文件ID不存在，返回404 Not Found
    else:
        content = my_redis.get(file_id) # 从redis中读取缓存文件内容
        return jsonify({
            "success": True,
            "message": "文件内容回显成功",
            "data": {
                "id": file_id,
                "content": content # 前端需要用到，用于显示文件内容，content是文本字符串
            }
        }), 200 # 文件内容回显成功，返回200 OK

@ai_bp.route('/ai_help/get_user_files', methods=['GET'])
def get_user_files():
    # 获取当前用户的文件列表，事件触发源：页面加载时恢复文件横幅
    try:
        # 获取files_id_list中的所有文件ID，lrange获取redis里列表的值
        file_ids = my_redis.lrange("files_id_list", 0, -1)
        
        # 过滤掉不存在的文件
        valid_file_ids = []
        for file_id in file_ids:
            if my_redis.exists(file_id):
                valid_file_ids.append(file_id)
            else:
                # 清理无效的文件ID
                my_redis.lrem("files_id_list", 1, file_id) # lrem方法：lrem(key, count, value)，key要操作的列表的键名，count要删除的元素数量(0表示删除所有匹配的元素,正负表示删除的方向)，value要删除的元素值
        
        return jsonify({
            "success": True,
            "message": f"获取到{len(valid_file_ids)}个文件",
            "data": valid_file_ids
        }), 200
        
    except Exception as e:
        return jsonify({
            "success": False,
            "message": str(e)
        }), 500

@ai_bp.route('/ai_help/get_task_result', methods=['GET'])
def get_task_result():
    # 获取任务结果，事件触发源：前端轮询任务状态，轮询间隔时间由前端决定，轮询时遇到202，需继续保持轮询，直到任务完成或失败
    task_id = request.args.get('task_id') # 获取需要获取结果的任务ID
    if not task_id: # 任务ID不存在，一般使用接口工具时会出现不携带任务ID的情况，返回错误信息
        return jsonify({
            "success": False,
            "message": "未传输任务ID"
        }), 400 # 缺少必填参数，返回400 Bad Request，前端收到400，会停止轮询抛出提示信息

    if not my_redis.exists(task_id):
        return jsonify({
            "success": False,
            "message": "任务ID不存在或已过期"
        }), 404 # 任务ID不存在，返回404 Not Found，前端收到404，会停止轮询抛出提示信息

    task_result = my_redis.hgetall(task_id) # 从redis中读取任务结果，使用hgetall获取所有字段，hget只能获取单个字段
    if not task_result:
        return jsonify({
            "success": False,
            "message": "任务结果不存在或已过期"
        }), 404 # 任务结果不存在，返回404 Not Found，前端收到404，会停止轮询抛出提示信息

    # 任务结果存在，先区分任务类型，并根据任务类型返回结果信息，即使是失败或处理中或已完成的任务，前端也需要知道任务是否成功，以及任务结果数据
    data = None # 任务结果的数据部分，对于解析任务结果是列表，对于生成内容任务结果是字典
    task_type = None # 任务类型，request表示请求AI生成内容任务，parse表示解析AI生成内容并添加到数据库的任务

    if "data" in task_result.keys():
        data = json.loads(task_result.get("data")) # 对应的是AI生成内容解析任务的结果数据，结果是列表
        task_type = "parse"
    elif "content" in task_result.keys(): # 对应的是AI请求响应任务的结果数据，结果是文本字符串
        data = {
            "content": task_result["content"], # AI生成文本字符串内容
            "id": task_result.get("id"), # 生成的内容文件ID，前端点击回显时需要用来到redis中取出文件内容
            "old_file_id": task_result.get("old_file_id") # 旧文件ID，当不为空字符串时说明当前缓存的文件数已经达到3，需删除前端的旧文件横幅框的渲染，并添加新文件横幅框
        }
        task_type = "request"

    success = True if task_result.get("success") == "True" else False # 因为redis缓存的任务结果是字符串，所以需要转换为布尔值
    status = int(task_result.get("status")) # 因为redis缓存的任务状态码是字符串，所以需要转换为整数
    return jsonify({
        "success": success,
        "message": task_result.get('message'),
        "data": data,
        "type": task_type # 前端需要用到，让前端轮询结果后能快速区分这是请求AI生成内容的任务还是解析AI生成内容的任务
    }), status # 如果前端收到202，则继续轮询，直到任务完成或失败，否则直接返回任务结果