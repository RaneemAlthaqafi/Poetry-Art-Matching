# Poetry & Art · قصيدة ولوحة

Pick an Arabic poem, get the famous painting that matches its spirit, and hear it recited.

- **240k poems** by 7,000 poets, searched locally ([Ashaar](https://huggingface.co/datasets/arbml/ashaar)).
- **~1,600 public-domain paintings** from major museums (via Wikidata), each read once by a vision model.
- **Matching**: local embeddings (Qwen3-Embedding-0.6B) against each painting's description and verses, plus an optional cached LLM reading of the poem. 2–4 s on CPU.
- **Recitation**: [tiny-voca-arabic](https://huggingface.co/oddadmix/tiny-voca-arabic), local, with the verse highlighted as it is read. Or record your own voice.
- **From the archive**: real recordings (the poet, or a famous singer) for well-known poems, embedded from YouTube on click.
- **Gift it**: a letter link with a wax seal (its whole text lives in the URL), or a video sized for Reels, Stories, posts or YouTube. A voice in a letter is encrypted in the browser, kept 30 days, then deleted.
- Poems that mention the Prophet ﷺ are never shown beside a painting.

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

One server with Docker (8 vCPU, 16 GB RAM). HTTPS via Caddy, per-visitor rate limits in nginx.

```bash
curl -fsSL https://get.docker.com | sh
git clone https://github.com/RaneemAlthaqafi/Poetry-Art-Matching.git /opt/poem-art && cd /opt/poem-art
cp backend/.env.example backend/.env
scp -r backend/data/index root@SERVER:/opt/poem-art/backend/data/    # from your machine
DOMAIN=example.com docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

## License

MIT. tiny-voca-arabic is Apache-2.0. Paintings are public domain (Wikimedia Commons); poems are attributed to their poets and sources.
