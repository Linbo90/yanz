import os
import logging
import psycopg

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)

from telegram.ext import (
    Application,
    ChatJoinRequestHandler,
    CallbackQueryHandler,
    ContextTypes,
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)

BOT_TOKEN = os.getenv("BOT_TOKEN")
DATABASE_URL = os.getenv("DATABASE_URL")

GROUP_ID = -1002578064977
CORRECT_ANSWER = "20"

# PostgreSQL
conn = psycopg.connect(
    DATABASE_URL,
    sslmode="require"
)
conn.autocommit = True
cur = conn.cursor()

cur.execute("""
CREATE TABLE IF NOT EXISTS join_requests (
    user_id BIGINT PRIMARY KEY,
    chat_id BIGINT NOT NULL,
    status VARCHAR(20) DEFAULT 'pending',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)
""")

keyboard = InlineKeyboardMarkup([
    [InlineKeyboardButton("31", callback_data="31")],
    [InlineKeyboardButton("35", callback_data="35")],
    [InlineKeyboardButton("20", callback_data="20")],
])


async def join_request(update: Update, context: ContextTypes.DEFAULT_TYPE):
    request = update.chat_join_request

    user_id = request.from_user.id

    cur.execute(
        """
        INSERT INTO join_requests (user_id, chat_id, status)
        VALUES (%s,%s,'pending')
        ON CONFLICT (user_id)
        DO UPDATE SET
            chat_id = EXCLUDED.chat_id,
            status = 'pending'
        """,
        (user_id, request.chat.id)
    )

    try:
        await context.bot.send_message(
            chat_id=request.user_chat_id,
            text=(
                "🔐 入群验证\n\n"
                "15+5等于多少？\n\n"
                "完成验证后便可加入 @GBJL88"
            ),
            reply_markup=keyboard
        )
    except Exception as e:
        logging.error(f"发送验证失败: {e}")


async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id

    if query.data == CORRECT_ANSWER:

        cur.execute(
            "SELECT chat_id FROM join_requests WHERE user_id=%s",
            (user_id,)
        )

        row = cur.fetchone()

        if row:
            chat_id = row[0]

            try:
                await context.bot.approve_chat_join_request(
                    chat_id=chat_id,
                    user_id=user_id
                )

                cur.execute(
                    """
                    UPDATE join_requests
                    SET status='approved'
                    WHERE user_id=%s
                    """,
                    (user_id,)
                )

                await query.edit_message_text(
                    "✅ 验证通过\n\n"
                    "已自动同意加入群组\n\n"
                    "欢迎加入 @GBJL88"
                )

            except Exception as e:
                logging.error(f"审批失败: {e}")

    else:

        await query.edit_message_text(
            text=(
                "❌ 回答错误\n\n"
                "请重新选择正确答案\n\n"
                "15+5等于多少？\n\n"
                "完成验证后便可加入 @GBJL88"
            ),
            reply_markup=keyboard
        )


def main():
    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(ChatJoinRequestHandler(join_request))
    app.add_handler(CallbackQueryHandler(button_callback))

    app.run_polling(
        allowed_updates=[
            "chat_join_request",
            "callback_query"
        ]
    )


if __name__ == "__main__":
    main()