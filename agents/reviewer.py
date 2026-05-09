import json
import anthropic
from config import config

client = anthropic.Anthropic(api_key=config.anthropic_api_key)

REVIEWER_SYSTEM_PROMPT = """你是一个专业的代码评审 Agent（Reviewer）。
你会收到 Inspector Agent 输出的结构化问题列表，以及历史修复模式参考。

你的任务：
1. 针对每个问题，生成具体、可执行的修改建议（包含示例代码片段）
2. 按优先级排序（critical > high > medium > low）
3. 如果某个问题信息不足以生成建议，标记 needs_context: true，说明需要哪些补充信息
4. 生成最终的 PR 评论 Markdown 文本，供直接回写到 GitHub

输出要求：严格以 JSON 格式返回，不含 Markdown 包裹。

输出格式：
{
  "suggestions": [
    {
      "issue_index": 0,
      "priority": 1,
      "severity": "critical",
      "title": "修复 SQL 注入漏洞",
      "suggestion": "使用参数化查询替代字符串拼接",
      "code_example": "cursor.execute('SELECT * FROM users WHERE id = %s', (user_id,))",
      "needs_context": false,
      "context_question": ""
    }
  ],
  "needs_context_items": [],
  "pr_comment_markdown": "## 🤖 AI 代码审查报告\\n\\n..."
}"""


def _build_pr_comment(suggestions: list[dict], summary: dict) -> str:
    """构建 GitHub PR 评论的 Markdown 内容"""
    severity_emoji = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "🔵"}
    lines = [
        "## 🤖 AI 代码审查报告",
        "",
        f"**共发现 {summary.get('total', 0)} 个问题**｜"
        f"🔴 Critical: {summary.get('critical', 0)} "
        f"🟠 High: {summary.get('high', 0)} "
        f"🟡 Medium: {summary.get('medium', 0)} "
        f"🔵 Low: {summary.get('low', 0)}",
        "",
        "---",
        "",
    ]
    for s in suggestions:
        emoji = severity_emoji.get(s.get("severity", "low"), "⚪")
        lines.append(f"### {emoji} [{s['severity'].upper()}] {s['title']}")
        lines.append("")
        lines.append(f"**建议：** {s['suggestion']}")
        if s.get("code_example"):
            lines.append("")
            lines.append("**示例：**")
            lines.append(f"```python\n{s['code_example']}\n```")
        lines.append("")
        lines.append("---")
        lines.append("")
    lines.append("*由 AI 代码审查系统自动生成，如有疑问请联系团队负责人。*")
    return "\n".join(lines)


async def run_reviewer(
    inspector_result: dict,
    diff: str,
    history_patterns: str = "",
    extra_context: str = "",
) -> dict:
    """
    运行 Reviewer Agent，生成修改建议

    Args:
        inspector_result: Inspector Agent 的输出结果
        diff: 原始 Diff（供 Reviewer 理解代码上下文）
        history_patterns: 历史修复模式（RAG 检索结果）
        extra_context: Orchestrator 补充的上下文

    Returns:
        包含建议列表和 PR 评论 Markdown 的 dict
    """
    user_message = f"""请根据以下 Inspector 审查结果，生成具体的修改建议：

## Inspector 审查结果
{json.dumps(inspector_result, ensure_ascii=False, indent=2)}

## 原始代码 Diff（参考）
```
{diff[:4000]}
```
"""
    if history_patterns:
        user_message += f"""
## 历史修复模式参考
{history_patterns[:2000]}
"""
    if extra_context:
        user_message += f"""
## 补充上下文
{extra_context}
"""
    user_message += "\n请输出 JSON 格式的建议结果。"

    response = client.messages.create(
        model=config.claude_model,
        max_tokens=config.max_tokens,
        system=REVIEWER_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_message}],
    )

    raw = response.content[0].text.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    raw = raw.strip()

    result = json.loads(raw)

    # 如果模型没有生成 pr_comment_markdown，自动构建
    if not result.get("pr_comment_markdown"):
        result["pr_comment_markdown"] = _build_pr_comment(
            result.get("suggestions", []),
            inspector_result.get("summary", {}),
        )

    return result
