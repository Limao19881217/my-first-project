import json
import anthropic
from config import config

client = anthropic.Anthropic(api_key=config.anthropic_api_key)

VALIDATOR_SYSTEM_PROMPT = """你是一个代码审查验证 Agent（Validator）。
你会收到：
1. 上一轮 Reviewer Agent 给出的修改建议列表
2. 开发者修改后的新 Diff

你的任务：
- 逐条核查每条建议是否被采纳
- 对于未采纳的建议，判断是开发者有意忽略还是遗漏
- 生成最终验证报告，并决定是否通过审查（APPROVE / REQUEST_CHANGES）

输出要求：严格以 JSON 格式返回，不含 Markdown 包裹。

输出格式：
{
  "validation_results": [
    {
      "suggestion_title": "修复 SQL 注入漏洞",
      "severity": "critical",
      "adopted": true,
      "note": "已使用参数化查询，问题已修复"
    }
  ],
  "summary": {
    "total_suggestions": 3,
    "adopted": 2,
    "not_adopted": 1,
    "critical_not_adopted": 0
  },
  "decision": "APPROVE",
  "final_comment_markdown": "## ✅ AI 验证报告\\n\\n..."
}

决策规则：
- 若有任何 critical 建议未采纳 → REQUEST_CHANGES
- 若有超过一半 high 建议未采纳 → REQUEST_CHANGES
- 其余情况 → APPROVE（并在评论中列出未采纳的低优先级建议供参考）"""


async def run_validator(
    reviewer_result: dict,
    new_diff: str,
) -> dict:
    """
    运行 Validator Agent，验证开发者是否采纳了审查建议

    Args:
        reviewer_result: Reviewer Agent 的输出（含 suggestions 列表）
        new_diff: 开发者修改后提交的新 Diff

    Returns:
        验证报告 dict，包含 decision 和 final_comment_markdown
    """
    suggestions = reviewer_result.get("suggestions", [])

    user_message = f"""请验证以下修改建议是否被开发者采纳：

## 原始审查建议
{json.dumps(suggestions, ensure_ascii=False, indent=2)}

## 开发者修改后的新 Diff
```
{new_diff[:6000]}
```

请逐条核查并输出 JSON 格式的验证报告。"""

    response = client.messages.create(
        model=config.claude_model,
        max_tokens=config.max_tokens,
        system=VALIDATOR_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_message}],
    )

    raw = response.content[0].text.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    raw = raw.strip()

    return json.loads(raw)
