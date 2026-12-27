# Muallaqa · مُعلَّقة

A painting for every Arabic poem. Live at **[muallaqa.com](https://muallaqa.com)**.

## What it does

- **Pick a poem.** Around 240k poems by 7,000 poets from [Ashaar](https://huggingface.co/datasets/arbml/ashaar), or write your own lines. Search ignores diacritics and spelling variants, thanks to [dhad](https://github.com/dhad-ai/dhad).
- **It hangs a painting for it.** About 4,500 public-domain paintings from the National Gallery of Art, the Met, the Cleveland Museum of Art and Wikimedia Commons. A vision model described each one once; a poem is matched to those descriptions with local embeddings (Qwen3-Embedding-0.6B) and, when a key is set, a short LLM reading of the poem.
- **Listen.** Recitation runs locally with [tiny-voca-arabic](https://huggingface.co/oddadmix/tiny-voca-arabic), and the verse being read lights up. You can record your own voice instead, and some well-known poems come with a real recording.
- **Gift it.** A private letter link with a wax seal, a public dedication on the wall, or a video to save and post.

Poems that mention the Prophet ﷺ are never shown beside a painting.

## Run locally

```bash
cd backend
python -m venv .venv && .venv/Scripts/activate        # macOS/Linux: source .venv/bin/activate
pip install torch --index-url https://download.pytorch.org/whl/cpu && pip install -r requirements.txt
cp .env.example .env                                   # LLM_API_KEY is optional
python -m app.poetry.build_library                     # once
python -m scripts.build_index                          # once (--no-vlm without a key)
uvicorn app.main:app --port 8000

cd ../frontend && npm install && npm run dev           # http://localhost:5173
```

## Deploy

One server with Docker; the live site runs on 4 vCPU and 8 GB of RAM. Caddy handles HTTPS, nginx the per-visitor rate limits. Set `STATS_TOKEN` in `.env` beside the compose files to open a private visitors page at `/stats/` (no cookies or trackers; it reads the nginx log).

```bash
curl -fsSL https://get.docker.com | sh
git clone https://github.com/RaneemAlthaqafi/Poetry-Art-Matching.git /opt/muallaqa && cd /opt/muallaqa
cp backend/.env.example backend/.env
scp -r backend/data/index root@SERVER:/opt/muallaqa/backend/data/    # from your machine
DOMAIN=example.com docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

## Thanks

- [Ashaar](https://huggingface.co/datasets/arbml/ashaar) by ARBML, for the poems.
- [tiny-voca-arabic](https://huggingface.co/oddadmix/tiny-voca-arabic) by Ahmed Wasfy, small enough to recite on a CPU.
- [CATT](https://github.com/abjadai/catt) by Abjad AI, the diacritizer we trained further on poetry to vowel the verses for the voice.
- [OpenITI](https://openiti.org), for the texts of the classical commentaries that explain the hard words and occasions of the old poems, each quoted with its book.
- The museums that open their collections to everyone.

## License

MIT. tiny-voca-arabic and CATT are Apache-2.0. The commentary excerpts in `backend/app/explain/notes.json` come from OpenITI, CC BY-NC-SA 4.0. The paintings are public domain; poems are attributed to their poets and sources.
