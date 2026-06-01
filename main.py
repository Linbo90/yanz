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
logger = logging.getLogger(__name__)

BOT_TOKEN = os.getenv("BOT_TOKEN")
DATABASE_URL = os.getenv("DATABASE_URL")
GROUP_ID = -1002578064977
CORRECT_ANSWER = "20"

# 全局数据库连接函数（自动重连）
def get_db_connection():
    conn = psycopg.connect(
        DATABASE_URL,
        sslmode="require",
        connect_timeout=10
    )
    conn.autocommit = True
    return conn

# 初始化数据库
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

keyboard = InlineKeyboardMarkup([
    [InlineKeyboardButton("31", callback_data="31")],
    [InlineKeyboardButton("35", callback_data="35")],
    [InlineKeyboardButton("20", callback_data="20")],
])

async def join_request(update: Update, context: ContextTypes.DEFAULT_TYPE):
    request = update.chat_join_request
    user_id = request.from_user.id
    
    try:
        conn = get_db_connection()
        cur = conn.cursor()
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
        cur.close()
        conn.close()
        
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
        logger.error(f"发送验证失败: {e}")

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    
    if query.data == CORRECT_ANSWER:
        try:
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute(
                "SELECT chat_id FROM join_requests WHERE user_id=%s",
                (user_id,)
            )
            row = cur.fetchone()
            
            if row:
                chat_id = row[0]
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
            
            cur.close()
            conn.close()
        except Exception as e:
            logger.error(f"审批失败: {e}")
            await query.edit_message_text(
                "⚠️ 系统临时错误，请稍后重新申请入群"
            )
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

# 全局错误处理
async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    logger.error(f"发生错误: {context.error}", exc_info=context.error)

def main():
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
    
    # 启用自动重连，无限重试
    app.run_polling(
        allowed_updates=["chat_join_request", "callback_query"],
        drop_pending_updates=True,
        poll_interval=1,
        timeout=30,
        bootstrap_retries=-1
    )

if __name__ == "__main__":
    main()
