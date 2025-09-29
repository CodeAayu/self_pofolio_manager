#!/usr/bin/env python3
"""
Database migration script to add total_gains and total_losses columns
to the portfolio_summaries table.
"""

import sqlite3
import os
from app.core.config import settings

def migrate_database():
    # Extract the database path from the URL
    db_path = settings.database_url.replace("sqlite:///", "")

    if not os.path.exists(db_path):
        print(f"Database file not found: {db_path}")
        return

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    try:
        # Check if columns already exist
        cursor.execute("PRAGMA table_info(portfolio_summaries)")
        columns = [row[1] for row in cursor.fetchall()]

        if 'total_gains' not in columns:
            print("Adding total_gains column...")
            cursor.execute("ALTER TABLE portfolio_summaries ADD COLUMN total_gains REAL DEFAULT 0.0")

        if 'total_losses' not in columns:
            print("Adding total_losses column...")
            cursor.execute("ALTER TABLE portfolio_summaries ADD COLUMN total_losses REAL DEFAULT 0.0")

        conn.commit()
        print("Database migration completed successfully!")

    except Exception as e:
        print(f"Migration failed: {e}")
        conn.rollback()
    finally:
        conn.close()

if __name__ == "__main__":
    migrate_database()