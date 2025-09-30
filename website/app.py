from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, session, send_file, abort
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from datetime import datetime, timedelta
import os
import io
import torch
import torchaudio
from tqdm import tqdm
from underthesea import sent_tokenize
# from vinorm import TTSnorm  # Comment out since we're not using it
import sys
import base64
from sqlalchemy import func

# Add parent directory to Python path for TTS imports
parent_dir = os.path.dirname(os.path.dirname(__file__))
if parent_dir not in sys.path:
    sys.path.append(parent_dir)

from TTS.tts.configs.xtts_config import XttsConfig
from TTS.tts.models.xtts import Xtts
from tts_config import *

app = Flask(__name__)
app.config.update(
    SECRET_KEY='your-secret-key-here',
    SQLALCHEMY_DATABASE_URI='sqlite:///news_audio.db',
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    UPLOAD_FOLDER='static/uploads'
)

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

# TTS Model Setup
class TTSManager:
    def __init__(self):
        self.model = None
        self.gpt_cond_latent = None
        self.speaker_embedding = None
        self.device = DEVICE
        self.load_model()
    
    def load_model(self):
        try:
            config = XttsConfig()
            config.load_json(XTTS_CONFIG)
            self.model = Xtts.init_from_config(config)
            self.model.load_checkpoint(config,
                                     checkpoint_path=XTTS_CHECKPOINT,
                                     vocab_path=XTTS_VOCAB,
                                     use_deepspeed=False)
            self.model.to(self.device)
            
            # Generate speaker embeddings
            self.gpt_cond_latent, self.speaker_embedding = self.model.get_conditioning_latents(
                audio_path=SPEAKER_AUDIO,
                gpt_cond_len=self.model.config.gpt_cond_len,
                max_ref_length=self.model.config.max_ref_len,
                sound_norm_refs=self.model.config.sound_norm_refs,
            )
            print("TTS Model loaded successfully!")
        except Exception as e:
            print(f"Error loading TTS model: {e}")
    
    def preprocess_text(self, text, language="vi"):
        if language == "vi":
            # text = TTSnorm(text, unknown=False, lower=False, rule=True)  
            text = text.strip()  
        
        sentences = sent_tokenize(text)
        chunks = []
        chunk_i = ""
        len_chunk_i = 0
        
        for sentence in sentences:
            chunk_i += " " + sentence
            len_chunk_i += len(sentence.split())
            if len_chunk_i > 30:
                chunks.append(chunk_i.strip())
                chunk_i = ""
                len_chunk_i = 0
        
        if (len(chunks) > 0) and (len_chunk_i < 15):
            chunks[-1] += chunk_i
        else:
            chunks.append(chunk_i)
        
        return chunks
    
    def generate_audio(self, text, language="vi"):
        if not self.model:
            return None
        
        try:
            chunks = self.preprocess_text(text, language)
            wav_chunks = []
            
            for chunk in chunks:
                if chunk.strip() == "":
                    continue
                
                wav_chunk = self.model.inference(
                    text=chunk,
                    language=language,
                    gpt_cond_latent=self.gpt_cond_latent,
                    speaker_embedding=self.speaker_embedding,
                    length_penalty=1.0,
                    repetition_penalty=10.0,
                    top_k=10,
                    top_p=0.5,
                )
                wav_chunk["wav"] = torch.tensor(wav_chunk["wav"])
                wav_chunks.append(wav_chunk["wav"])
            
            if wav_chunks:
                out_wav = torch.cat(wav_chunks, dim=0).unsqueeze(0).cpu()
                return out_wav
            return None
        except Exception as e:
            print(f"Error generating audio: {e}")
            return None

# Initialize TTS Manager
tts_manager = TTSManager()

# Database Models
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(120), nullable=False)
    role = db.Column(db.String(20), default='user')  # user, writer, admin
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    comments = db.relationship('Comment', backref='author', lazy=True)
    articles = db.relationship('Article', back_populates="author")

class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    articles = db.relationship('Article', back_populates="category", lazy=True)

class Article(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    content = db.Column(db.Text, nullable=False)
    summary = db.Column(db.Text)
    image_url = db.Column(db.String(200))
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'), nullable=False)
    author_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    view_count = db.Column(db.Integer, default=0)
    listen_count = db.Column(db.Integer, default=0)
    
    author = db.relationship('User', back_populates="articles")
    comments = db.relationship('Comment', backref='article', lazy=True, cascade='all, delete-orphan')
    category = db.relationship('Category', back_populates="articles")

class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.Text, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    article_id = db.Column(db.Integer, db.ForeignKey('article.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_approved = db.Column(db.Boolean, default=True)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# Routes
@app.route('/')
def index():
    category_id = request.args.get('category', type=int)
    search = request.args.get('search', '')
    
    query = Article.query
    
    if category_id:
        query = query.filter_by(category_id=category_id)
    
    if search:
        query = query.filter(Article.title.contains(search) | Article.content.contains(search))
    
    articles = query.order_by(Article.created_at.desc()).all()
    categories = Category.query.all()
    
    return render_template('index.html', articles=articles, categories=categories, 
                         selected_category=category_id, search=search)

@app.route('/article/<int:id>')
def article_detail(id):
    article = Article.query.get_or_404(id)
    # Tăng view count
    article.view_count += 1
    db.session.commit()
    
    comments = Comment.query.filter_by(article_id=id, is_approved=True).order_by(Comment.created_at.desc()).all()
    
    return render_template('article_detail.html', article=article, comments=comments)

@app.route('/generate_audio/<int:article_id>')
def generate_audio(article_id):
    article = Article.query.get_or_404(article_id)
    
    # Tăng listen count
    article.listen_count += 1
    db.session.commit()
    
    # Generate audio
    audio_tensor = tts_manager.generate_audio(article.content)
    
    if audio_tensor is None:
        return jsonify({'error': 'Failed to generate audio'}), 500
    
    # Convert tensor to audio file
    audio_io = io.BytesIO()
    torchaudio.save(audio_io, audio_tensor, 24000, format='wav')
    audio_io.seek(0)
    
    # Convert to base64 for streaming
    audio_data = base64.b64encode(audio_io.read()).decode()
    
    return jsonify({
        'audio_data': f"data:audio/wav;base64,{audio_data}",
        'success': True
    })

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        user = User.query.filter_by(username=username).first()
        
        if user and check_password_hash(user.password_hash, password):
            login_user(user)
            return redirect(url_for('index'))
        else:
            flash('Tên đăng nhập hoặc mật khẩu không đúng')
    
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        email = request.form['email']
        password = request.form['password']
        
        if User.query.filter_by(username=username).first():
            flash('Tên đăng nhập đã tồn tại')
            return render_template('register.html')
        
        if User.query.filter_by(email=email).first():
            flash('Email đã tồn tại')
            return render_template('register.html')
        
        user = User(
            username=username,
            email=email,
            password_hash=generate_password_hash(password)
        )
        db.session.add(user)
        db.session.commit()
        
        flash('Đăng ký thành công!', 'success')
        return redirect(url_for('login'))
    
    return render_template('register.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('index'))

@app.route('/comment/<int:article_id>', methods=['POST'])
@login_required
def add_comment(article_id):
    content = request.form['content']
    
    comment = Comment(
        content=content,
        user_id=current_user.id,
        article_id=article_id
    )
    db.session.add(comment)
    db.session.commit()
    
    flash('Bình luận đã được thêm!')
    return redirect(url_for('article_detail', id=article_id))

# Admin routes
@app.route('/admin')
@login_required
def admin_dashboard():
    if not current_user.role == 'admin':
        flash('Bạn không có quyền truy cập')
        return redirect(url_for('index'))
    
    total_articles = Article.query.count()
    total_users = User.query.count()
    # Top 5 bài viết theo lượt đọc
    top_viewed = Article.query.order_by(Article.view_count.desc()).limit(5).all()
    # Top 5 bài viết theo lượt nghe
    top_listened = Article.query.order_by(Article.listen_count.desc()).limit(5).all()
    
    return render_template('admin/dashboard.html', 
                         total_articles=total_articles,
                         total_users=total_users,
                         top_viewed=top_viewed,
                         top_listened=top_listened)

@app.route('/admin/articles')
@login_required
def admin_articles():
    if not current_user.role == 'admin':
        return redirect(url_for('index'))
    
    articles = Article.query.order_by(Article.created_at.desc()).all()
    return render_template('admin/articles.html', articles=articles)

@app.route('/admin/article/create', methods=['GET', 'POST'])
@login_required
def admin_create_article():
    if not current_user.role == 'admin':
        return redirect(url_for('index'))
    
    if request.method == 'POST':
        title = request.form['title']
        content = request.form['content']
        summary = request.form['summary']
        category_id = request.form['category_id']
        image_url = request.form['image_url']
        
        article = Article(
            title=title,
            content=content,
            summary=summary,
            category_id=category_id,
            author_id=current_user.id,
            image_url=image_url
        )
        db.session.add(article)
        db.session.commit()
        
        flash('Bài viết đã được tạo!')
        return redirect(url_for('admin_articles'))
    
    categories = Category.query.all()
    return render_template('admin/create_article.html', categories=categories)

@app.route('/admin/article/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def admin_edit_article(id):
    if not current_user.role == 'admin':
        return redirect(url_for('index'))
    
    article = Article.query.get_or_404(id)
    
    if request.method == 'POST':
        article.title = request.form['title']
        article.content = request.form['content']
        article.summary = request.form['summary']
        article.category_id = request.form['category_id']
        article.image_url = request.form['image_url']
        
        db.session.commit()
        flash('Bài viết đã được cập nhật!')
        return redirect(url_for('admin_articles'))
    
    categories = Category.query.all()
    return render_template('admin/edit_article.html', article=article, categories=categories)

@app.route('/admin/article/delete/<int:id>', methods=['POST'])
@login_required
def admin_delete_article(id):
    if not current_user.role == 'admin':
        return redirect(url_for('index'))
    
    article = Article.query.get_or_404(id)
    db.session.delete(article)
    db.session.commit()
    
    flash('Bài viết đã được xóa!')
    return redirect(url_for('admin_articles'))

@app.route('/admin/comments')
@login_required
def admin_comments():
    if not current_user.role == 'admin':
        return redirect(url_for('index'))
    
    comments = Comment.query.order_by(Comment.created_at.desc()).all()
    return render_template('admin/comments.html', comments=comments)

@app.route('/admin/comment/toggle/<int:id>', methods=['POST'])
@login_required
def admin_toggle_comment(id):
    if not current_user.role == 'admin':
        return redirect(url_for('index'))
    
    comment = Comment.query.get_or_404(id)
    comment.is_approved = not comment.is_approved
    db.session.commit()
    
    return jsonify({'success': True, 'approved': comment.is_approved})

@app.route('/profile')
@login_required
def profile():
    # TODO: Lấy thông tin user thực tế từ current_user
    return render_template('Profile.html')

@app.route('/search')
def search():
    # TODO: Thêm logic tìm kiếm nếu cần
    return render_template('Search.html')

# --- ADMIN USER MANAGEMENT ROUTES ---
@app.route('/admin/users')
@login_required
def admin_users():
    if current_user.role != 'admin':
        return redirect(url_for('index'))
    users = User.query.order_by(User.created_at.desc()).all()
    return render_template('admin/users.html', users=users)

@app.route('/admin/user/create', methods=['GET', 'POST'])
@login_required
def admin_create_user():
    if current_user.role != 'admin':
        return redirect(url_for('index'))
    if request.method == 'POST':
        username = request.form['username']
        email = request.form['email']
        password = request.form['password']
        role = request.form['role']
        if User.query.filter_by(username=username).first() or User.query.filter_by(email=email).first():
            flash('Tên đăng nhập hoặc email đã tồn tại')
            return redirect(url_for('admin_create_user'))
        user = User(
            username=username,
            email=email,
            password_hash=generate_password_hash(password),
            role=role
        )
        db.session.add(user)
        db.session.commit()
        flash('Đã thêm người dùng mới!')
        return redirect(url_for('admin_users'))
    return render_template('admin/create_user.html')

@app.route('/admin/user/edit/<int:user_id>', methods=['GET', 'POST'])
@login_required
def admin_edit_user(user_id):
    if current_user.role != 'admin':
        return redirect(url_for('index'))
    user = User.query.get_or_404(user_id)
    if request.method == 'POST':
        user.username = request.form['username']
        user.email = request.form['email']
        role = request.form['role']
        user.role = role
        if request.form['password']:
            user.password_hash = generate_password_hash(request.form['password'])
        db.session.commit()
        flash('Đã cập nhật thông tin người dùng!')
        return redirect(url_for('admin_users'))
    return render_template('admin/edit_user.html', user=user)

@app.route('/admin/user/delete/<int:user_id>', methods=['POST'])
@login_required
def admin_delete_user(user_id):
    if current_user.role != 'admin':
        return redirect(url_for('index'))
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        flash('Không thể xóa chính bạn!')
        return redirect(url_for('admin_users'))
    db.session.delete(user)
    db.session.commit()
    flash('Đã xóa người dùng!')
    return redirect(url_for('admin_users'))

@app.route('/admin/user/role/<int:user_id>', methods=['POST'])
@login_required
def admin_change_user_role(user_id):
    if current_user.role != 'admin':
        return redirect(url_for('index'))
    user = User.query.get_or_404(user_id)
    new_role = request.form['role']
    user.role = new_role
    db.session.commit()
    flash('Đã đổi quyền người dùng!')
    return redirect(url_for('admin_users'))

@app.route('/admin/rank')
@login_required
def admin_rank():
    if current_user.role != 'admin':
        return redirect(url_for('index'))
    period = request.args.get('period', 'all')
    now = datetime.utcnow()
    if period == 'day':
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    elif period == 'week':
        start = now - timedelta(days=now.weekday())
        start = start.replace(hour=0, minute=0, second=0, microsecond=0)
    elif period == 'month':
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    elif period == 'year':
        start = now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    else:
        start = now - timedelta(days=1)
    articles = Article.query.filter(Article.created_at >= start).order_by(Article.view_count.desc(), Article.listen_count.desc()).limit(10).all()
    return render_template('admin/rank_table.html', articles=articles)

@app.route('/admin/rank_data')
@login_required
def admin_rank_data():
    if current_user.role != 'admin':
        return jsonify({'error': 'Unauthorized'}), 403
    period = request.args.get('period', 'all')
    now = datetime.utcnow()
    if period == 'day':
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    elif period == 'week':
        start = now - timedelta(days=now.weekday())
        start = start.replace(hour=0, minute=0, second=0, microsecond=0)
    elif period == 'month':
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    elif period == 'year':
        start = now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    else:
        start = None
    query = Article.query
    if start:
        query = query.filter(Article.created_at >= start)
    top_viewed = query.order_by(Article.view_count.desc()).limit(5).all()
    top_listened = query.order_by(Article.listen_count.desc()).limit(5).all()
    def serialize(article):
        return {
            'id': article.id,
            'title': article.title,
            'view_count': article.view_count,
            'listen_count': article.listen_count,
            'created_at': article.created_at.strftime('%d/%m/%Y') if article.created_at else ''
        }
    return jsonify({
        'top_viewed': [serialize(a) for a in top_viewed],
        'top_listened': [serialize(a) for a in top_listened]
    })

# --- WRITER ROUTES ---
@app.route('/writer/dashboard')
@login_required
def writer_dashboard():
    if current_user.role not in ['writer', 'admin']:
        return abort(403)
    return render_template('writer/dashboard.html')

@app.route('/writer/articles')
@login_required
def writer_articles():
    if current_user.role not in ['writer', 'admin']:
        return abort(403)
    articles = Article.query.filter_by(author_id=current_user.id).order_by(Article.created_at.desc()).all()
    return render_template('writer/articles.html', articles=articles)

@app.route('/writer/article/create', methods=['GET', 'POST'])
@login_required
def writer_create_article():
    if current_user.role not in ['writer', 'admin']:
        return abort(403)
    if request.method == 'POST':
        title = request.form['title']
        content = request.form['content']
        summary = request.form['summary']
        category_id = request.form['category_id']
        image_url = request.form['image_url']
        article = Article(
            title=title,
            content=content,
            summary=summary,
            category_id=category_id,
            author_id=current_user.id,
            image_url=image_url
        )
        db.session.add(article)
        db.session.commit()
        flash('Bài viết đã được đăng!')
        return redirect(url_for('writer_articles'))
    categories = Category.query.all()
    return render_template('writer/create_article.html', categories=categories)

@app.route('/writer/article/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def writer_edit_article(id):
    if current_user.role not in ['writer', 'admin']:
        return abort(403)
    article = Article.query.get_or_404(id)
    if article.author_id != current_user.id and current_user.role != 'admin':
        return abort(403)
    if request.method == 'POST':
        article.title = request.form['title']
        article.content = request.form['content']
        article.summary = request.form['summary']
        article.category_id = request.form['category_id']
        article.image_url = request.form['image_url']
        db.session.commit()
        flash('Bài viết đã được cập nhật!')
        return redirect(url_for('writer_articles'))
    categories = Category.query.all()
    return render_template('writer/edit_article.html', article=article, categories=categories)

@app.route('/writer/article/delete/<int:id>', methods=['POST'])
@login_required
def writer_delete_article(id):
    if current_user.role not in ['writer', 'admin']:
        return abort(403)
    article = Article.query.get_or_404(id)
    if article.author_id != current_user.id and current_user.role != 'admin':
        return abort(403)
    db.session.delete(article)
    db.session.commit()
    flash('Bài viết đã được xóa!')
    return redirect(url_for('writer_articles'))

# Initialize database
def init_db():
    with app.app_context():
        db.create_all()
        
        # Create default categories
        if not Category.query.first():
            categories = [
                'Kinh tế', 'Chính trị', 'Thể thao', 'Giải trí', 
                'Sức khỏe', 'Giáo dục', 'Công nghệ', 'Xã hội'
            ]
            for cat_name in categories:
                category = Category(name=cat_name)
                db.session.add(category)
        
        # Create admin user
        admin = User.query.filter_by(username='admin').first()
        if not admin:
            admin = User(
                username='admin',
                email='admin@example.com',
                password_hash=generate_password_hash('admin123'),
                role='admin'
            )
            db.session.add(admin)
        else:
            admin.role = 'admin'
            db.session.commit()
        
        db.session.commit()

if __name__ == '__main__':
    init_db()
    app.run(debug=True, host='0.0.0.0', port=5000)