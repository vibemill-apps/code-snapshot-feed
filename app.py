import os
import random
import datetime
from dotenv import load_dotenv

load_dotenv()

from flask import Flask, render_template, request, redirect, url_for, session, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash

# ---------------------------------------------------------------------------
# App & config
# ---------------------------------------------------------------------------
app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY', 'dev-key-change-me')
app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv('DATABASE_URL', 'sqlite:///beeral4code.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

# Hardcoded blocklist (banger tier)
blocked_words = ['badword1', 'badword2', 'spam']

# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(200))
    posts = db.relationship('Post', backref='author', lazy=True)
    comments = db.relationship('Comment', backref='author', lazy=True)
    reactions = db.relationship('Reaction', backref='user', lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class Post(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200))
    screenshot_url = db.Column(db.String(500))
    code_text = db.Column(db.Text)
    description = db.Column(db.Text)
    timestamp = db.Column(db.DateTime, default=datetime.datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    comments = db.relationship('Comment', backref='post', lazy=True, cascade='all, delete-orphan')
    reactions = db.relationship('Reaction', backref='post', lazy=True, cascade='all, delete-orphan')

    def reaction_summary(self):
        r = {}
        for reac in self.reactions:
            emoji = reac.emoji
            r[emoji] = r.get(emoji, 0) + 1
        return r

class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.Text, nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    post_id = db.Column(db.Integer, db.ForeignKey('post.id'), nullable=False)
    parent_id = db.Column(db.Integer, db.ForeignKey('comment.id'), nullable=True)
    replies = db.relationship('Comment', backref=db.backref('parent', remote_side=[id]), lazy=True)

class Reaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    emoji = db.Column(db.String(10), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    post_id = db.Column(db.Integer, db.ForeignKey('post.id'), nullable=False)

# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------
@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('feed'))
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        if user and user.check_password(password):
            login_user(user)
            flash('Logged in successfully.')
            return redirect(url_for('feed'))
        flash('Invalid username or password.')
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('feed'))
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        if User.query.filter_by(username=username).first():
            flash('Username already taken.')
            return render_template('register.html')
        user = User(username=username)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        login_user(user)
        flash('Account created!')
        return redirect(url_for('feed'))
    return render_template('register.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('feed'))

# ---------------------------------------------------------------------------
# Moderation helper
# ---------------------------------------------------------------------------
def contains_blocked(text):
    if not text:
        return False
    lower = text.lower()
    for word in blocked_words:
        if word in lower:
            return True
    return False

# ---------------------------------------------------------------------------
# Routes – Feed & Posts
# ---------------------------------------------------------------------------
@app.route('/')
def feed():
    posts = Post.query.order_by(Post.timestamp.desc()).all()
    return render_template('feed.html', posts=posts)

@app.route('/new', methods=['GET', 'POST'])
@login_required
def new_post():
    if request.method == 'POST':
        title = request.form.get('title', '')
        screenshot_url = request.form.get('screenshot_url', '')
        code_text = request.form.get('code_text', '')
        description = request.form.get('description', '')
        # Blocklist check
        if contains_blocked(title) or contains_blocked(description) or contains_blocked(code_text):
            flash('Your post contains inappropriate language.')
            return render_template('new_post.html')
        post = Post(
            title=title,
            screenshot_url=screenshot_url,
            code_text=code_text,
            description=description,
            user_id=current_user.id
        )
        db.session.add(post)
        db.session.commit()
        flash('Code snippet posted!')
        return redirect(url_for('feed'))
    return render_template('new_post.html')

@app.route('/posts/<int:post_id>')
def post_detail(post_id):
    post = Post.query.get_or_404(post_id)
    return render_template('detail.html', post=post)

@app.route('/posts/<int:post_id>/comment', methods=['POST'])
@login_required
def add_comment(post_id):
    post = Post.query.get_or_404(post_id)
    content = request.form.get('content', '')
    parent_id = request.form.get('parent_id', None, type=int)
    if not content.strip():
        flash('Comment cannot be empty.')
        return redirect(url_for('post_detail', post_id=post_id))
    if contains_blocked(content):
        flash('Your comment contains inappropriate language.')
        return redirect(url_for('post_detail', post_id=post_id))
    comment = Comment(
        content=content,
        user_id=current_user.id,
        post_id=post.id,
        parent_id=parent_id
    )
    db.session.add(comment)
    db.session.commit()
    flash('Comment added.')
    return redirect(url_for('post_detail', post_id=post_id))

@app.route('/posts/<int:post_id>/react/<emoji>')
@login_required
def add_reaction(post_id, emoji):
    if emoji not in ['💡', '🐛', '🔥', '😅']:
        flash('Invalid reaction.')
        return redirect(url_for('feed'))
    post = Post.query.get_or_404(post_id)
    # Prevent duplicate reaction from same user on same post
    existing = Reaction.query.filter_by(user_id=current_user.id, post_id=post.id, emoji=emoji).first()
    if existing:
        db.session.delete(existing)
        db.session.commit()
        flash('Reaction removed.')
    else:
        # Remove any existing reaction from this user (optional: allow multiple? we allow one total per user)
        Reaction.query.filter_by(user_id=current_user.id, post_id=post.id).delete()
        reaction = Reaction(emoji=emoji, user_id=current_user.id, post_id=post.id)
        db.session.add(reaction)
        db.session.commit()
        flash('Reacted!')
    return redirect(url_for('post_detail', post_id=post_id))

# ---------------------------------------------------------------------------
# Seed data (optional, for demo)
# ---------------------------------------------------------------------------
def seed_data():
    if User.query.first():
        return
    # create demo users
    u1 = User(username='alice')
    u1.set_password('alice')
    u2 = User(username='bob')
    u2.set_password('bob')
    u3 = User(username='code_knight')
    u3.set_password('pass')
    db.session.add_all([u1, u2, u3])
    db.session.commit()

    # create seed posts
    p1 = Post(title="just wrote this sorting algo, feels messy",
              screenshot_url="https://placehold.co/600x400?text=Code+Screenshot+1",
              code_text="def sort(arr):\n    for i in range(len(arr)):\n        for j in range(i+1, len(arr)):\n            if arr[i] > arr[j]:\n                arr[i], arr[j] = arr[j], arr[i]\n    return arr",
              description="bubble sort? yikes",
              user_id=u1.id)
    p2 = Post(title="working on a binary tree dfs, help",
              screenshot_url="https://placehold.co/600x400?text=Code+Screenshot+2",
              code_text="def dfs(node):\n    if node is None:\n        return\n    print(node.val)\n    dfs(node.left)\n    dfs(node.right)",
              description="recursion is recursive",
              user_id=u2.id)
    p3 = Post(title="API endpoint that refuses to work",
              screenshot_url="https://placehold.co/600x400?text=API+pain",
              code_text="@app.route('/data')\ndef get_data():\n    return jsonify({'error': 'not implemented'})",
              description="why is it returning error? oh wait",
              user_id=u3.id)
    db.session.add_all([p1, p2, p3])
    db.session.commit()

    # seed reactions
    r1 = Reaction(emoji='🔥', user_id=u2, post_id=p1.id)
    r2 = Reaction(emoji='💡', user_id=u3, post_id=p1.id)
    r3 = Reaction(emoji='🐛', user_id=u1, post_id=p2.id)
    db.session.add_all([r1, r2, r3])
    db.session.commit()

    # seed comments
    c1 = Comment(content="You should use insertion sort for small arrays", user_id=u2, post_id=p1.id, parent_id=None)
    db.session.add(c1)
    db.session.commit()
    c2 = Comment(content="or just use sorted() lol", user_id=u3, post_id=p1.id, parent_id=c1.id)
    db.session.add(c2)
    db.session.commit()

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    with app.app_context():
        db.create_all()
        seed_data()
    app.run(debug=True, host='0.0.0.0', port=5000)
# nudge
