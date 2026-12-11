"""Bilge-embedding-1B'yi ayrı bir Python ortamında çalıştıran küçük sunucu (Esselam başlatır).

Satır satır JSON alır: {"metinler": [...], "onek": "Yönerge: ...\\nSorgu: "}
Satır satır JSON verir: {"vektorler": [[...], ...]}  (birim uzunlukta, 2048 boyut)
Built with Bilge — https://bilge.gov.tr/license
"""
import json
import sys


def main():
    import os
    # Kütüphaneler (transformers) ekrana uyarı basabiliyor; Esselam'la konuşma ayrı bir kanaldan olsun:
    # asıl çıkışın kopyasını al, sonra 1 numaralı çıkışı hata kanalına yönlendir.
    global print
    kanal = os.fdopen(os.dup(1), "w", buffering=1, encoding="utf-8")
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    _print = print
    print = lambda *a, **k: _print(*a, **{**k, "file": kanal})  # noqa: E731
    model_klasoru, cekirdek = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 4
    try:
        import torch
        from sentence_transformers import SentenceTransformer
        torch.set_num_threads(cekirdek)
        model = SentenceTransformer(model_klasoru, device="cpu", trust_remote_code=True,
                                    model_kwargs={"torch_dtype": torch.bfloat16}, local_files_only=True)
        model.max_seq_length = 256
    except Exception as hata:
        print(json.dumps({"hazir": False, "hata": f"{type(hata).__name__}: {hata}"}), flush=True)
        return
    print(json.dumps({"hazir": True}), flush=True)
    for satir in sys.stdin:
        try:
            istek = json.loads(satir)
            with torch.inference_mode():
                v = model.encode(istek["metinler"], prompt=istek.get("onek") or None, batch_size=16,
                                 normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False)
            print(json.dumps({"vektorler": v.astype("float32").round(5).tolist()}), flush=True)
        except Exception as hata:
            print(json.dumps({"hata": f"{type(hata).__name__}: {hata}"}), flush=True)


if __name__ == "__main__":
    main()
