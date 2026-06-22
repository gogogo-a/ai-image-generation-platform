from typing import Literal

from pydantic import BaseModel, Field


class ApiModelItem(BaseModel):
    id: str = Field(min_length=1, max_length=160)
    type: Literal["image", "text", "unknown"] = "unknown"


class ApiModelFetch(BaseModel):
    base_url: str = Field(min_length=1, max_length=300)
    api_key: str | None = Field(default=None, max_length=500)


class ApiChannelCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    base_url: str = Field(min_length=1, max_length=300)
    api_key: str = Field(min_length=1, max_length=500)
    model: str = Field(default="gpt-image-2", min_length=1, max_length=160)
    text_model: str = Field(default="gpt-5.5", min_length=1, max_length=160)
    models: list[ApiModelItem] = Field(default_factory=list)
    max_batch_size: int = Field(default=5, ge=1, le=10)
    is_active: bool = True


class ApiChannelUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    base_url: str | None = Field(default=None, min_length=1, max_length=300)
    api_key: str | None = Field(default=None, max_length=500)
    model: str | None = Field(default=None, min_length=1, max_length=160)
    text_model: str | None = Field(default=None, min_length=1, max_length=160)
    models: list[ApiModelItem] | None = None
    max_batch_size: int | None = Field(default=None, ge=1, le=10)
    is_active: bool | None = None


class ConfigUpdate(BaseModel):
    base_url: str | None = Field(default=None, min_length=1, max_length=300)
    model: str | None = Field(default=None, min_length=1, max_length=160)
    text_model: str | None = Field(default=None, min_length=1, max_length=160)
    max_batch_size: int | None = Field(default=None, ge=1, le=10)


class StyleTemplateCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=200)
    prompt: str = Field(min_length=1, max_length=3000)
    is_active: bool = True


class StyleTemplateUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=200)
    prompt: str | None = Field(default=None, min_length=1, max_length=3000)
    is_active: bool | None = None


class LoginRequest(BaseModel):
    email: str = Field(default="", max_length=160)
    account: str = Field(default="", max_length=160)
    password: str = Field(min_length=1, max_length=200)


class RegisterRequest(BaseModel):
    invite_code: str = Field(min_length=8, max_length=80)
    password: str = Field(min_length=6, max_length=200)


class PasswordChangeRequest(BaseModel):
    old_password: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=6, max_length=200)


class InviteCreate(BaseModel):
    email: str = Field(default="", max_length=160)
    phone: str = Field(default="", max_length=40)
    nav_items: list[str] | None = None
    api_channel_ids: list[int] | None = None
    image_template_keys: list[str] | None = None
    title_template_keys: list[str] | None = None


class UserUpdate(BaseModel):
    is_active: bool | None = None
    can_view_all: bool | None = None
    role: str | None = Field(default=None, pattern="^(admin|user)$")
    phone: str | None = Field(default=None, max_length=40)
    password: str | None = Field(default=None, min_length=6, max_length=200)
    nav_items: list[str] | None = None
    api_channel_ids: list[int] | None = None
    image_template_keys: list[str] | None = None
    title_template_keys: list[str] | None = None


class TaskVisibilityUpdate(BaseModel):
    admin_visible: bool


class TitleTemplateCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=200)
    prompt: str = Field(min_length=1, max_length=3000)
    is_active: bool = True


class TitleTemplateUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=200)
    prompt: str | None = Field(default=None, min_length=1, max_length=3000)
    is_active: bool | None = None


class TitleConversationCreate(BaseModel):
    title: str = Field(default="新对话", min_length=1, max_length=120)


class TitleConversationUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=120)


class TitleMessageCreate(BaseModel):
    content: str = Field(default="", max_length=8000)
    template_key: str | None = Field(default=None, max_length=80)
    channel_id: int | None = None
    text_model: str | None = Field(default=None, max_length=160)
    thinking_mode: str = Field(default="instant", pattern="^(instant|thinking)$")
    product_name: str = Field(default="", max_length=300)
    keywords: str = Field(default="", max_length=4000)
    selling_points: str = Field(default="", max_length=4000)
    specs: str = Field(default="", max_length=4000)
    target_audience: str = Field(default="", max_length=1000)
    platform: str = Field(default="", max_length=120)
    language: str = Field(default="中文", max_length=80)
    title_count: int = Field(default=30, ge=1, le=80)
    custom_template: str = Field(default="", max_length=4000)
