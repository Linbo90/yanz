import os
import logging
from datetime import timedelta

import psycopg
from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ChatPermissions,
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
logger = logging.getLogger(__name__)

BOT_TOKEN = os.getenv("BOT_TOKEN")
DATABASE_URL = os.getenv("DATABASE_URL")

# 你的群组 ID
GROUP_ID = -1002578064977

# 正确答案
CORRECT_ANSWER = "20"

# 按钮
keyboard = InlineKeyboardMarkup([
    [InlineKeyboardButton("30", callback_data="30")],
    [InlineKeyboardButton("60", callback_data="60")],
    [InlineKeyboardButton("20", callback_data="20")],
])

# 全开权限：用于解除禁言
FULL_PERMISSIONS = ChatPermissions(
    can_send_messages=True,
    can_send_audios=True,
    can_send_documents=True,
    can_send_photos=True,
    can_send_videos=True,
    can_send_video_notes=True,
    can_send_voice_notes=True,
    can_send_polls=True,
    can_send_other_messages=True,
    can_add_web_page_previews=True,
    can_change_info=False,
    can_invite_users=False,
    can_pin_messages=False,
)

# 全禁权限：用于禁言
NO_PERMISSIONS = ChatPermissions(
    can_send_messages=False,
    can_send_audios=False,
    can_send_documents=False,
    can_send_photos=False,
    can_send_videos=False,
    can_send_video_notes=False,
    can_send_voice_notes=False,
    can_send_polls=False,
    can_send_other_messages=False,
    can_add_web_page_previews=False,
    can_change_info=False,
    can_invite_users=False,
    can_pin_messages=False,
)

def get_db_connection():
    conn = psycopg.connect(
        DATABASE_URL,
        sslmode="require",
        connect_timeout=10
    )
    conn.autocommit = True
    return conn

def init_db():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
    CREATE TABLE IF NOT EXISTS join_requests (
        user_id BIGINT PRIMARY KEY,
        chat_id BIGINT NOT NULL,
        status VARCHAR(20) DEFAULT 'pending',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    cur.close()
    conn.close()

async def join_request(update: Update, context: ContextTypes.DEFAULT_TYPE):
    request = update.chat_join_request
    user_id = request.from_user.id
    chat_id = request.chat.id

    try:
        conn = get_db_connection()
        cur = conn.cursor()

        cur.execute(
            """
            INSERT INTO join_requests (user_id, chat_id, status, created_at)
            VALUES (%s, %s, 'pending', CURRENT_TIMESTAMP)
            ON CONFLICT (user_id)
            DO UPDATE SET
                chat_id = EXCLUDED.chat_id,
                status = 'pending',
                created_at = CURRENT_TIMESTAMP
            """,
            (user_id, chat_id)
        )

        cur.close()
        conn.close()

        await context.bot.send_message(
            chat_id=request.user_chat_id,
            text=(
                "🔐 入群验证\n\n"
                "为了防止垃圾信息，我们需要确认您不是机器人。\n\n"
                "请在24小时内完成验证便可加入 @GBJL88\n\n"
                "15+5=？"
            ),
            reply_markup=keyboard
        )

    except Exception as e:
        logger.error(f"发送验证失败: {e}")

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id

    try:
        conn = get_db_connection()
        cur = conn.cursor()

        cur.execute(
            "SELECT chat_id, status FROM join_requests WHERE user_id=%s",
            (user_id,)
        )
        row = cur.fetchone()

        if not row:
            cur.close()
            conn.close()
            await query.edit_message_text(
                "⚠️ 未找到你的验证记录，请重新申请入群后再试。"
            )
            return

        chat_id, status = row

        if query.data != CORRECT_ANSWER:
            cur.close()
            conn.close()
            await query.edit_message_text(
                text=(
                    "❌ 回答错误\n\n"
                    "请重新选择正确答案\n\n"
                    "为了防止垃圾信息，我们需要确认您不是机器人。\n\n"
                    "请在24小时内完成验证便可加入 @GBJL88\n\n"
                    "15+5=？"
                ),
                reply_markup=keyboard
            )
            return

        # 答对了
        if status == "pending":
            # 正常情况：还在等待审核，直接批准入群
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
                logger.error(f"审批失败: {e}")
                await query.edit_message_text(
                    "⚠️ 系统临时错误，请稍后重新申请入群"
                )

        elif status == "muted":
            # 已经超时自动放行并禁言，现在答对后解除禁言
            try:
                await context.bot.restrict_chat_member(
                    chat_id=chat_id,
                    user_id=user_id,
                    permissions=FULL_PERMISSIONS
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
                    "已解除禁言，你现在可以正常发言了\n\n"
                    "欢迎加入 @GBJL88"
                )

            except Exception as e:
                logger.error(f"解除禁言失败: {e}")
                await query.edit_message_text(
                    "✅ 验证已通过，但解除禁言时出现问题，请联系管理员。"
                )

        elif status == "approved":
            await query.edit_message_text(
                "✅ 你已经完成验证了，无需重复操作。"
            )

        else:
            await query.edit_message_text(
                "⚠️ 当前状态异常，请联系管理员。"
            )

        cur.close()
        conn.close()

    except Exception as e:
        logger.error(f"按钮处理失败: {e}")
        try:
            await query.edit_message_text(
                "⚠️ 系统错误，请稍后再试。"
            )
        except Exception:
            pass

async def check_expired_users(context: ContextTypes.DEFAULT_TYPE):
    """
    每隔一段时间检查一次：
    24小时内没完成验证的用户，自动同意进群并禁言
    """
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        cur.execute("""
            SELECT user_id, chat_id
            FROM join_requests
            WHERE status='pending'
              AND created_at < NOW() - INTERVAL '24 hours'
        """)

        rows = cur.fetchall()

        for user_id, chat_id in rows:
            try:
                # 先同意入群
                await context.bot.approve_chat_join_request(
                    chat_id=chat_id,
                    user_id=user_id
                )

                # 再禁言
                await context.bot.restrict_chat_member(
                    chat_id=chat_id,
                    user_id=user_id,
                    permissions=NO_PERMISSIONS
                )

                cur.execute("""
                    UPDATE join_requests
                    SET status='muted'
                    WHERE user_id=%s
                """, (user_id,))

                logger.info(f"用户 {user_id} 超时未验证，已自动同意并禁言")

            except Exception as e:
                logger.error(f"处理超时用户失败 user_id={user_id}: {e}")

        cur.close()
        conn.close()

    except Exception as e:
        logger.error(f"超时检查失败: {e}")

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    logger.error(f"发生错误: {context.error}", exc_info=context.error)

def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN 未设置")
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL 未设置")

    init_db()

    app = Application.builder()\
        .token(BOT_TOKEN)\
        .connect_timeout(30)\
        .read_timeout(30)\
        .write_timeout(30)\
        .build()

    app.add_handler(ChatJoinRequestHandler(join_request))
    app.add_handler(CallbackQueryHandler(button_callback))
    app.add_error_handler(error_handler)

    if app.job_queue is not None:
        app.job_queue.run_repeating(
            check_expired_users,
            interval=300,   # 每 5 分钟检查一次
            first=60        # 启动 60 秒后第一次执行
        )
    else:
        logger.warning("JobQueue 不可用，超时检查不会自动运行。")

    app.run_polling(
        allowed_updates=["chat_join_request", "callback_query"],
        drop_pending_updates=True,
        poll_interval=1,
        timeout=30,
        bootstrap_retries=-1
    )

if __name__ == "__main__":
    main()