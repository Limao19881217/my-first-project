import asyncio
import logging
from dataclasses import dataclass, field
from typing import Optional

from config import config
from tools.github_tools import GitHubTools
from agents.inspector import run_inspector
from agents.reviewer import run_reviewer
from agents.validator import run_validator

logger = logging.getLogger(__name__)


@dataclass
class PRContext:
    owner: str
    repo: str
    pr_number: int
    diff: str
    spec_doc: str = ""
    history_patterns: str = ""
    pr_info: dict = field(default_factory=dict)


class Orchestrator:
    def __init__(self):
        self.github = GitHubTools()

    # ------------------------------------------------------------------ #
    #  入口：处理新 PR（首次审查）                                          #
    # ------------------------------------------------------------------ #
    async def handle_pr_opened(self, owner: str, repo: str, pr_number: int):
        logger.info(f"[Orchestrator] 开始处理 PR #{pr_number} — {owner}/{repo}")

        ctx = await self._build_context(owner, repo, pr_number)

        # Step 1: Inspector 审查
        inspector_result = await self._run_inspector_with_retry(ctx)
        if inspector_result is None:
            await self._post_human_intervention(ctx, "Inspector Agent 多次重试后置信度仍不足，请人工审查")
            return

        logger.info(f"[Inspector] 发现 {inspector_result['summary']['total']} 个问题")

        # Step 2: 检查是否需要补充上下文
        reviewer_result = await self._run_reviewer_with_context(ctx, inspector_result)
        if reviewer_result is None:
            await self._post_human_intervention(ctx, "Reviewer Agent 无法生成有效建议，请人工审查")
            return

        # Step 3: 回写评论到 GitHub
        comment_body = reviewer_result.get("pr_comment_markdown", "")
        await self.github.post_pr_comment(owner, repo, pr_number, comment_body)
        logger.info(f"[Orchestrator] 已发布审查评论至 PR #{pr_number}")

        # Step 4: 持久化 reviewer_result 供 Validator 使用（此处简化为内存，生产建议存 DB）
        self._cache_reviewer_result(owner, repo, pr_number, reviewer_result)

    # ------------------------------------------------------------------ #
    #  入口：处理 PR 更新（开发者修改后，Validator 验证）                    #
    # ------------------------------------------------------------------ #
    async def handle_pr_updated(self, owner: str, repo: str, pr_number: int):
        logger.info(f"[Orchestrator] PR #{pr_number} 已更新，启动 Validator")

        reviewer_result = self._get_cached_reviewer_result(owner, repo, pr_number)
        if not reviewer_result:
            logger.warning("[Orchestrator] 未找到缓存的审查结果，跳过验证")
            return

        new_diff = await self.github.get_pr_diff(owner, repo, pr_number)
        validation_result = await run_validator(reviewer_result, new_diff)

        decision = validation_result.get("decision", "COMMENT")
        final_comment = validation_result.get("final_comment_markdown", "")

        await self.github.post_review(owner, repo, pr_number, final_comment, event=decision)
        logger.info(f"[Validator] 验证完成，决定：{decision}")

    # ------------------------------------------------------------------ #
    #  内部方法                                                             #
    # ------------------------------------------------------------------ #
    async def _build_context(self, owner: str, repo: str, pr_number: int) -> PRContext:
        """组装 PR 上下文：Diff + 规范文档 + 历史提交"""
        diff, pr_info, spec_doc_raw, commits = await asyncio.gather(
            self.github.get_pr_diff(owner, repo, pr_number),
            self.github.get_pull_request(owner, repo, pr_number),
            self.github.get_file_content(owner, repo, "docs/code_style.md"),
            self.github.get_recent_commits(owner, repo, per_page=10),
        )

        spec_doc = spec_doc_raw or ""
        history_patterns = self._extract_history_patterns(commits)

        return PRContext(
            owner=owner,
            repo=repo,
            pr_number=pr_number,
            diff=diff,
            spec_doc=spec_doc,
            history_patterns=history_patterns,
            pr_info=pr_info,
        )

    async def _run_inspector_with_retry(self, ctx: PRContext) -> Optional[dict]:
        """运行 Inspector，置信度不足时重试，超出阈值则返回 None"""
        for attempt in range(config.max_retries + 1):
            try:
                result = await run_inspector(ctx.diff, ctx.spec_doc)
                overall_confidence = result.get("summary", {}).get("overall_confidence", 1.0)

                if overall_confidence >= config.confidence_threshold:
                    return result

                logger.warning(
                    f"[Inspector] 第 {attempt+1} 次，置信度 {overall_confidence:.2f} 低于阈值，重试..."
                )
            except Exception as e:
                logger.error(f"[Inspector] 第 {attempt+1} 次异常: {e}")

        return None

    async def _run_reviewer_with_context(
        self, ctx: PRContext, inspector_result: dict
    ) -> Optional[dict]:
        """运行 Reviewer，处理 needs_context 的二次推理"""
        try:
            result = await run_reviewer(
                inspector_result, ctx.diff, ctx.history_patterns
            )

            needs_context_items = result.get("needs_context_items", [])
            if needs_context_items:
                logger.info(f"[Reviewer] 需要补充上下文，触发二次推理，问题数: {len(needs_context_items)}")
                extra_context = await self._fetch_extra_context(ctx, needs_context_items)
                result = await run_reviewer(
                    inspector_result, ctx.diff, ctx.history_patterns, extra_context
                )

            return result
        except Exception as e:
            logger.error(f"[Reviewer] 异常: {e}")
            return None

    async def _fetch_extra_context(self, ctx: PRContext, needs_context_items: list) -> str:
        """根据 Reviewer 的问题，补充拉取相关文件内容"""
        extra_parts = []
        for item in needs_context_items[:3]:  # 最多补充 3 个
            question = item.get("context_question", "")
            extra_parts.append(f"问题：{question}（暂无自动获取，请人工补充）")
        return "\n".join(extra_parts)

    def _extract_history_patterns(self, commits: list) -> str:
        """从提交历史中提取修复模式摘要"""
        fix_commits = [
            c for c in commits
            if any(kw in c.get("commit", {}).get("message", "").lower()
                   for kw in ["fix", "bug", "security", "patch", "修复", "漏洞"])
        ]
        if not fix_commits:
            return ""
        lines = ["历史修复提交摘要："]
        for c in fix_commits[:5]:
            msg = c.get("commit", {}).get("message", "").split("\n")[0]
            lines.append(f"- {msg}")
        return "\n".join(lines)

    async def _post_human_intervention(self, ctx: PRContext, reason: str):
        """当 Agent 无法完成时，发布人工介入提示"""
        body = (
            f"## ⚠️ AI 审查系统需要人工介入\n\n"
            f"**原因：** {reason}\n\n"
            f"请团队负责人手动审查此 PR。"
        )
        await self.github.post_pr_comment(ctx.owner, ctx.repo, ctx.pr_number, body)

    # 简单内存缓存（生产环境建议替换为 Redis 或数据库）
    _reviewer_cache: dict = {}

    def _cache_reviewer_result(self, owner: str, repo: str, pr_number: int, result: dict):
        key = f"{owner}/{repo}#{pr_number}"
        self._reviewer_cache[key] = result

    def _get_cached_reviewer_result(self, owner: str, repo: str, pr_number: int) -> Optional[dict]:
        key = f"{owner}/{repo}#{pr_number}"
        return self._reviewer_cache.get(key)
