import json
import os
import sqlite3
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse

DB_FILE = "expenses.db"
HOST = "0.0.0.0"
PORT = int(os.environ.get("PORT", 8000))


def init_db():
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            budget REAL NOT NULL DEFAULT 0
        )
    """)
    cur.execute("INSERT OR IGNORE INTO settings (id, budget) VALUES (1, 0)")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            category TEXT NOT NULL,
            amount REAL NOT NULL
        )
    """)
    conn.commit()
    conn.close()


def get_state():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute("SELECT budget FROM settings WHERE id = 1")
    budget_row = cur.fetchone()
    budget = float(budget_row["budget"]) if budget_row else 0.0

    cur.execute("SELECT id, title, category, amount FROM expenses ORDER BY id DESC")
    rows = cur.fetchall()
    expenses = [
        {
            "id": r["id"],
            "title": r["title"],
            "category": r["category"],
            "amount": float(r["amount"]),
        }
        for r in rows
    ]

    total_spent = sum(e["amount"] for e in expenses)
    remaining = budget - total_spent
    used_percent = (total_spent / budget * 100) if budget > 0 else 0.0

    category_totals = {}
    for e in expenses:
        category_totals[e["category"]] = category_totals.get(e["category"], 0.0) + e["amount"]

    alert = None
    if budget > 0:
        if total_spent > budget:
            alert = f"Alert: Budget exceeded by ₹{total_spent - budget:.2f}!"
        elif used_percent >= 80:
            alert = f"Warning: You have used {used_percent:.1f}% of your monthly budget."

    conn.close()
    return {
        "budget": budget,
        "total_spent": total_spent,
        "remaining": remaining,
        "used_percent": round(used_percent, 1),
        "alert": alert,
        "category_totals": category_totals,
        "expenses": expenses,
    }


class TrackerHandler(BaseHTTPRequestHandler):
    def _send_json(self, payload, status=200):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
        return json.loads(raw)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            try:
                with open("index.html", "rb") as f:
                    content = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
            except FileNotFoundError:
                self._send_json({"error": "index.html not found"}, 404)
        elif parsed.path == "/api/state":
            self._send_json(get_state())
        else:
            self._send_json({"error": "Not found"}, 404)

    def do_POST(self):
        parsed = urlparse(self.path)
        data = self._read_json()

        if parsed.path == "/api/budget":
            budget = float(data.get("budget", 0))
            if budget <= 0:
                self._send_json({"error": "Budget must be greater than 0"}, 400)
                return
            conn = sqlite3.connect(DB_FILE)
            conn.execute("UPDATE settings SET budget = ? WHERE id = 1", (budget,))
            conn.commit()
            conn.close()
            self._send_json(get_state())

        elif parsed.path == "/api/expenses":
            title = str(data.get("title", "")).strip()
            category = str(data.get("category", "Other")).strip().title() or "Other"
            amount = float(data.get("amount", 0))
            if not title or amount <= 0:
                self._send_json({"error": "Valid description and amount required"}, 400)
                return
            conn = sqlite3.connect(DB_FILE)
            conn.execute(
                "INSERT INTO expenses (title, category, amount) VALUES (?, ?, ?)",
                (title, category, amount),
            )
            conn.commit()
            conn.close()
            self._send_json(get_state(), 201)

        elif parsed.path == "/api/reset":
            conn = sqlite3.connect(DB_FILE)
            conn.execute("DELETE FROM expenses")
            conn.execute("UPDATE settings SET budget = 0 WHERE id = 1")
            conn.commit()
            conn.close()
            self._send_json(get_state())

        else:
            self._send_json({"error": "Not found"}, 404)

    def do_DELETE(self):
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/expenses/"):
            try:
                exp_id = int(parsed.path.split("/")[-1])
            except ValueError:
                self._send_json({"error": "Invalid ID"}, 400)
                return
            conn = sqlite3.connect(DB_FILE)
            conn.execute("DELETE FROM expenses WHERE id = ?", (exp_id,))
            conn.commit()
            conn.close()
            self._send_json(get_state())
        else:
            self._send_json({"error": "Not found"}, 404)

    def log_message(self, format, *args):
        return


if __name__ == "__main__":
    init_db()
    server = HTTPServer((HOST, PORT), TrackerHandler)
    print(f"Backend running at http://{HOST}:{PORT}")
    print("Keep this window open while using the app. Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")
