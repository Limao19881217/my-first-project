import json
import anthropic
from config import config

client = anthropic.Anthropic(api_key=config.anthropic_api_key)

INSPECTOR_SYSTEM_PROMPT = """你是一个专业的代码审查 Agent（Inspector）。
你的任务是对 PR 的代码变更进行深度分析，从以下四个维度逐一排查：

1. **代码规范与风格**：命名规范、代码结构、注释质量、格式一致性
2. **安全漏洞**：SQL 注入、XSS、CSRF、越权访问、敏感信息泄露、不安全的依赖
3. **逻辑错误与边界条件**：空指针、数组越界、条件判断遗漏、并发竞态、异常处理缺失
4. **性能问题**：N+1 查询、不必要的循环嵌套、阻塞调用、内存泄漏风险

输出要求：
- 严格以 JSON 格式返回，不要包含任何 Markdown 或额外文字
- 每个问题包含：file（文件名）、line（行号或范围）、dimension（维度）、severity（critical/high/medium/low）、description（问题描述）、confidence（0.0-1.0）
- 如果某维度没有问题，返回空数组

输出格式：
{
  "issues": [
    {
      "file": "src/user.py",
      "line": "42-45",
      "dimension": "security",
      "severity": "critical",
      "description": "直接拼接 SQL 字符串，存在 SQL 注入风险",
      "confidence": 0.95
    }
  ],
  "summary": {
    "total": 3,
    "critical": 1,
    "high": 1,
    "medium": 1,
    "low": 0,
    "overall_confidence": 0.88
  }
}"""


async def run_inspector(diff: str, spec_doc: str = "", context: str = "") -> dict:
    """
    运行 Inspector Agent 对代码 Diff 进行四维分析

    Args:
        diff: PR 的 Diff 内容
        spec_doc: 项目规范文档内容（可选）
        context: 额外上下文信息（可选）

    Returns:
        结构化的问题列表 dict
    """
    user_message = f"""请审查以下 PR 代码变更：

## 代码 Diff
```
{diff[:8000]}  
```
"""
    if spec_doc:
        user_message += f"""
## 项目规范文档
{spec_doc[:2000]}
"""
    if context:
        user_message += f"""
## 补充上下文
{context}
"""
    user_message += "\n请按要求输出 JSON 格式的审查结果。"

    response = client.messages.create(
        model=config.claude_model,
        max_tokens=config.max_tokens,
        system=INSPECTOR_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_message}],
    )

    raw = response.content[0].text.strip()

    # 清理可能的 markdown 代码块
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    raw = raw.strip()

    result = json.loads(raw)
    return result
