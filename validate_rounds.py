import os
import pandas as pd

# Path to folder containing year-based CSVs
base_path = "/home/vindhya/Desktop/Alonzo/scrape_nfl/op/year.csv"

# Output log files
error_log_rounds = os.path.join(os.path.dirname(base_path), "invalid_round_sequences.csv")
error_log_picks = os.path.join(os.path.dirname(base_path), "invalid_pick_sequences.csv")

bad_round_files = []
bad_pick_files = []

# Valid years
years = list(range(1936, 2026))

# Iterate through only year.csv files
for year in years:
    file_name = f"{year}.csv"
    file_path = os.path.join(base_path, file_name)

    if not os.path.exists(file_path):
        continue  # skip missing years
    
    try:
        df = pd.read_csv(file_path)

        # --- Check if 'round' values are same or increase by 1 ---
        if "round" in df.columns:
            rounds = df["round"].dropna().tolist()
            bad_rows = []
            for i in range(len(rounds)-1):
                if not (rounds[i+1] == rounds[i] or rounds[i+1] == rounds[i] + 1):
                    bad_rows.append(i+2)  # Excel-style row index
            if bad_rows:
                bad_round_files.append({
                    "filename": file_name,
                    "bad_rows": bad_rows
                })

        # --- Check if 'pick' is sequential (always +1) ---
        if "pick" in df.columns:
            picks = df["pick"].dropna().tolist()
            bad_rows = []
            for i in range(len(picks)-1):
                if picks[i+1] != picks[i] + 1:
                    bad_rows.append(i+2)  # Excel-style row index
            if bad_rows:
                bad_pick_files.append({
                    "filename": file_name,
                    "bad_rows": bad_rows
                })

        # --- Always remove Column_1 if exists ---
        if "Column_1" in df.columns:
            df = df.drop(columns=["Column_1"])

        # Save cleaned CSV (overwrite original)
        df.to_csv(file_path, index=False)

    except Exception as e:
        print(f"Error processing {file_name}: {e}")

# Save list of bad round files with row numbers
if bad_round_files:
    pd.DataFrame(bad_round_files).to_csv(error_log_rounds, index=False)
    print(f"Logged {len(bad_round_files)} bad files with round issues to {error_log_rounds}")
else:
    print("All files passed the round sequence check.")

# Save list of bad pick files with row numbers
if bad_pick_files:
    pd.DataFrame(bad_pick_files).to_csv(error_log_picks, index=False)
    print(f"Logged {len(bad_pick_files)} bad files with pick issues to {error_log_picks}")
else:
    print("All files passed the pick sequence check.")
