import os
import logging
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
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.getenv("BOT_TOKEN")
DATABASE_URL = os.getenv("DATABASE_URL")

CORRECT_ANSWER = "20"

KEYBOARD = InlineKeyboardMarkup([
    [InlineKeyboardButton("30", callback_data="30")],
    [InlineKeyboardButton("60", callback_data="60")],
    [InlineKeyboardButton("20", callback_data="20")],
])

# 解除禁言时使用：所有权限都开放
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
    can_change_info=True,
    can_invite_users=True,
    can_pin_messages=True,
    can_manage_topics=True,
)

# 禁言时使用：全部关闭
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
    can_manage_topics=False,
)

def get_db_connection():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL 未设置")

    conn = psycopg.connect(
        DATABASE_URL,
        sslmode="require",
        connect_timeout=10,
    )
    conn.autocommit = True
    return conn

def init_db():
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS join_requests (
                    user_id BIGINT PRIMARY KEY,
                    chat_id BIGINT NOT NULL,
                    status VARCHAR(20) NOT NULL DEFAULT 'pending',
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
            """)
            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_join_requests_status_created_at
                ON join_requests (status, created_at)
            """)

async def send_verification_dm(context: ContextTypes.DEFAULT_TYPE, user_chat_id: int):
    await context.bot.send_message(
        chat_id=user_chat_id,
        text=(
            "🔐 入群验证\n\n"
            "为了防止垃圾信息，我们需要确认您不是机器人。\n\n"
            "请在24小时内完成验证便可加入 @GBJL88\n\n"
            "15+5=？"
        ),
        reply_markup=KEYBOARD,
    )

async def join_request(update: Update, context: ContextTypes.DEFAULT_TYPE):
    request = update.chat_join_request
    user_id = request.from_user.id
    chat_id = request.chat.id

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO join_requests (user_id, chat_id, status, created_at)
                    VALUES (%s, %s, 'pending', NOW())
                    ON CONFLICT (user_id)
                    DO UPDATE SET
                        chat_id = EXCLUDED.chat_id,
                        status = 'pending',
                        created_at = NOW()
                    """,
                    (user_id, chat_id),
                )

        await send_verification_dm(context, request.user_chat_id)

    except Exception as e:
        logger.exception("发送验证失败: %s", e)

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query is None:
        return

    await query.answer()
    user_id = query.from_user.id
    answer = str(query.data)

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT chat_id, status FROM join_requests WHERE user_id=%s",
                    (user_id,),
                )
                row = cur.fetchone()

                if not row:
                    await query.edit_message_text(
                        "⚠️ 未找到你的验证记录，请重新申请入群后再试。"
                    )
                    return

                chat_id, status = row

                if answer != CORRECT_ANSWER:
                    await query.edit_message_text(
                        text=(
                            "❌ 回答错误\n\n"
                            "请重新选择正确答案\n\n"
                            "为了防止垃圾信息，我们需要确认您不是机器人。\n\n"
                            "请在24小时内完成验证便可加入 @GBJL88\n\n"
                            "15+5=？"
                        ),
                        reply_markup=KEYBOARD,
                    )
                    return

                if status == "approved":
                    await query.edit_message_text(
                        "✅ 你已经完成验证了，无需重复操作。"
                    )
                    return

                if status == "pending":
                    try:
                        await context.bot.approve_chat_join_request(
                            chat_id=chat_id,
                            user_id=user_id,
                        )
                        cur.execute(
                            """
                            UPDATE join_requests
                            SET status='approved'
                            WHERE user_id=%s
                            """,
                            (user_id,),
                        )
                        await query.edit_message_text(
                            "✅ 验证通过\n\n"
                            "已自动同意加入群组\n\n"
                            "欢迎加入 @GBJL88"
                        )
                        return
                    except Exception as e:
                        logger.exception("审批失败: %s", e)
                        await query.edit_message_text(
                            "⚠️ 系统临时错误，请稍后重新申请入群"
                        )
                        return

                if status == "muted":
                    try:
                        await context.bot.restrict_chat_member(
                            chat_id=chat_id,
                            user_id=user_id,
                            permissions=FULL_PERMISSIONS,
                        )
                        cur.execute(
                            """
                            UPDATE join_requests
                            SET status='approved'
                            WHERE user_id=%s
                            """,
                            (user_id,),
                        )
                        await query.edit_message_text(
                            "✅ 验证通过\n\n"
                            "已解除禁言，你现在可以正常发言了\n\n"
                            "欢迎加入 @GBJL88"
                        )
                        return
                    except Exception as e:
                        logger.exception("解除禁言失败: %s", e)
                        await query.edit_message_text(
                            "✅ 验证已通过，但解除禁言时出现问题，请联系管理员。"
                        )
                        return

                await query.edit_message_text(
                    "⚠️ 当前状态异常，请联系管理员。"
                )

    except Exception as e:
        logger.exception("按钮处理失败: %s", e)
        try:
            await query.edit_message_text("⚠️ 系统错误，请稍后再试。")
        except Exception:
            pass

async def check_expired_users(context: ContextTypes.DEFAULT_TYPE):
    """
    扫描所有超过 24 小时仍未验证的申请：
    先批准入群，再禁言。
    """
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT user_id, chat_id
                    FROM join_requests
                    WHERE status='pending'
                      AND created_at < NOW() - INTERVAL '24 hours'
                    """
                )
                rows = cur.fetchall()

                for user_id, chat_id in rows:
                    try:
                        await context.bot.approve_chat_join_request(
                            chat_id=chat_id,
                            user_id=user_id,
                        )

                        # 先标记为 approved，避免重复处理
                        cur.execute(
                            """
                            UPDATE join_requests
                            SET status='approved'
                            WHERE user_id=%s
                            """,
                            (user_id,),
                        )

                        try:
                            await context.bot.restrict_chat_member(
                                chat_id=chat_id,
                                user_id=user_id,
                                permissions=NO_PERMISSIONS,
                            )
                            cur.execute(
                                """
                                UPDATE join_requests
                                SET status='muted'
                                WHERE user_id=%s
                                """,
                                (user_id,),
                            )
                            logger.info("用户 %s 超时未验证，已自动同意并禁言", user_id)
                        except Exception as mute_error:
                            logger.exception(
                                "用户 %s 已批准，但禁言失败: %s",
                                user_id,
                                mute_error,
                            )

                    except Exception as e:
                        logger.exception("处理超时用户失败 user_id=%s: %s", user_id, e)

    except Exception as e:
        logger.exception("超时检查失败: %s", e)

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    logger.exception("发生错误: %s", context.error)

def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN 未设置")
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL 未设置")

    init_db()

    app = Application.builder() \
        .token(BOT_TOKEN) \
        .connect_timeout(30) \
        .read_timeout(30) \
        .write_timeout(30) \
        .build()

    app.add_handler(ChatJoinRequestHandler(join_request))
    app.add_handler(CallbackQueryHandler(button_callback))
    app.add_error_handler(error_handler)

    if app.job_queue is None:
        raise RuntimeError(
            "JobQueue 不可用。请安装 python-telegram-bot[job-queue]==21.10"
        )

    app.job_queue.run_repeating(
        check_expired_users,
        interval=300,
        first=60,
    )

    app.run_polling(
        allowed_updates=["chat_join_request", "callback_query"],
        drop_pending_updates=True,
        poll_interval=1,
        timeout=30,
        bootstrap_retries=-1,
    )

if __name__ == "__main__":
    main()