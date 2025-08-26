import requests
from bs4 import BeautifulSoup
import pandas as pd
import os
import time
import re
from urllib.parse import urljoin

class NFLDraftScraper:
    def __init__(self, output_folder="op", delay=1):
        self.output_folder = output_folder
        self.delay = delay
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })
        
        # Create output folder if it doesn't exist
        if not os.path.exists(self.output_folder):
            os.makedirs(self.output_folder)
    
    def clean_text(self, text):
        """Clean and normalize text data"""
        if not text:
            return ""
        
        # Remove extra whitespace and newlines
        text = re.sub(r'\s+', ' ', text.strip())
        
        # Remove citation markers like [1], [2], etc.
        text = re.sub(r'\[\d+\]', '', text)
        
        # Remove other common wiki markup
        text = re.sub(r'\(.*?\)', lambda m: m.group(0) if len(m.group(0)) < 20 else '', text)
        
        return text.strip()
    
    def extract_table_data(self, table):
        """Extract data from a Wikipedia table"""
        if not table:
            return None
        
        rows = []
        headers = []
        
        # Extract headers
        header_row = table.find('tr')
        if header_row:
            header_cells = header_row.find_all(['th', 'td'])
            headers = [self.clean_text(cell.get_text()) for cell in header_cells]
            
            # Filter out empty headers
            headers = [h if h else f"Column_{i+1}" for i, h in enumerate(headers)]
        
        # Extract data rows
        data_rows = table.find_all('tr')[1:]  # Skip header row
        
        for row in data_rows:
            cells = row.find_all(['td', 'th'])
            if len(cells) > 0:  # Skip empty rows
                row_data = []
                for cell in cells:
                    # Handle cells with links (get the text)
                    cell_text = self.clean_text(cell.get_text())
                    row_data.append(cell_text)
                
                # Pad row to match header length
                while len(row_data) < len(headers):
                    row_data.append("")
                
                # Truncate if row is longer than headers
                row_data = row_data[:len(headers)]
                rows.append(row_data)
        
        if not rows:
            return None
        
        # Create DataFrame
        df = pd.DataFrame(rows, columns=headers)
        
        # Clean up the DataFrame
        df = df.replace('', pd.NA).dropna(how='all')  # Remove completely empty rows
        df = df.reset_index(drop=True)
        
        return df
    
    def fetch_page(self, url):
        """Fetch and parse a webpage"""
        try:
            print(f"Fetching: {url}")
            response = self.session.get(url, timeout=30)
            response.raise_for_status()
            
            soup = BeautifulSoup(response.content, 'html.parser')
            return soup
            
        except requests.RequestException as e:
            print(f"Error fetching {url}: {e}")
            return None
    
    def find_draft_tables_sequential(self, soup):
        """Find all potential NFL draft tables in the exact order they appear on the page"""
        # Look for tables with various classes that might contain draft data
        # Use soup.find_all to maintain document order
        table_selectors = [
            'table.wikitable.sortable.plainrowheaders',  # Primary target
            'table.wikitable.sortable',                   # Fallback 1
            'table.wikitable',                            # Fallback 2
        ]
        
        # Get all tables in document order
        all_tables = soup.find_all('table')
        
        # Filter tables that match our criteria
        draft_tables = []
        for table in all_tables:
            # Check if table matches any of our selectors
            table_classes = table.get('class', [])
            table_class_str = ' '.join(table_classes)
            
            # Check if this table matches our criteria
            is_wikitable = 'wikitable' in table_classes
            is_sortable = 'sortable' in table_classes
            has_plainrowheaders = 'plainrowheaders' in table_classes
            
            # Accept tables that match our patterns
            if (is_wikitable and is_sortable and has_plainrowheaders) or \
               (is_wikitable and is_sortable) or \
               (is_wikitable):
                draft_tables.append(table)
        
        return draft_tables
    
    def has_excluded_header(self, df):
        """Check if table has headers that should be excluded"""
        if df is None or len(df) == 0:
            return False
        
        # Check if any column header starts with "Original NFL team"
        headers = [col.strip() for col in df.columns]
        
        for header in headers:
            if header.lower().startswith("original nfl team"):
                return True
        
        return False
    
    def is_draft_table(self, df, table_element):
        """Enhanced logic to determine if a table contains draft data"""
        if df is None or len(df) == 0:
            return False
        
        # First check if this table should be excluded based on headers
        if self.has_excluded_header(df):
            print(f"  Excluding table with 'Original NFL team' header")
            return False
        
        # Check if table has draft-related headers
        headers = [col.lower().strip() for col in df.columns]
        
        # Strong indicators that this is definitely a draft table
        strong_indicators = [
            'pick #', 'pick', 'overall', '#', 'pick no.'
            'nfl team', 'drafted by', 'selected by',
            'player', 'name'
        ]
        
        # Moderate indicators
        moderate_indicators = [
            'round', 'position', 'pos', 'school', 'college', 'university', 'team','pos.'
        ]
        
        # Count indicators
        strong_count = sum(1 for indicator in strong_indicators 
                          if any(indicator in header for header in headers))
        moderate_count = sum(1 for indicator in moderate_indicators 
                            if any(indicator in header for header in headers))
        
        # Decision logic
        # If we have strong indicators, it's likely a draft table regardless of size
        if strong_count >= 1:
            return True
        
        # If we have moderate indicators and some context, it might be a draft table
        if moderate_count >= 2:
            # Check context around the table for draft-related keywords
            context = self.get_table_context(table_element)
            if any(keyword in context.lower() for keyword in ['round', 'draft', 'pick', 'selection']):
                return True
        
        # For very specific case: tables with exactly the right columns
        expected_columns = {'pick #', 'nfl team', 'player', 'position', 'college'}
        if expected_columns.issubset(set(headers)):
            return True
        
        return False
    
    def get_table_context(self, table_element, look_ahead=3, look_behind=3):
        """Get text context around a table to help with identification"""
        context_text = ""
        
        # Look at previous siblings
        current = table_element.find_previous_sibling()
        count = 0
        while current and count < look_behind:
            if current.name in ['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p']:
                context_text += " " + self.clean_text(current.get_text())
            count += 1
            current = current.find_previous_sibling()
        
        # Look at next siblings
        current = table_element.find_next_sibling()
        count = 0
        while current and count < look_ahead:
            if current.name in ['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p']:
                context_text += " " + self.clean_text(current.get_text())
            count += 1
            current = current.find_next_sibling()
        
        return context_text
    
    def get_table_heading(self, table_element):
        """Extract heading/title for a table from surrounding elements"""
        # Look for headings that precede the table
        current = table_element.find_previous_sibling()
        count = 0
        
        while current and count < 5:  # Check up to 5 previous elements
            if current.name in ['h1', 'h2', 'h3', 'h4', 'h5', 'h6']:
                heading_text = self.clean_text(current.get_text())
                if heading_text and len(heading_text) < 200:  # Reasonable heading length
                    return heading_text
                break
            elif current.name == 'p':
                # Sometimes headings are in paragraph tags
                text = self.clean_text(current.get_text())
                if text and ('round' in text.lower() or 'draft' in text.lower()) and len(text) < 100:
                    return text
            count += 1
            current = current.find_previous_sibling()
        
        # If no specific heading found, try to construct one from round info
        round_info = self.extract_round_from_context(table_element)
        if round_info:
            return f"Round {round_info}"
        
        return "Draft Table"
    
    def extract_round_from_context(self, table_element):
        """Extract round information from the context around the table"""
        # Look for headings that might indicate the round
        current = table_element.find_previous_sibling()
        count = 0
        
        while current and count < 3:  # Check up to 3 previous elements
            if current.name in ['h2', 'h3', 'h4']:
                text = current.get_text().lower()
                # Look for round patterns
                round_match = re.search(r'round\s+(\d+)', text)
                if round_match:
                    return int(round_match.group(1))
                
                # Look for specific round words
                round_words = {
                    'first': 1, '1st': 1,
                    'second': 2, '2nd': 2,
                    'third': 3, '3rd': 3,
                    'fourth': 4, '4th': 4,
                    'fifth': 5, '5th': 5,
                    'sixth': 6, '6th': 6,
                    'seventh': 7, '7th': 7,
                    'eighth': 8, '8th': 8,
                    'ninth': 9, '9th': 9,
                    'tenth': 10, '10th': 10
                }
                
                for word, num in round_words.items():
                    if word in text and 'round' in text:
                        return num
                break
            
            count += 1
            current = current.find_previous_sibling()
        
        return None
    
    def standardize_headers(self, df):
        """Standardize column headers across different table formats"""
        if df is None:
            return df
        
        # Create a copy to avoid modifying the original
        df = df.copy()
        
        # Standard header mappings
        header_mappings = {
            'pick': ['pick', 'overall', 'pick #', '#', 'pick #','pick no.'],
            'round': ['round', 'rnd', 'rd','rnd.'],
            'player': ['player', 'name'],
            'position': ['position', 'pos','pos.'],
            'college': ['school', 'college', 'university'],
            'team': ['team', 'selected by', 'drafted by', 'nfl team'],
            'notes': ['notes', 'note', 'comment']
        }
        
        # Rename columns based on mappings
        new_columns = {}
        for standard_name, variations in header_mappings.items():
            for col in df.columns:
                if col.lower().strip() in variations:
                    new_columns[col] = standard_name
                    break
        
        df = df.rename(columns=new_columns)
        return df
    
    def get_round_column_name(self, df):
        """Find the round column name from various possible representations"""
        if df is None or df.empty:
            return None
        
        round_variations = ['round', 'rnd', 'rd', 'r','rnd.']
        
        for col in df.columns:
            # Clean the column name by removing punctuation and extra spaces
            cleaned_col = re.sub(r'[^\w\s]', '', col.lower().strip())
            
            if cleaned_col in round_variations:
                return col
        
        return None
    
    def normalize_round_column(self, df):
        """Normalize the Round column to ensure consistent data types"""
        if df is None or 'Round' not in df.columns:
            return df
        
        df = df.copy()
        
        # Convert Round column values to integers where possible, otherwise keep as cleaned strings
        def convert_round_value(value):
            if pd.isna(value):
                return value
            try:
                # Try to convert to int (handles floats like 1.0 -> 1)
                return int(float(str(value)))
            except (ValueError, TypeError):
                # If conversion fails, keep as cleaned string
                cleaned = str(value).strip()
                # If it's just whitespace or empty, return None
                if not cleaned:
                    return None
                return cleaned
        
        # Apply conversion
        df['Round'] = df['Round'].apply(convert_round_value)
        
        # Remove any null values that resulted from empty strings
        df = df.dropna(subset=['Round'])
        
        return df
    
    def get_last_round_value(self, df, round_col_name):
        """Get the last (maximum) round value from the round column"""
        if df is None or df.empty or round_col_name is None:
            return None
        
        try:
            # Get all non-null values from the round column
            round_values = df[round_col_name].dropna()
            
            if len(round_values) == 0:
                return None
            
            # Convert to numeric and find max
            numeric_rounds = []
            for val in round_values:
                try:
                    numeric_rounds.append(int(float(str(val))))
                except (ValueError, TypeError):
                    continue
            
            if numeric_rounds:
                return max(numeric_rounds)
            else:
                return None
                
        except Exception as e:
            print(f"  Warning: Could not extract round values: {e}")
            return None

    def create_sequential_output(self, valid_tables):
        """Create output by processing tables in sequential order, using existing Round values and incrementing properly"""
        if not valid_tables:
            return None
        
        if len(valid_tables) == 1:
            # For single table, preserve existing Round column or add Round=1
            df = valid_tables[0]['data'].copy()
            
            round_col_name = self.get_round_column_name(df)
            if round_col_name:
                # Rename the existing round column to 'Round'
                if round_col_name != 'Round':
                    df = df.rename(columns={round_col_name: 'Round'})
                print(f"  Single table '{valid_tables[0]['heading']}' has existing round column '{round_col_name}'")
            else:
                # Add Round column with value 1
                df.insert(0, 'Round', 1)
                print(f"  Added Round column with value 1 to single table: {valid_tables[0]['heading']}")
            
            return df
        
        # For multiple tables, process them in webpage order and increment based on previous table's max round
        combined_dfs = []
        current_round = 1  # Start with round 1
        
        for i, section in enumerate(valid_tables):
            df = section['data'].copy()
            
            # Check if table has existing round column
            round_col_name = self.get_round_column_name(df)
            
            if round_col_name:
                # Table has a round column, preserve it but standardize the name
                if round_col_name != 'Round':
                    df = df.rename(columns={round_col_name: 'Round'})
                
                # Get the last round value to update current_round for next table
                last_round = self.get_last_round_value(df, 'Round')
                if last_round is not None:
                    print(f"  Table '{section['heading']}' has existing round column '{round_col_name}', last round: {last_round}")
                    # Update current_round for next table
                    current_round = last_round + 1
                else:
                    print(f"  Table '{section['heading']}' has round column '{round_col_name}' but no valid round values")
                    # If we can't determine the last round, increment by 1 anyway
                    current_round += 1
            else:
                # Add Round column with current_round value
                df.insert(0, 'Round', current_round)
                print(f"  Added Round column with value {current_round} to table: {section['heading']}")
                # Update current_round for next table
                current_round += 1
            
            # Add section identifier
            df.insert(0, 'Section', section['heading'])
            combined_dfs.append(df)
        
        # Get all unique column names from all dataframes
        all_columns = set()
        for df in combined_dfs:
            all_columns.update(df.columns)
        
        # Preserve the order of the first table's columns
        if combined_dfs:
            first_df_columns = combined_dfs[0].columns.tolist()
            
            # Identify columns not present in the first table
            remaining_columns = [col for col in all_columns if col not in first_df_columns]
            
            # Combine the lists to get the final order
            column_order = first_df_columns + sorted(remaining_columns)
            
            # Ensure 'Section' and 'Round' are at the beginning
            if 'Round' in column_order:
                column_order.remove('Round')
            if 'Section' in column_order:
                column_order.remove('Section')
            
            column_order.insert(0, 'Round')
            column_order.insert(0, 'Section')
            
            # Remove duplicates if any
            column_order = list(dict.fromkeys(column_order))
            
            aligned_dfs = []
            for df in combined_dfs:
                df_aligned = df.copy()
                
                # Add missing columns with empty values
                for col in all_columns:
                    if col not in df_aligned.columns:
                        df_aligned[col] = ''
                
                # Reorder columns to match the new standard order
                existing_columns = [col for col in column_order if col in df_aligned.columns]
                df_aligned = df_aligned[existing_columns]
                
                aligned_dfs.append(df_aligned)

            # Concatenate all aligned dataframes
            final_df = pd.concat(aligned_dfs, ignore_index=True)
            
            # Normalize the Round column to ensure consistent data types
            final_df = self.normalize_round_column(final_df)
            
            # Debug: Print summary
            print(f"  Final combined dataframe shape: {final_df.shape}")
            print(f"  Columns: {list(final_df.columns)}")
            if 'Round' in final_df.columns:
                try:
                    # Get unique round values and handle mixed types
                    round_values = final_df['Round'].dropna().unique()
                    # Convert to list for sorting, handling mixed types
                    round_list = []
                    for val in round_values:
                        try:
                            round_list.append(int(float(str(val))))
                        except (ValueError, TypeError):
                            round_list.append(str(val))
                    
                    # Sort numeric values separately from string values
                    numeric_rounds = [r for r in round_list if isinstance(r, int)]
                    string_rounds = [r for r in round_list if isinstance(r, str)]
                    
                    sorted_rounds = sorted(numeric_rounds) + sorted(string_rounds)
                    print(f"  Round column values: {sorted_rounds}")
                except Exception as e:
                    print(f"  Round column values (raw): {list(round_values)}")
                    print(f"  Could not sort round values: {e}")
            
            return final_df
        
        return None
    
    def scrape_year(self, year):
        """Scrape NFL draft data for a specific year"""
        url = f"https://en.wikipedia.org/wiki/{year}_NFL_draft"
        
        soup = self.fetch_page(url)
        if not soup:
            return False
        
        # Get tables in sequential order
        tables = self.find_draft_tables_sequential(soup)
        
        if not tables:
            print(f"No tables found for {year}")
            return False
        
        print(f"Found {len(tables)} potential tables for {year} (processing in sequential order)")
        
        # Extract data from all potential draft tables in order
        valid_tables = []
        
        for i, table in enumerate(tables):
            df = self.extract_table_data(table)
            if df is not None and len(df) > 0:
                # Check if it's a draft table (this includes the exclusion check)
                if self.is_draft_table(df, table):
                    # Standardize headers
                    df = self.standardize_headers(df)
                    
                    # Get table heading
                    table_heading = self.get_table_heading(table)
                    
                    valid_tables.append({
                        'heading': table_heading,
                        'data': df,
                        'index': i
                    })
                    
                    print(f"  Table {i+1}: '{table_heading}' - {len(df)} records")
        
        if not valid_tables:
            print(f"No draft-specific tables identified for {year}")
            # Fallback: try to find the largest reasonable table
            largest_table = None
            max_rows = 0
            
            for table in tables:
                df = self.extract_table_data(table)
                if df is not None and len(df) > max_rows:
                    # Check exclusion criteria for fallback too
                    if not self.has_excluded_header(df):
                        # Basic check: must have at least some reasonable columns
                        headers = [col.lower() for col in df.columns]
                        if any(keyword in ' '.join(headers) for keyword in ['player', 'pick', 'team', 'position']):
                            largest_table = df
                            max_rows = len(df)
            
            if largest_table is not None:
                filename = os.path.join(self.output_folder, f"{year}_nfl_draft.csv")
                largest_table.to_csv(filename, index=False)
                print(f"Saved fallback table with {len(largest_table)} records for {year}")
                return True
            else:
                print(f"No suitable fallback table found for {year}")
                return False
        
        # Process tables in sequential order
        print(f"Processing {len(valid_tables)} valid tables in sequential order")
        
        if len(valid_tables) == 1:
            # Single table - straightforward save with Round=1
            final_df = self.create_sequential_output(valid_tables)
            filename = os.path.join(self.output_folder, f"{year}_nfl_draft.csv")
            final_df.to_csv(filename, index=False)
            print(f"Saved {len(final_df)} records for {year} (single table)")
            
        else:
            # Multiple tables - combine in sequential order
            final_df = self.create_sequential_output(valid_tables)
            if final_df is not None:
                filename = os.path.join(self.output_folder, f"{year}_nfl_draft.csv")
                final_df.to_csv(filename, index=False)
                total_records = sum(len(section['data']) for section in valid_tables)
                print(f"Saved {len(valid_tables)} sequential tables with {total_records} total records for {year}")
            else:
                print(f"Failed to create sequential output for {year}")
                return False
        
        return True
    
    def scrape_all_years(self, start_year=1936, end_year=2025):
        """Scrape NFL draft data for all years in range"""
        successful = 0
        failed = 0
        
        print(f"Starting scrape for years {start_year} to {end_year}")
        print(f"Output folder: {self.output_folder}")
        print("-" * 50)
        
        for year in range(start_year, end_year + 1):
            try:
                print(f"\nProcessing year {year}...")
                if self.scrape_year(year):
                    successful += 1
                    print(f"✓ Success for {year}")
                else:
                    failed += 1
                    print(f"✗ Failed for {year}")
                
                # Rate limiting - be respectful to Wikipedia
                time.sleep(self.delay)
                
            except KeyboardInterrupt:
                print(f"\nScraping interrupted by user at year {year}")
                break
            except Exception as e:
                print(f"Unexpected error for year {year}: {e}")
                failed += 1
                continue
        
        print("-" * 50)
        print(f"Scraping complete!")
        print(f"Successful: {successful} years")
        print(f"Failed: {failed} years")
        print(f"Files saved in: {os.path.abspath(self.output_folder)}")
    
    def get_summary(self):
        """Get summary of scraped files"""
        if not os.path.exists(self.output_folder):
            print("No output folder found")
            return
        
        files = [f for f in os.listdir(self.output_folder) if f.endswith('.csv')]
        
        if not files:
            print("No CSV files found")
            return
        
        print(f"\nFound {len(files)} CSV files:")
        
        total_records = 0
        for file in sorted(files):
            filepath = os.path.join(self.output_folder, file)
            try:
                df = pd.read_csv(filepath)
                records = len(df)
                total_records += records
                print(f"  {file}: {records} records")
            except Exception as e:
                print(f"  {file}: Error reading file - {e}")
        
        print(f"\nTotal records across all files: {total_records}")


def main():
    """Main function to run the scraper"""
    print("Fixed NFL Draft Table Scraper (Sequential Processing)")
    print("=" * 70)
    
    # Initialize scraper
    scraper = NFLDraftScraper(output_folder="op", delay=1)
    
    # Option to scrape specific years or all years
    choice = input("Enter 'a' for all years (1936-2025), 's' for specific year, or 't' to test 1942: ").lower().strip()
    
    if choice == 's':
        try:
            year = int(input("Enter year (1936-2025): "))
            if 1936 <= year <= 2025:
                scraper.scrape_year(year)
            else:
                print("Year must be between 1936 and 2025")
        except ValueError:
            print("Invalid year entered")
    elif choice == 't':
        # Test with 1942 specifically
        scraper.scrape_year(1942)
    else:
        # Scrape all years
        scraper.scrape_all_years(1936, 2025)
    
    # Show summary
    scraper.get_summary()


if __name__ == "__main__":
    main()