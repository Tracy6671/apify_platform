from app import create_app
from app.views import my_redis
from app.utils import sys_logger
from app.utils.ai_help import AIHelp
from time import sleep
import signal
import json
import uuid
import re

signal_exit = False

def handle_exit(signum, frame): # 必选参数，signum是信号的数字，frame是当前栈帧
    # 处理退出信号
    print(f"收到退出信号{signum}, 准备退出...")  # 立即输出到控制台
    sys_logger.log_system_event("INFO", f"收到退出信号{signum}, 准备退出...")
    global signal_exit
    signal_exit = True
    
    try:
        # 尝试断开Redis连接，强制退出阻塞
        my_redis.connection_pool.disconnect()
        print("Redis连接已断开")
    except Exception as e:
        print(f"断开Redis连接时出错: {e}")
    
    print("Worker进程将在1秒内退出...")

def request(task_info: dict, ai: AIHelp):
    # 向AI请求响应
    task_id = task_info.get('task_id')
    prompt = task_info.get('prompt')
    file_content = task_info.get('file_content')
    try:
        content, message = ai.request_ai_response(prompt, file_content)
        if not content:
            sys_logger.log_system_event("WARNING", f"AI请求响应失败，task_id={task_id}, prompt={prompt}")
            my_redis.hset(
                task_id,
                mapping={
                    "success": "False",
                    "content": "",
                    "message": message.get("message"),
                    "status": str(message.get("status"))
                }
            ) # 向AI请求响应失败，返回错误信息
        else:
            # 先将生成内容缓存到redis的files_list列表，返回文件ID和生成内容给前端，当用户点击parse按钮时，再从redis中取出文件内容并解析
            if my_redis.llen("files_id_list") >= 3:  # 限制最大缓存数量为3
                old_file_id = my_redis.rpop("files_id_list")  # 移除最早缓存的数据
                my_redis.delete(old_file_id)  # 删除旧文件缓存
            else:
                old_file_id = ''  # 没有要移除的文件ID
            file_id = str(uuid.uuid4())  # 生成新文件ID
            my_redis.lpush("files_id_list", file_id)  # 缓存文件ID
            my_redis.set(file_id, content)

            my_redis.hset(
                task_id,
                mapping={
                    "success": "True",
                    "content": content,
                    "message": "AI请求响应成功",
                    "status": "200",
                    "id": file_id,
                    "old_file_id": old_file_id,  # 前端需要用到，用于删除旧文件的横幅框
                }
            )# AI请求响应成功，结果存入redis，返回内容和文件ID给给前端，放AI生成内容模态框里给用户预览，同时前端需要添加一个小的横幅框于ai_help页面的主体输入框下方，标题为新文件ID，若点击再次弹出AI生成内容模态框，可以继续点击parse按钮实现解析
            sys_logger.log_system_event("INFO", f"AI请求响应成功，task_id={task_id}")
    except Exception as e:
        my_redis.hset(
            task_id,
            mapping={
                "success": "False",
                "content": "",
                "message": str(e),
                "status": "500"
            }
        ) # 向AI请求响应失败，返回500 Internal Server Error
        sys_logger.log_system_event("ERROR", f"AI请求响应失败，task_id={task_id}, error={e}")

def parse(task_info: dict, ai: AIHelp):
    # 解析AI响应并存入数据库
    task_id = task_info.get('task_id')
    content = task_info.get('content')
    try:
        failed_cases, message = ai.parse_and_add_to_db(content)  # 解析文件内容，生成测试用例，并添加到数据库
        if failed_cases:  # 解析失败的用例列表不为空，说明有用例生成失败，返回失败信息
            my_redis.hset(
                task_id,
                mapping={
                    "success": "True",
                    "message": message.get("message"),
                    "data": json.dumps(failed_cases),  # 前端需要用到，如果有部分用例添加失效，可以复用AI生成内容模态框展示失败用例，以便用户检查修改后自行添加
                    "status": "200"  # 部分用例生成失败
                }
            )
            sys_logger.log_system_event("WARNING", f"AI响应解析存在部分失败用例，task_id={task_id}")
        else:  # 解析失败的用例列表为空，说明可能全部成功，可能出现异常quit
            if message.get("status") == 200:  # 全部成功，返回成功信息
                my_redis.hset(
                    task_id,
                    mapping={
                        "success": "True",
                        "message": message.get("message"),
                        "status": "200"  # 全部成功
                    }
                )
                sys_logger.log_system_event("INFO", f"AI响应解析成功，task_id={task_id}")
            else:  # 有异常发生
                my_redis.hset(
                    task_id,
                    mapping={
                        "success": "False",
                        "message": message.get("message"),
                        "status": str(message.get("status"))  # 有异常发生
                    }
                )
                sys_logger.log_system_event("ERROR", f"AI响应解析失败，task_id={task_id}, error={message.get('message')}")
    except Exception as e:
        my_redis.hset(
            task_id,
            mapping={
                "success": "False",
                "message": str(e),
                "status": "500"  # 解析失败，返回500 Internal Server Error
            }
        )
        sys_logger.log_system_event("ERROR", f"AI响应解析失败，task_id={task_id}, error={e}")

def run_worker(env_class=None):
    signal.signal(signal.SIGINT, handle_exit) # 注册处理进程退出信号的方法，Ctrl+C
    signal.signal(signal.SIGTERM, handle_exit) # 注册处理杀死进程信号的方法，kill pid
    sys_logger.log_system_event("DEBUG", "已注册退出信号处理方法")
    # 这里注册了之后，如果进程收到退出信号，就会调用handle_exit方法，然后设置全局变量signal_exit为True，然后退出循环，退出程序

    app = create_app(env_class=env_class) # worker进程是单独的进程，所以需要重新创建app实例
    sys_logger.log_system_event("DEBUG", "应用实例创建完成")

    print("AI Worker启动成功！按 Ctrl+C 退出")
    print("正在监听任务队列...")
    
    with app.app_context(): # 加载app上下文，复用app配置
        while not signal_exit:
            task_id = None
            info_str = ''
            try:
                # 监听任务队列，获取任务
                result = my_redis.brpop('task_ready_queue', timeout=1) # 设置1秒超时，允许定期检查退出信号
                if result is None:  # 超时，没有任务
                    continue  # 继续循环，检查signal_exit
                _, task_info = result
                if signal_exit:
                    break # 如果收到退出信号，则退出循环，任务不再处理，redis会缓存未完成任务
                info_str = task_info
                # 了解任务类型（请求AI、解析响应），并创建AI实例！！！
                # worker进程是单独的进程，与主进程不共享内存，所以需要重新创建AI实例！！！
                # 这里借助传入的user_id，从redis中获取用户配置信息，实现不同用户的配置隔离！！！
                
                # 确保task_info是字符串格式
                if isinstance(task_info, bytes):
                    task_info = task_info.decode('utf-8')
                
                # 跳过空任务
                if not task_info or task_info.strip() == '':
                    sys_logger.log_system_event("WARNING", "收到空任务，跳过处理")
                    continue
                
                task_info = json.loads(task_info) # 解析任务信息
                task_id = task_info.get('task_id') # 获取任务ID
                user_id = task_info.get('user_id') # 获取用户ID
                sys_logger.log_system_event("DEBUG", f"已获取到任务{task_id}，用户{user_id}，开始处理")
                config_data = my_redis.get(f"ai_config_{user_id}") # 获取用户配置信息
                if not config_data:
                    # 配置不存在，直接标记任务失败
                    sys_logger.log_system_event("WARNING", f"用户{user_id}的AI配置不存在或已过期，请重新配置")
                    my_redis.hset(
                        task_info.get("task_id"),
                        mapping={
                            "success": "False",
                            "message": "用户AI配置不存在或已过期，请重新配置",
                            "status": "400"
                        }
                    )
                    continue # 跳过当前任务，继续监听队列
                config_dict = json.loads(config_data)
                ai = AIHelp(
                    base_url=config_dict.get('base_url'),
                    api_key=config_dict.get('api_key'),
                    model=config_dict.get('model')
                ) # 创建AI实例，传入用户配置信息
                sys_logger.log_system_event("DEBUG", f"已创建AI实例，配置信息：{config_data}")

                try:
                    if task_info.get('task_type') == 'request':
                        request(task_info, ai) # 请求AI
                    elif task_info.get('task_type') == 'parse':
                        parse(task_info, ai) # 解析响应
                    sys_logger.log_system_event("DEBUG", f"已处理任务{task_id}")
                except Exception as e:
                    my_redis.hset(
                        task_id,
                        mapping={
                            "success": "False",
                            "message": str(e),
                            "status": "500"  # 解析失败，返回500 Internal Server Error
                        }
                    )
                    sys_logger.log_system_event("ERROR", f"任务{task_id}处理失败：{e}") # 任务处理失败，记录错误日志
            except Exception as e: # 及时捕获异常避免worker进程退出
                sys_logger.log_system_event("ERROR", f"任务处理失败：{e}") # 任务处理失败，记录错误日志
                if task_id: # 先看看是否有任务ID获取
                    my_redis.hset(
                        task_id,
                        mapping={
                            "success": "False",
                            "message": str(e),
                            "status": "500"  # 解析失败，返回500 Internal Server Error
                        }
                    ) # 向redis中返回任务处理失败信息，否则前端可能一直轮询
                    sys_logger.log_system_event("ERROR", f"任务{task_id}已返回500结果，处理失败：{e}") # 任务处理失败，记录错误日志
                else: # 任务ID未获取到，尝试暴力获取id
                    pattern = r'"task_id"\s*:\s*"([0-9a-f-]{36})"'
                    match = re.search(pattern, info_str)
                    if match:
                        task_id = match.group(1) # 正则匹配任务ID
                        my_redis.hset(
                            task_id,
                            mapping={
                                "success": "False",
                                "message": str(e),
                                "status": "500"  # 解析失败，返回500 Internal Server Error
                            }
                        ) # 向redis中返回任务处理失败信息，否则前端可能一直轮询
                        sys_logger.log_system_event("ERROR", f"任务{task_id}已通过正则匹配返回500结果，处理失败：{e}") # 任务处理失败，记录错误日志
                    else: # 任务ID未获取到，记录错误日志
                        sys_logger.log_system_event("ERROR", f"任务ID未获取到，处理失败：{e}") # 任务处理失败，记录错误日志
                sleep(3) # 任务处理失败，休眠3秒，继续监听任务队列
    
    print("AI Worker已退出")
    sys_logger.log_system_event("INFO", "AI Worker进程正常退出")
