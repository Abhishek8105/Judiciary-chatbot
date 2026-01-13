import os
import pickle
import mysql.connector
import bcrypt
import pytz
import asyncio
from functools import wraps
from flask import Flask, render_template, request, jsonify, redirect, url_for, flash, session
from sqlalchemy import create_engine, Column, Integer, String, Text, DateTime, ForeignKey
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, Boolean
from enhanced_response_generator import EnhancedResponseGenerator
from sqlalchemy import func, and_
from datetime import datetime, timedelta
from sqlalchemy.orm import sessionmaker, relationship
from sqlalchemy.exc import SQLAlchemyError
from doj import EnhancedDOJChatbot
from sqlalchemy.ext.declarative import declarative_base
from typing import Dict, List, Optional
from sqlalchemy.sql import text
import logging

logging.basicConfig(level=logging.DEBUG)  # Enable Debug Logging
print("✅ Flask Debug Logging Enabled")  # Ensure this prints on startup
# Create Base for declarative models
Base = declarative_base()

class User(Base):
    __tablename__ = 'users'
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    full_name = Column(String(100), nullable=False)
    email = Column(String(100), unique=True, nullable=False)
    password = Column(String(255), nullable=False)
    user_role = Column(String(50), nullable=False)
    
    # Relationship with ChatHistory
    chat_messages = relationship("ChatHistory", back_populates="user")

IST = pytz.timezone('Asia/Kolkata')

def ist_now():
    return datetime.now(IST)
class ChatHistory(Base):
    __tablename__ = 'chat_history'
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    chat_id = Column(Integer, nullable=False, index=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False, index=True)
    message = Column(Text, nullable=False)
    sender = Column(String(10), nullable=False)
    timestamp = Column(DateTime, default=ist_now, index=True)
    conversation_title = Column(String(255))
    is_deleted = Column(Boolean, default=False)
    is_edited = Column(Boolean, default=False)
    edited_timestamp = Column(DateTime)
    
    # Relationship with User
    user = relationship("User", back_populates="chat_messages")
    
    def to_dict(self) -> Dict:
            return {
                'id': self.id,
                'chat_id': self.chat_id,
                'message': self.message,
                'sender': self.sender,
                'timestamp': self.timestamp.isoformat(),
                'conversation_title': self.conversation_title,
                'is_edited': self.is_edited,
                'edited_timestamp': self.edited_timestamp.isoformat() if self.edited_timestamp else None
            }

# Flask Application Configuration
app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'kjxzcbhvosduhvf879msdvhjdsmndfgweyu59e87')

# Database Configuration
DATABASE_URI = 'mysql+mysqlconnector://root:12345@localhost/user_auth'
"CHANGE ABOVE LINE"

class ChatHistoryManager:
    def __init__(self, database_url: str):
        self.engine = create_engine(database_url, pool_size=10, max_overflow=20)
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
    
    def generate_title(self, query: str, max_length: int = 50) -> str:
        """Generate a conversation title from the user's query"""
        title = query[:max_length].strip()
        return f"{title}..." if len(query) > max_length else title
    
    def create_new_chat(self, user_id: int) -> int:
        """Create a new chat entry and return its unique ID"""
        session = self.Session()
        try:
            # Get the highest chat_id for the user and increment it
            max_chat_id = session.query(func.max(ChatHistory.chat_id)).filter(ChatHistory.user_id == user_id).scalar()
            new_chat_id = (max_chat_id or 0) + 1  # Ensure unique chat_id

            # ✅ Fix: Use "user" as the sender instead of "system"
            new_chat_entry = ChatHistory(
                chat_id=new_chat_id,
                user_id=user_id,
                message="",
                sender="user",  # FIXED
                conversation_title=f"Chat {new_chat_id}"
            )
            session.add(new_chat_entry)
            session.commit()

            return new_chat_id
        finally:
            session.close()


    
    def save_message(self, user_id: int, message: str, sender: str, chat_id: Optional[int] = None) -> Dict:
        """Save a chat message and ensure it's stored under the correct chat session"""
        session = self.Session()
        try:
            if not chat_id:
                # ✅ Get the latest chat_id for the user instead of using the old one
                chat_id = session.query(func.max(ChatHistory.chat_id)).filter(ChatHistory.user_id == user_id).scalar()
                if not chat_id:
                    chat_id = self.create_new_chat(user_id)

            chat_message = ChatHistory(
                chat_id=chat_id,
                user_id=user_id,
                message=message,
                sender=sender
            )
            session.add(chat_message)

            # ✅ Ensure that the conversation title is set properly
            if sender == 'user':
                existing_title = session.query(ChatHistory.conversation_title)\
                    .filter(ChatHistory.chat_id == chat_id, ChatHistory.user_id == user_id)\
                    .first()

                if not existing_title or not existing_title[0]:
                    title = self.generate_title(message)
                    session.query(ChatHistory)\
                        .filter(ChatHistory.chat_id == chat_id, ChatHistory.user_id == user_id)\
                        .update({"conversation_title": title})

            session.commit()
            return chat_message.to_dict()
        finally:
            session.close()


    def get_chat_history(self, user_id: int, limit: int = 50) -> List[Dict]:
        """Retrieve chat history for the user with proper aggregation"""
        session = self.Session()
        try:
            conversations_query = text("""
                WITH RankedMessages AS (
                    SELECT 
                        chat_id, conversation_title, timestamp, message,
                        ROW_NUMBER() OVER (PARTITION BY chat_id ORDER BY timestamp DESC) as rn
                    FROM chat_history
                    WHERE user_id = :user_id 
                    AND NOT is_deleted
                    AND sender = 'user'
                )
                SELECT 
                    ch.chat_id, MAX(ch.conversation_title) as title,
                    MAX(ch.timestamp) as last_updated, 
                    COUNT(*) as message_count,
                    ANY_VALUE(rm.message) as last_message  -- ✅ FIX: Use ANY_VALUE()
                FROM chat_history ch
                LEFT JOIN RankedMessages rm ON ch.chat_id = rm.chat_id AND rm.rn = 1
                WHERE ch.user_id = :user_id 
                AND NOT ch.is_deleted
                GROUP BY ch.chat_id
                ORDER BY last_updated DESC
                LIMIT :limit
            """)

            result = session.execute(conversations_query, {"user_id": user_id, "limit": limit})
            return [dict(row._mapping) for row in result]  # Convert SQLAlchemy Row to Dict
        finally:
            session.close()



    def get_chat_messages(self, user_id: int, chat_id: int) -> List[Dict]:
        """Get all messages in a chat conversation"""
        session = self.Session()
        try:
            messages = session.query(ChatHistory)\
                .filter(
                    ChatHistory.user_id == user_id,
                    ChatHistory.chat_id == chat_id,
                    ChatHistory.is_deleted == False
                )\
                .order_by(ChatHistory.timestamp)\
                .all()
            
            return [msg.to_dict() for msg in messages]
        finally:
            session.close()

    def update_message(self, user_id: int, message_id: int, new_message: str) -> Dict:
        """Update a chat message"""
        session = self.Session()
        try:
            message = session.query(ChatHistory)\
                .filter(
                    ChatHistory.id == message_id,
                    ChatHistory.user_id == user_id,
                    ChatHistory.sender == 'user'
                )\
                .first()
            
            if not message:
                raise ValueError("Message not found or unauthorized")
            
            message.message = new_message
            message.is_edited = True
            message.edited_timestamp = datetime.utcnow()
            session.commit()
            
            return message.to_dict()
        finally:
            session.close()

    def delete_chat(self, user_id: int, chat_id: int) -> bool:
        """Soft delete a chat conversation"""
        session = self.Session()
        try:
            result = session.query(ChatHistory)\
                .filter(
                    ChatHistory.user_id == user_id,
                    ChatHistory.chat_id == chat_id
                )\
                .update({"is_deleted": True})
            
            session.commit()
            return result > 0
        finally:
            session.close()
    
    def update_chat_title(self, user_id: int, chat_id: int, new_title: str) -> bool:
        """Update a chat conversation's title"""
        session = self.Session()
        try:
            result = session.query(ChatHistory)\
                .filter(
                    ChatHistory.user_id == user_id,
                    ChatHistory.chat_id == chat_id
                )\
                .update({"conversation_title": new_title})
            
            session.commit()
            return result > 0
        finally:
            session.close()
# Initialize Chat History Manager
chat_history_manager = ChatHistoryManager(DATABASE_URI)
os.environ["GEMINI_API_KEY"] = ""
response_generator = EnhancedResponseGenerator(
    gemini_api_key=os.environ.get('GEMINI_API_KEY'),
    confidence_threshold=0.8
)
async def get_response_async(query, doj_response, doj_confidence):
    response, confidence = await response_generator.get_response(query, doj_response, doj_confidence)
    return response, confidence

query = "Your query here"  # Define your query here
doj_response = "Initial DOJ response"  # Define your initial DOJ response here
doj_confidence = 0.0  # Define your initial DOJ confidence here
response, confidence = asyncio.run(get_response_async(query, doj_response, doj_confidence))

# Format response with confidence level
formatted_response = response_generator.format_response(response, confidence)
# Database Connection Function
def get_db_connection():
    """
    Create and return a MySQL database connection
    Returns:
        mysql.connector.connection: Database connection object
    """
    return mysql.connector.connect(
        host='localhost',
        user='root',  # Replace with your MySQL username
        password='12345',  # Replace with your MySQL password
        database='user_auth'  # Create this database if not exists
    )

# Authentication Utility Functions
def hash_password(password):
    """
    Hash a password using bcrypt
    
    Args:
        password (str): Plain text password
    
    Returns:
        bytes: Hashed password
    """
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt())

def check_password(provided_password, stored_password):
    """
    Check if the provided password matches the stored hash
    
    Args:
        provided_password (str): Password entered by user
        stored_password (bytes): Stored password hash
    
    Returns:
        bool: True if password matches, False otherwise
    """
    return bcrypt.checkpw(provided_password.encode('utf-8'), stored_password.encode('utf-8'))

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please log in to access this page', 'error')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

# Define the path for saving/loading the model
MODEL_PATH = 'chatbot_model.pkl'

def load_or_create_chatbot():
    """
    Load existing chatbot model or create a new one if not exists
    
    Returns:
        EnhancedDOJChatbot: Initialized and prepared chatbot model
    """
    if os.path.exists(MODEL_PATH):
        try:
            # Load the saved model
            with open(MODEL_PATH, 'rb') as f:
                chatbot = pickle.load(f)
            print("Loaded existing chatbot model")
            return chatbot
        except Exception as e:
            print(f"Error loading saved model: {e}")
    
    # Create and prepare a new chatbot model
    chatbot = EnhancedDOJChatbot(min_confidence_threshold=0.5, min_query_length=3)
    
    try:
        # Load dataset and prepare embeddings
        chatbot.load_dataset('test.json')
        chatbot.prepare_embeddings()
        
        # Save the prepared model
        with open(MODEL_PATH, 'wb') as f:
            pickle.dump(chatbot, f)
        print("Created and saved new chatbot model")
        
    except Exception as e:
        print(f"Error preparing chatbot model: {e}")
        raise
    
    return chatbot

# Initialize the chatbot model once when the app starts
chatbot = load_or_create_chatbot()
chat_manager = ChatHistoryManager(DATABASE_URI)

# Authentication Routes
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        full_name = request.form.get('fullName')
        email = request.form.get('email')
        user_role = request.form.get('userRole')
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')

        if password != confirm_password:
            flash('Passwords do not match', 'error')
            return redirect(url_for('register'))

        if not all([full_name, email, password, user_role]):
            flash('All fields are required', 'error')
            return redirect(url_for('register'))

        hashed_password = hash_password(password).decode('utf-8')

        try:
            conn = get_db_connection()
            cursor = conn.cursor()

            # Check if email already exists
            cursor.execute("SELECT * FROM users WHERE email = %s", (email,))
            if cursor.fetchone():
                flash('Email already registered', 'error')
                return redirect(url_for('register'))

            # Insert new user
            cursor.execute(
                "INSERT INTO users (full_name, email, password, user_role) VALUES (%s, %s, %s, %s)", 
                (full_name, email, hashed_password, user_role)
            )
            conn.commit()

            flash('Registration successful! Please log in.', 'success')
            return redirect(url_for('login'))

        except Exception as e:
            flash(f'Registration error: {str(e)}', 'error')
        finally:
            cursor.close()
            conn.close()

    return render_template('register.html')

@app.route('/forgot-password')
def forgot_password():
    return render_template('forgot_password.html')

@app.route('/reset-password', methods=['POST'])
def reset_password():
    email = request.form.get('email')
    new_password = request.form.get('new_password')
    confirm_password = request.form.get('confirm_password')

    if not all([email, new_password, confirm_password]):
        flash('All fields are required', 'error')
        return redirect(url_for('forgot_password'))

    if new_password != confirm_password:
        flash('Passwords do not match', 'error')
        return redirect(url_for('forgot_password'))

    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # Check if email exists
        cursor.execute("SELECT * FROM users WHERE email = %s", (email,))
        user = cursor.fetchone()

        if not user:
            flash('No account found with this email address', 'error')
            return redirect(url_for('forgot_password'))

        # Update password
        hashed_password = hash_password(new_password).decode('utf-8')
        cursor.execute(
            "UPDATE users SET password = %s WHERE email = %s",
            (hashed_password, email)
        )
        conn.commit()

        flash('Password has been reset successfully! Please login with your new password.', 'success')
        return redirect(url_for('login'))

    except Exception as e:
        flash(f'An error occurred: {str(e)}', 'error')
        return redirect(url_for('forgot_password'))
    finally:
        cursor.close()
        conn.close()

# Update the login route to handle unregistered users
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')

        try:
            conn = get_db_connection()
            cursor = conn.cursor(dictionary=True)

            # Check if user exists
            cursor.execute("SELECT * FROM users WHERE email = %s", (email,))
            user = cursor.fetchone()

            if not user:
                flash('No account found with this email address. Please register first.', 'error')
                return redirect(url_for('login'))

            if check_password(password, user['password']):
                session['user_id'] = user['id']
                session['username'] = user['full_name']
                flash('Login successful!', 'success')
                return redirect(url_for('chatbot'))
            else:
                flash('Invalid password', 'error')
                return redirect(url_for('login'))
        except Exception as e:
            flash(f'Login error: {str(e)}', 'error')
        finally:
            cursor.close()
            conn.close()
    return render_template('login.html')

@app.route('/chatbot')
@login_required
def chatbot():
    return render_template('chatbot.html', username=session.get('username'))

@app.route('/logout')
def logout():
    """
    Handle user logout and redirect to landing page
    """
    # Clear all session data
    session.clear()
    
    # Flash a success message
    flash('You have been successfully logged out', 'success')
    
    # Redirect to landing page
    return redirect(url_for('landing'))

# Routes for rendering pages
@app.route('/')
def landing():
    return render_template('landing.html')

@app.route('/get_response', methods=['POST'])
@login_required
def get_response():
    print("✅ /get_response endpoint hit!")  

    if 'user_id' not in session:
        print("❌ User not authenticated")
        return jsonify({'error': 'User not authenticated'}), 401

    user_id = session['user_id']
    user_query = request.json.get('query')
    chat_id = request.json.get('chat_id')  # Get chat_id from request
    print(f"📌 Received Query: {user_query} for chat_id: {chat_id}")

    if not user_query:
        print("❌ No query provided!")
        return jsonify({'error': 'No query provided!'}), 400

    try:
        # If no chat_id provided, get the most recent active chat_id or create new one
        if not chat_id:
            db_session = chat_manager.Session()
            try:
                latest_chat = db_session.query(ChatHistory)\
                    .filter(
                        ChatHistory.user_id == user_id,
                        ChatHistory.is_deleted == False
                    )\
                    .order_by(ChatHistory.timestamp.desc())\
                    .first()
                
                if latest_chat:
                    chat_id = latest_chat.chat_id
                else:
                    chat_id = chat_manager.create_new_chat(user_id)
            finally:
                db_session.close()

        # Save user's message
        user_message = chat_manager.save_message(
            user_id=user_id,
            chat_id=chat_id,
            message=user_query,
            sender='user'
        )
        print(f"✅ Saved user message: {user_message}")

        # Get chatbot response
        chatbot_instance = load_or_create_chatbot()
        initial_answer, confidence = chatbot_instance.find_best_match(user_query)
        print(f"🎯 DOJ Chatbot Response: {initial_answer} | Confidence: {confidence}")

        # Process with Gemini
        async def process_response():
            response_gen = EnhancedResponseGenerator(
                gemini_api_key=os.environ.get('GEMINI_API_KEY'),
                confidence_threshold=0.8
            )
            final_answer, final_confidence = await response_gen.get_response(
                user_query, initial_answer, confidence
            )
            return final_answer, final_confidence

        # Run in a new event loop
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            final_answer, final_confidence = loop.run_until_complete(process_response())
        finally:
            loop.close()
        
        print(f"🚀 Final Answer: {final_answer} | Confidence: {final_confidence}")

        # Save bot's response in the same chat
        bot_message = chat_manager.save_message(
            user_id=user_id,
            chat_id=chat_id,  # Use the same chat_id
            message=final_answer,
            sender='bot'
        )
        print(f"✅ Saved bot message: {bot_message}")

        return jsonify({
            'answer': final_answer,
            'confidence': final_confidence,
            'status': 'success',
            'chat_id': chat_id,
            'messages': {
                'user_message': user_message,
                'bot_message': bot_message
            }
        })

    except Exception as e:
        print(f"❌ Unexpected Error: {e}")
        return jsonify({
            'error': str(e), 
            'status': 'error',
            'initial_response': initial_answer,
            'initial_confidence': confidence
        }), 500
    
@app.route('/api/chats', methods=['GET'])
def get_chats():
        try:
            user_id = session.get('user_id')
            if not user_id:
                return jsonify({'error': 'Unauthorized'}), 401
            
            chats = chat_manager.get_chat_history(user_id)
            return jsonify({'status': 'success', 'chats': chats})
        except Exception as e:
            return jsonify({'error': str(e)}), 500

@app.route('/api/chats/<int:chat_id>/messages', methods=['GET'])
def get_chat_messages(chat_id):
        try:
            user_id = session.get('user_id')
            if not user_id:
                return jsonify({'error': 'Unauthorized'}), 401
            
            messages = chat_manager.get_chat_messages(user_id, chat_id)
            return jsonify({'status': 'success', 'messages': messages})
        except Exception as e:
            return jsonify({'error': str(e)}), 500

@app.route('/api/messages/<int:message_id>', methods=['PUT'])
def update_message(message_id):
        try:
            user_id = session.get('user_id')
            if not user_id:
                return jsonify({'error': 'Unauthorized'}), 401
            
            data = request.get_json()
            new_message = data.get('message')
            if not new_message:
                return jsonify({'error': 'Message content required'}), 400
            
            updated_message = chat_manager.update_message(user_id, message_id, new_message)
            return jsonify({'status': 'success', 'message': updated_message})
        except Exception as e:
            return jsonify({'error': str(e)}), 500

@app.route('/api/chats/<int:chat_id>', methods=['DELETE'])
def delete_chat(chat_id):
        try:
            user_id = session.get('user_id')
            if not user_id:
                return jsonify({'error': 'Unauthorized'}), 401
            
            success = chat_manager.delete_chat(user_id, chat_id)
            if success:
                return jsonify({'status': 'success'})
            return jsonify({'error': 'Chat not found'}), 404
        except Exception as e:
            return jsonify({'error': str(e)}), 500

@app.route('/api/chats/<int:chat_id>/title', methods=['PUT'])
def update_chat_title(chat_id):
        try:
            user_id = session.get('user_id')
            if not user_id:
                return jsonify({'error': 'Unauthorized'}), 401
            
            data = request.get_json()
            new_title = data.get('title')
            if not new_title:
                return jsonify({'error': 'Title required'}), 400
            
            success = chat_manager.update_chat_title(user_id, chat_id, new_title)
            if success:
                return jsonify({'status': 'success'})
            return jsonify({'error': 'Chat not found'}), 404
        except Exception as e:
            return jsonify({'error': str(e)}), 500

@app.route('/api/chats/new', methods=['POST'])
@login_required
def create_new_chat():
    """Create a new chat session and return the chat ID"""
    try:
        user_id = session.get('user_id')
        if not user_id:
            return jsonify({'error': 'Unauthorized'}), 401

        # ✅ Ensure a new chat ID is created properly
        new_chat_id = chat_manager.create_new_chat(user_id)

        return jsonify({'status': 'success', 'chat_id': new_chat_id, 'title': f'Chat {new_chat_id}'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


if __name__ == "__main__":
    app.run(debug=True)