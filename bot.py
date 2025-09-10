from aiogram import Bot, Dispatcher, types
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
import uvicorn
import os
from dotenv import load_dotenv
import asyncio
import logging
from app.handlers import router as handlers_router
from app.db import create_db_pool, get_pool
from app.storage import admin_mode, carts

load_dotenv()

# Настройка логирования
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Настройки
WEBHOOK_PATH = f"/webhook/{os.getenv('TOKEN')}"
WEBHOOK_URL = f"{os.getenv('NGROK_URL')}{WEBHOOK_PATH}"

bot = Bot(token=os.getenv('TOKEN'))
dp = Dispatcher()
app = FastAPI()

# REST API: Получение заказов пользователя
@app.get("/orders/{user_id}")
async def get_user_orders(user_id: int):
    async with get_pool().acquire() as conn:
        rows = await conn.fetch("SELECT id, items, status, created_at FROM orders WHERE user_id=$1", user_id)
        return [{"id": r["id"], "items": r["items"], "status": r["status"], "created_at": r["created_at"].isoformat()}
                for r in rows]

# REST API: Получение всех заказов
@app.get("/orders")
async def get_all_orders():
    async with get_pool().acquire() as conn:
        rows = await conn.fetch("SELECT * FROM orders ORDER BY created_at DESC")
        return [{"id": r["id"], "user_id": r["user_id"], "items": r["items"], "status": r["status"],
                 "created_at": r["created_at"].isoformat()} for r in rows]

# Вебхук для Telegram
@app.post(WEBHOOK_PATH)
async def telegram_webhook(request: Request):
    data = await request.json()
    logger.info(f"Received update: {data}")
    update = types.Update(**data)
    await dp.feed_update(bot=bot, update=update)
    return {"ok": True}

# Админ-панель
@app.get("/admin", response_class=HTMLResponse)
async def admin_panel():
    html = """
    <!DOCTYPE html>
    <html lang="ru">
    <head>
        <meta charset="UTF-8">
        <title>Админ-панель</title>
        <style>
            body { font-family: Arial, sans-serif; background-color: #f4f4f4; margin: 20px; }
            h1 { color: #333; }
            table { width: 100%; border-collapse: collapse; margin-top: 20px; }
            th, td { border: 1px solid #ddd; padding: 12px; text-align: left; }
            th { background-color: #4CAF50; color: white; }
            tr:nth-child(even) { background-color: #f2f2f2; }
            .status-pending { color: orange; font-weight: bold; }
            .status-completed { color: green; font-weight: bold; }
            .status-canceled { color: red; font-weight: bold; }
            .actions a { margin-right: 10px; color: #fff; padding: 6px 12px; text-decoration: none; border-radius: 4px; }
            .approve { background-color: #4CAF50; }
            .reject { background-color: #f44336; }
            .items { margin-top: 10px; padding: 10px; background-color: #fff; border: 1px solid #ddd; border-radius: 4px; }
        </style>
    </head>
    <body>
        <h1>Админ-панель: Заказы</h1>
        <table>
            <tr>
                <th>ID Заказа</th>
                <th>Пользователь ID</th>
                <th>Статус</th>
                <th>Дата создания</th>
                <th>Товары</th>
                <th>Действия</th>
            </tr>
    """
    async with get_pool().acquire() as conn:
        rows = await conn.fetch("SELECT * FROM orders ORDER BY created_at DESC")
        for row in rows:
            import json
            order_items = json.loads(row['items'])
            items_html = "<ul>"
            total = 0
            for item in order_items:
                subtotal = item['price'] * item['quantity']
                total += subtotal
                var_text = f" ({item['variation']})" if item.get('variation') else ""
                items_html += f"<li>{item['name']}{var_text} × {item['quantity']} = {subtotal} ₽</li>"
            items_html += f"</ul><p><strong>Итого: {total} ₽</strong></p>"

            status_class = {
                "pending": "status-pending",
                "completed": "status-completed",
                "canceled": "status-canceled"
            }.get(row['status'], "")

            actions = ""
            if row['status'] == "pending":
                actions = f"""
                    <a href='/admin/approve/{row['id']}' class='approve'>Принять</a>
                    <a href='/admin/reject/{row['id']}' class='reject'>Отклонить</a>
                """

            html += f"""
                <tr>
                    <td>#{row['id']}</td>
                    <td>{row['user_id']}</td>
                    <td class='{status_class}'>{row['status'].capitalize()}</td>
                    <td>{row['created_at'].isoformat()}</td>
                    <td><div class='items'>{items_html}</div></td>
                    <td class='actions'>{actions}</td>
                </tr>
            """
    html += """
        </table>
    </body>
    </html>
    """
    return html

# Одобрение заказа
@app.get("/admin/approve/{order_id}")
async def admin_approve(order_id: int):
    async with get_pool().acquire() as conn:
        row = await conn.fetchrow("SELECT user_id FROM orders WHERE id=$1", order_id)
        if not row:
            return {"status": "error", "message": "Order not found"}
        user_id = row['user_id']
        await conn.execute("UPDATE orders SET status='completed' WHERE id=$1", order_id)

    try:
        await bot.send_message(user_id, f"✅ Ваш заказ #{order_id} принят!")
    except Exception as e:
        logger.warning(f"Failed to notify user {user_id}: {e}")

    return RedirectResponse(url="/admin")

# Отклонение заказа
@app.get("/admin/reject/{order_id}")
async def admin_reject(order_id: int):
    async with get_pool().acquire() as conn:
        row = await conn.fetchrow("SELECT user_id FROM orders WHERE id=$1", order_id)
        if not row:
            return {"status": "error", "message": "Order not found"}
        user_id = row['user_id']
        await conn.execute("UPDATE orders SET status='canceled' WHERE id=$1", order_id)

    try:
        await bot.send_message(user_id, f"❌ Ваш заказ #{order_id} отклонён!")
    except Exception as e:
        logger.warning(f"Failed to notify user {user_id}: {e}")

    return RedirectResponse(url="/admin")

async def main():
    try:
        logger.info("Starting bot...")
        await create_db_pool()
        dp.include_router(handlers_router)
        await bot.delete_webhook(drop_pending_updates=True)
        await bot.set_my_commands([
            types.BotCommand(command="start", description="🔄 Перезапуск бота"),
            types.BotCommand(command="categories", description="📂 Показать категории"),
            types.BotCommand(command="cart", description="🛒 Открыть корзину"),
            types.BotCommand(command="history", description="📜 История заказов"),
            types.BotCommand(command="admin", description="👑 Войти в режим админа"),
            types.BotCommand(command="close", description="🚪 Выйти из режима админа")
        ])
        logger.info(f"Setting webhook: {WEBHOOK_URL}")
        await bot.set_webhook(WEBHOOK_URL)
        config = uvicorn.Config(app, host="0.0.0.0", port=8000, log_level="info")
        server = uvicorn.Server(config)
        logger.info("Starting FastAPI server...")
        await server.serve()
    except Exception as e:
        logger.error(f"Error in main: {e}")

if __name__ == "__main__":
    asyncio.run(main())