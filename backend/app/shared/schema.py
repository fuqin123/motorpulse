"""通用 Schema：camelCase 基类、分页。"""
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

T = TypeVar("T")


class CamelModel(BaseModel):
    """请求/响应统一 camelCase；库字段 snake_case 由 alias 转换。"""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)


class Page(CamelModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    page_size: int = 20


def page_params(page: int = 1, page_size: int = 20) -> tuple[int, int]:
    return max(1, page), min(max(1, page_size), 200)
