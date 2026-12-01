"""Generated script Markdown must contain the requested episode sequence."""

from app.ai.services.markdown import (
    script_episode_numbers,
    validate_script_episode_count,
)


def test_episode_numbers_support_arabic_and_chinese_numerals() -> None:
    markdown = "\n".join(
        [
            "# 剧本",
            "## 第1集 开始",
            "## 第2集 发展",
            "## 第三集 转折",
            "## 第十集 高潮",
        ]
    )

    assert script_episode_numbers(markdown) == [1, 2, 3, 10]


def test_incomplete_episode_sequence_is_rejected() -> None:
    markdown = "# 剧本\n\n## 第1集 开始\n\n## 第2集 发展\n\n## 第3集 转折\n\n## 第4集 结尾"

    valid, numbers = validate_script_episode_count(markdown, 20)

    assert valid is False
    assert numbers == [1, 2, 3, 4]


def test_complete_episode_sequence_is_accepted() -> None:
    markdown = "# 剧本\n" + "\n".join(
        f"## 第{number}集 标题" for number in range(1, 21)
    )

    valid, numbers = validate_script_episode_count(markdown, 20)

    assert valid is True
    assert numbers == list(range(1, 21))
