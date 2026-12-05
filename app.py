from flask import Flask, render_template

app = Flask(__name__)


@app.route('/')
def hello_world():  # put application's code here
    return render_template('index.html')

@app.route('/listing')
def listing():  # put application's code here
    return render_template('listing.html')

@app.route('/create')
def create(): return render_template('create.html')
if __name__ == '__main__':
    app.run()

@app.route('/login')
def login(): return render_template('login.html')

@app.route('/register')
def register(): return render_template('register.html')
