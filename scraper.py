import os
import re
from datetime import datetime, date
from dateutil import parser
import psycopg2
from psycopg2.extras import RealDictCursor
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.environ.get("DATABASE_URL")

def get_db_connection():
    return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)

def upsert_exam(exam_data: dict):
    """Inserts an exam if it doesn't exist, updates if it does."""
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        sql = """
        INSERT INTO exams (
            title, exam_type, state_name, category, 
            application_start_date, application_last_date, exam_date, 
            total_vacancies, eligibility_criteria, direct_link
        )
        VALUES (
            %(title)s, %(exam_type)s, %(state_name)s, %(category)s,
            %(application_start_date)s, %(application_last_date)s, %(exam_date)s,
            %(total_vacancies)s, %(eligibility_criteria)s, %(direct_link)s
        )
        ON CONFLICT (title, application_last_date) 
        DO UPDATE SET 
            direct_link = EXCLUDED.direct_link,
            total_vacancies = COALESCE(EXCLUDED.total_vacancies, exams.total_vacancies);
        """
        cursor.execute(sql, exam_data)
        conn.commit()
    except Exception as e:
        print(f"Error saving {exam_data.get('title')}: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()

def parse_date_safe(date_str: str) -> date:
    """Attempts to parse varied date strings into a standard date object."""
    try:
        return parser.parse(date_str, dayfirst=True).date()
    except Exception:
        return None

def scrape_upsc_notifications():
    """Scrapes official UPSC recruitment notices."""
    print("Fetching UPSC Active Exams...")
    url = "https://upsc.gov.in/examinations/active-exams"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    
    try:
        response = requests.get(url, headers=headers, timeout=10)
        if response.status_code != 200:
            print("Failed to reach UPSC portal.")
            return

        soup = BeautifulSoup(response.text, "html.parser")
        table = soup.find("table")
        if not table:
            return

        rows = table.find_all("tr")[1:]  # Skip header
        for row in rows:
            cols = [c.get_text(strip=True) for c in row.find_all("td")]
            if len(cols) >= 4:
                title = cols[0]
                start_date = parse_date_safe(cols[1])
                last_date = parse_date_safe(cols[2])

                if title and start_date and last_date:
                    upsert_exam({
                        "title": f"UPSC - {title}",
                        "exam_type": "Central",
                        "state_name": None,
                        "category": "Civil Services",
                        "application_start_date": start_date,
                        "application_last_date": last_date,
                        "exam_date": None,
                        "total_vacancies": None,
                        "eligibility_criteria": "Refer to official UPSC notification circular.",
                        "direct_link": "https://upsc.gov.in/examinations/active-exams"
                    })
    except Exception as e:
        print(f"UPSC scraping error: {e}")

def run_seed_ingestion():
    """
    Ingests initial pan-India baseline for major Central & State exams.
    In production, this is supplemented by live RSS feeds.
    """
    baseline_exams = [
        # Central - SSC
        {
            "title": "SSC Combined Graduate Level (CGL)",
            "exam_type": "Central",
            "state_name": None,
            "category": "Central SSC",
            "application_start_date": "2026-06-24",
            "application_last_date": "2026-07-27",
            "exam_date": "2026-09-15",
            "total_vacancies": 17727,
            "eligibility_criteria": "Bachelor's Degree in any discipline",
            "direct_link": "https://ssc.gov.in"
        },
        # Central - Banking
        {
            "title": "IBPS Probationary Officer (PO/MT XIV)",
            "exam_type": "Central",
            "state_name": None,
            "category": "Banking",
            "application_start_date": "2026-08-01",
            "application_last_date": "2026-08-28",
            "exam_date": "2026-10-19",
            "total_vacancies": 3955,
            "eligibility_criteria": "Graduation Degree in any discipline from a recognized University",
            "direct_link": "https://ibps.in"
        },
        # Central - Railways
        {
            "title": "RRB Non-Technical Popular Categories (NTPC)",
            "exam_type": "Central",
            "state_name": None,
            "category": "Railways",
            "application_start_date": "2026-09-14",
            "application_last_date": "2026-10-13",
            "exam_date": "2026-12-10",
            "total_vacancies": 11558,
            "eligibility_criteria": "12th Pass or Any Graduate Degree depending on post",
            "direct_link": "https://www.rrbchennai.gov.in"
        },
        # State - Tamil Nadu
        {
            "title": "TNPSC Combined Civil Services Examination II (Group 2 & 2A)",
            "exam_type": "State",
            "state_name": "Tamil Nadu",
            "category": "State PSC",
            "application_start_date": "2026-06-20",
            "application_last_date": "2026-07-19",
            "exam_date": "2026-09-28",
            "total_vacancies": 2327,
            "eligibility_criteria": "Bachelor's Degree in any subject",
            "direct_link": "https://www.tnpsc.gov.in"
        },
        # State - Karnataka
        {
            "title": "KPSC Gazetted Probationers Preliminary Examination",
            "exam_type": "State",
            "state_name": "Karnataka",
            "category": "State PSC",
            "application_start_date": "2026-03-04",
            "application_last_date": "2026-04-15",
            "exam_date": "2026-08-27",
            "total_vacancies": 384,
            "eligibility_criteria": "Degree in Arts, Science, or Commerce",
            "direct_link": "https://kpsc.kar.nic.in"
        },
        # State - Maharashtra
        {
            "title": "MPSC Maharashtra Civil Services Gazetted Combined Exam",
            "exam_type": "State",
            "state_name": "Maharashtra",
            "category": "State PSC",
            "application_start_date": "2026-01-05",
            "application_last_date": "2026-01-25",
            "exam_date": "2026-07-06",
            "total_vacancies": 524,
            "eligibility_criteria": "Graduate degree from a recognized university",
            "direct_link": "https://mpsc.gov.in"
        },
        # State - Uttar Pradesh
        {
            "title": "UPPSC Combined State / Upper Subordinate Services (PCS)",
            "exam_type": "State",
            "state_name": "Uttar Pradesh",
            "category": "State PSC",
            "application_start_date": "2026-01-01",
            "application_last_date": "2026-02-02",
            "exam_date": "2026-10-27",
            "total_vacancies": 220,
            "eligibility_criteria": "Bachelor's Degree in any discipline",
            "direct_link": "https://uppsc.up.nic.in"
        }
    ]

    print("Populating baseline pan-India exam data...")
    for exam in baseline_exams:
        upsert_exam(exam)
    print("Baseline population complete.")

if __name__ == "__main__":
    run_seed_ingestion()
    scrape_upsc_notifications()