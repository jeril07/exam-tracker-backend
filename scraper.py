import os
import re
import xml.etree.ElementTree as ET
from datetime import date, timedelta
import psycopg2
from psycopg2.extras import RealDictCursor
import requests
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.environ.get("DATABASE_URL")

STATE_BOARD_MAPPINGS = {
    "Andhra Pradesh": ["appsc", "slprb.ap", "ap police", "andhra pradesh"],
    "Assam": ["apsc", "slprb assam", "assam psc", "assam police", "assam"],
    "Bihar": ["bpsc", "bssc", "bpssc", "csbc", "bihar police", "bihar"],
    "Gujarat": ["gpsc", "gsssb", "gpssb", "gujarat police", "gujarat"],
    "Haryana": ["hpsc", "hssc", "haryana police", "haryana"],
    "Karnataka": ["kpsc", "ksp", "kea", "karnataka police", "karnataka"],
    "Kerala": ["kerala psc", "kpsc kerala", "kerala police", "kerala"],
    "Madhya Pradesh": ["mppsc", "mppeb", "mp vyapam", "mp police", "madhya pradesh"],
    "Maharashtra": ["mpsc", "mahapolice", "maharashtra police", "maharashtra"],
    "Odisha": ["opsc", "ossc", "osssc", "odisha police", "odisha"],
    "Punjab": ["ppsc", "psssb", "punjab police", "punjab"],
    "Rajasthan": ["rpsc", "rsmssb", "rajasthan police", "rajasthan"],
    "Tamil Nadu": ["tnpsc", "tnusrb", "tntrb", "tn mrb", "tamil nadu police", "tamil nadu"],
    "Telangana": ["tspsc", "tslprb", "telangana police", "telangana"],
    "Uttar Pradesh": ["uppsc", "upsssc", "upprpb", "up police", "uttar pradesh"],
    "West Bengal": ["wbpsc", "wbprb", "wb police", "west bengal"],
    "Delhi": ["dsssb", "delhi police", "delhi"]
}

def get_db_connection():
    return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)

def detect_exam_metadata(title: str):
    title_lower = title.lower()
    detected_state = None
    
    for state, keywords in STATE_BOARD_MAPPINGS.items():
        if any(re.search(rf"\b{re.escape(k)}\b", title_lower) for k in keywords):
            detected_state = state
            break

    exam_type = "State" if detected_state else "Central"

    if any(k in title_lower for k in ["civil service", "ias", "psc", "group 1", "group 2", "group 4"]):
        category = "Civil Services / State PSC"
    elif any(k in title_lower for k in ["bank", "ibps", "sbi", "rbi", "po", "clerk", "nabard"]):
        category = "Banking"
    elif any(k in title_lower for k in ["railway", "rrb", "ntpc", "alp", "je"]):
        category = "Railways"
    elif any(k in title_lower for k in ["ssc", "cgl", "chsl", "mts", "cpo", "gd"]):
        category = "Staff Selection Commission"
    elif any(k in title_lower for k in ["nda", "cds", "afcat", "army", "navy", "defense"]):
        category = "Defense"
    elif any(k in title_lower for k in ["police", "constable", "sub inspector", "si"]):
        category = "Police"
    elif any(k in title_lower for k in ["tet", "teacher", "pgt", "tgt"]):
        category = "Teaching"
    else:
        category = "General Recruitment"

    return exam_type, detected_state, category

def upsert_exam(exam_data: dict):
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
        ON CONFLICT (title, application_last_date) DO NOTHING;
        """
        cursor.execute(sql, exam_data)
        if cursor.rowcount > 0:
            print(f"✅ Saved: {exam_data['title'][:70]}...")
        conn.commit()
    except Exception as e:
        print(f"❌ DB Error: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()

def scrape_rss_feeds():
    """Scrapes structured XML RSS feeds which bypass HTML blockers."""
    print("\n--- Scraping Real-Time RSS Feeds ---")
    urls = [
        "https://www.freejobalert.com/feed/"
    ]
    
    headers = {"User-Agent": "Mozilla/5.0"}
    
    for url in urls:
        try:
            response = requests.get(url, headers=headers, timeout=15)
            response.raise_for_status()
            
            # Parse the XML response
            root = ET.fromstring(response.content)
            
            # Find all <item> tags in the RSS feed
            items = root.findall('.//item')
            
            if not items:
                print(f"No items found in {url}")
                continue
                
            for item in items:
                title_elem = item.find('title')
                link_elem = item.find('link')
                
                if title_elem is None or link_elem is None:
                    continue
                    
                title = title_elem.text.strip()
                link = link_elem.text.strip()
                
                exam_type, state_name, category = detect_exam_metadata(title)
                
                upsert_exam({
                    "title": title[:250],
                    "exam_type": exam_type,
                    "state_name": state_name,
                    "category": category,
                    "application_start_date": date.today(),
                    "application_last_date": date.today() + timedelta(days=21), # Standard estimated window
                    "exam_date": None,
                    "total_vacancies": None,
                    "eligibility_criteria": "Refer to official notification.",
                    "direct_link": link
                })
        except Exception as e:
            print(f"RSS Scraping error for {url}: {e}")

if __name__ == "__main__":
    print("🚀 Starting RSS Crawler...")
    scrape_rss_feeds()
    print("\n✅ Scraping finished.")