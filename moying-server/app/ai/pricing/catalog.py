"""版本化模型价格目录，用于供应商未返回费用时生成本地估算。"""

from __future__ import annotations

import fnmatch
from decimal import Decimal
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field


class ModelPriceRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1, max_length=64)
    model_pattern: str = Field(default="*", min_length=1, max_length=128)
    currency: str = Field(min_length=3, max_length=3)
    input_price_per_million: Decimal = Field(ge=0)
    output_price_per_million: Decimal = Field(ge=0)
    price_version: str = Field(min_length=1, max_length=64)


class ModelPriceCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str
    rules: list[ModelPriceRule] = Field(default_factory=list)

    def find(self, provider: str, model_name: str) -> ModelPriceRule | None:
        provider_key = provider.strip().lower()
        for rule in self.rules:
            if rule.provider.strip().lower() == provider_key and fnmatch.fnmatchcase(
                model_name.lower(),
                rule.model_pattern.lower(),
            ):
                return rule
        return None


def load_price_catalog(path: Path) -> ModelPriceCatalog:
    if not path.exists():
        return ModelPriceCatalog(schema_version="1.0", rules=[])
    return ModelPriceCatalog.model_validate_json(path.read_text(encoding="utf-8"))
