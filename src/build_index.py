
import argparse
import os
from src.utils import (
    read_text_files,
    read_single_file,
    get_chroma_client,
    get_or_create_collection,
    add_documents,
)

def main(
    index_dir: str,
    data_dir: str | None,
    file: str | None,
    model_name: str,
    collection: str,
    chunk_size: int,
    chunk_overlap: int,
):
    client = get_chroma_client(persist_dir=index_dir)
    col = get_or_create_collection(client, name=collection, model_name=model_name)

    items = []
    if file:
        abs_file = os.path.abspath(file)
        item = read_single_file(abs_file)
        if not item:
            raise SystemExit(f"[ERROR] Unsupported or empty file: {file}")
        # Use relative path against current working directory for human-readable "source"
        cwd = os.getcwd()
        rel = os.path.relpath(abs_file, cwd)
        item["source"] = rel
        item["source_path"] = abs_file
        items = [item]
    elif data_dir:
        items = read_text_files(data_dir)
    else:
        raise SystemExit("[ERROR] Provide either --data_dir or --file")

    added = add_documents(
        col,
        items,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )
    print(f"[INFO] Ingested {len(items)} files as {added} chunks into collection '{collection}' at {index_dir}")

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--index_dir", required=True, help="Chroma persistence directory")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--data_dir", help="Folder containing .txt/.md/.pdf")
    group.add_argument("--file", help="Single file to ingest (.txt/.md/.pdf)")
    p.add_argument("--model_name", default="all-MiniLM-L6-v2")
    p.add_argument("--collection", default="documents")
    p.add_argument("--chunk_size", type=int, default=500)
    p.add_argument("--chunk_overlap", type=int, default=100)
    args = p.parse_args()

    main(
        index_dir=args.index_dir,
        data_dir=args.data_dir,
        file=args.file,
        model_name=args.model_name,
        collection=args.collection,
        chunk_size=args.chunk_size,
        chunk_overlap=args.chunk_overlap,
    )
