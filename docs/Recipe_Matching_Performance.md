# Recipe Matching Performance (NFR-05)

**Requirement:** paginated recipe matching has a p95 below 1,000 ms over 100 measured requests.
**Result (December 22, 2026):** p95 **181 ms**, target met.

## Measurement

| Item | Value |
| --- | --- |
| Hardware | AMD Ryzen AI 9 365, 30 GB RAM, Linux |
| Software | MySQL 8.0.46 in Docker with its default 128 MB buffer pool, Python 3.12.13 |
| Data | 5,200 recipes, 51,600 recipe lines, 103,000 pantry lots |
| Member | The largest pantry in the fixture (about 30,000 lots, 20,000 of them usable) |
| Workload | Pages 1–5 of 20 recipes, 2 servings, no dietary tags, so every visible recipe is ranked |

| Warm-up | Samples | Min (ms) | p50 (ms) | p95 (ms) | p99 (ms) | Max (ms) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 100 | 165.63 | 171.27 | 181.32 | 186.46 | 186.69 |

These are database and repository times; page rendering is not included.

## What changed

Earlier reports timed a simplified copy of Q-03 kept in `benchmark.py`. The query the application ran was much slower: about 9.1 s on the same fixture dated to the test day (median of two runs after one warm-up).

- **Cause:** every recipe line was joined to every matching pantry lot to find out whether it would use soon-expiring stock.
- **Fix:** FIFO reaches the first soon-expiring lot only after using all older stock. That amount is now computed once per ingredient, and a line uses expiring stock when it needs more than that. No index or schema change was needed.
- **Check:** old and new queries returned identical results for 595 combinations of member, servings, alert window, and page.
- **Benchmark:** `python manage.py benchmark recipes` now times `RecipeRepository.match_pantry` itself.

`EXPLAIN` shows one full read of `RecipeIngredients`. This is expected, because ranking has to evaluate the lines of every visible recipe. Pantry lots are read through an index on `user_id`.

## Reproduce

Use a disposable database, because the first seed command replaces its data:

```powershell
python manage.py seed functional --reset
python manage.py seed benchmark-pantry --rows 100000
python manage.py seed benchmark-recipes --lines 50000
python manage.py benchmark recipes --requests 100 --warmup 10
```
