from flask import Flask, request, render_template_string, session
import os
import signal
import sys

app = Flask(__name__)
auto_refresh_time = 15  # seconds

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
        <input type="password" name="password" placeholder="Password" required>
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
            const formData = new FormData();
            formData.append('password', '{{ password }}');

            fetch('/list-tunnels/', {
                method: 'POST',
                body: formData
            })
            .then(response => {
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
    # Check the password for both login and auto-refresh
    if request.form.get('password') == os.environ.get('CLOUDSERVER_ADMIN_PASSWORD'):
        try:
            files = os.listdir('/t/')
            files = [f.removesuffix('.sock') for f in files]
            files = sorted(files)
            file_count = len(files)
        except FileNotFoundError:
            files = []
            file_count = 0
        return render_template_string(file_list_page, files=files, file_count=file_count, auto_refresh_time=auto_refresh_time, password=request.form.get('password'))

    # Render the login page if the password is incorrect or not provided
    return render_template_string(login_page, error="Invalid password" if request.method == 'POST' else None)

def shutdown(signum, frame):
    sys.exit(0)

signal.signal(signal.SIGINT, shutdown)
signal.signal(signal.SIGTERM, shutdown)

if __name__ == '__main__':
    app.run(debug=True)

