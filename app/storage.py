from dotenv import load_dotenv
import os

load_dotenv()

admin_mode = set()
carts = {}
ADMINS = set(map(int, os.getenv('ADMINS').split(',')))