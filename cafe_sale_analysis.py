import argparse
from pathlib import Path
import pandas as pd

REQUIRED_COLUMNS = (
    "Transaction ID",
    "Item",
    "Quantity",
    "Price Per Unit",
    "Total Spent",
    "Payment Method",
    "Location",
    "Transaction Date"
)

MISSING_TOKENS = ("","ERROR","UNKNOWN")

def to_number(values:pd.Series) -> pd.Series:
    numbers = pd.to_numeric(values,errors="coerce")
    return numbers.mask(numbers.isin([float("inf"),float("-inf")]))

def normalize_missing_text(values:pd.Series) -> pd.Series:
    text = values.astype("string").str.strip()
    return text.mask(text.str.upper().isin(MISSING_TOKENS))




def clean_sales(raw:pd.DataFrame) -> pd.DataFrame:

  missing_columns = [column for column in REQUIRED_COLUMNS if column not in raw]

  if missing_columns:
      raise ValueError("Missing columns:"+",".join(missing_columns))

  cleaned = raw.copy()
  for column in REQUIRED_COLUMNS:
      cleaned[column] = normalize_missing_text(raw[column])
      
  
  quantity = to_number(cleaned["Quantity"])
  valid_quantity = (quantity > 0) & (quantity % 1 == 0)
  quantity = quantity.where(valid_quantity)
  recorded_price = to_number(cleaned["Price Per Unit"]).astype("Float64")
  recorded_total = to_number(cleaned["Total Spent"]).astype("Float64")
  
#   print("is running 3")
  price_summary = recorded_price.groupby(cleaned["Item"]).agg("nunique","min")
  fixed_postive_price = price_summary["nunique"].eq(1) & price_summary["min"].gt(0)
  price_by_item = price_summary.loc[fixed_postive_price,"min"]
  inferred_price = cleaned["item"].map(price_by_item)
  unit_price = recorded_price.fillna(inferred_price)
  
#   print("price_summary",price_summary)
  


def main():
   parser =  argparse.ArgumentParser()
   parser.add_argument("input",nargs="?", type=Path,default=Path("dirty_cafe_sales.csv"))
   parser.add_argument("-o","--output-dir",type=Path)
   args = parser.parse_args()
   output_dir = args.output_dir or args.input.parent / "output" 
   output_csv = output_dir / "clean_cafe_sales.csv"
   chart_dir = output_dir/ "chart"
  
   try:
       if args.input.resolve() == output_csv.resolve:
           raise ValueError("Choose an output folder that will not replace the input CSV.")
       raw = pd.read_csv(args.input,dtype="string",keep_default_na=False)
    #    print("ruuning 1")
       clean_sales(raw)
    #    print("ruuning 2")
   except:
       pass
       
   
   
   
    



if __name__ == "__main__":
    main()

