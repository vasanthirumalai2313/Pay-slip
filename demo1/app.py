# app.py
import os
import json
import tempfile
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, send_file, flash, after_this_request
from PIL import Image as PILImage
from config import COMPANY

# reportlab
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image as RLImage
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

app = Flask(__name__)
app.secret_key = "change_this_secret_for_prod"
DATA_FILE = "employees.json"
OUTPUT_DIR = os.path.join("output", "payslips")
FONTS_DIR = os.path.join("static", "fonts")
os.makedirs(OUTPUT_DIR, exist_ok=True)
os.makedirs("static", exist_ok=True)
os.makedirs(FONTS_DIR, exist_ok=True)

# default signature path (when uploaded from index)
DEFAULT_SIGNATURE_PATH = os.path.join("static", "signature.png")

# initialize employees.json
if not os.path.exists(DATA_FILE):
    with open(DATA_FILE, "w") as f:
        json.dump([], f, indent=2)

# Register fonts (Exo2 if present). You can add DejaVu/Noto as earlier for rupee glyph.
def register_fonts():
    try:
        exo_reg = os.path.join(FONTS_DIR, "Exo2-Regular.ttf")
        exo_bold = os.path.join(FONTS_DIR, "Exo2-Bold.ttf")
        dejavu = os.path.join(FONTS_DIR, "DejaVuSans.ttf")
        dejavu_bold = os.path.join(FONTS_DIR, "DejaVuSans-Bold.ttf")
        noto = os.path.join(FONTS_DIR, "NotoSans-Regular.ttf")
        noto_bold = os.path.join(FONTS_DIR, "NotoSans-Bold.ttf")

        if os.path.exists(exo_reg):
            pdfmetrics.registerFont(TTFont("Exo2", exo_reg))
        if os.path.exists(exo_bold):
            pdfmetrics.registerFont(TTFont("Exo2-Bold", exo_bold))
        if os.path.exists(dejavu):
            pdfmetrics.registerFont(TTFont("DejaVuSans", dejavu))
        if os.path.exists(dejavu_bold):
            pdfmetrics.registerFont(TTFont("DejaVuSans-Bold", dejavu_bold))
        if os.path.exists(noto):
            pdfmetrics.registerFont(TTFont("NotoSans", noto))
        if os.path.exists(noto_bold):
            pdfmetrics.registerFont(TTFont("NotoSans-Bold", noto_bold))
    except Exception as e:
        print("Font registration failed:", e)

register_fonts()

# helpers for employees
def load_employees():
    with open(DATA_FILE, "r") as f:
        return json.load(f)

def save_employees(data):
    with open(DATA_FILE, "w") as f:
        json.dump(data, f, indent=2)

def get_employee(emp_id):
    emps = load_employees()
    for e in emps:
        if str(e.get("id")) == str(emp_id):
            return e
    return None

# number to words (Indian)
ONES = ["", "One","Two","Three","Four","Five","Six","Seven","Eight","Nine","Ten",
        "Eleven","Twelve","Thirteen","Fourteen","Fifteen","Sixteen","Seventeen","Eighteen","Nineteen"]
TENS = ["","", "Twenty","Thirty","Forty","Fifty","Sixty","Seventy","Eighty","Ninety"]
def two_digit_word(n):
    if n < 20:
        return ONES[n]
    tens = n // 10
    ones = n % 10
    return TENS[tens] + (" " + ONES[ones] if ones else "")
def number_to_words_indian(n):
    if n == 0:
        return "Zero"
    parts = []
    crore = n // 10000000
    if crore:
        parts.append(number_to_words_indian(crore) + " Crore")
    n = n % 10000000
    lakh = n // 100000
    if lakh:
        parts.append(number_to_words_indian(lakh) + " Lakh")
    n = n % 100000
    thousand = n // 1000
    if thousand:
        parts.append(number_to_words_indian(thousand) + " Thousand")
    n = n % 1000
    hundred = n // 100
    if hundred:
        parts.append(ONES[hundred] + " Hundred")
    n = n % 100
    if n:
        if hundred:
            parts.append("and " + two_digit_word(n))
        else:
            parts.append(two_digit_word(n))
    return " ".join([p for p in parts if p])

def amount_in_words(amount):
    """
    Convert a numeric amount to words for Indian formatting.

    - If paise == 0: returns "Rupees <...> only"
    - If paise > 0: returns "Rupees <...> and <Paise in words> Paise only"
    """
    rupees = int(amount)
    paise = int(round((amount - rupees) * 100))

    rupee_words = number_to_words_indian(rupees).strip()
    if rupee_words == "":
        rupee_words = "Zero"

    if paise == 0:
        return f"Rupees {rupee_words} only"
    else:
        paise_words = two_digit_word(paise).strip()
        if paise_words == "":
            paise_words = str(paise)
        return f"Rupees {rupee_words} and {paise_words} Paise only"

# watermark creation (keeps aspect ratio)
def create_watermark(logo_path, alpha_factor=0.12, max_width_px=1400):
    if not os.path.exists(logo_path):
        return None
    try:
        im = PILImage.open(logo_path).convert("RGBA")
        w,h = im.size
        if w > max_width_px:
            ratio = max_width_px / float(w)
            im = im.resize((int(w*ratio), int(h*ratio)), PILImage.LANCZOS)
        alpha = im.split()[3]
        alpha = alpha.point(lambda p: int(p * alpha_factor))
        im.putalpha(alpha)
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".png")
        tmp_path = tmp.name
        tmp.close()
        im.save(tmp_path, format="PNG")
        return tmp_path
    except Exception as e:
        print("Watermark error:", e)
        return None

# Decor draw: header band, watermark, footer separators & phrase
def draw_decor(canvas_obj, doc_obj, watermark_path=None):
    page_w, page_h = A4
    band_height = 42 * mm
    canvas_obj.saveState()
    # header band - black
    try:
        canvas_obj.setFillColor(colors.HexColor(COMPANY.get("primary_color", "#000000")))
    except Exception:
        canvas_obj.setFillColor(colors.black)
    canvas_obj.rect(0, page_h - band_height, page_w, band_height, stroke=0, fill=1)

    # header logo (left)
    logo_path = COMPANY.get("logo_path", "static/logo.png")
    logo_w_pt = 40 * mm
    if os.path.exists(logo_path):
        try:
            with PILImage.open(logo_path) as p:
                orig_w, orig_h = p.size
                ratio = (logo_w_pt) / orig_w
                logo_h_pt = orig_h * ratio
            x = 18 * mm
            y = page_h - band_height + (band_height - logo_h_pt) / 2.0
            canvas_obj.drawImage(logo_path, x, y, width=logo_w_pt, height=logo_h_pt, mask='auto')
        except Exception as e:
            print("header logo error:", e)

    # company text (white)
    try:
        font_name = "Exo2-Bold" if "Exo2-Bold" in pdfmetrics.getRegisteredFontNames() else "Helvetica-Bold"
        canvas_obj.setFont(font_name, 13)
    except Exception:
        canvas_obj.setFont("Helvetica-Bold", 13)
    x_text = 18 * mm + logo_w_pt + 8 * mm
    y_text = page_h - band_height/2 + 6
    canvas_obj.setFillColor(colors.white)
    canvas_obj.drawString(x_text, y_text, COMPANY.get("name", "demoTm"))
    canvas_obj.setFont("Helvetica", 8.5)
    canvas_obj.drawString(x_text, y_text - 12, COMPANY.get("address", ""))
    canvas_obj.drawString(x_text, y_text - 22, f"Ph: {COMPANY.get('phone','')}  •  {COMPANY.get('email','')}")
    canvas_obj.restoreState()

    # watermark
    if watermark_path and os.path.exists(watermark_path):
        try:
            with PILImage.open(watermark_path) as p:
                ow, oh = p.size
                target_w = page_w * 0.72
                ratio = target_w / float(ow)
                target_h = oh * ratio
            x = (page_w - target_w) / 2.0
            y = (page_h - target_h) / 2.0 - 6*mm
            canvas_obj.saveState()
            canvas_obj.drawImage(watermark_path, x, y, width=target_w, height=target_h, mask='auto')
            canvas_obj.restoreState()
        except Exception as e:
            print("watermark draw error", e)

    # footer separators & phrase centered near bottom
    try:
        canvas_obj.saveState()
        canvas_obj.setStrokeColor(colors.grey)
        canvas_obj.setLineWidth(0.6)
        margin_x = 18 * mm
        y1 = 60  # points up from bottom
        x1 = margin_x
        x2 = page_w - margin_x
        # long line above phrase
        canvas_obj.line(x1, y1 + 28, x2, y1 + 28)
        # long line below phrase
        canvas_obj.line(x1, y1 - 8, x2, y1 - 8)
        # phrase centered between lines
        phrase = "This is a computer generated payslip and does not require any further authentication"
        font_name2 = "Exo2" if "Exo2" in pdfmetrics.getRegisteredFontNames() else "Helvetica"
        canvas_obj.setFont(font_name2, 8.5)
        canvas_obj.setFillColor(colors.black)
        w = canvas_obj.stringWidth(phrase, font_name2, 8.5)
        canvas_obj.drawString((page_w - w) / 2.0, y1 + 8, phrase)
    except Exception as e:
        print("footer drawing error", e)
    finally:
        canvas_obj.restoreState()

# Create the payslip PDF with signature insertion
def create_payslip_pdf(payload, output_path):
    styles = getSampleStyleSheet()
    registered = pdfmetrics.getRegisteredFontNames()
    base_font = "Exo2" if "Exo2" in registered else ("DejaVuSans" if "DejaVuSans" in registered else "Helvetica")
    bold_font = "Exo2-Bold" if "Exo2-Bold" in registered else ("DejaVuSans-Bold" if "DejaVuSans-Bold" in registered else "Helvetica-Bold")

    styles.add(ParagraphStyle(name="HeadingExo", fontName=bold_font, fontSize=12, leading=14))
    styles.add(ParagraphStyle(name="NormalExo", fontName=base_font, fontSize=9.5, leading=12))
    styles.add(ParagraphStyle(name="SmallExo", fontName=base_font, fontSize=8.5, leading=10))

    story = []
    story.append(Spacer(1, 46 * mm))

    # Title
    title = f"PAYSLIP FOR THE MONTH OF {payload['pay_period']}"
    story.append(Paragraph(title, ParagraphStyle("title", fontName=bold_font, fontSize=12, alignment=1, spaceAfter=8)))
    story.append(Spacer(1, 6))

    # Employee Details
    story.append(Paragraph("EMPLOYEE DETAILS", ParagraphStyle("sec_head", fontName=bold_font, fontSize=10, spaceAfter=6)))
    custom_attrs = payload.get("custom_attrs", {})
    emp_rows = [
        ["Employee Name", payload['employee_name'], "Employee ID", payload['employee_id']],
        ["Designation", payload.get('designation',''), "Department", payload.get('department','')],
        ["Email", payload.get('email',''), "Phone", payload.get('phone','')],
        ["Bank A/C", payload.get('account',''), "Paid Days", str(payload.get('paid_days',''))]
    ]
    for k,v in custom_attrs.items():
        emp_rows.append([k, str(v), "", ""])
    emp_table = Table(emp_rows, colWidths=[32*mm, 58*mm, 32*mm, 58*mm], hAlign='LEFT')
    emp_table.setStyle(TableStyle([
        ("FONTNAME",(0,0),(-1,-1), base_font),
        ("FONTSIZE",(0,0),(-1,-1),9),
        ("VALIGN",(0,0),(-1,-1),"MIDDLE"),
        ("LINEBELOW",(0,0),(-1,-1),0.25,colors.whitesmoke),
        ("LEFTPADDING",(0,0),(-1,-1),6),
        ("RIGHTPADDING",(0,0),(-1,-1),6),
    ]))
    story.append(emp_table)
    story.append(Spacer(1, 10))

    # Income Details
    story.append(Paragraph("INCOME DETAILS", ParagraphStyle("sec_head2", fontName=bold_font, fontSize=10, spaceAfter=6)))
    earnings = payload.get('earnings', {})
    deductions = payload.get('deductions', {})
    earn_rows = [["EARNINGS", "AMOUNT (INR)"]]
    for k,v in earnings.items():
        earn_rows.append([k, f"{float(v):,.2f}"])
    earn_rows.append(["Gross Earnings", f"{payload.get('gross',0):,.2f}"])
    ded_rows = [["DEDUCTIONS", "AMOUNT (INR)"]]
    for k,v in deductions.items():
        ded_rows.append([k, f"{float(v):,.2f}"])
    ded_rows.append(["Total Deductions", f"{payload.get('total_deductions',0):,.2f}"])
    max_len = max(len(earn_rows), len(ded_rows))
    while len(earn_rows) < max_len:
        earn_rows.append(["",""])
    while len(ded_rows) < max_len:
        ded_rows.append(["",""])
    combined = []
    for i in range(max_len):
        combined.append([earn_rows[i][0], earn_rows[i][1], ded_rows[i][0], ded_rows[i][1]])
    table_col_widths = [72*mm, 30*mm, 52*mm, 30*mm]
    inc_table = Table(combined, colWidths=table_col_widths)
    inc_table.setStyle(TableStyle([
        ("FONTNAME",(0,0),(-1,-1), base_font),
        ("FONTSIZE",(0,0),(-1,-1),9),
        ("GRID",(0,0),(-1,-1),0.25,colors.grey),
        ("BACKGROUND",(0,0),(1,0),colors.HexColor("#f4f4f4")),
        ("BACKGROUND",(2,0),(3,0),colors.HexColor("#f9f9f9")),
        ("ALIGN",(1,0),(1,-1),"RIGHT"),
        ("ALIGN",(3,0),(3,-1),"RIGHT"),
        ("LEFTPADDING",(0,0),(-1,-1),6),
        ("RIGHTPADDING",(0,0),(-1,-1),6),
    ]))
    story.append(inc_table)
    story.append(Spacer(1, 14))

    # Net Pay area (larger)
    story.append(Paragraph("NET PAY", ParagraphStyle("net_head", fontName=bold_font, fontSize=10)))
    net_value = payload.get('net_pay', 0.0)
    # rupee string will use registered unicode font if available; else 'Rs.'
    registered_fonts = pdfmetrics.getRegisteredFontNames()
    currency_font_bold = None
    if "DejaVuSans-Bold" in registered_fonts or "DejaVuSans" in registered_fonts:
        currency_font_bold = "DejaVuSans-Bold" if "DejaVuSans-Bold" in registered_fonts else "DejaVuSans"
    elif "NotoSans-Bold" in registered_fonts or "NotoSans" in registered_fonts:
        currency_font_bold = "NotoSans-Bold" if "NotoSans-Bold" in registered_fonts else "NotoSans"
    elif "Exo2-Bold" in registered_fonts or "Exo2" in registered_fonts:
        currency_font_bold = "Exo2-Bold" if "Exo2-Bold" in registered_fonts else "Exo2"

    if currency_font_bold:
        amount_par_style = ParagraphStyle("amt_par", fontName=currency_font_bold, fontSize=15, alignment=2, leading=20)
        label_par_style = ParagraphStyle("label_par", fontName=bold_font, fontSize=11)
        amount_par = Paragraph(f"₹ {net_value:,.2f}", amount_par_style)
        label_par = Paragraph("<b>Net Pay (INR)</b>", label_par_style)
    else:
        # fallback
        amount_par_style = ParagraphStyle("amt_par", fontName=bold_font, fontSize=15, alignment=2, leading=20)
        label_par_style = ParagraphStyle("label_par", fontName=bold_font, fontSize=11)
        amount_par = Paragraph(f"Rs. {net_value:,.2f}", amount_par_style)
        label_par = Paragraph("<b>Net Pay (INR)</b>", label_par_style)

    net_table = Table([[label_par, amount_par]], colWidths=[100*mm, 75*mm])
    net_table.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,-1),colors.whitesmoke),
        ("BOX",(0,0),(-1,-1),0.5,colors.grey),
        ("LEFTPADDING",(0,0),(-1,-1),10),
        ("RIGHTPADDING",(0,0),(-1,-1),10),
        ("VALIGN",(0,0),(-1,-1),"MIDDLE"),
        ("FONTNAME",(0,0),(-1,-1), base_font),
    ]))
    story.append(net_table)
    story.append(Spacer(1, 8))

    # Amount in words
    story.append(Paragraph(f"<b>Amount in Words:</b> {amount_in_words(net_value)}", styles['Normal']))
    story.append(Spacer(1, 12))

    # ===== Signature area (inserted above the final footer lines) =====
    # If a signature path is provided in payload, display it centered-right and the name under it.
    sig_path = payload.get("signature_path")
    sig_name = payload.get("signature_name", "")
    if sig_path and os.path.exists(sig_path):
        try:
            # keep signature width reasonable (~45mm) while preserving aspect ratio
            with PILImage.open(sig_path) as sp:
                ow, oh = sp.size
                target_w = 45 * mm
                ratio = target_w / float(ow)
                target_h = oh * ratio
            sig_img = RLImage(sig_path, width=target_w, height=target_h)
            # place signature on right column (aligned with net pay box)
            right_cell = Table([[sig_img]], colWidths=[35*mm])
            right_cell.setStyle(TableStyle([("ALIGN",(0,0),(0,0),"CENTER"), ("VALIGN",(0,0),(0,0),"BOTTOM")]))
            # build combined table where left is empty space, right contains signature
            sig_table = Table([["", right_cell]], colWidths=[135*mm, 35*mm])
            sig_table.setStyle(TableStyle([("ALIGN",(1,0),(1,0),"RIGHT"), ("VALIGN",(0,0),(-1,-1),"MIDDLE"), ("LEFTPADDING",(0,0),(-1,-1),0), ("RIGHTPADDING",(0,0),(-1,-1),0)]))
            story.append(sig_table)
            # authorised person name under signature (right aligned)
            if sig_name:
                name_par = Paragraph(f"<b>{sig_name}</b>", ParagraphStyle("signame", fontName=bold_font, fontSize=9, alignment=2))
                story.append(name_par)
            story.append(Spacer(1, 12))
        except Exception as e:
            print("Signature insertion error:", e)
    # =================================================================

    # Final spacer for footer lines
    story.append(Spacer(1, 40))

    # watermark temp cleanup handled inside create_watermark and here
    watermark_temp = None
    if os.path.exists(COMPANY.get("bg_logo_path", "static/logo_bg.png")):
        watermark_temp = create_watermark(COMPANY.get("bg_logo_path", "static/logo_bg.png"), alpha_factor=0.10)

    doc = SimpleDocTemplate(output_path, pagesize=A4,
                            rightMargin=18*mm, leftMargin=18*mm,
                            topMargin=18*mm, bottomMargin=60*mm)
    onpage = lambda canvas_obj, doc_obj: draw_decor(canvas_obj, doc_obj, watermark_path=watermark_temp)
    try:
        doc.build(story, onFirstPage=onpage, onLaterPages=onpage)
    finally:
        if watermark_temp and os.path.exists(watermark_temp):
            try:
                os.remove(watermark_temp)
            except Exception:
                pass

# Routes
@app.route("/")
def index():
    emps = load_employees()
    logo_exists = os.path.exists(COMPANY.get("logo_path", "static/logo.png"))
    bg_exists = os.path.exists(COMPANY.get("bg_logo_path", "static/logo_bg.png"))
    sig_exists = os.path.exists(DEFAULT_SIGNATURE_PATH)
    return render_template("index.html", employees=emps, company=COMPANY, logo_exists=logo_exists, bg_exists=bg_exists, sig_exists=sig_exists)

@app.route("/employee/add", methods=["POST"])
def add_employee():
    data = load_employees()
    new_id = 1
    if data:
        new_id = max(int(e['id']) for e in data) + 1
    keys = request.form.getlist("attr_key[]")
    vals = request.form.getlist("attr_value[]")
    custom = {}
    for k,v in zip(keys, vals):
        if k.strip():
            custom[k.strip()] = v.strip()
    emp = {
        "id": new_id,
        "name": request.form.get("name"),
        "employee_id": request.form.get("employee_id"),
        "pf": request.form.get("pf"),
        "pan": request.form.get("pan"),
        "bank": request.form.get("bank"),
        "account": request.form.get("account"),
        "branch": request.form.get("branch"),
        "designation": request.form.get("designation",""),
        "department": request.form.get("department",""),
        "email": request.form.get("email",""),
        "phone": request.form.get("phone",""),
        "custom_attrs": custom
    }
    data.append(emp)
    save_employees(data)
    flash("Employee added.")
    return redirect(url_for("index"))

@app.route("/upload_logo", methods=["POST"])
def upload_logo():
    f = request.files.get("logo")
    if not f:
        flash("No file selected.")
        return redirect(url_for("index"))
    allowed = {"png","jpg","jpeg","gif"}
    filename = f.filename
    if "." in filename and filename.rsplit(".",1)[1].lower() in allowed:
        save_path = os.path.join("static", "logo.png")
        f.save(save_path)
        flash("Logo uploaded.")
    else:
        flash("Invalid file type. Use png/jpg/jpeg/gif.")
    return redirect(url_for("index"))

@app.route("/upload_bg_logo", methods=["POST"])
def upload_bg_logo():
    f = request.files.get("bg_logo")
    if not f:
        flash("No background file selected.")
        return redirect(url_for("index"))
    allowed = {"png","jpg","jpeg","gif"}
    filename = f.filename
    if "." in filename and filename.rsplit(".",1)[1].lower() in allowed:
        save_path = os.path.join("static", "logo_bg.png")
        f.save(save_path)
        flash("Background logo uploaded.")
    else:
        flash("Invalid file type. Use png/jpg/jpeg/gif.")
    return redirect(url_for("index"))

@app.route("/upload_signature", methods=["POST"])
def upload_signature():
    f = request.files.get("signature")
    if not f:
        flash("No signature file selected.")
        return redirect(url_for("index"))
    allowed = {"png","jpg","jpeg","gif"}
    filename = f.filename
    if "." in filename and filename.rsplit(".",1)[1].lower() in allowed:
        save_path = DEFAULT_SIGNATURE_PATH
        f.save(save_path)
        flash("Default signature uploaded.")
    else:
        flash("Invalid file type. Use png/jpg/jpeg/gif.")
    return redirect(url_for("index"))

@app.route("/employee/<int:emp_id>/generate", methods=["GET","POST"])
def generate(emp_id):
    emp = get_employee(emp_id)
    if not emp:
        flash("Employee not found.")
        return redirect(url_for("index"))
    if request.method == "GET":
        return render_template("generate.html", employee=emp, company=COMPANY)
    # collect earnings/deductions
    e_keys = request.form.getlist("earn_key[]")
    e_vals = request.form.getlist("earn_val[]")
    d_keys = request.form.getlist("ded_key[]")
    d_vals = request.form.getlist("ded_val[]")
    earnings = {}
    deductions = {}
    for k,v in zip(e_keys, e_vals):
        if k.strip():
            try:
                earnings[k.strip()] = float(v or 0)
            except:
                earnings[k.strip()] = 0.0
    for k,v in zip(d_keys, d_vals):
        if k.strip():
            try:
                deductions[k.strip()] = float(v or 0)
            except:
                deductions[k.strip()] = 0.0
    gross = sum(earnings.values())
    total_ded = sum(deductions.values())
    net_pay = gross - total_ded

    # Signature handling:
    signature_path = None
    # 1) If user checked "use_default_signature" and default exists, use that
    use_default = request.form.get("use_default_signature")
    if use_default == "on" and os.path.exists(DEFAULT_SIGNATURE_PATH):
        signature_path = DEFAULT_SIGNATURE_PATH
    # 2) If user uploaded a signature for this payslip, prefer that (temporary file)
    uploaded_sig = request.files.get("signature")
    temp_sig_path = None
    if uploaded_sig and uploaded_sig.filename:
        allowed = {"png","jpg","jpeg","gif"}
        if "." in uploaded_sig.filename and uploaded_sig.filename.rsplit(".",1)[1].lower() in allowed:
            tmpf = tempfile.NamedTemporaryFile(delete=False, suffix=os.path.splitext(uploaded_sig.filename)[1])
            uploaded_sig.save(tmpf.name)
            temp_sig_path = tmpf.name
            signature_path = temp_sig_path
        else:
            flash("Signature file must be png/jpg/jpeg/gif")
            return redirect(url_for("generate", emp_id=emp_id))

    signature_name = request.form.get("signature_name","").strip()

    payload = {
        "employee_name": emp["name"],
        "employee_id": emp["employee_id"],
        "pay_date": request.form.get("pay_date") or datetime.now().strftime("%d/%m/%Y"),
        "pay_period": request.form.get("pay_period") or datetime.now().strftime("%B %Y"),
        "paid_days": request.form.get("paid_days", 30),
        "lop_days": request.form.get("lop_days", 0),
        "bank_name": emp.get("bank",""),
        "account": emp.get("account",""),
        "designation": emp.get("designation",""),
        "department": emp.get("department",""),
        "email": emp.get("email",""),
        "phone": emp.get("phone",""),
        "custom_attrs": emp.get("custom_attrs", {}),
        "earnings": earnings,
        "deductions": deductions,
        "gross": gross,
        "total_deductions": total_ded,
        "net_pay": net_pay,
        # signature fields
        "signature_path": signature_path,
        "signature_name": signature_name
    }

    safe_period = payload['pay_period'].replace(' ','_')
    fname = f"payslip_{emp['employee_id']}_{safe_period}.pdf"
    out_path = os.path.join(OUTPUT_DIR, fname)
    create_payslip_pdf(payload, out_path)

    # schedule removal of temporary signature file (if any) after response
    @after_this_request
    def cleanup(response):
        try:
            if temp_sig_path and os.path.exists(temp_sig_path):
                os.remove(temp_sig_path)
        except Exception:
            pass
        return response

    return send_file(out_path, as_attachment=True)

if __name__ == "__main__":
    app.run(debug=True, port=5000)
