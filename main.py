from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
import os
import time
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

app = FastAPI(title="Gov Exam Tracker API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DATABASE_URL = os.environ.get("DATABASE_URL")
if not DATABASE_URL:
    raise ValueError("DATABASE_URL not found in environment variables.")

def get_db_connection():
    return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)

ai_client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.environ.get("OPENROUTER_API_KEY"),
)

class UserQuery(BaseModel):
    question: str

@app.get("/")
def read_root():
    return {"message": "Gov Exam Tracker API running on Neon PostgreSQL."}

@app.get("/exams")
def get_exams(
    status: Optional[str] = Query("all", description="Options: 'active', 'upcoming', 'past', 'all'"),
    exam_type: Optional[str] = Query(None, description="'Central' or 'State'"),
    state: Optional[str] = Query(None, description="Filter by state name, e.g. 'Tamil Nadu'"),
    category: Optional[str] = Query(None, description="e.g. 'Banking', 'Civil Services', 'State PSC'")
):
    """
    Dynamically filter exams by lifecycle:
    - active: application window currently open (start <= today <= last)
    - upcoming: application window opens in the future (start > today)
    - past: deadline passed (last < today)
    """
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        query_conditions = ["1=1"]
        params = []

        if status == "active":
            query_conditions.append("application_start_date <= CURRENT_DATE AND application_last_date >= CURRENT_DATE")
        elif status == "upcoming":
            query_conditions.append("application_start_date > CURRENT_DATE")
        elif status == "past":
            query_conditions.append("application_last_date < CURRENT_DATE")

        if exam_type:
            query_conditions.append("LOWER(exam_type) = LOWER(%s)")
            params.append(exam_type)

        if state:
            query_conditions.append("LOWER(state_name) = LOWER(%s)")
            params.append(state)

        if category:
            query_conditions.append("LOWER(category) = LOWER(%s)")
            params.append(category)

        sql = f"""
            SELECT 
                id, 
                title, 
                exam_type, 
                state_name, 
                category,
                application_start_date::text, 
                application_last_date::text, 
                exam_date::text, 
                total_vacancies,
                eligibility_criteria, 
                direct_link,
                CASE 
                    WHEN application_start_date > CURRENT_DATE THEN 'Upcoming'
                    WHEN application_last_date < CURRENT_DATE THEN 'Closed'
                    ELSE 'Active'
                END AS lifecycle_status,
                CASE 
                    WHEN application_last_date >= CURRENT_DATE THEN (application_last_date - CURRENT_DATE)
                    ELSE NULL
                END AS days_remaining
            FROM exams
            WHERE {' AND '.join(query_conditions)}
            ORDER BY 
                CASE 
                    WHEN application_last_date >= CURRENT_DATE THEN 0 
                    ELSE 1 
                END,
                application_last_date ASC;
        """

        cursor.execute(sql, params)
        exams = cursor.fetchall()
        cursor.close()
        conn.close()
        return exams

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/ask-ai")
def ask_ai_agent(query: UserQuery):
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT 
                title, exam_type, state_name, category,
                application_start_date::text, application_last_date::text, exam_date::text,
                total_vacancies, eligibility_criteria, direct_link,
                CASE 
                    WHEN application_start_date > CURRENT_DATE THEN 'Upcoming'
                    WHEN application_last_date < CURRENT_DATE THEN 'Expired/Closed'
                    ELSE 'Active/Open'
                END AS status
            FROM exams;
        """)
        exams_data = cursor.fetchall()
        cursor.close()
        conn.close()

        system_prompt = f"""
        You are a helpful assistant for an Indian government examination tracking portal.
        Today's date context is determined by the database status field ('Active/Open', 'Upcoming', or 'Expired/Closed').

        Use ONLY the following JSON data to answer the user's inquiry:
        {exams_data}

        RULES:
        - If an exam deadline has passed (status 'Expired/Closed'), clearly advise the user that the deadline has elapsed.
        - If an exam is 'Upcoming', state when registration begins.
        - If an exam is 'Active/Open', highlight the last date and direct link.
        - Format answers in concise, clean plain text with simple dashes (-) for bullet points.
        - DO NOT use markdown tables or pipes (|).
        - If no relevant exam data is present, state that the record is not found.
        """

        max_retries = 3
        for attempt in range(max_retries):
            try:
                completion = ai_client.chat.completions.create(
                    model="openrouter/free",
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": query.question}
                    ],
                )
                return {"answer": completion.choices[0].message.content}
            except Exception as api_err:
                if attempt < max_retries - 1:
                    time.sleep(2)
                    continue
                raise api_err

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))