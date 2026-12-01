"""Story Analyst 输出 Schema。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class CharacterProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    role: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=4000)
    aliases: list[str] = Field(default_factory=list, max_length=30)


class CharacterRelationship(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str = Field(min_length=1, max_length=255)
    target: str = Field(min_length=1, max_length=255)
    relation: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=2000)


class WorldSetting(BaseModel):
    model_config = ConfigDict(extra="forbid")

    setting: str = Field(min_length=1, max_length=4000)
    time_period: str = Field(min_length=1, max_length=255)
    rules: list[str] = Field(default_factory=list, max_length=30)


class KeyPlot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sequence: int = Field(ge=1)
    summary: str = Field(min_length=1, max_length=4000)
    importance: int = Field(ge=1, le=5)


class ChapterAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seq: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=255)
    summary: str = Field(min_length=1, max_length=4000)
    word_count: int = Field(ge=0)


class NovelAnalysisOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=10000)
    characters: list[CharacterProfile] = Field(default_factory=list, max_length=300)
    relationships: list[CharacterRelationship] = Field(default_factory=list, max_length=500)
    world_setting: WorldSetting
    key_plots: list[KeyPlot] = Field(default_factory=list, max_length=500)
    chapter_structure: list[ChapterAnalysis] = Field(default_factory=list, max_length=500)

    @model_validator(mode="before")
    @classmethod
    def normalize_provider_variants(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value
        raw = dict(value)
        summary = (
            raw.get("summary")
            or raw.get("synopsis")
            or raw.get("logline")
            or raw.get("premise")
        )
        world_setting = raw.get("world_setting") or raw.get("worldbuilding")
        if isinstance(world_setting, str):
            world_setting = {
                "setting": world_setting,
                "time_period": raw.get("time_period") or "unspecified",
                "rules": raw.get("key_worldbuilding_elements") or [],
            }
        elif isinstance(world_setting, dict):
            world_setting = {
                "setting": (
                    world_setting.get("setting")
                    or world_setting.get("description")
                    or world_setting.get("background")
                    or "unspecified"
                ),
                "time_period": (
                    world_setting.get("time_period")
                    or world_setting.get("era")
                    or world_setting.get("period")
                    or "unspecified"
                ),
                "rules": (
                    world_setting.get("rules")
                    or raw.get("key_worldbuilding_elements")
                    or []
                ),
            }
        return {
            "summary": summary,
            "characters": cls._valid_items(
                (raw.get("characters") or []),
                CharacterProfile,
                cls._normalize_character,
            ),
            "relationships": cls._valid_items(
                (raw.get("relationships") or []),
                CharacterRelationship,
                cls._normalize_relationship,
            ),
            "world_setting": world_setting,
            "key_plots": cls._valid_items(
                (raw.get("key_plots") or raw.get("plot_points") or []),
                KeyPlot,
                cls._normalize_plot,
            ),
            "chapter_structure": cls._valid_items(
                (
                    raw.get("chapter_structure")
                    or raw.get("chapters_summary")
                    or raw.get("chapters")
                    or []
                ),
                ChapterAnalysis,
                cls._normalize_chapter,
            ),
        }

    @staticmethod
    def _valid_items(
        items: list,
        model_type: type[BaseModel],
        normalize,
    ) -> list[BaseModel]:
        valid = []
        for item in items:
            if not isinstance(item, dict):
                continue
            try:
                valid.append(model_type.model_validate(normalize(item)))
            except ValueError:
                continue
        return valid

    @staticmethod
    def _normalize_character(item: dict) -> dict:
        aliases = item.get("aliases") or item.get("alias") or []
        if isinstance(aliases, str):
            aliases = [aliases]
        return {
            "name": item.get("name") or item.get("character_name"),
            "role": item.get("role") or item.get("identity") or "character",
            "description": (
                item.get("description")
                or item.get("bio")
                or item.get("profile")
                or item.get("notes")
                or item.get("personality")
            ),
            "aliases": aliases,
        }

    @staticmethod
    def _normalize_relationship(item: dict) -> dict:
        source = item.get("source") or item.get("from") or item.get("source_name")
        target = item.get("target") or item.get("to") or item.get("target_name")
        relation = (
            item.get("relation")
            or item.get("relationship")
            or item.get("type")
            or "related"
        )
        return {
            "source": source,
            "target": target,
            "relation": relation,
            "description": (
                item.get("description")
                or item.get("notes")
                or item.get("summary")
                or relation
            ),
        }

    @staticmethod
    def _normalize_plot(item: dict) -> dict:
        importance = item.get("importance") or item.get("weight") or item.get("score") or 3
        try:
            importance = min(5, max(1, int(importance)))
        except (TypeError, ValueError):
            importance = 3
        return {
            "sequence": (
                item.get("sequence")
                or item.get("index")
                or item.get("chapter")
                or item.get("chapter_index")
            ),
            "summary": (
                item.get("summary")
                or item.get("description")
                or item.get("event")
                or item.get("plot")
                or item.get("content")
            ),
            "importance": importance,
        }

    @staticmethod
    def _normalize_chapter(item: dict) -> dict:
        return {
            "seq": (
                item.get("seq")
                or item.get("index")
                or item.get("chapter")
                or item.get("chapter_index")
            ),
            "title": item.get("title") or item.get("chapter_title"),
            "summary": (
                item.get("summary")
                or item.get("description")
                or item.get("content")
            ),
            "word_count": item.get("word_count") or 0,
        }
