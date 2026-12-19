# Worldexa Auto-Blog (GitHub Actions + GitHub Pages)

100% Free, 24/7 automated **USA Google Trends** blog setup:
- Runs automatically **every 3 hours (= 8 posts/day)** via GitHub Actions cron.
- Fetches **live USA Google Trends RSS** (with Google News US fallback).
- Writes **1,000–1,350 word** human-style SEO articles using **`gemini-3.1-flash-lite`**.
- Automatically fetches real HD copyright-free photos if you add a free **Pixabay API key**.
- Automatically rebuilds **`index.html`**, **`sitemap.xml`**, and **`robots.txt`** on every run.
- Zero InfinityFree `/aes.js` block!

## 5-Minute Setup (Hinglish Guide)

### Step 1: Public GitHub Repo banao
1. `https://github.com/new` kholo.
2. Repository name: `worldexa-auto-blog`
3. **`Public`** select karo (taaki Actions & Pages dono 100% free & unlimited milen).
4. **Create repository** dabao.

### Step 2: Is ZIP ki saari files Upload karo
1. ZIP extract karo aur saari files/folders (`index.html`, `robots.txt`, `sitemap.xml`, `.github/`, `scripts/`, `config/`, `data/`) repo mein upload karo (**Add file → Upload files**).
   - *Mobile note:* Agar `.github` folder phone par hidden dikhe, to GitHub par **Add file → Create new file** mein filename `.github/workflows/autopost.yml` type karke file ka code paste kar do.
2. **Commit changes** dabao.

### Step 3: Free API Keys Secrets mein daalo
Repo → **Settings** → **Secrets and variables** → **Actions** → **New repository secret**:
1. Name: `GEMINI_API_KEY` | Value: Apni free key (`https://ai.google.dev` se)
2. *(Optional for real HD photos)* Name: `PIXABAY_API_KEY` | Value: Apni free key (`https://pixabay.com/api/docs/` se)

### Step 4: GitHub Pages ON karo
Repo → **Settings** → **Pages**:
- Source: **Deploy from a branch**
- Branch: **`main`** / **`/ (root)`** → **Save**

### Step 5: First Test Run & Ads (Optional)
1. Repo → **Actions** → **Worldexa Auto-Post USA Trends** → **Run workflow** dabao.
2. 1 minute mein aapka pehla live USA Trends article, homepage card, aur `sitemap.xml` auto-publish ho jayega!
3. Apne ads lagane hon to `config/ads_config.json` mein `native_banner_html` ya `footer_ad_html` ke andar apna HTML ad code daal do (aur Google Search Console mein apna naya `sitemap.xml` submit kar dena).
