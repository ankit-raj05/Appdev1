import os
import sqlite3
from flask import Flask, render_template, request, redirect, session, flash
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = "trek123"

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "trekking.db")

TREKS_SQL = """
SELECT t.*, t.max_seats - COALESCE((SELECT SUM(seats) FROM bookings b
       WHERE b.trek_id = t.id AND b.status != 'Cancelled'), 0) AS seats_left
FROM treks t
"""

BOOKINGS_SQL = """
SELECT b.id, u.name AS user_name, t.title, b.seats, b.status, b.booked_on
FROM bookings b
JOIN users u ON b.user_id = u.id
JOIN treks t ON b.trek_id = t.id
ORDER BY b.id DESC
"""


def get_db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT NOT NULL UNIQUE,
        password TEXT NOT NULL,
        role TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS treks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        location TEXT NOT NULL,
        difficulty TEXT NOT NULL,
        duration_days INTEGER NOT NULL,
        price REAL NOT NULL,
        max_seats INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS bookings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        trek_id INTEGER NOT NULL,
        seats INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'Pending',
        booked_on TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    """)
    admin = conn.execute("SELECT id FROM users WHERE role = 'admin'").fetchone()
    if admin is None:
        conn.execute(
            "INSERT INTO users (name, email, password, role) VALUES (?, ?, ?, ?)",
            ("Admin", "admin@trek.com", generate_password_hash("admin123"), "admin"),
        )
    conn.commit()
    conn.close()


def check_role(role):
    return session.get("role") == role


@app.route("/")
def home():
    role = session.get("role")
    if role == "admin":
        return redirect("/admin")
    if role == "staff":
        return redirect("/staff")
    if role == "user":
        return redirect("/user")
    return redirect("/login")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"]
        password = request.form["password"]
        conn = get_db()
        user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        conn.close()
        if user and check_password_hash(user["password"], password):
            session["user_id"] = user["id"]
            session["name"] = user["name"]
            session["role"] = user["role"]
            return redirect("/")
        flash("Wrong email or password")
    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form["name"]
        email = request.form["email"]
        password = request.form["password"]
        role = request.form["role"]
        if role not in ("user", "staff"):
            role = "user"
        conn = get_db()
        try:
            conn.execute(
                "INSERT INTO users (name, email, password, role) VALUES (?, ?, ?, ?)",
                (name, email, generate_password_hash(password), role),
            )
            conn.commit()
            conn.close()
            flash("Registered. Please login.")
            return redirect("/login")
        except sqlite3.IntegrityError:
            conn.close()
            flash("This email is already registered")
    return render_template("register.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")


@app.route("/admin")
def admin_dashboard():
    if not check_role("admin"):
        return redirect("/login")
    conn = get_db()
    total_treks = conn.execute("SELECT COUNT(*) FROM treks").fetchone()[0]
    total_users = conn.execute("SELECT COUNT(*) FROM users WHERE role = 'user'").fetchone()[0]
    total_staff = conn.execute("SELECT COUNT(*) FROM users WHERE role = 'staff'").fetchone()[0]
    total_bookings = conn.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]
    conn.close()
    return render_template(
        "admin_dashboard.html",
        total_treks=total_treks,
        total_users=total_users,
        total_staff=total_staff,
        total_bookings=total_bookings,
    )


@app.route("/admin/treks", methods=["GET", "POST"])
def admin_treks():
    if not check_role("admin"):
        return redirect("/login")
    conn = get_db()
    if request.method == "POST":
        conn.execute(
            "INSERT INTO treks (title, location, difficulty, duration_days, price, max_seats) VALUES (?, ?, ?, ?, ?, ?)",
            (
                request.form["title"],
                request.form["location"],
                request.form["difficulty"],
                int(request.form["duration_days"]),
                float(request.form["price"]),
                int(request.form["max_seats"]),
            ),
        )
        conn.commit()
        flash("Trek added")
    treks = conn.execute("SELECT * FROM treks ORDER BY id DESC").fetchall()
    conn.close()
    return render_template("admin_treks.html", treks=treks)


@app.route("/admin/treks/delete/<int:trek_id>", methods=["POST"])
def delete_trek(trek_id):
    if not check_role("admin"):
        return redirect("/login")
    conn = get_db()
    conn.execute("DELETE FROM bookings WHERE trek_id = ?", (trek_id,))
    conn.execute("DELETE FROM treks WHERE id = ?", (trek_id,))
    conn.commit()
    conn.close()
    flash("Trek deleted")
    return redirect("/admin/treks")


@app.route("/admin/users")
def admin_users():
    if not check_role("admin"):
        return redirect("/login")
    conn = get_db()
    users = conn.execute("SELECT * FROM users WHERE role = 'user' ORDER BY id DESC").fetchall()
    conn.close()
    return render_template("admin_users.html", users=users)


@app.route("/admin/users/delete/<int:user_id>", methods=["POST"])
def delete_user(user_id):
    if not check_role("admin"):
        return redirect("/login")
    conn = get_db()
    conn.execute("DELETE FROM bookings WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM users WHERE id = ? AND role = 'user'", (user_id,))
    conn.commit()
    conn.close()
    flash("User deleted")
    return redirect("/admin/users")


@app.route("/admin/staff", methods=["GET", "POST"])
def admin_staff():
    if not check_role("admin"):
        return redirect("/login")
    conn = get_db()
    if request.method == "POST":
        try:
            conn.execute(
                "INSERT INTO users (name, email, password, role) VALUES (?, ?, ?, 'staff')",
                (
                    request.form["name"],
                    request.form["email"],
                    generate_password_hash(request.form["password"]),
                ),
            )
            conn.commit()
            flash("Staff added")
        except sqlite3.IntegrityError:
            flash("This email is already registered")
    staff = conn.execute("SELECT * FROM users WHERE role = 'staff' ORDER BY id DESC").fetchall()
    conn.close()
    return render_template("admin_staff.html", staff=staff)


@app.route("/admin/staff/delete/<int:staff_id>", methods=["POST"])
def delete_staff(staff_id):
    if not check_role("admin"):
        return redirect("/login")
    conn = get_db()
    conn.execute("DELETE FROM users WHERE id = ? AND role = 'staff'", (staff_id,))
    conn.commit()
    conn.close()
    flash("Staff deleted")
    return redirect("/admin/staff")


@app.route("/admin/bookings")
def admin_bookings():
    if not check_role("admin"):
        return redirect("/login")
    conn = get_db()
    bookings = conn.execute(BOOKINGS_SQL).fetchall()
    conn.close()
    return render_template("admin_bookings.html", bookings=bookings)


@app.route("/staff")
def staff_home():
    if not check_role("staff"):
        return redirect("/login")
    conn = get_db()
    treks = conn.execute(TREKS_SQL).fetchall()
    bookings = conn.execute(BOOKINGS_SQL).fetchall()
    conn.close()
    return render_template("staff_home.html", treks=treks, bookings=bookings)


@app.route("/staff/confirm/<int:booking_id>", methods=["POST"])
def confirm_booking(booking_id):
    if not check_role("staff"):
        return redirect("/login")
    conn = get_db()
    conn.execute("UPDATE bookings SET status = 'Confirmed' WHERE id = ? AND status = 'Pending'", (booking_id,))
    conn.commit()
    conn.close()
    flash("Booking confirmed")
    return redirect("/staff")


@app.route("/user")
def user_home():
    if not check_role("user"):
        return redirect("/login")
    conn = get_db()
    treks = conn.execute(TREKS_SQL).fetchall()
    conn.close()
    return render_template("user_home.html", treks=treks)


@app.route("/user/book/<int:trek_id>", methods=["POST"])
def book_trek(trek_id):
    if not check_role("user"):
        return redirect("/login")
    seats = int(request.form["seats"])
    conn = get_db()
    trek = conn.execute(TREKS_SQL + " WHERE t.id = ?", (trek_id,)).fetchone()
    if trek is None:
        flash("Trek not found")
    elif seats < 1 or seats > trek["seats_left"]:
        flash("Not enough seats left")
    else:
        conn.execute(
            "INSERT INTO bookings (user_id, trek_id, seats) VALUES (?, ?, ?)",
            (session["user_id"], trek_id, seats),
        )
        conn.commit()
        flash("Booking done")
    conn.close()
    return redirect("/user")


@app.route("/user/bookings")
def user_bookings():
    if not check_role("user"):
        return redirect("/login")
    conn = get_db()
    bookings = conn.execute(
        "SELECT b.id, t.title, b.seats, b.status, b.booked_on FROM bookings b "
        "JOIN treks t ON b.trek_id = t.id WHERE b.user_id = ? ORDER BY b.id DESC",
        (session["user_id"],),
    ).fetchall()
    conn.close()
    return render_template("user_bookings.html", bookings=bookings)


@app.route("/user/cancel/<int:booking_id>", methods=["POST"])
def cancel_booking(booking_id):
    if not check_role("user"):
        return redirect("/login")
    conn = get_db()
    conn.execute(
        "UPDATE bookings SET status = 'Cancelled' WHERE id = ? AND user_id = ?",
        (booking_id, session["user_id"]),
    )
    conn.commit()
    conn.close()
    flash("Booking cancelled")
    return redirect("/user/bookings")


init_db()

if __name__ == "__main__":
    app.run(debug=True)