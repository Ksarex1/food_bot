from aiogram.utils.keyboard import InlineKeyboardBuilder
from app.utils import get_menu
from app.storage import carts
from app.db import get_pool
import json

def build_categories_keyboard():
    menu = get_menu()
    kb = InlineKeyboardBuilder()
    for cat in menu:
        kb.button(text=cat["name"], callback_data=f"cat_{cat['category_id']}")
    kb.button(text="⬅ Назад", callback_data="back_to_start")
    kb.adjust(1)
    return kb.as_markup()

def build_cart_keyboard(user_id: int):
    cart = carts.get(user_id, [])
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅ Назад", callback_data="back_to_start")
    kb.adjust(1)

    if not cart:
        return "Корзина пуста 🛒", kb.as_markup()

    text = "🛒 Ваша корзина:\n\n"
    total = 0
    for item in cart:
        item_total = item["price"] * item["quantity"]
        total += item_total
        var_text = f" ({item['variation']})" if item.get("variation") else ""
        text += f"{item['name']}{var_text} — {item['price']} ₽ × {item['quantity']} = {item_total} ₽\n"
        kb.button(
            text=f"{item['name']}{var_text} ({item['quantity']})",
            callback_data=f"cart_item_{item['id']}_{item.get('variation', 0)}"
        )

    text += f"\n💵 Итого: {total} ₽"
    kb.button(text="✅ Оформить заказ", callback_data="checkout")
    kb.adjust(1)
    return text, kb.as_markup()

async def get_history_text_and_kb(user_id: int, conn):
    rows = await conn.fetch(
        "SELECT id, items, status, created_at FROM orders WHERE user_id=$1 ORDER BY created_at DESC",
        user_id
    )

    kb = InlineKeyboardBuilder()
    kb.button(text="⬅ Назад", callback_data="back_to_start")
    kb.adjust(1)

    if not rows:
        return "📜 У вас пока нет заказов.", kb.as_markup()

    text = "📜 Ваша история заказов:\n\n"
    for row in rows:
        status_map = {
            "pending": "В обработке",
            "completed": "Принят",
            "canceled": "Отказан"
        }
        status_text = status_map.get(row["status"], row["status"])
        items = json.loads(row["items"])
        items_text = "\n".join(
            f"{it['name']} ({it.get('variation', '')}) × {it['quantity']} = {it['price'] * it['quantity']} ₽"
            for it in items
        )
        text += (
            f"Заказ #{row['id']} — {status_text}\n"
            f"{items_text}\n"
            f"Дата: {row['created_at'].strftime('%d.%m.%Y %H:%M')}\n\n"
        )
    return text, kb.as_markup()