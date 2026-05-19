import os
import json
from fastapi import FastAPI, UploadFile, File, Query, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import pandas as pd
import shutil

import db
import etl
import detector
import explainer

app = FastAPI(title="Daily AdTech Anomaly Analyzer")

# Enable CORS for local development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize database on startup
@app.on_event("startup")
def startup_db():
    db.init_db()

@app.post("/api/upload")
async def upload_daily_data(file: UploadFile = File(...)):
    """
    Uploads a campaign performance CSV file, runs ETL to import it,
    detects anomalies, runs AI explainer, and saves them.
    """
    if not file.filename.endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only CSV files are supported.")
        
    # Save the file temporarily
    temp_dir = os.path.join(os.path.dirname(__file__), "temp")
    os.makedirs(temp_dir, exist_ok=True)
    file_path = os.path.join(temp_dir, file.filename)
    
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
        
    try:
        # Run ETL
        target_date = etl.ingest_csv(file_path)
        
        # Run Anomaly Detection rules
        detected = detector.detect_anomalies_for_date(target_date)
        
        # Generate explanations for each anomaly
        for anomaly in detected:
            anomaly["explanation"] = explainer.get_ai_explanation(anomaly)
            
        # Save anomalies
        db.save_anomalies(detected)
        
        # Clean up temp file
        os.remove(file_path)
        
        return {
            "status": "success",
            "message": f"Successfully processed campaign data for {target_date}.",
            "date": target_date,
            "anomalies_count": len(detected)
        }
    except Exception as e:
        # Clean up temp file in case of error
        if os.path.exists(file_path):
            os.remove(file_path)
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/anomalies")
def get_daily_anomalies(date: str = Query(..., description="Date formatted as YYYY-MM-DD")):
    """
    Fetches flagged anomalies for the specified date.
    """
    try:
        return db.get_anomalies(date)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/metrics")
def get_metrics_summary(date: str = Query(..., description="Date formatted as YYYY-MM-DD")):
    """
    Fetches the overview card metrics comparing today vs yesterday.
    """
    try:
        summary = db.get_dashboard_summary(date)
        if not summary:
            return {"message": "No data available for this date."}
        return summary
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/drill")
def drill_down_pivot(
    date: str = Query(..., description="Target date filter"),
    publisher: str = Query(None, description="Optional publisher filter"),
    brand: str = Query(None, description="Optional brand filter"),
    platform: str = Query(None, description="Optional platform filter"),
    country: str = Query(None, description="Optional country filter"),
    group_by: str = Query(..., description="Dimension to group by: publisher, brand, platform, country, or date")
):
    """
    Dynamically groups and filters campaign metrics to support interactive drill-downs.
    """
    valid_groups = ["publisher", "brand", "platform", "country", "date"]
    if group_by not in valid_groups:
        raise HTTPException(status_code=400, detail=f"Invalid group_by dimension. Must be one of {valid_groups}")
        
    conn = db.get_connection()
    
    # Build query safely
    query = f"""
    SELECT {group_by}, 
           SUM(impressions) as impressions,
           SUM(clicks) as clicks,
           SUM(conversions) as conversions,
           SUM(spend) as spend,
           SUM(revenue) as revenue
    FROM campaign_metrics
    WHERE 1=1
    """
    params = []
    
    # Add filters
    if date:
        query += " AND date = ?"
        params.append(date)
    if publisher:
        query += " AND publisher = ?"
        params.append(publisher)
    if brand:
        query += " AND brand = ?"
        params.append(brand)
    if platform:
        query += " AND platform = ?"
        params.append(platform)
    if country:
        query += " AND country = ?"
        params.append(country)
        
    query += f" GROUP BY {group_by}"
    
    try:
        df = pd.read_sql_query(query, conn, params=params)
        conn.close()
        
        if df.empty:
            return []
            
        # Calculate derived metrics
        df['ctr'] = (df['clicks'] / df['impressions']).fillna(0.0)
        df['cpc'] = (df['spend'] / df['clicks']).fillna(0.0)
        df['conv_rate'] = (df['conversions'] / df['clicks']).fillna(0.0)
        df['rpc'] = (df['revenue'] / df['clicks']).fillna(0.0)
        df['margin'] = (df['revenue'] - df['spend']).fillna(0.0)
        df['roi'] = ((df['revenue'] - df['spend']) / df['spend']).fillna(0.0)
        
        # Replace inf values with 0
        df.replace([float('inf'), float('-inf')], 0.0, inplace=True)
        df.fillna(0.0, inplace=True)
        
        return df.to_dict(orient="records")
    except Exception as e:
        conn.close()
        raise HTTPException(status_code=500, detail=str(e))

from pydantic import BaseModel
from fastapi import BackgroundTasks
import sync_publisher

class SyncRequest(BaseModel):
    publisher: str
    days: int = 7

sync_progress = {
    "status": "idle",
    "message": "",
    "publisher": ""
}

def bg_sync_task(publisher: str, days: int):
    global sync_progress
    sync_progress["status"] = "running"
    sync_progress["message"] = f"Initializing sync for '{publisher}' over {days} days..."
    sync_progress["publisher"] = publisher
    
    try:
        # Detect if CDP port is open
        import socket
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(1)
        cdp_active = (sock.connect_ex(('127.0.0.1', 9222)) == 0)
        sock.close()
        
        port = 9222 if cdp_active else None
        sync_publisher.scrape_and_sync(publisher, days, port)
        
        sync_progress["status"] = "done"
        sync_progress["message"] = f"Successfully synced and analyzed {days} days for '{publisher}'."
    except Exception as e:
        sync_progress["status"] = "error"
        sync_progress["message"] = f"Sync failed: {str(e)}"

@app.post("/api/sync")
def trigger_sync(request: SyncRequest, background_tasks: BackgroundTasks):
    global sync_progress
    if sync_progress["status"] == "running":
        raise HTTPException(status_code=400, detail="A sync job is already running.")
        
    background_tasks.add_task(bg_sync_task, request.publisher, request.days)
    return {"status": "accepted", "message": "Sync started in background."}

@app.get("/api/sync/status")
def get_sync_status():
    global sync_progress
    return sync_progress

@app.get("/api/momentum")
def get_momentum(
    date: str = Query(..., description="Target reference date"),
    publisher: str = Query(None, description="Optional publisher filter")
):
    try:
        return db.get_brand_momentum(date, publisher)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/dates")
def get_available_dates():
    """
    Returns list of all unique dates present in the database.
    """
    try:
        conn = db.get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT DISTINCT date FROM campaign_metrics ORDER BY date DESC")
        dates = [r[0] for r in cursor.fetchall()]
        conn.close()
        return dates
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# Mount static folder for serving frontend
static_path = os.path.join(os.path.dirname(__file__), "static")
if os.path.exists(static_path):
    app.mount("/", StaticFiles(directory=static_path, html=True), name="static")

