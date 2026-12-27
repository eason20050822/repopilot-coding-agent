"""Bilingual hints shared across operations. They adjust prior weights only."""

from __future__ import annotations

import re

_TERMS = {
    "stale": r"\b(stale|cache\w*|refresh\w*|invalidat\w*|previous|outdated|old|unchanged)\b|缓存|旧值|过期|刷新|失效|之前|更新",
    "edge": r"\b(exact\w*|inclusive|exclusive|threshold|expire\w*|equal\w*|limit|minimum|maximum|boundary)\b|相等|正好|达到|边界|过期|等于|刚好|上限|下限",
    "last": r"\b(last|final|inclusive|through|endpoint\w*|omits?)\b|末尾|最后|漏掉|终点|含尾",
    "missing": r"\b(zero|empty|nulls?|false|0|blank|missing|unset|default\w*|override\w*|inherit\w*)\b|空值|缺省|默认|为零|覆盖|空串|缺失|继承",
    "identity": r"\b(alias\w*|share\w*|independent\w*|cop\w*|snapshot\w*|original|mutat\w*|changes?)\b|共享|独立|引用|副本|快照|修改",
    "order": r"\b(order\w*|sort\w*|first|last|stable|tie\w*|same|priorit\w*|simultaneous\w*)\b|同一|次序|顺序|排序|并列|优先|同时",
    "text": r"\b(case\w*|unicode|accent\w*|normaliz\w*|whitespace|space\w*)\b|大小写|字符|空白|空格|规范化",
    "literal": r"\b(literal\w*|punctuation|escap\w*|special|metacharacter\w*)\b|原样|字面|标点|转义|特殊字符",
    "invalid": r"\b(invalid|malformed|reject\w*|unexpected|validation|illegal|accept\w*|strict\w*)\b|非法|拒绝|无效|严格|校验|错误接受",
    "round": r"\b(round\w*|partial|remainder|ceil\w*|precision|fraction\w*)\b|不足|余数|取整|舍入|精度",
    "any": r"\b(any|either|optional|one of|at least one)\b|任意|一个即可|可选|至少一个|任一",
    "all": r"\b(all|both|every|required|must)\b|所有|同时|全部|每一个|都要",
    "atomic": r"\b(atomic\w*|rollback|undo|unchanged|intact|reject\w*|fail\w*)\b|回滚|原子|失败|不变|撤销",
    "time": r"\b(day\w*|duration\w*|hour\w*|minute\w*|second\w*|elapsed)\b|天|小时|秒|时长|时间差",
    "concurrent": r"\b(concurrent\w*|race\w*|cancel\w*|parallel\w*|overlap\w*|ongoing)\b|并发|竞态|取消|并行|同时",
    "duplicate": r"\b(duplicate\w*|unique|once|repeat\w*|again)\b|重复|去重|唯一|一次",
    "stream": r"\b(stream\w*|chunks?|iterator\w*|generator\w*|iterable\w*|packet\w*)\b|分块|迭代|生成器|流式",
    "flatten": r"\b(flat\w*|nested|element\w*|sublist\w*)\b|展平|嵌套|扁平|元素",
}


def concepts(issue: str) -> set[str]:
    return {key for key, pattern in _TERMS.items() if re.search(pattern, issue, re.I)}


def words(text: str) -> set[str]:
    parts = re.sub("([a-z])([A-Z])", r"\1 \2", text)
    return set(re.findall("[a-z][a-z0-9]+", parts.casefold())) - {
        "if",
        "for",
        "the",
        "self",
        "is",
        "it",
        "or",
        "and",
        "in",
        "else",
        "to",
        "as",
        "with",
        "by",
        "this",
        "of",
        "return",
        "def",
        "not",
    }
