from __future__ import annotations

from ..database import get_style_template


DEFAULT_OPTIMIZE_PROMPT = (
    "基于上传的真实产品图进行图片优化。严格保持产品主体、颜色、比例、结构、品牌标识、"
    "材质纹理和原始视角不变，不新增不存在的文字、配件、Logo、功能或包装。只优化背景、"
    "清晰度、边缘质感、光影层次、噪点和整体专业感。"
)

SUBJECT_LOCK_PROMPT = (
    "最高优先级规则：输入图片中的商品是唯一主体，必须先识别并保留它的真实品类、外形、"
    "颜色、图案、材质、比例、结构和视角。不得把杯子、餐具、服饰、包装、日用品等商品改成手机、"
    "电子设备或其他品类；不得添加输入图中不存在的屏幕、摄像头、按键、接口、镜头模组、品牌标识、"
    "文字、配件或功能。模板和补充要求只允许改变背景、布光、清晰度、阴影、构图氛围和质感，"
    "不能覆盖以上主体保持规则。"
)


def build_generation_prompt(
    template_prompt: str,
    custom_prompt: str = "",
    aspect_ratio: str = "1:1",
    output_size: str = "1024x1024",
) -> str:
    parts = [
        SUBJECT_LOCK_PROMPT,
        template_prompt.strip(),
        f"输出要求：画幅比例为 {aspect_ratio}，像素尺寸为 {output_size}。",
    ]
    clean_custom = custom_prompt.strip()
    if clean_custom:
        parts.append(f"补充要求：{clean_custom}")
    return "\n\n".join(parts)


def batch_prompt(mode: str, custom_prompt: str, target_language: str, aspect_ratio: str, output_size: str) -> str:
    if mode == "translate":
        base = (
            f"逐张处理输入图片。保留原图构图、商品主体、视觉风格和版式，只把图片中的可见文字翻译为{target_language or '中文'}。"
            "翻译后文字要自然、清晰，尽量放回原文字位置，不新增无关元素。"
        )
    else:
        base = DEFAULT_OPTIMIZE_PROMPT
    return build_generation_prompt(base, custom_prompt, aspect_ratio, output_size)


def prompt_for_retry(task_row) -> tuple[str, str]:
    template_key = task_row["template_key"]
    if template_key and template_key != "none":
        template = get_style_template(template_key, active_only=True)
        if template:
            return template["name"], task_row["prompt"]
    return task_row["template_name"], task_row["prompt"] or DEFAULT_OPTIMIZE_PROMPT
