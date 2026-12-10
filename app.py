
from flask import Flask, render_template, request, session, redirect
import psycopg2
import os
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash, check_password_hash

load_dotenv()

app = Flask(__name__)

app.secret_key = os.getenv("SECRET_KEY")

# Railway database connection
def get_connection():
    database_url = os.getenv("DATABASE_URL")

    if not database_url:
        raise ValueError("DATABASE_URL is missing from environment variables.")

    return psycopg2.connect(database_url)


# ------------------------------------------------------------
# DATABASE INITIALIZATION AND AUTOMATIC FIXES
# ------------------------------------------------------------

database_initialized = False


def initialize_database():
    global database_initialized

    if database_initialized:
        return

    connection = get_connection()
    cursor = connection.cursor()

    try:
        # Create tables if they do not exist
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS web_users (
                id SERIAL PRIMARY KEY,
                username VARCHAR(100),
                email VARCHAR(150) UNIQUE,
                password TEXT,
                role VARCHAR(20) DEFAULT 'user',
                status VARCHAR(20) DEFAULT 'active',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS activity_logs (
                id SERIAL PRIMARY KEY,
                user_id INTEGER,
                action TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)

        # Add missing columns to existing users table
        cursor.execute("""
            ALTER TABLE web_users
            ADD COLUMN IF NOT EXISTS username VARCHAR(100);

            ALTER TABLE web_users
            ADD COLUMN IF NOT EXISTS email VARCHAR(150);

            ALTER TABLE web_users
            ADD COLUMN IF NOT EXISTS password TEXT;

            ALTER TABLE web_users
            ADD COLUMN IF NOT EXISTS role VARCHAR(20) DEFAULT 'user';

            ALTER TABLE web_users
            ADD COLUMN IF NOT EXISTS status VARCHAR(20) DEFAULT 'active';

            ALTER TABLE web_users
            ADD COLUMN IF NOT EXISTS created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP;
        """)

        # Add missing columns to existing activity_logs table
        cursor.execute("""
            ALTER TABLE activity_logs
            ADD COLUMN IF NOT EXISTS id SERIAL;

            ALTER TABLE activity_logs
            ADD COLUMN IF NOT EXISTS user_id INTEGER;

            ALTER TABLE activity_logs
            ADD COLUMN IF NOT EXISTS action TEXT;

            ALTER TABLE activity_logs
            ADD COLUMN IF NOT EXISTS created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP;
        """)

        # FIX THE OLD FOREIGN KEY RELATIONSHIP
        # Remove the old relationship and point it to web_users
        cursor.execute("""
            ALTER TABLE activity_logs
            DROP CONSTRAINT IF EXISTS activity_logs_user_id_fkey;

            ALTER TABLE activity_logs
            ADD CONSTRAINT activity_logs_user_id_fkey
            FOREIGN KEY (user_id)
            REFERENCES web_users(id)
            NOT VALID;
        """)

        connection.commit()
        database_initialized = True

    except Exception:
        connection.rollback()
        raise

    finally:
        cursor.close()
        connection.close()


# ------------------------------------------------------------
# HOME
# ------------------------------------------------------------

@app.route("/")
def home():
    return render_template("index.html")


# ------------------------------------------------------------
# SIGNUP
# ------------------------------------------------------------

@app.route("/signup", methods=["GET", "POST"])
def signup():
    message = None

    if request.method == "POST":
        initialize_database()

        connection = get_connection()
        cursor = connection.cursor()

        try:
            username = request.form["username"]
            email = request.form["email"]
            password = request.form["password"]

            cursor.execute(
                "SELECT id FROM web_users WHERE email = %s",
                (email,)
            )

            existing_user = cursor.fetchone()

            if existing_user:
                message = "This email is already registered."

            else:
                hashed_password = generate_password_hash(password)

                cursor.execute("""
                    INSERT INTO web_users
                    (username, email, password)
                    VALUES (%s, %s, %s)
                    RETURNING id
                """, (username, email, hashed_password))

                new_user = cursor.fetchone()

                cursor.execute("""
                    INSERT INTO activity_logs (user_id, action)
                    VALUES (%s, %s)
                """, (new_user[0], "Created an account"))

                connection.commit()

                message = "Account created successfully. You can now log in."

        except Exception:
            connection.rollback()
            raise

        finally:
            cursor.close()
            connection.close()

    return render_template("signup.html", message=message)


# ------------------------------------------------------------
# USER LOGIN
# ------------------------------------------------------------

@app.route("/login", methods=["GET", "POST"])
def login():
    message = None

    if request.method == "POST":
        initialize_database()

        email = request.form["email"]
        password = request.form["password"]

        connection = get_connection()
        cursor = connection.cursor()

        try:
            cursor.execute("""
                SELECT id, username, email, password, role, status
                FROM web_users
                WHERE email = %s
            """, (email,))

            user = cursor.fetchone()

            if user is None:
                message = "This email address is not registered."

            elif not check_password_hash(user[3], password):
                message = "Incorrect password. Please try again."

            elif user[5] != "active":
                message = "This account is inactive. Please contact an administrator."

            else:
                session["user_id"] = user[0]
                session["username"] = user[1]
                session["role"] = user[4]

                cursor.execute("""
                    INSERT INTO activity_logs (user_id, action)
                    VALUES (%s, %s)
                """, (user[0], "Logged in"))

                connection.commit()

                if user[4] == "admin":
                    return redirect("/admin/dashboard")

                return redirect("/dashboard")

        finally:
            cursor.close()
            connection.close()

    return render_template("login.html", message=message)


# ------------------------------------------------------------
# USER DASHBOARD
# ------------------------------------------------------------

@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return redirect("/login")

    if session["role"] == "admin":
        return redirect("/admin/dashboard")

    return render_template(
        "dashboard.html",
        username=session["username"]
    )


# ------------------------------------------------------------
# ADMIN LOGIN
# ------------------------------------------------------------

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    message = None

    if request.method == "POST":
        initialize_database()

        email = request.form["email"]
        password = request.form["password"]

        connection = get_connection()
        cursor = connection.cursor()

        try:
            cursor.execute("""
                SELECT id, username, email, password, role, status
                FROM web_users
                WHERE email = %s AND role = 'admin'
            """, (email,))

            admin = cursor.fetchone()

            if admin is None:
                message = "No administrator account was found with this email."

            elif not check_password_hash(admin[3], password):
                message = "Incorrect password. Please try again."

            elif admin[5] != "active":
                message = "This administrator account is inactive."

            else:
                session["user_id"] = admin[0]
                session["username"] = admin[1]
                session["role"] = admin[4]

                cursor.execute("""
                    INSERT INTO activity_logs (user_id, action)
                    VALUES (%s, %s)
                """, (admin[0], "Administrator logged in"))

                connection.commit()

                return redirect("/admin/dashboard")

        finally:
            cursor.close()
            connection.close()

    return render_template("admin_login.html", message=message)


# ------------------------------------------------------------
# ADMIN DASHBOARD
# ------------------------------------------------------------

@app.route("/admin/dashboard")
def admin_dashboard():
    if "user_id" not in session or session.get("role") != "admin":
        return redirect("/admin/login")

    initialize_database()

    connection = get_connection()
    cursor = connection.cursor()

    try:
        cursor.execute("SELECT COUNT(*) FROM web_users")
        total_users = cursor.fetchone()[0]

        cursor.execute("""
            SELECT COUNT(*) FROM web_users
            WHERE role = 'admin'
        """)
        total_admins = cursor.fetchone()[0]

        cursor.execute("""
            SELECT id, username, email, role, status, created_at
            FROM web_users
            ORDER BY id
        """)
        users = cursor.fetchall()

        cursor.execute("""
            SELECT web_users.username,
                   activity_logs.action,
                   activity_logs.created_at
            FROM activity_logs
            JOIN web_users
            ON activity_logs.user_id = web_users.id
            ORDER BY activity_logs.id DESC
            LIMIT 10
        """)
        activities = cursor.fetchall()

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "admin_dashboard.html",
        username=session["username"],
        total_users=total_users,
        total_admins=total_admins,
        users=users,
        activities=activities
    )


# ------------------------------------------------------------
# LOGOUT
# ------------------------------------------------------------

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")


# ------------------------------------------------------------
# RUN APPLICATION
# ------------------------------------------------------------

if __name__ == "__main__":
    app.run(debug=False)
                
