<!-- Written by scripts/build_docs.py. Change the code or that script, not this file. -->

# Levels and ranks

Your level comes from one number: the lifetime **API value** of your usage, meaning what it would cost at API list prices. Tokens don't count directly, because a token from a small model and one from a large model aren't worth the same.

**Doubling your API value is worth three levels.** Early levels go by in an afternoon, later ones take months, and there's no cap.

## Ranks

Each rank is named after something that uses about that much power, more or less.

|  | Rank | Levels | Starts at (API value) |
| --- | --- | --- | ---: |
| <img src="img/rank-1.svg" width="28" height="28" alt=""> | **Spark** | 1 to 4 | $0 |
| <img src="img/rank-5.svg" width="28" height="28" alt=""> | **Pilot Light** | 5 to 9 | $7.60 |
| <img src="img/rank-10.svg" width="28" height="28" alt=""> | **Toaster** | 10 to 14 | $35.00 |
| <img src="img/rank-15.svg" width="28" height="28" alt=""> | **Space Heater** | 15 to 19 | $122 |
| <img src="img/rank-20.svg" width="28" height="28" alt=""> | **Workstation** | 20 to 24 | $398 |
| <img src="img/rank-25.svg" width="28" height="28" alt=""> | **Server Rack** | 25 to 29 | $1,275 |
| <img src="img/rank-30.svg" width="28" height="28" alt=""> | **Data Center** | 30 to 34 | $4,059 |
| <img src="img/rank-35.svg" width="28" height="28" alt=""> | **Substation** | 35 to 39 | $12.9K |
| <img src="img/rank-40.svg" width="28" height="28" alt=""> | **Power Plant** | 40 to 44 | $41K |
| <img src="img/rank-45.svg" width="28" height="28" alt=""> | **National Grid** | 45 to 49 | $130K |
| <img src="img/rank-50.svg" width="28" height="28" alt=""> | **Small Star** | 50 and up | $413K |

## The ladder

| Level | Reached at | To the next level | Rank |
| ---: | ---: | ---: | --- |
| 1 | $0 | $1.30 | Spark |
| 2 | $1.30 | $1.64 | Spark |
| 3 | $2.94 | $2.06 | Spark |
| 4 | $5.00 | $2.60 | Spark |
| 5 | $7.60 | $3.27 | Pilot Light |
| 6 | $10.87 | $4.13 | Pilot Light |
| 7 | $15.00 | $5.20 | Pilot Light |
| 8 | $20.20 | $6.55 | Pilot Light |
| 9 | $26.75 | $8.25 | Pilot Light |
| 10 | $35.00 | $10.40 | Toaster |
| 11 | $45.40 | $13.10 | Toaster |
| 12 | $58.50 | $16.50 | Toaster |
| 13 | $75.00 | $20.79 | Toaster |
| 14 | $95.79 | $26.20 | Toaster |
| 15 | $122 | $33.01 | Space Heater |
| 16 | $155 | $41.59 | Space Heater |
| 17 | $197 | $52.40 | Space Heater |
| 18 | $249 | $66.02 | Space Heater |
| 19 | $315 | $83.17 | Space Heater |
| 20 | $398 | $105 | Workstation |
| 21 | $503 | $132 | Workstation |
| 22 | $635 | $166 | Workstation |
| 23 | $801 | $210 | Workstation |
| 24 | $1,011 | $264 | Workstation |
| 25 | $1,275 | $333 | Server Rack |
| 26 | $1,608 | $419 | Server Rack |
| 27 | $2,027 | $528 | Server Rack |
| 28 | $2,555 | $665 | Server Rack |
| 29 | $3,220 | $838 | Server Rack |
| 30 | $4,059 | $1,056 | Data Center |
| 31 | $5,115 | $1,331 | Data Center |
| 32 | $6,446 | $1,677 | Data Center |
| 33 | $8,122 | $2,113 | Data Center |
| 34 | $10.2K | $2,662 | Data Center |
| 35 | $12.9K | $3,353 | Substation |
| 36 | $16.2K | $4,225 | Substation |
| 37 | $20.5K | $5,323 | Substation |
| 38 | $25.8K | $6,707 | Substation |
| 39 | $32.5K | $8,450 | Substation |
| 40 | $41K | $10.6K | Power Plant |
| 41 | $51.6K | $13.4K | Power Plant |
| 42 | $65K | $16.9K | Power Plant |
| 43 | $81.9K | $21.3K | Power Plant |
| 44 | $103K | $26.8K | Power Plant |
| 45 | $130K | $33.8K | National Grid |
| 46 | $164K | $42.6K | National Grid |
| 47 | $206K | $53.7K | National Grid |
| 48 | $260K | $67.6K | National Grid |
| 49 | $328K | $85.2K | National Grid |
| 50 | $413K | $107K | Small Star |

## Details

- Level *n* needs `5 * (2 ^ ((n - 1) / 3) - 1)` dollars of API value.
- Usage only counts once it has a price. `pt prices` lists models without one and lets you set it.
- If a provider changes its list price, past usage is priced again and your level can move a little.
- Tools that don't record tokens, such as Cursor, add prompts and badges but no API value.
- Levels say how much AI you've run, not how good you are. That's why [quests](quests.md) reward other things.
- If you hide cost on your public profile, your level is hidden too, because it would give the cost away.
