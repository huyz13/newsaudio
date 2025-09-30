import os
from app import app, db, init_db

if __name__ == '__main__':
    # Thiết lập ứng dụng
    init_db()
    
    # Chạy ứng dụng
    app.run(debug=True, host='0.0.0.0', port=5000)
