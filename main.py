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
    
    def find_draft_tables(self, soup):
        """Find NFL draft tables on the page"""
        # Look for tables with the specific class
        tables = soup.find_all('table', class_='wikitable sortable plainrowheaders')
        
        if not tables:
            # Fallback: look for any wikitable
            tables = soup.find_all('table', class_='wikitable')
        
        return tables
    
    def scrape_year(self, year):
        """Scrape NFL draft data for a specific year"""
        url = f"https://en.wikipedia.org/wiki/{year}_NFL_draft"
        
        soup = self.fetch_page(url)
        if not soup:
            return False
        
        tables = self.find_draft_tables(soup)
        
        if not tables:
            print(f"No suitable tables found for {year}")
            return False
        
        # Try to find the main draft table (usually the first one with substantial data)
        main_table = None
        max_rows = 0
        
        for table in tables:
            df = self.extract_table_data(table)
            if df is not None and len(df) > max_rows:
                main_table = df
                max_rows = len(df)
        
        if main_table is None or len(main_table) == 0:
            print(f"No valid data found for {year}")
            return False
        
        # Save to CSV
        filename = os.path.join(self.output_folder, f"{year}_nfl_draft.csv")
        main_table.to_csv(filename, index=False)
        print(f"Saved {len(main_table)} records for {year} to {filename}")
        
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
                if self.scrape_year(year):
                    successful += 1
                else:
                    failed += 1
                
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
    print("NFL Draft Table Scraper")
    print("=" * 30)
    
    # Initialize scraper
    scraper = NFLDraftScraper(output_folder="op", delay=1)
    
    # Option to scrape specific years or all years
    choice = input("Enter 'a' for all years (1936-2025) or 's' for specific year: ").lower().strip()
    
    if choice == 's':
        try:
            year = int(input("Enter year (1936-2025): "))
            if 1936 <= year <= 2025:
                scraper.scrape_year(year)
            else:
                print("Year must be between 1936 and 2025")
        except ValueError:
            print("Invalid year entered")
    else:
        # Scrape all years
        scraper.scrape_all_years(1936, 2025)
    
    # Show summary
    scraper.get_summary()


if __name__ == "__main__":
    main()