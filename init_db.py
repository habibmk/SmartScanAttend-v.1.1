"""
Database initialization script for Smart Attendance System
This script creates the SQLite database with required tables and sample data.
"""

import sqlite3
import os
from datetime import date

DATABASE = 'attendance.db'

def create_database():
    """Create database and tables if they don't exist"""
    
    # Remove existing database file if it exists
    if os.path.exists(DATABASE):
        os.remove(DATABASE)
        print(f"Removed existing database: {DATABASE}")
    
    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()
    
    # Create students table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            reg_number TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL
        )
    ''')
    
    # Create attendance table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS attendance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            reg_number TEXT NOT NULL,
            date TEXT NOT NULL,
            time TEXT NOT NULL,
            FOREIGN KEY (reg_number) REFERENCES students (reg_number),
            UNIQUE(reg_number, date)
        )
    ''')
    
    print("Database tables created successfully")
    
    # Commit changes and close connection
    conn.commit()
    conn.close()
    
    print(f"Empty database {DATABASE} initialized successfully!")
    print("\nTo use the system:")
    print("1. Add students through the admin dashboard")
    print("2. Create QR codes with the registration numbers")
    print("3. Run the Flask app: python main.py")
    print("4. Open the app in your browser and scan the QR codes")
    print("5. Check the admin dashboard to view attendance records")

if __name__ == '__main__':
    create_database()
