import threading
import webbrowser

import uvicorn

from backend.main import app

if __name__ == "__main__":
    threading.Timer(2, lambda: webbrowser.open("http://127.0.0.1:8765/studio/")).start()
    uvicorn.run(app, host="127.0.0.1", port=8765)
