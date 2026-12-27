"""Rebuild the synthetic example using the Python standard library."""
import random
import csv
from pathlib import Path

rng = random.Random(210)
rows = []
for month, count in enumerate([78,92,85,114,98,126,117,139,130,154,177,165],1):
    for _ in range(count):
        region = rng.choices(['South','West','North','East'], [40,28,18,14])[0]
        category = rng.choice(['Electronics','Home','Apparel','Beauty','Sports'])
        channel = rng.choice(['App','Web','Store'])
        sales = round(rng.uniform(300,3800)*(1.9 if category=='Electronics' else 1),2)
        profit = round(sales*rng.uniform(-.04,.35),2)
        days = rng.randint(1,8) if channel!='Store' else 0
        returned = rng.random() < .04 + .35*(days>=6) + .29*(category=='Apparel')
        rows.append([f'R{10001+len(rows)}', f'2025-{month:02}',region,category,channel,
                     sales,profit,days,'Yes' if returned else 'No'])
for idx in rng.sample(range(len(rows)),36):
    rows[idx][rng.choice([2,4,7])] = ''
rows.extend(rng.sample(rows,12))
with (Path(__file__).resolve().parents[1]/'data'/'sample'/'retail_orders.csv').open('w',newline='',encoding='utf-8') as file:
    writer = csv.writer(file)
    writer.writerow(['Order ID','Month','Region','Category','Channel','Sales','Profit','Delivery days','Returned'])
    writer.writerows(rows)
print(len(rows))
