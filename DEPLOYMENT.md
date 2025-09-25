# 部署说明文档

## AI Worker 启动方式

针对Redis实现的耗时任务分离操作，提供了多种启动AI Worker的方式：

### 1. 自动启动方式（推荐）

使用修改后的 `run.py` 脚本，会自动启动Flask应用和AI Worker进程：

```bash
python run.py
```

**特点：**
- 一键启动，无需额外操作
- 自动管理AI Worker进程的生命周期
- 支持优雅关闭（Ctrl+C）
- 跨平台兼容（Windows/Linux/macOS）

### 2. 独立启动方式

分别启动Flask应用和AI Worker：

```bash
# 终端1：启动Flask应用
python run.py

# 终端2：启动AI Worker
python worker.py
```

**适用场景：**
- 调试AI Worker功能
- 独立部署AI Worker到其他服务器
- 需要单独监控AI Worker进程

### 3. 进程管理方式

使用进程管理脚本进行高级管理：

```bash
# 启动所有进程
python process_manager.py --mode both

# 只启动Flask应用
python process_manager.py --mode flask

# 只启动AI Worker
python process_manager.py --mode worker

# 监控模式（自动重启异常退出的进程）
python process_manager.py --mode monitor

# 检查进程状态
python process_manager.py --status

# 重启进程
python process_manager.py --restart all
python process_manager.py --restart flask
python process_manager.py --restart worker
```

## 环境配置

设置环境变量来控制运行环境：

```bash
# Linux/macOS
export FLASK_ENV=development
python run.py

# Windows
set FLASK_ENV=development
python run.py

# PowerShell
$env:FLASK_ENV="development"
python run.py
```

支持的环境：
- `development`：开发环境（默认）
- `production`：生产环境
- `testing`：测试环境

## 生产环境部署建议

### 使用 Supervisor（Linux推荐）

1. 安装supervisor：
```bash
sudo apt-get install supervisor
```

2. 创建配置文件 `/etc/supervisor/conf.d/autotest.conf`：
```ini
[program:autotest-flask]
command=/path/to/your/venv/bin/python /path/to/your/project/run.py
directory=/path/to/your/project
user=your_user
autostart=true
autorestart=true
redirect_stderr=true
stdout_logfile=/var/log/autotest-flask.log

[program:autotest-worker]
command=/path/to/your/venv/bin/python /path/to/your/project/worker.py
directory=/path/to/your/project
user=your_user
autostart=true
autorestart=true
redirect_stderr=true
stdout_logfile=/var/log/autotest-worker.log
```

3. 启动服务：
```bash
sudo supervisorctl reread
sudo supervisorctl update
sudo supervisorctl start autotest-flask autotest-worker
```

### 使用 systemd（Linux推荐）

1. 创建服务文件 `/etc/systemd/system/autotest.service`：
```ini
[Unit]
Description=Autotest Application
After=network.target

[Service]
Type=simple
User=your_user
WorkingDirectory=/path/to/your/project
ExecStart=/path/to/your/venv/bin/python run.py
Restart=always
RestartSec=5
Environment=FLASK_ENV=production

[Install]
WantedBy=multi-user.target
```

2. 启动服务：
```bash
sudo systemctl daemon-reload
sudo systemctl enable autotest
sudo systemctl start autotest
```

### 使用 Docker

1. 创建 `Dockerfile`：
```dockerfile
FROM python:3.9-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
EXPOSE 5000

CMD ["python", "run.py"]
```

2. 构建和运行：
```bash
docker build -t autotest .
docker run -d -p 5000:5000 --name autotest-app autotest
```

## 监控和日志

### 进程监控

使用进程管理脚本的监控功能：
```bash
python process_manager.py --mode monitor
```

### 日志查看

应用日志位于 `logs/` 目录：
- `system_logger`：系统日志
- `business_logger`：业务日志
- `request_response_logger`：请求响应日志

### 健康检查

可以通过以下方式检查应用健康状态：

1. HTTP健康检查：
```bash
curl http://127.0.0.1:5000/
```

2. Redis连接检查：
```python
from app.views import my_redis
print(my_redis.ping())
```

3. 进程状态检查：
```bash
python process_manager.py --status
```

## 故障排除

### 常见问题

1. **AI Worker无法启动**
   - 检查Redis连接配置
   - 确认环境变量设置正确
   - 查看系统日志获取详细错误信息

2. **任务队列阻塞**
   - 检查Redis服务状态
   - 重启AI Worker进程
   - 清空任务队列：`redis-cli FLUSHDB`

3. **进程异常退出**
   - 查看日志文件
   - 检查系统资源使用情况
   - 使用监控模式自动重启

### 调试模式

开发环境下可以设置详细日志：
```bash
export FLASK_ENV=development
python run.py
```

这将启用：
- 详细的调试信息
- 自动重载（仅Flask应用）
- 错误堆栈跟踪

## 性能优化

1. **Redis连接池**：已配置连接池，支持高并发
2. **进程隔离**：Flask应用和AI Worker分离，避免相互影响
3. **异步处理**：耗时任务异步处理，提升响应速度
4. **资源管理**：自动清理过期任务和文件缓存

## 安全建议

1. **环境变量**：敏感配置使用环境变量
2. **访问控制**：生产环境限制访问IP
3. **HTTPS**：生产环境使用HTTPS
4. **日志安全**：避免在日志中记录敏感信息
