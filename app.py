from flask import Flask, render_template, request, redirect, session
import pickle
import numpy as np
# NEW IMPORTS
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
import urllib.parse
from authlib.integrations.flask_client import OAuth

# LOAD MODELS
popular_df = pickle.load(open('popular.pkl','rb'))
pt = pickle.load(open('pt.pkl','rb'))
books = pickle.load(open('books.pkl','rb'))
similarity_scores = pickle.load(open('similarity_scores.pkl','rb'))

app = Flask(__name__)
app.secret_key = "your_secret_key"

# NEW CONFIG
app.config['SECRET_KEY'] = 'secret123'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///users.db'

db = SQLAlchemy(app)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
# 🔐 GOOGLE OAUTH SETUP
oauth = OAuth(app)

google = oauth.register(
    name='google',
    client_id="YOUR_GOOGLE_CLIENT_ID",
    client_secret="YOUR_GOOGLE_CLIENT_SECRET",
    access_token_url='https://oauth2.googleapis.com/token',
    authorize_url='https://accounts.google.com/o/oauth2/auth',
    api_base_url='https://www.googleapis.com/oauth2/v1/',
    client_kwargs={'scope': 'openid email profile'},
)


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True)
    password = db.Column(db.String(100))

class History(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer)
    book_name = db.Column(db.String(200))

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

@app.route('/')
def index():
    return render_template('index.html',
                           book_name=list(popular_df['Book-Title'].values),
                           author=list(popular_df['Book-Author'].values),
                           image=list(popular_df['Image-URL-M'].values),
                           votes=list(popular_df['num_ratings'].values),
                           rating=list(popular_df['avg_rating'].values),
                           )

# 🔒 Protected page
@app.route('/recommend')
@login_required
def recommend_ui():

    # Get user's past searches
    history = History.query.filter_by(user_id=current_user.id).all()

    past_books = [h.book_name for h in history]

    data = []

    # If user has history → recommend based on last searched book
    if len(past_books) > 0:

        last_book = past_books[-1]

        indices = np.where(pt.index == last_book)[0]

        if len(indices) != 0:
            index = indices[0]

            similar_items = sorted(
                list(enumerate(similarity_scores[index])),
                key=lambda x: x[1],
                reverse=True
            )[1:5]

            for i in similar_items:
                item = []
                temp_df = books[books['Book-Title'] == pt.index[i[0]]]

                item.extend(list(temp_df.drop_duplicates('Book-Title')['Book-Title'].values))
                item.extend(list(temp_df.drop_duplicates('Book-Title')['Book-Author'].values))
                item.extend(list(temp_df.drop_duplicates('Book-Title')['Image-URL-M'].values))

                data.append(item)

    return render_template('recommend.html',data=data, history=past_books)

# ================== LOGIN ==================

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')

        user = User.query.filter_by(username=username, password=password).first()

        if user:
            login_user(user)
            return redirect('/recommend')

    return render_template('login.html')

# ================== SIGNUP ==================

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')

        user = User(username=username, password=password)
        db.session.add(user)
        db.session.commit()

        return redirect('/login')

    return render_template('signup.html')

# ================== RECOMMEND ==================

@app.route('/recommend_books', methods=['POST'])
@login_required
def recommend():
    user_input = request.form.get('user_input')

    if not user_input or user_input.strip() == "":
        return "Please enter a book name"

    user_input = user_input.strip()

    # ✅ Save history
    history = History(user_id=current_user.id, book_name=user_input)
    db.session.add(history)
    db.session.commit()

    data = []

    # ==============================
    # 🔍 CASE 1: BOOK TITLE MATCH
    # ==============================
    indices = np.where(pt.index == user_input)[0]

    if len(indices) != 0:
        index = indices[0]

        similar_items = sorted(
            list(enumerate(similarity_scores[index])),
            key=lambda x: x[1],
            reverse=True
        )[1:5]

        for i in similar_items:
            temp_df = books[books['Book-Title'] == pt.index[i[0]]]

            temp = temp_df.drop_duplicates('Book-Title')

            item = [
                temp['Book-Title'].values[0],
                temp['Book-Author'].values[0],
                temp['Image-URL-M'].values[0],
                round(temp['Book-Rating'].values[0], 1) if 'Book-Rating' in temp else "N/A"
            ]

            data.append(item)
    else:
        # ==============================
        # 🔍 CASE 2: AUTHOR SEARCH
        # ==============================
        author_books = books[
            books['Book-Author'].str.lower() == user_input.lower()
        ]

        if author_books.shape[0] != 0:
            author_books = author_books.drop_duplicates('Book-Title').head(5)

            for _, row in author_books.iterrows():
                data.append([
                    row['Book-Title'],
                    row['Book-Author'],
                    row['Image-URL-M']
                ])

        else:
            # ==============================
            # 🔍 CASE 3: GENRE / KEYWORD SEARCH
            # ==============================
            keyword_books = books[
                books['Book-Title'].str.lower().str.contains(user_input.lower())
            ]

            if keyword_books.shape[0] == 0:
                return "No book, author, or genre found"

            keyword_books = keyword_books.drop_duplicates('Book-Title').head(5)

            for _, row in keyword_books.iterrows():
                data.append([
                    row['Book-Title'],
                    row['Book-Author'],
                    row['Image-URL-M']
                ])

    return render_template('recommend.html', data=data)

# ================== LOGOUT ==================

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect('/login')

# ================== RUN ==================
@app.route('/autocomplete')
def autocomplete():
    query = request.args.get('q')

    if not query:
        return {"suggestions": []}

    query = query.lower()

    df = books[['Book-Title', 'Image-URL-M']].dropna().drop_duplicates()

    matches = df[df['Book-Title'].str.lower().str.contains(query)].head(5)

    suggestions = [
        {"title": row['Book-Title'], "img": row['Image-URL-M']}
        for _, row in matches.iterrows()
    ]

    return {"suggestions": suggestions}
@app.route('/login/google')
def google_login():
    return google.authorize_redirect("http://127.0.0.1:5000/authorize")


@app.route('/authorize')
def authorize():
    token = google.authorize_access_token()
    user_info = google.get('userinfo').json()

    email = user_info['email']
    username = user_info['name']

    # 🔍 Check if user exists in DB
    user = User.query.filter_by(username=email).first()

    if not user:
        # Create new user
        user = User(username=email, password="google_user")
        db.session.add(user)
        db.session.commit()

    # 🔐 Login user
    login_user(user)

    return redirect('/recommend')
if __name__ == '__main__':
    with app.app_context():
        db.create_all()   # creates database first time
    app.run(debug=True)