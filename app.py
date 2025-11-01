import os
import bcrypt
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, session
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from flask_socketio import SocketIO, emit, join_room
from datetime import datetime
import sqlite3
from typing import Any  # Add this import

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'ramanujan_public_school_secret_key_2025')
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'sqlite:///database.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# Configure for production deployment
app.config['SERVER_NAME'] = os.environ.get('SERVER_NAME')  # Will be set by environment
app.config['PREFERRED_URL_SCHEME'] = os.environ.get('PREFERRED_URL_SCHEME', 'http')

db = SQLAlchemy(app)
login_manager = LoginManager()
login_manager.init_app(app)
# Use setattr to avoid type checker issues
setattr(login_manager, 'login_view', 'login')

socketio = SocketIO(app, cors_allowed_origins="*")

# Database Models
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    social_id = db.Column(db.String(10), unique=True, nullable=False)  # 5-digit ID like #00001
    username = db.Column(db.String(150), unique=True, nullable=False)
    password = db.Column(db.String(150), nullable=False)
    role = db.Column(db.String(50), nullable=False)  # owner, principal, teacher, student, staff
    name = db.Column(db.String(150), nullable=False)
    class_name = db.Column(db.String(50), nullable=True)  # For students and teachers
    class_grade = db.Column(db.String(10), nullable=True)  # For students and teachers (e.g., "8", "9", "10")
    class_section = db.Column(db.String(10), nullable=True)  # For students and teachers (e.g., "A", "B")
    photo = db.Column(db.String(200), nullable=True, default='default.jpg')
    roll_no = db.Column(db.Integer, nullable=True)  # For students
    date_created = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relationship with logs
    logs = db.relationship('ActivityLog', backref='user', lazy=True)
    
    def get_id(self):
        return str(self.id)

class ActivityLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    action = db.Column(db.String(200), nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)

class Subject(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    class_name = db.Column(db.String(50), nullable=False)
    class_grade = db.Column(db.String(10), nullable=True)  # e.g., "8", "9", "10"
    class_section = db.Column(db.String(10), nullable=True)  # e.g., "A", "B"
    teacher_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)

class Mark(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey('subject.id'), nullable=False)
    chapter = db.Column(db.String(100), nullable=False)
    test_name = db.Column(db.String(100), nullable=False)
    marks_obtained = db.Column(db.Float, nullable=False)
    total_marks = db.Column(db.Float, nullable=False)
    date_recorded = db.Column(db.DateTime, default=datetime.utcnow)

class Notebook(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey('subject.id'), nullable=False)
    status = db.Column(db.String(20), default='Pending')  # Pending, Submitted
    date_updated = db.Column(db.DateTime, default=datetime.utcnow)

class Sport(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    sport_name = db.Column(db.String(100), nullable=False)
    points = db.Column(db.Integer, default=0)
    date_added = db.Column(db.DateTime, default=datetime.utcnow)

class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    receiver_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    content = db.Column(db.Text, nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    room = db.Column(db.String(100), nullable=False)

class Request(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    requester_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    request_type = db.Column(db.String(100), nullable=False)  # data_change, profile_update, etc.
    details = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), default='Pending')  # Pending, Approved, Rejected
    response = db.Column(db.Text, nullable=True)
    date_requested = db.Column(db.DateTime, default=datetime.utcnow)
    date_responded = db.Column(db.DateTime, nullable=True)

class Leaderboard(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    academic_points = db.Column(db.Integer, default=0)
    sports_points = db.Column(db.Integer, default=0)
    class_points = db.Column(db.Integer, default=0)
    last_updated = db.Column(db.DateTime, default=datetime.utcnow)

class Announcement(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    author_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    content = db.Column(db.Text, nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)

# User loader for Flask-Login
@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# Helper functions
def hash_password(password):
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt())

def check_password(hashed_password, password):
    return bcrypt.checkpw(password.encode('utf-8'), hashed_password)

def generate_social_id(role):
    # Generate a unique 5-digit social ID
    prefix = {'owner': '1', 'principal': '2', 'teacher': '3', 'student': '4', 'staff': '5'}
    base_id = User.query.filter(User.role == role).count() + 1
    return f"#{prefix.get(role, '9')}{base_id:04d}"

# Routes
@app.route('/')
def index():
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        user = User.query.filter_by(username=username).first()
        
        if user and check_password(user.password, password):
            login_user(user)
            session['role'] = user.role
            
            # Log the activity
            log = ActivityLog()
            log.user_id = user.id
            log.action = 'User logged in'
            db.session.add(log)
            db.session.commit()
            
            # Redirect based on role
            if user.role == 'owner':
                return redirect(url_for('owner_dashboard'))
            elif user.role == 'principal':
                return redirect(url_for('principal_dashboard'))
            elif user.role == 'teacher':
                return redirect(url_for('teacher_dashboard'))
            elif user.role == 'student':
                return redirect(url_for('student_dashboard'))
            else:
                # For staff or other roles, redirect to a general dashboard
                return redirect(url_for('dashboard'))
        else:
            flash('Invalid username or password', 'error')
    
    return render_template('login.html')

@app.route('/dashboard')
@login_required
def dashboard():
    # General dashboard for roles that don't have specific dashboards
    return render_template('dashboard.html')

@app.route('/logout')
@login_required
def logout():
    # Log the activity
    log = ActivityLog()
    log.user_id = current_user.id
    log.action = 'User logged out'
    db.session.add(log)
    db.session.commit()
    
    logout_user()
    return redirect(url_for('login'))

# Owner Panel
@app.route('/owner')
@login_required
def owner_dashboard():
    if current_user.role != 'owner':
        flash('Access denied', 'error')
        return redirect(url_for('dashboard'))
    
    # Get statistics
    total_students = User.query.filter_by(role='student').count()
    total_teachers = User.query.filter_by(role='teacher').count()
    total_staff = User.query.filter_by(role='staff').count()
    
    # Get recent activity logs
    logs = ActivityLog.query.order_by(ActivityLog.timestamp.desc()).limit(20).all()
    
    return render_template('owner/dashboard.html', 
                          total_students=total_students,
                          total_teachers=total_teachers,
                          total_staff=total_staff,
                          logs=logs)

# Principal Panel
@app.route('/principal')
@login_required
def principal_dashboard():
    # Ensure only principal can access this
    if current_user.role != 'principal':
        flash('Access denied. Principal access only.', 'error')
        return redirect(url_for('dashboard'))
    
    # Get pending requests
    pending_requests = Request.query.filter_by(status='Pending').all()
    
    # Get all users
    students = User.query.filter_by(role='student').all()
    teachers = User.query.filter_by(role='teacher').all()
    staff = User.query.filter_by(role='staff').all()
    
    return render_template('principal/dashboard.html',
                          pending_requests=pending_requests,
                          students=students,
                          teachers=teachers,
                          staff=staff)

@app.route('/principal/subjects')
@login_required
def principal_subjects():
    # Ensure only principal can access this
    if current_user.role != 'principal':
        flash('Access denied. Principal access only.', 'error')
        return redirect(url_for('dashboard'))
    
    # Get all subjects with their assigned teachers
    subjects = db.session.query(Subject, User).outerjoin(User, Subject.teacher_id == User.id).all()
    # Get all teachers for assignment
    teachers = User.query.filter_by(role='teacher').all()
    # Get all classes
    classes = db.session.query(User.class_name).filter(User.class_name.isnot(None)).distinct().all()
    class_list = [c[0] for c in classes]
    
    return render_template('principal/subjects.html',
                          subjects=subjects,
                          teachers=teachers,
                          classes=class_list)

@app.route('/principal/classes')
@login_required
def principal_classes():
    # Ensure only principal can access this
    if current_user.role != 'principal':
        flash('Access denied. Principal access only.', 'error')
        return redirect(url_for('dashboard'))
    
    # Get all classes and their students/teachers
    classes = db.session.query(User.class_name).filter(User.class_name.isnot(None)).distinct().all()
    class_list = [c[0] for c in classes]
    
    class_details = {}
    for class_name in class_list:
        students = User.query.filter_by(class_name=class_name, role='student').all()
        teachers = User.query.filter_by(class_name=class_name, role='teacher').all()
        class_details[class_name] = {
            'students': students,
            'teachers': teachers
        }
    
    return render_template('principal/classes.html',
                          class_details=class_details)

@app.route('/principal/assign_subject', methods=['POST'])
@login_required
def principal_assign_subject():
    # Ensure only principal can access this
    if current_user.role != 'principal':
        return jsonify({'success': False, 'message': 'Access denied. Principal access only.'})
    
    subject_name = request.form['subject_name']
    class_name = request.form['class_name']
    teacher_id = request.form.get('teacher_id', type=int)
    
    # Check if subject already exists for this class
    existing_subject = Subject.query.filter_by(name=subject_name, class_name=class_name).first()
    
    if existing_subject:
        # Update existing subject
        existing_subject.teacher_id = teacher_id
        message = f'Updated subject {subject_name} for class {class_name}'
    else:
        # Create new subject
        subject = Subject()
        subject.name = subject_name
        subject.class_name = class_name
        subject.teacher_id = teacher_id
        db.session.add(subject)
        message = f'Created subject {subject_name} for class {class_name}'
    
    db.session.commit()
    
    # Log the activity
    log = ActivityLog()
    log.user_id = current_user.id
    log.action = message
    db.session.add(log)
    db.session.commit()
    
    return jsonify({'success': True, 'message': message})

@app.route('/principal/add_user', methods=['POST'])
@login_required
def principal_add_user():
    # Ensure only principal can access this
    if current_user.role != 'principal':
        return jsonify({'success': False, 'message': 'Access denied. Principal access only.'})
    
    name = request.form['name']
    username = request.form.get('username', '')
    password = request.form['password']
    role = request.form['role']
    class_name = request.form.get('class_name', '')
    class_grade = request.form.get('class_grade', '')
    class_section = request.form.get('class_section', '')
    roll_no = request.form.get('roll_no', type=int)
    
    # For non-student roles, username is required
    if role != 'student' and not username:
        return jsonify({'success': False, 'message': 'Username is required for this role'})
    
    # Set class_name based on grade and section
    if class_grade:
        class_name = class_grade + (class_section if class_section else '')
    
    # For students, generate a username based on their name and social ID
    if role == 'student':
        # We'll generate a username later after creating the social ID
        pass
    else:
        # Check if username already exists for non-student roles
        if User.query.filter_by(username=username).first():
            return jsonify({'success': False, 'message': 'Username already exists'})
    
    # Generate social ID
    social_id = generate_social_id(role)
    
    # For students, generate username based on name and social ID
    if role == 'student':
        # Create a username from the name and social ID
        # Convert name to lowercase and remove spaces
        name_part = name.lower().replace(' ', '_')
        # Take first 8 characters of name_part to keep username reasonable length
        name_part = name_part[:8]
        username = f"{name_part}_{social_id}"
        # Ensure this username is unique
        counter = 1
        base_username = username
        while User.query.filter_by(username=username).first():
            username = f"{base_username}_{counter}"
            counter += 1
    
    # Hash password
    hashed_password = hash_password(password)
    
    # Create user
    user = User()
    user.social_id = social_id
    user.username = username
    user.password = hashed_password
    user.role = role
    user.name = name
    user.class_name = class_name
    user.class_grade = class_grade
    user.class_section = class_section
    user.roll_no = roll_no
    
    db.session.add(user)
    db.session.commit()
    
    # Log the activity
    log = ActivityLog()
    log.user_id = current_user.id
    log.action = f'Added new {role}: {name}'
    db.session.add(log)
    db.session.commit()
    
    return jsonify({'success': True, 'message': f'User created with Social ID: {social_id} and username: {username}'})

@app.route('/principal/handle_request', methods=['POST'])
@login_required
def principal_handle_request():
    # Ensure only principal can access this
    if current_user.role != 'principal':
        return jsonify({'success': False, 'message': 'Access denied. Principal access only.'})
    
    request_id = request.form['request_id']
    action = request.form['action']  # 'approve' or 'reject'
    response = request.form.get('response', '')
    
    req = Request.query.get(request_id)
    if not req:
        return jsonify({'success': False, 'message': 'Request not found'})
    
    req.status = 'Approved' if action == 'approve' else 'Rejected'
    req.response = response
    req.date_responded = datetime.utcnow()
    
    db.session.commit()
    
    # Log the activity
    log = ActivityLog()
    log.user_id = current_user.id
    log.action = f'{"Approved" if action == "approve" else "Rejected"} request #{request_id}'
    db.session.add(log)
    db.session.commit()
    
    return jsonify({'success': True, 'message': f'Request {action}d successfully'})

@app.route('/principal/remove_user', methods=['POST'])
@login_required
def principal_remove_user():
    # Ensure only principal can access this
    if current_user.role != 'principal':
        return jsonify({'success': False, 'message': 'Access denied. Principal access only.'})
    
    user_id = request.form['user_id']
    
    # Prevent removing the current user or the default admin
    if int(user_id) == current_user.id:
        return jsonify({'success': False, 'message': 'You cannot remove yourself.'})
    
    user = User.query.get(user_id)
    if not user:
        return jsonify({'success': False, 'message': 'User not found'})
    
    # Don't allow removing the default admin
    if user.username == 'name2231':
        return jsonify({'success': False, 'message': 'Cannot remove the default admin user.'})
    
    user_name = user.name
    user_role = user.role
    
    # Remove all associated records before deleting the user
    # Remove activity logs
    ActivityLog.query.filter_by(user_id=user_id).delete()
    
    # If user is a teacher, remove subject associations
    if user_role == 'teacher':
        Subject.query.filter_by(teacher_id=user_id).update({Subject.teacher_id: None})
    
    # If user is a student, remove all related records
    if user_role == 'student':
        Mark.query.filter_by(student_id=user_id).delete()
        Notebook.query.filter_by(student_id=user_id).delete()
        Sport.query.filter_by(student_id=user_id).delete()
        Leaderboard.query.filter_by(student_id=user_id).delete()
    
    # Remove messages sent or received by the user
    Message.query.filter_by(sender_id=user_id).delete()
    Message.query.filter_by(receiver_id=user_id).delete()
    
    # Remove requests made by the user
    Request.query.filter_by(requester_id=user_id).delete()
    
    # Remove announcements made by the user (if principal)
    Announcement.query.filter_by(author_id=user_id).delete()
    
    # Finally, delete the user
    db.session.delete(user)
    db.session.commit()
    
    # Log the activity
    log = ActivityLog()
    log.user_id = current_user.id
    log.action = f'Removed user: {user_name}'
    db.session.add(log)
    db.session.commit()
    
    return jsonify({'success': True, 'message': f'User {user_name} removed successfully'})

@app.route('/principal/change_password', methods=['POST'])
@login_required
def principal_change_password():
    # Ensure only principal can access this
    if current_user.role != 'principal':
        return jsonify({'success': False, 'message': 'Access denied. Principal access only.'})
    
    user_id = request.form['user_id']
    new_password = request.form['new_password']
    
    # Validate password length
    if len(new_password) < 6:
        return jsonify({'success': False, 'message': 'Password must be at least 6 characters long'})
    
    # Find the user
    user = User.query.get(user_id)
    if not user:
        return jsonify({'success': False, 'message': 'User not found'})
    
    # Hash the new password
    hashed_password = hash_password(new_password)
    
    # Update the user's password
    user.password = hashed_password
    db.session.commit()
    
    # Log the activity
    log = ActivityLog()
    log.user_id = current_user.id
    log.action = f'Changed password for user: {user.name}'
    db.session.add(log)
    db.session.commit()
    
    return jsonify({'success': True, 'message': f'Password changed successfully for {user.name}'})

@app.route('/principal/transfer_principal_access', methods=['POST'])
@login_required
def principal_transfer_access():
    # Ensure only principal can access this
    if current_user.role != 'principal':
        return jsonify({'success': False, 'message': 'Access denied. Principal access only.'})
    
    user_id = request.form['user_id']
    
    # Prevent transferring access to the current user (doesn't make sense)
    if int(user_id) == current_user.id:
        return jsonify({'success': False, 'message': 'You already have principal access.'})
    
    # Don't allow transferring access from the default admin to another user
    # Only the default admin should be able to transfer their access
    if current_user.username != 'name2231':
        return jsonify({'success': False, 'message': 'Only the default admin can transfer principal access.'})
    
    user = User.query.get(user_id)
    if not user:
        return jsonify({'success': False, 'message': 'User not found'})
    
    # Change roles - current user becomes a regular user, target user becomes principal
    old_principal_name = current_user.name
    new_principal_name = user.name
    
    # Change current user's role to staff (or we could remove this entirely)
    current_user.role = 'staff'
    
    # Change target user's role to principal
    user.role = 'principal'
    
    db.session.commit()
    
    # Log the activity
    log = ActivityLog()
    log.user_id = current_user.id
    log.action = f'Transferred principal access from {old_principal_name} to {new_principal_name}'
    db.session.add(log)
    db.session.commit()
    
    return jsonify({'success': True, 'message': f'Principal access transferred to {new_principal_name}. You are now a staff member.'})

@app.route('/principal/view_notebooks')
@login_required
def principal_view_notebooks():
    # Ensure only principal can access this
    if current_user.role != 'principal':
        flash('Access denied. Principal access only.', 'error')
        return redirect(url_for('dashboard'))
    
    # Get all notebooks with student and subject information
    notebooks = db.session.query(Notebook, User, Subject).join(User, Notebook.student_id == User.id).join(Subject, Notebook.subject_id == Subject.id).all()
    
    return render_template('principal/notebooks.html', notebooks=notebooks)

@app.route('/principal/view_chats')
@login_required
def principal_view_chats():
    # Ensure only principal can access this
    if current_user.role != 'principal':
        flash('Access denied. Principal access only.', 'error')
        return redirect(url_for('dashboard'))
    
    # Get recent messages
    messages = db.session.query(Message, User).join(User, Message.sender_id == User.id).order_by(Message.timestamp.desc()).limit(100).all()
    
    # Get all users for filtering
    users = User.query.all()
    
    return render_template('principal/chats.html', messages=messages, users=users)

@app.route('/principal/sports_leaderboard')
@login_required
def principal_sports_leaderboard():
    # Ensure only principal can access this
    if current_user.role != 'principal':
        flash('Access denied. Principal access only.', 'error')
        return redirect(url_for('dashboard'))
    
    # Get all students with sports points
    leaderboard = db.session.query(Leaderboard, User).join(User, Leaderboard.student_id == User.id).order_by(Leaderboard.sports_points.desc()).all()
    
    return render_template('principal/sports_leaderboard.html', leaderboard=leaderboard)

@app.route('/principal/announcements')
@login_required
def principal_announcements():
    # Ensure only principal can access this
    if current_user.role != 'principal':
        flash('Access denied. Principal access only.', 'error')
        return redirect(url_for('dashboard'))
    
    # Get all announcements
    announcements = db.session.query(Announcement, User).join(User, Announcement.author_id == User.id).order_by(Announcement.timestamp.desc()).all()
    
    return render_template('principal/announcements.html', announcements=announcements)

@app.route('/principal/create_announcement', methods=['POST'])
@login_required
def principal_create_announcement():
    # Ensure only principal can access this
    if current_user.role != 'principal':
        return jsonify({'success': False, 'message': 'Access denied. Principal access only.'})
    
    title = request.form['title']
    content = request.form['content']
    
    if not title or not content:
        return jsonify({'success': False, 'message': 'Title and content are required'})
    
    # Create announcement
    announcement = Announcement()
    announcement.author_id = current_user.id
    announcement.title = title
    announcement.content = content
    
    db.session.add(announcement)
    db.session.commit()
    
    # Log the activity
    log = ActivityLog()
    log.user_id = current_user.id
    log.action = f'Created announcement: {title}'
    db.session.add(log)
    db.session.commit()
    
    return jsonify({'success': True, 'message': 'Announcement created successfully'})

@app.route('/principal/view_marks')
@login_required
def principal_view_marks():
    # Ensure only principal can access this
    if current_user.role != 'principal':
        flash('Access denied. Principal access only.', 'error')
        return redirect(url_for('dashboard'))
    
    # Get all marks with student and subject information
    marks = db.session.query(Mark, User, Subject).join(User, Mark.student_id == User.id).join(Subject, Mark.subject_id == Subject.id).order_by(Mark.date_recorded.desc()).all()
    
    return render_template('principal/marks.html', marks=marks)

# Teacher Panel
@app.route('/teacher')
@login_required
def teacher_dashboard():
    if current_user.role != 'teacher':
        flash('Access denied', 'error')
        return redirect(url_for('dashboard'))
    
    # Get assigned subjects
    subjects = Subject.query.filter_by(teacher_id=current_user.id).all()
    
    # Get students in teacher's class
    students = User.query.filter_by(class_name=current_user.class_name, role='student').all()
    
    # Get marks for calculating class average
    marks = db.session.query(Mark).join(User).filter(User.class_name == current_user.class_name).all()
    
    # Get leaderboard data for class points calculation
    leaderboard_data = {}
    for student in students:
        leaderboard = Leaderboard.query.filter_by(student_id=student.id).first()
        leaderboard_data[student.id] = leaderboard
    
    return render_template('teacher/dashboard.html', 
                          subjects=subjects, 
                          students=students, 
                          marks=marks, 
                          leaderboard_data=leaderboard_data)

@app.route('/teacher/classes')
@login_required
def teacher_classes():
    if current_user.role != 'teacher':
        flash('Access denied', 'error')
        return redirect(url_for('dashboard'))
    
    # Get all distinct class grades
    class_grades = db.session.query(User.class_grade).filter(User.class_grade.isnot(None)).distinct().all()
    grades = [grade[0] for grade in class_grades]
    
    return render_template('teacher/classes.html', grades=grades)

@app.route('/teacher/classes/<grade>')
@login_required
def teacher_class_sections(grade):
    if current_user.role != 'teacher':
        flash('Access denied', 'error')
        return redirect(url_for('dashboard'))
    
    # Get all sections for this grade
    sections = db.session.query(User.class_section).filter(
        User.class_grade == grade, 
        User.class_section.isnot(None)
    ).distinct().all()
    
    section_names = [section[0] for section in sections]
    
    return render_template('teacher/sections.html', grade=grade, sections=section_names)

@app.route('/teacher/classes/<grade>/<section>')
@login_required
def teacher_class_students(grade, section):
    if current_user.role != 'teacher':
        flash('Access denied', 'error')
        return redirect(url_for('dashboard'))
    
    # Get students in this class
    class_name = grade + section
    students = User.query.filter_by(class_name=class_name, role='student').all()
    
    # Get subjects for this class
    subjects = Subject.query.filter_by(class_grade=grade, class_section=section).all()
    
    return render_template('teacher/class_dashboard.html', 
                          grade=grade, 
                          section=section, 
                          students=students, 
                          subjects=subjects)

@app.route('/teacher/add_mark', methods=['POST'])
@login_required
def teacher_add_mark():
    if current_user.role != 'teacher':
        return jsonify({'success': False, 'message': 'Access denied'})
    
    student_id = request.form['student_id']
    subject_id = request.form['subject_id']
    chapter = request.form['chapter']
    test_name = request.form['test_name']
    marks_obtained = float(request.form['marks_obtained'])
    total_marks = float(request.form['total_marks'])
    
    # Create mark record
    mark = Mark()
    mark.student_id = student_id
    mark.subject_id = subject_id
    mark.chapter = chapter
    mark.test_name = test_name
    mark.marks_obtained = marks_obtained
    mark.total_marks = total_marks
    
    db.session.add(mark)
    db.session.commit()
    
    # Log the activity
    student = User.query.get(student_id)
    log = ActivityLog()
    log.user_id = current_user.id
    if student:
        log.action = f'Added marks for {student.name} in {test_name}'
    else:
        log.action = f'Added marks for student ID {student_id} in {test_name}'
    db.session.add(log)
    db.session.commit()
    
    return jsonify({'success': True, 'message': 'Marks added successfully'})

@app.route('/teacher/update_notebook', methods=['POST'])
@login_required
def teacher_update_notebook():
    if current_user.role != 'teacher':
        return jsonify({'success': False, 'message': 'Access denied'})
    
    student_id = request.form['student_id']
    subject_id = request.form['subject_id']
    status = request.form['status']  # 'Pending' or 'Submitted'
    
    # Check if notebook record exists
    notebook = Notebook.query.filter_by(student_id=student_id, subject_id=subject_id).first()
    
    if not notebook:
        # Create new notebook record
        notebook = Notebook()
        notebook.student_id = student_id
        notebook.subject_id = subject_id
        notebook.status = status
        db.session.add(notebook)
    else:
        # Update existing record
        notebook.status = status
        notebook.date_updated = datetime.utcnow()
    
    db.session.commit()
    
    # Log the activity
    student = User.query.get(student_id)
    subject = Subject.query.get(subject_id)
    log = ActivityLog()
    log.user_id = current_user.id
    if student and subject:
        log.action = f'Updated notebook status for {student.name} in {subject.name} to {status}'
    else:
        log.action = f'Updated notebook status for student ID {student_id} in subject ID {subject_id} to {status}'
    db.session.add(log)
    db.session.commit()
    
    return jsonify({'success': True, 'message': 'Notebook status updated successfully'})

@app.route('/teacher/add_sports_point', methods=['POST'])
@login_required
def teacher_add_sports_point():
    if current_user.role != 'teacher':
        return jsonify({'success': False, 'message': 'Access denied'})
    
    student_id = request.form['student_id']
    sport_name = request.form['sport_name']
    points = int(request.form['points'])
    
    # Create sports record
    sport = Sport()
    sport.student_id = student_id
    sport.sport_name = sport_name
    sport.points = points
    
    db.session.add(sport)
    db.session.commit()
    
    # Update leaderboard
    leaderboard = Leaderboard.query.filter_by(student_id=student_id).first()
    if not leaderboard:
        leaderboard = Leaderboard()
        leaderboard.student_id = student_id
        leaderboard.sports_points = points
        db.session.add(leaderboard)
    else:
        leaderboard.sports_points += points
        leaderboard.last_updated = datetime.utcnow()
    
    db.session.commit()
    
    # Log the activity
    student = User.query.get(student_id)
    log = ActivityLog()
    log.user_id = current_user.id
    if student:
        log.action = f'Added {points} sports points for {student.name} in {sport_name}'
    else:
        log.action = f'Added {points} sports points for student ID {student_id} in {sport_name}'
    db.session.add(log)
    db.session.commit()
    
    return jsonify({'success': True, 'message': 'Sports points added successfully'})

@app.route('/teacher/add_class_point', methods=['POST'])
@login_required
def teacher_add_class_point():
    if current_user.role != 'teacher':
        return jsonify({'success': False, 'message': 'Access denied'})
    
    student_id = request.form['student_id']
    points = int(request.form['points'])
    reason = request.form['reason']
    
    # Update leaderboard
    leaderboard = Leaderboard.query.filter_by(student_id=student_id).first()
    if not leaderboard:
        leaderboard = Leaderboard()
        leaderboard.student_id = student_id
        leaderboard.class_points = points
        db.session.add(leaderboard)
    else:
        leaderboard.class_points += points
        leaderboard.last_updated = datetime.utcnow()
    
    db.session.commit()
    
    # Log the activity
    student = User.query.get(student_id)
    log = ActivityLog()
    log.user_id = current_user.id
    if student:
        log.action = f'Added {points} class points for {student.name} ({reason})'
    else:
        log.action = f'Added {points} class points for student ID {student_id} ({reason})'
    db.session.add(log)
    db.session.commit()
    
    return jsonify({'success': True, 'message': 'Class points added successfully'})

# Student Panel
@app.route('/student')
@login_required
def student_dashboard():
    if current_user.role != 'student':
        flash('Access denied', 'error')
        return redirect(url_for('dashboard'))
    
    # Get student's marks
    marks = Mark.query.filter_by(student_id=current_user.id).all()
    
    # Get student's notebooks
    notebooks = Notebook.query.filter_by(student_id=current_user.id).all()
    
    # Get student's sports points
    sports = Sport.query.filter_by(student_id=current_user.id).all()
    
    # Get leaderboard position
    leaderboard = Leaderboard.query.filter_by(student_id=current_user.id).first()
    
    # Get academic leaderboard (top 10)
    academic_leaderboard = db.session.query(Leaderboard, User).join(User).order_by(Leaderboard.academic_points.desc()).limit(10).all()
    
    # Get sports leaderboard (top 10)
    sports_leaderboard = db.session.query(Leaderboard, User).join(User).order_by(Leaderboard.sports_points.desc()).limit(10).all()
    
    return render_template('student/dashboard.html', 
                          marks=marks,
                          notebooks=notebooks,
                          sports=sports,
                          leaderboard=leaderboard,
                          academic_leaderboard=academic_leaderboard,
                          sports_leaderboard=sports_leaderboard)

# Chat routes
@app.route('/chat')
@login_required
def chat():
    # Get contacts (classmates and teachers in same class)
    classmates = User.query.filter_by(class_name=current_user.class_name, role='student').all()
    class_teachers = User.query.filter_by(class_name=current_user.class_name, role='teacher').all()
    contacts = classmates + class_teachers
    
    return render_template('chat.html', contacts=contacts)

# API routes for AJAX requests
@app.route('/api/users/search')
@login_required
def api_search_users():
    query = request.args.get('q', '')
    users = User.query.filter(User.name.contains(query) | User.social_id.contains(query)).all()
    
    result = []
    for user in users:
        result.append({
            'id': user.id,
            'social_id': user.social_id,
            'name': user.name,
            'role': user.role,
            'class_name': user.class_name,
            'photo': user.photo
        })
    
    return jsonify(result)

@app.route('/api/leaderboard')
@login_required
def api_leaderboard():
    # Get top students by academic points
    academic_leaderboard = db.session.query(Leaderboard, User).join(User).order_by(Leaderboard.academic_points.desc()).limit(10).all()
    
    # Get top students by sports points
    sports_leaderboard = db.session.query(Leaderboard, User).join(User).order_by(Leaderboard.sports_points.desc()).limit(10).all()
    
    academic_data = []
    for lb, user in academic_leaderboard:
        academic_data.append({
            'name': user.name,
            'class_name': user.class_name,
            'points': lb.academic_points
        })
    
    sports_data = []
    for lb, user in sports_leaderboard:
        sports_data.append({
            'name': user.name,
            'class_name': user.class_name,
            'points': lb.sports_points
        })
    
    return jsonify({
        'academic': academic_data,
        'sports': sports_data
    })

# SocketIO events
@socketio.on('join')
def on_join(data):
    username = data['username']
    room = data['room']
    join_room(room)
    emit('status', {'msg': f'{username} has entered the room.'}, to=room)

@socketio.on('send_message')
def on_send_message(data):
    sender = data['sender']
    receiver = data['receiver']
    message = data['message']
    room = data['room']
    
    # Save message to database
    sender_user = User.query.filter_by(username=sender).first()
    receiver_user = User.query.filter_by(username=receiver).first()
    
    if sender_user and receiver_user:
        msg = Message()
        msg.sender_id = sender_user.id
        msg.receiver_id = receiver_user.id
        msg.content = message
        msg.room = room
        db.session.add(msg)
        db.session.commit()
        
        emit('receive_message', {
            'sender': sender,
            'message': message,
            'timestamp': msg.timestamp.strftime('%Y-%m-%d %H:%M:%S')
        }, to=room)

# Create database tables and default admin user
def create_tables():
    with app.app_context():
        db.create_all()
        
        # Check if default admin user exists
        admin = User.query.filter_by(username='name2231').first()
        if not admin:
            # Create default admin (Principal)
            hashed_password = hash_password('AyushDubey')
            admin = User()
            admin.social_id = '#20001'
            admin.username = 'name2231'
            admin.password = hashed_password
            admin.role = 'principal'
            admin.name = 'Admin Principal'
            db.session.add(admin)
            db.session.commit()
            
            print("Default admin user created:")
            print("Username: name2231")
            print("Password: AyushDubey")
        
        # Migrate existing data to new structure
        # For existing users, split class_name into class_grade and class_section
        users = User.query.filter(User.class_name.isnot(None)).all()
        for user in users:
            if user.class_name and not user.class_grade:
                # Extract grade and section from class_name
                # Assuming format like "8B" where "8" is grade and "B" is section
                import re
                match = re.match(r'(\d+)([A-Za-z]*)', user.class_name)
                if match:
                    user.class_grade = match.group(1)
                    user.class_section = match.group(2) if match.group(2) else None
        
        # For existing subjects, split class_name into class_grade and class_section
        subjects = Subject.query.filter(Subject.class_name.isnot(None)).all()
        for subject in subjects:
            if subject.class_name and not subject.class_grade:
                # Extract grade and section from class_name
                import re
                match = re.match(r'(\d+)([A-Za-z]*)', subject.class_name)
                if match:
                    subject.class_grade = match.group(1)
                    subject.class_section = match.group(2) if match.group(2) else None
        
        db.session.commit()

if __name__ == '__main__':
    with app.app_context():
        create_tables()
    
    # Get host and port from environment variables or use defaults
    host = os.environ.get('HOST', '127.0.0.1')
    port = int(os.environ.get('PORT', 5000))
    debug = os.environ.get('DEBUG', 'True').lower() == 'true'
    
    socketio.run(app, host=host, port=port, debug=debug)
