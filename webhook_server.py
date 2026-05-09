import hashlib
import hmac
import logging
import asyncio

from fastapi import FastAPI, Request, HTTPException, BackgroundTasks
from fastapi.responses import JSONResponse

from config import config
from orchestrator import Orchestrator

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(title="AI Code Review System")
orchestrator = Orchestrator()


def verify_github_signature(payload: bytes, signature: str) -> bool:
    """验证 GitHub Webhook 签名"""
    if not config.github_webhook_secret:
        return True  # 开发模式跳过验证
    expected = "sha256=" + hmac.new(
        config.github_webhook_secret.encode(),
        payload,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


@app.post("/webhook/github")
async def github_webhook(request: Request, background_tasks: BackgroundTasks):
    payload_bytes = await request.body()

    # 验证签名
    signature = request.headers.get("X-Hub-Signature-256", "")
    if not verify_github_signature(payload_bytes, signature):
        raise HTTPException(status_code=401, detail="Invalid signature")

    event_type = request.headers.get("X-GitHub-Event", "")
    payload = await request.json()

    if event_type != "pull_request":
        return JSONResponse({"status": "ignored", "reason": "not a pull_request event"})

    action = payload.get("action", "")
    pr = payload.get("pull_request", {})
    repo = payload.get("repository", {})

    owner = repo.get("owner", {}).get("login", "")
    repo_name = repo.get("name", "")
    pr_number = pr.get("number", 0)

    if not all([owner, repo_name, pr_number]):
        raise HTTPException(status_code=400, detail="Missing required fields")

    logger.info(f"[Webhook] 收到事件: action={action}, PR=#{pr_number}, repo={owner}/{repo_name}")

    if action in ("opened", "reopened", "ready_for_review"):
        # 新 PR 或重新开启 → 触发完整审查流程
        background_tasks.add_task(
            orchestrator.handle_pr_opened, owner, repo_name, pr_number
        )
        return JSONResponse({"status": "accepted", "action": "full_review_started"})

    elif action == "synchronize":
        # 开发者推送新提交 → 触发 Validator 验证
        background_tasks.add_task(
            orchestrator.handle_pr_updated, owner, repo_name, pr_number
        )
        return JSONResponse({"status": "accepted", "action": "validation_started"})

    return JSONResponse({"status": "ignored", "reason": f"action '{action}' not handled"})


@app.get("/health")
async def health():
    return {"status": "ok", "model": config.claude_model}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=config.host, port=config.port)
