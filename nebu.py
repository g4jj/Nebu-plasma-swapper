import logging
import asyncio
import random
from urllib.parse import quote

import requests
from telegram import (
    Update,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    KeyboardButton,
)
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

# ================= CONFIG =================
BOT_TOKEN = "8513977107:AAEXbc3OQ0Nts8Tsa67WMgOH-RnDIp2-Cbg"
RAW_TICKET = "19589545,5250771988944878795-29,GIZCSt0c07/7yYWJ4k4WCwfX7eUfYcAZGak/+FU9YdnKEWe+tIPHa5/Wop0+skyMBKKCtASuj4vZynw0HJPmBDNtHQQHc/8dnsJSus6aU7SihX40VggqDEsTNmf1B8GB/MUgmtcqae7Afd+/XCi8M9x80SgAuOIeulF6zueUatM="

API_BASE = "https://www.simplicialsoftware.com/api/account"
VERSION = "1313"
GAME = "Nebulous"
CHUNK_SIZE = 1_000_000          # 1 million plasma per chunk
CHUNK_DELAY = 0.5                # seconds between chunks
# ==========================================

# States
WAITING_ID, WAITING_AMOUNT, CONFIRMING, TRANSFERRING = range(4)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


# =============== API Functions ===============
def _post(url: str, body: str):
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "User-Agent": "Dalvik/2.1.0 (Linux; U; Android 6.0.1; SM-G532F Build/MMB29T)",
        "Connection": "Keep-Alive",
    }
    return requests.post(url, data=body, headers=headers, timeout=10)


def get_player_name_sync(account_id: str):
    safe_ticket = quote(RAW_TICKET)
    body = (
        f"Ticket={safe_ticket}"
        f"&GameMode=ALL&Version={VERSION}&Game={GAME}"
        f"&AccountId={account_id}"
    )
    try:
        r = _post(f"{API_BASE}/GetPlayerStats", body)
        if r.status_code == 200 and r.text.strip() and r.text.strip() != "null":
            data = r.json()
            return data.get("AccountName")
    except Exception as e:
        logger.error(f"Name fetch error: {e}")
    return None


async def get_player_name(account_id: str):
    return await asyncio.to_thread(get_player_name_sync, account_id)


def transfer_plasma_sync(target_id: str, amount: int):
    safe_ticket = quote(RAW_TICKET)
    body = (
        f"Ticket={safe_ticket}"
        f"&ExpectedPrice={amount}"
        f"&ItemType=GIVE_PLASMA"
        f"&Version={VERSION}&Game={GAME}"
        f"&ItemID={target_id}"
    )
    try:
        r = _post(f"{API_BASE}/CoinPurchase", body)
        if r.status_code == 200:
            if r.text.strip() and r.text.strip() != "null":
                try:
                    data = r.json()
                    return True, data.get("CoinsRemaining", "OK")
                except:
                    return True, "OK"
            else:
                return True, "OK"
        else:
            return False, f"HTTP {r.status_code}"
    except Exception as e:
        logger.error(f"Transfer error: {e}")
        return False, str(e)


async def transfer_plasma(target_id: str, amount: int):
    return await asyncio.to_thread(transfer_plasma_sync, target_id, amount)


# =============== Bot Handlers ===============
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Send welcome message with a reply keyboard button 'Trans plasma'."""
    keyboard = [[KeyboardButton("Trans plasma")]]
    reply_markup = ReplyKeyboardMarkup(keyboard, resize_keyboard=True, one_time_keyboard=False)
    await update.message.reply_text(
        "Welcome to Neb plasma swapper\nDev's id 15892892",
        reply_markup=reply_markup,
    )
    context.user_data.clear()


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Main message handler based on state."""
    text = update.message.text
    state = context.user_data.get("state")

    # If not in a flow, check for the "Trans plasma" button
    if state is None:
        if text == "Trans plasma":
            # Start the transfer flow
            context.user_data["state"] = WAITING_ID
            await update.message.reply_text(
                "Set id",
                reply_markup=ReplyKeyboardRemove(),  # remove keyboard temporarily
            )
        else:
            # Unknown command, show welcome again
            await start(update, context)
        return

    # Handle states
    if state == WAITING_ID:
        # User sent an ID
        target_id = text.strip()
        context.user_data["target_id"] = target_id
        context.user_data["state"] = WAITING_AMOUNT
        await update.message.reply_text("Set plasma, trans fee 100p")

    elif state == WAITING_AMOUNT:
        # User sent amount
        try:
            amount = int(text.strip())
            if amount <= 0:
                raise ValueError
        except:
            await update.message.reply_text("Invalid amount. Please enter a positive number.")
            return

        target_id = context.user_data["target_id"]
        name = await get_player_name(target_id)

        if not name:
            await update.message.reply_text("Player not found. Please check the ID.")
            context.user_data.clear()
            await start(update, context)  # return to main menu
            return

        context.user_data.update({
            "amount": amount,
            "target_name": name,
            "state": CONFIRMING,
        })

        # Show confirmation with two custom reply buttons
        keyboard = [
            [KeyboardButton("Start")],
            [KeyboardButton("Close")]
        ]
        reply_markup = ReplyKeyboardMarkup(keyboard, resize_keyboard=True, one_time_keyboard=True)

        confirm_text = (
            f"Name: {name}\n"
            f"id: {target_id}\n"
            f"plasma: {amount:,}\n\n"
            f"Press Start to begin transfer, or Close to cancel."
        )
        await update.message.reply_text(confirm_text, reply_markup=reply_markup)

    elif state == CONFIRMING:
        if text == "Start":
            # Begin transfer
            await start_transfer(update, context)
        elif text == "Close":
            # Cancel, return to main menu
            context.user_data.clear()
            await start(update, context)
        else:
            await update.message.reply_text("Please choose Start or Close.")

    elif state == TRANSFERRING:
        # During transfer, ignore messages
        await update.message.reply_text("Transfer in progress. Please wait.")


async def start_transfer(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Initiate the transfer process."""
    context.user_data["state"] = TRANSFERRING

    # Remove keyboard
    await update.message.reply_text("Swapping", reply_markup=ReplyKeyboardRemove())

    # Launch background task
    asyncio.create_task(transfer_task(update, context))


async def transfer_task(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Background task: perform actual transfers and update dashboard."""
    chat_id = update.effective_chat.id
    target_id = context.user_data["target_id"]
    target_name = context.user_data["target_name"]
    total_amount = context.user_data["amount"]

    transferred = 0
    success = True
    last_update_text = ""

    # We'll update the last message repeatedly
    dashboard_msg = await context.bot.send_message(chat_id, "Moved $0")

    try:
        while transferred < total_amount:
            chunk = min(CHUNK_SIZE, total_amount - transferred)
            ok, msg = await transfer_plasma(target_id, chunk)
            if not ok:
                await context.bot.send_message(chat_id, text=f"Transfer failed: {msg}")
                success = False
                break
            transferred += chunk

            # Update dashboard
            new_text = f"Moved ${transferred:,}"
            if new_text != last_update_text:
                await dashboard_msg.edit_text(new_text)
                last_update_text = new_text

            await asyncio.sleep(CHUNK_DELAY)
    except Exception as e:
        logger.error(f"Transfer task exception: {e}")
        await context.bot.send_message(chat_id, text="An error occurred during transfer.")
        success = False
    finally:
        if success:
            # Final dashboard
            final_text = (
                f"Moved to {target_name}\n"
                f"id {target_id}\n"
                f"Price ${total_amount:,} Plasma"
            )
            await dashboard_msg.edit_text(final_text)
            await context.bot.send_message(chat_id, text="trans done")
        else:
            await context.bot.send_message(chat_id, text="Transfer incomplete.")

        # Return to main menu
        context.user_data.clear()
        await start(update, context)  # this sends welcome + reply keyboard


# =============== Main ===============
def main():
    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    print("✅ Bot is running with Reply Keyboard... Press Ctrl+C to stop.")
    app.run_polling()


if __name__ == "__main__":
    main()
