#!/usr/bin/env python3
"""
Script to clear old data from the database for a fresh start.
This will remove all portfolio snapshots and summaries but keep price alerts.
"""

import sqlite3
import os
from app.core.config import settings

def clear_database():
    # Extract the database path from the URL
    db_path = settings.database_url.replace("sqlite:///", "")

    if not os.path.exists(db_path):
        print(f"Database file not found: {db_path}")
        return

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    try:
        print("Clearing old portfolio data...")

        # Clear portfolio snapshots
        cursor.execute("DELETE FROM portfolio_snapshots")
        snapshots_deleted = cursor.rowcount

        # Clear portfolio summaries
        cursor.execute("DELETE FROM portfolio_summaries")
        summaries_deleted = cursor.rowcount

        # Keep price alerts - they are user-created and valuable
        # cursor.execute("DELETE FROM price_alerts")

        conn.commit()

        print(f"✅ Successfully cleared old data:")
        print(f"   - Portfolio snapshots deleted: {snapshots_deleted}")
        print(f"   - Portfolio summaries deleted: {summaries_deleted}")
        print(f"   - Price alerts kept intact")
        print("\nDatabase is now ready for fresh data!")

    except Exception as e:
        print(f"❌ Failed to clear database: {e}")
        conn.rollback()
    finally:
        conn.close()

if __name__ == "__main__":
    print("🧹 Clearing old portfolio data from database...")
    confirmation = input("Are you sure you want to delete all portfolio data? (y/N): ")

    if confirmation.lower() in ['y', 'yes']:
        clear_database()
    else:
        print("Operation cancelled.")