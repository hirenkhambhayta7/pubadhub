import os
import pandas as pd
import random
import etl
import db

def generate_data():
    # Make directories
    base_dir = os.path.dirname(__file__)
    mock_dir = os.path.join(base_dir, "mock_reports")
    os.makedirs(mock_dir, exist_ok=True)
    
    # Reset DB
    db.init_db()
    db.clear_all_data()
    
    # Real business dimensions
    publishers = ["Cartlinks", "Red Club", "Direct"]
    brands = ["Chewy", "Petco.com", "Walmart", "Shipt", "Kohl's", "AliExpress", "Temu", "DSW", "StubHub", "Shein", "Current", "Hulu"]
    platforms = ["Web", "Mobile", "Tablet"]
    countries = ["US", "IN", "UK", "DE", "CA"]
    
    # Stable performance settings per combination
    dates = [(pd.to_datetime("2026-05-19") - pd.Timedelta(days=i)).strftime("%Y-%m-%d") for i in range(8)]
    dates.reverse() # May 11 to May 19
    
    # 7 baseline dates: May 12 to May 18
    baseline_dates = dates[:-1]
    target_date = dates[-1] # 2026-05-19
    
    print(f"Generating 7 days of baseline history ({baseline_dates[0]} to {baseline_dates[-1]})...")
    
    # Generate baseline data
    for d_str in baseline_dates:
        rows = []
        for pub in publishers:
            for brand in brands:
                for platform in platforms:
                    for country in countries:
                        # Baseline metrics with random variance
                        # We make Direct publisher higher volume
                        multiplier = 2.0 if pub == "Direct" else 1.0
                        
                        impr = int(random.randint(50000, 100000) * multiplier)
                        ctr = random.uniform(0.04, 0.06)
                        clicks = int(impr * ctr)
                        
                        # Conversion rates vary by brand
                        cr = 0.04 # 4% CR
                        if brand == "Walmart": cr = 0.03
                        elif brand == "Temu": cr = 0.02
                        elif brand == "Chewy": cr = 0.05
                        elif brand == "Kohl's": cr = 0.035
                        elif brand == "Petco.com": cr = 0.045
                        elif brand == "StubHub": cr = 0.06 # Highly profitable converter
                        
                        convs = int(clicks * cr)
                        
                        # Spend and revenue
                        cpc = 0.20 # $0.20 per click
                        spend = round(clicks * cpc, 2)
                        
                        # Target RPC
                        rpc = 0.25 # Profit of $0.05 per click
                        if brand == "Walmart": rpc = 0.23
                        elif brand == "Temu": rpc = 0.24
                        elif brand == "Chewy": rpc = 0.30
                        elif brand == "Kohl's": rpc = 0.22
                        elif brand == "Petco.com": rpc = 0.32
                        elif brand == "StubHub": rpc = 0.45 # Payout of $0.45 per click (high margins)
                        
                        revenue = round(clicks * rpc, 2)
                        
                        rows.append({
                            "Date": d_str,
                            "Publisher": pub,
                            "Brand": brand,
                            "Platform": platform,
                            "Country": country,
                            "Impressions": impr,
                            "Clicks": clicks,
                            "Conversions": convs,
                            "Spend": spend,
                            "Revenue": revenue
                        })
                        
        # Save baseline CSV and auto-ingest it to initialize baseline database
        df = pd.DataFrame(rows)
        file_name = f"{d_str}.csv"
        file_path = os.path.join(mock_dir, file_name)
        df.to_csv(file_path, index=False)
        etl.ingest_csv(file_path)
        print(f"Auto-ingested baseline date: {d_str}")
        
    print(f"\nGenerating target date CSV ({target_date}) with 6 engineered anomalies...")
    
    # Generate target date metrics
    rows = []
    for pub in publishers:
        for brand in brands:
            for platform in platforms:
                for country in countries:
                    multiplier = 2.0 if pub == "Direct" else 1.0
                    impr = int(random.randint(50000, 100000) * multiplier)
                    ctr = random.uniform(0.04, 0.06)
                    clicks = int(impr * ctr)
                    
                    cr = 0.04
                    if brand == "Walmart": cr = 0.03
                    elif brand == "Temu": cr = 0.02
                    elif brand == "Chewy": cr = 0.05
                    elif brand == "Kohl's": cr = 0.035
                    elif brand == "Petco.com": cr = 0.045
                    elif brand == "StubHub": cr = 0.06
                    
                    convs = int(clicks * cr)
                    
                    cpc = 0.20
                    spend = round(clicks * cpc, 2)
                    
                    rpc = 0.25
                    if brand == "Walmart": rpc = 0.23
                    elif brand == "Temu": rpc = 0.24
                    elif brand == "Chewy": rpc = 0.30
                    elif brand == "Kohl's": rpc = 0.22
                    elif brand == "Petco.com": rpc = 0.32
                    elif brand == "StubHub": rpc = 0.45
                    
                    revenue = round(clicks * rpc, 2)
                    
                    # Injecting target anomalies
                    # Anomaly 1: Red Club ➔ Temu (Conversions drop of 90%, RPC drops 90%)
                    if pub == "Red Club" and brand == "Temu":
                        convs = int(convs * 0.1) # 90% drop
                        revenue = round(revenue * 0.1, 2) # 90% drop
                        
                    # Anomaly 2: Direct ➔ Shipt (Critical Zero Conversions)
                    elif pub == "Direct" and brand == "Shipt":
                        convs = 0
                        revenue = 0.0
                        
                    # Anomaly 3: Cartlinks ➔ Walmart (CTR drop: click CTR drops > 60%)
                    elif pub == "Cartlinks" and brand == "Walmart":
                        clicks = int(clicks * 0.3) # 70% drop in clicks, CTR falls
                        convs = int(clicks * cr)
                        spend = round(clicks * cpc, 2)
                        revenue = round(clicks * rpc, 2)
                        
                    # Anomaly 4: Red Club ➔ AliExpress (Click Spike of 150% with flat/lower conversions)
                    elif pub == "Red Club" and brand == "AliExpress":
                        clicks = int(clicks * 2.5) # 150% spike
                        spend = round(clicks * cpc, 2) # Spend goes up
                        # conversions stay normal/flat
                        
                    # Anomaly 5: Direct ➔ Chewy (Revenue drops 85%, margin drops)
                    elif pub == "Direct" and brand == "Chewy":
                        revenue = round(revenue * 0.15, 2) # 85% revenue drop, conversions normal
                    
                    # Anomaly 6: StubHub overall traffic contraction and conversions drop
                    elif brand == "StubHub":
                        clicks = int(clicks * 0.05) # 95% traffic contraction
                        convs = 0
                        spend = round(clicks * cpc, 2)
                        revenue = 0.0 # Loss and no conversions
                    
                    rows.append({
                        "Date": target_date,
                        "Publisher": pub,
                        "Brand": brand,
                        "Platform": platform,
                        "Country": country,
                        "Impressions": impr,
                        "Clicks": clicks,
                        "Conversions": convs,
                        "Spend": spend,
                        "Revenue": revenue
                    })
                    
    df = pd.DataFrame(rows)
    target_file_path = os.path.join(mock_dir, f"{target_date}.csv")
    df.to_csv(target_file_path, index=False)
    print(f"Target day's CSV successfully generated: {target_file_path}")
    print("Ready for upload via the dashboard!")

if __name__ == "__main__":
    generate_data()
