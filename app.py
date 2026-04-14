import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from flask import Flask, render_template, request, redirect, url_for, session, Response
import sqlite3
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import timedelta, date
import calendar
import csv
import io
import random, time, os
from werkzeug.utils import secure_filename
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
# ================= APP CONFIG =================
app = Flask(__name__)
app.secret_key = "simple-dev-secret-key"
app.permanent_session_lifetime = timedelta(days=7)

UPLOAD_FOLDER = "static/uploads"
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg"}
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

# ================= HELPERS =================
def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

# ================= DATABASE =================
def get_db_connection():
    conn = sqlite3.connect("users.db")
    conn.row_factory = sqlite3.Row
    return conn

def create_table():
    conn = get_db_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            mobile TEXT UNIQUE NOT NULL,
            gender TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'user',
            profile_image TEXT DEFAULT 'default.png',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.execute("""
    CREATE TABLE IF NOT EXISTS expenses(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username text NOT NULL,
    title TEXT not null,
    amount REAL NOT NULL,
    category TEXT NOT NULL,
    date TEXT NOT NULL
    )
    """)

    conn.execute("""
    CREATE TABLE IF NOT EXISTS budgets(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL,
    month_year TEXT NOT NULL,
    budget_amount REAL NOT NULL,
    UNIQUE(username, month_year)
    )
    """)

    conn.execute("""
    CREATE TABLE IF NOT EXISTS contact_queries(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    subject TEXT NOT NULL,
    message TEXT NOT NULL,
    submitted_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    status TEXT DEFAULT 'unread'
    )
    """)
    conn.commit()
    conn.close()

create_table()

# ================= ROUTES =================
@app.route("/")
def index():
    if "user" in session:
        return redirect(url_for("home"))
    return redirect(url_for("login"))

from datetime import date

@app.route("/home")
def home():

    if "user" not in session:
        return redirect(url_for("login"))

    conn = get_db_connection()

    user = conn.execute(
        "SELECT username, profile_image FROM users WHERE username=?",
        (session["user"],)
    ).fetchone()

    today = date.today()

    today_str = today.strftime("%Y-%m-%d")
    month_str = today.strftime("%Y-%m")
    year_str = today.strftime("%Y")

    day_name = today.strftime("%A")
    month_name = today.strftime("%B")
    year_name = today.strftime("%Y")

    total_display = today.strftime("%d %B %Y")
    month_display = today.strftime("%B %Y")
    year_display = today.strftime("%Y")


    daily = conn.execute(
        "SELECT SUM(amount) as total FROM expenses WHERE username=? AND date=?",
        (session["user"], today_str)
    ).fetchone()

    monthly = conn.execute(
        "SELECT SUM(amount) as total FROM expenses WHERE username=? AND strftime('%Y-%m', date)=?",
        (session["user"], month_str)
    ).fetchone()

    yearly = conn.execute(
        "SELECT SUM(amount) as total FROM expenses WHERE username=? AND strftime('%Y', date)=?",
        (session["user"], year_str)
    ).fetchone()

    # Get monthly budget
    budget = conn.execute(
        "SELECT budget_amount FROM budgets WHERE username=? AND month_year=?",
        (session["user"], month_str)
    ).fetchone()

    budget_amount = budget["budget_amount"] if budget else 0
    monthly_spent = monthly["total"] or 0
    remaining_budget = budget_amount - monthly_spent if budget_amount > 0 else 0

    # Generate warning message
    warning = ""
    if budget_amount > 0:
        if remaining_budget < 0:
            warning = "Budget exceeded! You have overspent by ₹{:.2f}".format(-remaining_budget)
        elif remaining_budget < budget_amount * 0.1:
            warning = "Warning: Budget running low! Only ₹{:.2f} remaining.".format(remaining_budget)

    conn.close()

    return render_template(
        "home.html",

        username=user["username"],
        profile_image=user["profile_image"],

        daily=daily["total"] or 0,
        monthly=monthly_spent,
        yearly=yearly["total"] or 0,

        budget=budget_amount,
        remaining=remaining_budget,
        warning=warning,

        day_name=day_name,
        month_name=month_name,
        year_name=year_name,

        total_display=total_display,
        month_display=month_display,
        year_display=year_display,
    )

@app.route("/set-budget", methods=["GET", "POST"])
def set_budget():
    if "user" not in session:
        return redirect(url_for("login"))
    
    message = ""
    current_budget = 0
    
    if request.method == "POST":
        budget_amount = request.form.get("budget_amount", "").strip()
        
        if not budget_amount:
            message = "Please enter a budget amount"
        else:
            try:
                budget_amount = float(budget_amount)
                if budget_amount <= 0:
                    message = "Budget amount must be positive"
                else:
                    conn = get_db_connection()
                    today = date.today().strftime("%Y-%m")
                    month_year = today.strftime("%Y-%m")
                    
                    # Insert or replace budget
                    conn.execute("""
                        INSERT OR REPLACE INTO budgets (username, month_year, budget_amount)
                        VALUES (?, ?, ?)
                    """, (session["user"], month_year, budget_amount))
                    conn.commit()
                    conn.close()
                    message = "Budget set successfully!"
            except ValueError:
                message = "Invalid budget amount"
    
    # Get current budget
    conn = get_db_connection()
    today = date.today()
    month_year = today.strftime("%Y-%m")
    budget_row = conn.execute(
        "SELECT budget_amount FROM budgets WHERE username=? AND month_year=?",
        (session["user"], month_year)
    ).fetchone()
    if budget_row:
        current_budget = budget_row["budget_amount"]
    conn.close()
    
    return render_template("set_budget.html", message=message, current_budget=current_budget)

# ================= SIGNUP =================
@app.route("/signup", methods=["GET", "POST"])
def signup():
    message = ""

    if request.method == "POST":
        username = request.form["username"].strip()
        email = request.form["email"].strip()
        password = request.form["password"]
        mobile = request.form["mobile"]
        gender = request.form["gender"]
        role = request.form.get("role", "user")
        admin_key = request.form.get("admin_key")

        if role == "admin" and admin_key != "ADMIN123":
            return render_template("signup.html", message="Invalid admin key ❌")

        # Profile image
        file = request.files.get("profile_image")
        filename = "default.png"

        if file and file.filename:
            if allowed_file(file.filename):
                ext = file.filename.rsplit(".", 1)[1].lower()
                filename = f"{username}_{int(time.time())}.{ext}"
                file.save(os.path.join(app.config["UPLOAD_FOLDER"], filename))
            else:
                return render_template("signup.html", message="Only PNG, JPG, JPEG allowed ❌")

        hashed_password = generate_password_hash(password)

        try:
            conn = get_db_connection()
            conn.execute("""
                INSERT INTO users (username, email, password, mobile, gender, role, profile_image)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (username, email, hashed_password, mobile, gender, role, filename))
            conn.commit()
            conn.close()
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            message = "Username / Email / Mobile already exists ❌"

    return render_template("signup.html", message=message)

# ================= LOGIN =================
@app.route("/login", methods=["GET", "POST"])
def login():
    message = ""

    if request.method == "POST":
        login_value = request.form["username"]  # username OR email
        password = request.form["password"]
        remember = request.form.get("remember")

        conn = get_db_connection()
        user = conn.execute("""
            SELECT * FROM users
            WHERE username=? OR email=?
        """, (login_value, login_value)).fetchone()
        conn.close()

        if user and check_password_hash(user["password"], password):
            session["user"] = user["username"]
            session["role"] = user["role"]
            session.permanent = bool(remember)
            return redirect(url_for("home"))
        else:
            message = "Invalid login credentials ❌"

    return render_template("login.html", message=message)

# ================= LOGOUT =================
@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))
@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    message = ""

    if request.method == "POST":
        email = request.form["email"]

        conn = get_db_connection()
        user = conn.execute(
            "SELECT * FROM users WHERE email=?",
            (email,)
        ).fetchone()
        conn.close()

        if user:
            otp = str(random.randint(100000, 999999))

            session["reset_user"] = user["username"]
            session["otp"] = otp
            session["otp_time"] = time.time()

            return redirect(url_for("verify_otp"))
        else:
            message = "Email not registered ❌"

    return render_template("forgot_password.html", message=message)


# ================= VERIFY OTP =================
@app.route("/verify-otp", methods=["GET", "POST"])
def verify_otp():
    message = ""

    if "otp" not in session:
        return redirect(url_for("forgot_password"))

    if request.method == "POST":
        entered_otp = request.form["otp"]
        new_password = request.form["new_password"]

        if time.time() - session["otp_time"] > 120:
            message = "OTP expired ❌"
        elif entered_otp == session["otp"]:
            hashed_password = generate_password_hash(new_password)

            conn = get_db_connection()
            conn.execute(
                "UPDATE users SET password=? WHERE username=?",
                (hashed_password, session["reset_user"])
            )
            conn.commit()
            conn.close()

            session.clear()
            return redirect(url_for("login"))
        else:
            message = "Invalid OTP ❌"

    return render_template("verify_otp.html", message=message)


#========admin========= #
@app.route("/admin")
def admin_panel():

    if "user" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "admin":
        return "Access denied ❌", 403

    conn = get_db_connection()

    total_users = conn.execute(
        "SELECT COUNT(*) FROM users"
    ).fetchone()[0]

    active_users = conn.execute(
        "SELECT COUNT(*) FROM users WHERE role='user'"
    ).fetchone()[0]

    

    conn.close()

    return render_template(
        "admin.html",
        total_users=total_users,
        active_users=active_users,
        
    )

#=================users==================== #
@app.route("/users")
def users():
    if "user" not in session:
        return redirect(url_for("login"))
    if session.get("role") != "admin":
        return "Access denied ❌", 403
    search = request.args.get("search", "").strip()
    conn = get_db_connection()
    if search:
        users = conn.execute(""" SELECT * FROM users WHERE username LIKE ? OR mobile LIKE ? ORDER BY created_at DESC """, (f"%{search}%", f"%{search}%")).fetchall()
    else:
        users = conn.execute("SELECT * FROM users ORDER BY created_at DESC").fetchall()
    conn.close()
    return render_template("users.html", users=users, search=search)

#================= DELETE USER (ADMIN) =================
@app.route("/admin/delete-user/<int:id>")
def delete_user(id):
    if "user" not in session:
        return redirect(url_for("login"))
    if session.get("role") != "admin":
        return "Access denied ❌", 403
    
    conn = get_db_connection()
    # Check if user exists and is not admin
    user = conn.execute("SELECT * FROM users WHERE id=?", (id,)).fetchone()
    if user and user["role"] != "admin":
        conn.execute("DELETE FROM users WHERE id=?", (id,))
        conn.commit()
    conn.close()
    
    return redirect(url_for("users"))

#=================profile==================== #
@app.route("/profile")
def profile():
    if "user" not in session:
        return redirect(url_for("login"))

    conn = get_db_connection()
    user = conn.execute(
        "SELECT * FROM users WHERE username=?",
        (session["user"],)
    ).fetchone()
    conn.close()

    if not user:
        session.clear()
        return redirect(url_for("login"))

    return render_template("profile.html", user=user)

# ================= EDIT PROFILE =================
@app.route("/edit-profile", methods=["GET", "POST"])
def edit_profile():
    if "user" not in session:
        return redirect(url_for("login"))

    conn = get_db_connection()
    user = conn.execute(
        "SELECT * FROM users WHERE username=?",
        (session["user"],)
    ).fetchone()

    if not user:
        conn.close()
        session.clear()
        return redirect(url_for("login"))

    if request.method == "POST":
        new_username = request.form["username"].strip()
        mobile = request.form["mobile"]
        gender = request.form["gender"]

        # 🔒 CHECK USERNAME ALREADY EXISTS
        existing = conn.execute(
            "SELECT id FROM users WHERE username=? AND id!=?",
            (new_username, user["id"])
        ).fetchone()

        if existing:
            conn.close()
            return render_template(
                "edit_profile.html",
                user=user,
                message="Username already taken ❌"
            )

        # 📷 PROFILE IMAGE
        file = request.files.get("profile_image")
        filename = user["profile_image"]

        if file and file.filename and allowed_file(file.filename):
            filename = secure_filename(file.filename)
            file.save(os.path.join(app.config["UPLOAD_FOLDER"], filename))

        # ✅ UPDATE USER
        conn.execute("""
            UPDATE users
            SET username=?, mobile=?, gender=?, profile_image=?
            WHERE id=?
        """, (new_username, mobile, gender, filename, user["id"]))

        conn.commit()
        conn.close()

        # 🔑 VERY IMPORTANT
        session["user"] = new_username

        return redirect(url_for("profile"))

    conn.close()
    return render_template("edit_profile.html", user=user)

#================= DELETE ACCOUNT =================
@app.route("/delete", methods=["GET", "POST"])
def delete_account():
    if "user" not in session:
        return redirect(url_for("login"))

    if request.method == "POST":
        conn = get_db_connection()
        conn.execute(
            "DELETE FROM users WHERE username=?",
            (session["user"],)
        )
        conn.commit()
        conn.close()
        session.clear()
        return redirect(url_for("signup"))

    return render_template("delete.html")




#==================add expenses=================
@app.route("/add-expenses",methods=["GET","POST"])
def add_expenses():
    if "user" not in session:
        return redirect(url_for("login"))
    
    if request.method == "POST":

        title = request.form["title"]
        amount = request.form["amount"]
        category = request.form["category"]
        date = request.form["date"]

        conn = get_db_connection()
        conn.execute("""
                     INSERT INTO expenses (username,title,amount,category,date) VALUES (?,?,?,?,?)""",
                     (session["user"],title,amount,category,date))
        conn.commit()
        conn.close()

        # after adding go to expenses view
        return redirect(url_for("view_expenses"))
    conn = get_db_connection()
    user = conn.execute(
        "SELECT profile_image FROM users WHERE username=?",
        (session["user"],)
    ).fetchone()
    conn.close()
    return render_template("add_expenses.html", profile_image=user["profile_image"])

#=================view expenses=================

@app.route("/view-expenses")
def view_expenses():

    if "user" not in session:
        return redirect(url_for("login"))

    selected_year = request.args.get("year")
    selected_month = request.args.get("month")

    today = date.today()

    if not selected_year:
        selected_year = today.strftime("%Y")

    conn = get_db_connection()

    # If month is selected → filter by year + month
    if selected_month:
        expenses = conn.execute("""
            SELECT * FROM expenses
            WHERE username=?
            AND strftime('%Y-%m', date)=?
            ORDER BY date DESC
        """, (session["user"], selected_month)).fetchall()

        total_amount = conn.execute("""
            SELECT SUM(amount)
            FROM expenses
            WHERE username=?
            AND strftime('%Y-%m', date)=?
        """, (session["user"], selected_month)).fetchone()[0] or 0

    # If only year selected → filter by year
    else:
        expenses = conn.execute("""
            SELECT * FROM expenses
            WHERE username=?
            AND strftime('%Y', date)=?
            ORDER BY date DESC
        """, (session["user"], selected_year)).fetchall()

        total_amount = conn.execute("""
            SELECT SUM(amount)
            FROM expenses
            WHERE username=?
            AND strftime('%Y', date)=?
        """, (session["user"], selected_year)).fetchone()[0] or 0

    user = conn.execute(
        "SELECT profile_image FROM users WHERE username=?",
        (session["user"],)
    ).fetchone()
    conn.close()

    return render_template(
        "view_expenses.html",
        expenses=expenses,
        total_amount=total_amount,
        selected_year=selected_year,
        selected_month=selected_month,
        profile_image=user["profile_image"]
    )

#=================export expenses=================
@app.route("/export-expenses")
def export_expenses():
    if "user" not in session:
        return redirect(url_for("login"))

    conn = get_db_connection()

    # 🔥 REMOVE FILTERS COMPLETELY (for testing)
    expenses = conn.execute("""
        SELECT title, category, date, amount, username
        FROM expenses
    """).fetchall()

    conn.close()

    print("ALL DATA:", expenses)  

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow(["Title", "Category", "Date", "Amount"])

    for e in expenses:
        writer.writerow([e["title"], e["category"], e["date"], e["amount"]])

    output.seek(0)

    return Response(
        output.getvalue(),
        mimetype="expenses/csv",
        headers={"Content-Disposition": "attachment; filename=expenses.csv"}
    )



@app.route("/export-pdf")
def export_pdf():
    if "user" not in session:
        return redirect(url_for("login"))

    selected_month = request.args.get("month")

    conn = get_db_connection()

    # ✅ Base query
    query = """
        SELECT title, category, date, amount
        FROM expenses
        WHERE username=?
    """
    params = [session["user"]]

    # ✅ Apply filter ONLY if valid
    if selected_month and selected_month != "None":
        query += " AND date LIKE ?"
        params.append(f"{selected_month}%")

    query += " ORDER BY date DESC"

    expenses = conn.execute(query, params).fetchall()
    conn.close()

    print("PDF rows:", len(expenses))  # 🔍 Debug (you can remove later)

    # ================= PDF CREATION =================
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)

    elements = []
    styles = getSampleStyleSheet()

    # Title
    elements.append(Paragraph("Expense Report", styles["Title"]))

    # If no data
    if not expenses:
        elements.append(Paragraph("No expenses found.", styles["Normal"]))
    else:
        # Table data
        data = [["Title", "Category", "Date", "Amount"]]

        total = 0
        for e in expenses:
            data.append([
                e["title"],
                e["category"],
                e["date"],
                f"₹ {e['amount']}"
            ])
            total += e["amount"]

        # Add total row
        data.append(["", "", "Total", f"₹ {total}"])

        # Table design
        table = Table(data)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0,0), (-1,0), colors.grey),
            ("TEXTCOLOR",(0,0),(-1,0),colors.white),

            ("GRID", (0,0), (-1,-1), 1, colors.black),

            ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
            ("FONTNAME", (-1,-1), (-1,-1), "Helvetica-Bold"),
        ]))

        elements.append(table)

    # Build PDF
    doc.build(elements)

    buffer.seek(0)

    return Response(
        buffer,
        mimetype="application/pdf",
        headers={
            "Content-Disposition": "attachment; filename=expenses.pdf"
        }
    )
#==================delete expenses=================
@app.route("/delete-expense/<int:id>")
def delete_expense(id):
    if "user" not in session:
        return redirect(url_for("login"))
    
    conn = get_db_connection()

    conn.execute("""DELETE from expenses Where id=? AND username=?""", (id, session["user"]))
    conn.commit()
    conn.close()

    return redirect(url_for("view_expenses"))
    
#========================update expenses=================
@app.route("/edit-expense/<int:id>", methods=["GET","POST"])
def edit_expense(id):

    if "user" not in session:
        return redirect(url_for("login"))

    conn = get_db_connection()

    expense = conn.execute("""
        SELECT * FROM expenses
        WHERE id=? AND username=?
    """, (id, session["user"])).fetchone()

    if request.method == "POST":

        title = request.form["title"]
        amount = request.form["amount"]
        category = request.form["category"]
        date = request.form["date"]

        conn.execute("""
        UPDATE expenses
        SET title=?, amount=?, category=?, date=?
        WHERE id=? AND username=?
        """, (title, amount, category, date, id, session["user"]))

        conn.commit()
        conn.close()

        return redirect(url_for("view_expenses"))

    conn.close()

    return render_template("edit_expense.html", expense=expense)



#==========================expense-analysis=========================================
@app.route('/analytics')
def analytics():
    if "user" not in session:
        return redirect(url_for("login"))

    month = request.args.get("month")
    category = request.args.get("category")

    conn = get_db_connection()
    cursor = conn.cursor()

    query = """
        SELECT category, SUM(amount)
        FROM expenses
        WHERE username=?
    """
    params = [session["user"]]

    if month:
        query += " AND strftime('%Y-%m', date)=?"
        params.append(month)

    if category:
        query += " AND category=?"
        params.append(category)

    query += " GROUP BY category"

    cursor.execute(query, params)
    data = cursor.fetchall()

    categories = [row[0] for row in data]
    amounts = [row[1] for row in data]

    # Daily chart
    query2 = """
        SELECT date, SUM(amount)
        FROM expenses
        WHERE username=?
    """
    params2 = [session["user"]]

    if month:
        query2 += " AND strftime('%Y-%m', date)=?"
        params2.append(month)

    query2 += " GROUP BY date ORDER BY date"

    cursor.execute(query2, params2)
    daily_data = cursor.fetchall()

    dates = [row[0] for row in daily_data]
    daily_totals = [row[1] for row in daily_data]

    conn.close()

    return render_template(
    "analytics.html",
    categories=categories,
    amounts=amounts,
    dates=dates,
    daily_totals=daily_totals,
 
)

#==========================statistics=========================================
@app.route("/statistics")
def statistics():
    if "user" not in session:
        return redirect(url_for("login"))

    selected_year = request.args.get("year")
    selected_month = request.args.get("month")

    today = date.today()

    if not selected_year:
        selected_year = today.strftime("%Y")

    if not selected_month:
        selected_month = today.strftime("%Y-%m")

    conn = get_db_connection()

    expenses = conn.execute(
        """
        SELECT * FROM expenses
        WHERE username=? AND strftime('%Y-%m', date)=?
        ORDER BY date DESC
        """,
        (session["user"], selected_month)
    ).fetchall()

    total_amount = conn.execute(
        "SELECT SUM(amount) FROM expenses WHERE username=? AND strftime('%Y-%m', date)=?",
        (session["user"], selected_month)
    ).fetchone()[0] or 0

    count = len(expenses)

    highest = conn.execute(
        "SELECT MAX(amount) as max_amount FROM expenses WHERE username=? AND strftime('%Y-%m', date)=?",
        (session["user"], selected_month)
    ).fetchone()["max_amount"] or 0

    lowest = conn.execute(
        "SELECT MIN(amount) as min_amount FROM expenses WHERE username=? AND strftime('%Y-%m', date)=?",
        (session["user"], selected_month)
    ).fetchone()["min_amount"] or 0

    # Average per day (based on days in selected month)
    year_int, month_int = map(int, selected_month.split("-"))
    days_in_month = calendar.monthrange(year_int, month_int)[1]
    average_per_day = total_amount / days_in_month if days_in_month else 0

    top_categories = conn.execute(
        """
        SELECT category, SUM(amount) as total
        FROM expenses
        WHERE username=? AND strftime('%Y-%m', date)=?
        GROUP BY category
        ORDER BY total DESC
        LIMIT 5
        """,
        (session["user"], selected_month)
    ).fetchall()

    user = conn.execute(
        "SELECT profile_image FROM users WHERE username=?",
        (session["user"],)
    ).fetchone()
    conn.close()

    return render_template(
        "statistics.html",
        expenses=expenses,
        total_amount=total_amount,
        count=count,
        highest=highest,
        lowest=lowest,
        average_per_day=average_per_day,
        top_categories=top_categories,
        selected_year=selected_year,
        selected_month=selected_month,
        profile_image=user["profile_image"]
    )

#=======================contact=====================
@app.route("/contact", methods=["GET","POST"])
def contact():

    message = ""

    if request.method == "POST":

        name = request.form["name"]
        email = request.form["email"]
        subject = request.form["subject"]
        user_message = request.form["message"]

        conn = get_db_connection()

        conn.execute("""
        INSERT INTO contact_queries(name,email,subject,message)
        VALUES(?,?,?,?)
        """,(name,email,subject,user_message))

        conn.commit()
        conn.close()

        message = "Message sent successfully ✅"

    return render_template("contact.html", message=message)

#===================aboutus==================
@app.route("/aboutus")
def aboutus():
    return render_template("aboutus.html")
#====================contact_queries===============
@app.route("/admin_queries")
def admin_queries():
    if "user" not in session:
        return redirect(url_for("login"))
    if session.get("role") != "admin":
        return "Access denied ❌", 403
    
    search = request.args.get("search", "").strip()
    status_filter = request.args.get("status", "").strip()
    
    conn = get_db_connection()
    
    query = "SELECT * FROM contact_queries"
    params = []
    
    conditions = []
    if search:
        conditions.append("(name LIKE ? OR email LIKE ? OR subject LIKE ? OR message LIKE ?)")
        params.extend([f"%{search}%"] * 4)
    if status_filter:
        conditions.append("status = ?")
        params.append(status_filter)
    
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    
    query += " ORDER BY submitted_at DESC"
    
    queries = conn.execute(query, params).fetchall()
    conn.close()
    
    return render_template("admin_queries.html", queries=queries, search=search, status_filter=status_filter)

#=================mark query read==================== #
@app.route("/admin/mark-query-read/<int:id>")
def mark_query_read(id):
    if "user" not in session:
        return redirect(url_for("login"))
    if session.get("role") != "admin":
        return "Access denied ❌", 403
    
    conn = get_db_connection()
    conn.execute("UPDATE contact_queries SET status = 'read' WHERE id = ?", (id,))
    conn.commit()
    conn.close()
    
    return redirect(url_for("admin_queries"))



# ================= RUN =================
if __name__ == "__main__":
    app.run(debug=True)
