"""Keyboard factories shared by all handlers."""

from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup


def button(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text, callback_data=data)


def main_menu(get_text) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [button(get_text("search_btn"), "search_song")],
            [
                button(get_text("help_btn"), "help"),
                InlineKeyboardButton(get_text("channel_btn"), url="https://t.me/VoidSuspended"),
            ],
            [button(get_text("settings_btn"), "open_settings")],
            [InlineKeyboardButton(get_text("support_btn"), url="https://t.me/A_HZ81")],
        ]
    )


def language_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                button("🇮🇷 فارسی", "set_lang_fa"),
                button("🇺🇸 English", "set_lang_en"),
            ]
        ]
    )


def back_row(text: str, data: str) -> list[InlineKeyboardButton]:
    return [button(text, data)]


def force_join_keyboard(unjoined: list[tuple[str, str]]) -> InlineKeyboardMarkup:
    rows = []
    for title, link in unjoined:
        display = title if len(title) <= 25 else title[:22] + "..."
        rows.append([InlineKeyboardButton(f"📣 {display}", url=link)])
    rows.append([button("🔄 بررسی عضویت", "check_join_status")])
    return InlineKeyboardMarkup(rows)


def platform_menu(get_text, platform: str) -> InlineKeyboardMarkup:
    """Standard download keyboard: edit/direct buttons for one platform."""
    p = platform
    return InlineKeyboardMarkup(
        [
            [
                button(get_text(f"{p}_edit_320"), f"{p}dl_edit_320"),
                button(get_text(f"{p}_edit_128"), f"{p}dl_edit_128"),
            ],
            [
                button(get_text(f"{p}_dir_320"), f"{p}dl_dir_320"),
                button(get_text(f"{p}_dir_128"), f"{p}dl_dir_128"),
            ],
            [button(get_text("btn_cancel"), "cancel")],
        ]
    )
