import os
import logging
from flask import Flask, render_template, request, jsonify, redirect, url_for, send_file, flash, session
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, date, timedelta
import sqlite3
import pandas as pd
import io
import threading
import time
from pathlib import Path
import pytz

# Configure logging
logging.basicConfig(level=logging.DEBUG)

# Initialize Flask app
app = Flask(__name__)
app.secret_key = os.environ.get("SESSION_SECRET", "dev-secret-key-for-attendance")

# Initialize Flask-Login
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'  # type: ignore
login_manager.login_message = 'Please log in to access this page.'

# Database configuration
DATABASE = 'attendance.db'

# User class for Flask-Login
class User(UserMixin):
    def __init__(self, id, email, course_title, password_hash):
        self.id = id
        self.email = email
        self.course_title = course_title
        self.password_hash = password_hash

@login_manager.user_loader
def load_user(user_id):
    """Load user by ID for Flask-Login"""
    conn = get_db_connection()
    user_data = conn.execute('SELECT * FROM lecturers WHERE id = ?', (user_id,)).fetchone()
    conn.close()
    
    if user_data:
        return User(user_data['id'], user_data['email'], user_data['course_title'], user_data['password_hash'])
    return None

def get_current_date():
    """Get current date in UTC"""
    return datetime.now(pytz.UTC).date().isoformat()

def get_current_time():
    """Get current time in UTC"""
    return datetime.now(pytz.UTC).strftime('%H:%M:%S')

def get_local_date():
    """Get current date in Nigeria timezone for display purposes"""
    try:
        nigeria_tz = pytz.timezone('Africa/Lagos')
        return datetime.now(nigeria_tz).date().isoformat()
    except Exception as e:
        logging.error(f"Error getting local date: {e}")
        # Fallback to UTC date
        return get_current_date()

def get_local_time():
    """Get current time in Nigeria timezone"""
    try:
        nigeria_tz = pytz.timezone('Africa/Lagos')
        return datetime.now(nigeria_tz).strftime('%H:%M:%S')
    except Exception as e:
        logging.error(f"Error getting local time: {e}")
        # Fallback to UTC time
        return get_current_time()

def get_db_connection():
    """Get database connection with row factory for easier access"""
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn

def cleanup_old_attendance():
    """Clean up attendance records older than 6 months"""
    try:
        conn = get_db_connection()
        
        # Calculate the cutoff date (6 months ago) using local timezone
        try:
            nigeria_tz = pytz.timezone('Africa/Lagos')
            cutoff_date = (datetime.now(nigeria_tz).date() - timedelta(days=180)).isoformat()
        except Exception as e:
            logging.error(f"Error getting local date for cleanup: {e}")
            # Fallback to UTC
            cutoff_date = (datetime.now(pytz.UTC).date() - timedelta(days=180)).isoformat()
        
        # Delete attendance records older than 6 months
        cursor = conn.execute('DELETE FROM attendance WHERE date < ?', (cutoff_date,))
        deleted_count = cursor.rowcount
        
        conn.commit()
        conn.close()
        
        if deleted_count > 0:
            logging.info(f"Cleaned up {deleted_count} attendance records older than 6 months (before {cutoff_date})")
        else:
            logging.info("No attendance records older than 6 months to clean up")
            
    except Exception as e:
        logging.error(f"Error cleaning up old attendance records: {e}")

def schedule_monthly_cleanup():
    """Run monthly cleanup in a background thread"""
    def cleanup_worker():
        while True:
            try:
                # Run cleanup every 24 hours to check for records older than 6 months
                cleanup_old_attendance()
                # Sleep for 24 hours (86400 seconds)
                time.sleep(86400)
            except Exception as e:
                logging.error(f"Error in cleanup worker: {e}")
                # Sleep for 1 hour before retrying
                time.sleep(3600)
    
    # Start the cleanup worker in a daemon thread
    cleanup_thread = threading.Thread(target=cleanup_worker, daemon=True)
    cleanup_thread.start()
    logging.info("Monthly cleanup scheduler started (6-month retention policy)")

def init_database():
    """Initialize database with required tables and sample data"""
    conn = get_db_connection()
    
    # Create lecturers table
    conn.execute('''
        CREATE TABLE IF NOT EXISTS lecturers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            course_title TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Create students table (now associated with lecturers)
    conn.execute('''
        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            reg_number TEXT NOT NULL,
            name TEXT NOT NULL,
            lecturer_id INTEGER NOT NULL,
            FOREIGN KEY (lecturer_id) REFERENCES lecturers (id),
            UNIQUE(reg_number, lecturer_id)
        )
    ''')
    
    # Create attendance table (now associated with lecturers)
    conn.execute('''
        CREATE TABLE IF NOT EXISTS attendance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            reg_number TEXT NOT NULL,
            date TEXT NOT NULL,
            time TEXT NOT NULL,
            lecturer_id INTEGER NOT NULL,
            FOREIGN KEY (reg_number, lecturer_id) REFERENCES students (reg_number, lecturer_id),
            FOREIGN KEY (lecturer_id) REFERENCES lecturers (id),
            UNIQUE(reg_number, date, lecturer_id)
        )
    ''')
    
    conn.commit()
    conn.close()
    logging.info("Database initialized successfully")
    
    # Run initial cleanup (only removes records older than 6 months)
    cleanup_old_attendance()

# Authentication routes
@app.route('/')
def index():
    """Main page - redirect to dashboard or login"""
    if current_user.is_authenticated:
        return redirect(url_for('scanner'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    """Login page"""
    if current_user.is_authenticated:
        return redirect(url_for('scanner'))
    
    if request.method == 'POST':
        data = request.get_json() if request.is_json else request.form
        email = data.get('email', '').strip().lower()
        password = data.get('password', '')
        
        if not email or not password:
            if request.is_json:
                return jsonify({'success': False, 'message': 'Email and password are required'}), 400
            flash('Email and password are required', 'danger')
            return render_template('login.html')
        
        conn = get_db_connection()
        user_data = conn.execute('SELECT * FROM lecturers WHERE email = ?', (email,)).fetchone()
        conn.close()
        
        if user_data and check_password_hash(user_data['password_hash'], password):
            user = User(user_data['id'], user_data['email'], user_data['course_title'], user_data['password_hash'])
            login_user(user, remember=True)
            
            if request.is_json:
                return jsonify({'success': True, 'message': 'Login successful', 'redirect': url_for('scanner')})
            
            # Don't flash welcome message on login page, it will redirect to scanner
            return redirect(url_for('scanner'))
        else:
            if request.is_json:
                return jsonify({'success': False, 'message': 'Invalid email or password'}), 401
            flash('Invalid email or password', 'danger')
    
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    """Registration page"""
    if current_user.is_authenticated:
        return redirect(url_for('scanner'))
    
    if request.method == 'POST':
        data = request.get_json() if request.is_json else request.form
        email = data.get('email', '').strip().lower()
        course_title = data.get('course_title', '').strip()
        password = data.get('password', '')
        confirm_password = data.get('confirm_password', '')
        
        # Validation
        if not email or not course_title or not password:
            message = 'All fields are required'
            if request.is_json:
                return jsonify({'success': False, 'message': message}), 400
            flash(message, 'danger')
            return render_template('register.html')
        
        if len(password) < 6:
            message = 'Password must be at least 6 characters long'
            if request.is_json:
                return jsonify({'success': False, 'message': message}), 400
            flash(message, 'danger')
            return render_template('register.html')
        
        if password != confirm_password:
            message = 'Passwords do not match'
            if request.is_json:
                return jsonify({'success': False, 'message': message}), 400
            flash(message, 'danger')
            return render_template('register.html')
        
        # Check if email already exists
        conn = get_db_connection()
        existing_user = conn.execute('SELECT * FROM lecturers WHERE email = ?', (email,)).fetchone()
        
        if existing_user:
            conn.close()
            message = 'Email address already registered'
            if request.is_json:
                return jsonify({'success': False, 'message': message}), 409
            flash(message, 'danger')
            return render_template('register.html')
        
        # Create new user
        password_hash = generate_password_hash(password)
        cursor = conn.execute(
            'INSERT INTO lecturers (email, course_title, password_hash) VALUES (?, ?, ?)',
            (email, course_title, password_hash)
        )
        user_id = cursor.lastrowid
        conn.commit()
        conn.close()
        
        # Log in the new user
        user = User(user_id, email, course_title, password_hash)
        login_user(user, remember=True)
        
        if request.is_json:
            return jsonify({'success': True, 'message': 'Registration successful', 'redirect': url_for('scanner')})
        
        flash(f'Registration successful! Welcome, {course_title} lecturer!', 'success')
        return redirect(url_for('scanner'))
    
    return render_template('register.html')

@app.route('/logout')
@login_required
def logout():
    """Logout user"""
    logout_user()
    # Clear any existing flash messages before adding logout message
    session.pop('_flashes', None)
    flash('You have been logged out successfully', 'info')
    return redirect(url_for('login'))

@app.route('/scanner')
@login_required
def scanner():
    """QR code scanner page (protected)"""
    return render_template('scanner.html', lecturer=current_user)

@app.route('/mark_attendance', methods=['POST'])
@login_required
def mark_attendance():
    """Mark attendance for a student (lecturer-specific)"""
    try:
        data = request.get_json()
        reg_number = data.get('reg_number', '').strip().upper()
        
        if not reg_number:
            return jsonify({'success': False, 'message': 'Registration number is required'}), 400
        
        # Check if student exists for this lecturer
        conn = get_db_connection()
        student = conn.execute(
            'SELECT * FROM students WHERE reg_number = ? AND lecturer_id = ?', 
            (reg_number, current_user.id)
        ).fetchone()
        
        if not student:
            conn.close()
            return jsonify({'success': False, 'message': f'Student with registration number {reg_number} not found in your course ({current_user.course_title})'}), 404
        
        # Check if attendance already marked today for this lecturer (use local date)
        today = get_local_date()  # Use local date instead of UTC
        existing_attendance = conn.execute(
            'SELECT * FROM attendance WHERE reg_number = ? AND date = ? AND lecturer_id = ?', 
            (reg_number, today, current_user.id)
        ).fetchone()
        
        if existing_attendance:
            conn.close()
            return jsonify({'success': False, 'message': f'Attendance already marked for {student["name"]} today in {current_user.course_title}'}), 409
        
        # Mark attendance with local time
        current_time = get_local_time()
            
        conn.execute(
            'INSERT INTO attendance (reg_number, date, time, lecturer_id) VALUES (?, ?, ?, ?)',
            (reg_number, today, current_time, current_user.id)
        )
        conn.commit()
        conn.close()
        
        return jsonify({
            'success': True, 
            'message': f'Attendance marked successfully for {student["name"]} in {current_user.course_title}',
            'student_name': student['name'],
            'course_title': current_user.course_title,
            'date': today,
            'time': current_time
        })
        
    except Exception as e:
        logging.error(f"Error marking attendance: {e}")
        return jsonify({'success': False, 'message': 'Internal server error'}), 500

@app.route('/admin')
@login_required
def admin():
    """Admin dashboard to view attendance records (lecturer-specific)"""
    try:
        # Get selected date from query parameter, default to local date (Nigeria time)
        selected_date = request.args.get('date')
        local_today = get_local_date()  # Nigeria date for display and queries
        
        if selected_date:
            # Validate date format
            try:
                datetime.strptime(selected_date, '%Y-%m-%d')
            except ValueError:
                selected_date = local_today
        else:
            selected_date = local_today
        
        # Run periodic cleanup check (will only delete records older than 6 months)
        cleanup_old_attendance()
        
        conn = get_db_connection()
        
        # Get attendance records with student names for this lecturer and selected date
        attendance_records = conn.execute('''
            SELECT a.id, s.name, a.reg_number, a.date, a.time 
            FROM attendance a 
            JOIN students s ON a.reg_number = s.reg_number AND a.lecturer_id = s.lecturer_id
            WHERE a.date = ? AND a.lecturer_id = ?
            ORDER BY a.time DESC
        ''', (selected_date, current_user.id)).fetchall()
        
        # Get total counts for this lecturer only
        total_students = conn.execute(
            'SELECT COUNT(*) as count FROM students WHERE lecturer_id = ?', 
            (current_user.id,)
        ).fetchone()['count']
        
        # Get attendance count for selected date
        selected_date_attendance = conn.execute(
            'SELECT COUNT(*) as count FROM attendance WHERE date = ? AND lecturer_id = ?', 
            (selected_date, current_user.id)
        ).fetchone()['count']
        
        # Get today's attendance count for the statistics card (use local date)
        today_attendance = conn.execute(
            'SELECT COUNT(*) as count FROM attendance WHERE date = ? AND lecturer_id = ?', 
            (local_today, current_user.id)
        ).fetchone()['count']
        
        # Calculate attendance rate for selected date
        selected_date_rate = (selected_date_attendance / total_students * 100) if total_students > 0 else 0
        
        conn.close()
        
        return render_template('admin.html', 
                             attendance_records=attendance_records,
                             total_students=total_students,
                             today_attendance=today_attendance,
                             selected_date_attendance=selected_date_attendance,
                             selected_date_rate=selected_date_rate,
                             today_date=local_today,
                             local_today=local_today,
                             selected_date=selected_date,
                             lecturer=current_user)
        
    except Exception as e:
        logging.error(f"Error loading admin dashboard: {e}")
        return render_template('admin.html', 
                             attendance_records=[],
                             total_students=0,
                             today_attendance=0,
                             selected_date_attendance=0,
                             selected_date_rate=0,
                             today_date=get_local_date(),
                             local_today=get_local_date(),
                             selected_date=get_local_date(),
                             lecturer=current_user,
                             error="Error loading attendance records")

@app.route('/export_csv')
@login_required
def export_csv():
    """Export attendance records as CSV (lecturer-specific)"""
    try:
        conn = get_db_connection()
        
        # Get attendance records with student names for this lecturer only
        query = '''
            SELECT s.name as "Student Name", a.reg_number as "Registration Number", 
                   a.date as "Date", a.time as "Time", ? as "Course Title"
            FROM attendance a 
            JOIN students s ON a.reg_number = s.reg_number AND a.lecturer_id = s.lecturer_id
            WHERE a.lecturer_id = ?
            ORDER BY a.date DESC, a.time DESC
        '''
        
        df = pd.read_sql_query(query, conn, params=[current_user.course_title, current_user.id])
        conn.close()
        
        # Create CSV in memory
        output = io.StringIO()
        df.to_csv(output, index=False)
        output.seek(0)
        
        # Convert to bytes for sending
        csv_output = io.BytesIO()
        csv_output.write(output.getvalue().encode('utf-8'))
        csv_output.seek(0)
        
        filename = f"attendance_{current_user.course_title.replace(' ', '_')}_{get_local_date()}.csv"
        
        return send_file(
            csv_output,
            mimetype='text/csv',
            as_attachment=True,
            download_name=filename
        )
        
    except Exception as e:
        logging.error(f"Error exporting CSV: {e}")
        return redirect(url_for('admin'))

@app.route('/export_excel')
@login_required
def export_excel():
    """Export attendance records as Excel (lecturer-specific)"""
    try:
        conn = get_db_connection()
        
        # Get attendance records with student names for this lecturer only
        query = '''
            SELECT s.name as "Student Name", a.reg_number as "Registration Number", 
                   a.date as "Date", a.time as "Time", ? as "Course Title"
            FROM attendance a 
            JOIN students s ON a.reg_number = s.reg_number AND a.lecturer_id = s.lecturer_id
            WHERE a.lecturer_id = ?
            ORDER BY a.date DESC, a.time DESC
        '''
        
        df = pd.read_sql_query(query, conn, params=[current_user.course_title, current_user.id])
        conn.close()
        
        # Create Excel in memory
        excel_output = io.BytesIO()
        with pd.ExcelWriter(excel_output, engine='openpyxl') as writer:
            df.to_excel(writer, sheet_name='Attendance Records', index=False)
            
            # Auto-fit column widths
            worksheet = writer.sheets['Attendance Records']
            for column in worksheet.columns:
                max_length = 0
                column_letter = column[0].column_letter
                for cell in column:
                    try:
                        if len(str(cell.value)) > max_length:
                            max_length = len(str(cell.value))
                    except:
                        pass
                adjusted_width = min(max_length + 2, 50)  # Add padding and cap at 50
                worksheet.column_dimensions[column_letter].width = adjusted_width
        
        excel_output.seek(0)
        filename = f"attendance_{current_user.course_title.replace(' ', '_')}_{get_local_date()}.xlsx"
        
        return send_file(
            excel_output,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            as_attachment=True,
            download_name=filename
        )
        
    except Exception as e:
        logging.error(f"Error exporting Excel: {e}")
        return redirect(url_for('admin'))

@app.route('/admin/add_student', methods=['POST'])
@login_required
def add_student():
    """Add a new student to the lecturer's course"""
    try:
        data = request.get_json()
        reg_number = data.get('reg_number', '').strip().upper()
        name = data.get('name', '').strip()
        
        if not reg_number or not name:
            return jsonify({'success': False, 'message': 'Registration number and name are required'}), 400
        
        # Check if student already exists for this lecturer
        conn = get_db_connection()
        existing_student = conn.execute(
            'SELECT * FROM students WHERE reg_number = ? AND lecturer_id = ?', 
            (reg_number, current_user.id)
        ).fetchone()
        
        if existing_student:
            conn.close()
            return jsonify({'success': False, 'message': f'Student with registration number {reg_number} already exists in your course'}), 409
        
        # Add the new student to this lecturer's course
        conn.execute(
            'INSERT INTO students (reg_number, name, lecturer_id) VALUES (?, ?, ?)', 
            (reg_number, name, current_user.id)
        )
        conn.commit()
        conn.close()
        
        logging.info(f"New student added by {current_user.email}: {reg_number} - {name}")
        
        return jsonify({
            'success': True, 
            'message': f'Student {name} ({reg_number}) added successfully to {current_user.course_title}!',
            'student': {'reg_number': reg_number, 'name': name, 'course_title': current_user.course_title}
        })
        
    except Exception as e:
        logging.error(f"Error adding student: {e}")
        return jsonify({'success': False, 'message': 'Internal server error'}), 500

@app.route('/admin/delete_attendance/<int:attendance_id>', methods=['DELETE'])
@login_required
def delete_attendance(attendance_id):
    """Delete an attendance record (lecturer-specific)"""
    try:
        conn = get_db_connection()
        
        # Check if attendance record exists and belongs to current lecturer
        attendance_record = conn.execute(
            'SELECT * FROM attendance WHERE id = ? AND lecturer_id = ?', 
            (attendance_id, current_user.id)
        ).fetchone()
        
        if not attendance_record:
            conn.close()
            return jsonify({'success': False, 'message': 'Attendance record not found or unauthorized'}), 404
        
        # Get student name for the response
        student = conn.execute(
            'SELECT name FROM students WHERE reg_number = ? AND lecturer_id = ?', 
            (attendance_record['reg_number'], current_user.id)
        ).fetchone()
        student_name = student['name'] if student else attendance_record['reg_number']
        
        # Delete the attendance record
        conn.execute('DELETE FROM attendance WHERE id = ?', (attendance_id,))
        conn.commit()
        conn.close()
        
        logging.info(f"Attendance record deleted by {current_user.email}: ID {attendance_id} for {student_name} on {attendance_record['date']}")
        
        return jsonify({
            'success': True, 
            'message': f'Attendance record for {student_name} on {attendance_record["date"]} deleted successfully!'
        })
        
    except Exception as e:
        logging.error(f"Error deleting attendance: {e}")
        return jsonify({'success': False, 'message': 'Internal server error'}), 500

@app.route('/admin/download_template')
@login_required
def download_student_template():
    """Download Excel template for bulk student upload"""
    try:
        # Create a sample DataFrame with headers and one example row
        template_data = {
            'Registration Number': ['ST001'],
            'Student Name': ['John Doe']
        }
        
        df = pd.DataFrame(template_data)
        
        # Create Excel in memory
        excel_output = io.BytesIO()
        with pd.ExcelWriter(excel_output, engine='openpyxl') as writer:
            df.to_excel(writer, sheet_name='Students', index=False)
            
            # Auto-fit column widths and format
            worksheet = writer.sheets['Students']
            for column in worksheet.columns:
                max_length = 0
                column_letter = column[0].column_letter
                for cell in column:
                    try:
                        if len(str(cell.value)) > max_length:
                            max_length = len(str(cell.value))
                    except:
                        pass
                adjusted_width = max(max_length + 2, 20)  # Minimum width of 20
                worksheet.column_dimensions[column_letter].width = adjusted_width
        
        excel_output.seek(0)
        filename = f"student_upload_template_{get_local_date()}.xlsx"
        
        return send_file(
            excel_output,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            as_attachment=True,
            download_name=filename
        )
        
    except Exception as e:
        logging.error(f"Error creating template: {e}")
        return redirect(url_for('admin'))

@app.route('/admin/upload_students', methods=['POST'])
@login_required
def upload_students():
    """Upload bulk students from Excel file"""
    try:
        if 'file' not in request.files:
            return jsonify({'success': False, 'message': 'No file uploaded'}), 400
        
        file = request.files['file']
        if file.filename == '':
            return jsonify({'success': False, 'message': 'No file selected'}), 400
        
        if not (file.filename and file.filename.lower().endswith(('.xlsx', '.xls'))):
            return jsonify({'success': False, 'message': 'Please upload an Excel file (.xlsx or .xls)'}), 400
        
        # Read the Excel file
        try:
            df = pd.read_excel(file)
        except Exception as e:
            return jsonify({'success': False, 'message': f'Error reading Excel file: {str(e)}'}), 400
        
        # Validate required columns
        required_columns = ['Registration Number', 'Student Name']
        missing_columns = [col for col in required_columns if col not in df.columns]
        
        if missing_columns:
            return jsonify({
                'success': False, 
                'message': f'Missing required columns: {", ".join(missing_columns)}'
            }), 400
        
        # Process the data
        conn = get_db_connection()
        added_count = 0
        skipped_count = 0
        errors = []
        
        for index, row in df.iterrows():
            try:
                reg_number = str(row['Registration Number']).strip().upper()
                name = str(row['Student Name']).strip()
                
                # Skip empty rows
                reg_num_val = row.get('Registration Number')
                student_name_val = row.get('Student Name')
                if (reg_num_val is None or pd.isna(reg_num_val)) or (student_name_val is None or pd.isna(student_name_val)) or not reg_number or not name:
                    continue
                
                # Check if student already exists for this lecturer
                existing_student = conn.execute('SELECT * FROM students WHERE reg_number = ? AND lecturer_id = ?', (reg_number, current_user.id)).fetchone()
                
                if existing_student:
                    skipped_count += 1
                    continue
                
                # Add the new student to this lecturer's course
                conn.execute('INSERT INTO students (reg_number, name, lecturer_id) VALUES (?, ?, ?)', (reg_number, name, current_user.id))
                added_count += 1
                
            except Exception as e:
                errors.append(f"Row {index + 2}: {str(e)}")
        
        conn.commit()
        conn.close()
        
        # Prepare response message
        message_parts = []
        if added_count > 0:
            message_parts.append(f"{added_count} students added successfully")
        if skipped_count > 0:
            message_parts.append(f"{skipped_count} students skipped (already exist)")
        if errors:
            message_parts.append(f"{len(errors)} errors occurred")
        
        message = ". ".join(message_parts) + "."
        
        logging.info(f"Bulk student upload: {added_count} added, {skipped_count} skipped, {len(errors)} errors")
        
        return jsonify({
            'success': True,
            'message': message,
            'details': {
                'added': added_count,
                'skipped': skipped_count,
                'errors': errors
            }
        })
        
    except Exception as e:
        logging.error(f"Error uploading students: {e}")
        return jsonify({'success': False, 'message': 'Internal server error'}), 500

@app.route('/admin/students')
@login_required
def manage_students():
    """Student management page (lecturer-specific)"""
    try:
        conn = get_db_connection()
        
        # Get students for this lecturer only with their attendance count and last attendance date
        students = conn.execute('''
            SELECT s.id, s.reg_number, s.name,
                   COUNT(a.id) as total_attendance,
                   MAX(a.date) as last_attendance
            FROM students s
            LEFT JOIN attendance a ON s.reg_number = a.reg_number AND s.lecturer_id = a.lecturer_id
            WHERE s.lecturer_id = ?
            GROUP BY s.id, s.reg_number, s.name
            ORDER BY s.reg_number
        ''', (current_user.id,)).fetchall()
        
        conn.close()
        
        return render_template('manage_students.html',
                             students=students,
                             lecturer=current_user)
        
    except Exception as e:
        logging.error(f"Error loading student management page: {e}")
        return render_template('manage_students.html',
                             students=[],
                             lecturer=current_user,
                             error="Error loading student data")

@app.route('/admin/edit_student', methods=['POST'])
@login_required
def edit_student():
    """Edit an existing student"""
    try:
        data = request.get_json()
        original_reg_number = data.get('original_reg_number', '').strip().upper()
        new_reg_number = data.get('reg_number', '').strip().upper()
        new_name = data.get('name', '').strip()
        
        if not original_reg_number or not new_reg_number or not new_name:
            return jsonify({'success': False, 'message': 'All fields are required'}), 400
        
        conn = get_db_connection()
        
        # Check if original student exists for this lecturer
        original_student = conn.execute('SELECT * FROM students WHERE reg_number = ? AND lecturer_id = ?', (original_reg_number, current_user.id)).fetchone()
        if not original_student:
            conn.close()
            return jsonify({'success': False, 'message': 'Original student not found'}), 404
        
        # If registration number is changing, check if new one already exists for this lecturer
        if original_reg_number != new_reg_number:
            existing_student = conn.execute('SELECT * FROM students WHERE reg_number = ? AND lecturer_id = ?', (new_reg_number, current_user.id)).fetchone()
            if existing_student:
                conn.close()
                return jsonify({'success': False, 'message': f'Registration number {new_reg_number} already exists'}), 409
        
        # Update student
        conn.execute('UPDATE students SET reg_number = ?, name = ? WHERE reg_number = ? AND lecturer_id = ?', 
                    (new_reg_number, new_name, original_reg_number, current_user.id))
        
        # Update attendance records if registration number changed
        if original_reg_number != new_reg_number:
            conn.execute('UPDATE attendance SET reg_number = ? WHERE reg_number = ? AND lecturer_id = ?', 
                        (new_reg_number, original_reg_number, current_user.id))
        
        conn.commit()
        conn.close()
        
        logging.info(f"Student updated: {original_reg_number} -> {new_reg_number} - {new_name}")
        
        return jsonify({
            'success': True,
            'message': f'Student {new_name} updated successfully!'
        })
        
    except Exception as e:
        logging.error(f"Error editing student: {e}")
        return jsonify({'success': False, 'message': 'Internal server error'}), 500

@app.route('/admin/delete_student/<reg_number>', methods=['DELETE'])
@login_required
def delete_student(reg_number):
    """Delete a student and all their attendance records"""
    try:
        reg_number = reg_number.strip().upper()
        
        conn = get_db_connection()
        
        # Check if student exists for this lecturer
        student = conn.execute('SELECT * FROM students WHERE reg_number = ? AND lecturer_id = ?', (reg_number, current_user.id)).fetchone()
        if not student:
            conn.close()
            return jsonify({'success': False, 'message': 'Student not found'}), 404
        
        # Delete attendance records first (foreign key constraint)
        attendance_count = conn.execute('DELETE FROM attendance WHERE reg_number = ? AND lecturer_id = ?', (reg_number, current_user.id)).rowcount
        
        # Delete student
        conn.execute('DELETE FROM students WHERE reg_number = ? AND lecturer_id = ?', (reg_number, current_user.id))
        
        conn.commit()
        conn.close()
        
        logging.info(f"Student deleted: {reg_number} - {student['name']} (with {attendance_count} attendance records)")
        
        return jsonify({
            'success': True,
            'message': f'Student {student["name"]} and {attendance_count} attendance records deleted successfully!'
        })
        
    except Exception as e:
        logging.error(f"Error deleting student: {e}")
        return jsonify({'success': False, 'message': 'Internal server error'}), 500

@app.route('/admin/clear_all_students', methods=['DELETE'])
@login_required
def clear_all_students():
    """Clear all students and attendance records"""
    try:
        conn = get_db_connection()
        
        # Get counts before deletion for this lecturer
        student_count = conn.execute('SELECT COUNT(*) as count FROM students WHERE lecturer_id = ?', (current_user.id,)).fetchone()['count']
        attendance_count = conn.execute('SELECT COUNT(*) as count FROM attendance WHERE lecturer_id = ?', (current_user.id,)).fetchone()['count']
        
        # Delete all attendance records first (foreign key constraint) for this lecturer
        conn.execute('DELETE FROM attendance WHERE lecturer_id = ?', (current_user.id,))
        
        # Delete all students for this lecturer
        conn.execute('DELETE FROM students WHERE lecturer_id = ?', (current_user.id,))
        
        conn.commit()
        conn.close()
        
        logging.info(f"All data cleared: {student_count} students and {attendance_count} attendance records deleted")
        
        return jsonify({
            'success': True,
            'message': f'All data cleared successfully! Deleted {student_count} students and {attendance_count} attendance records.'
        })
        
    except Exception as e:
        logging.error(f"Error clearing all students: {e}")
        return jsonify({'success': False, 'message': 'Internal server error'}), 500

if __name__ == '__main__':
    # Initialize database on startup
    init_database()
    
    # Start the monthly cleanup scheduler (6-month retention)
    schedule_monthly_cleanup()
    
    # Run the app
    app.run(host='0.0.0.0', port=5000, debug=True)
