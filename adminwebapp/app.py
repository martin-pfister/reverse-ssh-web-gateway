from collections import deque
import math
import os
import secrets
import signal
import sys
from threading import Lock
from time import monotonic

from flask import Flask, abort, redirect, request, render_template_string, session, url_for

admin_password = os.environ.get('CLOUDSERVER_ADMIN_PASSWORD', '')
if not admin_password.strip() or admin_password in {
    'BvAlUKZrv18g9n6xOVJ6koVDHVFCmgku', 'CHANGE_ME',
}:
    raise RuntimeError('Set CLOUDSERVER_ADMIN_PASSWORD to a nonempty, non-example password.')

app = Flask(__name__)
app.config.update(
    SECRET_KEY=secrets.token_bytes(32),
    SESSION_COOKIE_NAME='gateway_admin_session',
    SESSION_COOKIE_PATH='/list-tunnels/',
    SESSION_COOKIE_SECURE=True,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Strict',
    SESSION_REFRESH_EACH_REQUEST=False,
    MAX_CONTENT_LENGTH=16 * 1024,
)
# Keep Flask's default maximum session age (31 days) and browser-session cookies.
# The random signing key invalidates all sessions when this process restarts.
auto_refresh_time = 15  # seconds

# One shared admin account: limit login submissions globally, not by forwarded IP.
# Waitress uses threads in a single process, so protect the bounded queue.
login_attempts = deque()
login_lock = Lock()
login_limit = 10
login_window = 60  # seconds


def login_retry_after():
    with login_lock:
        now = monotonic()
        while login_attempts and login_attempts[0] <= now - login_window:
            login_attempts.popleft()
        if len(login_attempts) >= login_limit:
            return max(1, math.ceil(login_attempts[0] + login_window - now))
        login_attempts.append(now)
        return 0


def check_csrf():
    expected = session.get('csrf_token', '')
    supplied = request.form.get('csrf_token', '')
    if not expected or not secrets.compare_digest(expected.encode(), supplied.encode()):
        abort(400)


@app.after_request
def response_headers(response):
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Referrer-Policy'] = 'no-referrer'
    return response


# HTML templates
login_page = """
<!DOCTYPE html>
<html>
<head>
    <title>Login</title>
    <style>
        body { font-family: Helvetica, Arial, sans-serif; }
    </style>
</head>
<body>
    <h2>Please enter the password:</h2>
    <form method="post">
        <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
        <input type="password" name="password" placeholder="Password" autocomplete="current-password" required>
        <button type="submit">Submit</button>
    </form>
    {% if error %}
    <p style="color: red;">{{ error }}</p>
    {% endif %}
</body>
</html>
"""

file_list_page = """
<!DOCTYPE html>
<html>
<head>
    <title>File List</title>
    <style>
        body { font-family: Helvetica, Arial, sans-serif; }
    </style>
    <script>
        function updateList() {
            fetch('/list-tunnels/?refresh=1', {cache: 'no-store'})
            .then(response => {
                if (response.status === 401) {
                    window.location.replace('/list-tunnels/');
                    throw new Error('Session expired');
                }
                if (!response.ok) {
                    throw new Error('Network response was not ok');
                }
                return response.text();
            })
            .then(html => {
                // Replace the file list section with the updated content
                const parser = new DOMParser();
                const doc = parser.parseFromString(html, 'text/html');
                const newFileList = doc.getElementById('file-list');
                const newFileCount = doc.getElementById('file-count');

                document.getElementById('file-list').innerHTML = newFileList.innerHTML;
                document.getElementById('file-count').textContent = newFileCount.textContent;
            })
            .catch(error => console.error('Error fetching file list:', error));
        }

        setInterval(updateList, {{ auto_refresh_time }} * 1000);
    </script>
</head>
<body>
    <h2>Currently active tunnels: <span id="file-count">{{ file_count }}</span></h2>
    <ul id="file-list">
        {% for file in files %}
        <li>{{ file }}</li>
        {% endfor %}
    </ul>
</body>
</html>
"""

@app.route('/list-tunnels/', methods=['GET', 'POST'])
def index():
    if 'csrf_token' not in session:
        session['csrf_token'] = secrets.token_urlsafe(32)

    error = None
    status = 200
    if request.method == 'POST':
        retry_after = login_retry_after()
        if retry_after:
            return ('Too many login attempts. Try again shortly.', 429,
                    {'Retry-After': str(retry_after)})
        check_csrf()
        supplied = request.form.get('password', '')
        if secrets.compare_digest(supplied.encode(), admin_password.encode()):
            session.clear()
            session['authenticated'] = True
            session['csrf_token'] = secrets.token_urlsafe(32)
            return redirect(url_for('index'), code=303)
        error = 'Invalid password'
        status = 401

    if request.method == 'GET' and session.get('authenticated'):
        try:
            files = os.listdir('/t/')
            files = [f.removesuffix('.sock') for f in files]
            files = sorted(files)
            file_count = len(files)
        except FileNotFoundError:
            files = []
            file_count = 0
        return render_template_string(
            file_list_page, files=files, file_count=file_count,
            auto_refresh_time=auto_refresh_time,
        )

    if request.args.get('refresh') == '1':
        return 'Authentication required', 401
    return render_template_string(
        login_page, error=error, csrf_token=session['csrf_token'],
    ), status

def shutdown(signum, frame):
    sys.exit(0)

signal.signal(signal.SIGINT, shutdown)
signal.signal(signal.SIGTERM, shutdown)

if __name__ == '__main__':
    app.run()

