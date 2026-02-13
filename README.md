# 小红书关键词评论采集与分析 Web 应用

## 功能
- 输入关键词 + 帖子数量（1-50）
- 调用 `xiaohongshu-mcp` 搜索帖子，并逐条拉取评论（含子评论）
- SQLite 分类存储任务、帖子、评论数据
- 自动生成汇总报告（规则分析 + 可选 AI 增强）
- 提供简单问答框（优先 AI 问答，失败自动降级规则问答）
- 支持历史任务列表、单条删除、清空全部历史

## 支持平台
- **macOS**: `xiaohongshu-mcp-darwin-arm64`
- **Linux x86_64**: `xiaohongshu-mcp-linux-amd64`
- **Linux ARM64**: `xiaohongshu-mcp-linux-arm64`
- **Windows**: `xiaohongshu-mcp-windows-amd64.exe`

二进制文件会自动根据当前平台选择。

## 本地运行

```bash
cd /path/to/project
python3 server.py
```

启动后访问 http://127.0.0.1:8765

## 服务器部署

详见 [DEPLOY.md](DEPLOY.md)

## 目录
- `server.py`: Web 服务入口
- `xhs_mcp_client.py`: MCP HTTP 客户端
- `collector.py`: 采集编排与评论展开
- `ai_assistant.py`: AI 报告增强与问答增强（可选）
- `analytics.py`: 分类和报告生成
- `storage.py`: SQLite 存储
- `static/`: 前端页面
- `data/xhs_collector.db`: 采集数据

## 运行

### 启动服务（自动启动 MCP server）

```bash
cd /Users/qinghe/Documents/New\ project/web_xhs_collector
python3 server.py
```

启动时：
1. 自动检查并启动 MCP server（端口 18060）
2. 等待 MCP server 就绪
3. 启动 Web 服务（端口 8765）

### 登录（令牌过期时执行）

如果登录令牌过期，需要重新登录：

```bash
# 方式1：直接运行登录程序
node mcp_server.js --login

# 或设置环境变量后运行
export LOGIN_BINARY_PATH=/path/to/xiaohongshu-login-darwin-arm64
node mcp_server.js --login
```

### 环境变量

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `XHS_MCP_URL` | MCP 地址 | `http://127.0.0.1:18060/mcp` |
| `PORT` | Web 端口 | `8765` |
| `MCP_PORT` | MCP 服务端口 | `18060` |
| `MCP_BINARY_PATH` | MCP 二进制文件路径 | 自动检测 |
| `LOGIN_BINARY_PATH` | 登录二进制文件路径 | 自动检测 |
| `TOKEN_DIR` | Token 文件目录 | 项目目录 |
| `AI_PROVIDER` | AI 提供商 (`openai`/`spark`) | 自动选择 |
| `OPENAI_API_KEY` | OpenAI API Key | - |
| `OPENAI_MODEL` | OpenAI 模型 | `gpt-4.1-mini` |
| `OPENAI_BASE_URL` | OpenAI API 地址 | `https://api.openai.com/v1/responses` |
| `SPARK_API_PASSWORD` | 讯飞星火 API Password | - |
| `SPARK_MODEL` | 星火模型 | `4.0Ultra` |
| `SPARK_BASE_URL` | 星火 API 地址 | `https://spark-api-open.xf-yun.com/v1/chat/completions` |
| `OPENAI_TIMEOUT_SECONDS` | AI 请求超时（秒） | `45` |

### 讯飞星火配置示例
```bash
export AI_PROVIDER=spark
export SPARK_API_PASSWORD="你的API Password"
export SPARK_MODEL="4.0Ultra"
python3 server.py
```

### 重跑历史任务分析（含 AI）
```bash
cd /Users/qinghe/Documents/New\ project/web_xhs_collector
export AI_PROVIDER=spark
export SPARK_API_PASSWORD="你的API Password"
python3 reanalyze_history.py
```

### 历史数据删除
- 前端"历史任务"支持单条删除和"清空全部"。
- 也可通过 API 调用：
  - `DELETE /api/jobs/{id}` 删除单条任务及其帖子/评论
  - `DELETE /api/jobs` 清空全部历史任务、帖子、评论

## 数据说明
- 任务表：`jobs`
- 帖子表：`posts`
- 评论表：`comments`
  - `level=1` 一级评论
  - `level=2` 子评论
  - 含 `sentiment` 和 `intent` 分类字段
