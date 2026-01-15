# -*- coding: utf-8 -*-
"""
Telegram 群發機器人 - webhook 版本（適合 Render / Railway 等平台）
"""

import asyncio
import json
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Set, Dict, Any

from zoneinfo import ZoneInfo

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.error import TelegramError, Forbidden, BadRequest, RetryAfter
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# ==================== 配置 ====================
BOT_TOKEN = os.environ.get("BOT_TOKEN")  # 從環境變數讀取，不要寫死在程式碼裡

if not BOT_TOKEN:
    raise ValueError("缺少 BOT_TOKEN 環境變數！請在 Render 設定中加入")

# 管理員 ID（只有這些人能用群發、定時等功能）
ADMIN_IDS: Set[int] = {你的管理員ID這裡}  # ← 改成你的 Telegram ID，例如 123456789

# 文件儲存
CHAT_IDS_FILE = Path("chat_ids.txt")
JOBS_FILE     = Path("jobs.json")

# /start 用的圖片（本地路徑，Render 會從 repo 讀取）
START_PICTURE_PATH = Path("stake_promo.jpg")  # ← 把圖片檔也上傳到 repo 根目錄

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ==================== 資料 ====================
chat_ids: Set[int] = set()
scheduled_jobs: Dict[str, Dict[str, Any]] = {}

def load_chat_ids():
    global chat_ids
    if CHAT_IDS_FILE.exists():
        with CHAT_IDS_FILE.open("r", encoding="utf-8") as f:
            chat_ids = {int(line.strip()) for line in f if line.strip().isdigit()}

def save_chat_ids():
    with CHAT_IDS_FILE.open("w", encoding="utf-8") as f:
        for cid in sorted(chat_ids):
            f.write(f"{cid}\n")

def load_jobs():
    global scheduled_jobs
    if not JOBS_FILE.exists() or JOBS_FILE.stat().st_size == 0:
        scheduled_jobs = {}
        save_jobs()
        logger.info("jobs.json 不存在或為空，已初始化")
        return

    try:
        with JOBS_FILE.open("r", encoding="utf-8") as f:
            content = f.read().strip()
            if not content:
                scheduled_jobs = {}
            else:
                scheduled_jobs = json.loads(content)
    except json.JSONDecodeError:
        logger.error("jobs.json 格式錯誤，已重置為空")
        scheduled_jobs = {}
        save_jobs()

def save_jobs():
    with JOBS_FILE.open("w", encoding="utf-8") as f:
        json.dump(scheduled_jobs, f, ensure_ascii=False, indent=2)

# ==================== 通用群發函數 ====================
async def send_to_all(context: ContextTypes.DEFAULT_TYPE, text: str = None, photo_path: str = None, caption: str = None):
    success = 0
    fail = 0
    to_remove = []

    tz = ZoneInfo("Asia/Hong_Kong")

    for cid in list(chat_ids):
        try:
            if photo_path:
                await context.bot.send_photo(
                    chat_id=cid,
                    photo=Path(photo_path).open("rb"),
                    caption=caption or " ",
                    parse_mode=ParseMode.HTML,
                )
            else:
                await context.bot.send_message(
                    chat_id=cid,
                    text=text,
                    parse_mode=ParseMode.HTML,
                    disable_web_page_preview=True,
                )
            success += 1

        except Forbidden as e:
            logger.warning(f"Forbidden → 移除 {cid} | {e.message}")
            to_remove.append(cid)
            fail += 1

        except BadRequest as e:
            err_str = str(e).lower()
            if "chat not found" in err_str or "invalid" in err_str:
                logger.warning(f"無效聊天 → 移除 {cid} | {e}")
                to_remove.append(cid)
            fail += 1

        except RetryAfter as e:
            logger.warning(f"Flood wait {e.retry_after}s → 跳過 {cid}")
            await asyncio.sleep(e.retry_after + 1)
            fail += 1

        except TelegramError as e:
            logger.error(f"TelegramError {cid} | {e}")
            fail += 1

        except Exception as e:
            logger.exception(f"未知錯誤 {cid}")
            fail += 1

        await asyncio.sleep(0.07)

    removed = 0
    for cid in to_remove:
        if chat_ids.discard(cid):
            removed += 1

    if removed > 0:
        save_chat_ids()
        logger.info(f"本次移除 {removed} 個無效聊天")

    logger.info(f"群發完成 | 成功:{success} | 失敗:{fail} | 剩餘:{len(chat_ids)} | 移除:{removed}")
    return success, fail

# ==================== 每小時整點群發 ====================
async def hourly_promo(context: ContextTypes.DEFAULT_TYPE):
    now = datetime.now(ZoneInfo("Asia/Hong_Kong"))
    if now.minute != 0:
        return

    message = (
        "📦 Your 200% Deposit Bonus Of the New Year 2026 🎉🍾 Is Ready to Claim!\n"
        "Don't wait.\n"
        "Click /start to secure your exclusive Bonus and enjoy it before it expires."
    )

    success, fail = await send_to_all(context, text=message)
    logger.info(f"整點促銷 | {now.strftime('%Y-%m-%d %H:%M')} | 成功:{success} 失敗:{fail}")

# ==================== /start 命令 ====================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    chat_ids.add(chat_id)
    save_chat_ids()

    text = (
        "🔹 The Stake Bot provides daily Codes and Bonuses.\n"
        "🔹 Get exclusive promotions regardless of Rank or VIP level.\n"
        "🔹 Contact Stake Customer Support without waiting times.\n\n"
        "[Stake](https://stake.com/) • [Telegram](https://t.me/Stakesupport_casino) • "
        "[Twitter](https://x.com/Stake) • [Support](https://t.me/Stakesupport_casino) • "
        "[Affiliate](https://stake.com/de/affiliate/overview) • [Forum](https://stakecommunity.com/)"
    )

    keyboard = [
        [InlineKeyboardButton("💰 Claim Bonus", url="https://stake.com/")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    if not START_PICTURE_PATH.is_file():
        await update.message.reply_text(
            text,
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=reply_markup,
            disable_web_page_preview=True
        )
        return

    await update.message.reply_photo(
        photo=START_PICTURE_PATH.open("rb"),
        caption=text,
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=reply_markup
    )

# ==================== 手動群發 ====================
async def broadcast_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("無權限")
        return
    if not context.args:
        await update.message.reply_text("用法：/broadcast 內容")
        return

    text = " ".join(context.args)
    success, fail = await send_to_all(context, text=text)
    await update.message.reply_text(f"群發完成！成功:{success} 失敗:{fail}")

async def broadcast_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("無權限")
        return
    if len(context.args) < 2:
        await update.message.reply_text("用法：/broadcast_photo 圖片路徑 說明文字")
        return

    photo_path = context.args[0]
    caption = " ".join(context.args[1:])

    if not Path(photo_path).is_file():
        await update.message.reply_text(f"圖片不存在：{photo_path}")
        return

    success, fail = await send_to_all(context, photo_path=photo_path, caption=caption)
    await update.message.reply_text(f"圖片群發完成！成功:{success} 失敗:{fail}")

# ==================== Webhook 啟動 ====================
def main():
    load_chat_ids()
    load_jobs()
    logger.info(f"啟動載入：{len(chat_ids)} 個聊天 | {len(scheduled_jobs)} 個定時任務")

    application = Application.builder().token(BOT_TOKEN).build()

    # 命令
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("broadcast", broadcast_text))
    application.add_handler(CommandHandler("broadcast_photo", broadcast_photo))

    # 自動記錄新聊天
    application.add_handler(
        MessageHandler(filters.ALL & ~filters.COMMAND, start),
        group=99
    )

    # 每小時整點促銷
    application.job_queue.run_repeating(
        callback=hourly_promo,
        interval=60,
        first=10,
        name="hourly_promo_job"
    )

    # webhook 設定
    PORT = int(os.environ.get("PORT", 8443))
    WEBHOOK_URL = os.environ.get("WEBHOOK_URL")

    if not WEBHOOK_URL:
        raise ValueError("缺少 WEBHOOK_URL 環境變數！")

    webhook_path = "/webhook"
    webhook_url = f"{WEBHOOK_URL.rstrip('/')}{webhook_path}"

    # 設定 webhook
    application.bot.set_webhook(url=webhook_url)

    logger.info(f"Webhook 已設定為：{webhook_url}")

    # 啟動 webhook
    application.run_webhook(
        listen="0.0.0.0",
        port=PORT,
        url_path=webhook_path,
        webhook_url=webhook_url,
        drop_pending_updates=True,
    )

if __name__ == "__main__":
    main()
