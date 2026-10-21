"""从随包 Markdown 读取可审阅的提示知识。"""

from pathlib import Path

SKILLS_DIR = Path(__file__).resolve().parent


def load_skills() -> list[dict[str, str]]:
    skills = []
    for path in sorted(SKILLS_DIR.glob("*/SKILL.md")):
        text = path.read_text(encoding="utf-8")
        parts = text.split("---", 2)
        metadata = {}
        if len(parts) == 3:
            for line in parts[1].splitlines():
                key, separator, value = line.partition(":")
                if separator:
                    metadata[key.strip()] = value.strip()
        skills.append(
            {
                "name": metadata.get("name", path.parent.name),
                "description": metadata.get("description", ""),
                "content": parts[2].strip() if len(parts) == 3 else text,
            }
        )
    return skills


def skill_prompt() -> str:
    return "\n\n".join(skill["content"] for skill in load_skills())
