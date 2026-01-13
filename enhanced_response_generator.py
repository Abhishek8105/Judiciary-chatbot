import requests
import logging
from typing import Tuple
import re
import asyncio
import os

class EnhancedResponseGenerator:
    def __init__(self, gemini_api_key: str, confidence_threshold: float = 0.8):
        self.confidence_threshold = confidence_threshold
        self.api_key = gemini_api_key
        self.endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={self.api_key}"

        # Safety keywords for judiciary topic detection
        
        self.judiciary_keywords = {
            'court', 'law', 'judge', 'legal', 'justice', 'lawsuit', 'attorney',
            'judicial', 'defendant', 'plaintiff', 'verdict', 'trial', 'litigation',
            'prosecutor', 'appeal', 'statute', 'jurisdiction', 'testimony',
            'evidence', 'hearing', 'settlement', 'constitution', 'rights', 'bail',
            'fir', 'ipc', 'crpc', 'witness', 'complaint', 'petition',
            'judgement', 'order', 'decree', 'suit', 'plaint', 'accused',
            'victim', 'offence', 'crime', 'section', 'act',
            'penal', 'civil', 'criminal', 'case', 'proceeding', 'counsel',
            'article', 'fundamental', 'directive', 'principle', 'writ', 'habeas',
            'corpus', 'mandamus', 'certiorari', 'prohibition', 'quo warranto',
            'tribunal', 'notary', 'affidavit', 'oath', 'bond', 'remand',
            'summons', 'warrant', 'bailable', 'non-bailable', 'chargesheet',
            'investigation', 'arrest', 'custody', 'interrogation', 'testimony',
            'cross-examination', 'prima facie', 'mens rea', 'actus reus',
            'precedent', 'sub judice', 'plaintiff', 'respondent', 'petitioner',
            'amicus curiae', 'in camera', 'locus standi', 'res judicata',
            'ultra vires', 'public interest litigation', 'plea bargain', 'tribunal',
            'bar council', 'advocate', 'barrister', 'solicitor', 'bench',
            'high court', 'supreme court', 'district court', 'session court',
            'special court', 'juvenile justice', 'family court', 'fast track',
            'domestic violence', 'sexual harassment', 'cyber law', 'narcotics',
            'human rights', 'anti-corruption', 'land dispute', 'property law',
            'intellectual property', 'labour law', 'contract', 'arbitration',
            'conciliation', 'mediation', 'execution', 'injunction'
        }

    def is_judiciary_related(self, query: str) -> Tuple[bool, float]:
        query_words = set(re.findall(r'\w+', query.lower()))
        matches = query_words.intersection(self.judiciary_keywords)

        topic_confidence = len(matches) / len(query_words) if query_words else 0
        is_legal = topic_confidence > 0.2

        logging.debug(f"Topic Detection: {matches} | Confidence: {topic_confidence}")
        return is_legal, topic_confidence

    async def get_safe_response(self, prompt: str, max_retries: int = 3) -> str:
        for attempt in range(max_retries):
            try:
                headers = {
                    "Content-Type": "application/json"
                }
                payload = {
                    "contents": [
                        {
                            "parts": [
                                {
                                    "text": prompt
                                }
                            ]
                        }
                    ]
                }

                response = requests.post(self.endpoint, json=payload, headers=headers)
                response.raise_for_status()

                data = response.json()
                # Extract the generated response text
                if "candidates" in data and data["candidates"]:
                    return data["candidates"][0]["content"]["parts"][0]["text"].strip()

            except Exception as e:
                logging.warning(f"Attempt {attempt + 1} failed: {str(e)}")
                if attempt == max_retries - 1:
                    raise
                prompt = f"Please provide a professional and neutral explanation of: {prompt}"

        return None

    async def get_response(self, query: str, doj_response: str, doj_confidence: float) -> Tuple[str, float]:
        logging.debug(f"Processing Query: {query}")
        logging.debug(f"DOJ Confidence: {doj_confidence}")

        is_legal, topic_confidence = self.is_judiciary_related(query)

        if not is_legal:
            return "I can only assist with legal and judicial matters. Please rephrase your question to focus on legal topics.", 0.0

        try:
            if doj_confidence >= self.confidence_threshold:
                return doj_response, doj_confidence

            elif doj_confidence >= 0.5:
                prompt = f"""
                Please provide a professional and factual legal response to:
                Question: {query}
                Initial Response: {doj_response}
                Focus only on relevant legal information and procedures.
                """

                enhanced_response = await self.get_safe_response(prompt)
                if enhanced_response:
                    return enhanced_response, max(doj_confidence, 0.85)

            else:
                prompt = f"""
                Provide a clear and professional legal explanation for:
                Question: {query}

                Focus only on:
                - Legal definitions and procedures
                - Relevant laws and regulations
                - Standard legal practices
                """

                new_response = await self.get_safe_response(prompt)
                if new_response:
                    return new_response, 0.95

            return doj_response, doj_confidence

        except Exception as e:
            logging.error(f"Error in response generation: {e}")
            return doj_response, doj_confidence

    def format_response(self, response: str, confidence: float) -> str:
        confidence_level = (
            "High" if confidence >= 0.8
            else "Medium" if confidence >= 0.5
            else "Low"
        )

        return f"{response}\n\nConfidence Level: {confidence_level} ({confidence:.2f})"
