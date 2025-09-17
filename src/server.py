# src/server.py
import os
import shutil
import logging
from typing import List, Optional

from dotenv import load_dotenv
from fastapi import FastAPI, UploadFile, File, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import httpx
from fastapi import Query

# Import processing + retriever helpers from your utils
from src.utils import process_file, query_chunks, load_chunks, _save_chunks
from motor.motor_asyncio import AsyncIOMotorClient
from datetime import datetime



MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB = os.getenv("MONGO_DB", "botdb")
MONGO_COLLECTION = os.getenv("MONGO_COLLECTION", "data")

mongo_client: AsyncIOMotorClient | None = None
mongo_collection = None

# load env
load_dotenv()
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "meta-llama/llama-4-maverick:free")
OPENROUTER_URL = os.getenv("OPENROUTER_URL", "https://openrouter.ai/api/v1/chat/completions")

# logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Document QA with Page Info")

# ---------------------------
# Mongo (async) - optional persistent conversation store
# ---------------------------
MONGO_URL = os.getenv("MONGO_URL", "mongodb://localhost:27017")
MONGO_DB = os.getenv("MONGO_DB", "botdb")
MONGO_COLL = os.getenv("MONGO_COLL", "conversations")

mongo_client: Optional[AsyncIOMotorClient] = None
mongo_collection = None

@app.on_event("startup")
async def startup_db():
    global mongo_client, mongo_collection
    try:
        mongo_client = AsyncIOMotorClient(MONGO_URL, serverSelectionTimeoutMS=2000)
        # verify connection quickly (non-blocking)
        await mongo_client.admin.command("ping")
        mongo_collection = mongo_client[MONGO_DB][MONGO_COLL]
        logger.info("[INFO] Connected to MongoDB!")
    except Exception as e:
        mongo_client = None
        mongo_collection = None
        logger.warning("[WARN] Could not connect to MongoDB: %s", e)

@app.on_event("shutdown")
async def shutdown_db():
    global mongo_client
    if mongo_client:
        mongo_client.close()
        logger.info("[INFO] Mongo client closed.")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------

@app.on_event("startup")
async def startup_event():
    global mongo_client, mongo_collection
    mongo_client = AsyncIOMotorClient(MONGO_URI)
    db = mongo_client[MONGO_DB]
    mongo_collection = db[MONGO_COLLECTION]
    await mongo_collection.create_index("created_at")
    print("[INFO] Connected to MongoDB!")

@app.on_event("shutdown")
async def shutdown_event():
    global mongo_client
    if mongo_client:
        mongo_client.close()
        print("[INFO] MongoDB connection closed.")

# Helpers
# ---------------------------
def _compose_context_text(candidates: List[dict], max_len_chars: int = 40000) -> str:
    parts = []
    for c in candidates:
        chunk_obj = c.get("chunk", {}) or {}
        if isinstance(chunk_obj, dict):
            content = chunk_obj.get("content") or ""
            page = chunk_obj.get("page")
            heading = chunk_obj.get("heading")
        else:
            content = str(chunk_obj or "")
            page = None
            heading = None
        filename = c.get("file_name") or c.get("document_id") or "unknown"
        header = f"[{filename}"
        if page:
            header += f" - page {page}"
        header += "]"
        if heading:
            header += f" {heading}"
        parts.append(f"{header}\n{content}")
    joined = "\n\n---\n\n".join(parts)
    return joined[:max_len_chars] + ("\n\n[TRUNCATED]" if len(joined) > max_len_chars else "")

def _calc_evidence(question: str, candidates: List[dict]) -> float:
    q_tokens = [t for t in question.lower().split() if t]
    confidences = [float(c.get("confidence", 0.0)) for c in candidates] if candidates else [0.0]
    avg_conf = sum(confidences) / max(1, len(confidences))
    def overlap(chunk_text: str):
        if not chunk_text or not q_tokens:
            return 0.0
        text = chunk_text.lower()
        hits = sum(1 for t in q_tokens if t in text)
        return hits / max(1, len(q_tokens))
    overlaps = []
    for c in candidates:
        chunk_obj = c.get("chunk", {}) or {}
        text = chunk_obj.get("content", "") if isinstance(chunk_obj, dict) else str(chunk_obj or "")
        overlaps.append(overlap(text))
    max_overlap = max(overlaps) if overlaps else 0.0
    return 0.6 * avg_conf + 0.4 * max_overlap

def _build_source_list(candidates: List[dict]) -> List[str]:
    sources = []
    seen = set()
    for c in candidates:
        fname = c.get("file_name") or c.get("document_id") or "unknown"
        chunk_obj = c.get("chunk", {}) or {}
        page = chunk_obj.get("page")
        key = f"{fname}::p{page or '?'}"
        if key not in seen:
            seen.add(key)
            sources.append(f"{fname} (p{page})" if page else fname)
    return sources

# ---------------------------
# LLM call
# ---------------------------
async def _call_llm(system_prompt: str, user_prompt: str, max_tokens: int = 600) -> str:
    if not OPENROUTER_API_KEY:
        raise RuntimeError("OPENROUTER_API_KEY not configured")
    headers = {"Authorization": f"Bearer {OPENROUTER_API_KEY}", "Content-Type": "application/json"}
    payload = {
        "model": OPENROUTER_MODEL,
        "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
        "max_tokens": max_tokens,
        "temperature": 0.0,
    }
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(OPENROUTER_URL, json=payload, headers=headers)
    except httpx.RequestError as e:
        logger.exception("OpenRouter request failed: %s", e)
        raise HTTPException(status_code=502, detail="OpenRouter request failed (network).")
    if resp.status_code != 200:
        logger.error("OpenRouter error %d: %s", resp.status_code, resp.text)
        raise HTTPException(status_code=500, detail=f"OpenRouter error: {resp.status_code}")
    try:
        data = resp.json()
    except Exception as e:
        logger.exception("Malformed JSON from OpenRouter: %s", e)
        raise HTTPException(status_code=500, detail="Bad response from OpenRouter")
    try:
        return data["choices"][0]["message"]["content"].strip()
    except Exception as e:
        logger.exception("Unexpected OpenRouter payload shape: %s", e)
        raise HTTPException(status_code=500, detail="Unexpected OpenRouter response")

# ---------------------------
# Upload endpoints
# ---------------------------
@app.post("/upload")
async def upload_single(file: UploadFile = File(...)):
    os.makedirs("uploads", exist_ok=True)
    save_path = os.path.join("uploads", file.filename)
    try:
        with open(save_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
    except Exception as e:
        logger.exception("Failed to save uploaded file %s: %s", file.filename, e)
        raise HTTPException(status_code=500, detail="Failed to save uploaded file")
    try:
        proc = process_file(save_path)
    except ValueError as e:
        return JSONResponse({"filename": file.filename, "error": str(e)}, status_code=200)
    except Exception as e:
        logger.exception("Processing failed for %s: %s", file.filename, e)
        raise HTTPException(status_code=500, detail="Processing failed")
    return {"filename": file.filename, "document_id": proc.get("document_id"), "chunks": proc.get("chunks")}

@app.post("/upload-multiple")
async def upload_multiple(files: List[UploadFile] = File(...)):
    os.makedirs("uploads", exist_ok=True)
    results = []
    for f in files:
        save_path = os.path.join("uploads", f.filename)
        try:
            with open(save_path, "wb") as buffer:
                shutil.copyfileobj(f.file, buffer)
        except Exception as e:
            logger.exception("Failed to save %s: %s", f.filename, e)
            results.append({"filename": f.filename, "error": "save_failed"})
            continue
        try:
            proc = process_file(save_path)
            results.append({"filename": f.filename, "document_id": proc.get("document_id"), "chunks": proc.get("chunks")})
        except ValueError as e:
            results.append({"filename": f.filename, "error": str(e)})
        except Exception as e:
            logger.exception("Processing failed for %s: %s", f.filename, e)
            results.append({"filename": f.filename, "error": "processing_failed"})
    return {"uploaded": results}

# ---------------------------
# Documents listing endpoint
# ---------------------------
@app.get("/documents")
def list_documents():
    docs = load_chunks()
    out = []
    for d in docs:
        out.append({"document_id": d.get("document_id"), "file_name": d.get("file_name"), "num_chunks": len(d.get("chunks", []) or [])})
    return {"documents": out}

# ---------------------------
# Ask endpoint - main logic
# ---------------------------
@app.post("/ask")
async def ask_question(request: Request):
    payload = await request.json()
    question = payload.get("question") or payload.get("query") or ""
    if not question:
        raise HTTPException(status_code=400, detail="question required")

    # allow_files may be document_ids or filenames
    allow_files = payload.get("allow_files") or payload.get("files") or None
    if isinstance(allow_files, list):
        allow_files = [str(x).strip() for x in allow_files if x]

    logger.info("Ask q=%s allow_files=%s", question[:120], allow_files)

    # Step 1: retrieval (vector DB or substring fallback inside query_chunks)
    candidates = query_chunks(question, top_k=6, allow_files=allow_files)

    # defaults so variables always exist (avoids UnboundLocalError)
    answer = None
    confidence = 0.0
    note = None

    # helper to build a small conversation doc to store in Mongo
    def _make_conv_doc(ans, conf, cand_list):
        return {
            "question": question,
            "answer": ans,
            "sources": _build_source_list(cand_list),
            "confidence": float(conf),
            "context": [
                {
                    "file_name": c.get("file_name"),
                    "chunk_excerpt": (c.get("chunk") or {}).get("content", "")[:400],
                    "page": (c.get("chunk") or {}).get("page"),
                    "heading": (c.get("chunk") or {}).get("heading"),
                }
                for c in cand_list
            ],
            "created_at": datetime.utcnow()
        }

    # ---------- CASE A: no candidates (empty retriever results) ----------
    if not candidates:
        logger.info("No retriever hits for query; candidates empty")

        if OPENROUTER_API_KEY:
            system_prompt = (
                "You are an assistant that will try to answer the user's question. "
                "Since there is no relevant document context, you may use general knowledge. "
                "Always append 'SOURCE: LLM' when you rely on general knowledge."
            )
            user_prompt = f"Context: (no document context)\n\nQuestion: {question}\n\nAnswer concisely."

            try:
                answer = await _call_llm(system_prompt, user_prompt)
                confidence = 0.0
                note = "no document hits; used LLM"
            except HTTPException as e:
                logger.error("LLM call failed when no candidates: %s", e.detail)
                raise e
            except Exception as e:
                logger.exception("Unexpected LLM error when no candidates: %s", e)
                return {"answer": "LLM call failed. See server logs.", "context": [], "confidence": 0.0}

            # Save conversation doc (best-effort)
            conv_doc = _make_conv_doc(answer, confidence, candidates)
            # mark as LLM-only source
            conv_doc["sources"] = ["SOURCE: LLM"]
            if mongo_collection is not None:
                try:
                    await mongo_collection.insert_one(conv_doc)
                    logger.info("[INFO] Conversation saved to MongoDB (LLM-only path).")
                except Exception as e:
                    logger.warning("[WARN] Mongo insert failed (LLM-only path): %s", e)

            return {"answer": answer, "context": [], "confidence": confidence, "note": note}

        # if no LLM key
        return {"answer": "NOT_FOUND", "context": [], "confidence": 0.0}

    # ---------- CASE B: we have candidates ----------
    confidence = float(candidates[0].get("confidence", 0.0) or 0.0)
    evidence = _calc_evidence(question, candidates)
    logger.info("Retriever returned %d candidates (top_conf=%.3f evidence=%.3f)", len(candidates), confidence, evidence)

    STRICT_EVIDENCE_THRESHOLD = 0.30

    # build context text (long/short as needed)
    context_text_long = _compose_context_text(candidates, max_len_chars=30000)
    context_text_short = _compose_context_text(candidates, max_len_chars=3000)

    # system prompts (predefined so they always exist)
    system_prompt_strict = (
        "You are an assistant that MUST answer using ONLY the provided CONTEXT. "
        "Prefer quoting directly. If the answer is not contained in the context, reply with NOT_FOUND."
    )
    system_prompt_permissive = (
        "You are an assistant that can use the provided CONTEXT to answer. "
        "If context doesn't fully answer, you may use general knowledge but state so and append 'SOURCE: LLM'."
    )

    # Try LLM depending on evidence / API key
    try:
        if evidence >= STRICT_EVIDENCE_THRESHOLD and OPENROUTER_API_KEY:
            user_prompt = f"Context:\n{context_text_long}\n\nQuestion: {question}\n\nAnswer concisely and include SOURCE(s)."
            answer = await _call_llm(system_prompt_strict, user_prompt)
        else:
            if OPENROUTER_API_KEY:
                user_prompt = f"Context:\n{context_text_short}\n\nQuestion: {question}\n\nAnswer concisely and include SOURCE(s)."
                answer = await _call_llm(system_prompt_permissive, user_prompt)
            else:
                # fallback when no LLM key: return concatenated context fragments
                answer_text = "\n\n".join(
                    (c.get("chunk", {}) or {}).get("content", "") if isinstance(c.get("chunk", {}), dict) else str(c.get("chunk", ""))
                    for c in candidates
                )
                sources = _build_source_list(candidates)
                source_line = "SOURCE: " + ", ".join(sources) if sources else ""
                full_answer = (answer_text[:3800] + "\n\n" + source_line).strip()
                # save conv doc (best-effort)
                conv_doc = _make_conv_doc(full_answer, confidence, candidates)
                if mongo_collection is not None:
                    try:
                        await mongo_collection.insert_one(conv_doc)
                        logger.info("[INFO] Conversation saved to MongoDB (no API key fallback).")
                    except Exception as e:
                        logger.warning("[WARN] Mongo insert failed (no API key fallback): %s", e)
                return {"answer": full_answer, "context": candidates, "confidence": confidence, "note": "no API key; returned context fallback."}
    except HTTPException as e:
        logger.error("LLM call HTTP error: %s", e.detail)
        raise e
    except Exception as e:
        logger.exception("LLM call failed: %s", e)
        return {"answer": "LLM call failed. See server logs.", "context": candidates, "confidence": confidence}

    # Ensure SOURCE line appended (if not returned by model)
    sources = _build_source_list(candidates)
    source_line = "SOURCE: " + ", ".join(sources) if sources else "SOURCE: LLM"
    if source_line and "SOURCE:" not in (answer or "").upper():
        answer = (answer.strip() + "\n\n" + source_line).strip()

    # Save conversation to MongoDB (best-effort; non-fatal)
    conv_doc = _make_conv_doc(answer, confidence, candidates)
    if mongo_collection is not None:
        try:
            await mongo_collection.insert_one(conv_doc)
            logger.info("[INFO] Conversation saved to MongoDB.")
        except Exception as e:
            logger.warning("[WARN] Mongo insert failed: %s", e)

    return {"answer": answer, "context": candidates, "confidence": confidence}

@app.get("/conversations")
async def list_conversations(limit: int = Query(50, gt=0, le=500), skip: int = 0):
    """
    Return recent conversations, newest first (sorted by created_at desc).
    """
    if mongo_collection is None:
        return {"conversations": [], "note": "mongo not configured"}

    proj = {
        "_id": 1,
        "question": 1,
        "answer": 1,
        "sources": 1,
        "confidence": 1,
        "created_at": 1
    }

    cursor = mongo_collection.find({}, projection=proj).sort("created_at", -1).skip(int(skip)).limit(int(limit))
    results = []
    async for doc in cursor:
        if "created_at" in doc and hasattr(doc["created_at"], "isoformat"):
            doc["created_at"] = doc["created_at"].isoformat()
        if "_id" in doc:
            try:
                doc["_id"] = str(doc["_id"])
            except Exception:
                pass
        results.append(doc)

    return {"conversations": results, "count": len(results)}
