# ai_gemini.py - Gemini AI integration for HR Office Tool
import os
import json
import requests
import re
import time
from typing import Optional
from dotenv import load_dotenv

load_dotenv("id.env")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
if not GEMINI_API_KEY:
    print("[AI_GEMINI] WARNING: GEMINI_API_KEY environment variable not set!")
_wanted = os.getenv("GEMINI_MODEL", "").strip().replace("models/", "")
# Google switched the 1.x and 2.0 models off (2.0 on 1 June 2026); an old name in .env would make every answer fail.
GEMINI_MODEL = "models/" + ("gemini-3.5-flash-lite" if not _wanted or _wanted.startswith(("gemini-1", "gemini-2.0", "gemini-pro")) else _wanted)
GEMINI_API_URL = f"https://generativelanguage.googleapis.com/v1beta/{GEMINI_MODEL}:generateContent"

print(f"[AI_GEMINI] Loaded with model: {GEMINI_MODEL}, API Key present: {bool(GEMINI_API_KEY)}")

# Chat automation patterns
CHAT_PATTERNS = {
    "send_message": [
        r"(?:send|message|text|write to|dm|ping)\s+(?:a\s+)?(?:message\s+)?(?:to\s+)?([a-zA-Z\s]+?)(?:\s+saying|\s+that|\s+with|\s*$)",
        r"(?:message|text|dm|ping)\s+([a-zA-Z\s]+)",
        r"(?:tell|ask)\s+([a-zA-Z\s]+?)(?:\s+that|\s+to|\s*$)",
    ],
    "read_messages": [
        r"(?:read|show|get|check)\s+(?:my\s+)?(?:unread\s+)?messages?(?:\s+from\s+([a-zA-Z\s]+))?",
        r"(?:what|any)\s+(?:new\s+)?messages?(?:\s+from\s+([a-zA-Z\s]+))?",
        r"(?:unread|new)\s+messages?",
    ],
    "read_conversation": [
        r"(?:read|show|get|check)\s+(?:my\s+)?(?:conversation|chat|messages?)\s+(?:with|from)\s+([a-zA-Z\s]+)",
        r"(?:what did|what has)\s+([a-zA-Z\s]+)\s+(?:say|send|write)",
    ],
    "reply": [
        r"(?:reply|respond)\s+(?:to\s+)?([a-zA-Z\s]+?)(?:\s+(?:saying|with|that)\s+(.+))?$",
    ],
}


def detect_chat_intent(question: str) -> dict:
    """Detect if the question is a chat automation command."""
    question_lower = question.lower().strip()
    
    for intent, patterns in CHAT_PATTERNS.items():
        for pattern in patterns:
            match = re.search(pattern, question_lower, re.IGNORECASE)
            if match:
                groups = match.groups()
                return {
                    "intent": intent,
                    "target_name": groups[0].strip() if groups and groups[0] else None,
                    "message_content": groups[1].strip() if len(groups) > 1 and groups[1] else None,
                    "original_question": question
                }
    
    return {"intent": None}


SYSTEM_PROMPT = """You are the HR assistant of an office portal. Answer the question in a few plain sentences.

You do not have any company records, and you must say so instead of guessing when a question needs them: names,
attendance, leave, balances, timesheets, tasks, pay or any number from this company. For those, tell the person to
use the matching page in the portal. You can explain how HR processes usually work and how to use the portal."""


def ask_gemini(question: str) -> dict:
    """Ask Gemini a general question.

    Only the sentence is sent. Records, names, roles and earlier answers are never part of the request (16 plan, A4);
    this function takes nothing else, so nothing else can be passed by mistake.
    """
    try:
        messages = [{"role": "user", "parts": [{"text": f"{SYSTEM_PROMPT}\n\nQuestion: {question}"}]}]

        # Call Gemini API
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": GEMINI_API_KEY or "",  # in a header, so it never shows up in a logged address
        }
        
        payload = {
            "contents": messages,
            "generationConfig": {
                "maxOutputTokens": 1024,
            },
            "safetySettings": [
                {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_MEDIUM_AND_ABOVE"},
                {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_MEDIUM_AND_ABOVE"},
                {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_MEDIUM_AND_ABOVE"},
                {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_MEDIUM_AND_ABOVE"},
            ]
        }
        
        api_url = GEMINI_API_URL
        print(f"[AI_GEMINI] Calling API: {GEMINI_API_URL}")
        
        response = None
        retry_delays = [0.6, 1.2]
        max_attempts = 1 + len(retry_delays)
        for attempt in range(max_attempts):
            response = requests.post(
                api_url,
                headers=headers,
                json=payload,
                timeout=30
            )
            if response.status_code == 200:
                break

            # Retry only for transient rate-limit/server errors
            if response.status_code in (429, 500, 502, 503, 504) and attempt < max_attempts - 1:
                delay = retry_delays[attempt]
                print(f"[AI_GEMINI] Retry {attempt + 1}/{max_attempts - 1} after status {response.status_code} in {delay}s")
                time.sleep(delay)
                continue

            break
        
        print(f"[AI_GEMINI] Response status: {response.status_code}")
        
        if response.status_code != 200:
            error_text = response.text[:500]
            print(f"[AI_GEMINI] Error response: {error_text}")
            if response.status_code == 429:
                clean_error = "Gemini API rate limit reached (RESOURCE_EXHAUSTED)."
            elif 500 <= response.status_code < 600:
                clean_error = f"Gemini service temporary server error ({response.status_code})."
            else:
                clean_error = f"Gemini API request failed ({response.status_code})."
            return {
                "success": False,
                "answer": None,
                "error": clean_error
            }
        
        result = response.json()
        
        # Extract answer from response
        candidates = result.get("candidates", [])
        if not candidates:
            return {
                "success": False,
                "answer": None,
                "error": "No response generated"
            }
        
        content = candidates[0].get("content", {})
        parts = content.get("parts", [])
        answer = parts[0].get("text", "") if parts else ""
        
        return {
            "success": True,
            "answer": answer,
            "error": None
        }
        
    except requests.Timeout:
        return {
            "success": False,
            "answer": None,
            "error": "Request timed out. Please try again."
        }
    except Exception as e:
        return {
            "success": False,
            "answer": None,
            "error": f"Error: {str(e)}"
        }


def quick_answer(question: str, user_name: str = "User") -> str:
    """Quick helper for simple questions."""
    result = ask_gemini(question)
    return result.get("answer") if result.get("success") else (result.get("error") or "Sorry, I couldn't answer that.")
