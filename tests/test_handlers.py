"""Handler-level tests: real PTB Update objects driven against fake bots."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from telegram import CallbackQuery, Chat, Message, Update, User

from database import user_repository as users


def make_user(user_id: int = 1, username: str = "tester", first_name: str = "Test") -> User:
    return User(id=user_id, first_name=first_name, is_bot=False, username=username)


def make_update(
    *,
    user: User | None = None,
    message: Message | None = None,
    callback: CallbackQuery | None = None,
) -> Update:
    update = Update(update_id=100, message=message, callback_query=callback)
    update._effective_user = user or make_user()  # type: ignore[attr-defined]
    update._effective_chat = Chat(id=(user or make_user()).id, type="private")  # type: ignore[attr-defined]
    return update


def fake_message(text: str | None = None, message_id: int = 50) -> MagicMock:
    message = MagicMock(spec=Message)
    message.text = text
    message.message_id = message_id
    message.id = message_id
    message.chat_id = 1
    message.photo = None
    message.audio = None
    message.forward_origin = None
    message.delete = AsyncMock()
    message.reply_text = AsyncMock(return_value=MagicMock(message_id=51, delete=AsyncMock()))
    message.reply_photo = AsyncMock(return_value=MagicMock(message_id=52))
    return message


def fake_query(data: str, message: MagicMock | None = None, user: User | None = None) -> MagicMock:
    query = MagicMock(spec=CallbackQuery)
    query.data = data
    query.from_user = user or make_user()
    query.answer = AsyncMock()
    query.edit_message_text = AsyncMock(return_value=MagicMock(message_id=60))
    query.edit_message_reply_markup = AsyncMock()
    query.edit_message_caption = AsyncMock()
    query.edit_message_media = AsyncMock()
    query.message = message or MagicMock(message_id=60, photo=None, delete=AsyncMock(), reply_text=AsyncMock())
    return query


def fake_context(bot: MagicMock, user_data: dict | None = None) -> MagicMock:
    context = MagicMock()
    context.bot = bot
    context.user_data = {} if user_data is None else user_data
    context.bot_data = {}
    return context


# ---------------------------------------------------------------------------


async def test_start_registers_user_and_greets(db_path, fake_bot):
    from handlers import start

    update = make_update(user=make_user(7, "ali", "Ali"))
    context = fake_context(fake_bot)
    await start.start(update, context)

    assert users.get_user_info(7) is not None
    fake_bot.send_message.assert_awaited()
    # No language yet -> language picker (text is the 2nd positional argument)
    assert "زبان" in fake_bot.send_message.await_args.args[1]


async def test_language_selection_then_menu(db_path, fake_bot):
    from handlers import start

    user = make_user(8)
    users.add_user(8, "u", "U")
    query = fake_query("set_lang_en", user=user)
    update = make_update(user=user, callback=query)
    context = fake_context(fake_bot)
    await start.initial_language_selection(update, context)

    assert users.get_user_language(8) == "en"
    query.answer.assert_awaited()


async def test_unsupported_language_ignored(db_path, fake_bot):
    from handlers import start

    update = make_update(callback=fake_query("set_lang_xx"))
    await start.initial_language_selection(update, fake_context(fake_bot))
    assert users.get_user_language(1) == "fa"


async def test_force_join_fails_open_when_channel_uncheckable(db_path, fake_bot):
    from handlers import start

    users.add_locked_channel(-100999, "Ghost", "https://t.me/ghost")
    fake_bot.get_chat_member = AsyncMock(side_effect=Exception("bot is not a member"))
    update = make_update()
    assert await start.check_membership(update, fake_context(fake_bot)) is True


async def test_force_join_blocks_when_user_left(db_path, fake_bot):
    from handlers import start

    users.add_locked_channel(-100999, "Sponsored", "https://t.me/sponsored")
    member = MagicMock(status="left")
    fake_bot.get_chat_member = AsyncMock(return_value=member)
    update = make_update(message=fake_message())
    assert await start.check_membership(update, fake_context(fake_bot)) is False


async def test_markdown_escaping_of_user_values():
    from ui.markdown import md

    assert md("a_b*c`d[e") == "a\\_b\\*c\\`d\\[e"
    assert md(None) == ""


async def test_settings_preset_stored_and_read(db_path, fake_bot):
    from handlers import settings

    query = fake_query("set_preset_artist")
    update = make_update(callback=query)
    context = fake_context(fake_bot)
    await settings.settings_callback(update, context)
    assert context.user_data["target_preset"] == "artist"

    message = fake_message("My Artist")
    update2 = make_update(message=message)
    await settings.receive_preset_value(update2, context)
    assert users.get_user_presets(1) == {"artist": "My Artist"}


async def test_settings_invalid_year_rejected(db_path, fake_bot):
    from handlers import settings

    context = fake_context(fake_bot, {"target_preset": "year"})
    update = make_update(message=fake_message("12"))
    state = await settings.receive_preset_value(update, context)
    assert users.get_user_presets(1) == {}
    assert state == settings.WAITING_PRESET_VALUE


async def test_admin_panel_rejects_non_admin(db_path, fake_bot):
    from handlers import admin

    application = MagicMock()
    application.bot_data = {"admin_ids": frozenset({999})}
    context = fake_context(fake_bot)
    context.application = application
    update = make_update(user=make_user(5), message=fake_message("/admin"))
    assert await admin.admin_panel(update, context) == -1  # ConversationHandler.END


async def test_admin_panel_accepts_admin(db_path, fake_bot):
    from handlers import admin

    application = MagicMock()
    application.bot_data = {"admin_ids": frozenset({5})}
    context = fake_context(fake_bot)
    context.application = application
    update = make_update(user=make_user(5), message=fake_message("/admin"))
    state = await admin.admin_panel(update, context)
    assert state == admin.ADMIN_MENU
