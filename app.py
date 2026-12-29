from flask import Flask, render_template, request, redirect, url_for, flash, session
from decimal import Decimal, InvalidOperation
import os
import sqlite3
from pathlib import Path
from datetime import datetime
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash

# Creating first application
app = Flask(__name__)

app.secret_key = os.environ.get("FLASK_SECRET_KEY")

if not app.secret_key:
    raise RuntimeError(
        "FLASK_SECRET_KEY environment variable is not set."
    )

DB_PATH = Path("database/expenses.db")

def login_required(function):

    @wraps(function)
    def decorated_function(*args, **kwargs):

        if "user_id" not in session:
            flash(
                "Please log in to continue.",
                "warning"
            )

            return redirect(url_for("login"))

        return function(*args, **kwargs)

    return decorated_function

def init_db():
    DB_PATH.parent.mkdir(exist_ok=True)

    connection = sqlite3.connect(DB_PATH)

    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                description TEXT NOT NULL,
                amount TEXT NOT NULL,
                category TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # Create users table
        connection.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Check existing database columns
        columns = connection.execute(
            "PRAGMA table_info(expenses)"
        ).fetchall()

        column_names = [column[1] for column in columns]
        
                # Add user_id to expenses if it does not exist
        if "user_id" not in column_names:
            connection.execute("""
                ALTER TABLE expenses
                ADD COLUMN user_id INTEGER
            """)

        # Assign existing transactions to the first registered user
        first_user = connection.execute("""
            SELECT id
            FROM users
            ORDER BY id
            LIMIT 1
        """).fetchone()

        if first_user:
            connection.execute("""
                UPDATE expenses
                SET user_id = ?
                WHERE user_id IS NULL
            """, (first_user[0],))

        # Add transaction_date if it does not exist
        if "transaction_date" not in column_names:
            connection.execute("""
                ALTER TABLE expenses
                ADD COLUMN transaction_date TEXT
            """)

        # Add transaction_type if it does not exist
        if "transaction_type" not in column_names:
            connection.execute("""
                ALTER TABLE expenses
                ADD COLUMN transaction_type TEXT NOT NULL DEFAULT 'expense'
            """)

        # Fill missing transaction dates for existing records
        connection.execute("""
            UPDATE expenses
            SET transaction_date = DATE(created_at)
            WHERE transaction_date IS NULL
        """)

        connection.commit()

    finally:
        connection.close()

@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        username = request.form.get(
            "username", ""
        ).strip()

        email = request.form.get(
            "email", ""
        ).strip().lower()

        password = request.form.get(
            "password", ""
        )

        confirm_password = request.form.get(
            "confirm_password", ""
        )

        errors = []

        # Validate username
        if not username:
            errors.append("Username cannot be empty.")

        # Validate email
        if not email or "@" not in email:
            errors.append("Please enter a valid email address.")

        # Validate password
        if len(password) < 8:
            errors.append("Password must contain at least 8 characters.")

        # Confirm password
        if password != confirm_password:
            errors.append("Passwords do not match.")

        if errors:
            return render_template(
                "register.html",
                errors=errors,
                username=username,
                email=email
            )

        # Hash the password
        password_hash = generate_password_hash(password)

        connection = sqlite3.connect(DB_PATH)

        try:
            cursor = connection.execute(
                """
                INSERT INTO users
                (username, email, password_hash)
                VALUES (?, ?, ?)
                """,
                (
                    username,
                    email,
                    password_hash
                )
            )

            connection.commit()

            # Get the newly registered user's ID
            user_id = cursor.lastrowid

        except sqlite3.IntegrityError:

            flash(
                "Username or email already exists.",
                "danger"
            )

            return render_template(
                "register.html",
                username=username,
                email=email
            )

        finally:
            connection.close()

        # Automatically log in the newly registered user
        session.clear()

        session["user_id"] = user_id
        session["username"] = username

        flash(
            "Registration successful! Welcome to your dashboard.",
            "success"
        )

        return redirect("/")

        # return redirect(url_for("login"))

    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        login_identifier = request.form.get(
            "username_or_email", ""
        ).strip()

        password = request.form.get(
            "password", ""
        )

        if not login_identifier or not password:

            flash(
                "Please enter your username/email and password.",
                "danger"
            )

            return render_template(
                "login.html",
                username_or_email=login_identifier
            )

        connection = sqlite3.connect(DB_PATH)

        connection.row_factory = sqlite3.Row

        try:

            user = connection.execute(
                """
                SELECT id, username, email, password_hash
                FROM users
                WHERE username = ? COLLATE NOCASE
                   OR email = ? COLLATE NOCASE
                """,
                (
                    login_identifier,
                    login_identifier
                )
            ).fetchone()

        finally:
            connection.close()

        # Verify the user's password
        if user is None or not check_password_hash(
            user["password_hash"],
            password
        ):

            flash(
                "Invalid username/email or password.",
                "danger"
            )

            return render_template(
                "login.html",
                username_or_email=login_identifier
            )

        # Create a new login session
        session.clear()

        session["user_id"] = user["id"]
        session["username"] = user["username"]

        flash(
            "Login successful! Welcome back.",
            "success"
        )

        return redirect("/")

    return render_template("login.html")

@app.route("/logout", methods=["POST"])
def logout():

    session.clear()

    flash(
        "You have been logged out successfully.",
        "success"
    )

    return redirect(url_for("login"))

# Defining the home page
@app.route("/")
@login_required
def home():
    app_name = "Python Expense Tracker"
    
    categories = [
        "Food",
        "Transport",
        "Education",
        "Shopping",
        "Entertainment"
    ]
    
    return render_template(
        "index.html",
        application_name = app_name,
        categories = categories
    )
    

@app.route("/add-expense", methods=["GET", "POST"])
@login_required
def add_expense():
    
    # Ensure the user is logged in
    if "user_id" not in session:
        flash("Please log in to continue.", "warning")
        return redirect(url_for("login"))

    # Predefined categories
    expense_categories = [
        "Food",
        "Transport",
        "Education",
        "Shopping",
        "Entertainment",
        "Healthcare",
        "Utilities",
        "Other Expenses"
    ]

    income_categories = [
        "Salary",
        "Freelancing",
        "Business",
        "Investment Returns",
        "Interest",
        "Refunds",
        "Other Income"
    ]

    if request.method == "POST":

        description = request.form.get(
            "description", ""
        ).strip()

        amount_input = request.form.get(
            "amount", ""
        ).strip()

        category = request.form.get("category", "")

        transaction_type = request.form.get(
            "transaction_type", "expense"
        ).strip()

        transaction_date_input = request.form.get(
            "transaction_date", ""
        ).strip()

        errors = []

        # Validate description
        if not description:
            errors.append("Description cannot be empty.")

        # Validate transaction type
        if transaction_type not in ["income", "expense"]:
            errors.append("Please select a valid transaction type.")

        # Validate amount
        try:
            amount = Decimal(amount_input)

            if not amount.is_finite() or amount <= 0:
                errors.append("Amount must be greater than zero.")

        except InvalidOperation:
            amount = None
            errors.append("Please enter a valid amount.")

        # Validate category according to transaction type
        if transaction_type == "expense":
            allowed_categories = expense_categories
        else:
            allowed_categories = income_categories

        if category not in allowed_categories:
            errors.append("Please select a valid category.")

        # Validate transaction date
        try:
            transaction_date = datetime.strptime(
                transaction_date_input,
                "%Y-%m-%d"
            ).date()

        except ValueError:
            transaction_date = None
            errors.append("Please enter a valid transaction date.")

        # Display errors if validation fails
        if errors:
            return render_template(
                "add_expense.html",
                errors=errors
            )

        # Save transaction in database
        connection = sqlite3.connect(DB_PATH)

        try:
            connection.execute(
                """
                INSERT INTO expenses
                (
                    user_id,
                    description,
                    amount,
                    category,
                    transaction_type,
                    transaction_date
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    session["user_id"],
                    description,
                    str(amount),
                    category,
                    transaction_type,
                    transaction_date.isoformat()
                )
            )

            connection.commit()

        finally:
            connection.close()

        flash(
            f"{transaction_type.capitalize()} added successfully!",
            "success"
        )

        return redirect(url_for("view_expenses"))

    return render_template("add_expense.html")

@app.route("/expenses")
@login_required
def view_expenses():
    
    # Ensure the user is logged in
    if "user_id" not in session:
        flash("Please log in to view your expenses.", "warning")
        return redirect(url_for("login"))

    sort_by = request.args.get("sort_by", "transaction_date")
    sort_order = request.args.get("sort_order", "DESC")
    category = request.args.get("category", "all")

    start_date = request.args.get("start_date", "").strip()
    end_date = request.args.get("end_date", "").strip()

    allowed_columns = [
        "transaction_date",
        "created_at"
    ]

    allowed_orders = [
        "ASC",
        "DESC"
    ]

    allowed_categories = [
        "Food",
        "Transport",
        "Education",
        "Shopping",
        "Entertainment"
    ]

    if sort_by not in allowed_columns:
        sort_by = "transaction_date"

    if sort_order not in allowed_orders:
        sort_order = "DESC"

    if category != "all" and category not in allowed_categories:
        category = "all"

    errors = []

    # Validate date inputs
    try:
        if start_date:
            datetime.strptime(start_date, "%Y-%m-%d")
    except ValueError:
        errors.append("Please enter a valid start date.")

    try:
        if end_date:
            datetime.strptime(end_date, "%Y-%m-%d")
    except ValueError:
        errors.append("Please enter a valid end date.")

    if start_date and end_date and start_date > end_date:
        errors.append("Start date cannot be after end date.")

    connection = sqlite3.connect(DB_PATH)

    try:
        connection.row_factory = sqlite3.Row

        # Retrieve only the logged-in user's transactions
        query = "SELECT * FROM expenses WHERE user_id = ?"
        parameters = [session["user_id"]]

        if category != "all":
            query += " AND category = ?"
            parameters.append(category)

        if start_date:
            query += " AND transaction_date >= ?"
            parameters.append(start_date)

        if end_date:
            query += " AND transaction_date <= ?"
            parameters.append(end_date)

        if errors:
            expenses = []
        else:
            query += f" ORDER BY {sort_by} {sort_order}, id DESC"

            expenses = connection.execute(
                query,
                parameters
            ).fetchall()

    finally:
        connection.close()

    return render_template(
        "expenses.html",
        expenses=expenses,
        sort_by=sort_by,
        sort_order=sort_order,
        category=category,
        start_date=start_date,
        end_date=end_date,
        errors=errors
    )
    

@app.route("/edit-expense/<int:expense_id>", methods=["GET", "POST"])
@login_required
def edit_expense(expense_id):

    # Predefined categories
    expense_categories = [
        "Food",
        "Transport",
        "Education",
        "Shopping",
        "Entertainment",
        "Healthcare",
        "Utilities",
        "Other Expenses"
    ]

    income_categories = [
        "Salary",
        "Freelancing",
        "Business",
        "Investment Returns",
        "Interest",
        "Refunds",
        "Other Income"
    ]

    # Retrieve the transaction belonging to the logged-in user
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row

    try:
        expense = connection.execute(
            """
            SELECT *
            FROM expenses
            WHERE id = ? AND user_id = ?
            """,
            (expense_id, session["user_id"])
        ).fetchone()

    finally:
        connection.close()

    if expense is None:
        return "Transaction not found", 404

    if request.method == "POST":

        description = request.form.get(
            "description", ""
        ).strip()

        amount_input = request.form.get(
            "amount", ""
        ).strip()

        category = request.form.get(
            "category", ""
        )

        transaction_type = request.form.get(
            "transaction_type", ""
        ).strip()

        transaction_date_input = request.form.get(
            "transaction_date", ""
        ).strip()

        errors = []

        # Validate description
        if not description:
            errors.append("Description cannot be empty.")

        # Validate transaction type
        if transaction_type not in ["income", "expense"]:
            errors.append("Please select a valid transaction type.")

        # Validate amount
        try:
            amount = Decimal(amount_input)

            if not amount.is_finite() or amount <= 0:
                errors.append("Amount must be greater than zero.")

        except InvalidOperation:
            amount = None
            errors.append("Please enter a valid amount.")

        # Validate category according to transaction type
        if transaction_type == "expense":
            allowed_categories = expense_categories
        else:
            allowed_categories = income_categories

        if category not in allowed_categories:
            errors.append("Please select a valid category.")

        # Validate transaction date
        try:
            transaction_date = datetime.strptime(
                transaction_date_input,
                "%Y-%m-%d"
            ).date()

        except ValueError:
            transaction_date = None
            errors.append("Please enter a valid transaction date.")

        # Preserve submitted values if validation fails
        form_data = {
            "description": description,
            "amount": amount_input,
            "category": category,
            "transaction_type": transaction_type,
            "transaction_date": transaction_date_input
        }

        if errors:
            return render_template(
                "edit_expense.html",
                expense=expense,
                errors=errors,
                form_data=form_data,
                expense_categories=expense_categories,
                income_categories=income_categories
            )

        # Update transaction
        connection = sqlite3.connect(DB_PATH)

        try:
            connection.execute(
                """
                UPDATE expenses
                SET description = ?,
                    amount = ?,
                    category = ?,
                    transaction_type = ?,
                    transaction_date = ?
                WHERE id = ? AND user_id = ?
                """,
                (
                    description,
                    str(amount),
                    category,
                    transaction_type,
                    transaction_date.isoformat(),
                    expense_id,
                    session["user_id"]
                )
            )

            connection.commit()

        finally:
            connection.close()

        flash("Transaction updated successfully!", "success")

        return redirect(url_for("view_expenses"))

    return render_template(
        "edit_expense.html",
        expense=expense,
        expense_categories=expense_categories,
        income_categories=income_categories
    )
    
@app.route("/delete-expense/<int:expense_id>", methods=["GET", "POST"])
@login_required
def delete_expense(expense_id):
    
    # Ensure the user is logged in
    if "user_id" not in session:
        flash("Please log in to continue.", "warning")
        return redirect(url_for("login"))

    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row

    try:
        expense = connection.execute(
            """
            SELECT *
            FROM expenses
            WHERE id = ? AND user_id = ?
            """,
            (expense_id, session["user_id"])
        ).fetchone()
    finally:
        connection.close()

    if expense is None:
        return "Expense not found", 404

    if request.method == "POST":

        connection = sqlite3.connect(DB_PATH)

        try:
            connection.execute(
                """
                DELETE FROM expenses
                WHERE id = ? AND user_id = ?
                """,
                (expense_id, session["user_id"])
            )

            connection.commit()

        finally:
            connection.close()
            
        flash("Expense deleted successfully!", "success")

        return redirect(url_for("view_expenses"))

    return render_template(
        "delete_expense.html",
        expense=expense
    )
    
init_db()

# Running the application
if __name__ == "__main__":
    app.run(debug=True)