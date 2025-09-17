# src/utils.py
import os
import json
import hashlib
import uuid
import logging
from typing import List, Dict, Optional, Any, Union

# file readers
try:
    import pdfplumber
except Exception:
    pdfplumber = None

try:
    import docx
except Exception:
    docx = None

import csv
try:
    import pandas as pd
except Exception:
    pd = None

# chroma (optional — if not installed the chroma bits will warn but rest works)
try:
    import chromadb
    from chromadb.utils import embedding_functions
except Exception:
    chromadb = None
    embedding_functions = None

logger = logging.getLogger(__name__)
if not logger.handlers:
    logging.basicConfig(level=logging.INFO)

# ---------------------------
# Config
# ---------------------------
ROOT_DIR = os.getcwd()
CHUNKS_FILE = os.environ.get("CHUNKS_FILE", os.path.join(ROOT_DIR, "chunks.json"))
CHROMA_DIR = os.environ.get("CHROMA_DIR", os.path.join(ROOT_DIR, "chroma_db"))
# ensure absolute path (helpful when uvicorn's cwd differs)
CHUNKS_FILE = os.path.abspath(CHUNKS_FILE)

# lazy singletons (create when needed)
_chroma_client: Optional[Any] = None
_collection: Optional[Any] = None

# ---------------------------
# Chroma helpers (lazy)
# ---------------------------
def get_chroma_client(persist_dir: str = CHROMA_DIR):
    global _chroma_client
    if _chroma_client is None:
        if chromadb is None:
            logger.warning("chromadb not installed — skipping Chroma client creation")
            return None
        os.makedirs(persist_dir, exist_ok=True)
        # Using PersistentClient (API may vary by chromadb version)
        try:
            _chroma_client = chromadb.PersistentClient(path=persist_dir)
            logger.info("chromadb.PersistentClient created at %s", persist_dir)
        except Exception as e:
            logger.warning("failed to create chromadb client: %s", e)
            _chroma_client = None
    return _chroma_client

def get_collection(name: str = "documents", model_name: str = "all-MiniLM-L6-v2"):
    global _collection
    if _collection is None:
        client = get_chroma_client()
        if client is None or embedding_functions is None:
            logger.warning("Chroma client or embedding function unavailable — collection will be None")
            _collection = None
            return None
        ef = embedding_functions.SentenceTransformerEmbeddingFunction(model_name=model_name)
        _collection = client.get_or_create_collection(name=name, embedding_function=ef)
        logger.info("Chroma collection ready: %s", name)
    return _collection

# ---------------------------
# Readers
# ---------------------------
def read_text(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()

def read_pdf_pages(path: str) -> List[str]:
    """Return list of page texts for a PDF (in order)."""
    pages: List[str] = []
    if pdfplumber is None:
        logger.warning("pdfplumber not available; read_pdf_pages will use fallback plain read")
        raw = read_text(path) if path.lower().endswith(".txt") else ""
        return [raw] if raw else []
    try:
        with pdfplumber.open(path) as pdf:
            for p in pdf.pages:
                try:
                    t = p.extract_text() or ""
                except Exception:
                    t = ""
                pages.append(t)
    except Exception as e:
        logger.warning("read_pdf_pages failed for %s: %s", path, e)
    return pages

def read_docx(path: str) -> str:
    if docx is None:
        logger.warning("python-docx not installed; read_docx returns empty")
        return ""
    try:
        doc = docx.Document(path)
        return "\n".join([p.text for p in doc.paragraphs])
    except Exception as e:
        logger.warning("read_docx failed for %s: %s", path, e)
        return ""

def read_csv(path: str) -> str:
    rows: List[str] = []
    try:
        with open(path, newline="", encoding="utf-8", errors="ignore") as f:
            reader = csv.reader(f)
            for r in reader:
                rows.append(", ".join(r))
    except Exception as e:
        logger.warning("read_csv failed for %s: %s", path, e)
        return ""
    return "\n".join(rows)

def read_excel(path: str) -> str:
    if pd is None:
        logger.warning("pandas not installed; read_excel returns empty")
        return ""
    try:
        df = pd.read_excel(path)
        return df.to_string(index=False)
    except Exception as e:
        logger.warning("read_excel failed for %s: %s", path, e)
        return ""

# ---------------------------
# Chunking
# ---------------------------
def chunk_text(text: str, chunk_size: int = 500, overlap: int = 100) -> List[Dict]:
    if text is None:
        return []
    n = len(text)
    if chunk_size <= 0:
        raise ValueError("chunk_size must be > 0")
    if overlap >= chunk_size:
        overlap = max(0, chunk_size // 5)
    chunks: List[Dict] = []
    start = 0
    i = 0
    while start < n:
        end = min(start + chunk_size, n)
        content = text[start:end].strip()
        if content:
            chunks.append({
                "content": content,
                "start_index": start,
                "end_index": end,
                "overlap_with_previous": i > 0
            })
        if end == n:
            break
        start = end - overlap
        i += 1
    return chunks

# ---------------------------
# Helpers for chunks.json (atomic)
# ---------------------------
def _load_chunks() -> List[Dict]:
    if not os.path.exists(CHUNKS_FILE):
        return []
    try:
        with open(CHUNKS_FILE, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception as e:
        logger.warning("_load_chunks failed: %s", e)
        return []

def _save_chunks(all_docs: List[Dict]):
    tmp = CHUNKS_FILE + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(all_docs, fh, indent=2, ensure_ascii=False)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except Exception:
                pass
        os.replace(tmp, CHUNKS_FILE)
    except Exception as e:
        logger.warning("_save_chunks failed: %s", e)
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass

# public wrapper (server imports this sometimes)
def load_chunks() -> List[Dict]:
    return _load_chunks()

# ---------------------------
# Process / index single file (supports page numbers for PDFs)
# ---------------------------
def process_file(path: str, chunk_size: int = 500, chunk_overlap: int = 100) -> Dict[str, Any]:
    """
    Read file, chunk per-page for PDFs (page number recorded), add to chroma (best-effort),
    and append/replace entry in CHUNKS_FILE.

    Returns: {"document_id": <id>, "chunks": <n_chunks>}
    """
    if not os.path.exists(path):
        raise ValueError(f"File not found: {path}")

    ext = os.path.splitext(path)[1].lower()
    file_name = os.path.basename(path)
    abs_path = os.path.abspath(path)

    # produce list of page_texts (for pdf) or single-item list for others
    pages: List[str] = []
    pages_count = 0
    if ext == ".pdf":
        pages = read_pdf_pages(path)
        pages_count = max(1, len(pages))
    else:
        # non-pdf: read full text as one page (page=1)
        if ext in (".txt", ".md"):
            pages = [read_text(path)]
        elif ext == ".docx":
            pages = [read_docx(path)]
        elif ext == ".csv":
            pages = [read_csv(path)]
        elif ext in (".xls", ".xlsx"):
            pages = [read_excel(path)]
        else:
            pages = [""]
        pages_count = 1

    all_chunks: List[Dict] = []
    for pageno, page_text in enumerate(pages, start=1):
        if not page_text:
            continue
        # naive paragraph split then chunk each paragraph
        paras = [p.strip() for p in page_text.split("\n\n") if p.strip()] or [page_text.strip()]
        for para in paras:
            # chunk paragraph if long
            small_chunks = chunk_text(para, chunk_size=chunk_size, overlap=chunk_overlap)
            if not small_chunks:
                # treat para whole as one chunk
                all_chunks.append({"content": para.strip(), "page": pageno})
            else:
                for sc in small_chunks:
                    all_chunks.append({"content": sc.get("content", "").strip(), "page": pageno})

    if not all_chunks:
        # nothing extracted
        all_chunks = [{"content": f"(no text extracted from {file_name})", "page": 1}]

    # normalize and prepare doc entry
    abs_path = os.path.abspath(path)
    file_id = hashlib.md5(abs_path.encode("utf-8")).hexdigest()[:8]
    doc_entry = {
        "document_id": file_id,
        "file_name": file_name,
        "metadata": {"path": abs_path, "ext": ext},
        "chunks": []
    }

    # add to chroma if available
    col = get_collection()

    added_count = 0
    for idx, ch in enumerate(all_chunks):
        content = ch.get("content", "") or ""
        if not content.strip():
            continue
        chunk_id = f"{file_id}_chunk_{idx+1}"
        record = {
            "chunk_id": chunk_id,
            "content": content,
            "page": int(ch.get("page", 1)),
            "pos": idx
        }
        # try add to chroma collection
        if col is not None:
            try:
                col.add(
                    documents=[record["content"]],
                    ids=[chunk_id],
                    metadatas=[{"document_id": file_id, "file_name": file_name, "page": record["page"]}],
                )
            except Exception as e:
                logger.warning("Failed to add chunk to Chroma for %s: %s", chunk_id, e)
        # append to doc entry
        doc_entry["chunks"].append(record)
        added_count += 1

    # load existing chunks.json and remove any existing doc with same file_name or same path hash
    all_docs = _load_chunks()
    new_docs = [d for d in all_docs if not ((d.get("file_name","").lower() == file_name.lower()) or (d.get("document_id") == file_id))]
    new_docs.append(doc_entry)
    _save_chunks(new_docs)

    logger.info("Indexed %s -> document_id=%s chunks=%d", file_name, file_id, added_count)
    return {"document_id": file_id, "chunks": added_count}

# ---------------------------
# Querying / Retriever
# ---------------------------
def query_chunks(query: str, top_k: int = 3, allow_files: Optional[List[str]] = None) -> List[Dict]:
    """
    Query chroma (if available) and map results to chunks.json; fallback to substring scoring.
    Returns list of {document_id, file_name, metadata, chunk, score, confidence}
    """
    def _log(msg: str, *args):
        try:
            logger.info(msg % args if args else msg)
        except Exception:
            print(msg)

    initial_k = max(30, top_k * 6)
    _log("query_chunks: q=%s initial_k=%d", query, initial_k)

    col = get_collection()
    results = {"ids": [[]], "distances": [[None]]}
    if col is not None:
        try:
            results = col.query(query_texts=[query], n_results=initial_k)
        except Exception as e:
            _log("collection.query failed: %s", e)
            results = {"ids": [[]], "distances": [[None]]}

    ids_list = results.get("ids", [[]])[0] if isinstance(results.get("ids"), list) else []
    dists_list = results.get("distances", [[None]])[0] if isinstance(results.get("distances"), list) else []
    _log("collection.query returned %d ids", len(ids_list))

    all_docs = _load_chunks()
    if not all_docs:
        _log("No chunks.json data")
        return []

    chunk_map: Dict[str, Dict] = {}
    for doc in all_docs:
        for ch in doc.get("chunks", []):
            cid = ch.get("chunk_id")
            if not cid:
                continue
            chunk_map[str(cid)] = {
                "document_id": doc.get("document_id"),
                "file_name": doc.get("file_name"),
                "metadata": doc.get("metadata"),
                "chunk": ch
            }

    matched_candidates: List[Dict] = []
    unknown_ids: List[str] = []
    for idx, cid in enumerate(ids_list):
        key = str(cid)
        if key in chunk_map:
            distance = None
            if idx < len(dists_list):
                distance = dists_list[idx]
            try:
                if distance is None:
                    sim = 0.0
                else:
                    d = float(distance)
                    if d > 1.0:
                        d = min(d, 2.0)
                        sim = 1.0 - (d / 2.0)
                    else:
                        sim = 1.0 - d
                    sim = max(0.0, min(1.0, sim))
            except Exception:
                sim = 0.0
            entry = dict(chunk_map[key])
            entry["_distance"] = distance
            entry["_score"] = sim
            matched_candidates.append(entry)
        else:
            unknown_ids.append(key)

    _log("mapped vector matches: %d unknown_ids: %d", len(matched_candidates), len(unknown_ids))

    # handle allow_files filter
    allowed_doc_ids = None
    if allow_files:
        allow_lower = {s.lower() for s in allow_files if isinstance(s, str)}
        allowed_doc_ids = set()
        for doc in all_docs:
            doc_id = (doc.get("document_id") or "")
            fname = (doc.get("file_name") or "")
            if doc_id.lower() in allow_lower or fname.lower() in allow_lower:
                allowed_doc_ids.add(doc_id)
        if not allowed_doc_ids:
            _log("allow_files provided but no matching document ids found for: %s", allow_files)
            return []
        matched_candidates = [c for c in matched_candidates if c.get("document_id") in allowed_doc_ids]
        _log("after allow_files filter, vector matches: %d", len(matched_candidates))

    # If vector matches exist -> choose dominant doc
    if matched_candidates:
        by_doc: Dict[str, List[Dict]] = {}
        for c in matched_candidates:
            by_doc.setdefault(c.get("document_id"), []).append(c)

        def doc_metric(items: List[Dict]) -> float:
            scores = sorted([it.get("_score", 0.0) for it in items], reverse=True)
            top_n = scores[: min(3, len(scores))]
            mean_top = sum(top_n) / max(1, len(top_n))
            support = min(len(items), 10) / 10.0
            return 0.75 * mean_top + 0.25 * support

        dominant_doc = max(by_doc.items(), key=lambda kv: doc_metric(kv[1]))[0]
        filtered = [c for c in matched_candidates if c.get("document_id") == dominant_doc]
        filtered.sort(key=lambda c: c.get("_score", 0.0), reverse=True)
        selected = filtered[:top_k]

        distances = [s.get("_distance", 1.0) if s.get("_distance") is not None else 1.0 for s in selected]
        norm_dists = [min(max(float(d), 0.0), 2.0) for d in distances]
        mean_dist = sum(norm_dists) / max(1, len(norm_dists))
        conf = 1.0 - (mean_dist / 2.0) if mean_dist > 1.0 else 1.0 - mean_dist
        support_count = len(by_doc.get(dominant_doc, []))
        conf = conf * (0.6 + 0.4 * min(support_count, 10) / 10.0)

        out = []
        for s in selected:
            out.append({
                "document_id": s.get("document_id"),
                "file_name": s.get("file_name"),
                "metadata": s.get("metadata"),
                "chunk": s.get("chunk"),
                "score": float(s.get("_score", 0.0)),
                "confidence": float(conf)
            })
        _log("Returning %d vector-selected chunks from doc %s conf=%.3f", len(out), dominant_doc, conf)
        return out

    # fallback substring search
    _log("No mapped vector matches - using substring fallback")
    flat_chunks: List[Dict] = []
    for doc in all_docs:
        if allowed_doc_ids is not None and doc.get("document_id") not in allowed_doc_ids:
            continue
        for ch in doc.get("chunks", []) or []:
            flat_chunks.append({
                "document_id": doc.get("document_id"),
                "file_name": doc.get("file_name"),
                "metadata": doc.get("metadata"),
                "chunk": ch
            })

    ql = (query or "").lower().strip()
    tokens = [t for t in ql.split() if t]
    scored: List[tuple] = []
    for ch in flat_chunks:
        text = ((ch["chunk"].get("content", "") or "")).lower()
        token_hits = sum(1 for t in tokens if t in text)
        long_match = len(ql) > 6 and ql in text
        score = token_hits + (2 if long_match else 0)
        if score > 0:
            scored.append((score, ch))

    scored.sort(key=lambda x: x[0], reverse=True)
    selected_scored = scored[:top_k]
    if not selected_scored:
        _log("Substring fallback found no matches")
        return []

    max_score = selected_scored[0][0]
    out = []
    for score, ch in selected_scored:
        conf = min(0.95, 0.25 + 0.75 * (score / max_score))
        out.append({
            "document_id": ch.get("document_id"),
            "file_name": ch.get("file_name"),
            "metadata": ch.get("metadata"),
            "chunk": ch["chunk"],
            "score": float(score),
            "confidence": float(conf)
        })
    _log("Returning %d fallback-selected chunks conf range %.3f..%.3f", len(out), out[-1]["confidence"], out[0]["confidence"])
    return out

# ---------------------------
# Bulk reindex helper
# ---------------------------
def reindex_uploads(upload_dir: str = "uploads", chunk_size: int = 500, chunk_overlap: int = 100) -> int:
    if not os.path.exists(upload_dir):
        logger.info("upload_dir not found: %s", upload_dir)
        return 0
    files = sorted([f for f in os.listdir(upload_dir) if os.path.isfile(os.path.join(upload_dir, f))])
    logger.info("Indexing files: %s", files)
    total = 0
    for f in files:
        path = os.path.join(upload_dir, f)
        try:
            res = process_file(path, chunk_size=chunk_size, chunk_overlap=chunk_overlap)
            logger.info("Processed %s -> chunks: %s", f, res.get("chunks"))
            total += res.get("chunks", 0)
        except Exception as e:
            logger.warning("Failed processing %s: %s", f, e)
    logger.info("Total chunks added: %d", total)
    return total

# ---------------------------
# Deletion / reset helpers
# ---------------------------

def clear_chunks_file():
    """
    Completely remove chunks.json (start fresh).
    Use when you want to reindex from scratch.
    """
    try:
        if os.path.exists(CHUNKS_FILE):
            os.remove(CHUNKS_FILE)
            logger.info("Removed chunks file: %s", CHUNKS_FILE)
        # also try to remove chroma DB dir (optional) - BE CAREFUL
        try:
            if os.path.isdir(CHROMA_DIR):
                # do not auto-delete in production - it's a helpful dev convenience
                # os.rmdir only removes empty dirs; use shutil.rmtree if you *really* want full delete
                logger.info("Chroma DB directory present: %s (manual cleanup if needed)", CHROMA_DIR)
        except Exception:
            pass
        return True
    except Exception as e:
        logger.warning("clear_chunks_file failed: %s", e)
        return False


def delete_document(document_id: str, remove_from_chroma: bool = True) -> bool:
    """
    Remove a document entry from chunks.json by document_id (or file_name if doc id not found).
    If remove_from_chroma=True and a chroma collection exists, attempt to remove the vectors for that doc.
    Returns True if something was removed.
    """
    try:
        all_docs = _load_chunks()
        if not all_docs:
            logger.info("delete_document: no chunks present")
            return False

        # find document(s) to remove (match document_id or file_name)
        new_docs = []
        removed_doc_ids = []
        for d in all_docs:
            if str(d.get("document_id")) == str(document_id) or (d.get("file_name") and d.get("file_name").lower() == str(document_id).lower()):
                removed_doc_ids.append(d.get("document_id"))
            else:
                new_docs.append(d)

        if not removed_doc_ids:
            logger.info("delete_document: no matching document for '%s'", document_id)
            return False

        # save updated chunks.json
        _save_chunks(new_docs)
        logger.info("delete_document: removed %d docs matching '%s' from chunks.json", len(removed_doc_ids), document_id)

        # remove from chroma (best-effort)
        if remove_from_chroma:
            col = get_collection()
            if col is not None:
                try:
                    # if chroma supports delete by ids/metadatas - attempt to remove by ids we added earlier
                    # We stored chunk ids like "<docid>_chunk_<n>"
                    ids_to_delete = []
                    for did in removed_doc_ids:
                        # gather ids from previous saved docs (best-effort)
                        # try to load from new_docs? we removed them — so we reconstruct pattern
                        # We'll attempt delete by id prefix (this depends on chroma API)
                        # Try deleting a range of ids (might not exist) to be safe:
                        # NOTE: many chroma versions implement `delete` with `ids=` or `where=...`
                        # We'll attempt both where possible.
                        pass

                    # Preferred: if collection exposes delete with where clause:
                    try:
                        # delete by metadata document_id
                        col.delete(where={"document_id": removed_doc_ids[0]})
                        logger.info("delete_document: requested chroma delete where document_id=%s", removed_doc_ids[0])
                    except Exception:
                        # fallback: attempt to remove ids one-by-one (if you previously tracked them)
                        try:
                            # gather candidate ids from earlier doc's chunks if present in new_docs
                            for d in all_docs:
                                if d.get("document_id") in removed_doc_ids:
                                    for ch in d.get("chunks", []):
                                        if ch.get("chunk_id"):
                                            ids_to_delete.append(ch["chunk_id"])
                            if ids_to_delete:
                                col.delete(ids=ids_to_delete)
                                logger.info("delete_document: requested chroma delete ids (count=%d)", len(ids_to_delete))
                        except Exception as e:
                            logger.warning("delete_document: chroma delete fallback failed: %s", e)
                except Exception as e:
                    logger.warning("delete_document: chroma removal attempt failed: %s", e)

        return True
    except Exception as e:
        logger.exception("delete_document failed: %s", e)
        return False
