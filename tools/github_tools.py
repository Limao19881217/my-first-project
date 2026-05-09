import httpx
from typing import Optional
from config import config


class GitHubTools:
    def __init__(self):
        self.base_url = "https://api.github.com"
        self.headers = {
            "Authorization": f"Bearer {config.github_token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    async def get_pull_request(self, owner: str, repo: str, pr_number: int) -> dict:
        """获取 PR 基本信息"""
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"{self.base_url}/repos/{owner}/{repo}/pulls/{pr_number}",
                headers=self.headers,
            )
            resp.raise_for_status()
            return resp.json()

    async def get_pr_diff(self, owner: str, repo: str, pr_number: int) -> str:
        """获取 PR 的完整 Diff 内容"""
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"{self.base_url}/repos/{owner}/{repo}/pulls/{pr_number}",
                headers={**self.headers, "Accept": "application/vnd.github.v3.diff"},
            )
            resp.raise_for_status()
            return resp.text

    async def get_pr_files(self, owner: str, repo: str, pr_number: int) -> list[dict]:
        """获取 PR 变更的文件列表"""
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"{self.base_url}/repos/{owner}/{repo}/pulls/{pr_number}/files",
                headers=self.headers,
            )
            resp.raise_for_status()
            return resp.json()

    async def get_recent_commits(self, owner: str, repo: str, per_page: int = 20) -> list[dict]:
        """获取最近的提交历史（用于 RAG 上下文）"""
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"{self.base_url}/repos/{owner}/{repo}/commits",
                headers=self.headers,
                params={"per_page": per_page},
            )
            resp.raise_for_status()
            return resp.json()

    async def get_file_content(self, owner: str, repo: str, path: str, ref: str = "main") -> Optional[str]:
        """获取仓库中某个文件的内容（如规范文档）"""
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"{self.base_url}/repos/{owner}/{repo}/contents/{path}",
                headers=self.headers,
                params={"ref": ref},
            )
            if resp.status_code == 404:
                return None
            resp.raise_for_status()
            import base64
            content = resp.json().get("content", "")
            return base64.b64decode(content).decode("utf-8")

    async def post_pr_comment(self, owner: str, repo: str, pr_number: int, body: str) -> dict:
        """在 PR 下发布审查评论"""
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{self.base_url}/repos/{owner}/{repo}/issues/{pr_number}/comments",
                headers=self.headers,
                json={"body": body},
            )
            resp.raise_for_status()
            return resp.json()

    async def post_review(self, owner: str, repo: str, pr_number: int,
                          body: str, event: str = "COMMENT") -> dict:
        """提交正式 PR Review（COMMENT / REQUEST_CHANGES / APPROVE）"""
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{self.base_url}/repos/{owner}/{repo}/pulls/{pr_number}/reviews",
                headers=self.headers,
                json={"body": body, "event": event},
            )
            resp.raise_for_status()
            return resp.json()

    async def get_pr_reviews(self, owner: str, repo: str, pr_number: int) -> list[dict]:
        """获取 PR 历史 Review 列表（Validator 使用）"""
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"{self.base_url}/repos/{owner}/{repo}/pulls/{pr_number}/reviews",
                headers=self.headers,
            )
            resp.raise_for_status()
            return resp.json()
