# debug_check_ids.py
import json, os
from src import utils

print("CHUNKS_FILE:", utils.CHUNKS_FILE, "exists:", os.path.exists(utils.CHUNKS_FILE))
with open(utils.CHUNKS_FILE, "r", encoding="utf-8") as fh:
    all_docs = json.load(fh)

all_chunk_ids = set()
for doc in all_docs:
    for ch in doc.get("chunks", []):
        all_chunk_ids.add(ch["chunk_id"])

print("Total chunks in chunks.json:", len(all_chunk_ids))

# Query Chroma for a random small vector search and list returned ids
q = "test"
try:
    res = utils.collection.query(query_texts=[q], n_results=20)
    ids = res.get("ids", [[]])[0]
    dists = res.get("distances", [[None]])[0]
    print("Chroma returned ids count:", len(ids))
    for i, cid in enumerate(ids):
        print(i, cid, "dist=", dists[i] if i < len(dists) else None, "in_chunks_json=", cid in all_chunk_ids)
except Exception as e:
    print("collection.query failed:", e)
0.1