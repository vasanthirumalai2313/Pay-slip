# config.py
import os
from dotenv import load_dotenv
load_dotenv()

COMPANY = {
    "name": os.getenv("COMPANY_NAME", "demoTm"),
    "address": os.getenv("COMPANY_ADDRESS", "No 1, Demo Street, Chennai"),
    "location": os.getenv("COMPANY_LOCATION", "Chennai"),
    "phone": os.getenv("COMPANY_PHONE", "+91 8947483"),
    "email": os.getenv("COMPANY_EMAIL", "info@demotm.com"),
    "headquarters": os.getenv("COMPANY_HQ", "Chennai"),
    "logo_path": os.getenv("COMPANY_LOGO", "static/logo.png"),
    "bg_logo_path": os.getenv("COMPANY_BG_LOGO", "static/logo_bg.png"),
    "signature_path": os.getenv("COMPANY_SIGNATURE", "static/signature.png"),
    "primary_color": os.getenv("COMPANY_COLOR", "#000000")
}
