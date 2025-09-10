import requests
import logging

logger = logging.getLogger(__name__)

def get_menu():
    try:
        url = "https://api.kafevirazh.ru/api/info/menu/get_all_menu"
        response = requests.post(url)
        response.raise_for_status()
        data = response.json()
        logger.info(f"Menu fetched successfully: {data}")
        return data["data"]
    except Exception as e:
        logger.error(f"Error fetching menu: {e}")
        return []