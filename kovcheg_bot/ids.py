"""Идентификаторы людей из разных мессенджеров в одной базе.
Telegram-id положительные, MAX-id хранятся со знаком минус: так они не пересекаются.
"""
from __future__ import annotations


def max_uid(user_id: int) -> int:
    return -abs(int(user_id))


def raw_id(uid: int) -> int:
    return abs(int(uid))


def platform_of(uid: int) -> str:
    return "MAX" if uid < 0 else "Telegram"
