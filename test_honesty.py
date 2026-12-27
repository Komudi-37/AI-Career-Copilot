from honesty import find_unsupported

orig = "Built 12 endpoints in PostgreSQL and Flask. Cut latency from 420 ms to 180 ms. Handled 40,000 transactions."

print(find_unsupported(orig, "Built 12 endpoints using SQL and Flask"))
print(find_unsupported(orig, "Cut latency by 57% with Redis and Docker"))
print(find_unsupported(orig, "Processed 40K transactions, up 12%"))