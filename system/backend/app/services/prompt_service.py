from __future__ import annotations

from fastapi import HTTPException

from ..database import get_style_template


def build_generation_prompt(
    template_prompt: str,
    custom_prompt: str = "",
    aspect_ratio: str = "1:1",
    output_size: str = "1024x1024",
) -> str:
    parts = []
    clean_template = template_prompt.strip()
    if clean_template:
        parts.append(clean_template)
    clean_custom = custom_prompt.strip()
    if clean_custom:
        parts.append(clean_custom)
    if not parts:
        raise HTTPException(status_code=400, detail="请选择模板或填写补充要求。")
    return "\n\n".join(parts)


def batch_prompt(
    mode: str,
    custom_prompt: str,
    target_language: str,
    aspect_ratio: str,
    output_size: str,
    template_prompt: str = "",
) -> str:
    if mode == "translate":
        base = (
            f"逐张处理输入图片。保留原图构图、商品主体、视觉风格和版式，只把图片中的可见文字翻译为{target_language or '中文'}。"
            "翻译后文字要自然、清晰，尽量放回原文字位置，不新增无关元素。"
        )
    else:
        base = ""
    parts = [template_prompt.strip(), base, custom_prompt.strip()]
    return build_generation_prompt("\n\n".join(part for part in parts if part), "", aspect_ratio, output_size)


def prompt_for_retry(task_row) -> tuple[str, str]:
    template_key = task_row["template_key"]
    if template_key and template_key != "none":
        template = get_style_template(template_key, task_row["user_id"], active_only=True)
        if template:
            return template["name"], task_row["prompt"]
    return task_row["template_name"], task_row["prompt"] or ""
