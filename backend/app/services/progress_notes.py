PROGRESS_NOTE_SECTION_TITLES = [
    "# AI 阶段推进记录",
    "## 当前进展",
    "## 已证实事实",
    "## 当前判断",
    "## 当前高可信判断",
    "## 当前待验证假设",
    "## 当前瓶颈",
    "## 待补充资料",
    "## 已执行命令摘要",
    "## 新增 Evidence ID",
    "## 下一步建议",
]


def render_progress_note(
    current_progress: str,
    facts: list[str],
    judgment: str,
    bottlenecks: list[str],
    next_steps: list[str],
    high_confidence_judgments: list[str] | None = None,
    hypotheses: list[str] | None = None,
    customer_questions: list[str] | None = None,
    executed_commands: list[str] | None = None,
    new_evidence_ids: list[str] | None = None,
) -> str:
    sections = [
        PROGRESS_NOTE_SECTION_TITLES[0],
        PROGRESS_NOTE_SECTION_TITLES[1],
        current_progress or "暂无",
        PROGRESS_NOTE_SECTION_TITLES[2],
        _bullet_list(facts),
        PROGRESS_NOTE_SECTION_TITLES[3],
        judgment or "暂无",
        PROGRESS_NOTE_SECTION_TITLES[4],
        _bullet_list(high_confidence_judgments),
        PROGRESS_NOTE_SECTION_TITLES[5],
        _bullet_list(hypotheses),
        PROGRESS_NOTE_SECTION_TITLES[6],
        _bullet_list(bottlenecks),
        PROGRESS_NOTE_SECTION_TITLES[7],
        _bullet_list(customer_questions),
        PROGRESS_NOTE_SECTION_TITLES[8],
        _bullet_list(executed_commands),
        PROGRESS_NOTE_SECTION_TITLES[9],
        _bullet_list(new_evidence_ids),
        PROGRESS_NOTE_SECTION_TITLES[10],
        _numbered_list(next_steps),
    ]

    return "\n\n".join(sections).rstrip() + "\n"


def _bullet_list(items: list[str] | None) -> str:
    if not items:
        return "- 暂无"
    return "\n".join(f"- {item}" for item in items)


def _numbered_list(items: list[str]) -> str:
    if not items:
        return "- 暂无"
    return "\n".join(f"{index}. {item}" for index, item in enumerate(items, start=1))
