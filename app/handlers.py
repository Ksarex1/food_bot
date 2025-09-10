from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, InputMediaPhoto
from aiogram.utils.keyboard import InlineKeyboardBuilder
import json
import logging
from app.keyboards import build_categories_keyboard, build_cart_keyboard, get_history_text_and_kb
from app.utils import get_menu
from app.storage import carts, admin_mode, ADMINS
from app.db import get_pool

logger = logging.getLogger(__name__)
router = Router()

# Декоратор для блокировки команд в режиме админа
def user_command_guard(func):
    async def wrapper(*args, **kwargs):
        message = None
        for arg in args:
            if isinstance(arg, Message):
                message = arg
                break
        if not message:
            message = kwargs.get("message")
        if message and message.from_user.id in admin_mode:
            await message.answer("❌ Вы в режиме администратора. Пользовательские команды заблокированы.")
            return
        if message:
            return await func(message)
        return await func(*args, **kwargs)
    return wrapper

# Проверка callback для админ-режима
async def callback_guard(callback: CallbackQuery):
    if callback.from_user.id in admin_mode:
        await callback.answer("❌ Вы в режиме администратора. Действия заблокированы.", show_alert=True)
        return False
    return True

# Команда /start
@router.message(Command("start"))
@user_command_guard
async def start_command(message: Message):
    logger.info(f"Received /start from user {message.from_user.id}")
    kb = InlineKeyboardBuilder()
    kb.button(text="📂 Категории", callback_data="show_categories")
    kb.button(text="🛒 Корзина", callback_data="show_cart")
    kb.button(text="📜 История заказов", callback_data="show_history")
    kb.adjust(1)
    await message.answer("Привет! 👋\nВыбери что хочешь сделать:", reply_markup=kb.as_markup())

# Команда /categories
@router.message(Command("categories"))
@user_command_guard
async def cmd_categories(message: Message):
    await message.answer("Выберите категорию:", reply_markup=build_categories_keyboard())

# Кнопка "Категории"
@router.callback_query(F.data == "show_categories")
async def cb_categories(callback: CallbackQuery):
    try:
        await callback.message.edit_text("Выберите категорию:", reply_markup=build_categories_keyboard())
    except:
        await callback.message.answer("Выберите категорию:", reply_markup=build_categories_keyboard())

# Команда /cart
@router.message(Command("cart"))
@user_command_guard
async def cmd_cart(message: Message):
    text, markup = build_cart_keyboard(message.from_user.id)
    await message.answer(text, reply_markup=markup)

# Кнопка "Корзина"
@router.callback_query(F.data == "show_cart")
async def cb_cart(callback: CallbackQuery):
    if not await callback_guard(callback):
        return
    text, markup = build_cart_keyboard(callback.from_user.id)
    try:
        await callback.message.edit_text(text, reply_markup=markup)
    except:
        await callback.message.answer(text, reply_markup=markup)

# Команда /history
@router.message(Command("history"))
@user_command_guard
async def cmd_history(message: Message):
    user_id = message.from_user.id
    async with get_pool().acquire() as conn:
        text, kb = await get_history_text_and_kb(user_id, conn)
    await message.answer(text, reply_markup=kb)

# Кнопка "История заказов"
@router.callback_query(F.data == "show_history")
async def show_history(callback: CallbackQuery):
    user_id = callback.from_user.id
    async with get_pool().acquire() as conn:
        text, kb = await get_history_text_and_kb(user_id, conn)
    try:
        await callback.message.edit_text(text, reply_markup=kb)
    except:
        await callback.message.answer(text, reply_markup=kb)

# Кнопка "Вернуться на старт"
@router.callback_query(F.data == "back_to_start")
async def back_to_start(callback: CallbackQuery):
    kb = InlineKeyboardBuilder()
    kb.button(text="📂 Категории", callback_data="show_categories")
    kb.button(text="🛒 Корзина", callback_data="show_cart")
    kb.button(text="📜 История заказов", callback_data="show_history")
    kb.adjust(1)
    try:
        await callback.message.edit_text("Привет! 👋\nВыбери что хочешь сделать:", reply_markup=kb.as_markup())
    except:
        await callback.message.answer("Привет! 👋\nВыбери что хочешь сделать:", reply_markup=kb.as_markup())

# Показ товаров в категории
@router.callback_query(lambda c: c.data.startswith("cat_"))
async def category_handler(callback: CallbackQuery):
    cat_id = int(callback.data.split("_")[1])
    menu = get_menu()
    category = next((c for c in menu if c["category_id"] == cat_id), None)
    
    kb = InlineKeyboardBuilder()
    if category and category.get("items"):
        for item in category["items"]:
            kb.button(text=item["name"], callback_data=f"item_{item['id']}")
        text = f"Товары в категории {category['name']}:"
    else:
        text = f"В категории {category['name']} пока нет товаров."

    kb.button(text="⬅ Назад", callback_data="show_categories")
    kb.adjust(1)
    try:
        await callback.message.edit_text(text, reply_markup=kb.as_markup())
    except:
        await callback.message.answer(text, reply_markup=kb.as_markup())

# Карточка товара
@router.callback_query(lambda c: c.data.startswith("item_"))
async def item_handler(callback: CallbackQuery):
    item_id = int(callback.data.split("_")[1])
    menu = get_menu()
    item = None
    category = None

    for c in menu:
        for i in c.get("items", []):
            if i["id"] == item_id:
                item = i
                category = c
                break
        if item:
            break

    if not item:
        await callback.answer("Товар не найден!")
        return

    text = f"🛍 {item['name']}\n\n"
    if item.get("info"):
        text += f"📖 {item['info']}\n"
    if item.get("subinfo"):
        text += f"⚡ {item['subinfo']}\n"

    kb = InlineKeyboardBuilder()
    if item.get("variations") and item.get("price"):
        for i, variation in enumerate(item["variations"]):
            price = item["price"][i]
            kb.button(text=f"{variation} — {price} ₽", callback_data=f"select_{item_id}_{i}")
    else:
        kb.button(text="🛒 Добавить в корзину", callback_data=f"add_{item_id}_0")
    kb.button(text="⬅ Назад к категории", callback_data=f"back_to_cat_{category['category_id']}")
    kb.adjust(1)

    photo_url = f"https://api.kafevirazh.ru{item['image_url']}" if item.get("image_url") else None
    try:
        if photo_url:
            await callback.message.edit_media(
                media=InputMediaPhoto(media=photo_url, caption=text),
                reply_markup=kb.as_markup()
            )
        else:
            await callback.message.edit_text(text, reply_markup=kb.as_markup())
    except:
        if photo_url:
            await callback.message.answer_photo(photo=photo_url, caption=text, reply_markup=kb.as_markup())
        else:
            await callback.message.answer(text, reply_markup=kb.as_markup())

# Выбор вариации
@router.callback_query(lambda c: c.data.startswith("select_"))
async def select_variation(callback: CallbackQuery):
    parts = callback.data.split("_")
    item_id = int(parts[1])
    var_index = int(parts[2])
    menu = get_menu()
    item = None
    category = None

    for c in menu:
        for i in c.get("items", []):
            if i["id"] == item_id:
                item = i
                category = c
                break
        if item:
            break

    if not item:
        await callback.answer("Товар не найден!")
        return

    variation_name = item["variations"][var_index]
    price = int(item["price"][var_index])

    kb = InlineKeyboardBuilder()
    kb.button(text=f"🛒 Добавить {variation_name} в корзину", callback_data=f"add_{item_id}_{var_index}")
    kb.button(text="⬅ Назад к товару", callback_data=f"item_{item_id}")
    kb.adjust(1)

    text = f"Вы выбрали: {item['name']} — {variation_name} за {price} ₽"
    try:
        await callback.message.edit_text(text, reply_markup=kb.as_markup())
    except:
        await callback.message.answer(text, reply_markup=kb.as_markup())

# Добавление в корзину
@router.callback_query(lambda c: c.data.startswith("add_"))
async def add_to_cart(callback: CallbackQuery):
    parts = callback.data.split("_")
    item_id = int(parts[1])
    var_index = int(parts[2])
    menu = get_menu()
    item = None

    for c in menu:
        for i in c.get("items", []):
            if i["id"] == item_id:
                item = i
                break
        if item:
            break

    if not item:
        await callback.answer("Товар не найден!")
        return

    user_id = callback.from_user.id
    if user_id not in carts:
        carts[user_id] = []

    variation_name = item["variations"][var_index] if item.get("variations") else ""
    price = int(item["price"][var_index])
    found = False
    for it in carts[user_id]:
        if it["id"] == item_id and it.get("variation") == variation_name:
            it["quantity"] += 1
            found = True
            break
    if not found:
        carts[user_id].append({
            "id": item_id,
            "name": item["name"],
            "variation": variation_name,
            "price": price,
            "quantity": 1
        })

    await callback.answer(f"{item['name']} {variation_name} добавлено в корзину!")

# Управление товаром в корзине
@router.callback_query(lambda c: c.data.startswith("cart_item_"))
async def edit_cart_item(callback: CallbackQuery):
    user_id = callback.from_user.id
    parts = callback.data.split("_")
    item_id = int(parts[2])
    variation_name = parts[3] if len(parts) > 3 else ""
    cart = carts.get(user_id, [])
    item = next((it for it in cart if it["id"] == item_id and it.get("variation", "") == variation_name), None)

    if not item:
        await callback.answer("Товар не найден!")
        return

    text = f"⚙️ Управление товаром:\n{item['name']} — {item['price']} ₽ × {item['quantity']}"
    kb = InlineKeyboardBuilder()
    kb.button(text="➕", callback_data=f"inc_{item_id}_{variation_name}")
    kb.button(text="➖", callback_data=f"dec_{item_id}_{variation_name}")
    kb.button(text="❌ Удалить", callback_data=f"del_{item_id}_{variation_name}")
    kb.button(text="⬅ Назад", callback_data="show_cart")
    kb.adjust(2)
    await callback.message.edit_text(text, reply_markup=kb.as_markup())

# Увеличение количества
@router.callback_query(lambda c: c.data.startswith("inc_"))
async def inc_item(callback: CallbackQuery):
    parts = callback.data.split("_")
    item_id = int(parts[1])
    variation_name = parts[2] if len(parts) > 2 else ""
    user_id = callback.from_user.id
    for it in carts.get(user_id, []):
        if it["id"] == item_id and it.get("variation", "") == variation_name:
            it["quantity"] += 1
            break
    text, markup = build_cart_keyboard(user_id)
    try:
        await callback.message.edit_text(text, reply_markup=markup)
    except:
        await callback.message.answer(text, reply_markup=markup)

# Уменьшение количества
@router.callback_query(lambda c: c.data.startswith("dec_"))
async def dec_item(callback: CallbackQuery):
    parts = callback.data.split("_")
    item_id = int(parts[1])
    variation_name = parts[2] if len(parts) > 2 else ""
    user_id = callback.from_user.id
    cart = carts.get(user_id, [])
    for it in cart:
        if it["id"] == item_id and it.get("variation", "") == variation_name:
            it["quantity"] -= 1
            if it["quantity"] <= 0:
                cart.remove(it)
            break
    text, markup = build_cart_keyboard(user_id)
    try:
        await callback.message.edit_text(text, reply_markup=markup)
    except:
        await callback.message.answer(text, reply_markup=markup)

# Удаление товара
@router.callback_query(lambda c: c.data.startswith("del_"))
async def del_item(callback: CallbackQuery):
    parts = callback.data.split("_")
    item_id = int(parts[1])
    variation_name = parts[2] if len(parts) > 2 else ""
    user_id = callback.from_user.id
    carts[user_id] = [it for it in carts[user_id] if not (it["id"] == item_id and it.get("variation", "") == variation_name)]
    text, markup = build_cart_keyboard(user_id)
    try:
        await callback.message.edit_text(text, reply_markup=markup)
    except:
        await callback.message.answer(text, reply_markup=markup)

# Вернуться к категории
@router.callback_query(lambda c: c.data.startswith("back_to_cat_"))
async def back_to_cat(callback: CallbackQuery):
    cat_id = int(callback.data.split("_")[-1])
    menu = get_menu()
    category = next((c for c in menu if c["category_id"] == cat_id), None)

    if not category:
        await callback.answer("Категория не найдена!")
        return

    kb = InlineKeyboardBuilder()
    if category.get("items"):
        for item in category["items"]:
            kb.button(text=item["name"], callback_data=f"item_{item['id']}")
        text = f"Товары в категории {category['name']}:"
    else:
        text = f"В категории {category['name']} пока нет товаров."

    kb.button(text="⬅ Назад", callback_data="show_categories")
    kb.adjust(1)
    try:
        await callback.message.edit_text(text, reply_markup=kb.as_markup())
    except:
        await callback.message.answer(text, reply_markup=kb.as_markup())

# Команда /admin
@router.message(Command("admin"))
async def admin_login(message: Message):
    if message.from_user.id not in ADMINS:
        await message.answer("❌ Вы не администратор!")
        return
    admin_mode.add(message.from_user.id)
    await message.answer("✅ Вы вошли в режим администратора! Пользовательские команды заблокированы.\nДля выхода напишите /close")

# Команда /close
@router.message(Command("close"))
async def close_admin_mode(message: Message):
    if message.from_user.id in admin_mode:
        admin_mode.remove(message.from_user.id)
        await message.answer("✅ Вы вышли из режима администратора. Пользовательские команды доступны.")
    else:
        await message.answer("❌ Вы не в режиме администратора.")

# Подтверждение заказа
@router.callback_query(F.data == "confirm_checkout")
async def confirm_checkout(callback: CallbackQuery):
    user_id = callback.from_user.id
    cart = carts.get(user_id, [])

    if not cart:
        await callback.answer("Ваша корзина пуста!")
        return

    items_json = json.dumps(cart, ensure_ascii=False)

    async with get_pool().acquire() as conn:
        row = await conn.fetchrow(
            "INSERT INTO orders (user_id, items) VALUES ($1, $2) RETURNING id",
            user_id, items_json
        )
        order_id = row["id"]

    carts[user_id] = []

    kb = InlineKeyboardBuilder()
    kb.button(text="⬅ Назад", callback_data="back_to_start")
    kb.adjust(1)

    await callback.message.edit_text("Заказ оформлен ✅\nВаша корзина очищена.", reply_markup=kb.as_markup())

    order_text = f"🆕 Новый заказ #{order_id}\n\n"
    total = 0
    for item in cart:
        subtotal = item["price"] * item["quantity"]
        total += subtotal
        var_text = f" ({item['variation']})" if item.get("variation") else ""
        order_text += f"{item['name']}{var_text} × {item['quantity']} = {subtotal} ₽\n"
    order_text += f"\n💵 Итого: {total} ₽\n👤 Пользователь: {callback.from_user.full_name} ({user_id})"

    admin_kb = InlineKeyboardBuilder()
    admin_kb.button(text="✅ Принять", callback_data=f"approve_{order_id}_{user_id}")
    admin_kb.button(text="❌ Отклонить", callback_data=f"reject_{order_id}_{user_id}")
    admin_kb.adjust(2)

    for admin_id in ADMINS:
        if admin_id in admin_mode:
            try:
                await bot.send_message(admin_id, order_text, reply_markup=admin_kb.as_markup())
            except Exception as e:
                logger.warning(f"Failed to notify admin {admin_id}: {e}")

# Одобрение заказа
@router.callback_query(lambda c: c.data.startswith("approve_"))
async def approve_order(callback: CallbackQuery):
    _, order_id, user_id = callback.data.split("_")
    order_id = int(order_id)
    user_id = int(user_id)

    async with get_pool().acquire() as conn:
        await conn.execute(
            "UPDATE orders SET status='completed' WHERE id=$1",
            order_id
        )

    await callback.message.edit_text(f"✅ Заказ #{order_id} принят!")
    try:
        await bot.send_message(user_id, f"✅ Ваш заказ #{order_id} принят!")
    except Exception as e:
        logger.warning(f"Failed to notify user {user_id}: {e}")

# Отклонение заказа
@router.callback_query(lambda c: c.data.startswith("reject_"))
async def reject_order(callback: CallbackQuery):
    _, order_id, user_id = callback.data.split("_")
    order_id = int(order_id)
    user_id = int(user_id)

    async with get_pool().acquire() as conn:
        await conn.execute(
            "UPDATE orders SET status='canceled' WHERE id=$1",
            order_id
        )

    await callback.message.edit_text(f"❌ Заказ #{order_id} отклонён!")
    try:
        await bot.send_message(user_id, f"❌ Ваш заказ #{order_id} отклонён!")
    except Exception as e:
        logger.warning(f"Failed to notify user {user_id}: {e}")

# Кнопка оформления заказа
@router.callback_query(F.data == "checkout")
async def checkout(callback: CallbackQuery):
    kb = InlineKeyboardBuilder()
    kb.button(text="Да, оформить", callback_data="confirm_checkout")
    kb.button(text="Отмена", callback_data="show_cart")
    kb.adjust(1)
    await callback.message.edit_text("Вы действительно хотите оформить заказ?", reply_markup=kb.as_markup())