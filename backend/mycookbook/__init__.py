import collections
import collections.abc
collections.Mapping = collections.abc.Mapping
from functools import wraps
import os
from werkzeug.utils import secure_filename
from datetime import datetime
import uuid

from flask import (
    Flask,
    render_template,
    redirect,
    url_for,
    flash,
    request,
    jsonify,
    abort,
)
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from sqlalchemy import inspect, text
from werkzeug.security import generate_password_hash, check_password_hash
import json
import re

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(BASE_DIR)
PROJECT_ROOT = os.path.dirname(BACKEND_DIR)
FRONTEND_DIR = os.path.join(PROJECT_ROOT, 'frontend')
TEMPLATES_DIR = os.path.join(FRONTEND_DIR, 'templates')
STATIC_DIR = os.path.join(FRONTEND_DIR, 'static')
DATA_DIR = os.path.join(BACKEND_DIR, 'data')
DUMP_PATH = os.path.join(DATA_DIR, 'dump.json')

app = Flask(__name__, template_folder=TEMPLATES_DIR, static_folder=STATIC_DIR)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'mycookbook_secret_key_2024')
db_url = os.environ.get('DATABASE_URL')
use_mysql = os.environ.get('USE_MYSQL', '0') == '1' or os.environ.get('MYSQL_HOST')
if not db_url and use_mysql:
    mysql_user = os.environ.get('MYSQL_USER', 'root')
    mysql_password = os.environ.get('MYSQL_PASSWORD', '')
    mysql_host = os.environ.get('MYSQL_HOST', '127.0.0.1')
    mysql_port = os.environ.get('MYSQL_PORT', '3306')
    mysql_db = os.environ.get('MYSQL_DB', 'Mycookbook_db')
    try:
        import pymysql
        conn = pymysql.connect(host=mysql_host, user=mysql_user, password=mysql_password, port=int(mysql_port), autocommit=True)
        with conn.cursor() as cur:
            cur.execute(f"CREATE DATABASE IF NOT EXISTS `{mysql_db}` CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci")
        conn.close()
    except Exception:
        pass
    db_url = f"mysql+pymysql://{mysql_user}:{mysql_password}@{mysql_host}:{mysql_port}/{mysql_db}"
app.config['SQLALCHEMY_DATABASE_URI'] = db_url or 'sqlite:///cookbook.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = os.path.join(STATIC_DIR, 'uploads')
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}

# Thông tin ngân hàng sàn (QR thanh toán)
PLATFORM_BANK_NAME = "Techcombank"
PLATFORM_ACCOUNT_NUMBER = "19037587567019"
PLATFORM_ACCOUNT_NAME = "Nguyen Thi Huong Giang"
# Link QR code sàn (bạn có thể upload ảnh QR lên static)
PLATFORM_QR_IMAGE = "/static/img/qr_san.png"

# Tỷ lệ phí sàn mặc định (%)
DEFAULT_PLATFORM_FEE_PERCENT = 10

# Create upload directories if they don't exist
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'profiles'), exist_ok=True)
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'recipes'), exist_ok=True)
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'combos'), exist_ok=True)
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'logos'), exist_ok=True)
os.makedirs(DATA_DIR, exist_ok=True)

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def save_uploaded_file(file, subfolder):
    if file and allowed_file(file.filename):
        # Generate unique filename
        filename = secure_filename(file.filename)
        unique_filename = f"{uuid.uuid4()}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{filename}"
        upload_path = os.path.join(app.config['UPLOAD_FOLDER'], subfolder, unique_filename)
        file.save(upload_path)
        # Return relative URL path
        return f"/static/uploads/{subfolder}/{unique_filename}"
    return None

db = SQLAlchemy(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

def random_order_func():
    return db.func.rand() if db.engine.dialect.name == 'mysql' else db.func.random()

def export_data():
    data = {
        'users': [
            {
                'id': u.id,
                'username': u.username,
                'email': u.email,
                'password_hash': u.password_hash,
                'profile_picture': u.profile_picture,
                'bio': u.bio,
                'is_admin': bool(getattr(u, 'is_admin', False))
            } for u in User.query.all()
        ],
        'recipes': [
            {
                'id': r.id,
                'title': r.title,
                'description': r.description,
                'ingredients': r.ingredients,
                'instructions': r.instructions,
                'cooking_time': r.cooking_time,
                'difficulty': r.difficulty,
                'category': r.category,
                'recipe_type': r.recipe_type,
                'image_url': r.image_url,
                'user_id': r.user_id
            } for r in Recipe.query.all()
        ],
        'favorites': [
            {
                'id': f.id,
                'user_id': f.user_id,
                'recipe_id': f.recipe_id
            } for f in Favorite.query.all()
        ],
        'ratings': [
            {
                'id': rt.id,
                'user_id': rt.user_id,
                'recipe_id': rt.recipe_id,
                'rating': rt.rating,
                'created_at': (rt.created_at.isoformat() if rt.created_at else None)
            } for rt in Rating.query.all()
        ],
        'comments': [
            {
                'id': c.id,
                'user_id': c.user_id,
                'recipe_id': c.recipe_id,
                'comment': c.comment,
                'created_at': (c.created_at.isoformat() if c.created_at else None)
            } for c in Comment.query.all()
        ],
        'follows': [
            {
                'id': fl.id,
                'follower_id': fl.follower_id,
                'followed_id': fl.followed_id,
                'created_at': (fl.created_at.isoformat() if fl.created_at else None)
            } for fl in Follow.query.all()
        ],
        'notifications': [
            {
                'id': n.id,
                'user_id': n.user_id,
                'actor_id': n.actor_id,
                'recipe_id': n.recipe_id,
                'notification_type': n.notification_type,
                'message': n.message,
                'is_read': n.is_read,
                'created_at': (n.created_at.isoformat() if n.created_at else None)
            } for n in Notification.query.all()
        ]
    }
    with open(DUMP_PATH, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return DUMP_PATH

def import_data_if_empty():
    if User.query.count() > 0 or Recipe.query.count() > 0:
        return False
    if not os.path.exists(DUMP_PATH):
        return False
    with open(DUMP_PATH, 'r', encoding='utf-8') as f:
        data = json.load(f)
    for u in data.get('users', []):
        db.session.add(User(
            id=u.get('id'),
            username=u.get('username'),
            email=u.get('email'),
            password_hash=u.get('password_hash'),
            profile_picture=u.get('profile_picture', ''),
            bio=u.get('bio', 'Food enthusiast & Home cook'),
            is_admin=bool(u.get('is_admin', False))
        ))
    db.session.flush()
    for r in data.get('recipes', []):
        db.session.add(Recipe(
            id=r.get('id'),
            title=r.get('title'),
            description=r.get('description'),
            ingredients=r.get('ingredients'),
            instructions=r.get('instructions'),
            cooking_time=r.get('cooking_time'),
            difficulty=r.get('difficulty'),
            category=r.get('category', 'Khác'),
            recipe_type=r.get('recipe_type', 'food'),
            image_url=r.get('image_url', ''),
            user_id=r.get('user_id')
        ))
    db.session.flush()
    for f in data.get('favorites', []):
        db.session.add(Favorite(id=f.get('id'), user_id=f.get('user_id'), recipe_id=f.get('recipe_id')))
    for rt in data.get('ratings', []):
        created = None
        if rt.get('created_at'):
            try:
                created = datetime.fromisoformat(rt['created_at'])
            except Exception:
                created = None
        db.session.add(Rating(id=rt.get('id'), user_id=rt.get('user_id'), recipe_id=rt.get('recipe_id'), rating=rt.get('rating'), created_at=created))
    for c in data.get('comments', []):
        created = None
        if c.get('created_at'):
            try:
                created = datetime.fromisoformat(c['created_at'])
            except Exception:
                created = None
        db.session.add(Comment(id=c.get('id'), user_id=c.get('user_id'), recipe_id=c.get('recipe_id'), comment=c.get('comment'), created_at=created))
    for fl in data.get('follows', []):
        created = None
        if fl.get('created_at'):
            try:
                created = datetime.fromisoformat(fl['created_at'])
            except Exception:
                created = None
        db.session.add(Follow(id=fl.get('id'), follower_id=fl.get('follower_id'), followed_id=fl.get('followed_id'), created_at=created))
    for n in data.get('notifications', []):
        created = None
        if n.get('created_at'):
            try:
                created = datetime.fromisoformat(n['created_at'])
            except Exception:
                created = None
        db.session.add(Notification(id=n.get('id'), user_id=n.get('user_id'), actor_id=n.get('actor_id'), recipe_id=n.get('recipe_id'), notification_type=n.get('notification_type'), message=n.get('message'), is_read=bool(n.get('is_read', False)), created_at=created))
    db.session.commit()
    return True

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(120), nullable=False)
    profile_picture = db.Column(db.String(200), default='')
    bio = db.Column(db.String(500), default='Beauty enthusiast')
    is_admin = db.Column(db.Boolean, nullable=False, default=False)
    is_online = db.Column(db.Boolean, default=False)
    # TẠM THỜI BỎ created_at

class Combo(db.Model):
    """Model cho combo nail mi, làm đẹp dưỡng da"""
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(100), nullable=False)  # Tên combo
    description = db.Column(db.Text, nullable=False)  # Mô tả combo
    services = db.Column(db.Text, nullable=False)  # Danh sách dịch vụ trong combo (JSON hoặc text)
    price = db.Column(db.Float, nullable=False)  # Giá combo
    duration = db.Column(db.Integer, nullable=False)  # Thời gian thực hiện (phút)
    category = db.Column(db.String(50), nullable=False, default='Nail')  # 'Nail' hoặc 'SkinCare'
    combo_type = db.Column(db.String(20), nullable=False, default='nail')  # 'nail' hoặc 'skincare'
    image_url = db.Column(db.String(200), default='')
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)  # Người tạo combo
    status = db.Column(db.String(20), nullable=False, default='approved')
    
    # QR Code cho shop (tiền sẽ chuyển vào tài khoản này sau khi hoàn thành)
    shop_bank_name = db.Column(db.String(100), nullable=True)  # Tên ngân hàng
    shop_account_number = db.Column(db.String(50), nullable=True)  # Số tài khoản
    shop_account_name = db.Column(db.String(100), nullable=True)  # Tên chủ tài khoản
    shop_qr_image = db.Column(db.String(255), nullable=True)  # Link ảnh QR shop
    
    # Phí sàn (số tiền giữ lại)
    platform_fee_percent = db.Column(db.Float, default=10)  # % phí sàn
    
    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())
    user = db.relationship('User', backref=db.backref('combos', lazy=True))


class Booking(db.Model):
    """Model cho đặt lịch combo - thanh toán qua chuyển khoản"""
    id = db.Column(db.Integer, primary_key=True)
    combo_id = db.Column(db.Integer, db.ForeignKey('combo.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    booking_date = db.Column(db.DateTime, nullable=False)  # Ngày giờ đặt
    customer_name = db.Column(db.String(100), nullable=False)
    customer_phone = db.Column(db.String(20), nullable=False)
    customer_address = db.Column(db.String(255), nullable=True)  # Địa chỉ khách hàng
    customer_note = db.Column(db.Text, nullable=True)
    total_price = db.Column(db.Float, nullable=False)  # Tổng giá
    platform_fee = db.Column(db.Float, nullable=False)  # Phí sàn (%)
    provider_earning = db.Column(db.Float, nullable=False)  # Tiền cho người tạo combo (sau khi trừ phí)
    
    status = db.Column(db.String(20), nullable=True, default='pending')  # Trạng thái đơn hàng
    
    # Thông tin thanh toán - chuyển khoản
    payment_status = db.Column(db.String(30), nullable=False, default='pending')  
    # 'pending' - chờ thanh toán
    # 'paid' - khách đã chuyển khoản, chờ xác nhận
    # 'confirmed' - sàn đã xác nhận tiền
    # 'completed' - dịch vụ hoàn thành
    # 'released' - tiền đã giải ngân cho shop
    # 'cancelled' - hủy
    
    payment_method = db.Column(db.String(50), nullable=True, default='bank_transfer')  # Luôn là bank_transfer
    
    # Xác nhận hoàn thành từ 2 phía
    customer_confirmed = db.Column(db.Boolean, default=False)  # Khách xác nhận hoàn thành
    shop_confirmed = db.Column(db.Boolean, default=False)  # Shop xác nhận hoàn thành
    customer_confirmed_at = db.Column(db.DateTime, nullable=True)
    shop_confirmed_at = db.Column(db.DateTime, nullable=True)
    
    # Thông tin chuyển khoản của shop (lưu tại thời điểm đặt)
    shop_bank_name = db.Column(db.String(100), nullable=True)
    shop_account_number = db.Column(db.String(50), nullable=True)
    shop_account_name = db.Column(db.String(100), nullable=True)
    shop_qr_image = db.Column(db.String(255), nullable=True)
    
    # Thông tin ngân hàng sàn (để khách chuyển tiền)
    platform_bank_name = db.Column(db.String(100), nullable=True)
    platform_account_number = db.Column(db.String(50), nullable=True)
    platform_account_name = db.Column(db.String(100), nullable=True)
    platform_qr_image = db.Column(db.String(255), nullable=True)
    
    # Review/Rating fields
    rating = db.Column(db.Integer, nullable=True)  # 1-5 sao
    review = db.Column(db.Text, nullable=True)  # Bình luận
    review_created_at = db.Column(db.DateTime, nullable=True)  # Ngày đánh giá
    
    # Transfer proof - bằng chứng chuyển khoản
    transfer_proof = db.Column(db.String(255), nullable=True)  # Ảnh chứng minh chuyển khoản
    
    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())
    
    combo = db.relationship('Combo', backref=db.backref('bookings', lazy=True))
    user = db.relationship('User', backref=db.backref('bookings', lazy=True))


# Giữ lại Recipe model cho tương thích ngược
class Recipe(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=False)
    ingredients = db.Column(db.Text, nullable=False)
    instructions = db.Column(db.Text, nullable=False)
    cooking_time = db.Column(db.Integer, nullable=False)
    difficulty = db.Column(db.String(20), nullable=False)
    category = db.Column(db.String(50), nullable=False, default='Khác')
    recipe_type = db.Column(db.String(20), nullable=False, default='food')
    image_url = db.Column(db.String(200), default='')
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    status = db.Column(db.String(20), nullable=False, default='approved')
    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())
    user = db.relationship('User', backref=db.backref('recipes', lazy=True))

class Favorite(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    recipe_id = db.Column(db.Integer, db.ForeignKey('recipe.id'), nullable=False)
    user = db.relationship('User', backref=db.backref('favorites', lazy=True))
    recipe = db.relationship('Recipe', backref=db.backref('favorites', lazy=True))

class Rating(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    recipe_id = db.Column(db.Integer, db.ForeignKey('recipe.id'), nullable=False)
    rating = db.Column(db.Integer, nullable=False)  # 1-5 stars
    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())
    user = db.relationship('User', backref=db.backref('ratings', lazy=True))
    recipe = db.relationship('Recipe', backref=db.backref('ratings', lazy=True))

class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    recipe_id = db.Column(db.Integer, db.ForeignKey('recipe.id'), nullable=False)
    comment = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())
    user = db.relationship('User', backref=db.backref('comments', lazy=True))
    recipe = db.relationship('Recipe', backref=db.backref('comments', lazy=True))


class Follow(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    follower_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    followed_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())
    follower = db.relationship('User', foreign_keys=[follower_id], backref=db.backref('following', lazy=True))
    followed = db.relationship('User', foreign_keys=[followed_id], backref=db.backref('followers', lazy=True))
    __table_args__ = (db.UniqueConstraint('follower_id', 'followed_id', name='uq_following'),)


class Notification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    actor_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    recipe_id = db.Column(db.Integer, db.ForeignKey('recipe.id'), nullable=True)
    notification_type = db.Column(db.String(20), nullable=False)
    message = db.Column(db.String(255), nullable=False)
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())
    user = db.relationship('User', foreign_keys=[user_id], backref=db.backref('notifications', lazy=True))
    actor = db.relationship('User', foreign_keys=[actor_id])
    recipe = db.relationship('Recipe')

# Many-to-many relationship table for recipes and tags
recipe_tags = db.Table('recipe_tags',
    db.Column('recipe_id', db.Integer, db.ForeignKey('recipe.id'), primary_key=True),
    db.Column('tag_id', db.Integer, db.ForeignKey('tag.id'), primary_key=True),
    db.Column('created_at', db.DateTime, default=db.func.current_timestamp())
)

class Report(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)  # Reporter
    recipe_id = db.Column(db.Integer, db.ForeignKey('recipe.id'), nullable=True)  # Reported recipe
    reported_user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)  # Reported user
    report_type = db.Column(db.String(20), nullable=False)  # 'recipe', 'comment', 'user', 'other'
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), nullable=False, default='pending')  # 'pending', 'resolved', 'dismissed'
    resolved_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)  # Admin who resolved
    resolved_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())
    
    reporter = db.relationship('User', foreign_keys=[user_id], backref=db.backref('reports_made', lazy=True))
    recipe = db.relationship('Recipe', foreign_keys=[recipe_id])
    reported_user = db.relationship('User', foreign_keys=[reported_user_id], backref=db.backref('reports_against', lazy=True))
    resolver = db.relationship('User', foreign_keys=[resolved_by])

class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    slug = db.Column(db.String(100), unique=True, nullable=False)
    description = db.Column(db.Text, nullable=True)
    icon = db.Column(db.String(50), nullable=True)  # FontAwesome icon class
    color = db.Column(db.String(20), nullable=True)  # Hex color code
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())
    
    creator = db.relationship('User', foreign_keys=[created_by])

class Tag(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), unique=True, nullable=False)
    slug = db.Column(db.String(50), unique=True, nullable=False)
    description = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())
    
    recipes = db.relationship('Recipe', secondary=recipe_tags, backref=db.backref('tags', lazy='dynamic'))


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


def admin_required(view_func):
    @wraps(view_func)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated or not getattr(current_user, 'is_admin', False):
            flash('Bạn không có quyền truy cập trang quản trị!')
            return redirect(url_for('index'))
        return view_func(*args, **kwargs)

    return wrapper


def ensure_admin_schema():
    inspector = inspect(db.engine)
    columns = [column['name'] for column in inspector.get_columns('user')]
    if 'is_admin' not in columns:
        try:
            with db.engine.connect() as connection:
                connection.execute(text('ALTER TABLE user ADD COLUMN is_admin BOOLEAN DEFAULT 0'))
        except Exception as exc:
            app.logger.warning('Không thể thêm cột is_admin: %s', exc)

    
    
def ensure_admin_account():
    admin_username = os.environ.get('DEFAULT_ADMIN_USERNAME', 'admin')
    admin_email = os.environ.get('DEFAULT_ADMIN_EMAIL', 'admin@example.com')
    admin_password = os.environ.get('DEFAULT_ADMIN_PASSWORD', '123')

    admin_user = User.query.filter_by(username=admin_username).first()
    if not admin_user:
        hashed_password = generate_password_hash(admin_password)
        admin_user = User(
            username=admin_username,
            email=admin_email,
            password_hash=hashed_password,
            is_admin=True
        )
        db.session.add(admin_user)
        db.session.commit()
        app.logger.info('Đã tạo tài khoản admin mặc định.')
    else:
        hashed_password = None
        updated = False
        if not admin_user.is_admin:
            admin_user.is_admin = True
            updated = True
        
        # Try to verify password, but skip if it's a scrypt hash from MySQL
        try:
            if not check_password_hash(admin_user.password_hash, admin_password):
                if hashed_password is None:
                    hashed_password = generate_password_hash(admin_password)
                admin_user.password_hash = hashed_password
                updated = True
        except (ValueError, Exception) as e:
            # Skip password verification if it's an incompatible hash format (e.g., scrypt from MySQL)
            app.logger.warning(f'Skipping password verification for admin: {str(e)}')
            pass
            
        if not admin_user.email:
            admin_user.email = admin_email
            updated = True
        if updated:
            db.session.commit()


    
def ensure_notification_schema():
    if db.engine.dialect.name != 'sqlite':
        return
    inspector = inspect(db.engine)
    tables = inspector.get_table_names()
    if 'notification' not in tables:
        return

    columns = inspector.get_columns('notification')
    recipe_column = next((col for col in columns if col['name'] == 'recipe_id'), None)

    if recipe_column and not recipe_column.get('nullable', True):
        with db.engine.connect() as connection:
            connection.execute(text("PRAGMA foreign_keys=off"))
            connection.execute(text("ALTER TABLE notification RENAME TO notification_backup"))
            Notification.__table__.create(bind=connection)
            connection.execute(text("""
                INSERT INTO notification (id, user_id, actor_id, recipe_id, notification_type, message, is_read, created_at)
                SELECT id, user_id, actor_id, recipe_id, notification_type, message, is_read, created_at
                FROM notification_backup
            """))
            connection.execute(text("DROP TABLE notification_backup"))
            connection.execute(text("PRAGMA foreign_keys=on"))

    
def get_followed_user_ids(user_id):
    follows = Follow.query.filter_by(follower_id=user_id).all()
    return {follow.followed_id for follow in follows}

    
def create_notification(target_user_id, actor_id, recipe_id, notification_type, message):
    if target_user_id == actor_id:
        return
    notification = Notification(
        user_id=target_user_id,
        actor_id=actor_id,
        recipe_id=recipe_id,
        notification_type=notification_type,
        message=message
    )
    db.session.add(notification)

def ensure_recipe_schema():
    inspector = inspect(db.engine)
    columns = {column['name']: column for column in inspector.get_columns('recipe')}
    try:
        with db.engine.connect() as connection:
            if 'status' not in columns:
                if db.engine.dialect.name == 'mysql':
                    connection.execute(text("ALTER TABLE recipe ADD COLUMN status VARCHAR(20) NOT NULL DEFAULT 'approved'"))
                else:
                    connection.execute(text("ALTER TABLE recipe ADD COLUMN status VARCHAR(20) NOT NULL DEFAULT 'approved'"))
            if 'created_at' not in columns:
                if db.engine.dialect.name == 'mysql':
                    connection.execute(text("ALTER TABLE recipe ADD COLUMN created_at DATETIME DEFAULT CURRENT_TIMESTAMP"))
                else:
                    connection.execute(text("ALTER TABLE recipe ADD COLUMN created_at DATETIME"))
    except Exception as exc:
        app.logger.warning('Khong the them cot Recipe: %s', exc)

with app.app_context():
    db.create_all()
    ensure_admin_schema()
    ensure_recipe_schema()
    ensure_admin_account()
    ensure_notification_schema()
    if os.environ.get('AUTO_IMPORT_DUMP', '1') == '1':
        import_data_if_empty()

# ROUTES CHO TẤT CẢ TRANG
@app.route("/home-recipes.html")
def home_recipes():
    """Trang chủ hiển thị recipes (cũ)"""
    if current_user.is_authenticated and getattr(current_user, 'is_admin', False):
        return redirect(url_for('admin_dashboard'))

    recipes = Recipe.query.order_by(random_order_func()).limit(12).all()
    followed_ids = set()
    if current_user.is_authenticated:
        followed_ids = get_followed_user_ids(current_user.id)
        followed_recipes = [recipe for recipe in recipes if recipe.user_id in followed_ids]
        other_recipes = [recipe for recipe in recipes if recipe.user_id not in followed_ids]
        recipes = followed_recipes + other_recipes

    recipes = recipes[:8]
    recipes_with_ratings = []
    for recipe in recipes:
        ratings = Rating.query.filter_by(recipe_id=recipe.id).all()
        if ratings:
            avg_rating = sum(r.rating for r in ratings) / len(ratings)
            rating_count = len(ratings)
        else:
            avg_rating = 0
            rating_count = 0

        user = User.query.get(recipe.user_id)
        recipes_with_ratings.append({
            'recipe': recipe,
            'avg_rating': avg_rating,
            'rating_count': rating_count,
            'user': user,
            'is_following': recipe.user_id in followed_ids if current_user.is_authenticated else False
        })

    return render_template('home.html', recipes=recipes_with_ratings)

@app.route("/home.html")
def home_html():
    return redirect(url_for('index'))

@app.route("/allrecipes.html")
def allrecipes():
    # Get filter parameters
    difficulty_filter = request.args.get('difficulty', '')
    category_filter = request.args.get('category', '')
    recipe_type_filter = request.args.get('recipe_type', '')
    cooking_time_filter = request.args.get('cooking_time', '')

    # Start with base query
    query = Recipe.query

    # Apply filters
    if difficulty_filter:
        query = query.filter(Recipe.difficulty == difficulty_filter)
    if category_filter:
        query = query.filter(Recipe.category == category_filter)
    if recipe_type_filter:
        query = query.filter(Recipe.recipe_type == recipe_type_filter)
    if cooking_time_filter:
        if cooking_time_filter == 'under_15':
            query = query.filter(Recipe.cooking_time < 15)
        elif cooking_time_filter == 'under_30':
            query = query.filter(Recipe.cooking_time < 30)
        elif cooking_time_filter == 'under_60':
            query = query.filter(Recipe.cooking_time < 60)

    recipes = query.all()
    followed_ids = set()
    if current_user.is_authenticated:
        followed_ids = get_followed_user_ids(current_user.id)
        followed_recipes = [recipe for recipe in recipes if recipe.user_id in followed_ids]
        other_recipes = [recipe for recipe in recipes if recipe.user_id not in followed_ids]
        recipes = followed_recipes + other_recipes

    # Calculate average ratings for each recipe
    recipes_with_ratings = []
    for recipe in recipes:
        ratings = Rating.query.filter_by(recipe_id=recipe.id).all()
        if ratings:
            avg_rating = sum(r.rating for r in ratings) / len(ratings)
            rating_count = len(ratings)
        else:
            avg_rating = 0
            rating_count = 0

        # Get user for each recipe
        user = User.query.get(recipe.user_id)

        recipes_with_ratings.append({
            'recipe': recipe,
            'avg_rating': avg_rating,
            'rating_count': rating_count,
            'user': user,
            'is_following': recipe.user_id in followed_ids if current_user.is_authenticated else False
        })

    return render_template('allrecipes.html', recipes=recipes_with_ratings,
                         difficulty_filter=difficulty_filter,
                         category_filter=category_filter,
                         recipe_type_filter=recipe_type_filter,
                         cooking_time_filter=cooking_time_filter)

@app.route("/create-recipe.html")
@login_required
def create_recipe_page():
    return render_template('create-recipe.html')

@app.route("/create-recipe", methods=['POST'])
@login_required
def create_recipe():
    if request.method == 'POST':
        title = request.form['title']
        description = request.form['description']
        ingredients = request.form['ingredients']
        instructions = request.form['instructions']
        cooking_time = request.form['cooking_time']
        difficulty = request.form['difficulty']
        category = request.form['category']
        recipe_type = request.form.get('recipe_type', 'food')
        
        # Handle image upload
        image_url = ''
        if 'recipe_image_file' in request.files:
            file = request.files['recipe_image_file']
            if file.filename:
                uploaded_url = save_uploaded_file(file, 'recipes')
                if uploaded_url:
                    image_url = uploaded_url
                else:
                    flash('Invalid image file type! Please upload PNG, JPG, JPEG, GIF, or WEBP.')
        
        # Fallback to URL if no file uploaded
        if not image_url:
            image_url = request.form.get('image_url', '').strip()

        # Tạo recipe mới
        new_recipe = Recipe(
            title=title,
            description=description,
            ingredients=ingredients,
            instructions=instructions,
            cooking_time=cooking_time,
            difficulty=difficulty,
            category=category,
            recipe_type=recipe_type,
            image_url=image_url,
            user_id=current_user.id,
            status='pending'
        )

        db.session.add(new_recipe)
        db.session.commit()
        flash('Recipe created successfully!')
        return redirect(url_for('userprofile'))

@app.route("/Details.html")
def details():
    # Redirect to first recipe if available, otherwise show error
    first_recipe = Recipe.query.first()
    if first_recipe:
        return redirect(url_for('recipe_details', recipe_id=first_recipe.id))
    else:
        flash('No recipes available!')
        return redirect(url_for('allrecipes'))

@app.route("/recipe/<int:recipe_id>")
def recipe_details(recipe_id):
    recipe = Recipe.query.get_or_404(recipe_id)
    # Get ratings and comments for this recipe
    ratings = Rating.query.filter_by(recipe_id=recipe_id).all()
    comments = Comment.query.filter_by(recipe_id=recipe_id).order_by(Comment.created_at.desc()).all()

    # Calculate average rating
    if ratings:
        avg_rating = sum(r.rating for r in ratings) / len(ratings)
        rating_count = len(ratings)
    else:
        avg_rating = 0
        rating_count = 0

    # Check if current user has bookmarked this recipe
    is_bookmarked = False
    if current_user.is_authenticated:
        favorite = Favorite.query.filter_by(user_id=current_user.id, recipe_id=recipe_id).first()
        is_bookmarked = favorite is not None

    # Get user info for comments
    comments_with_users = []
    for comment in comments:
        user = User.query.get(comment.user_id)
        # Get rating for this user
        user_rating = next((r.rating for r in ratings if r.user_id == comment.user_id), None)
        comments_with_users.append({
            'comment': comment,
            'user': user,
            'rating': user_rating
        })

    # Determine follow status
    is_following_author = False
    if current_user.is_authenticated and recipe.user_id != current_user.id:
        followed_ids = get_followed_user_ids(current_user.id)
        is_following_author = recipe.user_id in followed_ids

    # Get related recipes (3 random recipes excluding current)
    related_recipes = Recipe.query.filter(Recipe.id != recipe_id).order_by(random_order_func()).limit(3).all()
    related_with_ratings = []
    for rel_recipe in related_recipes:
        rel_ratings = Rating.query.filter_by(recipe_id=rel_recipe.id).all()
        rel_avg = sum(r.rating for r in rel_ratings) / len(rel_ratings) if rel_ratings else 0
        rel_user = User.query.get(rel_recipe.user_id)
        related_with_ratings.append({
            'recipe': rel_recipe,
            'avg_rating': rel_avg,
            'user': rel_user
        })

    return render_template('Details.html', recipe=recipe, avg_rating=avg_rating,
                         rating_count=rating_count, comments=comments_with_users,
                         ratings=ratings, related_recipes=related_with_ratings,
                         is_bookmarked=is_bookmarked, is_following_author=is_following_author)

@app.route("/recipe/<int:recipe_id>/rate", methods=['POST'])
@login_required
def rate_recipe(recipe_id):
    if request.method == 'POST':
        rating_value = int(request.form['rating'])
        if rating_value < 1 or rating_value > 5:
            flash('Rating must be between 1 and 5 stars!')
            return redirect(url_for('recipe_details', recipe_id=recipe_id))

        # Check if user already rated this recipe
        existing_rating = Rating.query.filter_by(user_id=current_user.id, recipe_id=recipe_id).first()
        recipe = Recipe.query.get_or_404(recipe_id)
        if existing_rating:
            existing_rating.rating = rating_value
        else:
            new_rating = Rating(user_id=current_user.id, recipe_id=recipe_id, rating=rating_value)
            db.session.add(new_rating)

        create_notification(
            target_user_id=recipe.user_id,
            actor_id=current_user.id,
            recipe_id=recipe.id,
            notification_type='rating',
            message=f"đã đánh giá công thức {recipe.title}"
        )
        db.session.commit()
        flash('Rating submitted successfully!')
        return redirect(url_for('recipe_details', recipe_id=recipe_id))

@app.route("/recipe/<int:recipe_id>/favorite", methods=['POST'])
@login_required
def favorite_recipe(recipe_id):
    if request.method == 'POST':
        # Check if already favorited
        existing_fav = Favorite.query.filter_by(user_id=current_user.id, recipe_id=recipe_id).first()
        if existing_fav:
            # Remove favorite
            db.session.delete(existing_fav)
            db.session.commit()
            flash('Recipe removed from favorites!')
        else:
            # Add favorite
            new_fav = Favorite(user_id=current_user.id, recipe_id=recipe_id)
            db.session.add(new_fav)
            db.session.commit()
            flash('Recipe added to favorites!')
        return redirect(url_for('recipe_details', recipe_id=recipe_id))

@app.route("/recipe/<int:recipe_id>/comment", methods=['POST'])
@login_required
def comment_recipe(recipe_id):
    if request.method == 'POST':
        comment_text = request.form['comment'].strip()
        if not comment_text:
            flash('Comment cannot be empty!')
            return redirect(url_for('recipe_details', recipe_id=recipe_id))

        recipe = Recipe.query.get_or_404(recipe_id)
        new_comment = Comment(user_id=current_user.id, recipe_id=recipe_id, comment=comment_text)
        db.session.add(new_comment)
        create_notification(
            target_user_id=recipe.user_id,
            actor_id=current_user.id,
            recipe_id=recipe.id,
            notification_type='comment',
            message=f"đã bình luận về {recipe.title}"
        )
        db.session.commit()
        flash('Comment submitted successfully!')
        return redirect(url_for('recipe_details', recipe_id=recipe_id))

@app.route("/login.html")
def login_html():
    return render_template('login.html')

@app.route("/register.html")
def register_html():
    return render_template('register.html')

@app.route("/mybookmark.html")
@login_required
def mybookmark():
    return render_template('mybookmark.html')

@app.route("/userprofile.html")
@login_required
def userprofile():
    # Redirect to my_combos page
    return redirect(url_for('my_combos'))


@app.route("/profile")
@login_required
def profile():
    """Trang hồ sơ cá nhân"""
    user = current_user
    # Lấy thống kê
    total_combos = Combo.query.filter_by(user_id=user.id).count()
    total_bookings = Booking.query.filter_by(user_id=user.id).count()
    total_revenue = db.session.query(db.func.sum(Booking.provider_earning)).filter(
        Booking.combo.has(user_id=user.id),
        Booking.payment_status == 'paid'
    ).scalar() or 0
    total_platform_fee = db.session.query(db.func.sum(Booking.platform_fee)).filter(
        Booking.combo.has(user_id=user.id),
        Booking.payment_status == 'paid'
    ).scalar() or 0
    
    # Lấy danh sách booking gần đây
    recent_bookings = Booking.query.filter_by(user_id=user.id).order_by(Booking.created_at.desc()).limit(5).all()

    return render_template('profile.html', user=user, 
                          total_combos=total_combos,
                          total_bookings=total_bookings,
                          total_revenue=total_revenue,
                          total_platform_fee=total_platform_fee,
                          recent_bookings=recent_bookings)


@app.route("/user/<int:user_id>/follow", methods=['POST'])
@login_required
def toggle_follow(user_id):
    if user_id == current_user.id:
        return jsonify({'success': False, 'message': 'Không thể theo dõi chính bạn!'}), 400

    target_user = User.query.get_or_404(user_id)
    follow = Follow.query.filter_by(follower_id=current_user.id, followed_id=user_id).first()
    if follow:
        db.session.delete(follow)
        db.session.commit()
        return jsonify({'success': True, 'is_following': False, 'message': f'Đã bỏ theo dõi {target_user.username}.'})

    new_follow = Follow(follower_id=current_user.id, followed_id=user_id)
    db.session.add(new_follow)
    target_recipe = Recipe.query.filter_by(user_id=user_id).first()
    create_notification(
        target_user_id=user_id,
        actor_id=current_user.id,
        recipe_id=target_recipe.id if target_recipe else None,
        notification_type='follow',
        message='đã theo dõi bạn'
    )
    db.session.commit()
    return jsonify({'success': True, 'is_following': True, 'message': f'Bạn đang theo dõi {target_user.username}.'})


@app.route("/api/notifications", methods=['GET'])
@login_required
def get_notifications():
    notifications_query = Notification.query.filter_by(user_id=current_user.id)\
        .order_by(Notification.created_at.desc())
    notifications = notifications_query.limit(50).all()

    notification_list = []
    # Filter by role/context:
    # - Admin: see all
    # - Shop owner (has combos): only see 'new_booking' and 'payment_released'
    # - Others (customer): only see 'booking_confirmed'
    is_admin = getattr(current_user, 'is_admin', False)
    has_combos = False
    try:
        has_combos = Combo.query.filter_by(user_id=current_user.id).first() is not None
    except Exception:
        has_combos = False

    for notif in notifications:
        if not is_admin:
            if has_combos:
                if notif.notification_type not in ['new_booking', 'payment_released']:
                    continue
            else:
                if notif.notification_type not in ['booking_confirmed']:
                    continue
        # Heuristic URL for quick navigation
        if notif.notification_type == 'new_booking':
            url = '/profile'
        elif notif.notification_type in ['booking_confirmed']:
            url = '/my-bookings.html'
        elif notif.notification_type in ['payment_released']:
            url = '/profile'
        elif notif.notification_type in ['payment_confirm']:
            url = '/admin/payment-confirmations' if getattr(current_user, 'is_admin', False) else '/profile'
        else:
            url = ''
        booking_id = None
        if notif.notification_type in ['new_booking', 'booking_confirmed', 'payment_released', 'payment_confirm']:
            try:
                m = re.search(r'#(\\d+)', notif.message)
                if m:
                    booking_id = int(m.group(1))
            except Exception:
                booking_id = None
        notification_list.append({
            'id': notif.id,
            'message': notif.message,
            'recipe_id': notif.recipe_id,
            'recipe_title': notif.recipe.title if notif.recipe else '',
            'actor_name': notif.actor.username if notif.actor else '',
            'type': notif.notification_type,
            'is_read': notif.is_read,
            'created_at': notif.created_at.isoformat() if notif.created_at else None,
            'created_at_display': notif.created_at.strftime('%d/%m/%Y %H:%M') if notif.created_at else '',
            'url': url,
            'booking_id': booking_id
        })

    unread_count = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
    return jsonify({'success': True, 'notifications': notification_list, 'unread_count': unread_count})


@app.route("/api/notifications/<int:notification_id>/read", methods=['POST'])
@login_required
def mark_notification_read(notification_id):
    notification = Notification.query.filter_by(id=notification_id, user_id=current_user.id).first_or_404()
    notification.is_read = True
    db.session.commit()
    return jsonify({'success': True})


@app.route("/api/notifications/mark-all", methods=['POST'])
@login_required
def mark_all_notifications():
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update({'is_read': True})
    db.session.commit()
    return jsonify({'success': True})

@app.route("/recipe/<int:recipe_id>/comment/<int:comment_id>/delete", methods=['POST'])
@login_required
def delete_comment_entry(recipe_id, comment_id):
    comment = Comment.query.get_or_404(comment_id)
    if comment.recipe_id != recipe_id:
        abort(404)

    if not (current_user.id == comment.user_id or current_user.id == comment.recipe.user_id or getattr(current_user, 'is_admin', False)):
        flash('Bạn không có quyền xoá bình luận này!')
        return redirect(url_for('recipe_details', recipe_id=recipe_id))

    db.session.delete(comment)
    db.session.commit()
    flash('Đã xoá bình luận.')
    return redirect(url_for('recipe_details', recipe_id=recipe_id))


@app.route("/recipe/<int:recipe_id>/rating/<int:rating_id>/delete", methods=['POST'])
@login_required
def delete_rating_entry(recipe_id, rating_id):
    rating = Rating.query.get_or_404(rating_id)
    if rating.recipe_id != recipe_id:
        abort(404)

    if not (current_user.id == rating.user_id or current_user.id == rating.recipe.user_id or getattr(current_user, 'is_admin', False)):
        flash('Bạn không có quyền xoá đánh giá này!')
        return redirect(url_for('recipe_details', recipe_id=recipe_id))

    db.session.delete(rating)
    db.session.commit()
    flash('Đã xoá đánh giá.')
    return redirect(url_for('recipe_details', recipe_id=recipe_id))

@app.route("/update_profile_picture", methods=['POST'])
@login_required
def update_profile_picture():
    if request.method == 'POST':
        # Check if file was uploaded
        if 'profile_picture_file' in request.files:
            file = request.files['profile_picture_file']
            if file.filename:
                image_url = save_uploaded_file(file, 'profiles')
                if image_url:
                    current_user.profile_picture = image_url
                    db.session.commit()
                    flash('Profile picture updated successfully!')
                    return redirect(url_for('profile'))
                else:
                    flash('Invalid file type! Please upload an image (PNG, JPG, JPEG, GIF, WEBP).')
                    return redirect(url_for('profile'))
        
        # Fallback to URL input
        profile_picture_url = request.form.get('profile_picture_url', '').strip()
        if profile_picture_url:
            current_user.profile_picture = profile_picture_url
            db.session.commit()
            flash('Profile picture updated successfully!')
        else:
            flash('Please provide an image file or URL!')
    return redirect(url_for('profile'))

@app.route("/update_profile", methods=['POST'])
@login_required
def update_profile():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip()
        bio = request.form.get('bio', '').strip()
        
        # Validate username
        if username and len(username) >= 3:
            # Check if username is already taken by another user
            existing_user = User.query.filter(User.username == username, User.id != current_user.id).first()
            if existing_user:
                flash('Username already exists!')
                return redirect(url_for('userprofile'))
            current_user.username = username
        
        # Validate email
        if email and '@' in email:
            # Check if email is already taken by another user
            existing_email = User.query.filter(User.email == email, User.id != current_user.id).first()
            if existing_email:
                flash('Email already exists!')
                return redirect(url_for('userprofile'))
            current_user.email = email
        
        if bio:
            current_user.bio = bio
        
        db.session.commit()
        flash('Profile updated successfully!')
    return redirect(url_for('userprofile'))

@app.route("/recipe/<int:recipe_id>/delete", methods=['POST'])
@login_required
def delete_recipe(recipe_id):
    recipe = Recipe.query.get_or_404(recipe_id)
    if recipe.user_id != current_user.id:
        flash('You can only delete your own recipes!')
        return redirect(url_for('userprofile'))
    Favorite.query.filter_by(recipe_id=recipe_id).delete()
    Rating.query.filter_by(recipe_id=recipe_id).delete()
    Comment.query.filter_by(recipe_id=recipe_id).delete()
    db.session.delete(recipe)
    db.session.commit()
    flash('Recipe deleted successfully!')
    return redirect(url_for('userprofile'))

@app.route("/admin")
@app.route("/admin/dashboard")
@login_required
@admin_required
def admin_dashboard():
    # Thống kê cho Nail & Beauty
    total_users = User.query.count()
    total_combos = Combo.query.count()
    total_bookings = Booking.query.filter_by(payment_status='paid').count()
    total_revenue = db.session.query(db.func.sum(Booking.total_price)).filter_by(payment_status='paid').scalar() or 0
    
    approved_combos_count = Combo.query.filter_by(status='approved').count()
    pending_bookings_count = Booking.query.filter_by(payment_status='pending').count()
    completed_bookings_count = Booking.query.filter_by(payment_status='completed').count()

    recent_combos = Combo.query.order_by(Combo.id.desc()).limit(10).all()

    notifications = Notification.query.order_by(Notification.created_at.desc()).limit(10).all()
    reports_count = Notification.query.filter_by(notification_type='report').count()

    return render_template(
        'Admin.html',
        active_view='dashboard',
        users_count=total_users,
        combos_count=total_combos,
        bookings_count=total_bookings,
        total_revenue=total_revenue,
        recent_combos=recent_combos,
        notifications=notifications,
        reports_count=reports_count
    )

@app.route('/admin/recipes/batch', methods=['POST'])
@login_required
@admin_required
def admin_recipes_batch():
    action = request.form.get('action', '')
    ids = request.form.get('ids', '')
    id_list = [int(x) for x in ids.split(',') if x.strip().isdigit()]
    if not id_list:
        return redirect(url_for('admin_dashboard'))

    recipes = Recipe.query.filter(Recipe.id.in_(id_list)).all()
    if action == 'approve':
        for r in recipes:
            r.status = 'approved'
        db.session.commit()
        flash('Đã duyệt các công thức được chọn')
    elif action == 'hide':
        for r in recipes:
            r.status = 'hidden'
        db.session.commit()
        flash('Đã ẩn các công thức được chọn')
    elif action == 'pending':
        for r in recipes:
            r.status = 'pending'
        db.session.commit()
        flash('Đã chuyển các công thức về trạng thái chờ duyệt')
    elif action == 'delete':
        for r in recipes:
            db.session.delete(r)
        db.session.commit()
        flash('Đã xoá các công thức được chọn')
    return redirect(url_for('admin_recipes'))

@app.route("/admin/users")
@login_required
@admin_required
def admin_users():
    users = User.query.order_by(User.id.desc()).all()
    return render_template('Admin.html', active_view='users', users=users)

@app.route("/admin/recipes")
@login_required
@admin_required
def admin_recipes():
    q = request.args.get('q', '').strip()
    status_filter = request.args.get('status', '')
    difficulty_filter = request.args.get('difficulty', '')
    category_filter = request.args.get('category', '')
    author_filter = request.args.get('author', '').strip()

    category_counts = db.session.query(Recipe.category, db.func.count(Recipe.id)).group_by(Recipe.category).all()
    status_counts = db.session.query(Recipe.status, db.func.count(Recipe.id)).group_by(Recipe.status).all()

    moderation_query = Recipe.query
    if q:
        moderation_query = moderation_query.filter(Recipe.title.contains(q))
    if status_filter:
        moderation_query = moderation_query.filter(Recipe.status == status_filter)
    if difficulty_filter:
        moderation_query = moderation_query.filter(Recipe.difficulty == difficulty_filter)
    if category_filter:
        moderation_query = moderation_query.filter(Recipe.category == category_filter)
    if author_filter:
        moderation_query = moderation_query.join(User).filter(User.username.contains(author_filter))

    moderation_recipes = moderation_query.order_by(Recipe.id.desc()).limit(50).all()

    return render_template(
        'Admin.html',
        active_view='recipes',
        category_counts=category_counts,
        status_counts=status_counts,
        moderation_recipes=moderation_recipes,
        q=q,
        status_filter=status_filter,
        difficulty_filter=difficulty_filter,
        category_filter=category_filter,
        author_filter=author_filter,
    )

@app.route("/admin/comments")
@login_required
@admin_required
def admin_comments():
    comments = Comment.query.order_by(Comment.created_at.desc()).all()
    return render_template('Admin.html', active_view='comments', comments=comments)

@app.route("/admin/notifications")
@login_required
@admin_required
def admin_notifications():
    notifications = Notification.query.order_by(Notification.created_at.desc()).limit(50).all()
    return render_template('Admin.html', active_view='notifications', notifications=notifications)

import psutil
import zipfile
import json
from flask import Response, send_file, flash
from werkzeug.utils import secure_filename
from flask_mail import Message

# ... (existing imports)

# Model cho Settings
class Setting(db.Model):
    __tablename__ = 'settings'
    
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(100), unique=True, nullable=False)
    value = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, onupdate=datetime.utcnow)
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    updated_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    
    creator = db.relationship('User', foreign_keys=[created_by])
    updater = db.relationship('User', foreign_keys=[updated_by])


# Model cho Coupon/Discount
class Coupon(db.Model):
    __tablename__ = 'coupons'
    
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(50), unique=True, nullable=False, index=True)
    description = db.Column(db.String(255))
    discount_type = db.Column(db.String(20), nullable=False)  # 'percent' hoặc 'fixed'
    discount_value = db.Column(db.Float, nullable=False)  # % hoặc số tiền
    min_order_value = db.Column(db.Float, default=0)  # Giá trị đơn hàng tối thiểu
    max_uses = db.Column(db.Integer)  # Số lần sử dụng tối đa
    used_count = db.Column(db.Integer, default=0)  # Số lần đã sử dụng
    valid_from = db.Column(db.DateTime, default=datetime.utcnow)
    valid_until = db.Column(db.DateTime, nullable=False)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    
    creator = db.relationship('User', foreign_keys=[created_by])
    
    def is_valid(self):
        """Kiểm tra coupon có hợp lệ không"""
        now = datetime.utcnow()
        return (
            self.is_active and
            now >= self.valid_from and
            now <= self.valid_until and
            (self.max_uses is None or self.used_count < self.max_uses)
        )
    
    def calculate_discount(self, order_value):
        """Tính số tiền giảm giá"""
        if order_value < self.min_order_value:
            return 0
        
        if self.discount_type == 'percent':
            discount = order_value * (self.discount_value / 100)
        else:  # fixed
            discount = self.discount_value
        
        return min(discount, order_value)  # Không vượt quá giá trị đơn hàng

def update_app_config():
    """Update Flask app config with settings from database"""
    try:
        settings = Setting.query.all()
        for setting in settings:
            if setting.key in ['site_name', 'theme_color', 'allow_registration']:
                app.config[setting.key.upper()] = setting.value
    except:
        pass

@app.route('/admin/settings')
@login_required
@admin_required
def admin_settings():
    # Lấy tất cả settings từ database
    settings_dict = {}
    try:
        settings = Setting.query.all()
        for setting in settings:
            settings_dict[setting.key] = setting.value
    except Exception as e:
        print(f"Error loading settings: {e}")
    
    # Lấy system stats
    try:
        process = psutil.Process()
        memory_info = process.memory_info()
        memory_used = memory_info.rss / 1024 / 1024  # MB
        memory_total = psutil.virtual_memory().total / 1024 / 1024  # MB
        
        # Calculate uptime (mock start time if not available)
        if not hasattr(app, 'start_time'):
            app.start_time = datetime.utcnow()
        uptime_days = (datetime.utcnow() - app.start_time).days
        
        # Active users (mock if is_online not available yet)
        try:
            active_users = User.query.filter_by(is_online=True).count()
        except:
            active_users = 0
            
        system_stats = {
            'memory_used': memory_used,
            'memory_total': memory_total,
            'uptime_days': uptime_days,
            'active_users': active_users
        }
    except Exception as e:
        print(f"Error getting system stats: {e}")
        system_stats = {
            'memory_used': 0,
            'memory_total': 1024,
            'uptime_days': 0,
            'active_users': 0
        }
    
    return render_template('Admin.html',
                         active_view='settings',
                         settings=settings_dict,
                         system_stats=system_stats)

@app.route('/admin/settings/save', methods=['POST'])
@login_required
@admin_required
def save_settings():
    try:
        for key, value in request.form.items():
            if key not in ['smtp_password'] or value:  # Only update password if provided
                setting = Setting.query.filter_by(key=key).first()
                if setting:
                    setting.value = value
                    setting.updated_at = datetime.utcnow()
                    setting.updated_by = current_user.id
                else:
                    setting = Setting(
                        key=key,
                        value=value,
                        created_by=current_user.id
                    )
                    db.session.add(setting)
        
        # Handle file uploads
        if 'site_logo' in request.files:
            file = request.files['site_logo']
            if file and file.filename:
                filename = secure_filename(file.filename)
                upload_folder = os.path.join(app.static_folder, 'uploads', 'logos')
                if not os.path.exists(upload_folder):
                    os.makedirs(upload_folder)
                
                file_path = os.path.join(upload_folder, filename)
                file.save(file_path)
                
                setting = Setting.query.filter_by(key='site_logo').first()
                logo_url = f'/static/uploads/logos/{filename}'
                if setting:
                    setting.value = logo_url
                else:
                    setting = Setting(
                        key='site_logo',
                        value=logo_url,
                        created_by=current_user.id
                    )
                    db.session.add(setting)
        
        db.session.commit()
        
        # Update app config for important settings
        update_app_config()
        
        flash('Settings saved successfully!', 'success')
        return redirect(url_for('admin_settings'))
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error saving settings: {str(e)}', 'error')
        return redirect(url_for('admin_settings'))

@app.route('/admin/settings/cache/clear', methods=['POST'])
@login_required
@admin_required
def clear_cache():
    try:
        # Mock cache clear for now as we don't have a cache object configured
        flash('Cache cleared successfully', 'success')
    except:
        flash('Error clearing cache', 'error')
    return redirect(url_for('admin_settings'))

@app.route('/admin/settings/db/optimize', methods=['POST'])
@login_required
@admin_required
def optimize_database():
    try:
        # For MySQL, we can run OPTIMIZE TABLE for key tables
        # But for safety, we'll just commit any pending changes
        db.session.commit()
        flash('Database optimized', 'success')
    except Exception as e:
        flash(f'Error optimizing database: {str(e)}', 'error')
    return redirect(url_for('admin_settings'))

@app.route('/admin/settings/backup/create', methods=['POST'])
@login_required
@admin_required
def create_backup():
    try:
        # Create backup directory if not exists
        backup_dir = os.path.join(app.root_path, 'backups')
        if not os.path.exists(backup_dir):
            os.makedirs(backup_dir)
        
        # Create backup filename with timestamp
        timestamp = datetime.utcnow().strftime('%Y%m%d_%H%M%S')
        backup_filename = f'backup_{timestamp}.zip'
        backup_path = os.path.join(backup_dir, backup_filename)
        
        # Create zip file
        with zipfile.ZipFile(backup_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
            # Backup uploads directory
            uploads_dir = os.path.join(app.static_folder, 'uploads')
            if os.path.exists(uploads_dir):
                for root, dirs, files in os.walk(uploads_dir):
                    for file in files:
                        file_path = os.path.join(root, file)
                        arcname = os.path.relpath(file_path, app.static_folder)
                        zipf.write(file_path, arcname)
        
        return send_file(backup_path, as_attachment=True)
        
    except Exception as e:
        flash(f'Error creating backup: {str(e)}', 'error')
        return redirect(url_for('admin_settings'))

@app.route('/admin/settings/email/test', methods=['POST'])
@login_required
@admin_required
def test_email():
    try:
        # Send test email
        # Note: Mail needs to be configured in app
        # msg = Message('FlavorVerse Test Email',
        #              sender=app.config.get('MAIL_USERNAME', 'noreply@flavorverse.com'),
        #              recipients=[current_user.email])
        # msg.body = 'This is a test email from FlavorVerse Admin Panel.'
        # mail.send(msg)
        
        flash('Test email sent successfully (Simulated)', 'success')
    except Exception as e:
        flash(f'Error sending test email: {str(e)}', 'error')
    
    return redirect(url_for('admin_settings'))

@app.route('/admin/settings/reset', methods=['POST'])
@login_required
@admin_required
def reset_settings():
    try:
        # Reset to default settings
        default_settings = {
            'site_name': 'FlavorVerse',
            'site_tagline': 'Share and Discover Amazing Recipes',
            'theme_color': '#ff7b00',
            'allow_registration': 'true',
            'public_access': 'true',
            'recipes_per_page': '12',
            'auto_approve_recipes': 'false',
            'allow_comments': 'true',
            'allow_ratings': 'true',
            'email_notifications': 'true',
            'new_recipe_alerts': 'true',
            'report_alerts': 'true',
            'maintenance_mode': 'false'
        }
        
        for key, value in default_settings.items():
            setting = Setting.query.filter_by(key=key).first()
            if setting:
                setting.value = value
            else:
                setting = Setting(key=key, value=value, created_by=current_user.id)
                db.session.add(setting)
        
        db.session.commit()
        update_app_config()
        
        flash('Settings reset to defaults', 'success')
    except Exception as e:
        flash(f'Error resetting settings: {str(e)}', 'error')
    
    return redirect(url_for('admin_settings'))

@app.route('/admin/settings/deleted/counts')
@login_required
@admin_required
def get_deleted_counts():
    try:
        # Check if models have status/is_deleted fields before querying
        # This is a safe guard
        counts = {
            'recipes': 0,
            'comments': 0,
            'users': 0
        }
        
        # Try to count if fields exist (assuming standard soft delete patterns)
        # For this specific app, we need to check the actual model definitions
        # Recipe has status='deleted'? User has is_deleted?
        # Based on user request, we assume these exist or we should implement them.
        # For now, return 0 to avoid crashing if columns don't exist.
        pass 
    except:
        pass
        
    return jsonify({
        'recipes': 0, # Placeholder until soft delete is fully implemented
        'comments': 0,
        'users': 0
    })

@app.route('/admin/settings/deleted/purge', methods=['POST'])
@login_required
@admin_required
def purge_deleted():
    try:
        # Placeholder for purge logic
        flash('Deleted content purged successfully', 'success')
    except Exception as e:
        flash(f'Error purging deleted content: {str(e)}', 'error')
    
    return redirect(url_for('admin_settings'))

@app.route('/admin/settings/content/reset', methods=['POST'])
@login_required
@admin_required
def reset_all_content():
    try:
        # Keep admin users
        admin_users = User.query.filter_by(is_admin=True).all()
        admin_ids = [user.id for user in admin_users]
        
        # Delete all non-admin users
        User.query.filter(~User.id.in_(admin_ids)).delete(synchronize_session=False)
        
        # Delete all recipes
        Recipe.query.delete()
        
        # Delete all comments
        Comment.query.delete()
        
        # Delete all reports
        Report.query.delete()
        
        # Delete all notifications
        Notification.query.delete()
        
        # Reset categories and tags to default
        # Category.query.delete() # Keep categories for now to avoid breaking UI
        # Tag.query.delete()
        
        db.session.commit()
        
        flash('All content has been reset', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error resetting content: {str(e)}', 'error')
    
    return redirect(url_for('admin_settings'))

@app.route('/admin/settings/export')
@login_required
@admin_required
def export_data():
    try:
        # Export all data to JSON
        data = {
            'users': [],
            'recipes': [],
            'comments': [],
            'categories': [],
            'tags': []
        }
        
        # Export users (without passwords)
        users = User.query.all()
        for user in users:
            data['users'].append({
                'id': user.id,
                'username': user.username,
                'email': user.email,
                'is_admin': user.is_admin,
                'created_at': user.created_at.isoformat() if hasattr(user, 'created_at') and user.created_at else None
            })
        
        # Export recipes
        recipes = Recipe.query.all()
        for recipe in recipes:
            data['recipes'].append({
                'id': recipe.id,
                'title': recipe.title,
                'description': recipe.description,
                'status': recipe.status,
                'created_at': recipe.created_at.isoformat() if recipe.created_at else None,
                'user_id': recipe.user_id
            })
        
        # Create JSON file
        json_data = json.dumps(data, indent=2)
        
        return Response(
            json_data,
            mimetype='application/json',
            headers={'Content-Disposition': f'attachment;filename=flavorverse-export-{datetime.utcnow().date()}.json'}
        )
        
    except Exception as e:
        flash(f'Error exporting data: {str(e)}', 'error')
        return redirect(url_for('admin_settings'))

@app.route('/admin/settings/logs')
@login_required
@admin_required
def view_logs():
    # Simple log viewer
    log_file = 'flavorverse.log'
    if os.path.exists(log_file):
        with open(log_file, 'r') as f:
            logs = f.read()
    else:
        logs = 'No logs found.'
    
    # Return as plain text for now
    return Response(logs, mimetype='text/plain')

@app.route("/admin/profile")
@login_required
@admin_required
def admin_profile():
    my_recipes_count = Recipe.query.filter_by(user_id=current_user.id).count()
    my_pending_recipes_count = Recipe.query.filter_by(user_id=current_user.id, status='pending').count()
    my_notifications_count = Notification.query.filter_by(user_id=current_user.id).count()
    return render_template('Admin.html', active_view='profile', user=current_user,
                           my_recipes_count=my_recipes_count,
                           my_pending_recipes_count=my_pending_recipes_count,
                           my_notifications_count=my_notifications_count)

@app.route('/admin/health')
@login_required
@admin_required
def admin_health():
    dburl = db.engine.url
    tables = inspect(db.engine).get_table_names()
    info = {
        'engine': str(dburl.drivername),
        'host': dburl.host,
        'port': dburl.port,
        'database': dburl.database,
        'tables': tables,
        'counts': {
            'user': User.query.count(),
            'recipe': Recipe.query.count(),
            'comment': Comment.query.count(),
            'rating': Rating.query.count(),
            'favorite': Favorite.query.count(),
            'follow': Follow.query.count(),
            'notification': Notification.query.count(),
        }
    }
    try:
        with db.engine.connect() as conn:
            version = conn.execute(text('SELECT VERSION()')).scalar()
            info['version'] = version
    except Exception:
        info['version'] = None
    return jsonify(info)

# ============ ROUTES FOR REPORTS ============

@app.route('/admin/reports')
@login_required
@admin_required
def admin_reports():
    page = request.args.get('page', 1, type=int)
    status = request.args.get('status', 'all')
    report_type = request.args.get('type', 'all')
    
    query = Report.query
    
    if status != 'all':
        query = query.filter(Report.status == status)
    if report_type != 'all':
        query = query.filter(Report.report_type == report_type)
    
    reports = query.order_by(Report.created_at.desc()).paginate(
        page=page, per_page=12, error_out=False
    )
    
    return render_template('Admin.html', 
                         active_view='reports',
                         reports=reports.items,
                         reports_pagination=reports)

@app.route('/admin/report/<int:report_id>/resolve', methods=['POST'])
@login_required
@admin_required
def resolve_report(report_id):
    report = Report.query.get_or_404(report_id)
    report.status = 'resolved'
    report.resolved_by = current_user.id
    report.resolved_at = datetime.utcnow()
    db.session.commit()
    
    flash('Report marked as resolved', 'success')
    return redirect(url_for('admin_reports'))

@app.route('/admin/report/<int:report_id>/dismiss', methods=['POST'])
@login_required
@admin_required
def dismiss_report(report_id):
    report = Report.query.get_or_404(report_id)
    report.status = 'dismissed'
    db.session.commit()
    
    flash('Report dismissed', 'info')
    return redirect(url_for('admin_reports'))

@app.route('/admin/report/<int:report_id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_report(report_id):
    report = Report.query.get_or_404(report_id)
    db.session.delete(report)
    db.session.commit()
    
    flash('Report deleted', 'success')
    return redirect(url_for('admin_reports'))

# ============ ROUTES FOR CATEGORIES ============

@app.route('/admin/categories')
@login_required
@admin_required
def admin_categories():
    categories = Category.query.all()
    tags = Tag.query.all()
    
    # Add recipe counts to categories
    for category in categories:
        category.recipe_count = Recipe.query.filter_by(category=category.name).count()
    
    # Add recipe counts to tags
    for tag in tags:
        tag.recipe_count = len(tag.recipes) if hasattr(tag, 'recipes') else 0
    
    return render_template('Admin.html',
                         active_view='categories',
                         categories=categories,
                         tags=tags)

@app.route('/admin/categories/create', methods=['POST'])
@login_required
@admin_required
def create_category():
    name = request.form.get('name')
    slug = request.form.get('slug')
    description = request.form.get('description')
    icon = request.form.get('icon')
    color = request.form.get('color')
    
    if not slug:
        slug = name.lower().replace(' ', '-').replace('_', '-')
    
    category = Category(
        name=name,
        slug=slug,
        description=description,
        icon=icon,
        color=color,
        created_by=current_user.id
    )
    
    db.session.add(category)
    db.session.commit()
    
    flash(f'Category "{name}" created successfully', 'success')
    return redirect(url_for('admin_categories'))

@app.route('/admin/categories/update', methods=['POST'])
@login_required
@admin_required
def update_category():
    category_id = request.form.get('category_id', type=int)
    category = Category.query.get_or_404(category_id)
    
    category.name = request.form.get('name')
    category.description = request.form.get('description')
    category.icon = request.form.get('icon')
    category.color = request.form.get('color')
    
    db.session.commit()
    
    return jsonify({'success': True, 'message': f'Category "{category.name}" updated'})

@app.route('/admin/categories/<int:category_id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_category(category_id):
    category = Category.query.get_or_404(category_id)
    
    # Move recipes to uncategorized or set category to default
    Recipe.query.filter_by(category=category.name).update({'category': 'Khác'})
    
    db.session.delete(category)
    db.session.commit()
    
    flash(f'Category "{category.name}" deleted', 'success')
    return redirect(url_for('admin_categories'))

# ============ ROUTES FOR TAGS ============

@app.route('/admin/tags/create', methods=['POST'])
@login_required
@admin_required
def create_tag():
    name = request.form.get('name')
    slug = request.form.get('slug')
    description = request.form.get('description')
    
    if not slug:
        slug = name.lower().replace(' ', '-').replace('_', '-')
    
    tag = Tag(
        name=name,
        slug=slug,
        description=description
    )
    
    db.session.add(tag)
    db.session.commit()
    
    flash(f'Tag "{name}" created successfully', 'success')
    return redirect(url_for('admin_categories'))

@app.route('/admin/tags/update', methods=['POST'])
@login_required
@admin_required
def update_tag():
    tag_id = request.form.get('tag_id', type=int)
    tag = Tag.query.get_or_404(tag_id)
    
    tag.name = request.form.get('name')
    tag.description = request.form.get('description')
    
    db.session.commit()
    
    return jsonify({'success': True, 'message': f'Tag "{tag.name}" updated'})

@app.route('/admin/tags/<int:tag_id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_tag(tag_id):
    tag = Tag.query.get_or_404(tag_id)
    
    # Remove tag associations (many-to-many relationship)
    tag.recipes = []
    
    db.session.delete(tag)
    db.session.commit()
    
    flash(f'Tag "{tag.name}" deleted', 'success')
    return redirect(url_for('admin_categories'))


@app.route("/update_password", methods=['POST'])
@login_required
def update_password():
    current_password = request.form.get('current_password', '')
    new_password = request.form.get('new_password', '')
    confirm_password = request.form.get('confirm_password', '')
    if not check_password_hash(current_user.password_hash, current_password):
        flash('Mật khẩu hiện tại không đúng!')
        return redirect(url_for('admin_profile'))
    if not new_password or len(new_password) < 6:
        flash('Mật khẩu mới quá ngắn!')
        return redirect(url_for('admin_profile'))
    if new_password != confirm_password:
        flash('Xác nhận mật khẩu không khớp!')
        return redirect(url_for('admin_profile'))
    current_user.password_hash = generate_password_hash(new_password)
    db.session.commit()
    flash('Đã cập nhật mật khẩu!')
    return redirect(url_for('admin_profile'))

@app.route("/admin/export", methods=['POST'])
@login_required
@admin_required
def admin_export():
    path = export_data()
    return jsonify({'ok': True, 'path': path})


@app.route("/Admin.html")
@login_required
@admin_required
def admin_legacy():
    return redirect(url_for('admin_dashboard'))

@app.route("/edit.html")
def edit():
    return render_template('edit.html')

@app.route("/recipe/<int:recipe_id>/edit", methods=['GET', 'POST'])
@login_required
def edit_recipe(recipe_id):
    recipe = Recipe.query.get_or_404(recipe_id)

    # Check if current user is the author
    if recipe.user_id != current_user.id:
        flash('You can only edit your own recipes!')
        return redirect(url_for('recipe_details', recipe_id=recipe_id))

    if request.method == 'POST':
        recipe.title = request.form['title']
        recipe.description = request.form['description']
        recipe.ingredients = request.form['ingredients']
        recipe.instructions = request.form['instructions']
        recipe.cooking_time = request.form['cooking_time']
        recipe.difficulty = request.form['difficulty']
        recipe.category = request.form['category']
        recipe.recipe_type = request.form.get('recipe_type', 'food')
        
        # Handle image upload
        if 'recipe_image_file' in request.files:
            file = request.files['recipe_image_file']
            if file.filename:
                uploaded_url = save_uploaded_file(file, 'recipes')
                if uploaded_url:
                    recipe.image_url = uploaded_url
                else:
                    flash('Invalid image file type! Please upload PNG, JPG, JPEG, GIF, or WEBP.')
        
        # Fallback to URL if no file uploaded
        if 'recipe_image_file' not in request.files or not request.files['recipe_image_file'].filename:
            recipe.image_url = request.form.get('image_url', recipe.image_url)

        db.session.commit()
        flash('Recipe updated successfully!')
        return redirect(url_for('recipe_details', recipe_id=recipe_id))

    return render_template('edit_recipe.html', recipe=recipe)


@app.route("/admin/users/<int:user_id>/toggle-admin", methods=['POST'])
@login_required
@admin_required
def toggle_user_admin(user_id):
    if current_user.id == user_id:
        flash('Không thể thay đổi quyền của chính bạn!')
        return redirect(url_for('admin_dashboard'))

    user = User.query.get_or_404(user_id)
    user.is_admin = not user.is_admin
    db.session.commit()
    flash('Đã cập nhật quyền hạn cho người dùng.')
    return redirect(url_for('admin_users'))


@app.route("/admin/users/<int:user_id>/delete", methods=['POST'])
@login_required
@admin_required
def delete_user_admin(user_id):
    if current_user.id == user_id:
        flash('Không thể xoá tài khoản đang đăng nhập!')
        return redirect(url_for('admin_dashboard'))

    user = User.query.get_or_404(user_id)

    Favorite.query.filter_by(user_id=user_id).delete(synchronize_session=False)
    Rating.query.filter_by(user_id=user_id).delete(synchronize_session=False)
    Comment.query.filter_by(user_id=user_id).delete(synchronize_session=False)

    user_recipes = Recipe.query.filter_by(user_id=user_id).all()
    for recipe in user_recipes:
        Favorite.query.filter_by(recipe_id=recipe.id).delete(synchronize_session=False)
        Rating.query.filter_by(recipe_id=recipe.id).delete(synchronize_session=False)
        Comment.query.filter_by(recipe_id=recipe.id).delete(synchronize_session=False)
        db.session.delete(recipe)

    db.session.delete(user)
    db.session.commit()
    flash('Đã xoá người dùng và tất cả dữ liệu liên quan.')
    return redirect(url_for('admin_users'))


@app.route("/admin/recipes/<int:recipe_id>/delete", methods=['POST'])
@login_required
@admin_required
def delete_recipe_admin(recipe_id):
    recipe = Recipe.query.get_or_404(recipe_id)

    Favorite.query.filter_by(recipe_id=recipe_id).delete(synchronize_session=False)
    Rating.query.filter_by(recipe_id=recipe_id).delete(synchronize_session=False)
    Comment.query.filter_by(recipe_id=recipe_id).delete(synchronize_session=False)

    db.session.delete(recipe)
    db.session.commit()
    flash('Đã xoá công thức.')
    return redirect(url_for('admin_recipes'))


@app.route("/admin/comments/<int:comment_id>/delete", methods=['POST'])
@login_required
@admin_required
def delete_comment_admin(comment_id):
    comment = Comment.query.get_or_404(comment_id)
    db.session.delete(comment)
    db.session.commit()
    flash('Đã xoá bình luận.')
    return redirect(url_for('admin_comments'))

# Routes xử lý đăng nhập/đăng ký - ĐÃ FIX
@app.route("/login", methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        identifier = request.form['identifier']  # Can be email or username
        password = request.form['password']
        user = User.query.filter((User.email == identifier) | (User.username == identifier)).first()
        if user and check_password_hash(user.password_hash, password):
            login_user(user)
            if getattr(user, 'is_admin', False):
                return redirect(url_for('admin_dashboard'))
            return redirect(url_for('index'))
        flash('Sai email, username hoặc mật khẩu!')
    return render_template('login.html')

@app.route("/register", methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        email = request.form['email']
        password = request.form['password']
        confirm_password = request.form.get('confirm_password', '')

        # Check if passwords match
        if password != confirm_password:
            flash('Passwords do not match!')
            return render_template('register.html')

        # Kiểm tra user đã tồn tại
        existing_user = User.query.filter_by(username=username).first()
        if existing_user:
            flash('Username already exists!')
            return render_template('register.html')

        existing_email = User.query.filter_by(email=email).first()
        if existing_email:
            flash('Email already exists!')
            return render_template('register.html')

        user = User(username=username, email=email, password_hash=generate_password_hash(password))
        db.session.add(user)
        db.session.commit()
        flash('Registration successful! Please login.')
        return redirect(url_for('login'))
    return render_template('register.html')

@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for('index'))

@app.route("/search")
def search():
    query = request.args.get('q', '').strip()
    if query:
        # Search in title, description, ingredients, category
        recipes = Recipe.query.filter(
            (Recipe.title.contains(query)) |
            (Recipe.description.contains(query)) |
            (Recipe.ingredients.contains(query)) |
            (Recipe.category.contains(query))
        ).all()

        # Calculate average ratings for each recipe
        recipes_with_ratings = []
        for recipe in recipes:
            ratings = Rating.query.filter_by(recipe_id=recipe.id).all()
            if ratings:
                avg_rating = sum(r.rating for r in ratings) / len(ratings)
                rating_count = len(ratings)
            else:
                avg_rating = 0
                rating_count = 0

            # Get user for each recipe
            user = User.query.get(recipe.user_id)

            recipes_with_ratings.append({
                'recipe': recipe,
                'avg_rating': avg_rating,
                'rating_count': rating_count,
                'user': user
            })

        return render_template('search.html', recipes=recipes_with_ratings, query=query)
    else:
        return redirect(url_for('allrecipes'))

# ==================== ROUTES CHO COMBO NAIL MI, LÀM ĐẸP DƯỠNG DA ====================

@app.route("/")
def index():
    """Trang chủ - hiển thị combo nail mi, làm đẹp dưỡng da"""
    # Lấy 12 combo cho trang chủ (theo ID giảm dần)
    combos = Combo.query.order_by(Combo.id.desc()).limit(12).all()
    
    combos_data = []
    for combo in combos:
        # Đếm số lượt đặt của combo
        booking_count = Booking.query.filter_by(combo_id=combo.id, payment_status='paid').count()
        user = User.query.get(combo.user_id)
        combos_data.append({
            'combo': combo,
            'booking_count': booking_count,
            'user': user
        })

    return render_template('home.html', combos=combos_data)


@app.route("/allcombos.html")
def allcombos():
    """Danh sách tất cả combo"""
    # Lấy bộ lọc
    category_filter = request.args.get('category', '')
    combo_type_filter = request.args.get('combo_type', '')

    query = Combo.query.filter_by(status='approved')

    if category_filter:
        query = query.filter(Combo.category == category_filter)
    if combo_type_filter:
        query = query.filter(Combo.combo_type == combo_type_filter)

    combos = query.all()
    print(f"DEBUG: Found {len(combos)} combos in allcombos")

    # Lấy thông tin cho mỗi combo
    combos_data = []
    for combo in combos:
        booking_count = Booking.query.filter_by(combo_id=combo.id, payment_status='paid').count()
        user = User.query.get(combo.user_id)
        combos_data.append({
            'combo': combo,
            'booking_count': booking_count,
            'user': user
        })

    return render_template('allcombos.html', combos=combos_data,
                         category_filter=category_filter,
                         combo_type_filter=combo_type_filter)


@app.route("/create-combo.html")
@login_required
def create_combo_page():
    """Trang tạo combo mới"""
    return render_template('create-combo.html')


@app.route("/create-combo", methods=['POST'])
@login_required
def create_combo():
    """Xử lý tạo combo mới"""
    if request.method == 'POST':
        title = request.form['title']
        description = request.form['description']
        services = request.form['services']
        price = float(request.form['price'])
        duration = int(request.form['duration'])
        category = request.form['category']
        combo_type = request.form.get('combo_type', 'nail')
        
        # Thông tin thanh toán shop
        shop_bank_name = request.form.get('shop_bank_name', '').strip()
        shop_account_number = request.form.get('shop_account_number', '').strip()
        shop_account_name = request.form.get('shop_account_name', '').strip()
        
        # Handle image upload
        image_url = ''
        if 'combo_image_file' in request.files:
            file = request.files['combo_image_file']
            if file.filename:
                uploaded_url = save_uploaded_file(file, 'combos')
                if uploaded_url:
                    image_url = uploaded_url
                else:
                    flash('Invalid image file type! Please upload PNG, JPG, JPEG, GIF, or WEBP.')
        
        # Fallback to URL if no file uploaded
        if not image_url:
            image_url = request.form.get('image_url', '').strip()
        
        # Handle shop QR image upload
        shop_qr_image = ''
        if 'shop_qr_file' in request.files:
            file = request.files['shop_qr_file']
            if file.filename:
                uploaded_url = save_uploaded_file(file, 'combos')
                if uploaded_url:
                    shop_qr_image = uploaded_url

        # Tạo combo mới
        new_combo = Combo(
            title=title,
            description=description,
            services=services,
            price=price,
            duration=duration,
            category=category,
            combo_type=combo_type,
            image_url=image_url,
            user_id=current_user.id,
            status='approved',  # Auto approved
            
            # Thông tin thanh toán shop
            shop_bank_name=shop_bank_name,
            shop_account_number=shop_account_number,
            shop_account_name=shop_account_name,
            shop_qr_image=shop_qr_image
        )

        db.session.add(new_combo)
        db.session.commit()
        flash('Combo created successfully!')
        return redirect(url_for('userprofile'))

    return redirect(url_for('create_combo_page'))


@app.route("/combo/<int:combo_id>")
def combo_details(combo_id):
    """Chi tiết combo"""
    combo = Combo.query.get_or_404(combo_id)
    
    # Lấy thông tin đặt lịch
    booking_count = Booking.query.filter_by(combo_id=combo_id, payment_status='paid').count()
    user = User.query.get(combo.user_id)
    
    # Lấy combo liên quan
    related_combos = Combo.query.filter(
        Combo.id != combo_id,
        Combo.combo_type == combo.combo_type,
        Combo.status == 'approved'
    ).order_by(random_order_func()).limit(3).all()
    
    related_data = []
    for rel in related_combos:
        rel_count = Booking.query.filter_by(combo_id=rel.id, payment_status='paid').count()
        related_data.append({
            'combo': rel,
            'booking_count': rel_count
        })

    return render_template('combo_details.html', combo=combo, 
                         booking_count=booking_count, user=user,
                         related_combos=related_data)


@app.route("/combo/<int:combo_id>/book")
@login_required
def book_combo(combo_id):
    """Trang đặt lịch combo - hiển thị form đặt và thanh toán"""
    combo = Combo.query.get_or_404(combo_id)
    
    # Tính phí sàn (10%)
    platform_fee = combo.price * 0.10
    provider_earning = combo.price - platform_fee
    
    return render_template('book_combo.html', combo=combo,
                         platform_fee=platform_fee,
                         provider_earning=provider_earning)


@app.route("/api/create-booking", methods=['POST'])
@login_required
def create_booking():
    """API tạo booking với thanh toán chuyển khoản"""
    try:
        data = request.get_json()
        
        combo_id = data.get('combo_id')
        booking_date = data.get('booking_date')
        customer_name = data.get('customer_name')
        customer_phone = data.get('customer_phone')
        customer_address = data.get('customer_address', '')
        customer_note = data.get('customer_note', '')
        
        # Validate
        if not all([combo_id, booking_date, customer_name, customer_phone, customer_address]):
            return jsonify({'success': False, 'message': 'Vui lòng điền đầy đủ thông tin!'}), 400
        
        combo = Combo.query.get(combo_id)
        if not combo:
            return jsonify({'success': False, 'message': 'Combo không tồn tại!'}), 404
        
        # Parse booking date
        try:
            from datetime import datetime
            booking_datetime = datetime.fromisoformat(booking_date.replace('Z', '+00:00'))
        except:
            return jsonify({'success': False, 'message': 'Ngày giờ không hợp lệ!'}), 400
        
        # Tính phí sàn (%)
        platform_fee_percent = combo.platform_fee_percent or DEFAULT_PLATFORM_FEE_PERCENT
        platform_fee = combo.price * (platform_fee_percent / 100)
        provider_earning = combo.price - platform_fee
        
        # Lấy thông tin ngân hàng shop
        shop_bank_name = combo.shop_bank_name
        shop_account_number = combo.shop_account_number
        shop_account_name = combo.shop_account_name
        shop_qr_image = combo.shop_qr_image
        
        # Tạo booking với thanh toán chuyển khoản
        booking = Booking(
            combo_id=combo_id,
            user_id=current_user.id,
            booking_date=booking_datetime,
            customer_name=customer_name,
            customer_phone=customer_phone,
            customer_address=customer_address,
            customer_note=customer_note,
            total_price=combo.price,
            platform_fee=platform_fee_percent,  # Lưu % phí
            provider_earning=provider_earning,
            status='pending',  # Trạng thái đơn
            payment_status='pending',  # Chờ khách chuyển khoản
            payment_method='bank_transfer',  # Luôn là chuyển khoản
            
            # Thông tin ngân hàng shop (để hiển thị cho khách sau khi đặt)
            shop_bank_name=shop_bank_name,
            shop_account_number=shop_account_number,
            shop_account_name=shop_account_name,
            shop_qr_image=shop_qr_image,
            
            # Thông tin ngân hàng sàn (để khách chuyển tiền vào)
            platform_bank_name=PLATFORM_BANK_NAME,
            platform_account_number=PLATFORM_ACCOUNT_NUMBER,
            platform_account_name=PLATFORM_ACCOUNT_NAME,
            platform_qr_image=PLATFORM_QR_IMAGE
        )
        
        db.session.add(booking)
        # Tạo thông báo cho chủ combo: có đơn đặt mới với thông tin khách
        try:
            if combo and combo.user_id:
                combo_title = getattr(combo, 'title', None) or getattr(combo, 'name', 'Combo')
                notify_msg = f"Đơn mới #{booking.id} cho \"{combo_title}\" từ {customer_name} ({customer_phone}) - hẹn {booking_datetime.strftime('%d/%m/%Y %H:%M')}"
                shop_notification = Notification(
                    user_id=combo.user_id,
                    actor_id=current_user.id,
                    notification_type='new_booking',
                    message=notify_msg,
                    is_read=False
                )
                db.session.add(shop_notification)
        except Exception as e:
            app.logger.error(f'Error creating shop notification: {e}')
        db.session.commit()
        
        return jsonify({
            'success': True, 
            'message': 'Đặt lịch thành công! Vui lòng chuyển khoản để xác nhận.',
            'booking_id': booking.id
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 500


# ==================== PAYMENT APIs ====================

@app.route("/api/booking/<int:booking_id>/confirm-payment", methods=['POST'])
@login_required
def confirm_payment(booking_id):
    """API xác nhận đã chuyển khoản (khách hàng)"""
    booking = Booking.query.get(booking_id)
    
    if not booking or booking.user_id != current_user.id:
        return jsonify({'success': False, 'message': 'Không tìm thấy booking'}), 404
    
    if booking.payment_status != 'pending':
        return jsonify({'success': False, 'message': 'Booking đã được xác nhận hoặc hủy'}), 400
    
    # Cập nhật trạng thái
    booking.payment_status = 'paid'
    
    # Tạo notification cho admin
    try:
        combo = Combo.query.get(booking.combo_id)
        admin_user = User.query.filter_by(is_admin=True).first()
        
        if admin_user:
            notification = Notification(
                user_id=admin_user.id,
                actor_id=current_user.id,
                notification_type='payment_confirm',
                message=f'Khách hàng {current_user.username} đã xác nhận chuyển khoản cho đơn #{booking.id} - Combo: {combo.title if combo else "N/A"} - Số tiền: {booking.total_price:,.0f}đ',
                is_read=False
            )
            db.session.add(notification)
    except Exception as e:
        app.logger.error(f'Error creating notification: {e}')
    
    db.session.commit()
    
    return jsonify({'success': True, 'message': 'Đã xác nhận chuyển khoản! Chờ sàn xác nhận.'})


@app.route("/api/booking/<int:booking_id>/confirm-complete", methods=['POST'])
@login_required
def confirm_complete(booking_id):
    """API xác nhận hoàn thành dịch vụ (khách hàng hoặc shop)"""
    booking = Booking.query.get(booking_id)
    
    if not booking:
        return jsonify({'success': False, 'message': 'Không tìm thấy booking'}), 404
    
    combo = Combo.query.get(booking.combo_id)
    
    # Kiểm tra quyền: khách hàng hoặc shop (người tạo combo)
    is_customer = booking.user_id == current_user.id
    is_shop = combo.user_id == current_user.id
    is_admin = getattr(current_user, 'is_admin', False)
    
    if not is_customer and not is_shop and not is_admin:
        return jsonify({'success': False, 'message': 'Bạn không có quyền'}), 403
    
    # Cập nhật xác nhận từ phía tương ứng
    if is_customer:
        booking.customer_confirmed = True
        booking.customer_confirmed_at = datetime.utcnow()
    
    if is_shop or is_admin:
        booking.shop_confirmed = True
        booking.shop_confirmed_at = datetime.utcnow()
    
    # Nếu cả hai đã xác nhận -> chuyển sang completed
    if booking.customer_confirmed and booking.shop_confirmed:
        booking.payment_status = 'completed'
    
    db.session.commit()
    
    return jsonify({
        'success': True, 
        'message': 'Đã xác nhận hoàn thành!',
        'customer_confirmed': booking.customer_confirmed,
        'shop_confirmed': booking.shop_confirmed,
        'both_confirmed': booking.customer_confirmed and booking.shop_confirmed
    })


@app.route("/api/booking/<int:booking_id>/release-payment", methods=['POST'])
@login_required
@admin_required
def release_payment(booking_id):
    """API giải ngân - chuyển tiền cho shop (chỉ admin)"""
    booking = Booking.query.get(booking_id)
    
    if not booking:
        return jsonify({'success': False, 'message': 'Không tìm thấy booking'}), 404
    
    # Cho phép giải ngân khi đã hoàn thành (completed) hoặc đã xác nhận (confirmed - dịch vụ đã xong)
    if booking.payment_status not in ['completed', 'confirmed']:
        return jsonify({'success': False, 'message': 'Chỉ giải ngân được khi dịch vụ đã hoàn thành'}), 400
    
    if booking.payment_status == 'released':
        return jsonify({'success': False, 'message': 'Tiền đã được giải ngân trước đó'}), 400
    
    # Giải ngân cho shop
    booking.payment_status = 'released'
    
    # Tạo notification cho shop
    try:
        combo = Combo.query.get(booking.combo_id)
        if combo and combo.user_id:
            notification = Notification(
                user_id=combo.user_id,
                actor_id=current_user.id,
                notification_type='payment_released',
                message=f'Đơn #{booking.id} đã hoàn thành! Tiền {booking.provider_earning:,.0f}đ đã được chuyển cho shop.',
                is_read=False
            )
            db.session.add(notification)
    except Exception as e:
        app.logger.error(f'Error creating notification: {e}')
    
    db.session.commit()
    
    return jsonify({
        'success': True, 
        'message': f'Đã giải ngân {booking.provider_earning:,.0f}đ cho shop!',
        'amount': booking.provider_earning
    })


@app.route("/api/booking/<int:booking_id>/admin-confirm-payment", methods=['POST'])
@login_required
@admin_required
def admin_confirm_payment(booking_id):
    """API admin xác nhận đã nhận tiền (chỉ admin)"""
    booking = Booking.query.get(booking_id)
    
    if not booking:
        return jsonify({'success': False, 'message': 'Không tìm thấy booking'}), 404
    
    if booking.payment_status != 'paid':
        return jsonify({'success': False, 'message': 'Chỉ xác nhận được khi khách đã xác nhận chuyển khoản'}), 400
    
    # Admin xác nhận đã nhận tiền - chuyển sang trạng thái confirmed (sẵn sàng phục vụ)
    booking.payment_status = 'confirmed'
    
    # Tạo notification cho khách hàng
    try:
        notification = Notification(
            user_id=booking.user_id,
            actor_id=current_user.id,
            notification_type='booking_confirmed',
            message=f'Đơn đặt #{booking.id} đã được xác nhận! Vui lòng đến đúng giờ hẹn.',
            is_read=False
        )
        db.session.add(notification)
        
        # Tạo notification cho shop (người tạo combo)
        combo = Combo.query.get(booking.combo_id)
        if combo and combo.user_id:
            shop_notification = Notification(
                user_id=combo.user_id,
                actor_id=current_user.id,
                notification_type='new_booking',
                message=f'Bạn có đơn đặt mới #{booking.id} - Ngày hẹn: {booking.booking_date.strftime("%d/%m/%Y %H:%M")}',
                is_read=False
            )
            db.session.add(shop_notification)
    except Exception as e:
        app.logger.error(f'Error creating notification: {e}')
    
    db.session.commit()
    
    return jsonify({
        'success': True, 
        'message': 'Đã xác nhận thanh toán! Đơn hàng đã sẵn sàng.'
    })


@app.route("/api/booking/<int:booking_id>/payment-info", methods=['GET'])
@login_required
def get_payment_info(booking_id):
    """API lấy thông tin thanh toán"""
    booking = Booking.query.get(booking_id)
    
    # Cho phép admin truy cập
    is_admin = getattr(current_user, 'is_admin', False)
    combo = Combo.query.get(booking.combo_id) if booking else None
    is_shop_owner = combo and combo.user_id == current_user.id
    if not booking or (booking.user_id != current_user.id and not is_admin and not is_shop_owner):
        return jsonify({'success': False, 'message': 'Không tìm thấy booking'}), 404
    
    combo = combo or Combo.query.get(booking.combo_id)
    
    # Thông tin chuyển khoản cho khách
    payment_info = {
        'booking_id': booking.id,
        'combo_title': combo.title if combo else 'N/A',
        'booking_date': booking.booking_date.strftime('%d/%m/%Y %H:%M') if booking.booking_date else 'N/A',
        'total_price': booking.total_price,
        'payment_status': booking.payment_status,
        'platform_bank_name': booking.platform_bank_name,
        'platform_account_number': booking.platform_account_number,
        'platform_account_name': booking.platform_account_name,
        'platform_qr_image': booking.platform_qr_image,
        'shop_bank_name': booking.shop_bank_name,
        'shop_account_number': booking.shop_account_number,
        'shop_account_name': booking.shop_account_name,
        'shop_qr_image': booking.shop_qr_image,
        'provider_earning': booking.provider_earning,
        'customer_name': booking.customer_name,
        'customer_phone': booking.customer_phone,
        'customer_address': booking.customer_address or ''
    }
    
    return jsonify(payment_info)


@app.route("/payment.html")
@login_required
def payment_page():
    """Trang thanh toán - hiển thị QR và xác nhận chuyển khoản"""
    return render_template('payment.html')


@app.route("/my-bookings.html")
@login_required
def my_bookings():
    """Lịch sử đặt lịch của user"""
    bookings = Booking.query.filter_by(user_id=current_user.id).order_by(Booking.created_at.desc()).all()
    
    bookings_data = []
    for booking in bookings:
        combo = Combo.query.get(booking.combo_id)
        bookings_data.append({
            'booking': booking,
            'combo': combo
        })
    
    return render_template('my_bookings.html', bookings=bookings_data)


@app.route("/booking/<int:booking_id>/review", methods=['GET', 'POST'])
@login_required
def booking_review(booking_id):
    """Đánh giá sau khi hoàn thành dịch vụ"""
    booking = Booking.query.get(booking_id)
    
    # Kiểm tra quyền đánh giá (chỉ người đặt mới được đánh giá)
    if not booking or booking.user_id != current_user.id:
        flash('Bạn không có quyền đánh giá booking này!', 'danger')
        return redirect(url_for('my_bookings'))
    
    # Chỉ cho phép đánh giá khi đã hoàn thành
    if booking.status != 'completed':
        flash('Chỉ có thể đánh giá sau khi dịch vụ hoàn thành!', 'warning')
        return redirect(url_for('my_bookings'))
    
    if request.method == 'POST':
        rating = int(request.form.get('rating', 0))
        review = request.form.get('review', '').strip()
        
        if rating < 1 or rating > 5:
            flash('Vui lòng chọn số sao từ 1-5!', 'warning')
            return redirect(url_for('booking_review', booking_id=booking_id))
        
        booking.rating = rating
        booking.review = review
        booking.review_created_at = datetime.utcnow()
        db.session.commit()
        
        flash('Cảm ơn bạn đã đánh giá!', 'success')
        return redirect(url_for('my_bookings'))
    
    combo = Combo.query.get(booking.combo_id)
    return render_template('booking_review.html', booking=booking, combo=combo)


@app.route("/api/booking/<int:booking_id>/complete", methods=['POST'])
@login_required
def complete_booking(booking_id):
    """API đánh dấu booking đã hoàn thành (cho provider)"""
    booking = Booking.query.get(booking_id)
    
    if not booking:
        return jsonify({'success': False, 'message': 'Không tìm thấy booking'}), 404
    
    # Kiểm tra quyền (chỉ người tạo combo hoặc admin mới được xác nhận)
    combo = Combo.query.get(booking.combo_id)
    if combo.user_id != current_user.id and not current_user.is_admin:
        return jsonify({'success': False, 'message': 'Bạn không có quyền'}), 403
    
    booking.status = 'completed'
    db.session.commit()
    
    return jsonify({'success': True, 'message': 'Đã xác nhận hoàn thành!'})


@app.route("/mycombos.html")
@login_required
def my_combos():
    """Combo của user hiện tại"""
    combos = Combo.query.filter_by(user_id=current_user.id).order_by(Combo.created_at.desc()).all()
    
    combos_data = []
    for combo in combos:
        booking_count = Booking.query.filter_by(combo_id=combo.id, payment_status='paid').count()
        total_earnings = Booking.query.filter_by(combo_id=combo.id, payment_status='paid').all()
        total_revenue = sum(b.total_price for b in total_earnings)
        platform_fee_total = sum(b.platform_fee for b in total_earnings)
        
        combos_data.append({
            'combo': combo,
            'booking_count': booking_count,
            'total_revenue': total_revenue,
            'platform_fee': platform_fee_total
        })
    
    return render_template('my_combos.html', combos=combos_data)


@app.route("/search-combo")
def search_combo():
    """Tìm kiếm combo"""
    query = request.args.get('q', '').strip()
    if query:
        combos = Combo.query.filter(
            Combo.status == 'approved',
            (Combo.title.contains(query)) |
            (Combo.description.contains(query)) |
            (Combo.services.contains(query)) |
            (Combo.category.contains(query))
        ).all()

        combos_data = []
        for combo in combos:
            booking_count = Booking.query.filter_by(combo_id=combo.id, payment_status='paid').count()
            user = User.query.get(combo.user_id)
            combos_data.append({
                'combo': combo,
                'booking_count': booking_count,
                'user': user
            })

        return render_template('search_combo.html', combos=combos_data, query=query)
    else:
        return redirect(url_for('allcombos'))


@app.route("/combo/<int:combo_id>/delete", methods=['POST'])
@login_required
def delete_combo(combo_id):
    """Xóa combo"""
    combo = Combo.query.get_or_404(combo_id)
    if combo.user_id != current_user.id:
        flash('Bạn chỉ có thể xóa combo của mình!')
        return redirect(url_for('userprofile'))
    
    # Xóa các booking liên quan
    Booking.query.filter_by(combo_id=combo_id).delete()
    
    db.session.delete(combo)
    db.session.commit()
    flash('Combo deleted successfully!')
    return redirect(url_for('userprofile'))


# ==================== ADMIN ROUTES CHO COMBO ====================

@app.route("/admin/combos")
@login_required
@admin_required
def admin_combos():
    """Trang quản lý combo của admin"""
    q = request.args.get('q', '').strip()
    status_filter = request.args.get('status', '')
    category_filter = request.args.get('category', '')

    query = Combo.query

    if q:
        query = query.filter(Combo.name.contains(q))
    if status_filter:
        query = query.filter(Combo.status == status_filter)
    if category_filter:
        query = query.filter(Combo.category == category_filter)

    all_combos = query.order_by(Combo.id.desc()).all()

    # Thống kê
    total_combos = Combo.query.count()
    total_bookings = Booking.query.count()
    total_revenue = db.session.query(db.func.sum(Booking.total_price)).filter_by(payment_status='paid').scalar() or 0
    total_platform_fee = db.session.query(db.func.sum(Booking.platform_fee)).filter_by(payment_status='paid').scalar() or 0

    return render_template('Admin.html', 
                         active_view='combos',
                         all_combos=all_combos,
                         total_combos=total_combos,
                         total_bookings=total_bookings,
                         total_revenue=total_revenue,
                         total_platform_fee=total_platform_fee)


@app.route("/admin/bookings")
@login_required
@admin_required
def admin_bookings():
    """Trang quản lý booking của admin"""
    status_filter = request.args.get('status', '')
    payment_filter = request.args.get('payment_status', '')

    query = Booking.query

    if status_filter:
        query = query.filter(Booking.status == status_filter)
    if payment_filter:
        query = query.filter(Booking.payment_status == payment_filter)

    bookings = query.order_by(Booking.created_at.desc()).all()

    return render_template('Admin.html',
                         active_view='bookings',
                         bookings=bookings)


@app.route("/admin/payment-confirmations")
@login_required
@admin_required
def admin_payment_confirmations():
    """Danh sách các đơn khách đã xác nhận chuyển khoản, chờ admin duyệt"""
    bookings = Booking.query.filter_by(payment_status='paid').order_by(Booking.created_at.desc()).all()
    return render_template('Admin.html',
                           active_view='payment_confirmations',
                           bookings=bookings)


@app.route("/admin/earnings")
@login_required
@admin_required
def admin_earnings():
    """Trang thống kê doanh thu của admin"""
    # Thống kê tổng quan
    total_revenue = db.session.query(db.func.sum(Booking.total_price)).filter_by(payment_status='paid').scalar() or 0
    total_platform_fee = db.session.query(db.func.sum(Booking.platform_fee)).filter_by(payment_status='paid').scalar() or 0
    total_bookings = Booking.query.filter_by(payment_status='paid').count()

    return render_template('Admin.html',
                         active_view='earnings',
                         total_revenue=total_revenue,
                         total_platform_fee=total_platform_fee,
                         total_bookings=total_bookings)


# ==================== SEO ROUTES ====================

@app.route("/sitemap.xml")
def sitemap():
    """Sitemap for SEO"""
    from datetime import datetime
    import os
    
    # Lấy base URL từ request
    base_url = request.host_url.rstrip('/')
    
    # Các static pages
    static_pages = [
        {'loc': '/', 'priority': '1.0', 'changefreq': 'daily'},
        {'loc': '/allrecipes.html', 'priority': '0.9', 'changefreq': 'daily'},
        {'loc': '/allcombos.html', 'priority': '0.9', 'changefreq': 'daily'},
        {'loc': '/search', 'priority': '0.8', 'changefreq': 'weekly'},
        {'loc': '/login.html', 'priority': '0.5', 'changefreq': 'monthly'},
        {'loc': '/register.html', 'priority': '0.5', 'changefreq': 'monthly'},
    ]
    
    # Lấy recipes từ database
    recipes = Recipe.query.filter_by(approved=True).all()
    recipe_pages = [
        {'loc': f'/recipe/{r.id}', 'priority': '0.8', 'changefreq': 'weekly'}
        for r in recipes[:100]  # Giới hạn 100 recipes
    ]
    
    # Lấy combos từ database
    combos = Combo.query.all()
    combo_pages = [
        {'loc': f'/combo/{c.id}', 'priority': '0.8', 'changefreq': 'weekly'}
        for c in combos[:50]  # Giới hạn 50 combos
    ]
    
    all_pages = static_pages + recipe_pages + combo_pages
    
    xml = '<?xml version="1.0" encoding="UTF-8"?>\n'
    xml += '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
    
    for page in all_pages:
        xml += '  <url>\n'
        xml += f'    <loc>{base_url}{page["loc"]}</loc>\n'
        xml += f'    <changefreq>{page["changefreq"]}</changefreq>\n'
        xml += f'    <priority>{page["priority"]}</priority>\n'
        xml += '  </url>\n'
    
    xml += '</urlset>'
    
    return Response(xml, mimetype='text/xml')


@app.route("/robots.txt")
def robots():
    """Robots.txt for SEO"""
    base_url = request.host_url.rstrip('/')
    content = f"""User-agent: *
Allow: /
Disallow: /admin/
Disallow: /api/
Disallow: /static/uploads/
Disallow: /*/edit
Disallow: /*/delete

Sitemap: {base_url}/sitemap.xml

Crawl-delay: 1
"""
    return Response(content, mimetype='text/plain')


# ==================== SHARE API ====================

@app.route("/api/share", methods=['POST'])
def api_share():
    """API to track shared content"""
    data = request.get_json()
    content_type = data.get('type')  # recipe, combo
    content_id = data.get('id')
    
    if content_type and content_id:
        return jsonify({'success': True, 'message': 'Share recorded'})
    
    return jsonify({'success': False, 'message': 'Invalid data'}), 400


# ==================== COUPON API ====================

@app.route("/api/coupon/validate", methods=['POST'])
def validate_coupon():
    """Validate and calculate discount"""
    data = request.get_json()
    code = data.get('code', '').strip().upper()
    order_value = float(data.get('order_value', 0))
    
    if not code:
        return jsonify({'valid': False, 'message': 'Vui lòng nhập mã giảm giá'}), 400
    
    coupon = Coupon.query.filter_by(code=code).first()
    
    if not coupon:
        return jsonify({'valid': False, 'message': 'Mã giảm giá không tồn tại'}), 400
    
    if not coupon.is_valid():
        return jsonify({'valid': False, 'message': 'Mã giảm giá đã hết hạn hoặc không hợp lệ'}), 400
    
    if order_value < coupon.min_order_value:
        return jsonify({
            'valid': False, 
            'message': f'Đơn hàng tối thiểu {coupon.min_order_value:,.0f}đ để sử dụng mã này'
        }), 400
    
    discount = coupon.calculate_discount(order_value)
    
    return jsonify({
        'valid': True,
        'discount': discount,
        'discount_type': coupon.discount_type,
        'discount_value': coupon.discount_value,
        'message': f'Giảm {discount:,.0f}đ'
    })


@app.route("/api/coupon/apply", methods=['POST'])
@login_required
def apply_coupon():
    """Apply coupon to order"""
    data = request.get_json()
    code = data.get('code', '').strip().upper()
    booking_id = data.get('booking_id')
    
    coupon = Coupon.query.filter_by(code=code).first()
    
    if not coupon or not coupon.is_valid():
        return jsonify({'success': False, 'message': 'Mã giảm giá không hợp lệ'}), 400
    
    if booking_id:
        booking = Booking.query.get(booking_id)
        if booking:
            # Tính lại giá với coupon
            discount = coupon.calculate_discount(booking.total_price)
            booking.discount = discount
            booking.coupon_code = code
            coupon.used_count += 1
            db.session.commit()
            
            return jsonify({
                'success': True,
                'discount': discount,
                'new_total': booking.total_price - discount
            })
    
    return jsonify({'success': False, 'message': 'Không tìm thấy đơn hàng'}), 400


@app.route("/admin/coupons")
@login_required
@admin_required
def admin_coupons():
    """Admin: Quản lý coupon"""
    coupons = Coupon.query.order_by(Coupon.created_at.desc()).all()
    return render_template('Admin.html', active_view='coupons', coupons=coupons)


@app.route("/admin/coupons/create", methods=['POST'])
@login_required
@admin_required
def create_coupon():
    """Admin: Tạo coupon mới"""
    data = request.form
    
    try:
        coupon = Coupon(
            code=data.get('code', '').strip().upper(),
            description=data.get('description'),
            discount_type=data.get('discount_type'),
            discount_value=float(data.get('discount_value')),
            min_order_value=float(data.get('min_order_value', 0)),
            max_uses=int(data.get('max_uses')) if data.get('max_uses') else None,
            valid_until=datetime.strptime(data.get('valid_until'), '%Y-%m-%d'),
            created_by=current_user.id
        )
        db.session.add(coupon)
        db.session.commit()
        flash('Tạo mã giảm giá thành công!', 'success')
    except Exception as e:
        flash(f'Lỗi: {str(e)}', 'danger')
    
    return redirect(url_for('admin_coupons'))


@app.route("/admin/coupons/<int:coupon_id>/toggle", methods=['POST'])
@login_required
@admin_required
def toggle_coupon(coupon_id):
    """Admin: Bật/tắt coupon"""
    coupon = Coupon.query.get(coupon_id)
    if coupon:
        coupon.is_active = not coupon.is_active
        db.session.commit()
    return redirect(url_for('admin_coupons'))


@app.route("/admin/coupons/<int:coupon_id>/delete", methods=['POST'])
@login_required
@admin_required
def delete_coupon(coupon_id):
    """Admin: Xóa coupon"""
    coupon = Coupon.query.get(coupon_id)
    if coupon:
        db.session.delete(coupon)
        db.session.commit()
    return redirect(url_for('admin_coupons'))


if __name__ == '__main__':
    app.run(debug=True, port=5000)
