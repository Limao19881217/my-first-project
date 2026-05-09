# AI 代码审查系统

基于 Claude API + Orchestrator 多 Agent 架构的自动化 PR 代码审查系统。

## 架构概览

```
GitHub PR 事件
      │
      ▼
webhook_server.py (FastAPI)
      │
      ▼
Orchestrator（统一调度）
   ├── Inspector Agent  → 四维代码分析（规范/安全/逻辑/性能）
   ├── Reviewer Agent   → 生成带优先级的修改建议
   └── Validator Agent  → 验证开发者是否采纳建议，输出 APPROVE/REQUEST_CHANGES
      │
      ▼
GitHub API（自动回写 PR 评论）
```

## 快速启动

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 配置环境变量

```bash
cp .env.example .env
# 编辑 .env，填入你的 API Key
```

| 变量 | 说明 |
|------|------|
| `ANTHROPIC_API_KEY` | Anthropic API Key |
| `GITHUB_TOKEN` | GitHub Personal Access Token（需要 `repo` 权限） |
| `GITHUB_WEBHOOK_SECRET` | GitHub Webhook Secret（可选，建议生产环境开启） |

### 3. 启动服务

```bash
python webhook_server.py
```

服务默认监听 `0.0.0.0:8000`。

### 4. 配置 GitHub Webhook

1. 进入你的 GitHub 仓库 → Settings → Webhooks → Add webhook
2. Payload URL: `https://your-domain.com/webhook/github`
3. Content type: `application/json`
4. Secret: 与 `GITHUB_WEBHOOK_SECRET` 一致
5. Events: 勾选 **Pull requests**

## 文件结构

```
code_review_system/
├── config.py              # 配置（API Key、阈值等）
├── orchestrator.py        # Orchestrator，统一调度三个 Agent
├── webhook_server.py      # FastAPI Webhook 入口
├── requirements.txt
├── .env.example
├── agents/
│   ├── inspector.py       # Inspector Agent：四维代码审查
│   ├── reviewer.py        # Reviewer Agent：生成修改建议
│   └── validator.py       # Validator Agent：验证采纳情况
└── tools/
    └── github_tools.py    # GitHub API 工具封装
```

## 核心机制

- **置信度兜底**：Inspector 置信度低于阈值（默认 0.7）时自动重试，超出次数则触发人工介入提示
- **二次推理**：Reviewer 遇到信息不足的问题时，主动向 Orchestrator 请求补充上下文
- **验证闭环**：开发者修改后再次提交，Validator 逐条核查建议采纳情况，自动输出 APPROVE 或 REQUEST_CHANGES
- **降级机制**：任意 Agent 异常时，系统自动在 PR 下发布人工介入提示，不会静默失败

## 生产建议

- 将 `Orchestrator._reviewer_cache` 替换为 Redis 或数据库，支持多进程部署
- 使用 `ngrok` 或部署到公网服务器，确保 GitHub 可以访问 Webhook 地址
- 在 `config.py` 中调整 `confidence_threshold` 和 `max_retries` 以平衡质量与速度
