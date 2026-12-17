import os
import json
import numpy as np
import logging
from google import genai
from google.genai import types
import asyncio
from utils import ocr_fallback

logger = logging.getLogger(__name__)

class RAGEngine:
    def __init__(self, api_keys=None, k_base_dir="bilim_bazasi", index_file="vector_db/index.json"):
        self.k_base_dir = k_base_dir
        self.index_file = index_file
        
        # API keylarni yuklash (Agar berilmasa, .env dan qidiradi)
        if not api_keys:
            env_keys = os.getenv("GEMINI_API_KEYS") or os.getenv("GEMINI_API_KEY")
            if env_keys:
                api_keys = [k.strip() for k in env_keys.split(',') if len(k.strip()) > 20]

        if isinstance(api_keys, str):
            self.keys = [k.strip() for k in api_keys.split(',') if len(k.strip()) > 20]
        else:
            self.keys = [k for k in (api_keys or []) if len(k) > 20]
        
        if not self.keys:
            logger.error("RAG uchun API kalit topilmadi! .env faylini tekshiring.")
        
        self.current_key_index = 0
        self.setup_client()
        
        os.makedirs("vector_db", exist_ok=True)
        os.makedirs(self.k_base_dir, exist_ok=True)
        
        self.documents = []
        self.embeddings = []
        self.load_index()

    def setup_client(self):
        """SDK Clientni joriy kalit bilan sozlash"""
        if self.keys:
            self.client = genai.Client(api_key=self.keys[self.current_key_index])
        else:
            self.client = None

    def _rotate_key(self):
        """Navbatdagi API kalitga o'tish"""
        if len(self.keys) > 1:
            self.current_key_index = (self.current_key_index + 1) % len(self.keys)
            self.setup_client()
            logger.info(f"RAG API key rotated → index {self.current_key_index}")
            return True
        return False

    def load_index(self):
        """Lokal fayldan vektorlarni va matnlarni yuklash"""
        if os.path.exists(self.index_file):
            try:
                with open(self.index_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.documents = data.get("documents", [])
                    self.embeddings = [np.array(e) for e in data.get("embeddings", [])]
                logger.info(f"Loaded {len(self.documents)} chunks from vector memory.")
            except Exception as e:
                logger.error(f"Failed to load RAG index: {e}")
        else:
            logger.info("Vector index not found. Building is required.")

    def save_index(self):
        """Vektorlarni diskka saqlash"""
        try:
            with open(self.index_file, 'w', encoding='utf-8') as f:
                json.dump({
                    "documents": self.documents,
                    "embeddings": [e.tolist() for e in self.embeddings]
                }, f)
            logger.info(f"Saved {len(self.documents)} chunks to vector memory.")
        except Exception as e:
            logger.error(f"Failed to save RAG index: {e}")

    def chunk_text(self, text, chunk_size=1200, overlap=300):
        """Uzun matnni ma'noli bo'laklarga ajratish (100% qamrov uchun overlap oshirildi)"""
        if not text: return []
        chunks = []
        start = 0
        text_len = len(text)
        
        while start < text_len:
            old_start = start
            end = start + chunk_size
            if end >= text_len:
                chunk = text[start:].strip()
                if len(chunk) > 20: chunks.append(chunk)
                break
                
            last_space = text.rfind(' ', start, end)
            if last_space != -1 and last_space > start:
                end = last_space
            
            chunk = text[start:end].strip()
            if len(chunk) > 20: chunks.append(chunk)
            
            start = end - overlap
            # Cheksiz aylanib qolishni oldini olish (agar qadam orqaga yoki joyida qolsa)
            if start <= old_start:
                start = old_start + (chunk_size - overlap)
                
        return chunks


    def extract_text_advanced(self, file_path):
        """Fayldan matnni 100% aniqlikda chiqarish (PDF, Word, Excel, JSON, CSV, TXT)"""
        ext = os.path.splitext(file_path)[1].lower()
        text = ""
        try:
            if ext == '.txt':
                with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                    text = f.read()
            elif ext == '.pdf':
                # 0-urinish: oldin OCR qilingan bo'lsa, tayyor kesh (PDF o'zgarmagan bo'lsa)
                cached = ocr_fallback.read_sidecar(file_path)
                if cached is not None:
                    return cached
                page_texts = []
                # 1-urinish: pypdf (yangi, zamonaviy)
                try:
                    from pypdf import PdfReader as PyPdfReader
                    with open(file_path, 'rb') as f:
                        reader = PyPdfReader(f)
                        for page in reader.pages:
                            page_text = page.extract_text()
                            page_texts.append(page_text or "")
                            if page_text: text += page_text + "\n"
                except ImportError:
                    pass
                # 2-urinish: PyPDF2 (eski, qo'shimcha sinash)
                if not text.strip():
                    try:
                        import PyPDF2
                        with open(file_path, 'rb') as f:
                            reader = PyPDF2.PdfReader(f)
                            page_texts = []
                            for page in reader.pages:
                                page_text = page.extract_text()
                                page_texts.append(page_text or "")
                                if page_text: text += page_text + "\n"
                    except Exception:
                        pass
                # 3-urinish: skanerlangan (rasm) sahifalar uchun OCR (RAG_OCR=0 o'chiradi)
                if os.getenv("RAG_OCR", "1") != "0" and ocr_fallback.needs_ocr(page_texts):
                    ocr_text = ocr_fallback.extract_with_ocr(file_path, page_texts, **self._ocr_settings())
                    if ocr_text:
                        text = ocr_text
                if not text.strip():
                    logger.warning(f"[RAG] '{os.path.basename(file_path)}' skanerlangan rasm-PDF bo'lishi mumkin — matn chiqmadi.")
            elif ext == '.docx':
                import docx
                doc = docx.Document(file_path)
                text = "\n".join([p.text for p in doc.paragraphs])
            elif ext == '.xlsx':
                import openpyxl
                wb = openpyxl.load_workbook(file_path, data_only=True)
                for sheet in wb.sheetnames:
                    ws = wb[sheet]
                    for row in ws.iter_rows(values_only=True):
                        text += " | ".join([str(cell) for cell in row if cell is not None]) + "\n"
            elif ext == '.csv':
                import csv
                with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                    reader = csv.reader(f)
                    for row in reader:
                        text += " | ".join(row) + "\n"
            elif ext == '.json':
                with open(file_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    text = json.dumps(data, indent=2, ensure_ascii=False)
        except Exception as e:
            logger.error(f"Extraction error ({file_path}): {e}")
        return text


    @staticmethod
    def _ocr_settings():
        """RAG_OCR_LANGS (masalan 'eng+tur') va RAG_OCR_DPI (50-300) muhit o'zgaruvchilari."""
        settings = {}
        langs = os.getenv("RAG_OCR_LANGS")
        if langs:
            try:
                settings['langs'] = ocr_fallback.validate_langs(langs)
            except ValueError:
                logger.error("RAG_OCR_LANGS noto'g'ri, standart til ishlatiladi.")
        dpi = os.getenv("RAG_OCR_DPI", "")
        if dpi.isdigit() and 50 <= int(dpi) <= 300:
            settings['dpi'] = int(dpi)
        return settings

    async def build_index(self, force=False):
        """Barcha kitoblarni o'qib, yangi index yig'ish"""
        if not force and self.documents:
            logger.info("Index already exists. Skipping build.")
            return len(self.documents)

        logger.info("Building 100% Knowledge Base Index...")
        all_chunks = []
        
        for file in os.listdir(self.k_base_dir):
            path = os.path.join(self.k_base_dir, file)
            if ocr_fallback.is_sidecar_of_existing_pdf(path):
                continue  # PDF ning OCR keshi: matni PDF nomi bilan kiradi (takror bo'lmasin)
            # OCR daqiqalar olishi mumkin: event loop ni qotirmaslik uchun alohida oqimda
            text = await asyncio.to_thread(self.extract_text_advanced, path)
            if len(text) > 50:
                raw_chunks = self.chunk_text(text)
                for chunk in raw_chunks:
                    all_chunks.append(f"[Manba: {file}]\n{chunk}")
                logger.info(f"Processed {file}: {len(raw_chunks)} chunks")

        if not all_chunks: return 0

        self.documents = []
        self.embeddings = []
        
        # Batch embedding using new SDK with key rotation and retries
        for i, chunk in enumerate(all_chunks):
            success = False
            max_attempts = max(3, len(self.keys) * 2)
            for attempt in range(max_attempts):
                try:
                    res = self.client.models.embed_content(
                        model="models/gemini-embedding-001", 
                        contents=chunk,
                        config=types.EmbedContentConfig(task_type="RETRIEVAL_DOCUMENT")
                    )
                    self.embeddings.append(np.array(res.embeddings[0].values))
                    self.documents.append(chunk)
                    success = True
                    break
                except Exception as e:
                    err = str(e).upper()
                    logger.warning(f"Embedding attempt {attempt+1}/{max_attempts} failed: {e}")
                    
                    if "403" in err or "PERMISSION_DENIED" in err or "429" in err or "EXHAUSTED" in err:
                        if self._rotate_key():
                            logger.info("Rotated to next key for embedding.")
                            await asyncio.sleep(0.5)
                            continue
                    
                    wait_time = min(30, (attempt + 1) * 3)
                    logger.warning(f"Sleeping for {wait_time}s before retry...")
                    await asyncio.sleep(wait_time)
            
            if not success:
                logger.error(f"Failed to generate embedding for chunk {i+1} after all attempts. Skipping.")
                
            if i % 10 == 0: 
                logger.info(f"Indexing progress: {i}/{len(all_chunks)}")
            await asyncio.sleep(0.3) # Rate limit protection

        self.save_index()
        return len(self.documents)


    def search(self, query, top_k=8):
        """Vektorli qidiruv va fayllar ro'yxati nazorati (Fix 404)"""
        # 1. Fayllar ro'yxati haqida so'ralganini aniqlash (Yaxshilangan mantiq)
        is_list_query = any(x in query.lower() for x in [
            "qanday bilim", "nechta fayl", "fayllar ro'yxati", "nimalar bor", 
            "nima bor", "nimar bor", "qanaqa kitob", "qanday kitob", "kitoblar", "bilimlar"
        ])
        context = ""
        if is_list_query:
            stats = self.get_kb_stats()
            available_files = "\n".join([f"- {f['name']}" for f in stats['files']])
            context = f"Tizimdagi haqiqiy fayllar (kitoblar) ro'yxati:\n{available_files}\n\n"

        # 2. Agar index bo'lmasa yoki qidiruv xatosi bo'lsa, faqat ro'yxatni qaytarish
        if not self.embeddings: 
            return context

        for attempt in range(len(self.keys) or 1):
            try:
                # Muhim: Model nomi aniq gemini-embedding-001 bo'lishi shart
                res = self.client.models.embed_content(
                    model="models/gemini-embedding-001",
                    contents=query,
                    config=types.EmbedContentConfig(task_type="RETRIEVAL_QUERY")
                )
                query_emb = np.asarray(res.embeddings[0].values, dtype=np.float32)

                # Cosine similarity: normallashtirilgan matritsa keshda, bitta matritsa*vektor
                matrix = self._normalized_matrix()
                q_norm = float(np.linalg.norm(query_emb))
                if matrix is None or q_norm == 0.0:
                    return context
                sims = matrix @ (query_emb / q_norm)
                n = min(len(sims), len(self.documents))
                sims = sims[:n]
                k = max(0, min(int(top_k), n))
                if k == 0:
                    return context
                top = np.argpartition(-sims, k - 1)[:k]
                top = top[np.argsort(-sims[top], kind="stable")]
                search_results = "\n...\n".join(self.documents[i] for i in top)
                return context + search_results
            except Exception as e:
                err = str(e).upper()
                if ("403" in err or "PERMISSION_DENIED" in err or "429" in err or "EXHAUSTED" in err) and self._rotate_key():
                    logger.warning(f"RAG search error, rotating key: {err[:50]}")
                    continue
                logger.error(f"Search error (RAG): {type(e).__name__}")
                return context # Xato bo'lsa ham kamida fayllar ro'yxatini qaytarsin
        return context  # barcha kalitlar sinab ko'rildi: hech qachon None qaytarmaymiz

    def _normalized_matrix(self):
        """Embeddinglarning birlik-uzunlikka keltirilgan matritsasi (indeks o'zgarguncha keshda)."""
        emb = self.embeddings
        if len(emb) == 0:
            return None
        signature = (id(emb), len(emb), id(emb[0]), id(emb[-1]))
        cached = getattr(self, "_matrix_cache", None)
        if cached is not None and cached[0] == signature:
            return cached[1]
        try:
            matrix = np.vstack([np.asarray(e, dtype=np.float32) for e in emb])
        except ValueError as e:
            logger.error(f"RAG indeks o'lchamlari mos emas: {e}")
            return None
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        norms[norms == 0] = 1.0  # nol vektor: o'xshashlik 0 bo'lib qoladi
        matrix = matrix / norms
        self._matrix_cache = (signature, matrix)
        return matrix

    def get_kb_stats(self):
        """AWS va lokal uchun statistika"""
        stats = {"total_files": 0, "files": [], "total_chunks": len(self.documents), "total_size_kb": 0}
        if not os.path.exists(self.k_base_dir): return stats
        for file in os.listdir(self.k_base_dir):
            path = os.path.join(self.k_base_dir, file)
            if ocr_fallback.is_sidecar_of_existing_pdf(path):
                continue  # foydalanuvchiga PDF ning o'zi ko'rinadi
            size = os.path.getsize(path) / 1024
            stats["total_files"] += 1
            stats["total_size_kb"] += size
            stats["files"].append({"name": file, "size_kb": round(size, 2)})
        return stats
