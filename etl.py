import pandas as pd
import os
import db

def ingest_csv(file_path: str) -> str:
    """
    Ingests a campaign metrics CSV file.
    Validates columns, cleans data, and loads it into the database.
    Returns the date string representing the loaded data.
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"CSV file not found: {file_path}")
        
    # Load CSV
    df = pd.read_csv(file_path)
    
    # Normalize column names to lowercase for consistency
    df.columns = [col.strip().lower() for col in df.columns]
    
    # Check if this is the Brand Drill Report format
    if 'brand name' in df.columns:
        import re
        dates = re.findall(r'\d{4}-\d{2}-\d{2}', os.path.basename(file_path))
        target_date = dates[-1] if dates else pd.Timestamp.now().strftime("%Y-%m-%d")
        
        rename_map = {
            'brand name': 'brand',
            'clicks': 'clicks',
            'conversions': 'conversions',
            'pub revenue': 'spend',
            'gross revenue': 'revenue'
        }
        df = df.rename(columns=rename_map)
        
        # Fill missing dimensions
        df['date'] = target_date
        df['publisher'] = 'Direct'
        df['platform'] = 'All'
        df['country'] = 'US'
        
        # Parse numeric columns securely
        df['clicks'] = pd.to_numeric(df['clicks'], errors='coerce').fillna(0).astype(int)
        df['conversions'] = pd.to_numeric(df['conversions'], errors='coerce').fillna(0).astype(int)
        df['spend'] = pd.to_numeric(df['spend'], errors='coerce').fillna(0.0).astype(float)
        df['revenue'] = pd.to_numeric(df['revenue'], errors='coerce').fillna(0.0).astype(float)
        
        # Estimate impressions (assuming standard 5% CTR baseline: impressions = clicks * 20)
        df['impressions'] = (df['clicks'] * 20).astype(int)
        
        # Filter down to expected schema columns
        required_cols = ['date', 'publisher', 'brand', 'platform', 'country', 'impressions', 'clicks', 'conversions', 'spend', 'revenue']
        df = df[required_cols]
    else:
        # Verify required columns exist for the default format
        required_cols = ['date', 'publisher', 'brand', 'platform', 'country', 'impressions', 'clicks', 'conversions', 'spend', 'revenue']
        missing_cols = [col for col in required_cols if col not in df.columns]
        if missing_cols:
            raise ValueError(f"Missing required columns in CSV: {missing_cols}")
            
        # Clean up dimensions and fill NaNs
        df['date'] = df['date'].astype(str)
        df['publisher'] = df['publisher'].astype(str).str.strip()
        df['brand'] = df['brand'].astype(str).str.strip()
        df['platform'] = df['platform'].astype(str).str.strip()
        df['country'] = df['country'].astype(str).str.strip()
        
        # Clean up metrics and convert to appropriate types
        df['impressions'] = pd.to_numeric(df['impressions'], errors='coerce').fillna(0).astype(int)
        df['clicks'] = pd.to_numeric(df['clicks'], errors='coerce').fillna(0).astype(int)
        df['conversions'] = pd.to_numeric(df['conversions'], errors='coerce').fillna(0).astype(int)
        df['spend'] = pd.to_numeric(df['spend'], errors='coerce').fillna(0.0).astype(float)
        df['revenue'] = pd.to_numeric(df['revenue'], errors='coerce').fillna(0.0).astype(float)
        
        # Filter out empty date rows
        df = df[df['date'].str.len() > 0]
        
        if df.empty:
            raise ValueError("The provided CSV file contains no valid rows of data.")
            
        # Retrieve the target date
        target_date = df['date'].iloc[0]
    
    # Initialize the DB tables (if not already done)
    db.init_db()
    
    # Save metrics to the database
    db.save_metrics(df, target_date)
    
    return target_date

