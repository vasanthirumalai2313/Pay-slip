# config.py
import os
from dotenv import load_dotenv
load_dotenv()

COMPANY = {
    "name": os.getenv("COMPANY_NAME", "demoTm"),
    "location": os.getenv("COMPANY_LOCATION", "Chennai"),
    "phone": os.getenv("COMPANY_PHONE", "+91 8947483"),
    "headquarters": os.getenv("COMPANY_HQ", "Chennai"),
    "logo_path": os.getenv("COMPANY_LOGO", "static/logo.png"),
    "primary_color": os.getenv("COMPANY_COLOR", "#000000")
}
