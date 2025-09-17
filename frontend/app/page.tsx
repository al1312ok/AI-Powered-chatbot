// "use client";

// import { useEffect, useState } from "react";
// import { motion } from "framer-motion";

// // paste near top of page.tsx (replace old QA/interface defs)
// interface Chunk {
//   content: string;
//   page?: number;
//   heading?: string;
// }

// interface ContextItem {
//   file_name?: string;
//   chunk?: Chunk | null;
// }

// interface QA {
//   question: string;
//   answer: string;
//   context?: ContextItem[];
//   confidence?: number;
// }



// const API_BASE =
//   process.env.NEXT_PUBLIC_API_BASE?.replace(/\/$/, "") ||
//   "http://localhost:8000";

// export default function Home() {
//   const [filesToUpload, setFilesToUpload] = useState<File[]>([]);
//   const [question, setQuestion] = useState("");
//   const [qaList, setQaList] = useState<QA[]>([]);
//   const [loadingAsk, setLoadingAsk] = useState(false);
//   const [loadingUpload, setLoadingUpload] = useState(false);
//   const [uploadedFiles, setUploadedFiles] = useState<UploadedFile[]>([]);
//   // selectedFiles stores document_id if present, otherwise filename
//   const [selectedFiles, setSelectedFiles] = useState<string[]>([]);
//   const [requireSources, setRequireSources] = useState(true);

//   // fetch existing documents on mount
//   useEffect(() => {
//     fetchDocuments();
//   }, []);

//   const fetchDocuments = async () => {
//     try {
//       const res = await fetch(`${API_BASE}/documents`);
//       if (!res.ok) {
//         console.warn("Failed to fetch documents:", res.status);
//         return;
//       }
//       const data = await res.json();
//       if (Array.isArray(data.documents)) {
//         // Map backend shape to UploadedFile
//         const mapped: UploadedFile[] = data.documents.map((d: any) => ({
//           name: d.file_name || d.source || "unknown",
//           document_id: d.document_id,
//         }));
//         setUploadedFiles(mapped);

//         // if selectedFiles empty, clear selection (do not auto-select)
//         // But keep previously selected that still exist
//         setSelectedFiles((prev) =>
//           prev.filter((id) => mapped.some((m) => m.document_id === id || m.name === id))
//         );
//       }
//     } catch (err) {
//       console.error("fetchDocuments error:", err);
//     }
//   };

//   const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
//     const list = e.target.files;
//     if (!list || list.length === 0) return;
//     setFilesToUpload(Array.from(list));
//   };

//   // NEW: upload multiple files in a single request
//   // inside component
//   const handleUpload = async () => {
//     if (!filesToUpload.length) return alert("Please choose file(s) first.");
//     setLoadingUpload(true);
//     try {
//       // Try multi-upload first
//       const form = new FormData();
//       for (const f of filesToUpload) form.append("files", f, f.name);

//       let res = await fetch(`${API_BASE}/upload-multiple`, { method: "POST", body: form });

//       if (!res.ok) {
//         // fallback to single-file uploads if upload-multiple fails
//         console.warn("upload-multiple failed, falling back to single uploads:", res.status);
//         const uploadedFilesTemp: UploadedFile[] = [];
//         for (const f of filesToUpload) {
//           const singleForm = new FormData();
//           singleForm.append("file", f, f.name);
//           const r = await fetch(`${API_BASE}/upload`, { method: "POST", body: singleForm });
//           if (!r.ok) {
//             const txt = await r.text();
//             console.error("single upload failed for", f.name, r.status, txt);
//             uploadedFilesTemp.push({ name: f.name }); // mark as attempted
//             continue;
//           }
//           const d = await r.json();
//           uploadedFilesTemp.push({ name: d.filename || f.name, document_id: d.document_id || d.documentId || undefined });
//         }
//         // merge
//         setUploadedFiles((prev) => {
//           const map = new Map<string, UploadedFile>();
//           for (const p of prev) map.set(p.document_id ?? p.name, p);
//           for (const n of uploadedFilesTemp) map.set(n.document_id ?? n.name, { ...(map.get(n.document_id ?? n.name) ?? {}), ...n });
//           return Array.from(map.values());
//         });
//         await fetchDocuments();
//         setFilesToUpload([]);
//         return;
//       }

//       // success for upload-multiple
//       const data = await res.json();
//       if (Array.isArray(data.uploaded)) {
//         const newFiles = data.uploaded.map((it: any) => ({ name: it.filename || it.file || "unknown", document_id: it.document_id || it.id }));
//         setUploadedFiles((prev) => {
//           const byKey = new Map<string, UploadedFile>();
//           for (const p of prev) byKey.set(p.document_id ?? p.name, p);
//           for (const n of newFiles) byKey.set(n.document_id ?? n.name, { ...(byKey.get(n.document_id ?? n.name) ?? {}), ...n });
//           return Array.from(byKey.values());
//         });
//       } else {
//         console.warn("Unexpected upload-multiple response:", data);
//       }

//       await fetchDocuments();
//       setFilesToUpload([]);
//     } catch (err) {
//       console.error("upload error:", err);
//       alert("Upload failed. Check backend logs.");
//     } finally {
//       setLoadingUpload(false);
//     }
//   };


//   const handleAsk = async () => {
//     const q = question.trim();
//     if (!q) return;
//     setLoadingAsk(true);
//     try {
//       // prefer document_id values; fallback to filenames
//       const allowDocs = selectedFiles.length ? selectedFiles : undefined;

//       const payload: any = {
//         question: q,
//         files: allowDocs, // legacy
//         allow_files: allowDocs, // preferred key backend expects
//       };

//       const res = await fetch(`${API_BASE}/ask`, {
//         method: "POST",
//         headers: { "Content-Type": "application/json" },
//         body: JSON.stringify(payload),
//       });

//       if (!res.ok) {
//         const txt = await res.text();
//         console.error("Ask request failed:", res.status, txt);
//         throw new Error("Ask failed");
//       }

//       const data = await res.json();
//       const newQA: QA = {
//         question: q,
//         answer: data.answer || "No answer found.",
//         context: Array.isArray(data.context) ? data.context : undefined,
//         confidence: data.confidence,
//       };
//       setQaList((prev) => [...prev, newQA]);
//       setQuestion("");
//     } catch (err) {
//       console.error("handleAsk error:", err);
//       alert("Ask failed. Check backend logs.");
//     } finally {
//       setLoadingAsk(false);
//     }
//   };

//   const handleEnter = (e: React.KeyboardEvent<HTMLInputElement>) => {
//     if (e.key === "Enter" && !loadingAsk) {
//       handleAsk();
//     }
//   };

//   return (
//     <main className="min-h-screen bg-black text-gray-100">
//       <div className="grid md:grid-cols-[300px_1fr]">
//         {/* Sidebar */}
//         <aside className="hidden md:flex flex-col h-screen sticky top-0 border-r border-gray-800 bg-black/90 backdrop-blur-sm">
//           <div className="px-5 py-6 border-b border-gray-800">
//             <div className="text-lg font-semibold text-purple-300">My Docs</div>
//             <p className="text-xs text-gray-400 mt-1">Upload files & chat with them</p>
//           </div>

//           {/* Upload */}
//           <div className="flex-1 overflow-y-auto p-4 space-y-4">
//             <label className="block">
//               <input
//                 type="file"
//                 accept=".pdf,.docx,.txt,.csv,.xls,.xlsx"
//                 multiple
//                 onChange={handleFileChange}
//                 className="block w-full text-sm text-gray-300 file:mr-3 file:rounded-md file:border-0 file:bg-purple-600 file:px-3 file:py-1.5 file:text-white hover:file:bg-purple-500 transition"
//               />
//             </label>

//             <button
//               onClick={handleUpload}
//               disabled={loadingUpload}
//               className="w-full py-2 px-3 bg-purple-600 text-white rounded-md hover:bg-purple-500 transition font-semibold disabled:opacity-60"
//             >
//               {loadingUpload ? "Uploading..." : "Upload"}
//             </button>
//             <p className="text-xs text-gray-500">Supported: PDF, DOCX, TXT, CSV, XLSX</p>

//             {/* Uploaded files with multi-select */}
//             {uploadedFiles.length > 0 && (
//               <div className="pt-3 border-t border-gray-800">
//                 <div className="text-xs mb-2 text-gray-400">Limit scope (optional)</div>
//                 <div className="space-y-2 max-h-36 overflow-auto pr-1">
//                   {uploadedFiles.map((f, idx) => {
//   // prefer document_id, fallback to name+index or name+timestamp
//   const uniqueKey = f.document_id || `${f.name}-${idx}`;

//   const idToUse = f.document_id || f.name;
//   const checked = selectedFiles.includes(idToUse);
//   return (
//     <label key={uniqueKey} className="flex items-center gap-2 text-sm text-gray-200">
//       <input
//         type="checkbox"
//         checked={checked}
//         onChange={(e) => {
//           setSelectedFiles((prev) => {
//             if (e.target.checked) return Array.from(new Set([...prev, idToUse]));
//             return prev.filter((n) => n !== idToUse);
//           });
//         }}
//         className="accent-purple-500"
//       />
//       <span className="truncate" title={f.name}>
//         {f.name}
//         {f.document_id ? (
//           <span className="text-xs text-gray-500 ml-2">({f.document_id.slice(0, 6)}...)</span>
//         ) : null}
//       </span>
//     </label>
//   );
// })}

//                 </div>
//                 {selectedFiles.length > 0 && (
//                   <button
//                     onClick={() => setSelectedFiles([])}
//                     className="mt-2 text-xs px-2 py-1 rounded bg-gray-900 border border-gray-800 hover:bg-gray-800 text-gray-300"
//                   >
//                     Clear selection
//                   </button>
//                 )}
//               </div>
//             )}

//             {/* Require sources toggle */}
//             <div className="pt-3 border-t border-gray-800">
//               <label className="flex items-center gap-2 text-sm text-gray-300">
//                 <input
//                   type="checkbox"
//                   checked={requireSources}
//                   onChange={(e) => setRequireSources(e.target.checked)}
//                   className="accent-purple-500"
//                 />
//                 <span>Require sources</span>
//               </label>
//             </div>
//           </div>
//         </aside>

//         {/* Chat Section */}
//         <section className="flex flex-col h-screen">
//           {/* Header */}
//           <header className="px-6 py-4 border-b border-gray-800 bg-black/90 backdrop-blur-sm flex items-center justify-between">
//             <h1 className="text-xl font-semibold text-white">AI Document Assistant</h1>
//             <span className="text-xs text-gray-400">powered by LLM</span>
//           </header>

//           {/* Chat area */}
//           <div className="flex-1 overflow-y-auto px-6 py-6 space-y-6">
//             {qaList.length === 0 ? (
//               <div className="text-center text-gray-400 mt-12">
//                 <div className="inline-flex items-center justify-center h-16 w-16 rounded-xl bg-gray-900 border border-gray-800">
//                   🤖
//                 </div>
//                 <h2 className="mt-4 text-lg font-semibold text-gray-100">Start chatting</h2>
//                 <p className="text-sm text-gray-500">Upload documents on the left, then ask a question</p>
//               </div>
//             ) : (
//               qaList.map((qa, idx) => (
//                 <div key={idx} className="space-y-3">
//                   {/* User */}
//                   <motion.div
//                     initial={{ opacity: 0, x: 40 }}
//                     animate={{ opacity: 1, x: 0 }}
//                     transition={{ duration: 0.28 }}
//                     className="flex justify-end"
//                   >
//                     <div className="max-w-[70%] bg-purple-600 text-white px-4 py-2 rounded-2xl shadow-md">
//                       <div className="text-[11px] opacity-80 mb-1">You</div>
//                       {qa.question}
//                     </div>
//                   </motion.div>

//                   {/* AI */}
//                   <motion.div
//                     initial={{ opacity: 0, x: -40 }}
//                     animate={{ opacity: 1, x: 0 }}
//                     transition={{ duration: 0.28, delay: 0.08 }}
//                     className="flex justify-start"
//                   >
//                     <div className="max-w-[70%] bg-gray-900 border border-gray-800 px-4 py-3 rounded-2xl text-gray-100 shadow space-y-2">
//                       <div className="text-[11px] opacity-70 mb-1">AI</div>
//                       <div className="whitespace-pre-line">{qa.answer}</div>

//                       {/* Sources */}
//                       {qa.context && qa.context.length > 0 && (
//                         <details className="mt-2 text-xs text-gray-400">
//                           <summary className="cursor-pointer text-purple-300">Sources</summary>
//                           <ul className="list-disc ml-4 space-y-1 mt-1 text-gray-300">
//                             {qa.context.map((c, i) => (
//                              <li key={i}>
//   <span className="font-medium text-gray-200">{c.file_name || "Unknown file"}</span>
//   <span className="text-xs text-gray-400 ml-2">p{c.chunk?.page ?? "?"}</span>
//   <span className="opacity-60"> - {c.chunk?.content?.slice(0, 80)}...</span>
// </li>
//                             ))}
//                           </ul>
//                         </details>
//                       )}

//                       {/* Low confidence warning */}
//                       {qa.confidence !== undefined && qa.confidence < 0.25 && (
//                         <div className="mt-2 text-xs text-yellow-400">
//                           ⚠️ Low confidence. Try restricting to a specific file, uploading more docs, or rephrasing your question.
//                         </div>
//                       )}
//                     </div>
//                   </motion.div>
//                 </div>
//               ))
//             )}
//           </div>

//           {/* Input */}
//           <div className="px-6 py-4 border-t border-gray-800 bg-black/90 backdrop-blur-sm">
//             <div className="flex gap-3">
//               <input
//                 type="text"
//                 value={question}
//                 onChange={(e) => setQuestion(e.target.value)}
//                 onKeyDown={handleEnter}
//                 placeholder="Ask your question..."
//                 className="flex-1 px-4 py-3 rounded-lg bg-gray-900 border border-gray-800 focus:outline-none focus:ring-2 focus:ring-purple-500 text-gray-100 placeholder-gray-500"
//                 disabled={loadingAsk}
//               />
//               <button
//                 onClick={handleAsk}
//                 disabled={loadingAsk}
//                 className="px-5 py-3 rounded-lg bg-purple-600 text-white font-semibold hover:bg-purple-500 transition disabled:opacity-50"
//               >
//                 {loadingAsk ? "..." : "Ask"}
//               </button>
//             </div>
//           </div>
//         </section>
//       </div>
//     </main>
//   );
// }

"use client";

import { useEffect, useState } from "react";
import { motion } from "framer-motion";

// (keep any top-of-file notes as needed)

interface Chunk {
  content: string;
  page?: number;
  heading?: string;
}

interface ContextItem {
  file_name?: string;
  chunk?: Chunk | null;
}

interface QA {
  question: string;
  answer: string;
  context?: ContextItem[];
  confidence?: number;
}

interface UploadedFile {
  name: string;
  document_id?: string;
}

const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE?.replace(/\/$/, "") || "http://localhost:8000";

export default function Home() {
  const [filesToUpload, setFilesToUpload] = useState<File[]>([]);
  const [question, setQuestion] = useState("");
  const [qaList, setQaList] = useState<QA[]>([]);
  const [loadingAsk, setLoadingAsk] = useState(false);
  const [loadingUpload, setLoadingUpload] = useState(false);
  const [uploadedFiles, setUploadedFiles] = useState<UploadedFile[]>([]);
  // selectedFiles stores document_id if present, otherwise filename
  const [selectedFiles, setSelectedFiles] = useState<string[]>([]);
  const [requireSources, setRequireSources] = useState(true);

  // fetch existing documents on mount
  useEffect(() => {
    fetchDocuments();
  }, []);

  const fetchDocuments = async () => {
    try {
      const res = await fetch(`${API_BASE}/documents`);
      if (!res.ok) {
        console.warn("Failed to fetch documents:", res.status);
        return;
      }
      const data = await res.json();
      if (Array.isArray(data.documents)) {
        // Map backend shape to UploadedFile
        const mapped: UploadedFile[] = data.documents.map((d: any) => ({
          name: d.file_name || d.source || "unknown",
          document_id: d.document_id,
        }));
        setUploadedFiles(mapped);

        // if selectedFiles empty, clear selection (do not auto-select)
        // But keep previously selected that still exist
        setSelectedFiles((prev) =>
          prev.filter((id) =>
            mapped.some((m) => m.document_id === id || m.name === id)
          )
        );
      }
    } catch (err) {
      console.error("fetchDocuments error:", err);
    }
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const list = e.target.files;
    if (!list || list.length === 0) return;
    setFilesToUpload(Array.from(list));
  };

  // NEW: upload multiple files in a single request
  const handleUpload = async () => {
    if (!filesToUpload.length) return alert("Please choose file(s) first.");
    setLoadingUpload(true);
    try {
      const form = new FormData();
      for (const f of filesToUpload) form.append("files", f, f.name);

      let res = await fetch(`${API_BASE}/upload-multiple`, {
        method: "POST",
        body: form,
      });

      if (!res.ok) {
        console.warn("upload-multiple failed, falling back to single uploads:", res.status);
        const uploadedFilesTemp: UploadedFile[] = [];
        for (const f of filesToUpload) {
          const singleForm = new FormData();
          singleForm.append("file", f, f.name);
          const r = await fetch(`${API_BASE}/upload`, { method: "POST", body: singleForm });
          if (!r.ok) {
            uploadedFilesTemp.push({ name: f.name });
            continue;
          }
          const d = await r.json();
          uploadedFilesTemp.push({
            name: d.filename || f.name,
            document_id: d.document_id || d.documentId,
          });
        }
        setUploadedFiles((prev) => {
          const map = new Map<string, UploadedFile>();
          for (const p of prev) map.set(p.document_id ?? p.name, p);
          for (const n of uploadedFilesTemp)
            map.set(n.document_id ?? n.name, { ...(map.get(n.document_id ?? n.name) ?? {}), ...n });
          return Array.from(map.values());
        });
        await fetchDocuments();
        setFilesToUpload([]);
        return;
      }

      const data = await res.json();
      if (Array.isArray(data.uploaded)) {
        const newFiles = data.uploaded.map((it: any) => ({
          name: it.filename || it.file || "unknown",
          document_id: it.document_id || it.id,
        }));
        setUploadedFiles((prev) => {
          const byKey = new Map<string, UploadedFile>();
          for (const p of prev) byKey.set(p.document_id ?? p.name, p);
          for (const n of newFiles)
            byKey.set(n.document_id ?? n.name, { ...(byKey.get(n.document_id ?? n.name) ?? {}), ...n });
          return Array.from(byKey.values());
        });
      }
      await fetchDocuments();
      setFilesToUpload([]);
    } catch (err) {
      console.error("upload error:", err);
      alert("Upload failed. Check backend logs.");
    } finally {
      setLoadingUpload(false);
    }
  };

  const handleAsk = async () => {
    const q = question.trim();
    if (!q) return;
    setLoadingAsk(true);
    try {
      const allowDocs = selectedFiles.length ? selectedFiles : undefined;
      const payload = { question: q, allow_files: allowDocs };

      const res = await fetch(`${API_BASE}/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        throw new Error("Ask failed");
      }

      const data = await res.json();
      const newQA: QA = {
        question: q,
        answer: data.answer || "No answer found.",
        context: Array.isArray(data.context) ? data.context : undefined,
        confidence: data.confidence,
      };
      setQaList((prev) => [...prev, newQA]);
      setQuestion("");
    } catch (err) {
      console.error("handleAsk error:", err);
      alert("Ask failed. Check backend logs.");
    } finally {
      setLoadingAsk(false);
    }
  };

  const handleEnter = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter" && !loadingAsk) {
      handleAsk();
    }
  };

  return (
    <main className="min-h-screen bg-black text-gray-100">
      <div className="grid md:grid-cols-[300px_1fr]">
        {/* Sidebar */}
        <aside className="hidden md:flex flex-col h-screen sticky top-0 border-r border-gray-800 bg-black/90 backdrop-blur-sm">
          <div className="px-5 py-6 border-b border-gray-800">
            <div className="text-lg font-semibold text-purple-300">My Docs</div>
            <p className="text-xs text-gray-400 mt-1">Upload files & chat with them</p>
          </div>

          {/* Upload */}
          <div className="flex-1 overflow-y-auto p-4 space-y-4">
            <label className="block">
              <input
                type="file"
                accept=".pdf,.docx,.txt,.csv,.xls,.xlsx"
                multiple
                onChange={handleFileChange}
                className="block w-full text-sm text-gray-300 file:mr-3 file:rounded-md file:border-0 file:bg-purple-600 file:px-3 file:py-1.5 file:text-white hover:file:bg-purple-500 transition"
              />
            </label>

            <button
              onClick={handleUpload}
              disabled={loadingUpload}
              className="w-full py-2 px-3 bg-purple-600 text-white rounded-md hover:bg-purple-500 transition font-semibold disabled:opacity-60"
            >
              {loadingUpload ? "Uploading..." : "Upload"}
            </button>
            <p className="text-xs text-gray-500">Supported: PDF, DOCX, TXT, CSV, XLSX</p>

            {/* Uploaded files */}
            {uploadedFiles.length > 0 && (
              <div className="pt-3 border-t border-gray-800">
                <div className="text-xs mb-2 text-gray-400">Limit scope (optional)</div>
                <div className="space-y-2 max-h-36 overflow-auto pr-1">
                  {uploadedFiles.map((f, idx) => {
                    const uniqueKey = f.document_id || `${f.name}-${idx}`;
                    const idToUse = f.document_id || f.name;
                    const checked = selectedFiles.includes(idToUse);
                    return (
                      <label key={uniqueKey} className="flex items-center gap-2 text-sm text-gray-200">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(e) => {
                            setSelectedFiles((prev) =>
                              e.target.checked
                                ? Array.from(new Set([...prev, idToUse]))
                                : prev.filter((n) => n !== idToUse)
                            );
                          }}
                          className="accent-purple-500"
                        />
                        <span className="truncate" title={f.name}>
                          {f.name}
                          {f.document_id && (
                            <span className="text-xs text-gray-500 ml-2">
                              ({f.document_id.slice(0, 6)}…)
                            </span>
                          )}
                        </span>
                      </label>
                    );
                  })}
                </div>
                {selectedFiles.length > 0 && (
                  <button
                    onClick={() => setSelectedFiles([])}
                    className="mt-2 text-xs px-2 py-1 rounded bg-gray-900 border border-gray-800 hover:bg-gray-800 text-gray-300"
                  >
                    Clear selection
                  </button>
                )}
              </div>
            )}

            {/* Require sources toggle */}
            <div className="pt-3 border-t border-gray-800">
              <label className="flex items-center gap-2 text-sm text-gray-300">
                <input
                  type="checkbox"
                  checked={requireSources}
                  onChange={(e) => setRequireSources(e.target.checked)}
                  className="accent-purple-500"
                />
                <span>Require sources</span>
              </label>
            </div>
          </div>
        </aside>

        {/* Chat Section */}
        <section className="flex flex-col h-screen">
          {/* Chat area (removed duplicate header) */}
          <div className="flex-1 overflow-y-auto px-6 py-6 space-y-6">
            {qaList.length === 0 ? (
              <div className="text-center text-gray-400 mt-12">
                <div className="inline-flex items-center justify-center h-16 w-16 rounded-xl bg-gray-900 border border-gray-800">
                  🤖
                </div>
                <h2 className="mt-4 text-lg font-semibold text-gray-100">Start chatting</h2>
                <p className="text-sm text-gray-500">
                  Upload documents on the left, then ask a question
                </p>
              </div>
            ) : (
              qaList.map((qa, idx) => (
                <div key={idx} className="space-y-3">
                  {/* User */}
                  <motion.div
                    initial={{ opacity: 0, x: 40 }}
                    animate={{ opacity: 1, x: 0 }}
                    transition={{ duration: 0.28 }}
                    className="flex justify-end"
                  >
                    <div className="max-w-[70%] bg-purple-600 text-white px-4 py-2 rounded-2xl shadow-md">
                      <div className="text-[11px] opacity-80 mb-1">You</div>
                      {qa.question}
                    </div>
                  </motion.div>

                  {/* AI */}
                  <motion.div
                    initial={{ opacity: 0, x: -40 }}
                    animate={{ opacity: 1, x: 0 }}
                    transition={{ duration: 0.28, delay: 0.08 }}
                    className="flex justify-start"
                  >
                    <div className="max-w-[70%] bg-gray-900 border border-gray-800 px-4 py-3 rounded-2xl text-gray-100 shadow space-y-2">
                      <div className="text-[11px] opacity-70 mb-1">AI</div>
                      <div className="whitespace-pre-line">{qa.answer}</div>

                      {/* Sources */}
                      {qa.context && qa.context.length > 0 && (
                        <details className="mt-2 text-xs text-gray-400">
                          <summary className="cursor-pointer text-purple-300">Sources</summary>
                          <ul className="list-disc ml-4 space-y-1 mt-1 text-gray-300">
                            {qa.context.map((c, i) => (
                              <li key={i}>
                                <span className="font-medium text-gray-200">
                                  {c.file_name || "Unknown file"}
                                </span>
                                <span className="text-xs text-gray-400 ml-2">
                                  p{c.chunk?.page ?? "?"}
                                </span>
                                <span className="opacity-60">
                                  {" "}
                                  - {c.chunk?.content?.slice(0, 80)}...
                                </span>
                              </li>
                            ))}
                          </ul>
                        </details>
                      )}

                      {qa.confidence !== undefined && qa.confidence < 0.25 && (
                        <div className="mt-2 text-xs text-yellow-400">
                          ⚠️ Low confidence. Try restricting to a specific file,
                          uploading more docs, or rephrasing your question.
                        </div>
                      )}
                    </div>
                  </motion.div>
                </div>
              ))
            )}
          </div>

          {/* Input */}
          <div className="px-6 py-4 border-t border-gray-800 bg-black/90 backdrop-blur-sm">
            <div className="flex gap-3">
              <input
                type="text"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                onKeyDown={handleEnter}
                placeholder="Ask your question..."
                className="flex-1 px-4 py-3 rounded-lg bg-gray-900 border border-gray-800 focus:outline-none focus:ring-2 focus:ring-purple-500 text-gray-100 placeholder-gray-500"
                disabled={loadingAsk}
              />
              <button
                onClick={handleAsk}
                disabled={loadingAsk}
                className="px-5 py-3 rounded-lg bg-purple-600 text-white font-semibold hover:bg-purple-500 transition disabled:opacity-50"
              >
                {loadingAsk ? "..." : "Ask"}
              </button>
            </div>
          </div>
        </section>
      </div>
    </main>
  );
}
