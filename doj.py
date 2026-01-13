import torch
from transformers import AutoTokenizer, AutoModel
import numpy as np
from sklearn.metrics.pairwise import cosine_similarity
import json
import logging
import re
import random
from typing import List, Dict, Tuple
from nltk.tokenize import word_tokenize
from nltk.corpus import stopwords
from nltk.stem import WordNetLemmatizer
import nltk

class EnhancedDOJChatbot:
    def __init__(self, model_name='bert-base-uncased', min_confidence_threshold=0.5, min_query_length=3):
        """
        Initialize the chatbot with enhanced configuration and input validation
        
        Args:
            model_name (str): Pretrained transformer model name
            min_confidence_threshold (float): Minimum confidence score for accepting an answer
            min_query_length (int): Minimum number of meaningful characters in a query
        """
        self.device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
        self.tokenizer = AutoTokenizer.from_pretrained(model_name)
        self.model = AutoModel.from_pretrained(model_name).to(self.device)
        self.qa_pairs = []
        self.question_embeddings = None
        self.question_keywords = {}
        
        # Configuration parameters
        self.min_confidence_threshold = min_confidence_threshold
        self.min_query_length = min_query_length
        
        # Initialize NLTK components
        try:
            nltk.download('punkt', quiet=True)
            nltk.download('stopwords', quiet=True)
            nltk.download('wordnet', quiet=True)
        except Exception as e:
            logging.warning(f"NLTK download failed: {e}")
            
        self.lemmatizer = WordNetLemmatizer()
        self.stop_words = set(stopwords.words('english'))
        
        # Logging configuration
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(levelname)s - %(message)s',
            handlers=[
                logging.StreamHandler(),
                logging.FileHandler('enhanced_doj_chatbot.log')
            ]
        )
        
    def normalize_text(self, text: str) -> str:
        """Normalize text by removing special characters and extra whitespace"""
        text = re.sub(r'[^\w\s]', ' ', str(text).lower())
        return ' '.join(text.split())

    def extract_keywords(self, text: str):
        """Extract important keywords from text with improved preprocessing"""
        text = self.normalize_text(text)
        tokens = word_tokenize(text)
        
        keywords = []
        for token in tokens:
            if token not in self.stop_words:
                lemma = self.lemmatizer.lemmatize(token)
                keywords.append(lemma)
                
        return keywords

    def preprocess_data(self, data: List[Dict]) -> List[Dict]:
        """Preprocess and categorize the QA pairs with improved keyword extraction"""
        processed_data = []
        for qa in data:
            question = str(qa.get('question', '')).strip() if qa.get('question') is not None else ''
            answer = str(qa.get('answer', '')).strip() if qa.get('answer') is not None else ''
            
            if question and answer:
                normalized_question = self.normalize_text(question)
                keywords = self.extract_keywords(question)
                variants = self.generate_question_variants(normalized_question)
                
                processed_qa = {
                    'question': question,
                    'normalized_question': normalized_question,
                    'answer': answer,
                    'keywords': keywords,
                    'variants': variants,
                    'category': self.categorize_question(question)
                }
                processed_data.append(processed_qa)
                
                # Store keywords for quick lookup
                for keyword in keywords:
                    if keyword not in self.question_keywords:
                        self.question_keywords[keyword] = []
                    self.question_keywords[keyword].append(len(processed_data) - 1)
                    
        return processed_data
    

    def generate_question_variants(self, question: str) -> List[str]:
        """Generate different variants of the question"""
        variants = {question}  # Original question
        
        # Remove question words if present
        question_words = {'what', 'where', 'when', 'who', 'how', 'why', 'which', 'is', 'are', 'was', 'were'}
        tokens = question.split()
        if tokens and tokens[0] in question_words:
            variants.add(' '.join(tokens[1:]))
        
        # Add common question word variants
        main_content = ' '.join(tokens[1:]) if tokens and tokens[0] in question_words else question
        for q_word in ['what is', 'what are', 'tell me about', 'describe']:
            variants.add(f'{q_word} {main_content}')
            
        return list(variants)

    def categorize_question(self, question: str) -> str:
        """Categorize the question type"""
        question_lower = self.normalize_text(question)
        
        categories = {
            'procedure': ['how to', 'procedure', 'process', 'steps', 'what is the way', 'guide'],
            'definition': ['what is', 'define', 'meaning', 'what are'],
            'location': ['where', 'location', 'place', 'address'],
            'timing': ['when', 'time', 'duration', 'how long'],
            'documentation': ['document', 'form', 'certificate', 'paper'],
            'legal': ['law', 'legal', 'right', 'regulation', 'rule']
        }
        
        for category, keywords in categories.items():
            if any(keyword in question_lower for keyword in keywords):
                return category
                
        return 'general'
    def validate_query(self, query: str) -> Tuple[bool, str]:
        """
        Comprehensive query validation method
        
        Args:
            query (str): Input query to validate
        
        Returns:
            Tuple[bool, str]: Validation status and error message (if any)
        """
        # Check if query is empty or None
        if not query:
            return False, "Query cannot be empty. Please provide a meaningful question."
        
        # Remove whitespace and convert to string
        query = str(query).strip()
        
        # Check minimum length
        if len(query) < self.min_query_length:
            return False, (
                f"Query is too short. Please provide a question with at least "
                f"{self.min_query_length} meaningful characters."
            )
        
        # Check for overly generic queries
        generic_queries = {'what', 'why', 'how', 'when', 'where', 'which'}
        if query.lower() in generic_queries:
            return False, (
                "Your query is too generic. Please provide a more specific question. "
                "For example, instead of just 'what', ask 'What is a review petition?'"
            )
        
        return True, ""

    def find_best_match(self, query: str) -> Tuple[str, float]:
        """
        Enhanced method to find the best matching answer with robust input validation
        
        Args:
            query (str): The input query to match
        
        Returns:
            Tuple[str, float]: Best matching answer and its confidence score
        """
        try:
            # Validate input query
            is_valid, validation_message = self.validate_query(query)
            if not is_valid:
                return self._generate_guidance_response(validation_message)
            
            # Check if QA pairs are loaded
            if not self.qa_pairs:
                return self._generate_error_response("No QA dataset has been loaded. Please load a dataset first.")
            
            # Perform matching logic (existing implementation)
            normalized_query = self.normalize_text(query)
            query_keywords = self.extract_keywords(query)
            
            query_embedding = self.get_embedding(query)
            relevant_indices = self.get_relevant_qa_pairs(query)
            
            if not relevant_indices:
                return self._generate_guidance_response(
                    "Unable to find relevant answers. Please rephrase your question or provide more context."
                )
            
            # Compute keyword and semantic similarities
            keyword_scores = self._compute_keyword_scores(query_keywords, relevant_indices)
            relevant_embeddings = self.question_embeddings[relevant_indices]
            semantic_similarities = cosine_similarity(query_embedding, relevant_embeddings)[0]
            
            # Dynamic weighting of keyword and semantic scores
            dynamic_keyword_weight = max(0.3, min(0.7, len(query_keywords) * 0.1))
            combined_scores = (
                dynamic_keyword_weight * np.array(keyword_scores) + 
                (1 - dynamic_keyword_weight) * semantic_similarities
            )
            
            best_match_idx = np.argmax(combined_scores)
            best_match_score = combined_scores[best_match_idx]
            actual_idx = relevant_indices[best_match_idx]
            
            # Confidence threshold handling
            if best_match_score >= self.min_confidence_threshold:
                return self.qa_pairs[actual_idx]['answer'], best_match_score
            else:
                return self._generate_guidance_response(
                    f"Low confidence match (score: {best_match_score:.2f}). "
                    "Please refine your question or provide more specific details."
                )
                
        except Exception as e:
            logging.error(f"Matching error: {str(e)}")
            return self._generate_error_response("An unexpected error occurred. Please try again.")
    def _generate_guidance_response(self, message: str, confidence: float = 0.0) -> Tuple[str, float]:
        """
        Generate a helpful guidance response
        
        Args:
            message (str): Guidance message
            confidence (float): Confidence score
        
        Returns:
            Tuple[str, float]: Formatted guidance response
        """
        guidance_prefixes = [
            "Guidance: ",
            "Suggestion: ",
            "Help: ",
            "Recommendation: "
        ]
        
        response_templates = [
            "{prefix}{message}\n\nTo improve your query, consider:",
            "{prefix}{message}\n\nTips for better results:",
            "{prefix}{message}\n\nQuery improvement strategies:"
        ]
        
        query_improvement_tips = [
            "Be more specific in your question",
            "Provide additional context",
            "Use complete sentences",
            "Include key details related to your inquiry"
        ]
        
        # Randomly select prefix, template, and tips
        prefix = random.choice(guidance_prefixes)
        template = random.choice(response_templates)
        tips = random.sample(query_improvement_tips, 2)
        
        formatted_response = template.format(prefix=prefix, message=message)
        formatted_response += "\n" + "\n".join(f"- {tip}" for tip in tips)
        
        return formatted_response, confidence

    def _generate_error_response(self, message: str) -> Tuple[str, float]:
        """
        Generate standardized error responses
        
        Args:
            message (str): Error message
        
        Returns:
            Tuple[str, float]: Formatted error response
        """
        error_prefixes = [
            "Error: ",
            "System Alert: ",
            "Assistance Required: "
        ]
        
        return f"{random.choice(error_prefixes)}{message}", 0.0

    def _compute_keyword_scores(self, query_keywords: List[str], relevant_indices: List[int]) -> List[float]:
        """Compute keyword relevance scores for QA pairs"""
        keyword_scores = []
        for idx in relevant_indices:
            qa_keywords = set(self.qa_pairs[idx]['keywords'])
            query_keyword_set = set(query_keywords)
            
            overlap = len(qa_keywords.intersection(query_keyword_set))
            keyword_importance = overlap / max(len(qa_keywords), len(query_keyword_set))
            
            # Add category matching bonus
            category_match = 0.2 if self._is_category_match(self.qa_pairs[idx]) else 0
            
            keyword_scores.append(keyword_importance + category_match)
        
        return keyword_scores

    def _is_category_match(self, qa_pair: Dict) -> bool:
        """Check if the input QA pair matches the question's category"""
        try:
            return qa_pair['category'] == self.categorize_question(qa_pair['question'])
        except Exception:
            return False

    def _get_low_confidence_response(self, query: str, confidence: float) -> Tuple[str, float]:
        """Generate response for low confidence matches"""
        improvement_suggestions = [
            f"Your question (confidence: {confidence:.2f}) needs more specificity. Could you:",
            "To get a more precise answer, please:",
            "Improve your question by:"
        ]
        
        suggestions = [
            "Use more specific keywords",
            "Provide context or additional details",
            "Ask a more concise question",
            "Use complete sentences",
            "Avoid overly general language"
        ]
        
        response = (
            f"{random.choice(improvement_suggestions)}\n" +
            "\n".join(f"- {suggestion}" for suggestion in random.sample(suggestions, 3))
        )
        
        return response, confidence

    def _get_error_response(self, message: str) -> Tuple[str, float]:
        """Generate standardized error responses"""
        error_messages = [
            f"Error: {message}",
            f"Assistance needed: {message}",
            f"System note: {message}"
        ]
        return random.choice(error_messages), 0.0

    def get_relevant_qa_pairs(self, query: str) -> List[int]:
        """Get relevant QA pairs based on keywords with improved matching"""
        query_keywords = self.extract_keywords(query)
        relevant_indices = set()
        
        # Add direct keyword matches
        for keyword in query_keywords:
            if keyword in self.question_keywords:
                relevant_indices.update(self.question_keywords[keyword])
        
        # Add matches from question variants
        normalized_query = self.normalize_text(query)
        for idx, qa in enumerate(self.qa_pairs):
            if any(variant in normalized_query or normalized_query in variant 
                  for variant in qa['variants']):
                relevant_indices.add(idx)
                
        return list(relevant_indices)

    def get_embedding(self, text: str) -> np.ndarray:
        """Get embedding for text"""
        try:
            inputs = self.tokenizer(text, return_tensors='pt', padding=True, truncation=True, max_length=512)
            inputs = {k: v.to(self.device) for k, v in inputs.items()}
            
            with torch.no_grad():
                outputs = self.model(**inputs)
                embeddings = outputs.last_hidden_state.mean(dim=1)
                
            return embeddings.cpu().numpy()
            
        except Exception as e:
            logging.error(f"Error generating embedding: {str(e)}")
            raise

    def prepare_embeddings(self):
        """Prepare embeddings for all questions"""
        logging.info("Preparing question embeddings...")
        try:
            self.question_embeddings = []
            total = len(self.qa_pairs)
            
            for idx, qa in enumerate(self.qa_pairs, 1):
                embedding = self.get_embedding(qa['question'])
                self.question_embeddings.append(embedding[0])
                
                if idx % 100 == 0:
                    logging.info(f"Processed {idx}/{total} questions...")
                    
            self.question_embeddings = np.array(self.question_embeddings)
            logging.info("Embeddings preparation completed")
            
        except Exception as e:
            logging.error(f"Error preparing embeddings: {str(e)}")
            raise

    def load_dataset(self, filepath: str):
        """Load and preprocess the dataset"""
        logging.info("Loading dataset...")
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            # Add data validation
            if not isinstance(data, list):
                raise ValueError("Dataset must be a list of QA pairs")
                
            for item in data:
                if not isinstance(item, dict):
                    raise ValueError("Each QA pair must be a dictionary")
                if 'question' not in item or 'answer' not in item:
                    raise ValueError("Each QA pair must contain 'question' and 'answer' fields")
            
            self.qa_pairs = self.preprocess_data(data)
            logging.info(f"Loaded and processed {len(self.qa_pairs)} QA pairs")
            
        except json.JSONDecodeError as e:
            logging.error(f"Invalid JSON format in dataset: {str(e)}")
            raise
        except Exception as e:
            logging.error(f"Error loading dataset: {str(e)}")
            raise

def main():
    try:
        chatbot = EnhancedDOJChatbot(
            min_confidence_threshold=0.5, 
            min_query_length=3
        )
        chatbot.load_dataset('test.json')
        chatbot.prepare_embeddings()
        
        print("\nEnhanced DOJ Chatbot is ready! Type 'quit' to exit.")
        while True:
            try:
                query = input("\nYour question: ").strip()
                if query.lower() in ['quit', 'exit', 'bye']:
                    print("Goodbye!")
                    break
                
                answer, confidence = chatbot.find_best_match(query)
                print(f"\nAnswer: {answer}")
                print(f"Confidence: {confidence:.2f}")
                
            except Exception as e:
                logging.error(f"Query processing error: {str(e)}")
                print("An error occurred while processing your query. Please try again.")
                
    except Exception as e:
        logging.critical(f"Chatbot initialization error: {str(e)}")
        print("\nChatbot could not be started. Please check the logs.")

if __name__ == "__main__":
    main()