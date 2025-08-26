import os
import pandas as pd

folder = "op"

all_columns = set()

for file in os.listdir(folder):
    if file.endswith(".csv"):
        df = pd.read_csv(os.path.join(folder, file), nrows=0)  # only headers
        all_columns.update(df.columns)

print("Unique column headers across all CSVs:")
for col in sorted(all_columns):
    print(col)
