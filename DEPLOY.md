# 服务器部署指南

## 环境要求

- Linux x86_64 服务器
- Python 3.8+
- Node.js 16+
- 小红书登录 token

## 1. 准备 Linux 二进制文件

将以下文件上传到服务器：
- `xiaohongshu-mcp-linux-amd64`
- `xiaohongshu-login-linux-amd64`

## 2. 本地 Mac 登录（获取 token）

在本地 Mac 上运行登录，获取 token 文件：

```bash
cd /path/to/project
node mcp_server.js --login
```

扫描二维码完成登录。登录成功后，token 文件会保存在项目目录。

常见的 token 文件名：
- `cookies.json`
- `token.json`
- `session.json`

## 3. 上传文件到服务器

```bash
# 上传项目文件
scp -r /path/to/project user@server:/path/

# 或使用 rsync 增量同步
rsync -avz --exclude='data/*.db' \
  --exclude='.git' \
  --exclude='__pycache__' \
  /path/to/project/ user@server:/path/to/project/
```

## 4. 服务器上启动服务

SSH 连接到服务器：

```bash
ssh user@server
cd /path/to/project

# 启动服务（自动启动 MCP server 和 Web 服务）
python3 server.py
```

服务启动后会：
1. 检查并启动 MCP server（端口 18060）
2. 等待就绪
3. 启动 Web 服务（端口 8765）

## 5. 访问 Web 界面

在浏览器中打开：
```
http://服务器IP:8765
```

## Token 过期处理

如果 token 过期，需要重新登录。有两种方式：

### 方式一：临时登录获取 token，然后上传

在本地 Mac 登录后，将 token 文件上传到服务器：

```bash
# 本地
node mcp_server.js --login  # 登录

# 上传 token 到服务器
scp cookies.json user@server:/path/to/project/

# 服务器上重启服务
pkill -f "python3 server.py"
python3 server.py
```

### 方式二：使用 TOKEN_DIR 环境变量单独管理 token

```bash
# 创建独立的 token 目录
mkdir -p ~/xhs_tokens

# 本地登录，token 保存到该目录
TOKEN_DIR=~/xhs_tokens node mcp_server.js --login

# 上传 token 目录到服务器
scp -r ~/xhs_tokens user@server:~/

# 服务器上使用该 token 目录启动
TOKEN_DIR=~/xhs_tokens python3 server.py
```

## 后台运行（生产环境）

使用 systemd 或 nohup：

### 使用 nohup

```bash
# 后台运行
nohup python3 server.py > logs/server.log 2>&1 &

# 查看日志
tail -f logs/server.log

# 停止服务
pkill -f "python3 server.py"
```

### 使用 systemd（推荐）

创建 `/etc/systemd/system/xhs-collector.service`：

```ini
[Unit]
Description=XHS Collector Web Service
After=network.target

[Service]
Type=simple
User=www-data
WorkingDirectory=/path/to/project
Environment=TOKEN_DIR=/path/to/project
ExecStart=/usr/bin/python3 /path/to/project/server.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

启动服务：

```bash
sudo systemctl daemon-reload
sudo systemctl enable xhs-collector
sudo systemctl start xhs-collector
sudo systemctl status xhs-collector
```

## 环境变量

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `PORT` | Web 服务端口 | `8765` |
| `MCP_PORT` | MCP 服务端口 | `18060` |
| `XHS_MCP_URL` | MCP 服务地址 | `http://127.0.0.1:18060/mcp` |
| `MCP_BINARY_PATH` | MCP 二进制文件路径 | 自动检测 |
| `LOGIN_BINARY_PATH` | 登录二进制文件路径 | 自动检测 |
| `TOKEN_DIR` | Token 文件目录 | 项目目录 |
| `AI_PROVIDER` | AI 提供商 (`openai`/`spark`) | 自动选择 |
| `AI_API_KEY` | API Key | - |

## 常见问题

### 1. MCP server 启动失败

检查端口是否被占用：
```bash
lsof -i :18060
```

### 2. Token 过期

登录成功后 token 文件会保存在 `TOKEN_DIR` 目录。过期后重新登录并上传。

### 3. 权限问题

确保二进制文件有执行权限：
```bash
chmod +x xiaohongshu-mcp-linux-amd64
chmod +x xiaohongshu-login-linux-amd64
```

### 4. 查看 MCP server 日志

```bash
# MCP server 日志会输出到控制台
# 也可以在 mcp_server.js 中配置日志文件
```

## 目录结构（服务器）

```
/path/to/project/
├── xiaohongshu-mcp-linux-amd64   # MCP 服务二进制
├── xiaohongshu-login-linux-amd64  # 登录二进制
├── mcp_server.js                  # 启动脚本
├── server.py                      # Web 服务
├── cookies.json                   # 登录 token（上传）
├── data/                          # 数据库
│   └── xhs_collector.db
├── static/                        # 前端文件
├── README.md
└── requirements.txt
```
