
CREATE DATABASE user_auth;
-- Use the database
USE user_auth;

-- Create users table
CREATE TABLE users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    full_name VARCHAR(255) NOT NULL,
    email VARCHAR(255) UNIQUE NOT NULL,
    password VARCHAR(255) NOT NULL,
    user_role VARCHAR(50) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Create chat_history table with chat_id column
CREATE TABLE chat_history (
    id INT AUTO_INCREMENT PRIMARY KEY,
    chat_id INT NOT NULL,
    user_id INT NOT NULL,
    message TEXT NOT NULL,
    sender VARCHAR(10) NOT NULL,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    INDEX idx_chat_id (chat_id),
    INDEX idx_user_id (user_id),
    INDEX idx_timestamp (timestamp)
);

-- Add some helpful indexes for performance
CREATE INDEX idx_email ON users(email);
CREATE INDEX idx_chat_user ON chat_history(chat_id, user_id);

SELECT * FROM chat_history;
SELECT * FROM users;

-- Modify the existing chat_history table to improve conversation tracking
ALTER TABLE chat_history
ADD COLUMN conversation_title VARCHAR(255),
ADD COLUMN is_deleted BOOLEAN DEFAULT FALSE,
MODIFY COLUMN sender ENUM('user', 'bot') NOT NULL;

ALTER TABLE chat_history 
ADD COLUMN is_edited BOOLEAN DEFAULT FALSE,
ADD COLUMN edited_timestamp DATETIME;

SELECT * FROM chat_history WHERE user_id = 1 AND NOT is_deleted;
DELETE FROM chat_history WHERE is_deleted = 1;